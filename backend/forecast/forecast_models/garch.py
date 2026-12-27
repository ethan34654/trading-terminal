"""GARCH(1,1) volatility: a wild day raises tomorrow's expected volatility, which then fades back to normal.

Daily moves use Student's t distribution, because stocks have far more extreme days than a normal distribution allows.
"""
import warnings

import numpy as np

from .base import YEAR, Forecast, Model, Report


def fit_garch(returns):
    from arch import arch_model
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return arch_model(100 * returns, mean="Constant", vol="GARCH", p=1, q=1, dist="t").fit(disp="off", show_warning=False)


def persistence(fitted):
    return float(fitted.params["alpha[1]"] + fitted.params["beta[1]"])


def half_life(fitted):
    """Trading days until half of a jump in variance is gone, or None if it practically never fades."""
    kept = persistence(fitted)
    return float(np.log(0.5) / np.log(kept)) if 0 < kept < 0.999 else None


class Garch(Model):
    key, name, category, kind, checked = "garch", "GARCH(1,1)", "Volatility", "volatility", True
    about = "Expects a wild day to be followed by more wild days, fading back to the stock's normal level."
    assumes = "Volatility comes in clusters and returns to one long-term level. Rises and falls count the same."
    min_days = 500

    def fit(self, past, horizon):
        return fit_garch(past.returns)

    def forecast(self, fitted, past, horizon):
        variance = fitted.forecast(horizon=horizon, reindex=False).variance.to_numpy()[-1]
        fades = half_life(fitted)
        return Forecast.volatility(np.sqrt(variance) / 100, f"Half of a jump fades in {fades:.0f} trading days" if fades else "Jumps barely fade")


class VolatilityReport(Report):
    key, name, category = "volatility", "Volatility and risk of a stock", "Volatility"
    about = "How much a stock swings from day to day, whether wild days come in clusters, and how bad a bad day could be tomorrow."
    inputs = [
        {"name": "symbol", "label": "Stock", "type": "ticker", "value": ""},
        {"name": "years", "label": "Past prices", "type": "select", "value": "5", "options": [["2", "2 years"], ["5", "5 years"], ["10", "10 years"]]},
    ]

    def run(self, load, values):
        from statsmodels.stats.diagnostic import acorr_ljungbox
        closes = load(values["symbol"]).Close.iloc[-int(values["years"]) * YEAR - 1:]
        if len(closes) < 500:
            raise ValueError("This needs about two years of prices")
        returns = np.diff(np.log(closes.to_numpy()))
        fitted = fit_garch(returns)
        year = np.sqrt(YEAR)
        estimated = np.asarray(fitted.conditional_volatility) / 100
        ahead = np.sqrt(fitted.forecast(horizon=1, reindex=False).variance.to_numpy()[-1][0]) / 100
        kept, fades = persistence(fitted), half_life(fitted)
        clustered = float(acorr_ljungbox((returns - returns.mean()) ** 2, lags=[10]).lb_pvalue.iloc[0]) < 0.05
        # The worst 5% of days: where they start, and their average
        shape, mean = fitted.params["nu"], fitted.params["mu"] / 100
        quantile = float(fitted.model.distribution.ppf(0.05, [shape]))
        tail = float(fitted.model.distribution.partial_moment(1, quantile, [shape])) / 0.05
        loss, average_loss = (1 - np.exp(mean + ahead * z) for z in (quantile, tail))
        usual = returns.std() * year
        realized = closes.pipe(np.log).diff().rolling(21).std().to_numpy()[1:] * year
        compared = ahead * year / usual
        level = "about its usual level" if 0.85 < compared < 1.15 else "above its usual level" if compared > 1 else "below its usual level"
        return {
            "headline": f"{values['symbol']}'s volatility is {ahead * year:.0%} a year now, {level} of {usual:.0%}.",
            "facts": [
                ["Expected move tomorrow", f"±{ahead:.1%}", "A typical day's swing at today's volatility. Larger moves happen on some days."],
                ["Do wild days cluster?", "Yes" if clustered else "Not clearly", "Whether the size of a move helps predict the size of the next ones, by a Ljung-Box test over 10 days."],
                ["A jump fades by half in", f"{fades:.0f} trading days" if fades else "Barely fades", f"GARCH keeps {kept:.1%} of extra variance from one day to the next."],
                ["1 day in 20 loses more than", f"{loss:.1%}", "Tomorrow's 95% value at risk."],
                ["Average loss on such a day", f"{average_loss:.1%}", "The expected shortfall."],
            ],
            "charts": [{"title": "Volatility per year over time", "dates": [d.strftime("%Y-%m-%d") for d in closes.index[1:]], "format": "percent",
                        "series": [{"name": "GARCH estimate", "values": (estimated * year).tolist()},
                                   {"name": "Past 21 days, measured", "values": realized.tolist()}]}],
            "notes": ["The GARCH line uses settings fitted on the whole period, so it shows what happened. It is not a test of forecasts. The leaderboard above does that.",
                      "Losses can be larger than these numbers. They describe ordinary bad days, not a crash."],
        }


MODELS = [Garch()]
REPORTS = [VolatilityReport()]
