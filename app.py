import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import yfinance as yf
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from search import Unavailable as SearchUnavailable, find
from backtest import MIN_DAYS, backtest
from dcf import router as dcf_router
from idea_test import router as idea_test_router
from news import latest_news
from orders import OrderBook
from journal import Journal
from performance import SP500, compare, fetch_from, trading_date
from metrics import metrics_router
from optimize import optimize_router
from risk import biggest_drop, spread
from screener import Screener
from splits import in_todays_shares
from stock import details
from suggest import Unavailable, suggest
from upcoming import upcoming_router

ROOT = Path(__file__).parent
DB = ROOT / "trades.db"
START_CASH = 100000
WATCHLIST_LIMIT = 50
RECENT_TRADES = 100   # only limits the list on the page; every trade stays saved and counted

app = FastAPI()
app.include_router(dcf_router)
app.include_router(idea_test_router)


def connect():
    con = sqlite3.connect(DB, isolation_level=None)
    con.execute(
        "CREATE TABLE IF NOT EXISTS trades ("
        "id INTEGER PRIMARY KEY, ts TEXT DEFAULT CURRENT_TIMESTAMP,"
        "symbol TEXT, side TEXT, qty INTEGER, price REAL)"
    )
    con.execute("CREATE TABLE IF NOT EXISTS watchlist (id INTEGER PRIMARY KEY, symbol TEXT UNIQUE)")
    return con


def clean(symbol):
    symbol = symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9.\-]{1,10}", symbol):
        raise HTTPException(400, "Invalid ticker")
    return symbol


def download(symbol, period=None, adjust=True, start=None):
    """Daily prices, and the stock splits among those days as (date, new shares per old share)."""
    try:
        ticker = yf.Ticker(symbol)
        data = ticker.history(period=period, start=start, auto_adjust=adjust)
        # Read before dropping the days without prices, because a split can show up before that day's first price
        splits = [(d.strftime("%Y-%m-%d"), float(r)) for d, r in data.get("Stock Splits", {}).items() if r > 0 and r != 1]
        data = data.dropna(subset=["Open", "High", "Low", "Close"])
        currency = None if data.empty else ticker.history_metadata["currency"]
    except Exception:
        raise HTTPException(502, "Price data unavailable, try again shortly")
    if data.empty:
        raise HTTPException(404, f"No data for {symbol}")
    if currency != "USD":
        raise HTTPException(400, "Only USD stocks are supported for now")
    return data, splits


def history(symbol, period=None, adjust=True, start=None):
    return download(symbol, period, adjust, start)[0]


def closes_and_splits(symbols, start):
    """Closes and splits since start for each stock, from the same download so that they agree."""
    def load(symbol):
        try:
            data, splits = download(symbol, adjust=False, start=start)
        except HTTPException as e:
            if e.status_code == 404:
                return [], []    # no longer listed
            raise
        return [(d.strftime("%Y-%m-%d"), float(c)) for d, c in data.Close.items()], splits

    with ThreadPoolExecutor(8) as pool:
        loaded = dict(zip(symbols, pool.map(load, symbols)))
    return {s: closes for s, (closes, _) in loaded.items()}, {s: splits for s, (_, splits) in loaded.items()}


def watch_row(symbol):
    """Latest price and the change since the previous close, not adjusted for dividends."""
    closes = history(symbol, "5d", adjust=False).Close
    price = float(closes.iloc[-1])
    change = percent = None
    if len(closes) > 1:
        previous = float(closes.iloc[-2])
        change = price - previous
        percent = change / previous * 100
    return {"symbol": symbol, "price": price, "change": change, "percent": percent}


def watch_row_or_error(symbol):
    try:
        return watch_row(symbol)
    except HTTPException as e:
        return {"symbol": symbol, "error": e.detail}


def saved_trades(con):
    """Every trade as (New York date, symbol, side, qty, price), oldest first."""
    rows = con.execute("SELECT ts, symbol, side, qty, price FROM trades ORDER BY id").fetchall()
    return [(trading_date(ts), *rest) for ts, *rest in rows]


def replay(trades):
    """Cash, realized profit and open positions after trades that are all in today's shares."""
    cash = START_CASH
    realized = 0
    positions = {}
    for _, symbol, side, qty, price in trades:
        held, avg = positions.get(symbol, (0, 0))
        if side == "buy":
            cash -= qty * price
            avg = (held * avg + qty * price) / (held + qty)
            held += qty
        else:
            cash += qty * price
            realized += qty * (price - avg)
            held -= qty
        positions[symbol] = (held, avg)
    return cash, realized, {s: (int(held), avg) for s, (held, avg) in positions.items() if held > 0}


class Order(BaseModel):
    symbol: str
    side: str = Field(pattern="^(buy|sell)$")
    qty: int = Field(gt=0, le=1000000)


class Watch(BaseModel):
    symbol: str


app.include_router(Journal(connect, closes_and_splits).router)
app.include_router(OrderBook(connect, clean, closes_and_splits, saved_trades, replay).router)    # limit and stop orders


@app.get("/")
def index():
    return FileResponse(ROOT / "index.html")


@app.get("/api/quote/{symbol}")
def quote(symbol: str, period: str = "1y"):
    symbol = clean(symbol)
    if period not in ("1mo", "6mo", "1y", "5y"):
        raise HTTPException(400, "Invalid period")
    data = history(symbol, period)
    candles = [
        {"time": d.strftime("%Y-%m-%d"), "open": r.Open, "high": r.High, "low": r.Low, "close": r.Close}
        for d, r in data.iterrows()
    ]
    return {"symbol": symbol, "price": candles[-1]["close"], "candles": candles}


@app.get("/search.js")
def search_script():
    return FileResponse(ROOT / "search.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/search")
def search(q: str):
    """Stocks and ETFs that match a company name or ticker."""
    try:
        return find(q)
    except SearchUnavailable:
        raise HTTPException(502, "Name search is unavailable right now. Type a ticker instead, such as AAPL.")


@app.get("/stock.js")
def stock_script():
    return FileResponse(ROOT / "stock.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/stock/{symbol}")
def stock(symbol: str):
    """A stock's price over the past year, its financial ratios and what the company does."""
    symbol = clean(symbol)
    return details(symbol, history(symbol, "1y", adjust=False))


@app.get("/backtest.js")
def backtest_script():
    return FileResponse(ROOT / "backtest.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/backtest/{symbol}")
def run_backtest(symbol: str, period: str = "5y"):
    symbol = clean(symbol)
    if period not in ("1y", "2y", "5y", "10y"):
        raise HTTPException(400, "Invalid period")
    data = history(symbol, period)
    if len(data) < MIN_DAYS:
        raise HTTPException(400, f"{symbol} has {len(data)} days of prices, and a backtest needs at least {MIN_DAYS}")
    days = [d.strftime("%Y-%m-%d") for d in data.index]
    return {"symbol": symbol, **backtest(days, data.Open.tolist(), data.Close.tolist())}


app.include_router(Screener(connect).router)    # stock screener and its alerts


@app.get("/suggest.js")
def suggest_script():
    return FileResponse(ROOT / "suggest.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/suggestions")
def suggestions():
    """Stocks that pass the rules in suggest.py, with whole-share amounts that fit the available cash."""
    with closing(connect()) as con:
        watched = [s for (s,) in con.execute("SELECT symbol FROM watchlist ORDER BY id")]
    account = portfolio()
    try:
        return suggest(watched, account["cash"], account["total"], {h["symbol"]: h["value"] for h in account["holdings"]})
    except Unavailable:
        raise HTTPException(502, "Company data unavailable, try again in 15 minutes")


@app.post("/api/trade")
def trade(order: Order):
    symbol = clean(order.symbol)
    with closing(connect()) as con:
        trades = saved_trades(con)
    today = datetime.now(timezone.utc).isoformat()
    start = fetch_from(trades[0][0] if trades else trading_date(today))
    closes, splits = closes_and_splits(sorted({symbol, *(t[1] for t in trades)}), start)
    if not closes[symbol]:
        raise HTTPException(404, f"No data for {symbol}")
    price = closes[symbol][-1][1]
    with closing(connect()) as con:
        con.execute("BEGIN IMMEDIATE")
        cash, _, positions = replay(in_todays_shares(saved_trades(con), splits, closes)[0])
        if order.side == "buy" and order.qty * price > cash:
            raise HTTPException(400, "Not enough cash")
        if order.side == "sell" and order.qty > positions.get(symbol, (0, 0))[0]:
            raise HTTPException(400, "Not enough shares")
        con.execute(
            "INSERT INTO trades (symbol, side, qty, price) VALUES (?, ?, ?, ?)",
            (symbol, order.side, order.qty, price),
        )
        con.execute("COMMIT")
    return {"symbol": symbol, "side": order.side, "qty": order.qty, "price": price}


@app.get("/api/portfolio")
def portfolio():
    with closing(connect()) as con:
        saved = saved_trades(con)
        trades = con.execute("SELECT ts, symbol, side, qty, price FROM trades ORDER BY id DESC LIMIT ?",
                             (RECENT_TRADES,)).fetchall()
    closes, splits = closes_and_splits(sorted({t[1] for t in saved}), fetch_from(saved[0][0])) if saved else ({}, {})
    restated, applied = in_todays_shares(saved, splits, closes)
    cash, realized, positions = replay(restated)
    holdings = []
    for symbol, (qty, avg) in positions.items():
        if not closes[symbol]:
            raise HTTPException(404, f"No data for {symbol}")
        price = closes[symbol][-1][1]
        holdings.append({"symbol": symbol, "qty": qty, "avg": avg, "price": price,
                         "value": qty * price, "pnl": qty * (price - avg)})
    total = cash + sum(h["value"] for h in holdings)
    return {"cash": cash, "total": total, "return": total - START_CASH,
            "realized": realized, "holdings": holdings, "trades": trades,
            "splits": [s for s in applied if s["symbol"] in positions or s["cash"]], "missing": [s for s, rows in closes.items() if not rows]}


app.include_router(upcoming_router(connect, portfolio))    # earnings dates and dividend forecast


@app.get("/performance.js")
def performance_js():
    return FileResponse(ROOT / "performance.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/performance")
def performance():
    """Daily account value and S&P 500 comparison since the first trade."""
    with closing(connect()) as con:
        trades = saved_trades(con)
    if not trades:
        return {"first_trade": None, "points": [], "missing": []}
    symbols = sorted({t[1] for t in trades})
    closes, splits = closes_and_splits([SP500, *symbols], fetch_from(trades[0][0]))
    sp500 = closes.pop(SP500)
    if not sp500:
        raise HTTPException(404, f"No data for {SP500}")
    restated, _ = in_todays_shares(trades, splits, closes)
    return {"first_trade": trades[0][0], "points": compare(restated, closes, sp500, START_CASH),
            "missing": [s for s in symbols if not closes[s]]}


@app.get("/risk.js")
def risk_js():
    return FileResponse(ROOT / "risk.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/risk")
def risk():
    """Each stock's, sector's and cash's part of the account, and its biggest drop since the first trade."""
    account = portfolio()
    result = {**spread(account["holdings"], account["cash"], account["total"]), "first_trade": None, "drop": None}
    try:
        history = performance()
    except HTTPException as e:
        return {**result, "drop_error": e.detail}    # the rest doesn't need the daily history
    if history["points"]:
        points = history["points"]
        if len(points) > 1:
            points[-1]["account"] = account["total"]    # prices can move between the two downloads
        result.update(first_trade=history["first_trade"], drop=biggest_drop(points))
    return result


app.include_router(metrics_router(portfolio))
app.include_router(optimize_router(portfolio, connect))


@app.get("/api/watchlist")
def watchlist():
    with closing(connect()) as con:
        symbols = [s for (s,) in con.execute("SELECT symbol FROM watchlist ORDER BY id")]
    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(watch_row_or_error, symbols))


@app.post("/api/watchlist")
def watch(item: Watch):
    symbol = clean(item.symbol)
    row = watch_row(symbol)
    with closing(connect()) as con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT 1 FROM watchlist WHERE symbol = ?", (symbol,)).fetchone():
            raise HTTPException(400, f"{symbol} is already on your watchlist")
        if con.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0] >= WATCHLIST_LIMIT:
            raise HTTPException(400, f"The watchlist holds up to {WATCHLIST_LIMIT} stocks. Remove one first.")
        con.execute("INSERT INTO watchlist (symbol) VALUES (?)", (symbol,))
        con.execute("COMMIT")
    return row


@app.delete("/api/watchlist/{symbol}")
def unwatch(symbol: str):
    symbol = clean(symbol)
    with closing(connect()) as con:
        con.execute("DELETE FROM watchlist WHERE symbol = ?", (symbol,))
    return {"symbol": symbol}


@app.get("/news.js")
def news_js():
    return FileResponse(ROOT / "news.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/news")
def news(fresh: bool = False):
    """Up to 9 recent articles about the stocks you hold or watch and the market."""
    with closing(connect()) as con:
        traded = [s for (s,) in con.execute("SELECT DISTINCT symbol FROM trades")]
        watched = [s for (s,) in con.execute("SELECT symbol FROM watchlist ORDER BY id")]
    try:
        held = [h["symbol"] for h in sorted(portfolio()["holdings"], key=lambda h: -h["value"])]
    except HTTPException:
        held = traded    # prices are unavailable, so include sold stocks rather than miss one you hold
    found = latest_news([*held, *watched], fresh)
    if found is None:
        raise HTTPException(502, "News unavailable, try again shortly")
    return found
