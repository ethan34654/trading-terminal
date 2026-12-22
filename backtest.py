"""Backtest of a 20-day moving average rule against buying once and holding.

A day's close is only known once that day is over, so each signal trades at the next day's open.
This works on past prices only. It never reads or writes the paper trades in trades.db.
"""
WINDOW = 20
START = 10_000
MIN_DAYS = 60


def worst_drop(values):
    """Largest fall from an earlier high, as a negative fraction."""
    peak, worst = START, 0
    for v in values:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst


def backtest(days, opens, closes):
    """days, opens and closes are equal-length lists, oldest first, with at least MIN_DAYS entries."""
    average = [None] * (WINDOW - 1) + [sum(closes[i - WINDOW + 1:i + 1]) / WINDOW
                                       for i in range(WINDOW - 1, len(closes))]
    # A cross needs two days with an average, and trades the day after. Holding starts on that day too.
    first = WINDOW + 1
    cash, shares = START, 0
    held_shares = START / opens[first]
    curve, trades, days_in = [], [], 0
    for i in range(first, len(days)):
        # Everything the rule looks at is from yesterday or earlier.
        if shares and closes[i - 1] < average[i - 1]:
            cash, shares = shares * opens[i], 0
            trades[-1].update(sell_date=days[i], sell_price=opens[i])
        elif not shares and closes[i - 1] > average[i - 1] and closes[i - 2] <= average[i - 2]:
            cash, shares = 0, cash / opens[i]
            trades.append({"buy_date": days[i], "buy_price": opens[i], "sell_date": None, "sell_price": None})
        days_in += shares > 0
        curve.append({"time": days[i], "strategy": cash + shares * closes[i], "hold": held_shares * closes[i]})
    for t in trades:
        t["return"] = (t["sell_price"] or closes[-1]) / t["buy_price"] - 1

    def summary(name):
        values = [p[name] for p in curve]
        return {"final": values[-1], "return": values[-1] / START - 1, "worst_drop": worst_drop(values)}

    return {"start": START, "strategy": summary("strategy"), "hold": summary("hold"),
            "time_in_market": days_in / len(curve), "last_price": closes[-1], "trades": trades, "curve": curve}
