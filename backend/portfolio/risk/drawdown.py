"""Falls from a high and returns over rolling periods, for the account itself or for today's mix on past prices."""
import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.common.ranges import possible, usable
from backend.portfolio.benchmarks import fund_prices
from backend.portfolio.performance import within
from backend.portfolio.risk.metrics import FUND, YEAR
from backend.portfolio.risk.portfolio_risk import about_others, todays_mix

PERIODS = [("30", "30 days", 21), ("90", "90 days", 63), ("365", "1 year", YEAR)]    # calendar days, and about as many trading days
MOST_SHOWN = 5
SMALLEST = 0.01             # a smaller fall isn't worth listing


def stamp(day):
    return day.strftime("%Y-%m-%d")


def below_high(growth):
    return growth / growth.cummax() - 1


def falls(growth):
    """The deepest falls, each from a high until that high was reached again. growth: what one dollar became, by day."""
    under = below_high(growth)
    found, i, n = [], 0, len(growth)
    values = under.to_numpy()
    while i < n:
        if values[i] >= 0:
            i += 1
            continue
        end = i
        while end < n and values[end] < 0:
            end += 1
        low = i + int(np.argmin(values[i:end]))
        back = end if end < n else None
        found.append({"depth": float(values[low]), "from": stamp(growth.index[i - 1]), "low": stamp(growth.index[low]),
                      "back": None if back is None else stamp(growth.index[back]), "days_down": low - i + 1,
                      "days_up": None if back is None else back - low})
        i = end
    return sorted((f for f in found if f["depth"] <= -SMALLEST), key=lambda f: f["depth"])[:MOST_SHOWN]


def rolling(growth, days):
    """The return over the days before each day."""
    return (growth / growth.shift(days) - 1).dropna()


def describe(line):
    return {"latest": float(line.iloc[-1]), "best": float(line.max()), "best_day": stamp(line.idxmax()), "worst": float(line.min()),
            "worst_day": stamp(line.idxmin()), "middle": float(line.median()), "positive": float((line > 0).mean())}


def analyze(growth, market):
    """Both: what one dollar became on the same days. market can be None."""
    lines = {"yours": growth, **({} if market is None else {"market": market})}
    result = {"times": [stamp(d) for d in growth.index], "below": {k: below_high(g).round(5).tolist() for k, g in lines.items()},
              "falls": falls(growth), "worst": {k: float(below_high(g).min()) for k, g in lines.items()}, "now": float(below_high(growth).iloc[-1]), "rolling": []}
    for key, name, days in PERIODS:
        if len(growth) <= days:
            result["rolling"].append({"key": key, "name": name, "days": days, "missing": days + 1 - len(growth)})
            continue
        found = {k: rolling(g, days) for k, g in lines.items()}
        yours = found["yours"]
        result["rolling"].append({"key": key, "name": name, "days": days, "missing": 0, "times": [stamp(d) for d in yours.index],
                                  "lines": {k: line.round(5).tolist() for k, line in found.items()}, "stats": {k: describe(line) for k, line in found.items()},
                                  "beat": float((yours > found["market"]).mean()) if market is not None else None})
    return result


def of_mix(holdings, years, total=None):
    returns, weights, left_out, limited_by = todays_mix(holdings, total)
    about = about_others(holdings, returns)
    limited_by = limited_by if len(returns) < years * YEAR else None
    # The close before the first return. A weekday before it could be a holiday, on which there is no close
    first = returns.index[-years * YEAR - 1] if len(returns) > years * YEAR else returns.attrs["first_close"]
    returns = returns.tail(years * YEAR)
    mix = returns[weights.index] @ weights
    if about and mix.min() <= -1:
        raise HTTPException(400, "On at least one past day, today's short positions and options would have cost more than your whole account. The Stress test shows how that can happen.")

    def grow(daily):
        return pd.concat([pd.Series([1.0], index=[first]), (1 + daily).cumprod()])

    return {**analyze(grow(mix), grow(returns[FUND])), "others": about, "left_out": left_out, "limited_by": limited_by}


def of_account(points, period="all"):
    """points: performance.compare's."""
    if len(points) < 2:
        raise HTTPException(400, "Your account's own history starts the trading day after your first trade. Until then, look at today's mix.")
    days = [p["time"] for p in points]
    period = usable(days, period)
    points = within(points, period)
    growth = pd.Series([p["growth"] for p in points], index=pd.DatetimeIndex([p["time"] for p in points]), dtype=float)
    if growth.min() <= 0:
        raise HTTPException(400, "Your account reached zero, so its percentage results can't be measured")
    market = fund_prices(growth.index, [FUND]).get(FUND)
    return {**analyze(growth, None if market is None else market / market.iloc[0]), "left_out": {}, "limited_by": None, "range": period, "ranges": possible(days)}
