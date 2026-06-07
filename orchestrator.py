"""
Orchestrator — coordinates the four stages with freshness awareness.

It does NOT blindly run everything every time. It checks what's fresh and only
runs what's stale or triggered. The LLM stages (1 & 3) in 'max' mode print
prompts for you to run on your Max plan; the deterministic stages (2 & 4) run
inline.

Usage:
    python orchestrator.py sector "energy"   # full pipeline for a sector
    python orchestrator.py report            # just re-render from current state
    python orchestrator.py status            # show freshness of every stage
"""

from __future__ import annotations
import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parent))

import yaml
from core import state, llm
from core.report import render

CONFIG = yaml.safe_load(open(Path(__file__).resolve().parent / "config" / "config.yaml"))
MODE = CONFIG["llm_runtime"]["mode"]
TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%d")


def status():
    fr = CONFIG["freshness"]
    print("Pipeline status:")
    for name, maxage in (("sectors", fr["sectors_max_age_days"]),
                         ("shortlist", fr["universe_max_age_days"]),
                         ("scores", fr["company_analysis_max_age_days"])):
        rec = state.read(name)
        age = state.age_days(rec)
        tag = "missing" if age is None else (f"{age:.1f}d " + ("FRESH" if age <= maxage else "STALE"))
        print(f"  {name:<12} {tag}")


def run_stage1(sector: str):
    print(f"\n[Stage 1] Sector Scout — {sector}")
    result = llm.run_llm("stage1", MODE, target_sector=sector, today=TODAY)
    if result is None:
        print("\n(max mode) Run the prompt above, then ingest the JSON to continue.")
        return False
    state.write("sectors", result, source="stage1_sector_scout")
    # candidate_universe -> universe.json for Stage 2
    universe = [{"ticker": c["ticker"], "sector": result["selected_subsector"]}
                for c in result.get("candidate_universe", []) if c.get("public")]
    state.write("universe", universe, source="stage1_sector_scout")
    print(f"  wrote {len(universe)} candidate tickers")
    return True


def run_stage2():
    print("\n[Stage 2] Universe Filter (deterministic)")
    from agents.stage2_filter import run as filter_run
    out = filter_run()
    print(f"  {out['counts']['in']} -> {out['counts']['shortlisted']} shortlisted")
    return [r["ticker"] for r in out["shortlist"]], out["shortlist"]


def run_stage3(shortlist_rows):
    print("\n[Stage 3] Company Analyst")
    all_done = True
    for row in shortlist_rows:
        tk = row["ticker"]
        if state.is_fresh(state.read_analysis(tk), CONFIG["freshness"]["company_analysis_max_age_days"]):
            print(f"  {tk}: fresh, skipping")
            continue
        result = llm.run_llm("stage3", MODE, ticker=tk, sector=row.get("sector", ""), today=TODAY)
        if result is None:
            all_done = False  # max mode: waiting on manual run
        else:
            state.write_analysis(tk, result, source="stage3_company_analyst")
            print(f"  {tk}: analyzed")
    return all_done


def run_stage4():
    print("\n[Stage 4] Scorer + quality overlay (deterministic)")
    from agents.stage4_scorer import run as score_run
    out = score_run()
    print(f"  scored {len(out['ranked'])}, pending {len(out['pending'])}")


def full(sector: str):
    if not run_stage1(sector):
        return
    _, shortlist_rows = run_stage2()
    if not run_stage3(shortlist_rows):
        print("\n(max mode) Run the Stage 3 prompts above, ingest them, then: python orchestrator.py report")
        return
    run_stage4()
    path = render()
    print(f"\nReport: {path}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(0)
    cmd = sys.argv[1]
    if cmd == "status":
        status()
    elif cmd == "report":
        print(f"Report: {render()}")
    elif cmd == "sector" and len(sys.argv) > 2:
        full(sys.argv[2])
    else:
        print(__doc__)
