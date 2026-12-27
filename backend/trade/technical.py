"""Technical analysis for the price chart: Bollinger Bands, RSI with divergences, MACD with crossovers, and support and
resistance levels. On candles of an hour or a minute the same rules count candles instead of days. Only the levels always
come from daily prices, because a price where a stock turned last month matters on every kind of candle.

The Fibonacci levels and trendlines need nothing but the candles on screen, so technical.js works those out itself.
"""
from datetime import datetime, timedelta

import pandas as pd
from fastapi import APIRouter, HTTPException

from backend.common.shared import add_script
from backend.news.upcoming import remember
from backend.portfolio.performance import MARKET_TIME
from backend.trade.candles import RANGES, SIZES, seconds, short_candles, within

RANGE_DAYS = {"1mo": 31, "6mo": 184, "1y": 366, "5y": 1827}
LEVEL_SECONDS = 60 * 60    # how long short candles keep the daily prices that the levels come from
WARM_UP_DAYS = 300      # averages like the MACD's need earlier prices to settle, so the range's first day is already right
LEVEL_DAYS = 366        # support and resistance look back at least this far, because a month has too few turning points

BAND_DAYS, BAND_WIDTH = 20, 2
RSI_DAYS, OVERBOUGHT, OVERSOLD = 14, 70, 30
FAST, SLOW, SIGNAL = 12, 26, 9

SWING = 5               # a turning point is the highest or lowest of the 5 days before it and the 5 after it
APART = (5, 60)         # trading days between the two turning points of a divergence
LEVELS_PER_SIDE = 3
MIN_TURNS = 2           # a price that turned only once isn't a level


def bollinger(close):
    middle = close.rolling(BAND_DAYS).mean()
    spread = close.rolling(BAND_DAYS).std(ddof=0) * BAND_WIDTH
    return middle + spread, middle - spread


def rsi(close):
    """Wilder's RSI: a plain average of the first 14 moves, then 1/14 weight for each new one."""
    move = close.diff()

    def average(moves):
        seeded = moves.iloc[RSI_DAYS:].copy()
        if len(seeded):
            seeded.iloc[0] = moves.iloc[1:RSI_DAYS + 1].mean()
        return seeded.ewm(alpha=1 / RSI_DAYS, adjust=False).mean().reindex(moves.index)

    up, down = average(move.clip(lower=0)), average(-move.clip(upper=0))
    total = up + down
    return (100 * up / total).where(total != 0, 50).where(total.notna())    # 50 when the price never moved


def macd(close):
    line = close.ewm(span=FAST, adjust=False).mean() - close.ewm(span=SLOW, adjust=False).mean()
    line = line.where(pd.Series(range(len(line)), index=line.index) >= SLOW - 1)
    signal = line.ewm(span=SIGNAL, adjust=False, min_periods=SIGNAL).mean()
    return line, signal


def crossovers(line, signal):
    """[(position, "up" or "down"), ...] for the days the MACD line ends on the other side of its signal line."""
    found, side = [], 0
    for i, gap in enumerate((line - signal).tolist()):
        now = (gap > 0) - (gap < 0)    # 0 without a value too
        if not now:
            continue
        if side and now != side:
            found.append((i, "up" if now > 0 else "down"))
        side = now
    return found


def turning_points(values, sign):
    """Positions of the highs (sign 1) or lows (sign -1). Of equal neighbours only the first counts."""
    v = [sign * x for x in values]
    return [i for i in range(SWING, len(v) - SWING)
            if v[i] > max(v[i - SWING:i]) and v[i] >= max(v[i + 1:i + SWING + 1])]    # false when a value is missing


def divergences(low, high, strength):
    """Where price and RSI disagree at two turning points of the RSI in a row, as (first, second, kind).

    Bullish: the price made a lower low but the RSI a higher one. Bearish: a higher high but a lower RSI high.
    """
    found = []
    for kind, sign, price in (("bullish", -1, low), ("bearish", 1, high)):
        points = turning_points(strength, sign)
        for a, b in zip(points, points[1:]):
            if APART[0] <= b - a <= APART[1] and sign * price[b] > sign * price[a] and sign * strength[b] < sign * strength[a]:
                found.append((a, b, kind))
    return sorted(found, key=lambda d: d[1])


def levels(low, high, close, now=None):
    """Prices where the stock turned at least twice: the ones nearest to the latest price, on each side of it. now: that price, if it is newer."""
    previous = close.shift()
    day_range = pd.concat([high, previous], axis=1).max(axis=1) - pd.concat([low, previous], axis=1).min(axis=1)
    near = min(max(float((day_range / close).median()), 0.005), 0.03)    # one normal day's move counts as the same price
    lows, highs = low.tolist(), high.tolist()
    turns = sorted([(highs[i], i) for i in turning_points(highs, 1)] + [(lows[i], i) for i in turning_points(lows, -1)])
    groups = []
    for price, i in turns:
        if groups and price <= groups[-1][0][0] * (1 + near):
            groups[-1].append((price, i))
        else:
            groups.append([(price, i)])
    now = now or float(close.iloc[-1])
    found = [{"price": sum(p for p, _ in g) / len(g), "turns": len(g), "last": max(i for _, i in g)}
             for g in groups if len(g) >= MIN_TURNS]
    for level in found:
        level["kind"] = "support" if level["price"] <= now else "resistance"
    found.sort(key=lambda level: abs(level["price"] - now))
    return [level for kind in ("resistance", "support") for level in [x for x in found if x["kind"] == kind][:LEVELS_PER_SIDE]]


def written(day):
    return day.strftime("%Y-%m-%d")


def indicators(data, start, name=written):
    """data: prices from well before start, the first candle on the chart. name: how the page writes the time of a candle, as start is."""
    data = data[~data.index.duplicated(keep="last")]
    days = [name(d) for d in data.index]
    close = data.Close
    upper, lower = bollinger(close)
    strength = rsi(close)
    line, signal = macd(close)
    columns = zip(days, *(s.astype(object).where(s.notna(), None).tolist() for s in (upper, lower, strength, line, signal)))
    lows, highs, rsis = data.Low.tolist(), data.High.tolist(), strength.tolist()
    return {
        "days": [dict(zip(("time", "upper", "lower", "rsi", "macd", "signal"), row)) for row in columns if row[0] >= start],
        "crossovers": [{"time": days[i], "way": way} for i, way in crossovers(line, signal) if days[i] >= start],
        # Both ends have to be on the chart
        "divergences": [{"kind": kind, "from": days[a], "to": days[b], "rsi": [rsis[a], rsis[b]],
                         "price": [lows[a], lows[b]] if kind == "bullish" else [highs[a], highs[b]]}
                        for a, b, kind in divergences(lows, highs, rsis) if days[a] >= start],
    }


def daily_levels(data, start, now=None):
    """The levels in daily prices since start, with the day each one last turned the price."""
    data = data[~data.index.duplicated(keep="last")]
    recent = data[[written(d) >= start for d in data.index]]
    return [{**level, "last": written(recent.index[level["last"]])} for level in levels(recent.Low, recent.High, recent.Close, now)] if len(recent) else []


def technical_router(clean, history):
    """clean and history: app.py's, passed in because app.py imports this file."""
    router = APIRouter()

    add_script(router, "trade/technical.js")

    @router.get("/api/technical/{symbol}")
    def technical(symbol: str, period: str = "1y", interval: str = "1d", outside: bool = False):
        symbol = clean(symbol)
        if interval not in SIZES or period not in RANGES[interval]:
            raise HTTPException(400, "Invalid period")
        today = datetime.now(MARKET_TIME).date()

        def back(days):
            return (today - timedelta(days=days)).isoformat()

        if interval != "1d":
            data, price = short_candles(symbol, interval, outside and interval == "1m")
            daily, _ = remember(("levels", symbol), lambda: history(symbol, start=back(LEVEL_DAYS)), LEVEL_SECONDS)
            return {"symbol": symbol, **indicators(data, seconds(within(data, period).index[0]), seconds),
                    "levels": None if daily is None else daily_levels(daily, back(LEVEL_DAYS), price)}

        shown = RANGE_DAYS[period]
        data = history(symbol, start=back(max(shown + WARM_UP_DAYS, LEVEL_DAYS)))
        return {"symbol": symbol, **indicators(data, back(shown)), "levels": daily_levels(data, back(max(shown, LEVEL_DAYS)))}

    return router
