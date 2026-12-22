"""Account value over time next to the same starting cash in the S&P 500.

Neither side counts dividends: the paper account never receives any, and ^GSPC is a price-only index.
"""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

SP500 = "^GSPC"
MARKET_TIME = ZoneInfo("America/New_York")


def trading_date(ts):
    """The New York date of a trade. trades.db stores times in UTC."""
    return datetime.fromisoformat(ts).replace(tzinfo=timezone.utc).astimezone(MARKET_TIME).date().isoformat()


def fetch_from(first_trade):
    """Far enough before the first trade to include the previous close, even around holidays."""
    return (date.fromisoformat(first_trade) - timedelta(days=10)).isoformat()


def compare(trades, closes, sp500, start_cash):
    """One point per trading day, starting at the last close before the day of the first trade.

    trades: (date, symbol, side, qty, price), oldest first and in today's shares, from splits.py
    closes: {symbol: [(date, close), ...]}, oldest first and in today's shares, as Yahoo gives them
    sp500: [(date, close), ...], oldest first
    """
    first = trades[0][0]
    before = [i for i, (day, _) in enumerate(sp500) if day < first]
    days = sp500[before[-1] if before else 0:]
    base = days[0][1]
    points = [{"time": days[0][0], "account": start_cash, "sp500": start_cash}]

    # Trades and closes in date order. On the same day the trade goes first, so the close replaces its price.
    events = [(t[0], 0, t) for t in trades]
    events += [(day, 1, (symbol, close)) for symbol, rows in closes.items() for day, close in rows]
    events.sort(key=lambda e: e[:2])    # a stable sort, so trades on one day keep their order

    cash = start_cash
    held = {}
    price = {}
    done = 0
    for n, (day, index) in enumerate(days[1:], 2):
        # The last point takes everything up to now, so it matches the total at the top of the page
        while done < len(events) and (n == len(days) or events[done][0] <= day):
            _, is_close, event = events[done]
            if is_close:
                symbol, price[symbol] = event
            else:
                _, symbol, side, qty, paid = event
                signed = qty if side == "buy" else -qty
                cash -= signed * paid
                held[symbol] = held.get(symbol, 0) + signed
                price[symbol] = paid
            done += 1
        value = cash + sum(qty * price[symbol] for symbol, qty in held.items() if qty)
        points.append({"time": day, "account": value, "sp500": start_cash * index / base})
    return points
