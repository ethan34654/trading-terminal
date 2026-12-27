"""Works out the cost and gain of each sale. Countries differ in which shares a sale is said to come from.

trades: (date, symbol, side, qty, price), oldest first and in today's shares, from splits.py
rate: a function that gives the exchange rate from the portfolio's currency on a date
Each sale found is a dict. "short" and "long" split its gain by how long the shares were held, where that matters.
"""
from collections import deque
from datetime import date, timedelta

DAYS = 30    # Canada, the US and the UK all look 30 days around a sale at a loss
TINY = 1e-6


def shift(day, days):
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def months_after(day, months):
    """The same day of the month some whole years later. months: a multiple of 12."""
    d = date.fromisoformat(day)
    try:
        return d.replace(year=d.year + months // 12).isoformat()
    except ValueError:    # February 29
        return d.replace(year=d.year + months // 12, day=28).isoformat()


def sale(day, symbol, qty, proceeds, cost, gain, denied=0, short=0, long=0):
    return {"date": day, "symbol": symbol, "qty": qty, "proceeds": proceeds, "cost": cost, "gain": gain, "denied": denied,
            "short": short, "long": long}


def in_floats(trades, rate):
    """(date, symbol, side, qty, amount in the country's money)"""
    return [(day, symbol, side, float(qty), float(qty * price) * rate(day)) for day, symbol, side, qty, price, *_ in trades]


def average_cost(trades, rate):
    """Canada: the average cost of all the shares held at that moment.

    A loss is denied ("superficial") for shares that were bought from 30 days before the sale to 30 days after it, and
    are still held at the end of that time. The denied part isn't lost: it is added to the cost of the shares you hold.
    """
    trades = in_floats(trades, rate)
    moves = {}
    for day, symbol, side, qty, _ in trades:
        moves.setdefault(symbol, []).append((day, qty if side == "buy" else -qty))
    pools = {}    # each stock's shares and their total cost
    found = []
    for day, symbol, side, qty, amount in trades:
        held, cost = pools.get(symbol, (0, 0))
        if side == "buy":
            pools[symbol] = held + qty, cost + amount
            continue
        sold_cost = cost * qty / held
        gain, denied = amount - sold_cost, 0
        if gain < 0:
            first, last = shift(day, -DAYS), shift(day, DAYS)
            bought = sum(q for d, q in moves[symbol] if q > 0 and first <= d <= last)
            left = sum(q for d, q in moves[symbol] if d <= last)
            denied = -gain * min(qty, bought, max(left, 0)) / qty
        left = held - qty if held - qty > TINY else 0
        pools[symbol] = left, (cost - sold_cost if left else 0) + denied    # with no shares left, it goes to the next ones bought
        found.append(sale(day, symbol, qty, amount, sold_cost, gain + denied, denied))
    return found


def uk_matching(trades, rate):
    """The UK: shares bought the same day first, then ones bought in the 30 days after, then the average cost of the rest."""
    trades = [[*t, t[3], 0.0] for t in in_floats(trades, rate)]    # with the shares not matched yet, and the cost found so far
    LEFT, COST = 5, 6

    def match(sold, bought):
        qty = min(sold[LEFT], bought[LEFT])
        sold[COST] += bought[4] * qty / bought[3]
        sold[LEFT] -= qty
        bought[LEFT] -= qty

    sells = [t for t in trades if t[2] == "sell"]
    buys = [t for t in trades if t[2] == "buy"]
    for sold in sells:
        for bought in buys:
            if bought[1] == sold[1] and bought[0] == sold[0]:
                match(sold, bought)
    for sold in sells:
        for bought in buys:
            if bought[1] == sold[1] and sold[0] < bought[0] <= shift(sold[0], DAYS):
                match(sold, bought)
    pools = {}
    found = []
    for t in trades:
        day, symbol, side, qty, amount, left, cost = t
        held, total = pools.get(symbol, (0, 0))
        if side == "buy":
            pools[symbol] = held + left, total + amount * left / qty
            continue
        if left > TINY:
            part = total * left / held
            cost += part
            pools[symbol] = held - left, total - part
        found.append(sale(day, symbol, qty, amount, cost, amount - cost))
    return found


def first_in_first_out(trades, rate, long_months=12, wash_sales=False):
    """The oldest shares are sold first. Used by the US, Australia, Germany and India.

    long_months: shares held for longer than this count as long-term
    wash_sales: the US rule. A loss is denied for as many shares as were bought from 30 days before to 30 days after,
    and is added to the cost of those shares. They also take over the time the sold ones were held. What is left of the
    purchase that the sold shares came from replaces nothing (Revenue Ruling 56-602).
    """
    trades = in_floats(trades, rate)
    lots = {}
    for n, (day, symbol, side, qty, amount) in enumerate(trades):
        if side == "buy":
            lots.setdefault(symbol, []).append({"n": n, "bought": day, "since": day, "qty": qty, "each": amount / qty, "replaces": False})
    found = []
    for n, (day, symbol, side, qty, amount) in enumerate(trades):
        if side == "buy":
            continue
        mine, each = lots[symbol], amount / qty
        left, cost, parts = qty, 0, deque()
        while left > TINY:
            lot = mine[0]
            take = min(left, lot["qty"])
            parts.append((take, lot["each"], lot["since"], lot["n"]))
            cost += take * lot["each"]
            left -= take
            lot["qty"] -= take
            if lot["qty"] <= TINY:
                mine.pop(0)
        gains, denied = {"short": 0, "long": 0}, 0
        for take, paid, since, bought in parts:
            gain = take * (each - paid)
            if wash_sales and gain < 0:
                back = replace(mine, bought, day, take, paid - each, since)
                denied += back
                gain += back
            gains["long" if day > months_after(since, long_months) else "short"] += gain
        found.append(sale(day, symbol, qty, amount, cost, gains["short"] + gains["long"], denied, **gains))
    return found


def replace(lots, bought, day, qty, loss_each, since):
    """Moves the loss on qty shares sold on a day to the shares that replace them, and returns how much was moved.

    bought: the number of the purchase that the sold shares came from. The rest of it replaces nothing.
    """
    moved = 0
    held_days = (date.fromisoformat(day) - date.fromisoformat(since)).days
    i = 0
    while qty > TINY and i < len(lots):
        lot = lots[i]
        if not lot["replaces"] and lot["n"] != bought and shift(day, -DAYS) <= lot["bought"] <= shift(day, DAYS):
            part = min(qty, lot["qty"])
            if lot["qty"] - part > TINY:
                lots.insert(i + 1, {**lot, "qty": lot["qty"] - part})
                lot["qty"] = part
            lot.update(each=lot["each"] + loss_each, since=shift(lot["bought"], -held_days), replaces=True)
            moved += part * loss_each
            qty -= part
        i += 1
    return moved
