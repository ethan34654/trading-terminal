"""Kalman filter: estimates something hidden that changes slowly, such as a trend, from noisy daily prices.

Each day it predicts, compares that with the new price, and corrects itself by a part of the miss. It only ever looks back.
"""
import numpy as np

from .base import YEAR, Forecast, Model, Report

SPANS = {"10": "2 weeks", "30": "6 weeks", "90": "4 months"}


def hidden_drift(returns, keep, ratio):
    """Filters the daily drift out of returns. The drift fades back to its average by keep and wanders by ratio, a share of the noise's variance.

    Gives the drift's distance from the average, its variance (as a share of the noise's), the noise's variance, the average and -2 log likelihood.
    """
    average = float(np.mean(returns))
    state, unsure = 0.0, ratio / (1 - keep ** 2)
    squares = logs = 0.0
    for miss in (returns - average).tolist():
        size = unsure + 1
        surprise = miss - state
        squares += surprise * surprise / size
        logs += np.log(size)
        gain = unsure / size
        state = keep * (state + gain * surprise)
        unsure = keep * keep * unsure * (1 - gain) + ratio
    count = len(returns)
    return state, unsure, squares / count, average, count * np.log(squares / count) + logs


class Kalman(Model):
    key, name, category = "kalman", "Kalman filter", "Advanced"
    about = "Estimates the stock's hidden trend below the daily noise, and expects it to fade back to the average pace."
    assumes = "There is a trend that lasts longer than a day, and it changes slowly."
    min_days, refit_days = 500, 63

    def fit(self, past, horizon):
        # A trend that halves in 5 to 250 days, and how much it wanders. The likeliest pair wins
        halves, ratios = np.geomspace(5, 250, 7), np.geomspace(1e-6, 1e-1, 11)
        return min(((0.5 ** (1 / h), r) for h in halves for r in ratios), key=lambda s: hidden_drift(past.returns, *s)[-1])

    def forecast(self, fitted, past, horizon):
        keep, ratio = fitted
        state, unsure, noise, average, _ = hidden_drift(past.returns, keep, ratio)
        steps = np.arange(1, horizon + 1)
        lasting = (1 - keep ** steps) / (1 - keep)    # how much of today's trend adds up over the steps
        wandering = np.concatenate([[0], np.cumsum(lasting ** 2)[:-1]])
        spread = noise * (steps + unsure * lasting ** 2 + ratio * wandering)
        return Forecast.normal(average * steps + state * lasting, np.sqrt(spread), f"Trend now {np.expm1((average + state) * YEAR):+.0%} a year, average {np.expm1(average * YEAR):+.0%}")


def follow_trend(log_prices, span):
    """Level and daily slope of a trend that bends slowly, on each day. A longer span bends more slowly."""
    bend = span ** -4.0
    state, unsure = np.array([log_prices[0], 0.0]), np.diag([1.0, 1e-2])
    move = np.array([[1.0, 1.0], [0.0, 1.0]])
    found = []
    for price in log_prices:
        state, unsure = move @ state, move @ unsure @ move.T
        unsure[1, 1] += bend
        size = unsure[0, 0] + 1
        surprise, gain = price - state[0], unsure[:, 0] / size
        state, unsure = state + gain * surprise, unsure - np.outer(gain, unsure[0])
        found.append(state)
    return np.array(found)


def chance_slope(daily_sd, span):
    """The standard deviation of the slope that a price without any trend would show, just from random moves of this size."""
    # A single move shows how much each past day counts in the slope
    response = follow_trend(np.append(np.zeros(5 * span), np.ones(20 * span)), span)[5 * span:, 1]
    return daily_sd * float(np.sqrt((response ** 2).sum()))


def moving_beta(stock, market):
    """Beta on each day, from that day and the ones before. How fast it may change is the likeliest speed for these returns.

    At its fastest it still remembers about three months, or a single wild day such as an earnings report would throw it off.
    """
    stock, market = stock - stock.mean(), market - market.mean()

    def run(ratio):
        beta, unsure, squares, logs, found = 1.0, 1.0 / np.var(market), 0.0, 0.0, []
        for y, x in zip(stock.tolist(), market.tolist()):
            unsure += ratio
            size = x * x * unsure + 1
            surprise = y - beta * x
            gain = unsure * x / size
            beta += gain * surprise
            unsure *= 1 - gain * x
            squares += surprise * surprise / size
            logs += np.log(size)
            found.append(beta)
        return len(found) * np.log(squares) + logs, found

    typical = 1 / np.var(market)
    return np.array(min((run(r * typical) for r in np.geomspace(1e-7, 60 ** -2.0, 9)), key=lambda f: f[0])[1])


class KalmanReport(Report):
    key, name, category = "trend", "Hidden trend and changing beta (Kalman)", "Trend"
    about = "Draws the trend that a Kalman filter sees below the noise of a stock's price, and how closely the stock followed the market over time."
    inputs = [
        {"name": "symbol", "label": "Stock", "type": "ticker", "value": ""},
        {"name": "market", "label": "Compare with", "type": "ticker", "value": "SPY"},
        {"name": "span", "label": "Follow trends of about", "type": "select", "value": "30", "options": [[k, v] for k, v in SPANS.items()]},
        {"name": "years", "label": "Show", "type": "select", "value": "2", "options": [["1", "1 year"], ["2", "2 years"], ["5", "5 years"]]},
    ]

    def run(self, load, values):
        symbol, market, span = values["symbol"], values["market"], int(values["span"])
        if symbol == market:
            raise ValueError("Pick something else to compare with than the stock itself")
        closes = load(symbol).Close
        shown = int(values["years"]) * YEAR
        # A year before the chart lets the filter settle
        closes = closes.iloc[-shown - YEAR:]
        if len(closes) < 2 * YEAR:
            raise ValueError("This needs about two years of prices")
        trend = follow_trend(np.log(closes.to_numpy()), span)
        other = load(market).Close.reindex(closes.index, method="ffill")
        if other.isna().any():
            raise ValueError(f"{market} doesn't have prices for the whole period")
        beta = moving_beta(*(np.diff(np.log(c.to_numpy())) for c in (closes, other)))
        start = max(YEAR, len(closes) - shown)
        dates = [d.strftime("%Y-%m-%d") for d in closes.index[start:]]
        slope, level = trend[-1, 1], float(np.exp(trend[-1, 0]))
        error = chance_slope(np.diff(np.log(closes.to_numpy()[-YEAR - 1:])).std(), span)
        sure = abs(slope) > 2 * error
        way = "up" if slope > 0 else "down"
        turns = np.flatnonzero(np.diff(np.sign(trend[:, 1])))
        since = closes.index[turns[-1] + 1] if len(turns) else closes.index[0]
        gap = float(closes.iloc[-1]) / level - 1
        return {
            "headline": f"{symbol}'s trend points {way}" + ("." if sure else ", but no more than chance alone often makes it."),
            "facts": [["Pace of the trend", f"{np.expm1(slope * 21):+.1%} a month", f"A stock without any trend would often show up to ±{np.expm1(2 * error * 21):.0%} by chance."],
                      [f"Has pointed {way} since", f"{since:%b %d, %Y}" if len(turns) else f"before {since:%b %Y}", "The day the filter noticed it, which is later than the real turn."],
                      ["Price against the trend", f"{gap:+.1%}", f"${closes.iloc[-1]:,.2f} against ${level:,.2f}."],
                      ["Beta now", f"{beta[-1]:.2f}", f"Moves about {beta[-1]:.2f}% when {market} moves 1%. It was {beta[start - 1]:.2f} at the start of the chart."]],
            "charts": [{"title": "Price and its estimated trend", "dates": dates, "format": "money", "series": [{"name": symbol, "values": closes.iloc[start:].tolist()}, {"name": "Trend", "values": np.exp(trend[start:, 0]).tolist()}]},
                       {"title": f"Beta against {market}", "dates": dates, "format": "number", "series": [{"name": "Beta", "values": beta[start - 1:].tolist()}]}],
            "notes": ["Each point of the trend only uses prices up to that day, so it is what you would have seen then. That is also why it turns late.",
                      "A trend that points up is not a forecast that it continues. Pick “Kalman filter” in the lab above to see how well following trends forecast this stock.",
                      "Prices are adjusted for splits and dividends, so older ones are lower than what was paid then."],
        }


MODELS = [Kalman()]
REPORTS = [KalmanReport()]
