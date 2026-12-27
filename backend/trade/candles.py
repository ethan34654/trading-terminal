"""Candles of an hour or a minute each, for the price chart and its technical analysis.

Yahoo keeps 1-minute prices for the past week or so (8 trading days per request) and hourly ones for 730 trading days. All
of them come in one request, so the whole lot is downloaded once and the chart's range is cut from it. The candles before
that range are what the averages on the chart start with. Dividends aren't counted in short candles, but splits are.

1-minute candles can also have the ones before and after market hours. extended_hours.py says which those are.
"""
import pandas as pd
import yfinance as yf
from fastapi import HTTPException

from backend.common import currencies
from backend.common.shared import num
from backend.common.yahoo import PRICES, Together, sound
from backend.portfolio.performance import MARKET_TIME
from backend.trade import extended_hours

SIZES = {"1d": "daily", "1h": "hourly", "1m": "1-minute"}
RANGES = {"1d": ("1mo", "6mo", "1y", "5y"), "1h": ("5d", "1mo", "6mo", "2y"), "1m": ("1d", "5d", "7d")}    # index.html has the same list
FETCH = {"1h": "730d", "1m": "8d"}
BACK = {"1mo": pd.DateOffset(months=1), "6mo": pd.DateOffset(months=6), "2y": pd.DateOffset(years=2)}

downloads = Together(20)    # seconds, as in app.py: the chart and its technical analysis ask right after each other


def seconds(time):
    """The clock at the exchange, as if it were UTC, because the chart writes every time in UTC."""
    return int(time.tz_localize(None).timestamp())


def download(symbol, interval, outside=False):
    try:
        ticker = yf.Ticker(symbol)
        data = ticker.history(period=FETCH[interval], interval=interval, auto_adjust=True, prepost=outside)
        data = data if data.empty else sound(data, symbol=symbol, daily=False)
        about = {} if data.empty else ticker.history_metadata
    except Exception:
        raise HTTPException(502, "Price data unavailable, try again shortly")
    if data.empty:
        raise HTTPException(404, f"Yahoo has no {SIZES[interval]} prices for {symbol} right now. Try 1-day candles")
    if outside:
        data = extended_hours.marked(data, about.get("tradingPeriods"))
    _, units = currencies.learn(symbol, about.get("currency"))
    # The official price can differ from the last candle after the closing auction, and it is what a trade fills at
    price = (num(about.get("regularMarketPrice")) or float(data.Close.iloc[-1])) / units
    return data.assign(**(data[PRICES] / units)), price


def short_candles(symbol, interval, outside=False):
    """Every candle that Yahoo has of this size, and the latest price of market hours. In the stock's own currency.

    outside: also the candles before and after market hours. The column "outside" then says which those are.
    """
    return downloads.get((symbol, interval, outside), lambda: download(symbol, interval, outside))


def market_hours(interval):
    """[(open, close), ...] of each US trading day that Yahoo has candles of this size for, oldest first. It knows about holidays and half days.

    The candles themselves can stop early: on a half day, Yahoo lacks the last quarter of an hour of many stocks.
    """
    def load():
        try:
            ticker = yf.Ticker("SPY")
            ticker.history(period=FETCH[interval], interval=interval)
            hours = ticker.history_metadata["tradingPeriods"]
            return sorted(zip(hours["start"].dt.tz_convert(MARKET_TIME), hours["end"].dt.tz_convert(MARKET_TIME)))
        except Exception:
            raise HTTPException(502, "Price data unavailable, try again shortly")
    return downloads.get(("hours", interval), load)


def within(data, period):
    """The candles of a range, counted back from the newest one. A number of days means trading days.

    A day counts once its market hours began, so early in the morning the evening before is still there.
    """
    if period.endswith("d"):
        days = data.index.normalize()
        opened = days[~data.outside] if "outside" in data else days
        return data[days >= (opened if len(opened) else days).unique()[-int(period[:-1]):][0]]
    return data[data.index >= data.index[-1].normalize() - BACK[period]]


def candles_of(symbol, interval, period, outside=False):
    data, price = short_candles(symbol, interval, outside)
    data = within(data, period)
    marks = data.outside if outside else [False] * len(data)
    zone = str(data.index.tz)
    return {"price": price, "zone": zone.split("/")[-1].replace("_", " "),
            "candles": [{"time": seconds(t), "open": o, "high": h, "low": low, "close": c, **({"outside": True} if mark else {})}
                        for (t, o, h, low, c), mark in zip(data[PRICES].itertuples(), marks)]}
