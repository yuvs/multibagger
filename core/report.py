"""
Report renderer — the 'run on demand' button.

Reads the latest scores + analyses from state and renders a markdown report.
This is deliberately cheap: it does NOT re-run the expensive upstream agents,
it just renders whatever the pipeline last produced (and tells you how stale
that is, so a fast report can't mislead you).
"""

from __future__ import annotations
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import state

REPORTS = Path(__file__).resolve().parent.parent / "reports"


def _freshness_line() -> str:
    bits = []
    for name in ("sectors", "shortlist", "scores"):
        rec = state.read(name)
        age = state.age_days(rec)
        bits.append(f"{name}: {'missing' if age is None else f'{age:.1f}d old'}")
    return " · ".join(bits)


def render() -> Path:
    scores = state.read("scores")
    if scores is None:
        raise state.StaleStateError("No scores yet. Run the pipeline through Stage 4 first.")
    ranked = scores["data"]["ranked"]
    sectors = state.read("sectors")
    sel = sectors["data"].get("selected_subsector", "?") if sectors else "?"

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"# Multibagger Screen — {sel}",
        f"_Generated {ts}_  ",
        f"_Data freshness: {_freshness_line()}_",
        "",
        "> Scores rank candidates 1-5 weighted. The **risk score** (0-100) is a",
        "> separate overlay — it is never averaged into the score. A high score",
        "> with a high risk score is a high-variance bet, not a safe one.",
        "",
        "## Ranking",
        "",
        "| # | Ticker | Score | Risk | Flags | Bet type / thesis |",
        "|---|--------|-------|------|-------|-------------------|",
    ]
    for i, r in enumerate(ranked, 1):
        flags = ", ".join(r["risk_flags"]) or "—"
        thesis = (r["thesis"][:90] + "…") if len(r.get("thesis", "")) > 90 else r.get("thesis", "")
        lines.append(f"| {i} | {r['ticker']} | {r['weighted_total']} | {r['risk_score']} | {flags} | {thesis} |")

    lines += ["", "## Per-name detail", ""]
    for r in ranked:
        ds = r["dimension_scores"]
        lines += [
            f"### {r['ticker']}  ·  score {r['weighted_total']}  ·  risk {r['risk_score']}",
            "",
            f"- Sector growth: {ds['sector_growth']}/5",
            f"- Contracted demand: {ds['contracted_demand']}/5  ·  Time-to-revenue: {ds['time_to_revenue']}/5",
            f"- Founder alignment: {ds['founder_alignment']}/5",
            f"- Margin / moat: {ds['margin_moat']}/5",
            f"- Size headroom: {ds['size_headroom']}/5",
            f"- Risk flags: {', '.join(r['risk_flags']) or 'none'}",
            "",
            f"{r.get('thesis','')}",
            "",
        ]

    pending = scores["data"].get("pending", [])
    if pending:
        lines += ["## Awaiting analysis", ""]
        lines += [f"- {p['ticker']} ({p['status']})" for p in pending]
        lines += [""]

    lines += [
        "---",
        "_Not investment advice. 10x hunting is a low-hit-rate, portfolio game;",
        "most candidates disappoint. Position sizing and diversification matter",
        "more than any single score._",
    ]

    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"report_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.md"
    out.write_text("\n".join(lines))
    return out


if __name__ == "__main__":
    path = render()
    print(f"Report written: {path}")
    print(path.read_text())
