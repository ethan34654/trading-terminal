"""Mean reversion: whether a price gets pulled back to its average, how fast, and what happened after earlier gaps.

The pull is an Ornstein-Uhlenbeck process: each day closes the same share of the gap to the average, plus noise. For
daily prices that is the same as an AR(1) on the gap, which is how it is fitted here.
"""
import warnings
from dataclasses import dataclass

import numpy as np

from .base import YEAR, Forecast, Model, Report

FAR = 2.0          # standard deviations from the average that count as unusual
AHEAD = 30         # trading days
FEW_GAPS = 10      # with fewer earlier gaps, how often they closed says little


@dataclass
class Pull:
    level: float      # the average it returns to
    kept: float       # share of a gap that is left a day later. 1 means no pull
    noise: float      # standard deviation of a day's random part

    @property
    def half_life(self):
        """Trading days until half of a gap is gone, or None without a pull."""
        return float(np.log(0.5) / np.log(self.kept)) if 0 < self.kept < 1 else None

    @property
    def speed(self):
        """The half-life in words."""
        half = self.half_life
        return "No pull found" if half is None else "Less than a day" if half < 1 else "1 trading day" if round(half) == 1 else f"{half:,.0f} trading days"

    def expect(self, now, horizon):
        """The expected value after 1, 2, 3... days, and its standard deviation."""
        days = np.arange(1, horizon + 1)
        return self.level + (now - self.level) * self.kept ** days, self.noise * np.sqrt(np.cumsum(self.kept ** (2 * (days - 1))))


def fit_pull(values):
    """Fits the process to daily values, such as log prices or a spread."""
    level = values.mean()
    before, after = values[:-1] - level, values[1:] - level
    kept = before @ after / (before @ before)
    # A fitted pull looks stronger than it is, even in pure noise. This is Kendall's correction for that
    kept = float(np.clip(kept + (1 + 3 * kept) / len(before), 0.001, 1))
    return Pull(float(level), kept, float((after - kept * before).std(ddof=1)))


def returns_to_average(values):
    """The p-value of an augmented Dickey-Fuller test. Below 0.05, a wandering price without a pull is unlikely."""
    from statsmodels.tsa.stattools import adfuller
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")    # it announces that newer versions return an object instead of a tuple
        found = adfuller(values, regression="c", autolag="AIC")
    return float(found.pvalue if hasattr(found, "pvalue") else found[1])


def z_scores(values, window):
    """Each value's distance from the average of the window up to it, in standard deviations. values: a Series."""
    rolling = values.rolling(window)
    return (values - rolling.mean()) / rolling.std()


def gap_days(z, horizon):
    """The rows where a gap began, far enough apart that what followed doesn't overlap, with horizon days after each."""
    days, free = [], 0
    for day in range(1, len(z) - horizon):
        if day >= free and abs(z[day]) >= FAR and abs(z[day - 1]) < FAR:
            days.append(day)
            free = day + horizon
    return days


class MeanReversion(Model):
    key, name, category = "reversion", "Mean reversion", "Relative pricing"
    about = "Measures how fast the price moved back to its two-year average (an Ornstein-Uhlenbeck process), and expects the same from today's gap."
    assumes = "The price has a fixed average that it returns to. Most stocks grow instead, so it often finds no pull and then expects no change."
    min_days = train_days = 2 * YEAR

    def fit(self, past, horizon):
        return fit_pull(past.log_prices)

    def forecast(self, pull, past, horizon):
        now = past.log_prices[-1]
        center, sd = pull.expect(now, horizon)
        note = (f"Half of the gap to ${np.exp(pull.level):,.2f} closes in {pull.speed.lower()}" if pull.half_life
                else "Found no pull to an average, so it expects no change")
        return Forecast.normal(center - now, sd, note)


class ReversionReport(Report):
    key, name, category = "reversion", "Mean reversion of a stock", "Relative pricing"
    about = "How far a stock is from its average price, whether anything pulls it back, and what happened after earlier gaps this large."
    inputs = [
        {"name": "symbol", "label": "Stock", "type": "ticker", "value": ""},
        {"name": "window", "label": "Average of the past", "type": "select", "value": "50", "options": [["20", "20 days"], ["50", "50 days"], ["200", "200 days"]]},
        {"name": "years", "label": "Past prices", "type": "select", "value": "5", "options": [["2", "2 years"], ["5", "5 years"], ["10", "10 years"]]},
    ]

    def run(self, load, values):
        symbol, window, years = values["symbol"], int(values["window"]), int(values["years"])
        everything = np.log(load(symbol).Close)
        if len(everything) < 2 * YEAR + window:
            raise ValueError(f"This needs about {'three' if window == 200 else 'two and a half'} years of prices")
        logs = everything.iloc[-years * YEAR:]
        z = z_scores(everything, window).iloc[-len(logs):].dropna()
        logs = logs.loc[z.index]
        now, prices = z.iloc[-1], np.exp(logs)
        average = np.exp(everything.rolling(window).mean().loc[z.index])
        pull, p = fit_pull(logs.to_numpy()), returns_to_average(logs.to_numpy())
        pulled = p < 0.05 and pull.half_life is not None

        x, closes = z.to_numpy(), prices.to_numpy()
        days = gap_days(x, AHEAD)
        rows, right = [], 0
        for name, side in (("Far above its average", 1), ("Far below its average", -1)):
            found = [d for d in days if x[d] * side > 0]
            moves = np.array([closes[d + AHEAD] / closes[d] - 1 for d in found])
            back = int((moves * side < 0).sum())
            right += back
            rows.append([name, len(found), f"{back} of {len(found)}" if found else None, f"{moves.mean():+.1%}" if found else None])
        usual = closes[AHEAD:] / closes[:-AHEAD] - 1
        rows.append(["Any day, to compare", len(usual), None, f"{usual.mean():+.1%}"])

        where = f"{abs(now):.1f} standard deviations {'above' if now > 0 else 'below'} its {window}-day average" if abs(now) >= 0.05 else f"right at its {window}-day average"
        answer = ("Its past prices do show a pull back to one long-term average." if pulled
                  else "Its past prices show no clear pull back to one long-term average, so a gap alone is weak evidence of a move back.")
        return {
            "headline": f"{symbol} is {where}, which is {'unusual' if abs(now) >= FAR else 'within its normal range'}. {answer}",
            "facts": [
                ["Distance from average", f"{now:+.1f} SD", f"The z-score: ${closes[-1]:,.2f} against an average of ${average.iloc[-1]:,.2f}. Beyond {FAR:.0f} either way is unusual."],
                ["Clear pull to an average?", "Yes" if pulled else "No", f"A Dickey-Fuller test on {years} years of prices, p = {p:.2f}. Below 0.05 counts as clear."],
                ["Half of a gap closes in", pull.speed,
                 f"The mean reversion speed, measured against the {years}-year average of ${np.exp(pull.level):,.2f}." + ("" if pulled or not pull.half_life else " Not reliable here, because the pull isn't clear.")],
                ["Moved back after earlier gaps", f"{right} of {len(days)}" if days else "No earlier gaps",
                 f"Times the price moved toward the average within {AHEAD} trading days." + (" Too few to mean much." if len(days) < FEW_GAPS else "")],
            ],
            "charts": [
                {"title": f"Price and its {window}-day average", "dates": stamp(z.index), "format": "money",
                 "series": [{"name": symbol, "values": closes.tolist()}, {"name": f"{window}-day average", "values": average.tolist()}]},
                {"title": "Distance from the average, in standard deviations", "dates": stamp(z.index), "format": "number", "series": [{"name": "Z-score", "values": x.tolist()}]},
            ],
            "tables": [{"title": f"What the price did in the {AHEAD} trading days after a gap began", "head": ["Situation", "Times", "Moved back", "Average change"], "rows": rows}],
            "notes": [
                "The distance always shrinks in the end, because the average follows the price. That can happen without the price moving back, so the table counts moves of the price itself.",
                "A stock far below its average can be there for a good reason, such as bad results, and keep falling.",
                f"A gap counts from the day it passes {FAR:.0f} standard deviations. After that, the next {AHEAD} trading days are skipped, so the same move isn't counted twice.",
                "Averages are of log prices, adjusted for splits and dividends. They can differ slightly from the averages on the price chart.",
            ],
        }


def stamp(index):
    return [d.strftime("%Y-%m-%d") for d in index]


MODELS = [MeanReversion()]
REPORTS = [ReversionReport()]
