"""
Data layer — yfinance adapter.

Fetches the numeric facts Stage 2 (filter) and Stage 4 (quality overlay)
need. yfinance is free and covers prices + basic fundamentals; it does NOT
reliably cover forward estimates, backlog, RPO, or related-party detail —
those are qualitative and come from the Stage 3 LLM agent instead.

This adapter is intentionally thin and provider-agnostic in shape: every
function returns plain Python. Swap yfinance for a paid provider later by
reimplementing these functions and nothing else changes.

Install:  pip install yfinance
"""

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Optional


@dataclass
class Fundamentals:
    ticker: str
    price: Optional[float] = None
    market_cap: Optional[float] = None
    revenue_ttm: Optional[float] = None
    revenue_growth_yoy: Optional[float] = None     # backward-looking; a floor, not the thesis
    gross_margin: Optional[float] = None
    total_debt: Optional[float] = None
    total_cash: Optional[float] = None
    shares_outstanding: Optional[float] = None
    shares_outstanding_prior: Optional[float] = None  # for dilution flag (best-effort)
    fetched_ok: bool = False
    note: str = ""

    @property
    def net_debt(self) -> Optional[float]:
        if self.total_debt is None or self.total_cash is None:
            return None
        return self.total_debt - self.total_cash

    @property
    def liquidity(self) -> Optional[float]:
        return self.total_cash

    @property
    def net_debt_to_liquidity(self) -> Optional[float]:
        if self.net_debt is None or not self.liquidity:
            return None
        return self.net_debt / self.liquidity

    @property
    def share_count_yoy_growth(self) -> Optional[float]:
        if not self.shares_outstanding or not self.shares_outstanding_prior:
            return None
        return (self.shares_outstanding - self.shares_outstanding_prior) / self.shares_outstanding_prior

    def to_dict(self) -> dict:
        d = asdict(self)
        d["net_debt"] = self.net_debt
        d["net_debt_to_liquidity"] = self.net_debt_to_liquidity
        d["share_count_yoy_growth"] = self.share_count_yoy_growth
        return d


def fetch_fundamentals(ticker: str) -> Fundamentals:
    """
    Pull what yfinance can give us. Degrades gracefully: any field it
    can't supply stays None and the name is still usable (Stage 3 fills
    qualitative gaps). Never raises on a single bad ticker.
    """
    f = Fundamentals(ticker=ticker.upper())
    try:
        import yfinance as yf
    except ImportError:
        f.note = "yfinance not installed (pip install yfinance)"
        return f

    try:
        t = yf.Ticker(ticker)
        info = t.info or {}
        f.price = info.get("currentPrice") or info.get("regularMarketPrice")
        f.market_cap = info.get("marketCap")
        f.revenue_ttm = info.get("totalRevenue")
        f.revenue_growth_yoy = info.get("revenueGrowth")
        f.gross_margin = info.get("grossMargins")
        f.total_debt = info.get("totalDebt")
        f.total_cash = info.get("totalCash")
        f.shares_outstanding = info.get("sharesOutstanding")
        # Prior share count: best-effort from balance sheet history
        try:
            bs = t.get_shares_full(start=None)
            if bs is not None and len(bs) > 1:
                f.shares_outstanding_prior = float(bs.iloc[0])
        except Exception:
            pass
        f.fetched_ok = f.market_cap is not None
        if not f.fetched_ok:
            f.note = "no market cap returned; ticker may be delisted or wrong"
    except Exception as e:  # noqa: BLE001 — one bad ticker must not kill the batch
        f.note = f"fetch error: {e}"
    return f


def fetch_many(tickers: list[str]) -> dict[str, Fundamentals]:
    return {t.upper(): fetch_fundamentals(t) for t in tickers}
