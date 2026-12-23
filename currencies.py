"""Exchange rates, and which currency each stock trades in.

A portfolio counts everything in its own currency. Prices are converted at the rate of their own day, so an exchange
rate that moves shows up as a gain or a loss, as it would in a real account. Rates come from Yahoo, as the price of one
US dollar in each currency, and may be delayed.
"""
import re
import time
from bisect import bisect_right
from datetime import date, timedelta
from threading import Lock

import pandas as pd
import yfinance as yf
from fastapi import HTTPException

NAMES = {"USD": "US dollar", "CAD": "Canadian dollar", "EUR": "Euro", "GBP": "British pound", "AUD": "Australian dollar",
         "CHF": "Swiss franc", "JPY": "Japanese yen", "HKD": "Hong Kong dollar", "INR": "Indian rupee", "SGD": "Singapore dollar"}
SYMBOLS = {"USD": "$", "CAD": "CA$", "EUR": "€", "GBP": "£", "AUD": "A$", "JPY": "¥", "HKD": "HK$", "INR": "₹"}    # as the page writes them
SMALL_UNITS = {"GBp": ("GBP", 100), "GBX": ("GBP", 100), "ZAc": ("ZAR", 100), "ILA": ("ILS", 100)}    # Yahoo gives London prices in pence
FRESH_SECONDS = 60            # the page asks for the whole account every 3 minutes
OLDEST_SECONDS = 60 * 60      # an older rate is used this long if Yahoo doesn't answer
MARGIN_DAYS = 10              # so there is a rate on or before the first day, even around holidays
NEW_YORK_HOURS = ("TO", "V", "NE", "CN")    # Canadian markets, which open and close with the ones in New York

USUAL = {**dict.fromkeys(NEW_YORK_HOURS, "CAD"), **dict.fromkeys(("DE", "F", "PA", "AS", "BR", "MI", "MC", "LS", "HE", "VI", "IR"), "EUR"),
         "L": "GBP", "T": "JPY", "HK": "HKD", "AX": "AUD", "SW": "CHF", "NS": "INR", "BO": "INR", "SI": "SGD"}    # Yahoo's codes for markets

listed = {}             # symbol -> currency, learned from every download
kept = {}               # currency -> (time, first day asked for, days, rates)
loading = Lock()        # two requests share one round of downloads


# ------------------------------------------------------------------ stocks
def learn(symbol, unit):
    """Remembers what Yahoo says a stock trades in. Returns its currency, and how many of Yahoo's units are one of it."""
    currency, units = SMALL_UNITS.get(unit, (unit, 1))
    if not re.fullmatch("[A-Z]{3}", currency or ""):
        raise HTTPException(400, f"Yahoo doesn't say which currency {symbol} trades in")
    listed[symbol] = currency
    return currency, units


def currency_of(symbol):
    """What a stock trades in. Before its prices were loaded, this goes by its market."""
    return listed.get(symbol) or USUAL.get(symbol.rpartition(".")[2] if "." in symbol else "", "USD")


def keeps_new_york_hours(symbol):
    """Whether a stock trades from 9:30 AM to 4 PM New York time. Yahoo adds a dot and a code to all others."""
    return "." not in symbol or symbol.rsplit(".", 1)[1] in NEW_YORK_HOURS


def money(amount, currency="USD"):
    digits = 0 if currency == "JPY" else 2
    text = f"{SYMBOLS.get(currency, currency + ' ')}{abs(amount):,.{digits}f}"
    return f"-{text}" if amount < 0 else text


# ------------------------------------------------------------------ rates
def download(currency, start):
    closes = yf.Ticker(f"{currency}=X").history(start=start)["Close"].dropna()
    closes = closes[(closes > 0) & (closes < float("inf"))]
    if closes.empty:
        raise ValueError("no rates")
    by_day = {d.strftime("%Y-%m-%d"): float(c) for d, c in closes.items()}    # Yahoo can list today twice. The later one is newer
    return list(by_day), list(by_day.values())


def per_dollar(currency, start):
    """(days, what one US dollar cost on each), since a few days before start."""
    if currency == "USD":
        return [start], [1.0]
    with loading:
        when, first, *rows = kept.get(currency, (0, "9999", [], []))
        age = time.time() - when
        if first <= start and age < FRESH_SECONDS:
            return rows
        first = min(first, start)    # so that a short request doesn't throw a long history away
        try:
            rows = download(currency, (date.fromisoformat(first) - timedelta(days=MARGIN_DAYS)).isoformat())
        except Exception:
            if when and kept[currency][1] <= start and age < OLDEST_SECONDS:
                return rows
            raise HTTPException(502, "Exchange rates are unavailable right now. Try again shortly.")
        kept[currency] = (time.time(), first, *rows)
        return rows


def on_day(rows, day):
    """The rate on a day, or the last one before it on a weekend or holiday."""
    days, rates = rows
    return rates[max(bisect_right(days, day) - 1, 0)]


def converter(source, target, start):
    """A function that gives what one unit of source was worth in target on a day such as 2026-12-22."""
    if source == target:
        return lambda day: 1.0
    old, new = per_dollar(source, start), per_dollar(target, start)
    return lambda day: on_day(new, day) / on_day(old, day)


def rate(source, target, day=None):
    """What one unit of source is worth in target, on a day or now."""
    today = date.today().isoformat()
    return converter(source, target, min(day or today, today))(day or "9999")


def convert_market_data(symbol, closes, dividends, target, start):
    """A stock's closes and dividends in another currency.

    A dividend uses the last rate from before its day. That one is final, so the cash it brought can't change later.
    """
    source = currency_of(symbol)
    if source == target:
        return closes, dividends
    on = converter(source, target, start)
    before = lambda day: (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    return [(d, c * on(d)) for d, c in closes], [(d, x * on(before(d))) for d, x in dividends]


def daily_rates(days, source, target):
    """What one unit of source was worth in target on each day of a pandas index."""
    first = days[0].strftime("%Y-%m-%d")

    def per_day(currency):
        known, rates = per_dollar(currency, first)
        found = pd.Series(rates, index=pd.DatetimeIndex(known))
        return found.reindex(found.index.union(days)).ffill().bfill().reindex(days)

    return per_day(target) / per_day(source)


def convert_closes(columns, target):
    """{symbol: closes as a pandas series by day} in another currency."""
    return {s: closes if currency_of(s) == target else closes * daily_rates(closes.index, currency_of(s), target) for s, closes in columns.items()}
