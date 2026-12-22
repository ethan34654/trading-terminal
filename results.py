"""Where the account's profit came from, and its results next to three funds: SPY, QQQ and XIU.

The account's daily history comes from app.py. The funds' prices count dividends, and XIU's are turned into US dollars.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Lock

import numpy as np
import pandas as pd
import yfinance as yf
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from dcf import treasury_yield
from metrics import beta, sharpe, sortino, volatility

ROOT = Path(__file__).parent
BENCHMARKS = {"SPY": "500 large US companies", "QQQ": "100 large Nasdaq companies, mostly technology",
              "XIU": "60 large Canadian companies, in US dollars"}
YAHOO = {"SPY": "SPY", "QQQ": "QQQ", "XIU": "XIU.TO"}
CAD = "CADUSD=X"         # US dollars per Canadian dollar
KEEP_SECONDS = 150       # less than the page's 3 minutes between updates
MIN_DAYS = 60            # trading days before volatility and the ratios say anything

kept = {}                # (symbol, start) -> (time, closes)
loading = Lock()         # two requests share one round of downloads


# ------------------------------------------------------------------ attribution
def attribution(now, closes, start_cash):
    """Each stock's profit so far: what it was sold for, is worth now and paid in dividends, minus what it cost."""
    rows = {}
    for _, symbol, side, qty, price, *_ in now["trades"]:
        row = rows.setdefault(symbol, {"symbol": symbol, "bought": 0, "sold": 0, "value": 0, "dividends": 0})
        row["bought" if side == "buy" else "sold"] += float(qty * price)
    for d in now["dividends"]:
        rows[d["symbol"]]["dividends"] += d["amount"]
    for symbol, (qty, _) in now["positions"].items():
        if not closes[symbol]:
            raise HTTPException(404, f"No data for {symbol}")
        rows[symbol]["value"] = qty * closes[symbol][-1][1]
    for row in rows.values():
        row["profit"] = row["sold"] + row["value"] + row["dividends"] - row["bought"]
        row["held"] = row["symbol"] in now["positions"]
    total = now["cash"] + sum(r["value"] for r in rows.values()) - start_cash - sum(c["amount"] for c in now["changes"])
    other = total - sum(r["profit"] for r in rows.values())    # anything else that ever changes the cash
    return {"stocks": sorted(rows.values(), key=lambda r: -r["profit"]), "total": total, "other": other if abs(other) >= 0.01 else 0}


def most_put_in(changes, first_ts, start_cash):
    """The most money the account has had put in at one time, as in app.py's performance."""
    now = most = start_cash + sum(c["amount"] for c in changes if c["ts"] <= first_ts)
    for c in changes:
        if c["ts"] > first_ts:
            now += c["amount"]
            most = max(most, now)
    return most


# ------------------------------------------------------------------ benchmarks
def load(symbol, start):
    """Closes since start, with dividends counted, or None if Yahoo doesn't answer."""
    hit = kept.get((symbol, start))
    if hit and time.time() - hit[0] < KEEP_SECONDS:
        return hit[1]
    try:
        closes = yf.Ticker(symbol).history(start=start, auto_adjust=True)["Close"].dropna()
        closes.index = closes.index.tz_localize(None).normalize()
        closes = closes[~closes.index.duplicated(keep="last")]
    except Exception:
        return None
    if closes.empty:
        return None
    kept[symbol, start] = (time.time(), closes)
    return closes


def fund_prices(days):
    """{fund: its price in US dollars on each day}. A fund is left out if Yahoo has no prices for it."""
    start = (days[0] - pd.Timedelta(days=10)).strftime("%Y-%m-%d")    # so there is a close on or before the first day
    names = [*YAHOO.values(), CAD]
    with loading, ThreadPoolExecutor(4) as pool:
        loaded = dict(zip(names, pool.map(lambda s: load(s, start), names)))

    def on_days(closes):
        if closes is None or closes.index[0] > days[0]:
            return None
        found = closes.reindex(closes.index.union(days)).ffill().reindex(days)
        found.iloc[-1] = closes.iloc[-1]    # the account's last point follows the latest prices too
        return found

    prices = {name: on_days(loaded[symbol]) for name, symbol in YAHOO.items()}
    rate = on_days(loaded[CAD])
    prices["XIU"] = None if prices["XIU"] is None or rate is None else prices["XIU"] * rate
    return {name: p for name, p in prices.items() if p is not None}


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


def against_funds(points):
    """points: performance.compare's, at least two."""
    days = pd.DatetimeIndex([p["time"] for p in points])
    growth = [p["growth"] for p in points]
    if min(growth) <= 0:
        raise HTTPException(400, "Your account reached zero, so its percentage results can't be compared")
    prices = fund_prices(days)
    risk_free, _ = treasury_yield()
    market = prices["SPY"].pct_change(fill_method=None).to_numpy()[1:] if "SPY" in prices else None
    lines = {"account": growth, **{name: (p / p.iloc[0]).tolist() for name, p in prices.items()}}
    return {"days": len(points) - 1, "min_days": MIN_DAYS, "risk_free": risk_free, "times": [p["time"] for p in points],
            "lines": lines, "rows": {name: summary(g, market, risk_free) for name, g in lines.items()},
            "about": BENCHMARKS, "missing": [name for name in BENCHMARKS if name not in prices]}


# ------------------------------------------------------------------ web
def results_router(connect, load_traded, account, performance, start_cash):
    """All but start_cash: app.py's functions, passed in because app.py imports this file."""
    router = APIRouter()

    @router.get("/results.js")
    def script():
        return FileResponse(ROOT / "results.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/attribution")
    def profit_by_stock():
        trades, data = load_traded()
        if not trades:
            return {"stocks": [], "total": 0, "other": 0}
        with closing(connect()) as con:
            now = account(con, *data, trades=trades)
            first_ts = con.execute("SELECT MIN(ts) FROM trades").fetchone()[0]
        return {**attribution(now, data[0], start_cash), "most_put_in": most_put_in(now["changes"], first_ts, start_cash)}

    @router.get("/api/benchmarks")
    def benchmarks():
        points = performance()["points"]
        return against_funds(points) if len(points) > 1 else {"days": 0, "rows": {}}

    return router
