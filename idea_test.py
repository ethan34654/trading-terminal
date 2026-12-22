"""Tests the price trend part of the stock idea rules on past prices.

Only the trend part can be tested. Yahoo gives today's profits, cash flow and debt, not what was known on a past day,
so using those would let the test see the future. The two trend checks, their cutoffs, the minimum score, the number of
ideas and the sector limit all come from suggest.py, so this follows any change made there.

Each decision uses closes up to the last trading day of a month and trades at the next day's open. Yahoo's adjusted
prices don't leak later dividends or splits into it: those scale all earlier prices alike, and the checks only compare
prices with each other. Nothing here reads or writes trades.db.
"""
import random
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

import numpy as np
import pandas as pd
import yfinance as yf
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from backtest import START, worst_drop
from suggest import CHECKS, COMPANIES, MAX_IDEAS, MAX_PER_SECTOR, MIN_SCORE

FUND = "SPY"    # tracks the S&P 500. Unlike the index ^GSPC, its adjusted prices count dividends, as the stocks' do
SECTORS = {     # Yahoo's names today, only used for the limit per sector
    "Technology": "AAPL MSFT NVDA AVGO CRM",
    "Communication Services": "GOOGL META NFLX VZ",
    "Consumer Cyclical": "AMZN HD MCD TJX",
    "Consumer Defensive": "COST WMT PG KO PEP",
    "Healthcare": "JNJ UNH LLY ABBV MRK",
    "Financial Services": "JPM V MA",
    "Industrials": "CAT DE UNP",
    "Energy": "XOM CVX",
    "Basic Materials": "LIN",
}
SECTOR = {symbol: name for name, symbols in SECTORS.items() for symbol in symbols.split()}
TREND = {key: (points, worst, best) for key, points, worst, best, *_ in CHECKS if key in ("year_change", "average_gap")}
MIN_CLOSES = 200         # as in suggest.py
TIE_ORDERS = 500
YEARS = (5, 10)
KEEP_SECONDS = 12 * 3600
MOST_MISSING = 3         # with more stocks missing than this, the result would be about a different list

router = APIRouter()
ROOT = Path(__file__).parent
kept = {}            # symbol -> (time, prices), so a second run or another period needs no new downloads
loading = Lock()     # two open tabs share one round of downloads


# ------------------------------------------------------------------ data
def load(symbol):
    """Daily open and close, adjusted for splits and dividends, long enough for every period. None if unavailable."""
    if symbol in kept and time.time() - kept[symbol][0] < KEEP_SECONDS:
        return kept[symbol][1]
    today = pd.Timestamp.now().normalize()
    start = today - pd.DateOffset(years=max(YEARS) + 1, days=40)    # a year of prices comes before the first decision
    try:
        data = yf.Ticker(symbol).history(start=start.strftime("%Y-%m-%d"), auto_adjust=True)[["Open", "Close"]].dropna()
        data.index = data.index.tz_localize(None).normalize()
        if data.empty or today - data.index[-1] > pd.Timedelta(days=10):
            return None
    except Exception:
        return None
    kept[symbol] = (time.time(), data)
    return data


# ------------------------------------------------------------------ rules
def trend_score(days, closes, day):
    """The trend checks out of 100 from closes up to and including day, or None if the stock can't be suggested."""
    end = np.searchsorted(days, np.datetime64(day), side="right")
    year = closes[np.searchsorted(days, np.datetime64(day - pd.DateOffset(years=1))):end]
    if len(year) < MIN_CLOSES or year[-1] <= year[-200:].mean():
        return None
    found = {"year_change": year[-1] / year[0] - 1, "average_gap": year[-50:].mean() / year[-200:].mean() - 1}
    earned = sum(points * max(0, min(1, (found[key] - worst) / (best - worst))) for key, (points, worst, best) in TREND.items())
    score = round(100 * earned / sum(points for points, _, _ in TREND.values()))
    return score if score >= MIN_SCORE else None


def pick(scores, order):
    """The highest scores within the sector limit. order settles equal scores."""
    picks, sectors = [], {}
    for symbol in sorted(scores, key=lambda s: (-scores[s], order[s])):
        if len(picks) < MAX_IDEAS and sectors.get(SECTOR[symbol], 0) < MAX_PER_SECTOR:
            picks.append(symbol)
            sectors[SECTOR[symbol]] = sectors.get(SECTOR[symbol], 0) + 1
    return picks


# ------------------------------------------------------------------ test
def simulate(plan, opens, closes):
    """Account value at each close. plan: {row: part of the account in each column}, traded at that row's open."""
    cash, shares, values = START, np.zeros(opens.shape[1]), []
    for row in range(min(plan), len(opens)):
        if row in plan:
            value = cash + shares @ opens[row]
            shares = np.divide(value * plan[row], opens[row], out=np.zeros_like(shares), where=plan[row] > 0)
            cash = value * (1 - plan[row].sum())
        values.append(float(cash + shares @ closes[row]))
    return values


def run(prices, years):
    """prices: {symbol: DataFrame with Open and Close by day}, with FUND and any number of the companies."""
    days = prices[FUND].index
    symbols = sorted(s for s in prices if s != FUND)
    columns = [*symbols, FUND]
    raw = pd.DataFrame({s: prices[s].Close for s in columns}).reindex(days)
    closes = raw.ffill()
    opens = pd.DataFrame({s: prices[s].Open for s in columns}).reindex(days).fillna(closes.shift()).fillna(0).to_numpy()
    listed = closes.shift().notna().to_numpy()    # had a price by the day before
    closes = closes.fillna(0).to_numpy()
    arrays = {s: (prices[s].index.to_numpy(), prices[s].Close.to_numpy()) for s in symbols}

    # The first trading day of each month, once the period has begun
    since = days[-1] - pd.DateOffset(years=years)
    rows = [i for i in range(1, len(days)) if days[i].month != days[i - 1].month and days[i] >= since]
    if not rows or days[rows[0]] - days[0] < pd.Timedelta(days=360):
        raise ValueError("Not enough past prices")
    scores = [{s: score for s in symbols if (score := trend_score(*arrays[s], days[i - 1])) is not None} for i in rows]

    def weights(chosen, part):
        return np.array([part if s in chosen else 0.0 for s in columns])

    def rule_weights(order):
        return [weights(pick(found, order), 1 / MAX_IDEAS) for found in scores]

    def equal(row):
        there = [s for s, ok in zip(columns, listed[row]) if ok and s != FUND]
        return weights(there, 1 / len(there))

    alphabet = {s: i for i, s in enumerate(symbols)}    # how suggest.py settles equal scores
    rule = rule_weights(alphabet)
    plans = {
        "rule": dict(zip(rows, rule)),
        "equal": {row: equal(row) for row in rows},
        "once": {rows[0]: equal(rows[0])},
        "sp500": {rows[0]: weights([FUND], 1.0)},
    }
    values = {name: simulate(plan, opens, closes) for name, plan in plans.items()}
    shown = days[rows[0]:]
    span = (shown[-1] - shown[0]).days / 365.25

    def by_year(v):
        ends = pd.Series(v, index=shown).groupby(shown.year).last()
        return (ends / ends.shift(fill_value=START) - 1).tolist()

    # Equal scores are common with only two checks, and then the alphabet decides. Other orders show how much that matters.
    growth = np.array([np.divide(opens[b] if b else closes[-1], opens[a], out=np.ones(len(columns)), where=opens[a] > 0)
                       for a, b in zip(rows, [*rows[1:], None])])
    dice = random.Random(1)
    finals, tied = [], np.zeros(len(rows), bool)
    for _ in range(TIE_ORDERS):
        other = rule_weights(dict(zip(symbols, dice.sample(range(len(symbols)), len(symbols)))))
        tied |= [bool((a != b).any()) for a, b in zip(rule, other)]
        finals.append(START * float(np.prod([1 - w.sum() + w @ g for w, g in zip(other, growth)])))
    low, high = np.percentile(finals, [5, 95]).tolist()

    picks = [[s for s, w in zip(columns, part) if w] for part in rule]
    new = [len(set(b) - set(a)) for a, b in zip(picks, picks[1:])]
    return {
        "start": START, "stocks": len(symbols), "slots": MAX_IDEAS, "per_sector": MAX_PER_SECTOR, "min_score": MIN_SCORE,
        "results": {name: {"final": v[-1], "yearly": (v[-1] / START) ** (1 / span) - 1, "worst_drop": worst_drop(v)}
                    for name, v in values.items()},
        "curve": [{"time": d.strftime("%Y-%m-%d"), "rule": a, "equal": b, "sp500": c}
                  for d, a, b, c in zip(shown, values["rule"], values["equal"], values["sp500"])],
        "years": [{"year": int(y), "rule": a, "equal": b, "sp500": c} for y, a, b, c in
                  zip(sorted(set(shown.year)), by_year(values["rule"]), by_year(values["equal"]), by_year(values["sp500"]))],
        "ties": {"months": int(tied.sum()), "orders": TIE_ORDERS, "low": low, "high": high,
                 "beat_sp500": float(np.mean([f > values["sp500"][-1] for f in finals])),
                 "beat_equal": float(np.mean([f > values["equal"][-1] for f in finals]))},
        "months": len(rows), "cash": float(np.mean([1 - w.sum() for w in rule])),
        "new_per_month": float(np.mean(new)) if new else 0.0,
        "picks": [{"date": days[i].strftime("%Y-%m-%d"), "stocks": [{"symbol": s, "score": found[s]} for s in
                   sorted(chosen, key=lambda s: (-found[s], s))]} for i, chosen, found in zip(rows, picks, scores)],
        "late": [s for s in symbols if not listed[rows[0]][columns.index(s)]],
    }


# ------------------------------------------------------------------ web
@router.get("/idea_test.js")
def script():
    return FileResponse(ROOT / "idea_test.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/api/idea-test")
def idea_test(years: int = 10):
    if years not in YEARS:
        raise HTTPException(400, "Invalid period")
    symbols = [FUND, *COMPANIES]
    with loading, ThreadPoolExecutor(4) as pool:
        prices = {s: data for s, data in zip(symbols, pool.map(load, symbols)) if data is not None}
    missing = [s for s in COMPANIES if s not in prices]
    if FUND not in prices or len(missing) > MOST_MISSING:
        raise HTTPException(502, "Yahoo didn't send enough past prices. Try again in 15 minutes. What did arrive is kept.")
    try:
        return {**run(prices, years), "missing": missing}
    except ValueError as e:
        raise HTTPException(502, str(e))
