"""Backtest of moving average rules against buying once and holding.

A rule buys when a short average crosses above a long one, and sells when it falls back below. A short average of
one day is the price itself, so 1 and 20 is "the price crosses its 20-day average".

A day's close is only known once that day is over, so each signal trades at the next day's open.
This works on past prices only. It never reads or writes the paper trades in trades.db.
"""
from datetime import date, timedelta

START = 10_000
MIN_TESTED_DAYS = 39    # after the days that only work out the averages
MAX_WINDOW = 250
YEAR = 365.25


def worst_drop(values):
    """Largest fall from an earlier high, as a negative fraction."""
    peak, worst = START, 0
    for v in values:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst


def average(values, window):
    """The average of the last few values on each day, or None until there are enough."""
    return [None] * (window - 1) + [sum(values[i - window + 1:i + 1]) / window for i in range(window - 1, len(values))]


def min_days(slow):
    return slow + 1 + MIN_TESTED_DAYS


def test_start(today, years):
    return today.replace(year=today.year - years, day=min(today.day, 28)).isoformat()


def download_from(start, slow):
    """Early enough before the test for the long average to be ready on its first day."""
    return (date.fromisoformat(start) - timedelta(days=slow * 3 // 2 + 15)).isoformat()


def yearly(growth, first, last):
    """Growth per year between two dates, or None for less than about a year, which can't be stretched to one fairly."""
    years = (date.fromisoformat(last) - date.fromisoformat(first)).days / YEAR
    return growth ** (1 / years) - 1 if years > 0.95 else None


def backtest(days, opens, closes, fast=1, slow=20, start=""):
    """days, opens and closes are equal-length lists, oldest first, with at least min_days(slow) entries.

    The test starts on the date start, or later if the averages aren't ready by then.
    """
    short, long = average(closes, fast), average(closes, slow)
    # A cross needs two days with both averages, and trades the day after. Holding starts on that day too.
    first = max(slow + 1, sum(day < start for day in days))
    cash, shares = START, 0
    held_shares = START / opens[first]
    curve, trades, days_in = [], [], 0
    for i in range(first, len(days)):
        # Everything the rule looks at is from yesterday or earlier.
        if shares and short[i - 1] < long[i - 1]:
            cash, shares = shares * opens[i], 0
            trades[-1].update(sell_date=days[i], sell_price=opens[i])
        elif not shares and short[i - 1] > long[i - 1] and short[i - 2] <= long[i - 2]:
            cash, shares = 0, cash / opens[i]
            trades.append({"buy_date": days[i], "buy_price": opens[i], "sell_date": None, "sell_price": None})
        days_in += shares > 0
        curve.append({"time": days[i], "strategy": cash + shares * closes[i], "hold": held_shares * closes[i]})
    for t in trades:
        t["return"] = (t["sell_price"] or closes[-1]) / t["buy_price"] - 1

    def summary(name):
        values = [p[name] for p in curve]
        return {"final": values[-1], "return": values[-1] / START - 1,
                "yearly": yearly(values[-1] / START, days[first], days[-1]), "worst_drop": worst_drop(values)}

    return {"start": START, "fast": fast, "slow": slow, "late": first == slow + 1 and days[first] > start, "strategy": summary("strategy"), "hold": summary("hold"),
            "time_in_market": days_in / len(curve), "last_price": closes[-1], "trades": trades, "curve": curve}
