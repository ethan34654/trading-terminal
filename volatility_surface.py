"""Options tab: how implied volatility differs between strikes and expiration dates, and how it compares with the stock's own past.

The prices are those of the option chain in options.py. The chain works out each volatility with the stock's yearly dividend, which
leaves a small step between puts and calls. Here the calls and puts of a date first say which stock price they expect (put-call
parity), so the two sides meet.

Yahoo has no past implied volatility, so "historical" is always how much the stock really moved.
"""
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from forecast import load
from forecast_models.base import YEAR
from forecast_models.options import greeks, implied_volatility
from options import MARKET_TIME, YEAR_DAYS, get_chain, get_expiries, seconds_left

ROOT = Path(__file__).parent
WANTED_DAYS = (7, 14, 21, 30, 45, 60, 90, 120, 180, 270, 365, 545, 730)    # the closest date to each is used
LEAST_DAYS = 5           # with less time left, a few cents change the volatility too much
LEAST_POINTS = 5         # strikes a date needs
LEAST_DELTA = 0.01       # options further out cost next to nothing
WIDE = 0.6               # a gap between bid and ask above this part of the price says too little, unless it is only a few cents
REACHES = (0.12, 0.18, 0.3, 0.6)    # how far the surface can go below and above today's price
STEPS = 12               # columns on each side of today's price
HOLE = 0.15              # strikes further apart than this part of the price aren't connected
WINDOWS = (10, 21, 42, 63, 126, 252)    # trading days
PAST_YEARS = 3
MONTH = 30


def pick_dates(days):
    """days: date -> days left. The dates closest to the wanted ones, soonest first."""
    usable = {d: n for d, n in days.items() if n >= LEAST_DAYS}
    return sorted({min(usable, key=lambda d: abs(usable[d] - want)) for want in WANTED_DAYS}) if usable else []


def expected_price(chain):
    """What the stock should cost on the last day according to calls and puts with the same strike, or None."""
    both = [r for r in chain["rows"] if r["call"] and r["put"] and r["call"]["quoted"] and r["put"]["quoted"]]
    near = sorted(both, key=lambda r: abs(r["strike"] - chain["stock"]))[:5]
    if len(near) < 3:
        return None
    found = float(np.median([r["strike"] + math.exp(chain["rate"] * chain["years"]) * (r["call"]["price"] - r["put"]["price"]) for r in near]))
    return found if abs(found / chain["stock"] - 1) < 0.05 + 0.1 * chain["years"] else None    # further off, some prices are out of date


def usable(option, day):
    """Quoted with a sensible gap between bid and ask, or without quotes, traded on the day the prices are from."""
    if not option or not option["price"]:
        return False
    if option["quoted"]:
        gap = option["ask"] - option["bid"]
        return gap <= max(WIDE * option["price"], 0.1)
    return bool(option["traded"]) and datetime.fromisoformat(option["traded"]).astimezone(MARKET_TIME).date() == day


def read_smile(chain):
    """One date: a volatility for each strike, and the numbers that sum them up. None if too few options have a usable price."""
    stock, years, rate = chain["stock"], chain["years"], chain["rate"]
    middle = expected_price(chain)
    dividend = chain["dividend"] if middle is None else rate - math.log(middle / stock) / years
    middle = middle or stock * math.exp((rate - dividend) * years)
    day = datetime.fromisoformat(chain["at"]).astimezone(MARKET_TIME).date()
    points = []
    for row in chain["rows"]:
        # The side that has no value of its own yet. It trades more, and using it early doesn't matter for its price
        kind = "call" if row["strike"] >= middle else "put"
        option = row[kind]
        if not usable(option, day):
            continue
        volatility = implied_volatility(kind, option["price"], stock, row["strike"], years, rate, dividend)
        if volatility is None:
            continue
        delta = greeks(kind, stock, row["strike"], years, rate, volatility, dividend)["delta"]
        if abs(delta) >= LEAST_DELTA:
            points.append({"strike": row["strike"], "at": row["strike"] / stock, "volatility": volatility, "kind": kind, "delta": delta, "quoted": option["quoted"]})
    quoted = [p for p in points if p["quoted"]]
    points = quoted if len(quoted) >= LEAST_POINTS else points    # last trades only where nobody quotes, as on some evenings
    if len(points) < LEAST_POINTS or not points[0]["strike"] < middle < points[-1]["strike"]:
        return None
    level = float(np.interp(math.log(middle), [math.log(p["strike"]) for p in points], [p["volatility"] for p in points]))
    put, call = at_delta(points, "put"), at_delta(points, "call")
    return {"expiry": chain["expiry"], "days": chain["days"], "expected": middle, "level": level, "put": put, "call": call,
            "tilt": None if put is None or call is None else call - put, "points": points, "quoted": points[0]["quoted"]}


def at_delta(points, kind, size=0.25):
    """The volatility of the put or call that moves 25 cents when the stock moves a dollar, the usual yardstick. None if the strikes don't reach it."""
    known = sorted((abs(p["delta"]), p["volatility"]) for p in points if p["kind"] == kind)
    if not known or not known[0][0] <= size <= known[-1][0]:
        return None
    return float(np.interp(size, *zip(*known)))


def across(points, places):
    """The volatility at each place (strike / price), between the strikes that exist and never beyond them."""
    have, volatility = np.log([p["at"] for p in points]), [p["volatility"] for p in points]
    row = []
    for place in places:
        i = int(np.searchsorted(have, math.log(place)))
        exact = next((j for j in (i - 1, i) if 0 <= j < len(have) and abs(have[j] - math.log(place)) < 1e-9), None)
        if exact is not None:
            row.append(volatility[exact])
        elif 0 < i < len(have) and points[i]["at"] - points[i - 1]["at"] <= HOLE:
            row.append(float(np.interp(math.log(place), have[i - 1:i + 1], volatility[i - 1:i + 1])))
        else:
            row.append(None)
    return row


def at_days(smiles, days):
    """The volatility at today's price for this many days, between two dates. Variance adds up over time, so that is what is mixed."""
    have = [s["days"] for s in smiles]
    if not have[0] <= days <= have[-1]:
        return min(smiles, key=lambda s: abs(s["days"] - days))["level"]
    return math.sqrt(float(np.interp(days, have, [s["level"] ** 2 * s["days"] for s in smiles])) / days)


def real_volatility(closes, implied):
    """How much the stock moved over windows of different lengths, and each day of the past year. None without enough prices."""
    moves = np.log(closes).diff().dropna()
    if len(moves) < WINDOWS[1] + 5:
        return None
    windows = []
    for length in WINDOWS:
        past = (moves.rolling(length).std() * math.sqrt(YEAR)).dropna().iloc[-PAST_YEARS * YEAR:]
        if len(past) >= length:    # fewer are practically the same window
            low, usual, high = np.quantile(past, [0.1, 0.5, 0.9])
            windows.append({"length": length, "days": length * YEAR_DAYS / YEAR, "low": float(low), "usual": float(usual), "high": float(high), "now": float(past.iloc[-1])})
    month = (moves.rolling(WINDOWS[1]).std() * math.sqrt(YEAR)).dropna().iloc[-YEAR:]
    return {"windows": windows, "month": float(month.iloc[-1]), "below": float((month < implied).mean()), "days": len(month),
            "past": [[d.strftime("%Y-%m-%d"), float(v)] for d, v in month.items()]}


def get_surface(symbol):
    now = datetime.now(MARKET_TIME)
    wanted = pick_dates({d: seconds_left(d, now) / 86400 for d in get_expiries(symbol, now)})
    if not wanted:
        raise HTTPException(404, f"{symbol} has no options with at least {LEAST_DAYS} days left")

    def fetch(expiry):
        try:
            return get_chain(symbol, expiry)
        except HTTPException as problem:
            return problem
    with ThreadPoolExecutor(6) as pool:
        chains = list(pool.map(fetch, wanted))
    good = [c for c in chains if isinstance(c, dict)]
    if not good:
        raise chains[0]
    smiles = [s for s in map(read_smile, good) if s]
    if not smiles:
        raise HTTPException(404, f"Too few options on {symbol} have a usable price right now. Try again while the market is open")
    latest = max(good, key=lambda c: c["at"])
    month = at_days(smiles, MONTH)
    try:
        real = real_volatility(load(symbol).Close, month)
    except Exception:
        real = None    # the surface doesn't need it, and the page says it is missing
    reach = next((r for r in REACHES if r >= at_days(smiles, YEAR_DAYS)), REACHES[-1])
    places = [round(1 + reach * i / STEPS, 4) for i in range(-STEPS, STEPS + 1)]
    return {"symbol": symbol, "name": latest["name"], "stock": latest["stock"], "at": latest["at"], "open": latest["open"], "delay": latest["delay"],
            "places": places, "surface": [across(s["points"], places) for s in smiles], "smiles": smiles, "month": month, "real": real,
            "earnings": good[-1]["earnings"], "earnings_estimated": good[-1]["earnings_estimated"], "missing": len(wanted) - len(smiles)}


def volatility_surface_router(clean):
    """clean: app.py's ticker check."""
    router = APIRouter()

    @router.get("/volatility_surface.js")
    def script():
        return FileResponse(ROOT / "volatility_surface.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/options/surface/{symbol}")
    def surface(symbol: str):
        return get_surface(clean(symbol))

    return router
