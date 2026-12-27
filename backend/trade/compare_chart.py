"""Stocks, funds and indexes as lines that all start at 0% on the same day.

Uses the closes of finished days that yahoo.py keeps, so a stock is downloaded once a day however often the page asks.
"""
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from backend.common.shared import add_script, clean, written
from backend.common.yahoo import OLD_PRICE_DAYS, finished_closes
from backend.portfolio.risk.metrics import today

INDEXES = {    # Yahoo's name: (what the page calls it, whether it counts dividends)
    "^SP500TR": ("S&P 500 with dividends", True), "^GSPC": ("S&P 500", False), "^NDX": ("Nasdaq 100", False), "^IXIC": ("Nasdaq Composite", False),
    "^DJI": ("Dow Jones", False), "^RUT": ("Russell 2000, small US companies", False), "^GSPTSE": ("S&P/TSX, Canada", False),
    "^STOXX": ("STOXX Europe 600", False), "^GDAXI": ("DAX, Germany, with dividends", True), "^FTSE": ("FTSE 100, United Kingdom", False),
    "^N225": ("Nikkei 225, Japan", False), "^HSI": ("Hang Seng, Hong Kong", False)}
PERIODS = {"1mo": pd.DateOffset(months=1), "6mo": pd.DateOffset(months=6), "ytd": None, "1y": pd.DateOffset(years=1),
           "5y": pd.DateOffset(years=5), "10y": pd.DateOffset(years=10), "max": pd.DateOffset(years=40)}
MOST = 6                                 # as many as LINE_LOOKS on the page can tell apart
MARGIN = pd.DateOffset(days=10)          # so there is a close on or before the first day, even around holidays

router = APIRouter()


def first_day(period, now):
    return pd.Timestamp(now.year - 1, 12, 31) if period == "ytd" else now - PERIODS[period]


def together(closes, start):
    """Each one's return since the same day, as a table by day. closes: {symbol: closes by day}.

    That day is the last one up to start with a price for all of them, or the first such day after it. Where one market was
    closed, its last price stands.
    """
    table = pd.DataFrame(closes).sort_index().ffill().dropna()
    if table.empty:
        return table
    before = table[table.index <= start]
    table = table.loc[before.index[-1]:] if len(before) else table
    return table / table.iloc[0] - 1


def numbers(line):
    """The return, what that is per year if it took longer than one, and the biggest fall from a high."""
    worth, years = 1 + line, (line.index[-1] - line.index[0]).days / 365.25
    return {"return": float(line.iloc[-1]), "per_year": float(worth.iloc[-1] ** (1 / years) - 1) if years > 1.05 else None,
            "drop": float((worth / worth.cummax() - 1).min())}


add_script(router, "trade/compare_chart.js")


@router.get("/api/compare-chart/indexes")
def indexes():
    return {"indexes": {symbol: name for symbol, (name, _) in INDEXES.items()}, "most": MOST}


@router.get("/api/compare-chart")
def compare_chart(symbols: str = Query(max_length=200), period: str = "1y"):
    """The lines of up to MOST tickers with commas in between."""
    if period not in PERIODS:
        raise HTTPException(400, "Invalid period")
    wanted = list(dict.fromkeys(s if s in INDEXES else clean(s) for s in symbols.split(",") if s.strip()))
    if not 1 <= len(wanted) <= MOST:
        raise HTTPException(400, f"Pick 1 to {MOST} stocks or indexes")
    now = today()
    start = first_day(period, now)
    with ThreadPoolExecutor(MOST) as pool:
        found = dict(zip(wanted, pool.map(lambda s: finished_closes(s, start - MARGIN), wanted)))
    closes = {s: c for s, c in found.items() if c is not None and len(c)}
    missing = [s for s in wanted if s not in closes]
    if not closes:
        raise HTTPException(502, f"Yahoo has no prices for {', '.join(missing)} right now. Check the ticker, or try again in 15 minutes")
    lines = together(closes, start)
    if len(lines) < 2:
        raise HTTPException(400, "These don't have two days of prices in common yet")
    newest = max(c.index[-1] for c in closes.values())
    late = [s for s, c in closes.items() if (c.index[0] - start).days > OLD_PRICE_DAYS] if period != "max" else []
    return {"times": list(lines.index.strftime("%Y-%m-%d")), "lines": {s: lines[s].tolist() for s in lines},
            "rows": {s: numbers(lines[s]) for s in lines}, "missing": missing,
            "since": {s: written(closes[s].index[0]) for s in late},
            "ended": {s: written(c.index[-1]) for s, c in closes.items() if (newest - c.index[-1]).days > OLD_PRICE_DAYS},
            "without_dividends": [s for s in closes if s in INDEXES and not INDEXES[s][1]]}
