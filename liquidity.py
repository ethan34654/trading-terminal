"""Liquidity risk: how long selling the holdings would take, and what the selling itself could cost, on ordinary days and in a crisis.

Free data has the shares traded each day, but not the order book. So the cost is an estimate by the square root rule, which large
studies of real orders agree on: an order that is a day's whole volume moves the price by about one day's volatility, and a
quarter of the volume by half of that. The gap between the bid and the ask is left out.
"""
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
from fastapi import HTTPException

import currencies
import montecarlo
from metrics import YEAR
from portfolio_risk import YAHOO
from risk import FUNDS, sector_of
from shared import method
from yahoo import OLD_PRICE_DAYS, plain_days

RECENT = 63                 # trading days of ordinary volume
FEWEST_DAYS = 40
QUIET = 0.05                # the quietest days: 1 in 20
MONTH = 21
SHARES = (0.05, 0.10, 0.20)    # of a day's trading that you could be without pushing the price a lot
SIZES = (1, 10, 100, 1000, 10000)
SOLD = 0.95                 # of the money, for "most of it"
MOST_DAYS = 60              # in the chart
MOST_COST = 1.0

# key: (name, what it means)
MARKETS = {
    "ordinary": ("Ordinary days", "The middle day's trading of the past 3 months, and the volatility of the past year"),
    "quiet": ("Quiet market", "The trading of the quietest 1 day in 20 of the past year"),
    "crisis": ("Crisis", "Quiet trading, half as much of it for you, and the wildest month each stock had in up to 10 years"),
}
GRADES = [(1 / 100, "Very easy"), (1, "Easy"), (5, "Slow"), (float("inf"), "Hard")]    # by days to sell in ordinary times


def traded(table, currency, own):
    """The money traded each day, in the portfolio's currency, up to yesterday. table: Close and Volume, not adjusted for dividends."""
    table = plain_days(table)
    money = (table.Close * table.Volume)[table.Volume > 0]
    rate = 1 if currency == own else currencies.rate(currency, own, money.index[-1].strftime("%Y-%m-%d")) if len(money) else 1
    return money * rate


def conditions(money, closes):
    """The day's trading and the daily volatility in each market. closes: up to 10 years, adjusted."""
    moves = np.log(closes).diff().dropna()
    usual = float(moves.tail(YEAR).std(ddof=1))
    months = moves.rolling(MONTH).std(ddof=1).dropna()
    wildest = max(float(months.max()), usual) if len(months) else usual
    quiet = float(money.tail(YEAR).quantile(QUIET))
    return {"ordinary": (float(money.tail(RECENT).median()), usual, 1), "quiet": (quiet, usual, 1), "crisis": (quiet, wildest, 0.5)}


def selling(value, market, share):
    """Days to sell a holding, and the part of it lost to the price moving away. market: one of conditions'."""
    volume, sd, allowed = market
    a_day = volume * share * allowed
    days = value / a_day
    # Spread over several days, each day's part of the volume is at most what is allowed, so that sets the cost
    return days, min(sd * (min(value / volume, share * allowed)) ** 0.5, MOST_COST)


def grade(days):
    return next(name for most, name in GRADES if days <= most)


def sold_by(stocks, key, days):
    """The part of the money in stocks that is sold after so many days."""
    whole = sum(s["value"] for s in stocks)
    return sum(s["value"] * min(days / s["markets"][key]["days"], 1) for s in stocks) / whole


def days_for_most(stocks, key):
    """Days until SOLD of the money is out."""
    low, high = 0.0, max(s["markets"][key]["days"] for s in stocks)
    for _ in range(60):
        middle = (low + high) / 2
        low, high = (middle, high) if sold_by(stocks, key, middle) < SOLD else (low, middle)
    return high


def together(rows, share, size):
    """The holdings in every market at some multiple of their size."""
    stocks = []
    for r in rows:
        found = {}
        for key, market in r["conditions"].items():
            days, cost = selling(r["value"] * size, market, share)
            found[key] = {"days": days, "cost": cost, "money": cost * r["value"] * size}
        stocks.append({"symbol": r["symbol"], "fund": r["fund"], "value": r["value"] * size, "volume": r["conditions"]["ordinary"][0], "quiet_volume": r["conditions"]["quiet"][0],
                       "part_of_day": r["value"] * size / r["conditions"]["ordinary"][0], "grade": grade(found["ordinary"]["days"]), "markets": found})
    whole = sum(s["value"] for s in stocks)
    markets = []
    for key, (name, what) in MARKETS.items():
        money = sum(s["markets"][key]["money"] for s in stocks)
        slowest = max(stocks, key=lambda s: s["markets"][key]["days"])
        markets.append({"key": key, "name": name, "what": what, "days": slowest["markets"][key]["days"], "slowest": slowest["symbol"],
                        "most_days": days_for_most(stocks, key), "in_a_day": sold_by(stocks, key, 1), "cost": money / whole, "money": money})
    longest = min(max(int(np.ceil(max(m["days"] for m in markets))), 5), MOST_DAYS)
    steps = list(range(longest + 1))
    return {"size": size, "value": whole, "stocks": sorted(stocks, key=lambda s: -s["markets"]["ordinary"]["days"]), "markets": markets,
            "curve": {"days": steps, **{k: [sold_by(stocks, k, d) for d in steps] for k in MARKETS}}}


def measure(holdings, total, history, own, share=0.10):
    """How easily today's holdings could be sold.

    history: app.py's daily prices of a ticker. own: the portfolio's currency. "sizes" has the same answer for an account that
    is 1, 10, 100... times as large. The first one is the real account.
    """
    if share not in SHARES:
        raise HTTPException(400, "Invalid choice")

    def look(h):
        symbol = h["symbol"]
        try:
            money = traded(history(symbol, "1y", adjust=False), h["currency"], own)
        except HTTPException:
            return "Yahoo sent no trading volume for it"
        closes = montecarlo.load(symbol)
        if closes is None or len(closes) < FEWEST_DAYS or len(money) < FEWEST_DAYS:
            return "it has too few days with trading"
        if closes.index[-1] - money.index[-1] > pd.Timedelta(days=OLD_PRICE_DAYS):
            return "it hasn't traded lately"
        money = money[money.index <= closes.index[-1]]    # today's trading isn't finished
        return {"symbol": symbol, "value": h["value"], "fund": sector_of(symbol) == FUNDS, "conditions": conditions(money, closes), "to": closes.index[-1]}

    with ThreadPoolExecutor(4) as pool:
        found = dict(zip([h["symbol"] for h in holdings], pool.map(look, holdings)))
    rows = [r for r in found.values() if isinstance(r, dict) and r["value"] > 0]
    left_out = {s: why for s, why in found.items() if isinstance(why, str)}
    if not rows:
        raise HTTPException(400, "None of your stocks has enough trading data: " + "; ".join(f"{s}, because {why}" for s, why in left_out.items()))
    # Every holding's days grow with the account, so the slowest one says how large it could get
    slowest = max(r["value"] / (r["conditions"]["ordinary"][0] * share) for r in rows)
    last = max(r["to"] for r in rows).strftime("%Y-%m-%d")
    return {"share": share, "total": total, "room": 1 / slowest, "sizes": [together(rows, share, size) for size in SIZES], "to": last, "left_out": left_out,
            "method": method("Liquidity", "Days to sell = value ÷ (money traded a day × your part of it). Cost of selling = daily volatility × √(what you sell in a day ÷ money traded that day).", [
                ("Money traded a day", "Closing price × shares traded", "text", "market price", f"{YAHOO}, past year", last),
                ("Your part of the trading", share, "percent", "your choice", "The box above. In a crisis, half of it", None),
                ("Ordinary days", "Middle of the past 63 trading days", "text", "calculated", "From the money traded", last),
                ("Quiet and crisis days", "The lowest 5% of the past 252 trading days", "text", "calculated", "From the money traded", last),
                ("Volatility in a crisis", "Highest volatility over 21 days, up to 10 years back", "text", "market price", YAHOO, last),
            ], ["The cost is an estimate, not a market price. The gap between bid and ask isn't in free data and is left out.",
                "It assumes that selling is spread evenly over the day."])}
