"""Converts saved trades to today's shares, so that stock splits don't distort the account.

trades.db keeps every trade at the share count and price of its day, and nothing here changes it.
Yahoo restates all its past prices in today's shares, so once the trades are too, the two fit together.
"""
from fractions import Fraction
from math import log


def in_todays_shares(trades, splits, closes):
    """Returns the restated trades, and the splits that changed a holding.

    trades: (date, symbol, side, qty, price), oldest first. Anything after the price is passed along.
    splits: {symbol: [(date, new shares per old share), ...]}, oldest first
    closes: {symbol: [(date, close), ...]}, oldest first, in today's shares

    A split can leave part of a share. As at most brokers, that part is sold at the last close before the split,
    and the sale is added to the trades. Everything kept is then whole shares, which can be sold here.
    """
    restated, applied = [], []
    held = {}      # in the shares of the day being replayed
    waiting = {}   # each stock's splits that are still ahead
    for symbol in {t[1] for t in trades}:
        waiting[symbol] = [(day, Fraction(ratio).limit_denominator(10000)) for day, ratio in splits.get(symbol, ())]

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

    for day, symbol, side, qty, price, *more in trades:
        while waiting[symbol] and not is_before(day, symbol, price):
            split(symbol)
        held[symbol] = held.get(symbol, 0) + (qty if side == "buy" else -qty)
        ahead = still_ahead(symbol)
        restated.append((day, symbol, side, qty * ahead, price / ahead, *more))
    for symbol in waiting:
        while waiting[symbol]:
            split(symbol)
    return restated, sorted(applied, key=lambda s: s["date"])
