"""Options tab: the option chain of a stock, a Greeks calculator, and a builder that shows what a strategy can make or lose.

Prices come from Yahoo and are delayed. Model prices and implied volatility come from forecast_models/options.py. Nothing
here places a trade or touches trades.db. practice.py does that.

A strategy is judged at expiration from the prices alone, which needs no model. Its value before expiration and its chance of
a profit do: they are estimates of the model.
"""
import math
import time
from datetime import datetime, timezone

import numpy as np
import yfinance as yf
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.common.shared import add_script
from backend.forecast.forecast import load
from backend.forecast.forecast_models.options import CLOSE, greeks, implied_volatilities, implied_volatility, option_price, quote, safe_rate
from backend.portfolio.performance import MARKET_TIME
from backend.research.dcf import treasury_yield
from backend.trails import markets as how, traced

SHARES = 100            # per contract
CHAIN_SECONDS = 300     # Yahoo's prices are 15 minutes old anyway
EXPIRY_SECONDS = 3600
USUAL_DAYS = 30         # the expiration a chain opens on
POINTS = 61             # of each curve in the Greeks calculator
YEAR_DAYS = 365

# Legs are (type, how many, which strike). Strikes go up, and "at" says where each starts, in expected moves from today's price
STRATEGIES = {
    "covered_call": {
        "name": "Covered call", "legs": [("stock", 1, None), ("call", -1, 0)], "at": [0.5],
        "about": "Own 100 shares and sell a call on them. You keep the premium, and in return you give up gains above the strike.",
        "when": "For a stock you own and expect to stay flat or rise a little."},
    "cash_secured_put": {
        "name": "Cash-secured put", "legs": [("put", -1, 0)], "at": [-0.5],
        "about": "Sell a put and keep enough cash to buy the shares. You keep the premium, and you may have to buy at the strike.",
        "when": "For a stock you would like to own at a lower price."},
    "protective_put": {
        "name": "Protective put", "legs": [("stock", 1, None), ("put", 1, 0)], "at": [-0.5],
        "about": "Own 100 shares and buy a put on them. It works like insurance: below the strike you lose no more.",
        "when": "For a stock you want to keep while limiting a fall."},
    "bull_call_spread": {
        "name": "Bull call spread", "legs": [("call", 1, 0), ("call", -1, 1)], "at": [0, 1],
        "about": "Buy a call and sell one with a higher strike. The sold call makes it cheaper and caps the profit.",
        "when": "For a stock you expect to rise moderately."},
    "bear_put_spread": {
        "name": "Bear put spread", "legs": [("put", -1, 0), ("put", 1, 1)], "at": [-1, 0],
        "about": "Buy a put and sell one with a lower strike. The sold put makes it cheaper and caps the profit.",
        "when": "For a stock you expect to fall moderately."},
    "iron_condor": {
        "name": "Iron condor", "legs": [("put", 1, 0), ("put", -1, 1), ("call", -1, 2), ("call", 1, 3)], "at": [-1.5, -1, 1, 1.5],
        "about": "Sell a put below and a call above today's price, and buy a cheaper one further out on each side to cap the loss.",
        "when": "For a stock you expect to stay in a range."},
}

chains = {}      # (symbol, expiry) -> (time, chain)
expiries = {}    # symbol -> (time, days)


class Ask(BaseModel):
    symbol: str
    expiry: str
    strategy: str
    strikes: list[float] | None = Field(None, max_length=4)            # lowest first
    prices: list[float | None] | None = Field(None, max_length=4)      # per share for each leg, None to use the market's
    fill: str = Field("market", pattern="^(market|middle)$")
    contracts: int = Field(1, ge=1, le=1000)
    ahead: float = Field(0, ge=0, le=2000)                             # days from now for the curve before expiration


class Option(BaseModel):
    """Rates and volatility in percent a year."""
    kind: str = Field(pattern="^(call|put)$")
    stock: float = Field(gt=0, le=1e6)
    strike: float = Field(gt=0, le=1e6)
    days: float = Field(gt=0, le=3650)
    volatility: float = Field(ge=1, le=1000)
    rate: float = Field(ge=-5, le=50)
    dividend: float = Field(0, ge=0, le=50)
    real: float | None = Field(None, gt=0, le=1e6)    # what it costs in the market, to get the volatility it implies


# ------------------------------------------------------------------ option chain
def seconds_left(day, now):
    return (datetime.fromisoformat(day).replace(hour=CLOSE, tzinfo=MARKET_TIME) - now).total_seconds()


def rate_for(years):
    """The safe rate, compounded continuously."""
    try:
        return safe_rate(load, years)
    except Exception:
        return math.log1p(treasury_yield()[0])


def whole(value):
    return None if value is None or value != value else int(value)


def positive(value):
    return float(value) if value is not None and value > 0 else None    # Yahoo sends 0 where it has nothing, and NaN fails too


def side(row):
    """One option for the page. price is the middle of bid and ask, or the last trade when nobody quotes it."""
    price, quoted = quote(row)
    traded = row.lastTradeDate
    return {"bid": positive(row.bid), "ask": positive(row.ask), "last": positive(row.lastPrice), "price": price and float(price), "quoted": quoted,
            "traded": None if traded is None or traded != traded else traded.isoformat(),
            "volume": whole(row.volume), "open_interest": whole(row.openInterest), "volatility": None}


def read_chain(symbol, expiry, found, now):
    """What the page and the strategies need from yfinance's answer."""
    about = found.underlying or {}
    stock = positive(about.get("regularMarketPrice"))
    if not stock:
        raise HTTPException(502, f"Yahoo sent options for {symbol} without the stock's price. Try again shortly")
    if about.get("currency", "USD") != "USD":
        raise HTTPException(400, "Only USD stocks are supported for now")
    # While the market is closed, the prices are from its last moment, so the time left counts from there
    at = datetime.fromtimestamp(about["regularMarketTime"], timezone.utc) if about.get("regularMarketTime") else now
    years = seconds_left(expiry, at) / 86400 / YEAR_DAYS
    rate, dividend = rate_for(years), math.log1p((about.get("trailingAnnualDividendRate") or 0) / stock)
    rows, priced, unusual = {}, [], 0
    for kind, table in (("call", found.calls), ("put", found.puts)):
        for row in table.itertuples():
            if row.contractSize != "REGULAR":    # changed by a split or merger, so it isn't for 100 shares
                unusual += 1
                continue
            option = rows.setdefault(float(row.strike), {})[kind] = side(row)
            if option["price"]:
                priced.append((kind, float(row.strike), option))
    if priced:
        kinds, strikes, options = zip(*priced)
        for option, volatility in zip(options, implied_volatilities(kinds, [o["price"] for o in options], stock, strikes, years, rate, dividend).tolist()):
            option["volatility"] = None if math.isnan(volatility) else volatility
    rows = [{"strike": k, "call": rows[k].get("call"), "put": rows[k].get("put")} for k in sorted(rows)]
    if not rows:
        raise HTTPException(404, f"Yahoo has no usable options for {symbol} on this date")
    earnings = about.get("earningsTimestampStart")
    earnings = datetime.fromtimestamp(earnings, MARKET_TIME).date().isoformat() if earnings else None
    return {"symbol": symbol, "name": about.get("longName") or about.get("shortName") or symbol, "stock": stock, "at": at.isoformat(),
            "delay": about.get("exchangeDataDelayedBy"), "open": about.get("marketState") == "REGULAR", "expiry": expiry, "days": years * YEAR_DAYS,
            "years": years, "rate": rate, "dividend": dividend, "volatility": near_volatility(rows, stock), "rows": rows, "unusual": unusual,
            "earnings": earnings if earnings and now.date().isoformat() <= earnings <= expiry else None,
            "earnings_estimated": bool(about.get("isEarningsDateEstimate"))}


def near_volatility(rows, stock):
    """The implied volatility closest to today's price, or None."""
    for row in sorted(rows, key=lambda r: abs(r["strike"] - stock))[:10]:
        if found := row_volatility(row, stock):
            return found
    return None


def row_volatility(row, stock):
    """A strike's implied volatility, from the side that has no value of its own yet if possible. That side trades more."""
    first, second = ("call", "put") if row["strike"] >= stock else ("put", "call")
    return next((row[k]["volatility"] for k in (first, second) if row[k] and row[k]["volatility"]), None)


def recent(cache, key, seconds):
    for old in [k for k, (at, _) in list(cache.items()) if time.time() - at >= seconds]:
        cache.pop(old, None)
    return cache.get(key, (0, None))[1]    # several dates can be loading at once


def get_expiries(symbol, now):
    days = recent(expiries, symbol, EXPIRY_SECONDS)
    if days is None:
        try:
            # Right after the app starts, Yahoo sometimes answers without any dates, and has them when asked again
            days = list(yf.Ticker(symbol).options) or list(yf.Ticker(symbol).options)
        except Exception:
            raise HTTPException(502, f"Yahoo didn't send options for {symbol}. Try again in a few minutes")
        if days:
            expiries[symbol] = (time.time(), days)
    days = [d for d in days if seconds_left(d, now) > 0]
    if not days:
        raise HTTPException(404, f"Yahoo has no options for {symbol} right now. Many stocks outside the US have none. Otherwise try again in a few minutes")
    return days


def get_chain(symbol, expiry=None):
    now = datetime.now(MARKET_TIME)
    days = get_expiries(symbol, now)
    if expiry is None:
        expiry = min(days, key=lambda d: abs(seconds_left(d, now) / 86400 - USUAL_DAYS))
    if expiry not in days:
        raise HTTPException(400, "These options have expired or don't exist. Pick another expiration date")
    chain = recent(chains, (symbol, expiry), CHAIN_SECONDS)
    if chain is None:
        try:
            found = yf.Ticker(symbol).option_chain(expiry)
        except Exception:
            raise HTTPException(502, f"Yahoo didn't send options for {symbol}. Try again in a few minutes")
        chain = read_chain(symbol, expiry, found, now)
        chains[symbol, expiry] = (time.time(), chain)
    return {**chain, "expiries": [{"date": d, "days": math.ceil(seconds_left(d, now) / 86400)} for d in days]}


# ------------------------------------------------------------------ strategies
def usual_strikes(chain, legs, at):
    """A starting strike for each place in at. They differ from each other, or None if the chain has too few."""
    move = (chain["volatility"] or 0.3) * math.sqrt(chain["years"])
    kinds = {strike: kind for kind, _, strike in legs if strike is not None}
    chosen = []
    for i, moves in enumerate(at):
        offered = [r["strike"] for r in chain["rows"] if r[kinds[i]] and r[kinds[i]]["price"] and (not chosen or r["strike"] > chosen[-1])]
        quoted = [r["strike"] for r in chain["rows"] if r["strike"] in offered and r[kinds[i]]["quoted"]]
        later = len(at) - 1 - i
        offered = (quoted or offered)[:-later or None]    # leaves room for the strikes above
        if not offered:
            return None
        chosen.append(min(offered, key=lambda k: abs(k - chain["stock"] * math.exp(moves * move))))
    return chosen


def fill_price(option, count, fill):
    """What one share's worth costs, and whether that is only the last trade. You buy at the ask and sell at the bid, unless the middle was asked for."""
    price = option["ask" if count > 0 else "bid"] if fill == "market" else None
    return (price, False) if price else (option["price"], not option["quoted"])


def at_end(legs, stock):
    """Profit per share with the stock at this price on the last day."""
    total = 0
    for leg in legs:
        value = stock if leg["kind"] == "stock" else max(stock - leg["strike"], 0) if leg["kind"] == "call" else max(leg["strike"] - stock, 0)
        total += leg["count"] * (value - leg["price"])
    return total


def before_end(legs, stock, years, rate, dividend):
    """The same before the last day, if each option keeps its volatility. stock: a price, or an array of them."""
    return sum(leg["count"] * ((stock if leg["kind"] == "stock" else option_price(leg["kind"], stock, leg["strike"], years, rate, leg["volatility"], dividend)) - leg["price"])
               for leg in legs)


def limits(legs):
    """(most profit, most loss, prices where it breaks even) per share on the last day. Without a limit, a side is None.

    The profit is a line that only bends at the strikes, so checking zero, the strikes and the slope after them is exact.
    """
    bends = [0, *sorted({leg["strike"] for leg in legs if leg["strike"] is not None})]
    values = [at_end(legs, s) for s in bends]
    slope = sum(leg["count"] for leg in legs if leg["kind"] != "put")
    even = [a + (b - a) * -x / (y - x) for a, b, x, y in zip(bends, bends[1:], values, values[1:]) if x * y < 0]
    even += [s for s, v in zip(bends, values) if v == 0]
    if slope * values[-1] < 0:
        even.append(bends[-1] - values[-1] / slope)
    return None if slope > 0 else max(values), None if slope < 0 else -min(values), sorted(even)


def chance_of_profit(legs, even, chain):
    """If the stock moves at random, as in the model, with the volatility the options near today's price imply."""
    from scipy.special import ndtr
    if not chain["volatility"]:
        return None
    spread = chain["volatility"] * math.sqrt(chain["years"])
    middle = math.log(chain["stock"]) + (chain["rate"] - chain["dividend"]) * chain["years"] - spread ** 2 / 2
    below = lambda s: 0.0 if s <= 0 else float(ndtr((math.log(s) - middle) / spread))
    edges = [0, *even]
    total = sum(below(b) - below(a) for a, b in zip(edges, edges[1:]) if at_end(legs, (a + b) / 2) > 0)
    return total + (1 - below(edges[-1]) if at_end(legs, edges[-1] + chain["stock"]) > 0 else 0)


def build(chain, ask):
    plan = STRATEGIES[ask.strategy]
    needed = len(plan["at"])
    strikes = ask.strikes or usual_strikes(chain, plan["legs"], plan["at"])
    if not strikes:
        raise HTTPException(400, "This expiration date has too few options with a price. Pick another one")
    if len(strikes) != needed:
        raise HTTPException(400, "Wrong number of strikes")
    if any(a >= b for a, b in zip(strikes, strikes[1:])):
        raise HTTPException(400, "Each strike has to be higher than the one before it")
    given = ask.prices or [None] * len(plan["legs"])
    if len(given) != len(plan["legs"]):
        raise HTTPException(400, "Wrong number of prices")
    if any(p is not None and not 0 <= p <= 1e6 for p in given):
        raise HTTPException(400, "A price can't be below zero")

    by_strike = {r["strike"]: r for r in chain["rows"]}
    legs, old = [], False
    for (kind, count, place), typed in zip(plan["legs"], given):
        if kind == "stock":
            legs.append({"kind": kind, "count": count, "strike": None, "price": chain["stock"] if typed is None else typed, "typed": typed is not None, "volatility": None})
            continue
        strike = strikes[place]
        row = by_strike.get(strike)
        if not row or not row[kind]:
            raise HTTPException(400, f"There is no {kind} with a strike of ${strike:,.2f} on this date")
        price, last_trade = fill_price(row[kind], count, ask.fill) if typed is None else (typed, False)
        if price is None:
            raise HTTPException(400, f"Yahoo has no price for the ${strike:,.2f} {kind}. Pick another strike or type a price")
        old |= last_trade
        legs.append({"kind": kind, "count": count, "strike": strike, "price": price, "typed": typed is not None,
                     "volatility": row[kind]["volatility"] or row_volatility(row, chain["stock"]) or chain["volatility"]})

    size = SHARES * ask.contracts
    best, worst, even = limits(legs)
    cost = sum(leg["count"] * leg["price"] for leg in legs)
    known = all(leg["volatility"] for leg in legs if leg["kind"] != "stock")
    ahead = min(ask.ahead, chain["days"])
    left = (chain["days"] - ahead) / YEAR_DAYS

    # The page's range: 2.5 expected moves, and every strike with some space around it
    reach = 2.5 * (chain["volatility"] or 0.3) * math.sqrt(chain["years"])
    margin = 0.05 * chain["stock"]
    low = max(0, min(chain["stock"] * math.exp(-reach), strikes[0] - margin))
    high = max(chain["stock"] * math.exp(reach), strikes[-1] + margin)
    prices = sorted({*np.linspace(low, high, 121).tolist(), *strikes, chain["stock"], *(e for e in even if low <= e <= high)})
    before = [None] * len(prices)
    if known:
        first = int(prices[0] <= 0)    # the model has no price for a stock at zero
        before[first:] = (before_end(legs, np.array(prices[first:]), left, chain["rate"], chain["dividend"]) * size).tolist()

    total = dict.fromkeys(("delta", "gamma", "theta", "vega", "rho"))
    if known:
        single = [(leg["count"], {"delta": 1} if leg["kind"] == "stock" else greeks(leg["kind"], chain["stock"], leg["strike"], chain["years"], chain["rate"], leg["volatility"], chain["dividend"])) for leg in legs]
        total = {name: size * sum(count * found.get(name, 0) for count, found in single) for name in total}

    warnings = []
    if worst is not None and worst <= 0:
        warnings.append("At these prices it could never lose, which doesn't happen in a real market. Some of the prices are probably out of date.")
    if best is not None and best <= 0:
        warnings.append("At these prices it can't make a profit. Try other strikes, or the middle prices.")
    if old:
        warnings.append("Some of these options have no bid and ask right now, so their last trade is used. It can be old.")
    if not known:
        warnings.append("Yahoo's prices are too old or too few to estimate the value before expiration.")
    if chain["earnings"]:
        day = datetime.fromisoformat(chain["earnings"])
        warnings.append(f"{chain['symbol']} reports earnings before these options expire, {'probably around' if chain['earnings_estimated'] else 'on'} {day:%b} {day.day}, {day.year}. The price can jump then.")
    owns = legs[0]["kind"] == "stock"
    return {"symbol": chain["symbol"], "strategy": ask.strategy, "expiry": chain["expiry"], "days": chain["days"], "stock": chain["stock"], "at": chain["at"],
            "legs": legs, "strikes": strikes, "contracts": ask.contracts, "size": size, "cost": cost * size, "options_cost": sum(leg["count"] * leg["price"] for leg in legs if leg["kind"] != "stock") * size,
            "best": None if best is None else best * size, "worst": None if worst is None else worst * size, "even": even,
            "ties_up": cost * size if owns else None if worst is None else worst * size, "chance": chance_of_profit(legs, even, chain), "volatility": chain["volatility"], "greeks": total, "ahead": ahead,
            "curve": [[s, at_end(legs, s) * size, value] for s, value in zip(prices, before)], "warnings": warnings}


# ------------------------------------------------------------------ Greeks calculator
def calculate(o):
    now = {"stock": o.stock, "volatility": o.volatility, "days": o.days, "rate": o.rate}

    reach = min(0.6, max(0.1, 2.5 * o.volatility / 100 * math.sqrt(o.days / YEAR_DAYS)))
    ranges = {"stock": (o.stock * (1 - reach), o.stock * (1 + reach)), "volatility": (max(1, o.volatility * 0.4), o.volatility * 1.8),
              "days": (min(0.5, o.days / 2), o.days), "rate": (min(0, o.rate), max(10, o.rate * 1.5))}
    # Every point of every curve, and the option itself last, in one calculation
    points = [(name, x) for name, (low, high) in ranges.items() for x in sorted({*np.linspace(low, high, POINTS).tolist(), now[name]})]
    v = {name: np.array([x if name == changed else now[name] for changed, x in points] + [now[name]]) for name in now}
    known = (o.kind, v["stock"], o.strike, v["days"] / YEAR_DAYS, np.log1p(v["rate"] / 100), v["volatility"] / 100, math.log1p(o.dividend / 100))
    columns = {"price": option_price(*known), **greeks(*known)}
    rows = [dict(zip(columns, row)) for row in zip(*(column.tolist() for column in columns.values()))]
    curves = {name: [{"x": x, **row} for (changed, x), row in zip(points, rows) if changed == name] for name in ranges}
    found = rows[-1]
    own = max((o.stock - o.strike) * (1 if o.kind == "call" else -1), 0)
    implied = o.real and implied_volatility(o.kind, o.real, o.stock, o.strike, o.days / YEAR_DAYS, math.log1p(o.rate / 100), math.log1p(o.dividend / 100))
    return {**found, "own": own, "real": o.real, "implied": implied, "now": now, "kind": o.kind, "strike": o.strike, "curves": curves,
            "even": o.strike + found["price"] * (1 if o.kind == "call" else -1)}


# ------------------------------------------------------------------ routes
def options_router(clean):
    """clean: app.py's ticker check."""
    router = APIRouter()

    add_script(router, "options/options.js")

    @router.get("/api/options/strategies")
    def strategies():
        return [{"key": key, **{part: s[part] for part in ("name", "legs", "about", "when")}} for key, s in STRATEGIES.items()]

    @router.get("/api/options/chain/{symbol}")
    @traced(how.chain)
    def chain(symbol: str, expiry: str | None = None):
        return get_chain(clean(symbol), expiry)

    @router.post("/api/options/strategy")
    @traced(how.strategy)
    def strategy(ask: Ask):
        if ask.strategy not in STRATEGIES:
            raise HTTPException(400, "Unknown strategy")
        return build(get_chain(clean(ask.symbol), ask.expiry), ask)

    @router.post("/api/options/greeks")
    def greeks_of(option: Option):
        return calculate(option)

    return router
