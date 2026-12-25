"""What a model gets and gives back. Copy ewma.py for the shortest example, or arima.py for one that is slow to train.

Rules for a model:
- Use only the Past it is given. The lab cuts it off at the day of the forecast, which is what keeps the tests honest.
  Never download prices inside a model. Name other tickers in extra, and they arrive cut off at the same day.
- Import large packages inside fit or forecast, not at the top, so the app starts fast and runs without them. Add new
  packages to requirements.txt.
- Give the same answer for the same prices. Set a seed for anything random.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

YEAR = 252          # trading days
RANGE = 0.80        # how often the real price should land between low and high
RANGE_Z = 1.2816    # that range for a normal distribution, in standard deviations


@dataclass(frozen=True)
class Past:
    """Everything known at the close of one day, oldest first. Prices are adjusted for splits and dividends."""
    prices: pd.DataFrame                         # Open, High, Low, Close and Volume by day
    extra: dict = field(default_factory=dict)    # ticker -> the same columns on the same days, for the model's extra tickers

    @property
    def log_prices(self):
        return np.log(self.prices.Close.to_numpy())

    @property
    def returns(self):
        """Daily log returns, one fewer than there are days."""
        return np.diff(self.log_prices)


@dataclass
class Forecast:
    """One number for each of the next trading days, as the log return since the last known close."""
    center: np.ndarray
    low: np.ndarray                # 10% of outcomes should be below this, and 10% above high
    high: np.ndarray
    daily_sd: np.ndarray = None    # volatility models only: the expected size of each day's move
    note: str = ""                 # what the model settled on, shown next to today's forecast

    @classmethod
    def normal(cls, center, sd, note=""):
        """From the expected total return and its standard deviation after 1, 2, 3... days."""
        center, sd = np.asarray(center, float), np.asarray(sd, float)
        return cls(center, center - RANGE_Z * sd, center + RANGE_Z * sd, note=note)

    @classmethod
    def paths(cls, daily, note=""):
        """From simulated daily log returns, one row per possible future."""
        low, center, high = np.quantile(np.cumsum(daily, axis=1), [(1 - RANGE) / 2, 0.5, (1 + RANGE) / 2], axis=0)
        return cls(center, low, high, note=note)

    @classmethod
    def volatility(cls, daily_sd, note=""):
        """From the expected standard deviation of each coming day's return. Says nothing about up or down."""
        daily_sd = np.asarray(daily_sd, float)
        forecast = cls.normal(np.zeros(len(daily_sd)), np.sqrt(np.cumsum(daily_sd ** 2)), note)
        forecast.daily_sd = daily_sd
        return forecast


class Model:
    """A forecast that the lab can compare and test."""
    key = ""                 # short and unique
    name = ""
    category = ""            # the heading it is listed under
    kind = "price"           # or "volatility"
    about = ""               # one or two plain sentences
    assumes = ""             # what has to be true for it to work
    baseline = False         # baselines are always included, and the others are measured against them
    checked = False          # picked when the page opens
    extra = ()               # other tickers it needs, such as ("SPY", "^TNX")
    min_days = 250           # past days it needs before its first forecast
    train_days = 1000        # it gets at most this many
    refit_days = 1           # trading days between trainings during a test. Raise it if fit is slow

    def fit(self, past, horizon):
        """The slow part: choose settings and train. Whatever it returns is handed to forecast."""

    def forecast(self, fitted, past, horizon):
        """A Forecast of horizon days. past can hold newer days than the ones it was fitted on, never older."""
        raise NotImplementedError


class Report:
    """A tool with its own inputs and its own answer, for what isn't a forecast of one stock's price or volatility.

    inputs: [{"name", "label", "type", "value"}] with type "ticker", "tickers" (separated by commas), "number"
    (can have "min" and "max") or "select" (has "options": [[value, label], ...]).
    """
    key = ""
    name = ""
    category = ""
    about = ""
    inputs = ()

    def run(self, load, values):
        """load(ticker) gives a price table like Past.prices, up to the last finished day. values has the inputs by name.

        Returns a dict, with any of these parts:
          headline  the answer in a sentence
          facts     [[label, value, explanation], ...]
          charts    [{"title", "dates", "format": "percent", "money" or "number", "series": [{"name", "values"}]}],
                    with at most five series. "grows": True if it is what money became, which starts over at the first day of a shorter range. A series can have a "color" from 0 to 4: blue, orange, green, amber or pink
          tables    [{"title", "head": [...], "rows": [[...], ...]}]
          notes     [what it assumes or leaves out, ...]
        Raise ValueError with a sentence for the person if it can't answer.
        """
        raise NotImplementedError
