"""The benchmark library: indices and funds from around the world to hold your own return against.

Each portfolio remembers which ones it is compared with. Prices are turned into the portfolio's currency and count
dividends, except for the few indices that Yahoo only has without them, which say so.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from threading import Lock

import numpy as np
import pandas as pd
import yfinance as yf
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.common import currencies
from backend.common import short_rate
from backend.common.ranges import possible, usable
from backend.common.shared import add_script
from backend.common.yahoo import OLD_PRICE_DAYS, plain_days, sound, with_todays_close
from backend.portfolio import portfolios
from backend.portfolio.performance import MARKET_TIME, same_money, within
from backend.portfolio.risk.metrics import FUND, YEAR, beta, sharpe, sortino, volatility
from backend.trails import account as how, traced

BARE = "Without dividends, so its real return was higher"
LIBRARY = {    # group: {name: what it is}
    "United States": {
        "SPY": "500 large US companies", "QQQ": "100 large Nasdaq companies, mostly technology", "VTI": "Almost every US company",
        "DIA": "30 well-known US companies", "IWM": "2,000 smaller US companies", "VTV": "Large US companies with low prices for their profits",
        "VUG": "Large US companies that grow fast", "SCHD": "100 US companies with steady dividends"},
    "Canada": {
        "XIU": "60 large Canadian companies", "XIC": "Almost every Canadian company", "VFV": "500 large US companies, sold in Canada",
        "XEI": "Canadian companies with high dividends"},
    "World": {
        "VT": "About 10,000 companies from everywhere", "XEQT": "A Canadian all-in-one fund, all in stocks", "VEA": "Rich countries outside the US",
        "VWO": "Developing countries", "VGK": "Europe", "EWJ": "Japan", "EWU": "United Kingdom", "INDA": "India", "MCHI": "China"},
    "Indices": {
        "^SP500TR": "S&P 500, with dividends", "^GDAXI": "DAX, 40 large German companies, with dividends",
        "^GSPTSE": f"S&P/TSX Composite, Canada. {BARE}", "^IXIC": f"Nasdaq Composite. {BARE}", "^DJI": f"Dow Jones, 30 US companies. {BARE}",
        "^FTSE": f"FTSE 100, United Kingdom. {BARE}", "^N225": f"Nikkei 225, Japan. {BARE}"},
    "Mixed and safer": {
        "AOR": "About 60% stocks and 40% bonds", "XBAL": "A Canadian mix, about 60% stocks and 40% bonds", "AGG": "US bonds", "XBB": "Canadian bonds",
        "BIL": "US government loans of up to 3 months", "GLD": "Gold"},
}
ABOUT = {name: about for group in LIBRARY.values() for name, about in group.items()}
YAHOO = {name: f"{name}.TO" for name in ("XIU", "XIC", "VFV", "XEI", "XEQT", "XBAL", "XBB")}    # the others have the same name there
USUAL = ("SPY", "QQQ", "XIU")
MOST = 6                 # at once
KEEP_SECONDS = 150       # less than the page's 3 minutes between updates
OLDEST_SECONDS = 86400
MIN_DAYS = 60            # trading days before volatility and the ratios say anything
LONG_YEARS = 10
PERIODS = [("month", pd.DateOffset(months=1), 1), ("year", pd.DateOffset(years=1), 1), ("five", pd.DateOffset(years=5), 5), ("ten", pd.DateOffset(years=10), 10)]

kept = {}                # (symbol, start) -> (time, closes)
loading = Lock()         # two requests share one round of downloads


# ------------------------------------------------------------------ prices
def load(symbol, start, keep=KEEP_SECONDS):
    """Closes since start in the fund's own currency, with dividends counted, or None if Yahoo doesn't answer."""
    hit = kept.get((symbol, start))
    if hit and time.time() - hit[0] < keep:
        return hit[1]
    try:
        ticker = yf.Ticker(symbol)
        closes = plain_days(sound(with_todays_close(ticker, ticker.history(start=start, auto_adjust=True)), ["Close"], symbol)).Close
        if closes.empty:
            return None
        closes = closes / currencies.learn(symbol, ticker.history_metadata["currency"])[1]
    except Exception:
        return None
    kept[symbol, start] = (time.time(), closes)
    for old in [key for key, (at, _) in list(kept.items()) if time.time() - at > OLDEST_SECONDS]:    # each day asks for other start dates
        kept.pop(old, None)
    return closes


def load_all(names, start, keep=KEEP_SECONDS):
    """{name: closes}, without the ones that Yahoo has no prices for."""
    names = list(dict.fromkeys(names))
    with loading, ThreadPoolExecutor(8) as pool:
        found = dict(zip(names, pool.map(lambda n: load(YAHOO.get(n, n), start, keep), names)))
    return {n: closes for n, closes in found.items() if closes is not None}


def in_own_money(prices):
    """{name: closes} in the portfolio's currency."""
    found = currencies.convert_closes({YAHOO.get(n, n): p for n, p in prices.items()}, portfolios.current().currency)
    return {n: found[YAHOO.get(n, n)] for n in prices}


def fund_prices(days, names):
    """{name: its price in the portfolio's currency on each day}. One is left out if Yahoo has no prices for it."""
    found = {}
    for name, closes in load_all(names, (days[0] - pd.Timedelta(days=10)).strftime("%Y-%m-%d")).items():    # so there is a close on or before the first day
        if closes.index[0] <= days[0]:
            found[name] = closes.reindex(closes.index.union(days)).ffill().reindex(days)
            found[name].iloc[-1] = closes.iloc[-1]    # the account's last point follows the latest prices too
    return in_own_money(found)


# ------------------------------------------------------------------ comparison
def summary(growth, market, risk_free):
    """growth: what one dollar became, day by day. market: SPY's daily returns, or None."""
    growth = np.asarray(growth, dtype=float)
    returns = growth[1:] / growth[:-1] - 1
    row = {"return": float(growth[-1] / growth[0] - 1), "worst_drop": float((growth / np.maximum.accumulate(growth) - 1).min()),
           "volatility": None, "sharpe": None, "sortino": None, "beta": None}
    if len(returns) >= MIN_DAYS:
        row.update(volatility=volatility(returns), sharpe=sharpe(returns, risk_free), sortino=sortino(returns, risk_free),
                   beta=None if market is None else beta(returns, market))
    return row


def against_funds(points, picked):
    """points: performance.compare's, at least two."""
    days = pd.DatetimeIndex([p["time"] for p in points])
    growth = [p["growth"] for p in points]
    if min(growth) <= 0:
        raise HTTPException(400, "Your account reached zero, so its percentage results can't be compared")
    prices = fund_prices(days, [*picked, FUND])
    safe = short_rate.over(days[1:], portfolios.current().currency)
    market = prices[FUND].pct_change(fill_method=None).to_numpy()[1:] if FUND in prices else None
    lines = {"account": growth, **{name: (prices[name] / prices[name].iloc[0]).tolist() for name in picked if name in prices}}
    # In money: what the account is worth, and what it would be with the same cash put in and taken out on the same days
    worth = {"account": [p["account"] for p in points], **{name: same_money(points, prices[name].tolist()) for name in lines if name != "account"}}
    put_in = points[0]["account"] + sum(p["changed"] for p in points)
    rows = {name: {**summary(g, market, safe["risk_free"]), "worth": worth[name][-1], "earned": worth[name][-1] - put_in} for name, g in lines.items()}
    return {"days": len(points) - 1, "min_days": MIN_DAYS, **safe, "times": [p["time"] for p in points],
            "lines": lines, "worth": worth, "rows": rows, "put_in": put_in,
            "missing": [name for name in picked if name not in prices]}


def to_the_same_day(prices):
    """({name: its closes}, the last day of all). Yahoo can have a day's close for an index hours before a fund's.

    One that stopped getting prices is left out, so that it can't hold the others back.
    """
    newest = max(p.index[-1] for p in prices.values())
    recent = {name: p for name, p in prices.items() if newest - p.index[-1] <= pd.Timedelta(days=OLD_PRICE_DAYS)}
    end = min(p.index[-1] for p in recent.values())
    return {name: p[p.index <= end] for name, p in recent.items()}, end


def past_returns(closes, today):
    """The return over each period, per year for the long ones, and the biggest drop. None where the history is too short."""
    row = {}
    now, last = float(closes.iloc[-1]), closes.index[-1]
    for key, length, years in PERIODS:
        before = closes[closes.index <= last - length]
        # The ten-year download starts right at ten years, give or take a holiday
        first = float(before.iloc[-1]) if len(before) else float(closes.iloc[0]) if closes.index[0] - (last - length) < pd.Timedelta(days=7) else None
        row[key] = None if first is None else (now / first) ** (1 / years) - 1
    before = closes[closes.index < pd.Timestamp(today.year, 1, 1)]
    row["this_year"] = now / float(before.iloc[-1]) - 1 if len(before) else None
    row["worst_drop"] = float((closes / closes.cummax() - 1).min())
    row["volatility"] = volatility(closes.pct_change().dropna().tail(YEAR)) if len(closes) > YEAR else None
    row["since"] = closes.index[0].strftime("%Y-%m-%d")
    return row


# ------------------------------------------------------------------ web
class Picked(BaseModel):
    names: list[str] = Field(min_length=1, max_length=MOST)


def benchmarks_router(connect, performance):
    """Both from app.py, passed in because app.py imports this file."""
    router = APIRouter()

    def chosen(con):
        text = con.execute("SELECT benchmarks FROM portfolios WHERE id = this_portfolio()").fetchone()
        return text[0].split(",") if text and text[0] else list(USUAL)

    add_script(router, "portfolio/benchmarks.js")

    @router.get("/api/benchmarks")
    @traced(how.benchmarks)
    def compare(period: str = "all"):
        with closing(connect()) as con:
            picked = chosen(con)
        about = {"picked": picked, "library": LIBRARY, "most": MOST, "about": {n: ABOUT.get(n, "Picked by you") for n in picked}}
        points = performance()["points"]
        days = [p["time"] for p in points]
        period = usable(days, period)
        about |= {"range": period, "ranges": possible(days)}
        points = within(points, period)
        return {**about, **(against_funds(points, picked) if len(points) > 1 else {"days": 0, "rows": {}})}

    @router.put("/api/benchmarks")
    def pick(item: Picked):
        """What this portfolio is compared with. Anything that isn't in the library has to be a ticker Yahoo knows."""
        names = list(dict.fromkeys(n.strip().upper() for n in item.names))
        for name in names:
            if name in ABOUT:
                continue
            if not all(c.isalnum() or c in ".-^" for c in name) or not 1 <= len(name) <= 12:
                raise HTTPException(400, "Invalid ticker")
            if load(name, (datetime.now(MARKET_TIME) - pd.Timedelta(days=30)).strftime("%Y-%m-%d")) is None:
                raise HTTPException(404, f"Yahoo has no prices for {name}")
        with closing(connect()) as con:
            con.execute("UPDATE portfolios SET benchmarks = ? WHERE id = this_portfolio()", (",".join(names),))
        return {"names": names}

    @router.get("/api/benchmarks/library")
    def library():
        """Past returns of everything in the library, in the portfolio's currency."""
        today = datetime.now(MARKET_TIME).date()
        start = (pd.Timestamp(today) - pd.DateOffset(years=LONG_YEARS)).strftime("%Y-%m-%d")
        prices = in_own_money(load_all(ABOUT, start, keep=6 * 3600))
        if not prices:
            raise HTTPException(502, "Yahoo didn't send past prices. Try again in a few minutes.")
        prices, end = to_the_same_day(prices)
        return {"currency": portfolios.current().currency, "missing": [n for n in ABOUT if n not in prices], "to": end.strftime("%Y-%m-%d"),
                "groups": {group: {name: {"about": about, **past_returns(prices[name], today)} for name, about in rows.items() if name in prices} for group, rows in LIBRARY.items()}}

    return router
