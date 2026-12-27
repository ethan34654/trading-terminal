"""Why the account did better or worse than an index: performance attribution.

Each day's difference is split the way Brinson and Fachler do it, with what you held at the start of that day:

- sectors: having more or less in a sector than the index, times how much that sector beat the whole index
- picks: how your stocks did against the same sector of the index, times what you had in them
- cash, funds, short positions and options, bonds and other currencies: how each did against the whole index
- currency: what exchange rates did to your holdings, minus what they did to the index. The effects above are without them
- timing: what the price did between a trade and the close of that day
- rest: the sectors rebuilt in index_sectors.py don't add up to the index exactly

These add up to the difference on each day. Returns compound, so days can't simply be added. Each is scaled as Cariño
does it, and then a month or the whole time adds up exactly too.
"""
from datetime import datetime

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException

from backend.common import currencies
from backend.common.shared import add_script
from backend.portfolio import index_sectors
from backend.portfolio import portfolios
from backend.portfolio.performance import MARKET_TIME
from backend.portfolio.positions import Bond, Money
from backend.portfolio.xray import facts_for
from backend.trails import account as how, traced

EFFECTS = ("sectors", "picks", "cash", "currency", "funds", "other", "timing", "rest")
PERIODS = {"all": None, "month": pd.DateOffset(months=1), "quarter": pd.DateOffset(months=3), "year": pd.DateOffset(years=1), "this_year": None}
FUNDS, OTHER, BONDS, MONEY, UNKNOWN = "Funds", "Short positions and options", "Single bonds", "Other currencies", "Unknown sector"
EFFECT_OF = {FUNDS: "funds", OTHER: "other", BONDS: "other", MONEY: "other"}    # any other group is a sector
ONE_SECTOR = 0.9      # a fund with this much in one sector, such as XLK, counts as a part of it
SMALL = 0.005         # money. An account with less has no return


# ------------------------------------------------------------------ the account
def symbol_of(key):
    """The stock behind what the account holds: a stock, a short position or an option. See Book in positions.py."""
    return key.removeprefix("short:") if isinstance(key, str) else key.symbol


def currency_of(key):
    """What the account holds is priced in this."""
    return key.currency if isinstance(key, (Bond, Money)) else currencies.currency_of(symbol_of(key))


def follow(past, days, rate):
    """What the account held and earned on each day after the first: [{base, cash, rows: {key: row}}, ...].

    past: account_history's answer in app.py. rate(key, day): what one unit of its currency was worth
    base is the money at the start of the day, and with cash and every row's value it adds up. gain is what a row earned from
    being held all day, dividends included, and currency the part of that from the exchange rate. timing is what trades added.
    The days and prices are used as compare in performance.py does, so the returns are the same.
    """
    events = [(t[0], 0, t) for t in past["trades"]]
    events += [(day, 1, (key, close)) for key, rows in past["closes"].items() for day, close in rows]
    events += [(d["date"], 2, (prefix + d["symbol"], d["amount"])) for prefix, name in (("", "dividends"), ("short:", "short_dividends")) for d in past[name]]
    events += [(p["date"], 2, (p["key"], p["amount"])) for p in past.get("interest", ())]
    events.sort(key=lambda e: e[:2])
    changes, done = list(past["changes"]), 0
    cash, held, price = past["start"], {}, {}    # price: {key: (price, its day)}
    found = []
    for n, day in enumerate(days):
        before, old = {k: q for k, q in held.items() if q}, dict(price)
        opening, trades, paid = cash, [], {}
        while done < len(events) and events[done][0] <= day:
            when, kind, event = events[done]
            if kind == 2:
                paid[event[0]] = paid.get(event[0], 0) + event[1]
            elif kind == 1:
                price[event[0]] = event[1], when
            else:
                _, key, side, qty, cost, *_ = event
                move = float(qty if side == "buy" else -qty)
                trades.append((key, move, float(cost)))
                held[key] = held.get(key, 0) + move
                held[key] = held[key] if abs(held[key]) > 1e-9 else 0
                price[key] = float(cost), when
                cash -= move * float(cost)
            done += 1
        cash += sum(paid.values())
        early = late = 0
        while changes and changes[0][0] <= day:
            _, amount = changes.pop(0)
            early, late = early + max(amount, 0), late + min(amount, 0)
        cash += early + late
        if n == 0:
            continue    # the last close before the first trade
        rows = {}
        for key in {*before, *paid, *(t[0] for t in trades)}:
            shares, (now, day_now) = before.get(key, 0), price[key]
            then, day_then = old.get(key, (now, day_now))
            shift = 1 - rate(key, day_then) / rate(key, day_now)
            rows[key] = {"value": shares * then, "gain": shares * (now - then) + paid.get(key, 0), "currency": shares * now * shift,
                         "timing": sum(move * (now - cost) for k, move, cost in trades if k == key)}
        opening += early
        found.append({"base": opening + sum(r["value"] for r in rows.values()), "cash": opening, "rows": rows})
    return found


# ------------------------------------------------------------------ the effects
def split(walked, index, shift, group_of, currency_of):
    """Every effect on each day.

    index: sectors' answer in index_sectors.py. shift: the exchange rate's daily change for the index's currency
    group_of(key): a sector, FUNDS, OTHER or UNKNOWN
    Returns {(effect, name): array}, where all of one day add up to the difference, and a second dict with what they come from.
    """
    n = len(walked)
    total, parts, returns = index["total"].to_numpy(), index["parts"].fillna(0), index["returns"]
    effects, facts = {}, {"mine": np.zeros(n), "market": (1 + total) * (1 + shift) - 1, "weight": {}, "gain": {}, "all_gain": {}, "money": {}, "group": {}}

    def add(where, key, t, amount):
        where.setdefault(key, np.zeros(n))[t] += amount

    known = {s: (parts[s].to_numpy(), returns[s].to_numpy()) for s in parts}
    for t, day in enumerate(walked):
        base, whole = day["base"], total[t]
        rows = day["rows"] if base > SMALL else {}    # an empty account counts as cash
        add(effects, ("cash", ""), t, -(day["cash"] / base if base > SMALL else 1) * whole)
        weight = {}
        for key, r in rows.items():
            group, size = group_of(key), r["value"] / base
            local = (r["gain"] - r["currency"]) / base
            in_sector = known[group][1][t] if group in known else np.nan
            against = in_sector if np.isfinite(in_sector) else whole    # the index has nothing in some sectors
            kind = EFFECT_OF.get(group, "picks")
            add(effects, (kind, key), t, local - size * against)
            if kind == "picks":
                weight[group] = weight.get(group, 0) + size
            add(effects, ("currency", currency_of(key)), t, r["currency"] / base)
            add(effects, ("timing", key), t, r["timing"] / base)
            gain = (r["gain"] + r["timing"]) / base
            facts["mine"][t] += gain
            facts["group"][key] = group
            for name, amount in (("weight", size), ("gain", local), ("all_gain", gain)):
                add(facts[name], key, t, amount)
            add(facts["money"], currency_of(key), t, r["currency"] / base)
        rebuilt = 0
        for name, (part, moved) in known.items():
            move = moved[t] if np.isfinite(moved[t]) else whole
            add(effects, ("sectors", name), t, (weight.get(name, 0) - part[t]) * (move - whole))
            rebuilt += part[t] * move
        add(effects, ("rest", ""), t, rebuilt - whole * sum(part[t] for part, _ in known.values()))
    effects["currency", index["currency"]] = effects.get(("currency", index["currency"]), np.zeros(n)) - (facts["market"] - total)
    return effects, facts


def linked(mine, market):
    """What to multiply each day's effects with, so that they add up to the difference of the returns over the whole time (Cariño)."""
    def steady(a, b):
        same = np.abs(a - b) < 1e-12
        return np.where(same, 1 / (1 + a), (np.log1p(a) - np.log1p(b)) / np.where(same, 1, a - b))
    return steady(mine, market) / steady(grown(mine), grown(market))


def grown(returns):
    return np.prod(1 + returns) - 1


def sums(effects, scale, at):
    """{effect: its sum over the days in at}"""
    found = dict.fromkeys(EFFECTS, 0.0)
    for (kind, _), values in effects.items():
        found[kind] += float((values[at] * scale).sum())
    return found


# ------------------------------------------------------------------ the answer
def return_when_held(gain, weight):
    """The compounded return of a part of the account, over the days it was held."""
    held = np.abs(weight) > 1e-9
    return grown(gain[held] / weight[held]) if held.any() else None


def pieces(days):
    """The days cut into weeks, months or quarters, whichever gives a readable chart: [(name, positions), ...]"""
    span = (days[-1] - days[0]).days
    unit = "W" if span < 75 else "M" if span < 760 else "Q"
    periods = days.to_period(unit)
    name = {"W": lambda p: "Week of " + f"{p.start_time:%b} {p.start_time.day}", "M": lambda p: f"{p.start_time:%b %Y}", "Q": lambda p: f"Q{p.quarter} {p.year}"}[unit]
    return [(name(p), np.flatnonzero(periods == p)) for p in periods.unique()]


def report(days, effects, facts, index, at):
    """Everything the page shows about the days in at. days: those after the first"""
    mine, market = facts["mine"][at], facts["market"][at]
    scale = linked(mine, market)
    own_scale = linked(mine, np.zeros(len(at)))    # for parts of your own return
    add_up = lambda kind, name: float((effects[kind, name][at] * scale).sum()) if (kind, name) in effects else 0.0
    found = {"yours": grown(mine), "index": grown(market), "effects": sums(effects, scale, at), "sectors": [], "stocks": [], "currencies": [], "periods": []}

    groups = {}
    for key, group in facts["group"].items():
        if np.any(facts["weight"][key][at]) or np.any(facts["all_gain"][key][at]):
            groups.setdefault(group, []).append(key)
    for name in dict.fromkeys([*index["parts"].columns, *groups]):
        keys = groups.get(name, [])
        total = lambda what: sum((facts[what][k][at] for k in keys), np.zeros(len(at)))
        sector = name in index["parts"]
        part = index["parts"][name].fillna(0).to_numpy()[at] if sector else None
        if not keys and not part.any():
            continue
        found["sectors"].append({
            "name": name, "weight": float(total("weight").mean()), "index_weight": float(part.mean()) if sector else None,
            "return": return_when_held(total("gain"), total("weight")), "index_return": grown(index["returns"][name].fillna(0).to_numpy()[at]) if sector and part.any() else None,
            "added": float((total("all_gain") * own_scale).sum()), "from_sector": add_up("sectors", name) if sector else None,
            "from_picks": sum(add_up(EFFECT_OF.get(name, "picks"), k) for k in keys)})
    found["sectors"].sort(key=lambda s: -((s["index_weight"] or 0) + abs(s["weight"])))

    for key, group in facts["group"].items():
        weight = facts["weight"][key][at]
        held = np.abs(weight) > 1e-9
        if not held.any() or EFFECT_OF.get(group) == "other":
            continue
        against = index["returns"][group].to_numpy()[at] if group in index["parts"] else np.full(len(at), np.nan)
        against = np.where(np.isfinite(against), against, index["total"].to_numpy()[at])
        found["stocks"].append({"symbol": key, "group": group, "weight": float(weight.mean()), "return": return_when_held(facts["gain"][key][at], weight),
                                "against": grown(against[held]), "days": int(held.sum()), "effect": add_up("funds" if group == FUNDS else "picks", key)})
    found["stocks"].sort(key=lambda s: -s["effect"])

    for name in sorted({c for kind, c in effects if kind == "currency"}):
        yours = float((facts["money"].get(name, np.zeros(len(days)))[at] * scale).sum())
        effect = add_up("currency", name)
        if abs(yours) > 1e-7 or abs(effect) > 1e-7:
            found["currencies"].append({"name": name, "yours": yours, "index": yours - effect, "effect": effect})

    for name, inside in pieces(days[at]):
        when = at[inside]
        a, b = facts["mine"][when], facts["market"][when]
        found["periods"].append({"name": name, "yours": grown(a), "index": grown(b), "effects": sums(effects, linked(a, b), when)})
    return found


def group_finder(sector_of):
    """A function that gives the sector of a stock, or where else it belongs. The index's own list decides, and Yahoo for the rest."""
    found = {}

    def look(key):
        if isinstance(key, (Bond, Money)):
            return BONDS if isinstance(key, Bond) else MONEY
        if not isinstance(key, str) or key.startswith("short:"):
            return OTHER
        if key in sector_of:
            return sector_of[key]
        facts = facts_for(key)
        if facts is None:
            return UNKNOWN
        if not facts["fund"]:
            return facts["sector"] or UNKNOWN
        name, part = max(facts["sectors"].items(), key=lambda s: s[1], default=("", 0))
        return name if part >= ONE_SECTOR else FUNDS

    def group(key):
        if key not in found:
            found[key] = look(key)
        return found[key]
    return group


def explain(past, name, period, today):
    """past: account_history's answer. today: isn't finished, so it doesn't count yet"""
    index = index_sectors.INDEXES[name]
    about = {"benchmark": name, "name": index.name, "choices": {k: i.name for k, i in index_sectors.INDEXES.items()}, "days": 0}
    market_days = [day for day, _ in (past["sp500"] if past else []) if day < today]
    before = [i for i, day in enumerate(market_days) if day < past["first_trade"]] if past else []
    days = market_days[before[-1] if before else 0:]
    if len(days) < 2:
        return about
    own = portfolios.current().currency
    rates = {}

    def rate(key, day):
        currency = currency_of(key)
        if currency not in rates:
            rates[currency] = currencies.converter(currency, own, days[0])
        return rates[currency](day)

    walked = follow(past, days, rate)
    dates = pd.DatetimeIndex(days)
    # The lists of companies don't go back further
    skipped = int(np.searchsorted(dates, index_sectors.FIRST_LIST))
    walked, dates = walked[skipped:], dates[skipped:]
    if len(dates) < 2:
        return about
    found = index_sectors.sectors(name, dates)
    shift = np.ones(len(dates)) if index.currency == own else currencies.daily_rates(dates, index.currency, own).to_numpy()
    effects, facts = split(walked, {**found, "currency": index.currency}, shift[1:] / shift[:-1] - 1, group_finder(found["sector_of"]),
                           currency_of)
    if facts["mine"].min() <= -1:
        raise HTTPException(400, "Your account reached zero, so its percentage results can't be explained")
    after = dates[1:]
    first = dates[0]
    if PERIODS[period]:
        first = max(first, dates[-1] - PERIODS[period])
    elif period == "this_year":
        first = max(first, pd.Timestamp(dates[-1].year - 1, 12, 31))
    at = np.flatnonzero(after > first)
    start = dates[at[0]]    # the close that the returns count from
    return {**about, "days": len(at), "from": start.strftime("%Y-%m-%d"), "to": after[-1].strftime("%Y-%m-%d"), "currency": own, "index_currency": index.currency,
            "cut": skipped > 0, "list_day": found["list_day"], "missing": past["missing"], **report(after, effects, facts, found, at)}


# ------------------------------------------------------------------ web
def outperformance_router(history):
    """history: app.py's account_history, passed in because app.py imports this file."""
    router = APIRouter()
    add_script(router, "portfolio/outperformance.js")

    @router.get("/api/outperformance")
    @traced(how.outperformance)
    def outperformance(benchmark: str = "SPY", period: str = "all"):
        if benchmark not in index_sectors.INDEXES or period not in PERIODS:
            raise HTTPException(400, "Pick an index and a period from the list")
        return explain(history(), benchmark, period, datetime.now(MARKET_TIME).date().isoformat())

    return router
