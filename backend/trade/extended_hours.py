"""Prices before and after market hours, when US stocks react to earnings and other news of the evening or the early morning.

Yahoo has them for US stocks and funds, as candles of a minute. It also puts trades there that were reported late, at a price
from hours before, so those are taken out. Nothing here is used for trades, orders, alerts or the account: they keep to market hours.
"""
import logging
from contextlib import closing
from math import log

import pandas as pd
import yfinance as yf
from fastapi import APIRouter, HTTPException

from backend.common import currencies
from backend.common.shared import add_script, num
from backend.common.yahoo import PRICES, Together
from backend.trade import candles

QUOTES = "https://query1.finance.yahoo.com/v7/finance/quote"
FAR = log(1.02)          # a jump that could be a late trade
LONGEST = 15             # candles that late trades last at most
BACK = 0.25              # how much of the jump may be left after it, for the price to count as back where it was
LONG_WICK = 0.015        # a wick outside market hours that goes this far past every candle around it is a late trade

journal = logging.getLogger("uvicorn.error")
quotes = Together(20)    # seconds, as in app.py


# ------------------------------------------------------------------ candles
def marked(data, periods):
    """1-minute candles with a column that says which are outside market hours, without the late trades among those.

    periods: yfinance's table of market hours by day, which knows about holidays and half days.
    """
    outside = pd.Series(False, index=data.index)
    if isinstance(periods, pd.DataFrame) and {"pre_start", "start", "end"} <= set(periods.columns):    # without pre_start this market has only its own hours
        hours = periods.set_index(pd.DatetimeIndex(periods["start"]).tz_convert(data.index.tz).normalize())
        hours = hours[~hours.index.duplicated(keep="last")].reindex(data.index.normalize())
        times = data.index.to_series().reset_index(drop=True)
        opens, closes = (pd.Series(pd.DatetimeIndex(hours[c]).tz_convert(data.index.tz)) for c in ("start", "end"))
        outside[:] = ((times < opens) | (times >= closes)).to_numpy()
    return without_late_trades(data.assign(outside=outside))


def without_late_trades(data):
    """Leaves out candles outside market hours that jump away and straight back, and cuts wicks that nothing around them agrees with.

    A real move that turns around usually takes more than one candle for it, or doesn't end where it began.
    """
    close, outside = data.Close.to_numpy(), data.outside.to_numpy()
    wrong = [False] * len(data)
    i = 1
    while i < len(data):
        jump = log(close[i] / close[i - 1])
        if outside[i] and abs(jump) > FAR:
            for j in range(i + 1, min(i + LONGEST, len(data) - 1) + 1):
                if not outside[j - 1]:
                    break
                if abs(log(close[j] / close[i - 1])) < BACK * abs(jump) and abs(log(close[j] / close[j - 1])) > (1 - BACK) * abs(jump):
                    wrong[i:j] = [True] * (j - i)
                    i = j
                    break
        i += 1
    data = data[[not w for w in wrong]]
    bodies = data[["Open", "Close"]]
    top = bodies.max(axis=1).rolling(3, center=True, min_periods=1).max() * (1 + LONG_WICK)
    bottom = bodies.min(axis=1).rolling(3, center=True, min_periods=1).min() * (1 - LONG_WICK)
    high = data.High.mask(data.outside & (data.High > top), bodies.max(axis=1))
    low = data.Low.mask(data.outside & (data.Low < bottom), bodies.min(axis=1))
    return data.assign(High=high, Low=low)


# ------------------------------------------------------------------ the line below the price
def sessions(data, closes):
    """The latest price of each time outside market hours, newest first, next to the close before it.

    data: from marked. closes: {day: official close}. The last candle of a day is used where one is missing.
    """
    market = data[~data.outside]
    last = {f"{day:%Y-%m-%d}": float(c) for day, c in market.Close.groupby(market.index.normalize()).last().items()}
    first = {f"{day:%Y-%m-%d}": day_opens for day, day_opens in market.index.to_series().groupby(market.index.normalize()).first().items()}
    closes = {day: closes.get(day, c) for day, c in last.items()}    # only finished market hours and today's
    found = []
    outside = data[data.outside]
    for day, rows in outside.groupby(outside.index.normalize()):
        day = f"{day:%Y-%m-%d}"
        before = rows if day not in first else rows[rows.index < first[day]]
        earlier = [d for d in closes if d < day]
        for kind, part, base in (("before", before, earlier[-1] if earlier else None), ("after", rows.drop(before.index), day)):
            if len(part) and base:
                price = float(part.Close.iloc[-1])
                found.append({"kind": kind, "day": day, "price": price, "change": price / closes[base] - 1, "time": candles.seconds(part.index[-1])})
    return found[::-1]


# ------------------------------------------------------------------ the watchlist
def fetch_quotes(symbols):
    """{symbol: its price outside market hours}, for all of them in one request. Without the stocks that have none right now."""
    reply = yf.data.YfData().get_raw_json(QUOTES, params={"symbols": ",".join(symbols)})
    return {q["symbol"]: found for q in reply["quoteResponse"]["result"] if (found := outside_price(q))}


def outside_price(quote):
    state = quote.get("marketState")
    if state == "REGULAR":
        return None
    # Between midnight and the first trade of the morning, the price of the evening before is still the newest
    for kind, name in (("before", "preMarket"), ("after", "postMarket")) if state == "PRE" else (("after", "postMarket"),):
        price, percent = num(quote.get(f"{name}Price")), num(quote.get(f"{name}ChangePercent"))
        if price and percent is not None:
            _, units = currencies.learn(quote["symbol"], quote.get("currency"))
            return {"kind": kind, "price": price / units, "change": percent / 100}
    return None


def extended_hours_router(connect, clean, history):
    """connect, clean and history: app.py's, passed in because app.py imports this file."""
    router = APIRouter()
    add_script(router, "trade/extended_hours.js")

    @router.get("/api/extended-hours")
    def watched():
        """For each stock on the watchlist. A stock without a price outside market hours is left out."""
        with closing(connect()) as con:
            symbols = [s for (s,) in con.execute("SELECT symbol FROM watchlist ORDER BY id")]
        if not symbols:
            return {}
        try:
            return quotes.get(tuple(symbols), lambda: fetch_quotes(symbols))
        except Exception as e:
            journal.warning("Yahoo didn't send prices outside market hours: %s", e)
            raise HTTPException(502, "Prices outside market hours are unavailable, try again shortly")

    @router.get("/api/extended-hours/{symbol}")
    def one(symbol: str):
        symbol = clean(symbol)
        data, _ = candles.short_candles(symbol, "1m", True)
        closes = {f"{d:%Y-%m-%d}": float(c) for d, c in history(symbol, "5d", adjust=False).Close.items()} if data.outside.any() else {}
        return {"symbol": symbol, "currency": currencies.currency_of(symbol), "sessions": sessions(data, closes)[:2]}

    return router
