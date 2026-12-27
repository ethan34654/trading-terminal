"""Seasonality: how a stock did in each month of the year, over as many years as it has prices.

A few years prove nothing about a month, so every month says how many years are behind it. With twelve months to look at,
one of them always looks special, so a test tells how easily luck alone would make the months as different as they were.
"""
import pandas as pd
from fastapi import APIRouter, HTTPException
from scipy.stats import friedmanchisquare

from backend.common.shared import add_script, clean, num
from backend.common.yahoo import OLD_PRICE_DAYS, finished_closes
from backend.portfolio.risk.metrics import today

ALL_YEARS = 40
CHOICES = (5, 10, 20, ALL_YEARS)
FEW_YEARS = 10       # with fewer, the page marks a month as weak evidence
TEST_YEARS = 5       # whole years that the test needs
LEAST_MONTHS = 12

router = APIRouter()


def by_month(closes):
    """The return of every whole month, and the one that isn't over yet as (its last day, return since the month before)."""
    ends = closes.resample("ME").last().ffill()
    moves = ends.pct_change(fill_method=None).dropna()
    last = closes.index[-1]
    # A month is over once its last weekday has a close. Around a holiday at its end that is a day or so later
    if last < last + pd.offsets.BMonthEnd(0):
        return moves.iloc[:-1], (last, float(moves.iloc[-1])) if len(moves) else None
    return moves, None


def table_of(moves):
    """Years down, months 1 to 12 across, empty where there was no whole month."""
    return pd.DataFrame({"year": moves.index.year, "month": moves.index.month, "move": moves.values}).pivot(
        index="year", columns="month", values="move").reindex(columns=range(1, 13))


def month(moves):
    """What one month did. moves: its returns by year."""
    moves = moves.dropna()
    if moves.empty:
        return {"years": 0}
    return {"years": len(moves), "up": int((moves > 0).sum()), "median": float(moves.median()), "average": float(moves.mean()),
            "low": float(moves.quantile(0.25)), "high": float(moves.quantile(0.75)),
            "best": {"year": int(moves.idxmax()), "move": float(moves.max())}, "worst": {"year": int(moves.idxmin()), "move": float(moves.min())}}


def luck(table):
    """How often months would differ this much if they were all alike: Friedman's test, or None with too few whole years.

    It ranks the months within each year, so neither one wild month nor a good year decides it.
    """
    whole = table.dropna()
    return num(friedmanchisquare(*(whole[m] for m in whole)).pvalue) if len(whole) >= TEST_YEARS else None


add_script(router, "trade/seasonality.js")


@router.get("/api/seasonality/{symbol}")
def seasonality(symbol: str, years: int = 20):
    symbol = clean(symbol)
    if years not in CHOICES:
        raise HTTPException(400, "Invalid number of years")
    now = today()
    # All of it at once, so that another choice needs no other download
    closes = finished_closes(symbol, now - pd.DateOffset(years=ALL_YEARS))
    if closes is None or closes.empty:
        raise HTTPException(502, f"Yahoo has no past prices for {symbol} right now. Try again in 15 minutes")
    moves, running = by_month(closes)
    ended = (now - closes.index[-1]).days > OLD_PRICE_DAYS
    # Whole years back from the newest whole month, so that every month has the same number of them
    chosen = moves[moves.index > moves.index[-1] - pd.DateOffset(years=years) + pd.DateOffset(days=5)] if len(moves) else moves
    if len(chosen) < LEAST_MONTHS:
        raise HTTPException(400, f"{symbol} has {len(chosen)} whole months of prices, and this needs at least {LEAST_MONTHS}")
    table = table_of(chosen)
    return {"symbol": symbol, "from": chosen.index[0].strftime("%Y-%m-%d"), "to": chosen.index[-1].strftime("%Y-%m-%d"),
            "months": [month(table[m]) for m in table], "few": FEW_YEARS, "luck": luck(table), "whole_years": len(table.dropna()),
            "running": None if running is None or ended else {"day": running[0].strftime("%Y-%m-%d"), "month": running[0].month, "move": running[1]},
            "years": [{"year": int(year), "moves": [num(v) for v in row]} for year, row in zip(table.index, table.values)][::-1]}
