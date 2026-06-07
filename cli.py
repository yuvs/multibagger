"""
CLI — ingest results from manual (Max-plan) LLM runs.

When llm_runtime.mode == "max", Stages 1 and 3 print a prompt for you to run
in the Claude app or Claude Code. You then paste the JSON reply back in:

    # Stage 1 (sector scout): paste JSON, end with Ctrl-D
    python cli.py ingest stage1

    # Stage 3 (one company): specify the ticker
    python cli.py ingest stage3 EOSE

The JSON is validated against the expected shape before it's stored.
"""

from __future__ import annotations
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import state

STAGE1_KEYS = {"selected_subsector", "candidate_universe", "subsectors_ranked"}
STAGE3_KEYS = {"ticker", "dimension_scores", "qualitative_flags"}
DIM_KEYS = {"sector_growth", "contracted_demand", "time_to_revenue",
            "founder_alignment", "margin_moat", "size_headroom"}


def _read_stdin_json() -> dict:
    print("Paste JSON, then Ctrl-D (Unix) / Ctrl-Z+Enter (Windows):", file=sys.stderr)
    raw = sys.stdin.read()
    start, end = raw.find("{"), raw.rfind("}")
    return json.loads(raw[start:end + 1])


def ingest_stage1():
    data = _read_stdin_json()
    missing = STAGE1_KEYS - data.keys()
    if missing:
        sys.exit(f"Stage 1 JSON missing keys: {missing}")
    state.write("sectors", data, source="stage1_manual")
    universe = [{"ticker": c["ticker"], "sector": data["selected_subsector"]}
                for c in data["candidate_universe"] if c.get("public")]
    state.write("universe", universe, source="stage1_manual")
    print(f"Stored sectors + {len(universe)} candidate tickers.")


def ingest_stage3(ticker: str):
    data = _read_stdin_json()
    missing = STAGE3_KEYS - data.keys()
    if missing:
        sys.exit(f"Stage 3 JSON missing keys: {missing}")
    dmissing = DIM_KEYS - data["dimension_scores"].keys()
    if dmissing:
        sys.exit(f"dimension_scores missing: {dmissing}")
    state.write_analysis(ticker, data, source="stage3_manual")
    print(f"Stored analysis for {ticker}.")


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "ingest":
        print(__doc__); sys.exit(0)
    stage = sys.argv[2]
    if stage == "stage1":
        ingest_stage1()
    elif stage == "stage3":
        if len(sys.argv) < 4:
            sys.exit("Usage: python cli.py ingest stage3 TICKER")
        ingest_stage3(sys.argv[3].upper())
    else:
        sys.exit(f"unknown stage {stage}")
