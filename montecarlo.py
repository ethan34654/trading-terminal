"""Monte Carlo simulator: thousands of possible futures for the account, made from its stocks' past prices.

Each simulated month is a run of 21 real trading days picked at random. All stocks take the same days, so how much they
swing, how they move together and how bad their worst days are all come from what really happened.

What nobody knows is the average return to come. So every run is done twice on the same random months: once with the past
average, and once with an ordinary one, which is a safe rate plus a premium for the risk (the DCF's assumptions).
"""
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from threading import Lock

import numpy as np
import pandas as pd
import yfinance as yf
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import currencies
import portfolios
from dcf import EQUITY_PREMIUM, treasury_yield
from metrics import FUND, MOST_LEFT_OUT, YEAR, beta, volatility
from performance import MARKET_TIME
from suggest import RETRY_SECONDS

ROOT = Path(__file__).parent
RUNS = 10_000
MONTH = 21            # trading days
PAST_YEARS = 10
BANDS = (5, 25, 50, 75, 95)
BARS = 24             # in the chart of end values, about
SEED = 7              # the same inputs give the same answer

kept = {}             # symbol -> (New York date, closes). Finished days don't change until the next one is finished
failed = {}           # symbol -> time
loading = Lock()


# ------------------------------------------------------------------ past prices
def load(symbol):
    """Ten years of closes up to the last finished trading day, or None if Yahoo doesn't answer."""
    today = datetime.now(MARKET_TIME).date()
    if symbol in kept and kept[symbol][0] == today:
        return kept[symbol][1]
    if time.time() - failed.get(symbol, 0) < RETRY_SECONDS:
        return None
    try:
        start = pd.Timestamp(today) - pd.DateOffset(years=PAST_YEARS)
        ticker = yf.Ticker(symbol)
        closes = ticker.history(start=start.strftime("%Y-%m-%d"), auto_adjust=True)["Close"].dropna()
        closes.index = closes.index.tz_localize(None).normalize()
        closes = closes[closes.index < pd.Timestamp(today)]
        if closes.empty:
            raise ValueError("no prices")
        closes /= currencies.learn(symbol, ticker.history_metadata["currency"])[1]
    except Exception:
        failed[symbol] = time.time()
        return None
    kept[symbol] = (today, closes)
    return closes


def past_returns(symbols):
    """Daily returns in the portfolio's currency for the days all stocks have, why others are missing, and the stock that starts latest."""
    names = list(dict.fromkeys([FUND, *symbols]))
    with loading, ThreadPoolExecutor(4) as pool:
        loaded = dict(zip(names, pool.map(load, names)))
    market = loaded[FUND]
    if market is None or len(market) <= YEAR:
        raise HTTPException(502, "Yahoo didn't send enough past prices. Try again in 15 minutes.")
    days, columns, left_out = market.index, {FUND: market}, {}
    for symbol in symbols:
        closes = loaded[symbol]
        if closes is None:
            left_out[symbol] = "Yahoo had no past prices for it"
        elif closes.index[0] > days[-YEAR - 1]:
            left_out[symbol] = "it has less than a year of prices"
        elif days[-1] - closes.index[-1] > pd.Timedelta(days=7):
            left_out[symbol] = "it has no recent prices"
        else:
            columns[symbol] = closes
    newest = max(columns, key=lambda s: columns[s].index[0])
    prices = pd.DataFrame(currencies.convert_closes({s: c.reindex(days, method="ffill") for s, c in columns.items()}, portfolios.current().currency)).dropna()
    limited_by = newest if columns[newest].index[0] > days[0] + pd.Timedelta(days=7) else None
    returns = prices.pct_change(fill_method=None).iloc[1:]
    returns.attrs["first_close"] = prices.index[0]    # the day the first return counts from
    return returns, left_out, limited_by


# ------------------------------------------------------------------ simulation
def simulate(daily, start, monthly, months, runs=RUNS, seed=SEED):
    """The value after each month in each run, and each run's biggest drop.

    daily: past daily returns of the whole account. monthly: money added at the end of each month.
    Drops follow the growth and not the value, so added money doesn't hide a loss.
    """
    rng = np.random.default_rng(seed)
    around = np.concatenate([daily, daily[:MONTH - 1]])    # wraps, so every past day is equally likely
    steps = np.lib.stride_tricks.sliding_window_view(np.log1p(around), MONTH).cumsum(axis=1)
    # For a month starting on each past day: its growth, its high and low so far, and the worst fall inside it
    ends, highs, lows = steps[:, -1], steps.max(axis=1), steps.min(axis=1)
    inside = (steps - np.maximum(np.maximum.accumulate(steps, axis=1), 0)).min(axis=1)

    values = np.empty((months + 1, runs))
    values[0] = start
    level, high, drop = np.zeros(runs), np.zeros(runs), np.zeros(runs)
    for month in range(1, months + 1):
        pick = rng.integers(len(daily), size=runs)
        # The low is compared with highs from before this month, and inside covers highs made during it
        drop = np.minimum(drop, np.minimum(level + lows[pick] - high, inside[pick]))
        high = np.maximum(high, level + highs[pick])
        level += ends[pick]
        values[month] = values[month - 1] * np.exp(ends[pick]) + monthly
    return values, 1 - np.exp(drop)


def bars(end):
    """Counts of the end values in even steps. The highest 2.5% share the last bar, or they would squash the rest."""
    low, high = end.min(), np.quantile(end, 0.975)
    raw = max((high - low) / BARS, 1e-9)
    size = 10 ** np.floor(np.log10(raw))
    width = next(size * m for m in (1, 2, 2.5, 5, 10) if size * m >= raw)
    first = np.floor(low / width)
    count = max(int(np.ceil(high / width) - first), 1)
    place = np.minimum(np.floor(end / width) - first, count).astype(int)
    counts = np.bincount(place, minlength=count + 1)
    return {"from": float(first * width), "width": float(width), "parts": (counts / len(end)).tolist()}


def describe(values, drops, put_in, target):
    end = values[-1]
    low = np.quantile(end, 0.05)
    return {
        "reach": float(np.mean(end >= target)), "lose": float(np.mean(end < put_in)),
        "end": {str(p): float(v) for p, v in zip(BANDS, np.percentile(end, BANDS))},
        "bad_loss": float(put_in - low),    # negative if even a bad run makes money
        "drop": {"typical": float(np.median(drops)), "bad": float(np.quantile(drops, 0.95))},
        "bands": {str(p): row.tolist() for p, row in zip(BANDS, np.percentile(values, BANDS, axis=1))},
        "bars": bars(end),
    }


def forecast(holdings, total, target, years, monthly):
    returns, left_out, limited_by = past_returns([h["symbol"] for h in holdings])
    invested = sum(h["value"] for h in holdings)
    measured = {h["symbol"]: h["value"] for h in holdings if h["symbol"] not in left_out}
    if sum(measured.values()) < invested * (1 - MOST_LEFT_OUT):
        raise HTTPException(400, "Too much of your money is in stocks that can't be simulated: " +
                            "; ".join(f"{s}, because {why}" for s, why in left_out.items()))
    # Today's percentages throughout. Money in stocks left out counts as if it were spread over the others.
    weights = pd.Series(measured) / sum(measured.values())
    in_stocks = min(invested / total, 1)
    stocks = (returns[weights.index] @ weights).to_numpy()
    account = stocks * in_stocks    # cash earns nothing in this app
    risk_free, _ = treasury_yield()
    stock_beta = beta(stocks, returns[FUND].to_numpy())
    averages = {"past": float(account.mean() * YEAR), "ordinary": float((risk_free + stock_beta * EQUITY_PREMIUM) * in_stocks)}
    months = years * 12
    put_in = total + monthly * months
    result = {
        "from": returns.index[0].strftime("%Y-%m-%d"), "to": returns.index[-1].strftime("%Y-%m-%d"), "limited_by": limited_by,
        "left_out": left_out, "runs": RUNS, "years": years, "monthly": monthly, "start": total, "put_in": put_in, "target": target,
        "in_stocks": in_stocks, "volatility": volatility(account), "beta": stock_beta, "risk_free": risk_free, "premium": EQUITY_PREMIUM,
        "cases": {},
    }
    for name, average in averages.items():
        moved = np.maximum(account - account.mean() + average / YEAR, -0.99)
        result["cases"][name] = {"average": average, **describe(*simulate(moved, total, monthly, months), put_in, target)}
    return result


# ------------------------------------------------------------------ web
class Plan(BaseModel):
    target: float = Field(gt=0, le=1e12)
    years: int = Field(ge=1, le=30)
    monthly: float = Field(ge=0, le=1e7)


def montecarlo_router(portfolio):
    """portfolio: app.py's, passed in because app.py imports this file."""
    router = APIRouter()

    @router.get("/montecarlo.js")
    def script():
        return FileResponse(ROOT / "montecarlo.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.post("/api/montecarlo")
    def montecarlo(plan: Plan):
        account = portfolio()
        if not account["holdings"]:
            raise HTTPException(400, "You don't own any stocks, so there is nothing to simulate yet. Buy one first.")
        return forecast(account["holdings"], account["total"], plan.target, plan.years, plan.monthly)

    return router
