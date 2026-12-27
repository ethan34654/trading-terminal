"""Converts saved trades to today's shares, so that stock splits don't distort the account.

trades.db keeps every trade at the share count and price of its day, and nothing here changes it.
Yahoo restates all its past prices in today's shares, so once the trades are too, the two fit together.
"""
from fractions import Fraction
from math import log

from backend.portfolio.holding_changes import MATCH_DAYS, average, days_apart, exchange, looks_odd


def in_todays_shares(trades, splits, closes):
    """restate without mergers and spin-offs: the restated trades, and the splits that changed a holding."""
    return restate(trades, splits, closes)[:2]


def restate(trades, splits, closes, actions=()):
    """Returns the restated trades, and the splits that changed a holding.

    trades: (date, symbol, side, qty, price), oldest first. Anything after the price is passed along.
    splits: {symbol: [(date, new shares per old share), ...]}, oldest first
    closes: {symbol: [(date, close), ...]}, oldest first, in today's shares
    actions: the mergers and spin-offs you recorded, oldest first, from holding_changes.py. The last thing returned is what
    each of them did. They swap shares at the start of their day, and the swaps are added to the trades.

    A split can leave part of a share. As at most brokers, that part is sold at the last close before the split,
    and the sale is added to the trades. Everything kept is then whole shares, which can be sold here.
    """
    restated, applied, done = [], [], []
    held = {}      # in the shares of the day being replayed
    waiting = {}   # each stock's splits that are still ahead
    for symbol in {t[1] for t in trades} | {a[key] for a in actions for key in ("symbol", "new_symbol") if a[key]}:
        waiting[symbol] = [(day, Fraction(ratio).limit_denominator(10000)) for day, ratio in splits.get(symbol, ())]

    # Yahoo often lists a spin-off as an odd split, such as 1253-for-1000. Then its past prices are already lowered by it.
    listed = {}    # id of a spin-off -> the day of that split
    for a in actions:
        if a["kind"] == "spin-off":
            near = [d for d, ratio in waiting[a["symbol"]] if looks_odd(ratio) and ratio > 1 and days_apart(d, a["date"]) <= MATCH_DAYS]
            if near:
                listed[a["id"]] = min(near, key=lambda d: days_apart(d, a["date"]))
    ahead_of = sorted(((listed.get(a["id"], a["date"]), a) for a in actions), key=lambda x: x[0])

    def still_ahead(symbol):
        total = Fraction(1)
        for _, ratio in waiting[symbol]:
            total *= ratio
        return total

    def close_before(symbol, day):
        rows = closes[symbol]
        return next((close for d, close in reversed(rows) if d < day), rows[0][1])

    def is_before(day, symbol, price):
        """Whether a trade came before the next split."""
        split_day, ratio = waiting[symbol][0]
        if day != split_day:
            return day < split_day
        # Before the market opens on the day of a split, the latest price can still be the old one
        new = close_before(symbol, split_day) * still_ahead(symbol) / ratio
        return abs(log(price / (new * ratio))) < abs(log(price / new))

    def split(symbol):
        day, ratio = waiting[symbol].pop(0)
        if not held.get(symbol):
            return
        shares = held[symbol] * ratio
        held[symbol] = shares // 1
        part = (shares - held[symbol]) * still_ahead(symbol)
        close = close_before(symbol, day)
        if part:
            restated.append((day, symbol, "sell", part, close))
        applied.append({"symbol": symbol, "date": day, "new": ratio.numerator, "old": ratio.denominator,
                        "cash": float(part * close)})

    def act(day, action):
        old, new, is_listed = action["symbol"], action["new_symbol"], action["id"] in listed
        while waiting[old] and (waiting[old][0][0] < day if is_listed else waiting[old][0][0] <= day):
            split(old)
        while new and waiting[new] and waiting[new][0][0] <= day:
            split(new)
        shares, units = held.get(old, 0), held.get(old, 0) * still_ahead(old)
        if is_listed:
            waiting[old].pop(0)
        if shares <= 0:
            return
        rows, kept, received, result = exchange(action, day, shares, units, average(restated, old), still_ahead(old),
                                                still_ahead(new) if new else 1, is_listed)
        restated.extend(rows)
        held[old] = kept
        if new:
            held[new] = held.get(new, 0) + received
        done.append(result)

    for day, symbol, side, qty, price, *more in trades:
        while ahead_of and ahead_of[0][0] <= day:
            when, action = ahead_of[0]
            if when == day and symbol == action["symbol"] and action["id"] in listed and waiting[symbol][0][0] == day and is_before(day, symbol, price):
                break    # traded before the market opened on that day, at the old price
            act(*ahead_of.pop(0))
        while waiting[symbol] and not is_before(day, symbol, price):
            split(symbol)
        held[symbol] = held.get(symbol, 0) + (qty if side == "buy" else -qty)
        ahead = still_ahead(symbol)
        restated.append((day, symbol, side, qty * ahead, price / ahead, *more))
    for when, action in ahead_of:
        act(when, action)
    for symbol in waiting:
        while waiting[symbol]:
            split(symbol)
    return restated, sorted(applied, key=lambda s: s["date"]), done
