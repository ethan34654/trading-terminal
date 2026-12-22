import re
import sqlite3
from contextlib import closing
from pathlib import Path

import yfinance as yf
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from dcf import router as dcf_router

ROOT = Path(__file__).parent
DB = ROOT / "trades.db"
START_CASH = 100000

app = FastAPI()
app.include_router(dcf_router)


def connect():
    con = sqlite3.connect(DB, isolation_level=None)
    con.execute(
        "CREATE TABLE IF NOT EXISTS trades ("
        "id INTEGER PRIMARY KEY, ts TEXT DEFAULT CURRENT_TIMESTAMP,"
        "symbol TEXT, side TEXT, qty INTEGER, price REAL)"
    )
    return con


def clean(symbol):
    symbol = symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9.\-]{1,10}", symbol):
        raise HTTPException(400, "Invalid ticker")
    return symbol


def history(symbol, period):
    try:
        ticker = yf.Ticker(symbol)
        data = ticker.history(period=period).dropna(subset=["Open", "High", "Low", "Close"])
        currency = None if data.empty else ticker.history_metadata["currency"]
    except Exception:
        raise HTTPException(502, "Price data unavailable, try again shortly")
    if data.empty:
        raise HTTPException(404, f"No data for {symbol}")
    if currency != "USD":
        raise HTTPException(400, "Only USD stocks are supported for now")
    return data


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
        trades = con.execute("SELECT ts, symbol, side, qty, price FROM trades ORDER BY id DESC LIMIT 50").fetchall()
    holdings = []
    for symbol, (qty, avg) in positions.items():
        price = float(history(symbol, "5d").Close.iloc[-1])
        holdings.append({"symbol": symbol, "qty": qty, "avg": avg, "price": price,
                         "value": qty * price, "pnl": qty * (price - avg)})
    total = cash + sum(h["value"] for h in holdings)
    return {"cash": cash, "total": total, "return": total - START_CASH,
            "realized": realized, "holdings": holdings, "trades": trades}
