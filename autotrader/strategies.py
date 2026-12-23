"""The four kinds of strategies: what each one buys and sells, and why.

The live engine and the test on past prices use the same code here, so a strategy can't behave differently in the two.
prepare() works out the indicators for a whole table of closing prices, and decide() reads one row of them. Row n of an
indicator only uses closes up to row n, which is what keeps the test honest. Orders follow on the next trading day.

A strategy only says what it wants. It never places an order and doesn't know about cash or limits: risk.py and
engine.py decide that. So a very strong signal gets no special treatment.

Each buy names its event, such as the day two averages crossed. One event leads to at most one buy.
"""
from dataclasses import dataclass
from math import erf, sqrt

import numpy as np
import pandas as pd

from forecast_models.base import RANGE_Z
from forecast_models.momentum import LONGEST, scores

MOST_STOCKS = 20
MOVES = 252             # trading days in the momentum check


@dataclass(frozen=True)
class Signal:
    symbol: str
    action: str          # buy, sell or hold
    event: str           # what caused it. The same event never leads to a second buy
    why: str


def field(name, label, value, low=None, high=None, step=1, options=None, hint=""):
    return {"name": name, "label": label, "value": value, "min": low, "max": high, "step": step, "options": options, "hint": hint}


def as_days(index):
    return [d.strftime("%Y-%m-%d") for d in index]


def latest_true(table):
    """For each cell, the row of the latest True at or above it in its column, or -1."""
    rows = np.where(table, np.arange(len(table))[:, None], -1)
    return np.maximum.accumulate(rows, axis=0)


def period_starts(index, every):
    """For each row, the first row of its week or month."""
    names = index.strftime("%G-%V" if every == "week" else "%Y-%m")
    first = np.r_[True, names[1:] != names[:-1]]
    first[0] = False                 # the table can begin in the middle of a period
    return np.maximum.accumulate(np.where(first, np.arange(len(index)), -1)), names


class Kind:
    key = name = about = ""
    warning = ""
    fields = ()
    warm_up = 0          # days of prices before the first signal
    grid = ()            # the settings that the walk-forward test picks from

    def check(self, settings):
        """Raises ValueError with a sentence for the person if the settings don't fit together."""

    def days_needed(self, settings):
        return self.warm_up

    def prepare(self, settings, closes):
        raise NotImplementedError

    def decide(self, ready, row, held):
        """A Signal for every stock. held: the stocks that this strategy owns."""
        raise NotImplementedError


class MovingAverages(Kind):
    key, name = "average", "Moving average crossover"
    about = "Buys when a short average of the price rises above a long one, and sells when it falls back below. It follows trends."
    fields = (field("fast", "Short average, days", 20, 1, 200), field("slow", "Long average, days", 50, 5, 250),
              field("fresh", "Act on a cross for up to, days", 3, 1, 20, hint="In case the app was closed on the day after the cross."))
    grid = ({"fast": 10, "slow": 50}, {"fast": 20, "slow": 50}, {"fast": 20, "slow": 100}, {"fast": 50, "slow": 200})

    def check(self, settings):
        if settings["fast"] >= settings["slow"]:
            raise ValueError("The short average has to be shorter than the long one")

    def days_needed(self, settings):
        return settings["slow"] + 1

    def prepare(self, settings, closes):
        fast, slow = closes.rolling(settings["fast"]).mean().to_numpy(), closes.rolling(settings["slow"]).mean().to_numpy()
        above, below = fast > slow, fast < slow
        known = np.isfinite(slow)
        before = lambda table: np.vstack([np.zeros((1, table.shape[1]), bool), table[:-1]])
        up = above & ~before(above) & before(known)
        down = below & ~before(below) & before(known)
        return {"settings": settings, "symbols": list(closes), "days": as_days(closes.index), "fast": fast, "slow": slow, "up": latest_true(up), "down": latest_true(down)}

    def decide(self, ready, row, held):
        s, found = ready["settings"], []
        short = "price" if s["fast"] == 1 else f"{s['fast']}-day average"
        long = f"{s['slow']}-day average"
        for i, symbol in enumerate(ready["symbols"]):
            fast, slow, up, down = (ready[k][row, i] for k in ("fast", "slow", "up", "down"))
            if not np.isfinite(slow):
                found.append(Signal(symbol, "hold", "", f"it has too few prices for a {long}"))
            elif symbol in held:
                if fast < slow:
                    day = ready["days"][down] if down >= 0 else ready["days"][row]
                    found.append(Signal(symbol, "sell", day, f"its {short} fell below its {long} on {day}"))
                else:
                    found.append(Signal(symbol, "hold", "", f"its {short} is still above its {long}"))
            elif fast > slow and up >= 0 and row - up < s["fresh"]:
                day = ready["days"][up]
                found.append(Signal(symbol, "buy", day, f"its {short} rose above its {long} on {day}"))
            elif fast > slow:
                found.append(Signal(symbol, "hold", "", f"its {short} is above its {long}, but the cross was too long ago to act on"))
            else:
                found.append(Signal(symbol, "hold", "", f"its {short} is not above its {long}"))
        return found


def rsi_table(closes, days):
    """Wilder's relative strength index for every day, the same as alerts.rsi gives for the last one."""
    moves = np.diff(closes, axis=0)
    result = np.full(closes.shape, np.nan)
    for i in range(closes.shape[1]):
        known = np.flatnonzero(np.isfinite(moves[:, i]))
        if len(known) < days * 5:
            continue
        start = known[0]
        up, down = np.maximum(moves[start:, i], 0), np.maximum(-moves[start:, i], 0)
        gain, loss = up[:days].mean(), down[:days].mean()
        for n in range(days, len(up)):
            gain, loss = (gain * (days - 1) + up[n]) / days, (loss * (days - 1) + down[n]) / days
            if n >= days * 5 - 1:    # before that the starting point still shows
                result[start + n + 1, i] = 50 if gain == loss == 0 else 100 * gain / (gain + loss)
    return result


class Rsi(Kind):
    key, name = "rsi", "RSI mean reversion"
    about = "Buys a stock that fell so fast that its RSI says oversold, and sells once it says overbought. It bets that sharp falls bounce back."
    fields = (field("days", "RSI over, days", 14, 5, 50), field("low", "Buy when RSI is below", 30, 5, 50), field("high", "Sell when RSI is above", 70, 40, 95))
    grid = ({"low": 25, "high": 70}, {"low": 30, "high": 70}, {"low": 30, "high": 55}, {"low": 35, "high": 60})

    def check(self, settings):
        if settings["low"] >= settings["high"]:
            raise ValueError("The RSI to buy below has to be lower than the one to sell above")

    def days_needed(self, settings):
        return settings["days"] * 5 + 1

    def prepare(self, settings, closes):
        rsi = rsi_table(closes.to_numpy(), settings["days"])
        low = rsi < settings["low"]
        begins = low & ~np.vstack([np.zeros((1, low.shape[1]), bool), low[:-1]])
        return {"settings": settings, "symbols": list(closes), "days": as_days(closes.index), "rsi": rsi, "begins": latest_true(begins)}

    def decide(self, ready, row, held):
        s, found = ready["settings"], []
        for i, symbol in enumerate(ready["symbols"]):
            value = ready["rsi"][row, i]
            if not np.isfinite(value):
                found.append(Signal(symbol, "hold", "", "it has too few prices for an RSI"))
            elif symbol in held and value > s["high"]:
                found.append(Signal(symbol, "sell", ready["days"][row], f"its RSI is {value:.1f}, above {s['high']:g} (overbought)"))
            elif symbol not in held and value < s["low"]:
                found.append(Signal(symbol, "buy", ready["days"][ready["begins"][row, i]], f"its RSI is {value:.1f}, below {s['low']:g} (oversold)"))
            else:
                found.append(Signal(symbol, "hold", "", f"its RSI is {value:.1f}" + (f", not above {s['high']:g} yet" if symbol in held else f", not below {s['low']:g}")))
        return found


class Momentum(Kind):
    key, name = "momentum", "Momentum"
    about = "Ranks the stocks by their returns over 1, 3, 6 and 12 months and owns the strongest ones, if they rose over the year. It ranks again every month or week."
    fields = (field("top", "Own the strongest", 3, 1, 10), field("every", "Rank again every", "month", options=[["month", "Month"], ["week", "Week"]]))
    grid = ({"top": 2, "every": "month"}, {"top": 3, "every": "month"}, {"top": 5, "every": "month"}, {"top": 3, "every": "week"})
    warm_up = LONGEST + 25

    def prepare(self, settings, closes):
        first, names = period_starts(closes.index, settings["every"])
        if closes.shape[1] < 2:
            raise ValueError("Momentum compares stocks, so it needs at least 2 with a year of prices")
        return {"settings": settings, "symbols": list(closes), "days": as_days(closes.index), "names": names, "first": first,
                "scores": scores(closes).to_numpy(), "year": (closes / closes.shift(MOVES) - 1).to_numpy()}

    def decide(self, ready, row, held):
        s, at = ready["settings"], ready["first"][row]
        symbols = ready["symbols"]
        if at < 0 or not np.isfinite(ready["scores"][at]).any():
            return [Signal(symbol, "hold", "", "there isn't a year of prices to rank yet") for symbol in symbols]
        ranks, year = ready["scores"][at], ready["year"][at]
        order = sorted((i for i in range(len(symbols)) if np.isfinite(ranks[i])), key=lambda i: (-ranks[i], symbols[i]))
        place = {i: n for n, i in enumerate(order, 1)}
        event, day, found = ready["names"][at], ready["days"][at], []
        for i, symbol in enumerate(symbols):
            if i not in place:
                found.append(Signal(symbol, "hold", "", "it has less than a year of prices"))
                continue
            wanted = place[i] <= s["top"] and year[i] > 0
            spot = f"it was number {place[i]} of {len(order)} by momentum on {day}"
            if wanted == (symbol in held):
                found.append(Signal(symbol, "hold", "", spot + ("" if wanted or place[i] > s["top"] else ", but it fell over the past year")))
            elif wanted:
                found.append(Signal(symbol, "buy", event, f"{spot}, {year[i]:+.0%} over the year"))
            else:
                found.append(Signal(symbol, "sell", event, spot + (f", below the top {s['top']}" if place[i] > s["top"] else ", and it fell over the past year")))
        return found


class Forecasts(Kind):
    key, name = "forecast", "Forecast"
    about = "Asks one of the app's forecasting models once a week, and buys only if it expects a large enough rise and is sure enough of it. Sells when it no longer expects a rise."
    warning = ("In the tests of the Forecast tab, no price model clearly beat the guess “the price stays the same”. "
               "Treat this strategy as an experiment. It shows how a forecast becomes a trade, and there is no sign that it makes money.")
    fields = (field("model", "Forecasting model", "arima", options=[]), field("horizon", "Days ahead", 5, options=[[5, "5 trading days"], [30, "30 trading days"]]),
              field("rise", "Smallest expected rise, %", 1, 0.1, 50, 0.1), field("chance", "Smallest chance of a rise, %", 55, 50, 95))
    grid = ({"rise": 0.5, "chance": 52}, {"rise": 1, "chance": 55}, {"rise": 2, "chance": 55}, {"rise": 1, "chance": 60})

    def rows(self, closes):
        """The first trading day of each week, whose close the forecasts of that week start from."""
        return period_starts(closes.index, "week")

    def prepare(self, settings, closes, forecasts=None):
        """forecasts: {(row, symbol): (expected return, chance of a rise)} from the first row of each week, or a sentence if one failed."""
        first, names = self.rows(closes)
        return {"settings": settings, "symbols": list(closes), "days": as_days(closes.index), "first": first, "names": names, "forecasts": forecasts or {}}

    def decide(self, ready, row, held):
        s, at, found = ready["settings"], int(ready["first"][row]), []
        for symbol in ready["symbols"]:
            told = ready["forecasts"].get((at, symbol))
            if told is None or isinstance(told, str):
                found.append(Signal(symbol, "hold", "", told or "there is no forecast for this week yet"))
                continue
            rise, chance = told
            says = f"the forecast of {ready['days'][at]} expects {rise:+.1%} in {s['horizon']} trading days, with a {chance:.0%} chance of a rise"
            if symbol in held and rise <= 0:
                found.append(Signal(symbol, "sell", ready["names"][at], says))
            elif symbol not in held and rise * 100 >= s["rise"] and chance * 100 >= s["chance"]:
                found.append(Signal(symbol, "buy", ready["names"][at], says))
            else:
                found.append(Signal(symbol, "hold", "", says))
        return found


def told_by(forecast):
    """(expected return, chance of a rise) from a model's Forecast. The chance comes from how wide its range is."""
    center, sd = float(forecast.center[-1]), float(forecast.high[-1] - forecast.low[-1]) / (2 * RANGE_Z)
    chance = 0.5 * (1 + erf(center / sd / sqrt(2))) if sd > 1e-9 else 0.5
    return float(np.expm1(center)), chance


KINDS = {k.key: k for k in (MovingAverages(), Rsi(), Momentum(), Forecasts())}


def fields_of(kind, models):
    """The boxes of a kind. models: [[key, name], ...] for the forecast strategy."""
    return [{**f, "options": models} if f["name"] == "model" else dict(f) for f in kind.fields]


def checked(kind, sent, models):
    """The settings a person sent, as numbers within their limits. Raises ValueError with a sentence for the person."""
    settings = {}
    for f in fields_of(kind, models):
        value = sent.get(f["name"], f["value"])
        if f["options"] is not None:
            known = {str(v): v for v, _ in f["options"]}
            if str(value) not in known:
                raise ValueError(f"Pick one of the choices for {f['label']}")
            settings[f["name"]] = known[str(value)]
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{f['label']} has to be a number") from None
        if not f["min"] <= number <= f["max"]:
            raise ValueError(f"{f['label']} has to be between {f['min']:g} and {f['max']:g}")
        if f["step"] == 1:
            if number != int(number):
                raise ValueError(f"{f['label']} has to be a whole number")
            number = int(number)
        settings[f["name"]] = number
    kind.check(settings)
    return settings


def together(frames, days):
    """One column of closes per stock on the market's trading days. A missing day keeps the last close before it."""
    return pd.DataFrame({s: f.Close.reindex(days, method="ffill") for s, f in frames.items()})
