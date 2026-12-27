"""What look.js needs next to its own code: company logos and the small price lines of the past month."""
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from backend.common.shared import add_script
from backend.news.upcoming import remember

# Free logos of US-listed companies and funds, by ticker. Other ones get their first letters instead, made in look.js
LOGOS = "https://raw.githubusercontent.com/davidepalazzo/ticker-logos/main/ticker_icons/{}.png"
LOGO_BYTES = 1_000_000
MISSING_SECONDS = 24 * 3600    # before it asks again for a logo that didn't exist
LINE_SECONDS = 30 * 60
MOST_LINES = 200

no_logo = {}    # {ticker: when to ask again}


def fetch_logo(symbol):
    """The picture, or None if there is none. Asked from here and not by the page, so the browser contacts nobody else."""
    if time.time() < no_logo.get(symbol, 0):
        return None
    try:
        with urllib.request.urlopen(urllib.request.Request(LOGOS.format(symbol), headers={"User-Agent": "paper-trading-terminal"}), timeout=10) as reply:
            picture = reply.read(LOGO_BYTES + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            no_logo[symbol] = time.time() + MISSING_SECONDS
        return None
    except OSError:
        return None
    return picture if picture.startswith(b"\x89PNG") and len(picture) <= LOGO_BYTES else None


def look_router(clean, history):
    """clean checks a ticker, and history(symbol, period, adjust=False) downloads its daily prices."""
    router = APIRouter()

    add_script(router, "common/look.js")

    @router.get("/api/logo/{symbol}")
    def logo(symbol: str):
        symbol = clean(symbol)
        picture = fetch_logo(symbol) if re.fullmatch(r"[A-Z]{1,5}", symbol) else None    # a dot means another exchange or share class
        if picture is None:
            return Response(status_code=204, headers={"Cache-Control": "max-age=3600"})
        return Response(picture, media_type="image/png", headers={"Cache-Control": "max-age=2592000"})

    def line(symbol):
        """Closing prices of the past month, or None if they can't be downloaded."""
        closes, _ = remember(("month line", symbol), lambda: [float(c) for c in history(symbol, "1mo", adjust=False).Close], LINE_SECONDS)
        return closes

    @router.get("/api/lines")
    def lines(symbols: str = Query(max_length=3000)):
        """{ticker: closing prices of the past month} for tickers with commas in between."""
        wanted = list(dict.fromkeys(clean(s) for s in symbols.split(",") if s.strip()))
        if len(wanted) > MOST_LINES:
            raise HTTPException(400, f"Ask for up to {MOST_LINES} stocks at a time")
        with ThreadPoolExecutor(8) as pool:
            return {s: closes for s, closes in zip(wanted, pool.map(line, wanted)) if closes}

    return router


def day_change(trades, closes, dividends, total, changes=()):
    """How much the account gained or lost on the latest trading day, or None if it can't be told.

    trades: (date, symbol, side, qty, price, ...) in today's shares. closes: {symbol: [(date, close), ...]}, latest prices last.
    Both in the portfolio's currency. Shares you had before count from the previous close, and shares traded since then from
    the price they were traded at. Cash you added or removed isn't a gain or a loss.
    stocks in the answer has each stock's part of the amount, with its dividends, and what percent that is of what its shares were worth.
    changes: [(date, amount), ...], added and removed cash. Removed cash still counts for the percent on its day, as in performance.compare.
    """
    held, before, spent, parts = {}, {}, {}, []
    symbols = {t[1] for t in trades}
    days = [closes[s][-1][0] for s in symbols if closes.get(s)]
    if not days:
        return None
    day = max(days)
    # A trade or a payment since the previous close counts today, also one of the weekend, such as a bond's coupon
    last = {s: next((d for d, _ in reversed(closes.get(s) or ()) if d < day), None) for s in symbols}
    is_new = lambda when, symbol: when >= day if last.get(symbol) is None else when > last[symbol]
    for when, symbol, side, qty, price, *_ in trades:
        signed = float(qty) if side == "buy" else -float(qty)
        held[symbol] = held.get(symbol, 0) + signed
        if not is_new(when, symbol):
            before[symbol] = before.get(symbol, 0) + signed
        else:
            spent.setdefault(symbol, [0, 0])[side == "sell"] += float(qty) * float(price)
    for symbol in symbols:
        now, had = held.get(symbol, 0), before.get(symbol, 0)
        bought, sold = spent.get(symbol, (0, 0))
        if abs(now) < 1e-9 and abs(had) < 1e-9 and not bought:
            continue
        rows = closes.get(symbol) or []
        earlier = [c for d, c in rows if d < day]
        if (now and not rows) or (had and not earlier):
            return None
        paid = sum(d["amount"] for d in dividends if d["symbol"] == symbol and is_new(d["date"], symbol))
        base = (had * earlier[-1] if had else 0) + bought
        gain = (now * rows[-1][1] if now else 0) + sold + paid - base
        parts.append({"symbol": symbol, "amount": gain, "percent": gain / base * 100 if base > 0 else None})
    amount = sum(p["amount"] for p in parts)
    start = total - amount - sum(change for when, change in changes if change < 0 and when >= day)
    return {"date": day, "amount": amount, "percent": amount / start * 100 if start > 0 else None,
            "stocks": sorted(parts, key=lambda p: (-p["amount"], str(p["symbol"])))}
