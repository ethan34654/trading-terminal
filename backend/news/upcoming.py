"""Upcoming earnings dates for the stocks you hold or watch, and a forecast of your holdings' dividends over the next year.

The forecast repeats what each company already pays. It never touches the paper account. cash.py pays the real dividends.
"""
import calendar
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta
from statistics import mean, median_low
from threading import Lock

import yfinance as yf
from fastapi import APIRouter, HTTPException

from backend.common import currencies
from backend.common.shared import add_script
from backend.common.yahoo import RETRY_SECONDS
from backend.portfolio.performance import MARKET_TIME
from backend.trails import account as how, traced

KEEP_SECONDS = 12 * 3600     # these change rarely, and the page can ask far more often
OLDEST_SECONDS = 7 * 86400   # how long an older answer stands in when Yahoo doesn't answer
FUNDS = ("ETF", "MUTUALFUND")
YEAR = 365
ONE_OFF = 2.5                # times the largest regular payment of the past year or so
SIMILAR_YEAR = 400           # a year, with room for a payment that comes a few weeks later than last year's

cache = {}           # (what, symbol, version) -> (time it was downloaded, time to ask again, value)
loading = Lock()     # two open tabs share one round of downloads


# ------------------------------------------------------------------ data
def remember(key, fetch, keep=KEEP_SECONDS):
    """(value, time it was downloaded). A failed download keeps the older value for up to a week, or gives None if there isn't one."""
    checked, again, value = cache.get(key, (None, 0, None))
    if time.time() >= again:
        try:
            value, checked = fetch(), time.time()
            again = checked + keep
        except Exception:
            again = time.time() + RETRY_SECONDS
            if checked and time.time() - checked > max(OLDEST_SECONDS, keep):
                value = checked = None
        cache[key] = checked, again, value
    return value, checked


def fetch_dividends(symbol):
    """Dividends per share by the date the stock starts trading without them, in today's shares, and whether it's a fund."""
    ticker = yf.Ticker(symbol)
    data = ticker.history(period="5y", auto_adjust=False)
    if data.empty:
        raise ValueError("no prices")    # an outage looks the same as a delisted stock
    _, units = currencies.learn(symbol, ticker.history_metadata["currency"])
    paid = data["Dividends"] / units
    return {"fund": ticker.history_metadata.get("instrumentType") in FUNDS,
            "paid": [(d.date(), float(x)) for d, x in paid[paid > 0].items()]}


def fetch_calendar(symbol):
    found = yf.Ticker(symbol).calendar
    if not found:
        raise ValueError("no answer")    # also what Yahoo gives for funds, which don't report earnings
    return found


# ------------------------------------------------------------------ earnings
def next_earnings(found, today):
    """The next report in Yahoo's calendar for one stock, or None if it has no date from today on."""
    dates = sorted(found.get("Earnings Date") or [])
    if not dates or dates[-1] < today:
        return None
    expected = found.get("Earnings Average")
    return {
        "from": dates[0].isoformat(), "to": dates[-1].isoformat(),
        # Older yfinance versions don't pass on whether the date is an estimate, so only a clear "no" counts as confirmed
        "confirmed": found.get("Is Earnings Date Estimate") is False and dates[0] == dates[-1],
        "eps": float(expected) if isinstance(expected, (int, float)) and expected == expected else None,
    }


# ------------------------------------------------------------------ dividends
def split_one_offs(paid):
    """Regular payments, and unusually large ones that nothing before or after them suggests will repeat."""
    regular, one_off = [], []
    for i, (day, amount) in enumerate(paid):
        year = timedelta(days=SIMILAR_YEAR)
        before = [a for d, a in regular if day - d <= year]
        after = [a for d, a in paid[i + 1:] if d - day <= year]
        if before and amount > ONE_OFF * max(before) and not any(a >= amount / 2 for a in after):
            one_off.append((day, amount))
        else:
            regular.append((day, amount))
    return regular, one_off


def payments_a_year(regular):
    days = [d for d, _ in regular[-6:]]
    gap = median_low(b - a for a, b in zip(days, days[1:])).days
    return next((n for longest, n in ((10, 52), (45, 12), (135, 4), (270, 2)) if gap <= longest), 1)


def later(day, a_year, count):
    """The day `count` payments after `day`, moved back to a Friday if it falls on a weekend."""
    if a_year == 52:
        return day + timedelta(weeks=count)
    months = day.month - 1 + count * 12 // a_year
    year, month = day.year + months // 12, months % 12 + 1
    found = date(year, month, min(day.day, calendar.monthrange(year, month)[1]))
    return found - timedelta(days=max(0, found.weekday() - 4))


def forecast(paid, fund, listed, today):
    """The payments expected over the next year for one share.

    paid: [(date, amount), ...], oldest first
    listed: the next date in Yahoo's calendar, or None
    """
    regular, one_off = split_one_offs(paid)
    recent = [{"date": d.isoformat(), "amount": a} for d, a in one_off if (today - d).days < YEAR]
    result = {"payments": [], "one_off": recent, "a_year": None, "basis": None, "last": None}
    if not regular:
        return {**result, "why": "none"}
    last = regular[-1][0]
    result["last"] = last.isoformat()
    if len(regular) < 2:
        return {**result, "why": "stopped" if (today - last).days > YEAR * 1.5 else "new"}
    a_year = payments_a_year(regular)
    gap = YEAR / a_year
    result["a_year"] = a_year
    if (today - last).days > gap * 1.5 + 15:
        return {**result, "why": "stopped"}

    # Companies that pay often tend to keep the same amount until they change it, so the latest one is the best guide.
    # Funds pay whatever they collected, and one of two half-year payments is often larger, so those repeat the past year.
    latest = [a for _, a in regular[-a_year:]]
    if a_year <= 2:
        basis, amounts = "repeat", latest
    elif fund:
        basis, amounts = "average", [mean(latest)]
    else:
        basis, amounts = "latest", latest[-1:]

    # The same weekday a year after each past payment fits better than counting months from the last one
    year_on = [d + timedelta(weeks=52) for d, _ in regular]
    end = today + timedelta(days=YEAR)
    payments = []
    for count in range(1, a_year + 1):
        day = later(last, a_year, count)
        near = min(year_on, key=lambda d: abs(d - day))
        if a_year < 52 and abs((near - day).days) < gap / 2:
            day = near
        is_listed = count == 1 and listed is not None and listed > today and abs((listed - day).days) < gap / 2
        if is_listed:
            day = listed
        if day > end:
            break
        payments.append({"date": max(day, today).isoformat(), "amount": amounts[(count - 1) % len(amounts)],
                         "listed": is_listed, "due": day <= today})
    return {**result, "payments": payments, "basis": basis, "why": None}


# ------------------------------------------------------------------ page
def upcoming(holdings, versions, held, watched, today):
    """holdings: portfolio()'s, or None if they are unavailable. versions: {symbol: its splits}, because a split changes past dividends."""
    symbols = list(dict.fromkeys([*held, *watched]))

    def load(symbol):
        past, past_at = remember(("dividends", symbol, versions.get(symbol, ())), lambda: fetch_dividends(symbol))
        fund = bool(past and past["fund"])
        dates, dates_at = (None, None) if fund else remember(("calendar", symbol), lambda: fetch_calendar(symbol))
        return {"past": past, "fund": fund, "dates": dates, "times": [t for t in (past_at, dates_at) if t]}

    with loading, ThreadPoolExecutor(4) as pool:
        loaded = dict(zip(symbols, pool.map(load, symbols)))

    earnings, no_date, funds, failed = [], [], [], []
    for symbol, found in loaded.items():
        if found["fund"]:
            funds.append(symbol)
        elif found["dates"] is None:
            failed.append(symbol)
        elif report := next_earnings(found["dates"], today):
            earnings.append({"symbol": symbol, "held": symbol in held, "currency": currencies.currency_of(symbol), **report})
        else:
            no_date.append(symbol)
    earnings.sort(key=lambda e: (e["from"], e["symbol"]))

    dividends = None
    if holdings is not None:
        dividends = {"stocks": [], "failed": []}
        for h in holdings:
            found = loaded[h["symbol"]]
            if found["past"] is None:
                dividends["failed"].append(h["symbol"])
                continue
            expected = forecast(found["past"]["paid"], found["fund"], (found["dates"] or {}).get("Ex-Dividend Date"), today)
            # What a share pays stays in the stock's currency. rate turns it into the portfolio's
            dividends["stocks"].append({"symbol": h["symbol"], "qty": h["qty"], "value": h["value"], "currency": h["currency"], "rate": h["rate"], **expected,
                                        "income": h["qty"] * h["rate"] * sum(p["amount"] for p in expected["payments"])})
        dividends["stocks"].sort(key=lambda s: (-s["income"], s["symbol"]))
        dividends["income"] = sum(s["income"] for s in dividends["stocks"])
        dividends["value"] = sum(s["value"] for s in dividends["stocks"])
    times = [t for found in loaded.values() for t in found["times"]]
    return {"today": today.isoformat(), "checked_at": min(times) if times else None,
            "earnings": {"reports": earnings, "no_date": no_date, "funds": funds, "failed": failed},
            "dividends": dividends}


def load_upcoming(connect, portfolio):
    """upcoming() for the stocks you hold and watch now."""
    with closing(connect()) as con:
        traded = [s for (s,) in con.execute("SELECT DISTINCT symbol FROM trades")]
        watched = [s for (s,) in con.execute("SELECT symbol FROM watchlist ORDER BY id")]
    holdings, versions, held, problem = None, {}, traded, None
    try:
        account = portfolio()
        holdings = account["holdings"]
        held = [h["symbol"] for h in holdings]
        for s in account["splits"]:
            versions[s["symbol"]] = (*versions.get(s["symbol"], ()), s["date"])
    except HTTPException as e:
        problem = e.detail    # earnings dates don't need prices, so show those of every stock traded so far
    today = datetime.now(MARKET_TIME).date()
    return {**upcoming(holdings, versions, held, watched, today), "watchlist": watched, "problem": problem}


def upcoming_router(connect, portfolio):
    router = APIRouter()

    add_script(router, "news/upcoming.js")

    @router.get("/api/upcoming")
    @traced(how.upcoming)
    def listing():
        return load_upcoming(connect, portfolio)

    return router
