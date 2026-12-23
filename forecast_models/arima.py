"""ARIMA and SARIMA, on the logarithm of the price so that moves count in percent.

The price is differenced once, because prices wander and only their changes are steady enough to model. How many past
changes (p) and past errors (q) to use is chosen by AIC, which rewards a good fit and punishes extra settings.
"""
import warnings

from .base import Forecast, Model

WEEK = 5    # trading days


def best(log_prices, candidates):
    """The candidate (order, seasonal order) with the lowest AIC, with a steady drift added if that lowers it further."""
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    def fit(order, seasonal, trend):
        try:
            return SARIMAX(log_prices, order=order, seasonal_order=seasonal, trend=trend).fit(disp=0, maxiter=50)
        except Exception:
            return None    # some orders can't be fitted to some prices

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")    # about fits that stop early, which AIC then judges like any other
        fitted = [(found, orders) for orders in candidates if (found := fit(*orders, "n")) is not None]
        if not fitted:
            raise ValueError("it couldn't be fitted to these prices")
        winner, orders = min(fitted, key=lambda f: f[0].aic)
        drifting = fit(*orders, "c")
    return drifting if drifting is not None and drifting.aic < winner.aic else winner


class Arima(Model):
    key, name, category, checked = "arima", "ARIMA", "Statistical", True
    about = "Looks for a pattern in the latest price changes and in its own latest errors, and carries it forward."
    assumes = "Past changes say something about the next ones, in the same way every time."
    min_days, refit_days = 500, 126
    candidates = [((p, 1, q), (0, 0, 0, 0)) for p in range(3) for q in range(3)]

    def fit(self, past, horizon):
        return best(past.log_prices, self.candidates)

    def forecast(self, fitted, past, horizon):
        log_prices = past.log_prices
        coming = fitted.apply(log_prices).get_forecast(horizon)
        return Forecast.normal(coming.predicted_mean - log_prices[-1], coming.se_mean, self.describe(fitted))

    def describe(self, fitted):
        order, drift = fitted.model.order, fitted.model.trend == "c"
        text = f"ARIMA{order}".replace(" ", "") + (" with drift" if drift else "")
        if order == (0, 1, 0):
            text += ": no pattern found, only steady growth" if drift else ": no pattern found, so it expects the same price"
        return text


class Sarima(Arima):
    key, name = "sarima", "SARIMA"
    about = "ARIMA with a weekly rhythm added: it also looks at what happened five trading days earlier."
    assumes = "The same as ARIMA, and that weekdays have habits. Weeks with a holiday shift the rhythm."
    candidates = [((p, 1, q), (P, 0, Q, WEEK)) for p in range(2) for q in range(2) for P, Q in ((1, 0), (0, 1), (1, 1))]

    def describe(self, fitted):
        text = f"SARIMA{fitted.model.order}{fitted.model.seasonal_order}".replace(" ", "")
        return text + (" with drift" if fitted.model.trend == "c" else "")


MODELS = [Arima(), Sarima()]
