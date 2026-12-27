"""Account value over time next to the same money in the S&P 500.

Both sides count dividends: the account gets its stocks' dividends as cash, and ^SP500TR is the S&P 500 with
dividends reinvested. Cash you add or remove goes in or out on both sides, so it is never a profit or a loss.
"""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from backend.common.ranges import possible, start_of, usable

SP500 = "^SP500TR"
MARKET_TIME = ZoneInfo("America/New_York")


def trading_date(ts):
    """The New York date of a trade. trades.db stores times in UTC."""
    return datetime.fromisoformat(ts).replace(tzinfo=timezone.utc).astimezone(MARKET_TIME).date().isoformat()


def fetch_from(first_trade):
    """Far enough before the first trade to include the previous close, even around holidays."""
    return (date.fromisoformat(first_trade) - timedelta(days=10)).isoformat()


class IndexFund:
    """Money in the S&P 500. If more is taken out than it holds, the rest is owed and the value goes below zero."""
    def __init__(self, money, index):
        self.units, self.owed = money / index, 0

    def move(self, amount, index):
        money = self.units * index - self.owed + amount
        self.units, self.owed = max(money, 0) / index, max(-money, 0)

    def value(self, index):
        return self.units * index - self.owed


def same_money(points, prices):
    """What the account's money would be worth in a fund or index. points: compare's. prices: the fund's on the days of the points."""
    fund = IndexFund(points[0]["account"], prices[0])
    worth = [points[0]["account"]]
    for point, before, price in zip(points[1:], prices, prices[1:]):
        fund.move(point["early"], before)
        fund.move(point["changed"] - point["early"], price)
        worth.append(fund.value(price))
    return worth


def compare(trades, closes, sp500, start_cash, dividends=(), changes=()):
    """One point per trading day, starting at the last close before the day of the first trade.

    trades: (date, symbol, side, qty, price), oldest first and in today's shares, from splits.py
    closes: {symbol: [(date, close), ...]}, oldest first and in today's shares, as Yahoo gives them
    sp500: [(date, close), ...], oldest first
    dividends: [(ex-dividend date, amount), ...]
    changes: [(date, amount), ...], cash added or removed since the first trade, oldest first

    Each point's growth is what one dollar in the account since the start has become. Added and removed cash doesn't
    affect it. Cash counts from the start of the day it was added and until the end of the day it was removed. changed is
    the cash added and removed on that day, and early the part of it that counts from the start.
    """
    first = trades[0][0]
    before = [i for i, (day, _) in enumerate(sp500) if day < first]
    days = sp500[before[-1] if before else 0:]
    points = [{"time": days[0][0], "account": start_cash, "growth": 1, "changed": 0, "early": 0}]

    # Trades and closes in date order. On the same day the trade goes first, so the close replaces its price.
    events = [(t[0], 0, t) for t in trades]
    events += [(day, 1, (symbol, close)) for symbol, rows in closes.items() for day, close in rows]
    events += [(day, 2, amount) for day, amount in dividends]
    events.sort(key=lambda e: e[:2])    # a stable sort, so trades on one day keep their order

    cash = start_cash
    held = {}
    price = {}
    done = 0
    changes = list(changes)
    for n, (day, _) in enumerate(days[1:], 2):
        # The last point takes everything up to now, so it matches the total at the top of the page
        while done < len(events) and (n == len(days) or events[done][0] <= day):
            _, kind, event = events[done]
            if kind == 2:
                cash += event
            elif kind == 1:
                symbol, price[symbol] = event
            else:
                _, symbol, side, qty, paid = event
                signed = qty if side == "buy" else -qty
                cash -= signed * paid
                held[symbol] = held.get(symbol, 0) + signed
                price[symbol] = paid
            done += 1
        early = late = 0
        while changes and (n == len(days) or changes[0][0] <= day):
            when, amount = changes.pop(0)
            if amount > 0 and when <= day:
                early += amount
            else:
                late += amount    # removed, or added after the last close
        cash += early + late
        value = cash + sum(qty * price[symbol] for symbol, qty in held.items() if qty)
        last = points[-1]
        base = last["account"] + early
        points.append({"time": day, "account": value,
                       "growth": last["growth"] * (value - late) / base if base > 0.005 else last["growth"],
                       "changed": early + late, "early": early})
    for point, worth, (_, index) in zip(points, same_money(points, [index for _, index in days]), days):
        point.update(sp500=worth, index=index)
    return points


def within(points, period):
    """The points of one range, with growth and the same money in the S&P 500 starting anew on its first day. points: compare's."""
    first = start_of([p["time"] for p in points], period)
    if not first:
        return points
    base = points[first]["growth"]
    found = [{**p, "growth": p["growth"] / base if base else 1} for p in points[first:]]
    found[0].update(changed=0, early=0)    # already in what the account was worth
    for point, worth in zip(found, same_money(found, [p["index"] for p in found])):
        point["sp500"] = worth
    return found


def ranged(result, period):
    """What /api/performance answers for one range. result: app.py's performance, which has all days."""
    days = [p["time"] for p in result["points"]]
    period = usable(days, period)
    about = {"range": period, "ranges": possible(days)}
    if period == "all":
        return {**result, **about}
    points = within(result["points"], period)
    put_in = [points[0]["account"]]
    for p in points[1:]:
        put_in.append(put_in[-1] + p["changed"])
    return {**result, **about, "points": points, "put_in": put_in[-1], "most_put_in": max(put_in), "changes": sum(p["changed"] != 0 for p in points)}
