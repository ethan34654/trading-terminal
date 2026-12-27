"""EWMA volatility, the method RiskMetrics made popular."""
import numpy as np

from .base import YEAR, Forecast, Model

KEEP = 0.94    # each day counts 94% as much as the day after it, RiskMetrics' value for daily prices


def ewma_variance(returns):
    weights = KEEP ** np.arange(len(returns))[::-1]
    return float(weights @ returns ** 2 / weights.sum())


class Ewma(Model):
    key, name, category, kind, checked = "ewma", "EWMA", "Volatility", "volatility", True
    about = "Averages past moves with the newest counting most, and expects that to continue unchanged."
    assumes = "Volatility stays where it is now. It never drifts back to normal."

    def forecast(self, fitted, past, horizon):
        sd = np.sqrt(ewma_variance(past.returns))
        return Forecast.volatility(np.full(horizon, sd), f"{sd * np.sqrt(YEAR):.1%} a year, every day")


MODELS = [Ewma()]
