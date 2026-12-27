"""What the account was worth by minute, by hour and by day, for the graph "Your portfolio over time".

The days are those of performance.py. Within a day the account is followed from trade to trade, with the hourly or 1-minute
prices of candles.py during US market hours. Each point is the end of its minute or hour. A day ends at the same closing prices as in the daily graph, and the newest point uses the
prices of the page's total. Exchange rates, bonds and options have one price a day here, which counts from the end of that day.

Cash you add or withdraw changes what the account is worth, but it is never a gain or a loss.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pandas as pd
from fastapi import APIRouter, HTTPException

from backend.common import currencies
from backend.common.shared import add_script
from backend.portfolio import portfolios
from backend.portfolio.performance import MARKET_TIME
from backend.trade import candles
from backend.trails import account as how, traced

RANGES = {"1m": ("1d", "5d", "7d"), "1h": ("5d", "1mo", "6mo"), "1d": ("1mo", "6mo", "1y", "all")}    # portfolio_time.js has the same list
LENGTH = {"1m": 60, "1h": 3600}    # seconds
BACK = {"1mo": pd.DateOffset(months=1), "6mo": pd.DateOffset(months=6), "1y": pd.DateOffset(years=1)}
QUIET = 5 * 60    # seconds without a price before the close that are worth a word
CLOSE_HOUR = 16
FLOW, TRADE, PRICE, CLOSE = range(4)    # what happens at the same moment happens in this order


def moment(ts):
    """Seconds since 1970 of a time in trades.db, which is in UTC."""
    return datetime.fromisoformat(ts).replace(tzinfo=timezone.utc).timestamp()


def at_hour(day, hour=0):
    return datetime.fromisoformat(day).replace(hour=hour, tzinfo=MARKET_TIME).timestamp()


def step(last, value, early, late):
    """A point's growth after the one before it. early: cash added, late: cash removed, which is below zero."""
    base = last["value"] + early
    return last["growth"] * (value - late) / base if base > 0.005 else last["growth"]


# ------------------------------------------------------------------ hours and minutes
def follow(past, clock, prices):
    """The account at the end of each candle, and what it was worth before the first one.

    past: app.account_history's. clock: [(time to show, day, when the candle ends), ...], oldest first, from the start of a day.
    prices: {stock: [(when the candle ends, price in the portfolio's currency), ...]}. What isn't in it keeps the close of the day before.
    """
    ends = {day: end for _, day, end in clock}    # the last candle of each day
    events = [(moment(ts) if ts else at_hour(trade[0]), TRADE, trade[1:]) for ts, trade in past["timed"]]
    events += [(moment(ts), FLOW, (amount, True)) for ts, amount in past["timed_changes"]]
    events += [(at_hour(d["date"]), FLOW, (d["amount"], False)) for d in [*past["dividends"], *past["short_dividends"], *past["interest"]]]
    for key in {trade[1] for _, trade in past["timed"]}:
        events += [(ends.get(day) or at_hour(day, CLOSE_HOUR), CLOSE, (key, close)) for day, close in past["closes"].get(key, ())]
        events += [(end, PRICE, (key, price)) for end, price in prices.get(key.removeprefix("short:") if isinstance(key, str) else None, ()) if end <= clock[-1][2]]    # one after the last candle of CLOCK would replace the closing price
    events.sort(key=lambda e: e[:2])    # a stable sort, so trades at one moment keep their order

    cash, held, price, done = past["start"], {}, {}, 0

    def run(until):
        """Everything up to a moment, or all that is left. Gives the cash that was added and removed on the way."""
        nonlocal cash, done
        added = removed = 0
        while done < len(events) and (until is None or events[done][0] <= until):
            _, kind, what = events[done]
            if kind == FLOW:
                amount, yours = what
                cash += amount
                added += amount if yours and amount > 0 else 0
                removed += amount if yours and amount < 0 else 0
            elif kind == TRADE:
                key, side, qty, paid = what
                signed = float(qty if side == "buy" else -qty)
                cash -= signed * float(paid)
                held[key] = held.get(key, 0) + signed
                price[key] = float(paid)
            else:
                price[what[0]] = what[1]
            done += 1
        return added, removed

    def worth():
        return cash + sum(qty * price[key] for key, qty in held.items() if qty)

    first = moment(past["first_ts"])
    clock = [c for c in clock if c[2] > first]
    if not clock:
        return past["start"], []
    midnight = at_hour(clock[0][1])
    if midnight > first:
        run(midnight - 1)
    base = worth()
    last, flows, points = {"value": base, "growth": 1}, 0, []
    for n, (shown, _, end) in enumerate(clock, 1):
        added, removed = run(end if n < len(clock) else None)    # the last point takes everything, so it matches the total at the top of the page
        flows += added + removed
        value = worth()
        last = {"time": shown, "value": value, "gain": value - base - flows, "growth": step(last, value, added, removed)}
        points.append(last)
    return base, points


def needed(past, since):
    """The keys of everything that was held at a moment or traded after it."""
    held, found = {}, set()
    for ts, (day, key, side, qty, _) in past["timed"]:
        if (moment(ts) if ts else at_hour(day)) >= since:
            found.add(key)
        held[key] = held.get(key, 0) + (qty if side == "buy" else -qty) * (key not in found)
    return found | {key for key, qty in held.items() if abs(qty) > 1e-6}


def open_days(size, period, now):
    """The market hours of the days in a range, as candles.market_hours gives them. A day counts once it has begun."""
    days = [d for d in candles.market_hours(size) if d[0].timestamp() < now]
    if period.endswith("d"):
        return days[-int(period[:-1]):]
    first = days[-1][0].normalize() - candles.BACK[period]
    return [d for d in days if d[0] >= first]


def ticks(days, length, now):
    """follow's clock: the end of every minute or hour that the market was open. The last one of a day ends with it, or now."""
    clock = []
    for opened, closed in days:
        last = min(closed.timestamp(), now // 60 * 60)
        ends = [*range(int(opened.timestamp()) + length, int(last), length), last]
        clock += [(candles.seconds(pd.Timestamp(end, unit="s", tz=MARKET_TIME)), opened.strftime("%Y-%m-%d"), end) for end in ends if end > opened.timestamp()]
    return clock


def short(past, size, period):
    """by hour or by minute"""
    length, now = LENGTH[size], time.time()
    days = open_days(size, period, now)
    clock = ticks(days, length, now)
    if not clock:    # the first minute of the oldest day
        return {"base": past["start"], "points": [], "daily_only": [], "others": False, "abroad": False}
    closed = {d[0].strftime("%Y-%m-%d"): d[1].timestamp() for d in days}
    start = at_hour(max(clock[0][1], past["first_trade"]))
    keys = needed(past, start)
    stocks = sorted({key.removeprefix("short:") for key in keys if isinstance(key, str)})
    own = portfolios.current().currency

    def load(symbol):
        try:
            found = candles.short_candles(symbol, size)[0]
        except HTTPException:
            return None
        found = found[found.index >= pd.Timestamp(start, unit="s", tz="UTC")]
        rate = currencies.converter(currencies.currency_of(symbol), own, past["first_trade"])
        # The last hour of a day is only half of one
        return [(max(min(t.timestamp() + length, closed.get(t.strftime("%Y-%m-%d"), float("inf"))), t.timestamp() + 60), float(c) * rate(t.strftime("%Y-%m-%d"))) for t, c in found.Close.items()]

    with ThreadPoolExecutor(8) as pool:
        prices = dict(zip(stocks, pool.map(load, stocks)))
    base, points = follow(past, clock, {s: rows for s, rows in prices.items() if rows})
    early = {s: max(end for end, _ in rows) for s, rows in prices.items() if rows} if clock[-1][2] == days[-1][1].timestamp() else {}
    early = {s: end for s, end in early.items() if end < clock[-1][2] - QUIET}
    gap = {"symbols": list(early), "since": candles.seconds(pd.Timestamp(min(early.values()), unit="s", tz=MARKET_TIME)), "until": clock[-1][0]} if early and points else None
    return {"base": base, "points": points, "gap": gap, "daily_only": [s for s, rows in prices.items() if rows is None], "others": any(not isinstance(key, str) for key in keys),
            "abroad": any(currencies.currency_of(s) != own for s in stocks)}


# ------------------------------------------------------------------ days
def daily(points, period):
    """points: performance.compare's. The first one that is given is the start of the range."""
    if period != "all":
        since = (pd.Timestamp(points[-1]["time"]) - BACK[period]).strftime("%Y-%m-%d")
        points = points[max(sum(p["time"] <= since for p in points) - 1, 0):]
    base, flows, found = points[0], 0, []
    for p in points:
        flows += p["changed"] if p is not base else 0
        found.append({"time": p["time"], "value": p["account"], "gain": p["account"] - base["account"] - flows, "growth": p["growth"] / base["growth"] if base["growth"] else 1})
    return {"base": base["account"], "points": found if len(found) > 1 else [], "daily_only": [], "others": False, "abroad": False}


# ------------------------------------------------------------------ compared with before
def since(points, base, when):
    """How much the last point is above or below the last one that when(time) is true for, or the start of the points."""
    now = points[-1]
    before = next((p for p in reversed(points[:-1]) if when(p["time"])), {"value": base, "gain": 0, "growth": 1})
    return {"gain": now["gain"] - before["gain"], "part": now["growth"] / before["growth"] - 1 if before["growth"] else None, "value": before["value"]}


def compared(minutes, days):
    """{name: since's answer} for the lengths of time the account has existed for. minutes: short's by minute or None, days: daily's for all days."""
    found = {}
    if minutes and minutes["points"]:
        points, base = minutes["points"], minutes["base"]
        now = points[-1]["time"]
        for name, limit in (("minute", now - 60), ("hour", now - 3600), ("day", now // 86400 * 86400)):    # the clock is New York's, so its days are too
            found[name] = since(points, base, lambda t, limit=limit: t <= limit)
    if days["points"]:
        points, newest = days["points"], pd.Timestamp(days["points"][-1]["time"])
        for name, length in (("week", pd.DateOffset(days=7)), ("month", BACK["1mo"]), ("year", BACK["1y"])):
            limit = (newest - length).strftime("%Y-%m-%d")
            if points[0]["time"] <= limit:
                found[name] = since(points, days["base"], lambda t, limit=limit: t <= limit)
        found["all"] = since(points, days["base"], lambda t: False)
    return found


def portfolio_time_router(account_history, performance):
    """Both from app.py, passed in because app.py imports this file."""
    router = APIRouter()
    add_script(router, "portfolio/portfolio_time.js")

    @router.get("/api/portfolio-time")
    @traced(how.over_time)
    def over_time(size: str = "1d", period: str = "all"):
        """The account's value and gain at each minute, hour or day of a range."""
        if period not in RANGES.get(size, ()):
            raise HTTPException(400, "Invalid period")
        about = {"size": size, "period": period}
        past = account_history()
        if not past:
            return {**about, "first_trade": None, "missing": [], "base": 0, "points": [], "compared": {}}
        days = performance()["points"]
        found = daily(days, period) if size == "1d" else short(past, size, period)
        try:
            minutes = found if size == "1m" else short(past, "1m", "1d")
        except HTTPException:
            minutes = None    # the graph itself doesn't need them
        return {**about, "first_trade": past["first_trade"], "missing": past["missing"], **found, "compared": compared(minutes, daily(days, "all")),
                "compared_at": minutes["points"][-1]["time"] if minutes and minutes["points"] else None}

    return router
