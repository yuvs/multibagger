"""
State store — the backbone of the pipeline.

Agents never talk to each other directly. They read and write JSON
records here, each stamped with a UTC timestamp and a source. Downstream
agents check freshness before trusting upstream output.

Layout (all under state/):
    sectors.json            ranked sector watchlist  (Stage 1 output)
    universe.json           tickers tagged by sector (Stage 1/2 input)
    shortlist.json          passed numeric gates     (Stage 2 output)
    analysis/<TICKER>.json  per-company scorecards    (Stage 3 output)
    reports/<ts>.md         rendered reports          (Stage 4 output)
"""

from __future__ import annotations
import json
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

STATE_DIR = Path(__file__).resolve().parent.parent / "state"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _wrap(payload: Any, source: str) -> dict:
    """Every record carries when it was written and by what."""
    return {
        "_meta": {
            "written_at": _utc_now_iso(),
            "source": source,
        },
        "data": payload,
    }


def write(name: str, payload: Any, source: str) -> Path:
    """Write a top-level state record (e.g. 'sectors', 'shortlist')."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    path = STATE_DIR / f"{name}.json"
    with open(path, "w") as f:
        json.dump(_wrap(payload, source), f, indent=2)
    return path


def read(name: str) -> dict | None:
    """Read a record. Returns the full wrapper {_meta, data} or None."""
    path = STATE_DIR / f"{name}.json"
    if not path.exists():
        return None
    with open(path) as f:
        return json.load(f)


def write_analysis(ticker: str, payload: Any, source: str) -> Path:
    """Write a per-company scorecard under state/analysis/."""
    adir = STATE_DIR / "analysis"
    adir.mkdir(parents=True, exist_ok=True)
    path = adir / f"{ticker.upper()}.json"
    with open(path, "w") as f:
        json.dump(_wrap(payload, source), f, indent=2)
    return path


def read_analysis(ticker: str) -> dict | None:
    path = STATE_DIR / "analysis" / f"{ticker.upper()}.json"
    if not path.exists():
        return None
    with open(path) as f:
        return json.load(f)


def age_days(record: dict | None) -> float | None:
    """How old is a record, in days? None if missing."""
    if not record or "_meta" not in record:
        return None
    written = datetime.fromisoformat(record["_meta"]["written_at"])
    return (datetime.now(timezone.utc) - written).total_seconds() / 86400


def is_fresh(record: dict | None, max_age_days: float) -> bool:
    """Freshness gate. Missing or stale -> False."""
    a = age_days(record)
    return a is not None and a <= max_age_days


def require_fresh(name: str, max_age_days: float) -> dict:
    """
    Read a record and refuse to proceed if it's missing or stale.
    This is how downstream agents avoid acting on garbage.
    """
    rec = read(name)
    if rec is None:
        raise StaleStateError(f"'{name}' has never been produced. Run its agent first.")
    a = age_days(rec)
    if a > max_age_days:
        raise StaleStateError(
            f"'{name}' is {a:.1f} days old (max {max_age_days}). "
            f"Re-run its agent before continuing."
        )
    return rec


class StaleStateError(RuntimeError):
    """Raised when an agent is asked to run on stale or missing upstream data."""
