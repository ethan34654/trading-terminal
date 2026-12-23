"""Simple guesses that take no skill. A model that can't beat them isn't worth using."""
import numpy as np

from .base import Forecast, Model


class SamePrice(Model):
    key, name, category, baseline = "same", "Price stays the same", "Simple baselines", True
    about = "Expects no change at all. Surprisingly hard to beat."
    assumes = "The next move is as likely to be up as down."

    def forecast(self, fitted, past, horizon):
        steps = np.arange(1, horizon + 1)
        return Forecast.normal(np.zeros(horizon), past.returns.std() * np.sqrt(steps))


class PastGrowth(Model):
    key, name, category, baseline = "growth", "Past average growth", "Simple baselines", True
    about = "Expects the stock to keep growing at its average pace of the past four years."
    assumes = "The past average continues."

    def forecast(self, fitted, past, horizon):
        steps = np.arange(1, horizon + 1)
        return Forecast.normal(past.returns.mean() * steps, past.returns.std() * np.sqrt(steps))


class RecentVolatility(Model):
    key, name, category, kind, baseline = "recent", "Same as recently", "Simple baselines", "volatility", True
    about = "Expects the coming days to swing as much as the same number of days just did, or the last 21 if that is more."
    assumes = "Calm stays calm, and wild stays wild."

    def forecast(self, fitted, past, horizon):
        recent = past.returns[-max(horizon, 21):]
        return Forecast.volatility(np.full(horizon, np.sqrt(np.mean(recent ** 2))))


class UsualVolatility(Model):
    key, name, category, kind, baseline = "usual", "Long-term average", "Simple baselines", "volatility", True
    about = "Expects the stock's average volatility of the past four years."
    assumes = "Every period is an ordinary one."

    def forecast(self, fitted, past, horizon):
        return Forecast.volatility(np.full(horizon, np.sqrt(np.mean(past.returns ** 2))))


MODELS = [SamePrice(), PastGrowth(), RecentVolatility(), UsualVolatility()]
