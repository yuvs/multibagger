"""
Stage 2 — Universe Filter  (DETERMINISTIC, no LLM)

Reads the sector watchlist + a candidate universe, pulls fundamentals,
applies the hard numeric gates from config, and writes a shortlist.

Key design choice from the pipeline runs: the revenue-growth gate is SOFT.
Pre-revenue names (Oklo, NuScale, Nano Nuclear) would be wrongly rejected by
a naive growth screen, yet they were the whole point of the SMR run. So
names below the revenue floor skip the growth gate and get tagged
'pre_revenue' for Stage 3 to judge on contracted demand instead.
"""

from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml
from core import state
from core.data_yf import fetch_many, Fundamentals

CONFIG = yaml.safe_load(open(Path(__file__).resolve().parent.parent / "config" / "config.yaml"))


def _gate_report(f: Fundamentals, cfg: dict) -> dict:
    """Run each gate, return pass/fail per gate with reasons. Transparent by design."""
    g = {}
    uf = cfg["universe_filter"]

    g["market_cap_ceiling"] = (f.market_cap is not None and f.market_cap <= uf["max_market_cap_usd"])
    g["market_cap_floor"] = (f.market_cap is not None and f.market_cap >= uf["min_market_cap_usd"])

    # Soft revenue-growth gate
    is_pre_revenue = (f.revenue_ttm is None) or (f.revenue_ttm < uf["min_revenue_for_growth_gate"])
    if is_pre_revenue:
        g["revenue_growth"] = True   # skipped — judged later on contracted demand
    elif f.revenue_growth_lumpy:
        g["revenue_growth"] = True   # skipped — year-ago quarter inflated by one-time deal payment
    else:
        g["revenue_growth"] = (
            f.revenue_growth_yoy is not None
            and f.revenue_growth_yoy >= uf["min_forward_revenue_growth"]
        )

    # Gross margin floor (allows turnarounds; quality overlay flags the risk)
    g["gross_margin_floor"] = (
        f.gross_margin is None  # unknown -> don't reject, flag downstream
        or f.gross_margin >= uf["min_gross_margin"]
    )

    # Solvency sanity
    ndl = f.net_debt_to_liquidity
    g["solvency"] = (ndl is None or ndl <= uf["max_net_debt_to_liquidity"])

    return {"gates": g, "pre_revenue": is_pre_revenue, "lumpy_deal_revenue": f.revenue_growth_lumpy}


def run(universe_name: str = "universe") -> dict:
    cfg = CONFIG
    # Freshness: refuse to run on a stale sector list.
    state.require_fresh("sectors", cfg["freshness"]["sectors_max_age_days"])

    uni = state.read(universe_name)
    if uni is None:
        raise state.StaleStateError(
            f"No '{universe_name}' to filter. Stage 1 must populate it with candidate tickers."
        )

    tickers = [row["ticker"] for row in uni["data"]]
    funds = fetch_many(tickers)

    shortlist, rejected = [], []
    for row in uni["data"]:
        tk = row["ticker"].upper()
        f = funds[tk]
        rep = _gate_report(f, cfg)
        passed = all(rep["gates"].values())
        record = {
            "ticker": tk,
            "sector": row.get("sector"),
            "fundamentals": f.to_dict(),
            "gate_report": rep["gates"],
            "pre_revenue": rep["pre_revenue"],
            "lumpy_deal_revenue": rep["lumpy_deal_revenue"],
        }
        (shortlist if passed else rejected).append(record)

    out = {"shortlist": shortlist, "rejected": rejected,
           "counts": {"in": len(tickers), "shortlisted": len(shortlist)}}
    state.write("shortlist", out, source="stage2_universe_filter")
    return out


if __name__ == "__main__":
    result = run()
    print(f"Filtered {result['counts']['in']} -> {result['counts']['shortlisted']} shortlisted")
    for r in result["shortlist"]:
        tags = []
        if r["pre_revenue"]:
            tags.append("pre-revenue")
        if r["lumpy_deal_revenue"]:
            tags.append("lumpy-deal-revenue")
        tag = f" [{', '.join(tags)}]" if tags else ""
        print(f"  PASS {r['ticker']}{tag}")
    for r in result["rejected"]:
        failed = [k for k, v in r["gate_report"].items() if not v]
        print(f"  drop {r['ticker']}: failed {failed}")
