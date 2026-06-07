"""
Stage 4 — Scorer & quality overlay  (DETERMINISTIC, no LLM)

Takes the Stage 3 scorecards (1-5 per dimension, produced by the LLM agent)
and:
  1. computes the weighted composite score, with forward_demand itself a
     weighted blend of contracted_demand and time_to_revenue (refinement #1)
  2. computes a SEPARATE quality/risk overlay from the numeric fundamentals
     (refinement #2) — flags + a 0-100 risk score that travels ALONGSIDE the
     score and is never averaged in.

The whole point: a turnaround bet (EOSE) can top the score table while the
overlay simultaneously shows it carries dilution + debt + related-party risk.
The system ranks, but it never hides why a name is dangerous.
"""

from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml
from core import state

CONFIG = yaml.safe_load(open(Path(__file__).resolve().parent.parent / "config" / "config.yaml"))


def composite_score(scorecard: dict, cfg: dict) -> dict:
    """scorecard['dimension_scores'] holds 1-5 ints from the Stage 3 LLM agent."""
    w = cfg["scoring"]["weights"]
    sub = cfg["scoring"]["forward_demand_sub_weights"]
    ds = scorecard["dimension_scores"]

    # forward_demand is a composite of two sub-scores
    fd = (ds["contracted_demand"] * sub["contracted_demand"]
          + ds["time_to_revenue"] * sub["time_to_revenue"])

    total = (
        ds["sector_growth"] * w["sector_growth"]
        + fd * w["forward_demand"]
        + ds["founder_alignment"] * w["founder_alignment"]
        + ds["margin_moat"] * w["margin_moat"]
        + ds["size_headroom"] * w["size_headroom"]
    )
    return {"forward_demand_composite": round(fd, 2), "weighted_total": round(total, 2)}


def quality_overlay(fundamentals: dict, qualitative_flags: dict, cfg: dict) -> dict:
    """
    Numeric flags from fundamentals + qualitative flags surfaced by Stage 3
    (going_concern, related_party_demand). Returns triggered flags and a
    0-100 risk score. NOT mixed into the composite.
    """
    qo = cfg["quality_overlay"]
    weights = qo["flag_risk_weights"]
    triggered = []

    # numeric flags
    scyg = fundamentals.get("share_count_yoy_growth")
    if scyg is not None and scyg > qo["flags"]["high_dilution"]["threshold"]:
        triggered.append("high_dilution")

    ndl = fundamentals.get("net_debt_to_liquidity")
    if ndl is not None and ndl > qo["flags"]["balance_sheet_stress"]["threshold"]:
        triggered.append("balance_sheet_stress")

    # qualitative flags come from Stage 3 (LLM can read 10-K language / backlog source)
    if qualitative_flags.get("going_concern_language_present"):
        triggered.append("going_concern")
    rps = qualitative_flags.get("related_party_backlog_share")
    if rps is not None and rps > qo["flags"]["related_party_demand"]["threshold"]:
        triggered.append("related_party_demand")
    if qualitative_flags.get("insider_net_selling_12m"):
        triggered.append("insider_net_selling")

    risk = min(100, sum(weights[f] for f in triggered))
    return {"flags": triggered, "risk_score": risk}


def run() -> dict:
    cfg = CONFIG
    state.require_fresh("shortlist", cfg["freshness"]["universe_max_age_days"])
    shortlist = state.read("shortlist")["data"]["shortlist"]

    ranked = []
    for row in shortlist:
        tk = row["ticker"]
        analysis = state.read_analysis(tk)
        if analysis is None:
            # Stage 3 hasn't analyzed this name yet
            ranked.append({"ticker": tk, "status": "awaiting_stage3"})
            continue
        a = analysis["data"]
        comp = composite_score(a, cfg)
        overlay = quality_overlay(row["fundamentals"], a.get("qualitative_flags", {}), cfg)
        ranked.append({
            "ticker": tk,
            "sector": row.get("sector"),
            "weighted_total": comp["weighted_total"],
            "forward_demand_composite": comp["forward_demand_composite"],
            "dimension_scores": a["dimension_scores"],
            "risk_score": overlay["risk_score"],
            "risk_flags": overlay["flags"],
            "thesis": a.get("thesis", ""),
            "status": "scored",
        })

    scored = [r for r in ranked if r.get("status") == "scored"]
    scored.sort(key=lambda r: r["weighted_total"], reverse=True)
    out = {"ranked": scored, "pending": [r for r in ranked if r.get("status") != "scored"]}
    state.write("scores", out, source="stage4_scorer")
    return out


if __name__ == "__main__":
    result = run()
    print(f"{'TICKER':<8}{'SCORE':>7}{'RISK':>7}  FLAGS")
    for r in result["ranked"]:
        print(f"{r['ticker']:<8}{r['weighted_total']:>7}{r['risk_score']:>7}  {','.join(r['risk_flags']) or '-'}")
    for r in result["pending"]:
        print(f"{r['ticker']:<8}  {r['status']}")
