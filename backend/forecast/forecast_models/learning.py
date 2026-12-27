"""What the models that learn from examples share: linear.py, forest.py, boosting.py and lstm.py.

Each past day is an example: what could be known at its close, and how far the price had moved horizon days later. A model
trains twice. The first time the newest quarter of the examples is held back, which shows when to stop learning and how
wrong the model is on days it hasn't seen. The second time it uses everything.
"""
from dataclasses import dataclass
from math import erf, sqrt

import numpy as np
import pandas as pd

from backend.trade.technical import rsi

from .base import Forecast, Model

HELD_BACK = 0.25


def signals(prices):
    """What each day's close said about the stock, as columns of comparable numbers over time. Early days have gaps."""
    close, logs = prices.Close, np.log(prices.Close)
    moves, volume = logs.diff(), np.log1p(prices.Volume)
    swings = moves.rolling(21).std()
    return pd.DataFrame({
        "1-day return": moves,
        "1-week return": logs.diff(5),
        "1-month return": logs.diff(21),
        "3-month return": logs.diff(63),
        "6-month return": logs.diff(126),
        "RSI": rsi(close),
        "distance to the 20-day average": close / close.rolling(20).mean() - 1,
        "distance to the 50-day average": close / close.rolling(50).mean() - 1,
        "distance to the 200-day average": close / close.rolling(200).mean() - 1,
        "volume": volume.rolling(5).mean() - volume.rolling(63).mean(),
        "volatility": swings,
        "change in volatility": np.log((swings + 1e-6) / (moves.rolling(126).std() + 1e-6)),
    })


@dataclass
class Scale:
    """Brings columns to an average of 0 and a standard deviation of 1, always by the examples it was made from."""
    mean: np.ndarray
    sd: np.ndarray

    @classmethod
    def of(cls, values):
        sd = values.std(axis=0)
        return cls(values.mean(axis=0), np.where(sd > 1e-12, sd, 1.0))

    def apply(self, values):
        return (values - self.mean) / self.sd

    def undo(self, values):
        return values * self.sd + self.mean


@dataclass
class Fitted:
    choice: object
    inputs: Scale
    output: Scale
    trained: object
    widen: float
    counted: str


class Learner(Model):
    """A model fills in train and predict. Inputs and outcomes reach both scaled."""
    category = "Machine learning"
    min_days, train_days, refit_days = 750, 2000, 126
    window = 1    # days of signals in one example

    def choose(self, past):
        """Something to settle before the examples are made. It is handed to columns."""

    def columns(self, past, choice):
        return signals(past.prices)

    def train(self, x, y, held=None, setting=None):
        """Returns (trained, setting). With held, an (x, y) of later days, it finds the setting. Otherwise it uses the given one."""
        raise NotImplementedError

    def predict(self, trained, x):
        raise NotImplementedError

    def importance(self, trained):
        """One number per column, or None if the model can't tell."""

    def examples(self, table):
        """Per day, that day's row, or the last window rows. Days without all of them have gaps."""
        values = table.to_numpy(float)
        if self.window == 1:
            return values
        found = np.full((len(values), self.window, values.shape[1]), np.nan)
        found[self.window - 1:] = np.lib.stride_tricks.sliding_window_view(values, self.window, axis=0).swapaxes(1, 2)
        return found

    def fit(self, past, horizon):
        choice, logs = self.choose(past), past.log_prices
        table = self.columns(past, choice)
        x = self.examples(table)[:-horizon]    # the newest days have no outcome yet
        y = logs[horizon:] - logs[:-horizon]
        whole = np.isfinite(x).reshape(len(x), -1).all(axis=1)
        x, y = x[whole], y[whole]
        cut = int(len(x) * (1 - HELD_BACK))
        if cut - horizon < 100:
            raise ValueError("it has too few days to learn from")

        # Outcomes of the last days before the cut reach past it, so those days are left out
        early_x, early_y = x[:cut - horizon], y[:cut - horizon]
        inputs, output = self.scales(early_x, early_y)
        held = inputs.apply(x[cut:]), output.apply(y[cut:])
        trained, setting = self.train(inputs.apply(early_x), output.apply(early_y), held)
        missed = np.sqrt(np.mean((self.predict(trained, held[0]) - held[1]) ** 2))
        widen = max(1.0, float(missed / np.sqrt(np.mean(held[1] ** 2))))    # 0 is the average, so this compares with always saying that

        inputs, output = self.scales(x, y)
        trained, _ = self.train(inputs.apply(x), output.apply(y), None, setting)
        weights = self.importance(trained)
        counted = "" if weights is None or not np.any(weights) else ", ".join(table.columns[i] for i in np.argsort(-np.abs(weights))[:3])
        return Fitted(choice, inputs, output, trained, widen, counted)

    def scales(self, x, y):
        return Scale.of(x.reshape(-1, x.shape[-1])), Scale.of(y)

    def forecast(self, fitted, past, horizon):
        newest = self.examples(self.columns(past, fitted.choice))[-1:]
        if not np.isfinite(newest).all():
            raise ValueError("some of the prices it needs are missing")
        total = float(fitted.output.undo(self.predict(fitted.trained, fitted.inputs.apply(newest)))[0])
        steps = np.arange(1, horizon + 1)
        sd = past.returns.std() * np.sqrt(steps) * fitted.widen
        rises = (1 + erf(total / sd[-1] / sqrt(2))) / 2
        note = f"{rises:.0%} chance of a rise" + (f". Counted most: {fitted.counted}" if fitted.counted else "")
        return Forecast.normal(total * steps / horizon, sd, note)
