"""Suggests how to split the money in stocks so that the mix swings less. It never places a trade.

It looks for the lowest volatility and ignores past returns, because those say little about future ones. How stocks
move, and move together, is steadier over time but still an estimate. So the estimate is pulled towards a plain average
(Ledoit and Wolf's shrinkage), and no stock can take more than a set part.

The mix always looks good on the prices it was chosen from. The fair check picks a mix from the year before, then
measures it on the past year, which it hasn't seen.
"""
from contextlib import closing
from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from backtest import START, worst_drop
from metrics import FUND, YEAR, beta, daily_returns, kept, volatility

ROOT = Path(__file__).parent
MIN_STOCKS = 3
MOST, MOST_WITH_FEW = 0.25, 0.40    # of the money in stocks in one stock. With few stocks, 25% leaves no choice
FEW = 6                             # fewer stocks than this is few
LEAST = 0.02                        # a smaller part isn't worth owning, so it becomes zero


def covariance(returns):
    """Ledoit and Wolf's (2004) estimate: the sample covariance, pulled towards equal variances and no correlation."""
    x = returns - returns.mean(axis=0)
    days, n = x.shape
    sample = x.T @ x / days
    target = np.eye(n) * np.trace(sample) / n
    distance = ((sample - target) ** 2).sum()
    noise = (((x ** 2).T @ (x ** 2)) / days - sample ** 2).sum() / days
    part = min(1, noise / distance) if distance > 0 else 0
    return part * target + (1 - part) * sample


def steadiest(cov, most):
    """The weights with the lowest variance that add up to 1, with none below 0 or above most."""
    n = len(cov)
    w = np.full(n, 1 / n)
    for _ in range(100_000):
        slope = cov @ w
        add = np.argmin(np.where(w < most - 1e-12, slope, np.inf))
        cut = np.argmax(np.where(w > 1e-12, slope, -np.inf))
        gap = slope[cut] - slope[add]
        if gap <= 1e-8 * (w @ slope):    # no pair of stocks is left where moving money helps
            break
        curve = cov[add, add] + cov[cut, cut] - 2 * cov[add, cut]
        step = min(gap / curve if curve > 0 else np.inf, most - w[add], w[cut])
        w[add] += step
        w[cut] -= step
    return w


def choose(returns):
    """Weights for each column of daily returns, with parts too small to matter left out."""
    n = returns.shape[1]
    most = limit(n)
    cov = covariance(returns)
    keep = np.arange(n)
    while True:
        w = steadiest(cov[np.ix_(keep, keep)], most)
        big = w >= LEAST
        if big.all():
            break
        keep = keep[big]
    weights = np.zeros(n)
    weights[keep] = w
    return weights


def limit(n):
    return MOST if n >= FEW else MOST_WITH_FEW


def optimize(holdings, watched):
    """holdings: app.py's. watched: symbols to consider as well."""
    held = {h["symbol"]: h for h in holdings}
    symbols = list(dict.fromkeys([*held, *watched]))
    if len(symbols) < MIN_STOCKS:
        return {"too_few": len(symbols), "min_stocks": MIN_STOCKS, "left_out": {}}
    returns, left_out = daily_returns(symbols)
    symbols = [s for s in symbols if s not in left_out]
    if len(symbols) < MIN_STOCKS:
        return {"too_few": len(symbols), "min_stocks": MIN_STOCKS, "left_out": left_out}

    past = returns.tail(YEAR)
    market = past[FUND].to_numpy()
    seen = past[symbols].to_numpy()
    before = returns[symbols].iloc[-2 * YEAR:-YEAR].dropna(axis=1)    # drops stocks that are too new for the check

    def row(weights):
        r = seen @ weights
        return {"volatility": volatility(r), "beta": beta(r, market), "worst_drop": worst_drop([START, *(START * np.cumprod(1 + r))])}

    def stock(symbol, weight):
        """The weights now and in the suggestion, and the whole shares to buy or sell to get there."""
        h = held.get(symbol)
        price = h["price"] if h else float(kept[symbol][1].iloc[-1])
        owned = h["qty"] if h else 0
        return {"symbol": symbol, "current": owned * price / invested if invested else None, "suggested": float(weight),
                "volatility": volatility(past[symbol]), "owned": owned,
                "shares": round(weight * invested / price) - owned if invested else None, "price": price}

    n = len(symbols)
    values = np.array([held[s]["value"] if s in held else 0.0 for s in symbols])
    invested = float(values.sum())
    suggested = choose(seen)
    mixes = {"suggested": row(suggested), "equal": row(np.full(n, 1 / n))}
    if invested:
        mixes["current"] = row(values / invested)
    if len(before) == YEAR and before.shape[1] == n:
        mixes["check"] = row(choose(before.to_numpy()))
    stocks = [stock(s, w) for s, w in zip(symbols, suggested)]
    stocks.sort(key=lambda s: (-s["suggested"], -(s["current"] or 0), s["symbol"]))
    return {
        "from": past.index[0].strftime("%Y-%m-%d"), "to": past.index[-1].strftime("%Y-%m-%d"),
        "invested": invested, "limit": limit(n), "least": LEAST, "mixes": mixes, "stocks": stocks, "left_out": left_out,
        "too_new": [s for s in symbols if s not in before.columns],
    }


def optimize_router(portfolio, connect):
    """portfolio and connect: app.py's, passed in because app.py imports this file."""
    router = APIRouter()

    @router.get("/optimize.js")
    def script():
        return FileResponse(ROOT / "optimize.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/optimize")
    def suggest_mix(stocks: str = "all"):
        if stocks not in ("all", "owned"):
            raise HTTPException(400, "Invalid choice of stocks")
        watched = []
        if stocks == "all":
            with closing(connect()) as con:
                watched = [s for (s,) in con.execute("SELECT symbol FROM watchlist ORDER BY id")]
        return optimize(portfolio()["holdings"], watched)

    return router
