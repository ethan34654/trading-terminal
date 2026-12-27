"""Extreme value theory: how bad the rare, very bad days could be, estimated from the worst days so far.

Losses beyond a high limit follow a generalized Pareto distribution, whatever the ordinary days look like. Its shape says
how much worse the worst can get, so it can reach a little beyond what has already happened.
"""
import numpy as np

from .base import YEAR, Report

TAIL = 0.05         # the share of days that count as extreme
MOST_SHAPE = 0.9    # from 1 on, the average loss would be infinite
TEST_YEARS = 5


def fit_tail(beyond):
    """Shape and scale of a generalized Pareto distribution by maximum likelihood. beyond: how far each loss is past the limit."""
    beyond = np.asarray(beyond)
    # For a given ratio of shape to scale the best shape is known, so one number is left to search
    top = beyond.max()
    ratios = np.concatenate([-np.geomspace(0.98, 1e-3, 80), np.geomspace(1e-3, 100, 240)]) / top
    shapes = np.log1p(np.outer(ratios, beyond)).mean(axis=1)
    usable = (np.abs(shapes) > 1e-9) & (shapes > -0.5) & (shapes < MOST_SHAPE)
    ratios, shapes = ratios[usable], shapes[usable]
    best = np.argmin(np.log(shapes / ratios) + shapes)
    return float(shapes[best]), float(shapes[best] / ratios[best])


class Tail:
    def __init__(self, losses):
        self.limit = float(np.quantile(losses, 1 - TAIL))
        self.beyond = losses[losses > self.limit] - self.limit
        if len(self.beyond) < 30:
            raise ValueError("There are too few different daily moves to measure this")
        self.share = len(self.beyond) / len(losses)
        self.shape, self.scale = fit_tail(self.beyond)

    def loss(self, chance, shape=None, scale=None):
        """The loss that a day passes with this chance."""
        shape, scale = shape or self.shape, scale or self.scale
        return min(self.limit + scale / shape * ((chance / self.share) ** -shape - 1), 1.0)

    def average(self, chance):
        """The average loss on the days that pass it."""
        return min((self.loss(chance) + self.scale - self.shape * self.limit) / (1 - self.shape), 1.0)

    def range(self, chance, tries=400):
        """Where loss(chance) would be with other luck, 8 times out of 10."""
        dice = np.random.default_rng(1)
        found = [self.loss(chance, *fit_tail(dice.choice(self.beyond, len(self.beyond)))) for _ in range(tries)]
        return np.quantile(found, [0.1, 0.9])


class TailRisk(Report):
    key, name, category = "tail", "Crash risk (extreme value theory)", "Tail risk"
    about = "Uses only a stock's worst days to estimate how bad a very rare day could be. Ordinary statistics make such days look nearly impossible."
    inputs = [
        {"name": "symbol", "label": "Stock", "type": "ticker", "value": ""},
        {"name": "years", "label": "Past prices", "type": "select", "value": "10", "options": [["5", "5 years"], ["10", "10 years"], ["15", "15 years"]]},
        {"name": "amount", "label": "Money in it, $", "type": "number", "value": "1000", "min": 1, "max": 1e12},
    ]

    def run(self, load, values):
        from scipy.special import ndtr, ndtri
        symbol, amount = values["symbol"], values["amount"]
        every = load(symbol).Close
        window = int(values["years"]) * YEAR
        all_losses = -every.pct_change().to_numpy()[1:]
        losses, closes = all_losses[-window:], every.iloc[-window:]
        if len(losses) < 1000:
            raise ValueError("Very bad days are rare, so this needs at least four years of prices")
        tail, mean, sd = Tail(losses), losses.mean(), losses.std(ddof=1)
        normal = lambda chance: mean - sd * ndtri(chance)

        # The test: a limit for each past day from the days before it, renewed every month
        tested = np.arange(max(750, len(all_losses) - TEST_YEARS * YEAR), len(all_losses))
        limits = np.empty((len(tested), 2))
        for n in range(0, len(tested), 21):
            before = all_losses[max(0, tested[n] - window):tested[n]]
            limits[n:n + 21] = Tail(before).loss(0.01), before.mean() - before.std(ddof=1) * ndtri(0.01)
        passed = (all_losses[tested][:, None] > limits).sum(axis=0)
        due = len(tested) * 0.01

        worst = int(np.argmax(losses))
        rows = []
        for label, chance in (("1 day in 100", 0.01), ("Once a year", 1 / YEAR), ("Once in 5 years", 1 / YEAR / 5), ("Once in 10 years", 1 / YEAR / 10), ("Once in 25 years", 1 / YEAR / 25)):
            loss, (low, high) = tail.loss(chance), tail.range(chance)
            rows.append([label, f"{loss:.1%}", f"{low:.1%} to {high:.1%}", f"${loss * amount:,.0f}", f"{normal(chance):.1%}"])
        ten = tail.loss(1 / YEAR / 10)
        def every_years(chance):
            years = 1 / chance / YEAR if chance > 0 else np.inf
            return "practically never" if years > 1e6 else f"every {years:,.0f} years" if years >= 1.5 else "more than once a year" if years < 0.75 else "about once a year"
        ordinary = float(ndtr(-(ten - mean) / sd))
        heavy = "Heavy" if tail.shape > 0.1 else "Moderate" if tail.shape > -0.1 else "Light"
        dates = [d.strftime("%Y-%m-%d") for d in every.index[1:][tested]]
        return {
            "headline": f"About once in 10 years, {symbol} could lose {ten:.0%} or more in one day. That is ${ten * amount:,.0f} of ${amount:,.0f}.",
            "facts": [["Worst day in this period", f"−{losses[worst]:.1%}", f"{closes.index[worst]:%b %d, %Y}."],
                      ["Average of the worst 1% of days", f"−{tail.average(0.01):.1%}", "The expected shortfall. It counts how bad such days get, not only where they start."],
                      ["Kind of tail", heavy, f"Shape {tail.shape:+.2f}. Above 0, the worst day so far is likely to be beaten by a much worse one some day."],
                      [f"By a normal distribution, a {ten:.0%} loss comes", every_years(ordinary), "That is why ordinary statistics are too calm about crashes."]],
            "tables": [{"title": "How much a very bad day could cost", "head": ["How rare", "Loss of at least", "Likely range", f"Of ${amount:,.0f}", "By a normal distribution"], "rows": rows},
                       {"title": f"Check on the past {len(tested):,} days: how often a loss passed the 1-in-100 limit", "head": ["Method", "Times passed", "Should be about"],
                        "rows": [["Extreme value theory", str(passed[0]), f"{due:.0f}"], ["Normal distribution", str(passed[1]), f"{due:.0f}"]]}],
            "charts": [{"title": "Daily losses and the 1-in-100 limits known at the time (below 0 is a gain)", "dates": dates, "format": "percent",
                        "series": [{"name": "Loss that day", "values": all_losses[tested].tolist()}, {"name": "Extreme value limit", "values": limits[:, 0].tolist()}, {"name": "Normal limit", "values": limits[:, 1].tolist()}]}],
            "notes": [f"It is fitted to the worst {TAIL:.0%} of days, {len(tail.beyond)} of them. The rarer the day, the more of a guess it is, and the ranges only cover luck, not a changed company.",
                      "Bad days come in clusters, so right now the chance can be higher or lower than on average. The volatility tool shows whether times are wild.",
                      "It is about single days. A slow fall over months can cost far more."],
        }


REPORTS = [TailRisk()]
