"""Exponential smoothing: recent prices count most, and older ones fade away.

Tries the simple version, Holt's trend (also one that flattens out) and a weekly rhythm (Holt-Winters), and keeps the
one with the lowest AIC.
"""
import warnings

from .base import Forecast, Model

VERSIONS = {
    "Simple smoothing, without a trend": {},
    "Holt's trend": {"trend": True},
    "Holt's trend that flattens out": {"trend": True, "damped_trend": True},
    "Simple smoothing with a weekly rhythm": {"seasonal": 5},
    "Holt-Winters: trend and weekly rhythm": {"trend": True, "damped_trend": True, "seasonal": 5},
}


class Ets(Model):
    key, name, category, checked = "ets", "Exponential smoothing (ETS)", "Statistical", True
    about = "Follows the price with the newest days counting most, and extends the level, trend or weekly rhythm it finds."
    assumes = "The recent trend continues for a while."
    min_days, refit_days = 500, 126

    def fit(self, past, horizon):
        from statsmodels.tsa.statespace.exponential_smoothing import ExponentialSmoothing
        found = []
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for name, settings in VERSIONS.items():
                try:
                    found.append((name, ExponentialSmoothing(past.log_prices, **settings).fit(disp=0, maxiter=50)))
                except Exception:
                    continue    # this version can't be fitted to these prices
        if not found:
            raise ValueError("it couldn't be fitted to these prices")
        return min(found, key=lambda f: f[1].aic)

    def forecast(self, fitted, past, horizon):
        name, result = fitted
        log_prices = past.log_prices
        coming = result.apply(log_prices).get_forecast(horizon)
        return Forecast.normal(coming.predicted_mean - log_prices[-1], coming.se_mean, name)


MODELS = [Ets()]
