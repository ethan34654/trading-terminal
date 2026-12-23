"""Volatility, beta, Sharpe ratio and Sortino ratio of today's holdings over the past year.

The account itself is too new to measure, so this asks how today's mix of stocks would have moved over the past year.
It isn't what the account did. Prices are adjusted for splits and dividends, and only finished trading days count.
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

import currencies
import portfolios
from dcf import treasury_yield
from performance import MARKET_TIME
from suggest import RETRY_SECONDS

ROOT = Path(__file__).parent
FUND = "SPY"    # tracks the S&P 500. Unlike the index ^GSPC, its adjusted prices count dividends, as the stocks' do
YEAR = 252      # trading days
MOST_LEFT_OUT = 0.25    # of the money in stocks. With more than this unmeasured, the result would be about another account

kept = {}            # symbol -> (New York date, closes). Finished days don't change until the next one is finished
failed = {}          # symbol -> time, so an outage isn't hammered every 3 minutes
loading = Lock()     # two requests share one round of downloads


def load(symbol):
    """Two years of closes in the stock's own currency, up to the last finished trading day, or None if Yahoo doesn't answer."""
    today = datetime.now(MARKET_TIME).date()
    if symbol in kept and kept[symbol][0] == today:
        return kept[symbol][1]
    if time.time() - failed.get(symbol, 0) < RETRY_SECONDS:
        return None
    try:
        start = pd.Timestamp(today) - pd.DateOffset(years=2, days=20)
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


def daily_returns(symbols):
    """Daily returns in the portfolio's currency on the S&P 500's trading days, one column per stock and FUND, and why other stocks are missing.

    Every column covers the past year. The year before that is empty (NaN) for a stock that is too new.
    """
    names = list(dict.fromkeys([FUND, *symbols]))
    with loading, ThreadPoolExecutor(4) as pool:
        loaded = dict(zip(names, pool.map(load, names)))
    market = loaded.pop(FUND)
    if market is None or len(market) <= YEAR:
        raise HTTPException(502, "Yahoo didn't send enough past prices. Try again in 15 minutes.")
    days = market.index
    columns, left_out = {FUND: market}, {}
    for symbol, closes in loaded.items():
        if closes is None:
            left_out[symbol] = "Yahoo had no past prices for it"
        elif closes.index[0] > days[-YEAR - 1]:
            left_out[symbol] = "it has less than a year of prices"
        elif days[-1] - closes.index[-1] > pd.Timedelta(days=7):
            left_out[symbol] = "it has no recent prices"
        else:
            columns[symbol] = closes
    prices = pd.DataFrame(currencies.convert_closes({s: c.reindex(days, method="ffill") for s, c in columns.items()}, portfolios.current().currency))
    return prices.pct_change(fill_method=None).iloc[1:], left_out


def latest_price(symbol):
    """The last close that load found, in the portfolio's currency."""
    closes = kept[symbol][1]
    return float(closes.iloc[-1]) * currencies.rate(currencies.currency_of(symbol), portfolios.current().currency, closes.index[-1].strftime("%Y-%m-%d"))


def volatility(returns):
    """How much a year's return typically varies: the standard deviation of daily returns, scaled to a year."""
    return float(np.std(returns, ddof=1) * YEAR ** 0.5)


def beta(returns, market):
    return float(np.cov(returns, market)[0, 1] / np.var(market, ddof=1))


def sharpe(returns, risk_free):
    """The yearly return above the risk-free rate, per unit of volatility. None if the price never moved."""
    spread = volatility(returns)
    return float((np.mean(returns) * YEAR - risk_free) / spread) if spread > 1e-9 else None


def sortino(returns, risk_free):
    """Like the Sharpe ratio, but only the days below the risk-free rate count as risk. None if there were none."""
    below = np.minimum(np.asarray(returns) - risk_free / YEAR, 0)
    spread = float(np.sqrt(np.mean(below ** 2)) * YEAR ** 0.5)
    return float((np.mean(returns) * YEAR - risk_free) / spread) if spread > 1e-9 else None


def measure(holdings, total):
    """holdings: app.py's, with at least one stock. total: the whole account, cash included."""
    returns, left_out = daily_returns([h["symbol"] for h in holdings])
    past = returns.tail(YEAR)
    market = past[FUND]
    risk_free, risk_free_day = treasury_yield()

    def row(r):
        return {"volatility": volatility(r), "beta": beta(r, market), "sharpe": sharpe(r, risk_free),
                "sortino": sortino(r, risk_free)}

    invested = sum(h["value"] for h in holdings)
    measured = {h["symbol"]: h["value"] for h in holdings if h["symbol"] not in left_out}
    result = {
        "from": past.index[0].strftime("%Y-%m-%d"), "to": past.index[-1].strftime("%Y-%m-%d"),
        "risk_free": risk_free, "risk_free_day": risk_free_day, "total": total, "left_out": left_out,
        "market": row(market), "stocks": [{"symbol": s, **row(past[s])} for s in sorted(measured, key=lambda s: -measured[s])],
        "together": None, "account": None,
    }
    if sum(measured.values()) >= invested * (1 - MOST_LEFT_OUT):
        # Today's weights every day. The stocks left out count as if their money were spread over the others.
        weights = pd.Series(measured) / sum(measured.values())
        together = past[weights.index] @ weights
        account = together * (invested / total)    # cash doesn't move
        result["together"] = row(together)
        result["account"] = {"volatility": volatility(account), "beta": beta(account, market)}
    return result


def metrics_router(portfolio):
    """portfolio: app.py's, passed in because app.py imports this file."""
    router = APIRouter()

    @router.get("/metrics.js")
    def script():
        return FileResponse(ROOT / "metrics.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/metrics")
    def metrics():
        account = portfolio()
        return measure(account["holdings"], account["total"]) if account["holdings"] else {"stocks": []}

    return router
