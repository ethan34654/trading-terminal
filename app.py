import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import yfinance as yf
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backtest import MIN_DAYS, backtest
from dcf import router as dcf_router
from performance import SP500, compare, fetch_from, trading_date

ROOT = Path(__file__).parent
DB = ROOT / "trades.db"
START_CASH = 100000
WATCHLIST_LIMIT = 50
RECENT_TRADES = 100   # only limits the list on the page; every trade stays saved and counted

app = FastAPI()
app.include_router(dcf_router)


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


def history(symbol, period=None, adjust=True, start=None):
    try:
        ticker = yf.Ticker(symbol)
        data = ticker.history(period=period, start=start, auto_adjust=adjust).dropna(subset=["Open", "High", "Low", "Close"])
        currency = None if data.empty else ticker.history_metadata["currency"]
    except Exception:
        raise HTTPException(502, "Price data unavailable, try again shortly")
    if data.empty:
        raise HTTPException(404, f"No data for {symbol}")
    if currency != "USD":
        raise HTTPException(400, "Only USD stocks are supported for now")
    return data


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


def replay(con):
    cash = START_CASH
    realized = 0
    positions = {}
    for symbol, side, qty, price in con.execute("SELECT symbol, side, qty, price FROM trades ORDER BY id"):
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
    return cash, realized, {s: p for s, p in positions.items() if p[0] > 0}


class Order(BaseModel):
    symbol: str
    side: str = Field(pattern="^(buy|sell)$")
    qty: int = Field(gt=0, le=1000000)


class Watch(BaseModel):
    symbol: str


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


@app.post("/api/trade")
def trade(order: Order):
    symbol = clean(order.symbol)
    price = float(history(symbol, "5d").Close.iloc[-1])
    with closing(connect()) as con:
        con.execute("BEGIN IMMEDIATE")
        cash, _, positions = replay(con)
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
        cash, realized, positions = replay(con)
        trades = con.execute("SELECT ts, symbol, side, qty, price FROM trades ORDER BY id DESC LIMIT ?",
                             (RECENT_TRADES,)).fetchall()
    holdings = []
    for symbol, (qty, avg) in positions.items():
        price = float(history(symbol, "5d").Close.iloc[-1])
        holdings.append({"symbol": symbol, "qty": qty, "avg": avg, "price": price,
                         "value": qty * price, "pnl": qty * (price - avg)})
    total = cash + sum(h["value"] for h in holdings)
    return {"cash": cash, "total": total, "return": total - START_CASH,
            "realized": realized, "holdings": holdings, "trades": trades}


@app.get("/performance.js")
def performance_js():
    return FileResponse(ROOT / "performance.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/performance")
def performance():
    """Daily account value and S&P 500 comparison since the first trade."""
    with closing(connect()) as con:
        rows = con.execute("SELECT ts, symbol, side, qty, price FROM trades ORDER BY id").fetchall()
    if not rows:
        return {"first_trade": None, "points": [], "missing": []}
    trades = [(trading_date(ts), *rest) for ts, *rest in rows]
    start = fetch_from(trades[0][0])

    def closes(symbol):
        try:
            data = history(symbol, adjust=False, start=start)
        except HTTPException as e:
            if e.status_code == 404 and symbol != SP500:
                return []    # no longer listed, so it stays at the price it was traded at
            raise
        return [(d.strftime("%Y-%m-%d"), float(c)) for d, c in data.Close.items()]

    symbols = sorted({t[1] for t in trades})
    with ThreadPoolExecutor(8) as pool:
        sp500, *stocks = pool.map(closes, [SP500, *symbols])
    return {"first_trade": trades[0][0], "points": compare(trades, dict(zip(symbols, stocks)), sp500, START_CASH),
            "missing": [s for s, rows in zip(symbols, stocks) if not rows]}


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
