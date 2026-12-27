"""Bayesian forecasting: start with a belief, and let each new price change it a little.

The answer is a whole range of returns with chances, which also counts how unsure the estimate itself is.
"""
import numpy as np
import pandas as pd

from .base import RANGE_Z, YEAR, Forecast, Model, Report

MARKET = "SPY"
BELIEF, UNSURE = 0.08, 0.10    # growth a year to start from, about what stocks did over the long run, and how unsure that is
SMALL = 0.1                    # how strong a signal is believed to be at first, as a share of a normal move. Real ones are weak


def signals(prices, market):
    """What was known at each day's close: the stock's past month and half year, its volatility, and the market's past month."""
    logs, other = np.log(prices.Close), np.log(market.Close)
    moves = logs.diff()
    return pd.DataFrame({"month": logs.diff(21), "half year": logs.diff(126), "volatility": np.log(moves.rolling(21).std()), "market": other.diff(21)})


class BayesianRegression(Model):
    key, name, category = "bayes", "Bayesian regression", "Advanced"
    about = "Starts from ordinary stock growth and doubts every signal. The stock's trend, its volatility and the market only change the forecast as far as past prices support it."
    assumes = f"Stocks grow about {BELIEF:.0%} a year unless the data says otherwise, and signals are weak but steady."
    extra, min_days = (MARKET,), 500

    def forecast(self, fitted, past, horizon):
        table = signals(past.prices, past.extra[MARKET])
        logs = past.log_prices
        coming = pd.Series(np.append(logs[horizon:] - logs[:-horizon], np.full(horizon, np.nan)), table.index)
        known = table.notna().all(axis=1) & coming.notna()
        middle, spread = table[known].mean(), table[known].std()
        scaled = ((table - middle) / spread.where(spread > 1e-12, 1)).clip(-3, 3)
        x = np.column_stack([np.ones(known.sum()), scaled[known]])
        noise = past.returns.var() * horizon
        believed = np.append(np.log1p(BELIEF) * horizon / YEAR, np.zeros(x.shape[1] - 1))
        doubt = np.append((UNSURE * horizon / YEAR) ** -2, np.full(x.shape[1] - 1, 1 / (SMALL ** 2 * noise)))
        # Each row shares all but one of its days with the next one, so horizon rows together count as one
        weight = 1 / (noise * horizon)
        unsure = np.linalg.inv(weight * x.T @ x + np.diag(doubt))
        found = unsure @ (weight * x.T @ coming[known].to_numpy() + doubt * believed)
        today = np.append(1, scaled.iloc[-1])
        center, own = today @ found, today @ unsure @ today
        part = np.arange(1, horizon + 1) / horizon
        sd = np.sqrt(noise * part + own * part ** 2)
        from scipy.special import ndtr
        return Forecast.normal(center * part, sd, f"{ndtr(center / sd[-1]):.0%} chance that it rises")


def update(returns, belief, unsure):
    """The believed daily growth after each day, and its standard error. The first entry is from before any day."""
    noise = returns.var(ddof=1)
    days = np.arange(len(returns) + 1)
    certain = 1 / unsure ** 2 + days / noise
    return (belief / unsure ** 2 + np.append(0, np.cumsum(returns)) / noise) / certain, 1 / np.sqrt(certain)


class BayesReport(Report):
    key, name, category = "chances", "Chances of a gain or loss (Bayesian)", "Probabilities"
    about = "Starts with your belief about a stock's growth and updates it with every past day. Shows the chance of each return, and how the belief changed."
    inputs = [
        {"name": "symbol", "label": "Stock", "type": "ticker", "value": ""},
        {"name": "belief", "label": "Growth you believe in, % a year", "type": "number", "value": "8", "min": -50, "max": 100},
        {"name": "unsure", "label": "Give or take, %", "type": "number", "value": "10", "min": 0.1, "max": 100},
        {"name": "years", "label": "Learn from", "type": "select", "value": "5", "options": [["2", "2 years"], ["5", "5 years"], ["10", "10 years"]]},
        {"name": "ahead", "label": "Look ahead", "type": "select", "value": "252", "options": [["21", "1 month"], ["63", "3 months"], ["252", "1 year"]]},
    ]

    def run(self, load, values):
        from scipy.special import ndtr
        symbol, ahead = values["symbol"], int(values["ahead"])
        closes = load(symbol).Close.iloc[-int(values["years"]) * YEAR - 1:]
        if len(closes) < YEAR:
            raise ValueError("This needs at least a year of prices")
        returns = np.diff(np.log(closes.to_numpy()))
        believed, errors = update(returns, np.log1p(values["belief"] / 100) / YEAR, values["unsure"] / 100 / YEAR)

        def after(day):
            return believed[day] * ahead, np.sqrt(returns.var(ddof=1) * ahead + (errors[day] * ahead) ** 2)

        def chance_above(limit, day):
            center, sd = after(day)
            return float(1 - ndtr((np.log1p(limit) - center) / sd))

        limits = [-0.3, -0.2, -0.1, 0, 0.1, 0.2, 0.3]
        edges = [None, *limits, None]
        rows = []
        for low, high in zip(edges, edges[1:]):
            name = f"Falls more than {-high:.0%}" if low is None else f"Rises more than {low:.0%}" if high is None else f"{low:+.0%} to {high:+.0%}".replace("+0%", "0%")
            rows.append([name, *(f"{(1 if low is None else chance_above(low, d)) - (0 if high is None else chance_above(high, d)):.0%}" for d in (0, -1))])
        center, sd = after(-1)
        yearly = lambda daily: np.expm1(daily * YEAR)
        when = {21: "month", 63: "3 months", 252: "year"}[ahead]
        dates = [d.strftime("%Y-%m-%d") for d in closes.index]
        return {
            "headline": f"{symbol} has a {chance_above(0, -1):.0%} chance to be higher after the next {when}, by this estimate.",
            "facts": [["Growth believed now", f"{yearly(believed[-1]):+.1%} a year", f"It started at {yearly(believed[0]):+.1%}. Past prices alone would say {yearly(returns.mean()):+.1%}."],
                      ["How sure that is", f"{yearly(believed[-1] - RANGE_Z * errors[-1]):+.0%} to {yearly(believed[-1] + RANGE_Z * errors[-1]):+.0%}", "The real pace should be in here 8 times out of 10."],
                      [f"Return over the next {when}", f"{np.expm1(center - RANGE_Z * sd):+.0%} to {np.expm1(center + RANGE_Z * sd):+.0%}", "8 times out of 10. Mostly chance, and only a little from being unsure about the pace."],
                      ["Chance of losing over 20%", f"{1 - chance_above(-0.2, -1):.0%}", f"Within the next {when}, measured at its end."]],
            "charts": [{"title": "Believed growth a year, updated with each day", "dates": dates, "format": "percent",
                        "series": [{"name": "Estimate", "values": yearly(believed).tolist()}, {"name": "Likely range, low", "values": yearly(believed - RANGE_Z * errors).tolist()}, {"name": "Likely range, high", "values": yearly(believed + RANGE_Z * errors).tolist()}]}],
            "tables": [{"title": f"Chance of each return over the next {when}", "head": ["Return", "By your starting belief", "After learning from prices"], "rows": rows}],
            "notes": ["Years of prices say little about a stock's real pace, because daily noise is so large. That is why the range stays wide and your starting belief still matters.",
                      "It assumes one steady pace and one volatility for the whole period, and ordinary moves. Real crashes happen more often than this says. The tail risk tool covers those.",
                      "A stock that did very well in the past is often picked for that reason, which makes its past pace too rosy a guide."],
        }


MODELS = [BayesianRegression()]
REPORTS = [BayesReport()]
