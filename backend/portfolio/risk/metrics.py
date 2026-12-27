"""Volatility, beta, Sharpe ratio and Sortino ratio of today's holdings over the past year.

The account itself is too new to measure, so this asks how today's mix of stocks would have moved over the past year.
It isn't what the account did. Prices are adjusted for splits and dividends, and only finished trading days count.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException

from backend.common import currencies
from backend.common import short_rate
from backend.common.shared import add_script
from backend.common.yahoo import OLD_PRICE_DAYS, finished_closes
from backend.portfolio import portfolios
from backend.portfolio.performance import MARKET_TIME
from backend.portfolio.risk.risk_positions import add_returns, described, everything, others, shares, underlying
from backend.trails import risk as how, traced

FUND = "SPY"    # tracks the S&P 500. Unlike the index ^GSPC, its adjusted prices count dividends, as the stocks' do
YEAR = 252      # trading days
MOST_LEFT_OUT = 0.25    # of the money in stocks. With more than this unmeasured, the result would be about another account

HISTORY = pd.DateOffset(years=2, days=20)


def today():
    return pd.Timestamp(datetime.now(MARKET_TIME).date())


def load(symbol):
    """Two years of closes in the stock's own currency, up to the last finished trading day, or None if Yahoo doesn't answer."""
    return finished_closes(symbol, today() - HISTORY)


def why_left_out(closes, days):
    """Why a stock's past prices can't be used next to the S&P 500's trading days, or None if they can."""
    if closes is None or closes.empty:
        return "Yahoo had no past prices for it"
    if closes.index[0] > days[-YEAR - 1]:
        return "it has less than a year of prices"
    if days[-1] - closes.index[-1] > pd.Timedelta(days=OLD_PRICE_DAYS):
        return "it has no recent prices"
    return None


def daily_returns(symbols):
    """Daily returns in the portfolio's currency on the S&P 500's trading days, one column per stock and FUND, and why other stocks are missing.

    Every column covers the past year. The year before that is empty (NaN) for a stock that is too new.
    """
    names = list(dict.fromkeys([FUND, *symbols]))
    with ThreadPoolExecutor(4) as pool:
        loaded = dict(zip(names, pool.map(load, names)))
    market = loaded.pop(FUND)
    if market is None or len(market) <= YEAR:
        raise HTTPException(502, "Yahoo didn't send enough past prices. Try again in 15 minutes.")
    days = market.index
    columns, left_out = {FUND: market}, {}
    for symbol, closes in loaded.items():
        if why := why_left_out(closes, days):
            left_out[symbol] = why
        else:
            columns[symbol] = closes
    prices = pd.DataFrame(currencies.convert_closes({s: c.reindex(days, method="ffill") for s, c in columns.items()}, portfolios.current().currency))
    return prices.pct_change(fill_method=None).iloc[1:], left_out


def latest_price(symbol):
    """The last finished close, in the portfolio's currency."""
    closes = load(symbol)
    if closes is None or closes.empty:
        raise HTTPException(502, f"Yahoo didn't send prices for {symbol}. Try again in 15 minutes.")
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
    """holdings: app.py's, with the other positions of risk_positions.py behind them and at least one of either. total: the whole account, cash included."""
    if total <= 0:
        raise HTTPException(400, "Your account has no money left, so its risk can't be measured")
    more, holdings = others(holdings), shares(holdings)
    returns, missing = daily_returns(list(dict.fromkeys([*(h["symbol"] for h in holdings), *underlying(more)])))
    left_out = {h["symbol"]: missing[h["symbol"]] for h in holdings if h["symbol"] in missing}
    past = add_returns(returns, more, missing, FUND).tail(YEAR)
    market = past[FUND]
    safe = short_rate.over(past.index, portfolios.current().currency)
    risk_free = safe["risk_free"]

    def row(r):
        return {"volatility": volatility(r), "beta": beta(r, market), "sharpe": sharpe(r, risk_free),
                "sortino": sortino(r, risk_free), "average": float(np.mean(r) * YEAR)}

    invested = sum(h["value"] for h in holdings)
    measured = {h["symbol"]: h["value"] for h in holdings if h["symbol"] not in left_out}
    result = {
        "from": past.index[0].strftime("%Y-%m-%d"), "to": past.index[-1].strftime("%Y-%m-%d"),
        **safe, "total": total, "left_out": left_out,
        "market": row(market), "stocks": [{"symbol": s, **row(past[s])} for s in sorted(measured, key=lambda s: -measured[s])],
        "together": None, "account": None, "others": described(more, missing),
        "positions": [{"symbol": h["symbol"], "volatility": volatility(r := past[h["symbol"]]), "beta": beta(r, market) * (1 if h["value"] > 0 else -1)} for h in more],
    }
    if sum(measured.values()) >= invested * (1 - MOST_LEFT_OUT):
        # Today's weights every day. The stocks left out count as if their money were spread over the others.
        account = pd.Series(0.0, past.index)    # cash doesn't move
        if measured:
            weights = pd.Series(measured) / sum(measured.values())
            together = past[weights.index] @ weights
            account = together * (invested / total)
            result["together"] = row(together)
        for h in more:
            account = account + past[h["symbol"]] * (h["value"] / total)
        result["account"] = {"volatility": volatility(account), "beta": beta(account, market)}
    return result


def metrics_router(portfolio):
    """portfolio: app.py's, passed in because app.py imports this file."""
    router = APIRouter()

    add_script(router, "portfolio/risk/metrics.js")

    @router.get("/api/metrics")
    @traced(how.metrics)
    def metrics():
        account = everything(portfolio())
        return measure(account["holdings"], account["total"]) if account["holdings"] and account["total"] > 0 else {"stocks": []}

    return router
