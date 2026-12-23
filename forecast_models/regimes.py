"""Market regimes: spells in which a stock or the whole market behaves alike, such as calm and rising or wild and falling.

A Hidden Markov Model assumes each day belongs to a regime that can't be seen, only guessed from that day's move. It
learns how each regime behaves and how often one turns into another. It is fitted with statsmodels, because hmmlearn has
no ready-made Windows package for the newest Python.

Clustering is simpler: it groups days whose 3-month return and 1-month volatility look alike.
"""
import warnings
from itertools import groupby

import numpy as np

from .base import YEAR, Forecast, Model, Report

MONTH, QUARTER = 21, 63    # trading days
PATHS = 5000


# ------------------------------------------------------------------ Hidden Markov Model
def markov(returns, regimes):
    from statsmodels.tsa.regime_switching.markov_regression import MarkovRegression
    return MarkovRegression(100 * returns, k_regimes=regimes, switching_variance=True)


def fit_markov(returns, regimes):
    """The model's settings: how each regime behaves and how often it changes."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        params = np.asarray(markov(returns, regimes).fit(disp=False, maxiter=200, em_iter=20).params)
    if not np.isfinite(params).all():
        raise ValueError("The regimes couldn't be told apart in these prices")
    return params


def read_markov(returns, params, regimes):
    """The regimes from calm to wild, as (chance of each on each day, chance of moving from row to column in a day,
    average daily return, daily standard deviation). The chance on a day only uses returns up to that day."""
    model = markov(returns, regimes)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        chances = np.asarray(model.filter(params).filtered_marginal_probabilities)
    mean, sd = params[-2 * regimes:-regimes] / 100, np.sqrt(params[-regimes:]) / 100
    moves = model.regime_transition_matrix(params)[:, :, 0].T    # statsmodels has it from column to row
    order = np.argsort(sd)
    return chances[:, order], moves[np.ix_(order, order)], mean[order], sd[order]


def ahead(now, moves, horizon):
    """The chance of each regime on each of the coming days, one row per day."""
    rows = []
    for _ in range(horizon):
        now = now @ moves
        rows.append(now)
    return np.array(rows)


def simulate(now, moves, mean, sd, horizon):
    """Daily returns of two switching regimes, one row per possible future."""
    dice = np.random.default_rng(1)
    regime = (dice.random(PATHS) < now[1]).astype(int)
    daily = np.empty((PATHS, horizon))
    for day in range(horizon):
        regime = (dice.random(PATHS) < moves[regime, 1]).astype(int)
        daily[:, day] = dice.normal(mean[regime], sd[regime])
    return daily


class HiddenMarkov(Model):
    key, name, category = "hmm", "Hidden Markov Model", "Market regimes"
    about = "Guesses whether the stock is in a calm or a wild regime, and simulates how it could switch between them."
    assumes = "Every day belongs to one of two regimes. How each behaves, and how often they switch, stays the same."
    min_days, refit_days = 500, 42

    def fit(self, past, horizon):
        return fit_markov(past.returns, 2)

    def read(self, fitted, past):
        chances, moves, mean, sd = read_markov(past.returns, fitted, 2)
        return chances[-1], moves, mean, sd, f"{chances[-1][1]:.0%} chance that it is in its wild regime now"

    def forecast(self, fitted, past, horizon):
        now, moves, mean, sd, note = self.read(fitted, past)
        return Forecast.paths(simulate(now, moves, mean, sd, horizon), note)


class HiddenMarkovVolatility(HiddenMarkov):
    key, name, kind = "hmm-volatility", "Hidden Markov Model (volatility)", "volatility"
    about = "Guesses whether the stock is in a calm or a wild regime. Expected volatility follows from the chance of each on the coming days."

    def forecast(self, fitted, past, horizon):
        now, moves, mean, sd, note = self.read(fitted, past)
        chances = ahead(now, moves, horizon)
        return Forecast.volatility(np.sqrt(chances @ (sd ** 2 + mean ** 2) - (chances @ mean) ** 2), note)


# ------------------------------------------------------------------ clustering
def cluster(returns):
    """(regime of each day, their names, 3-month return, 1-month volatility per year), from the first day with a 3-month return.

    Starts from the five regimes people usually name, lets k-means move them to where the days are, then names them by
    where they ended up. Two with the same name become one.
    """
    from scipy.cluster.vq import kmeans2
    sums, squares = np.cumsum(np.r_[0, returns]), np.cumsum(np.r_[0, returns ** 2])
    trend = sums[QUARTER:] - sums[:-QUARTER]
    average = (sums[MONTH:] - sums[:-MONTH]) / MONTH
    swings = np.sqrt(np.maximum((squares[MONTH:] - squares[:-MONTH]) / MONTH - average ** 2, 1e-12) * YEAR)[QUARTER - MONTH:]
    level = np.log(swings)
    usual = returns.std() * np.sqrt(QUARTER)    # a 3-month move of ordinary size
    points = np.column_stack([trend / usual, (level - level.mean()) / level.std()])
    start = np.array([[1, 0], [-1, 0], [0, 0], [0, 1.5], [0, -1.5]], float)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")    # an empty group just isn't used
        centers, found = kmeans2(points, start, iter=100, minit="matrix")
    called = [name_regime(direction, "high" if wild > 0.5 else "low" if wild < -0.5 else "") for direction, wild in centers]
    used = sorted(set(found), key=lambda g: centers[g][1])    # calm to wild
    names = list(dict.fromkeys(called[g] for g in used))
    return np.array([names.index(called[g]) for g in found]), names, np.expm1(trend), swings


# ------------------------------------------------------------------ both
def name_regime(direction, volatility):
    """direction: the return as a share of the swings. Below half, up or down, it is called sideways."""
    word = "Bullish" if direction > 0.5 else "Bearish" if direction < -0.5 else "Sideways"
    return f"{word}, {volatility} volatility" if volatility else word


def pick_colors(names):
    """A place in the page's chart colors for each regime: green for the first bullish one, orange for bearish, blue for sideways."""
    wanted, free, picked = {"Bullish": 2, "Bearish": 1, "Sideways": 0}, [3, 4, 0, 1, 2], []
    for name in names:
        first = wanted[name.split(",")[0]]
        picked.append(first if first not in picked else next(c for c in free if c not in picked and c not in [wanted[n.split(",")[0]] for n in names]))
    return picked


def spells(regimes):
    """[(regime, days in a row), ...] in order."""
    return [(int(regime), len(list(days))) for regime, days in groupby(regimes)]


def counted_moves(regimes, count, days):
    """How often each regime (row) had turned into each other one (column) some days later."""
    seen = np.zeros((count, count))
    np.add.at(seen, (regimes[:-days], regimes[days:]), 1)
    totals = seen.sum(axis=1, keepdims=True)
    return np.divide(seen, totals, out=np.full_like(seen, np.nan), where=totals > 0)


def percent(value, digits=0, sign=False):
    return "n/a" if not np.isfinite(value) else f"{value:{'+' if sign else ''}.{digits}%}"


class RegimeReport(Report):
    key, name, category = "regimes", "Market regime", "Market regimes"
    about = "What kind of market a stock or fund is in now, such as calm and rising or wild and falling, and how likely that is to change. SPY stands for the US stock market."
    inputs = [
        {"name": "symbol", "label": "Stock or fund", "type": "ticker", "value": "SPY"},
        {"name": "method", "label": "Method", "type": "select", "value": "hmm", "options": [["hmm", "Hidden Markov Model"], ["clusters", "Clustering"]]},
        {"name": "years", "label": "Past prices", "type": "select", "value": "10", "options": [["5", "5 years"], ["10", "10 years"]]},
    ]

    def run(self, load, values):
        symbol, hidden = values["symbol"], values["method"] == "hmm"
        closes = load(symbol).Close.iloc[-int(values["years"]) * YEAR - 1:]
        if len(closes) < 3 * YEAR:
            raise ValueError("This needs about three years of prices")
        logs = np.log(closes.to_numpy())
        returns = np.diff(logs)
        if returns.std() < 1e-6:
            raise ValueError(f"{symbol}'s price barely moves, so it has no regimes")

        if hidden:
            chances, moves, _, _ = read_markov(returns, fit_markov(returns, 3), 3)
            regimes = chances.argmax(axis=1)
            names = []
            for i, level in enumerate(("low", "medium", "high")):
                own = returns[regimes == i]
                names.append(name_regime(own.mean() / own.std() * np.sqrt(YEAR) if len(own) > 1 else 0, level))    # return next to volatility, per year
            later = {days: np.linalg.matrix_power(moves, days) for days in (5, MONTH)}
            odds = {days: 1 - (chances[-1] @ later[days])[regimes[-1]] for days in later}
        else:
            regimes, names, trend, swings = cluster(returns)
            later = {days: counted_moves(regimes, len(names), days) for days in (5, MONTH)}
            odds = {days: 1 - later[days][regimes[-1], regimes[-1]] for days in later}
        closes, logs, returns = closes.iloc[-len(regimes):], logs[-len(regimes):], returns[-len(regimes):]
        now, runs, count, colors = int(regimes[-1]), spells(regimes), len(names), pick_colors(names)
        after = np.expm1(logs[MONTH:] - logs[:-MONTH])
        dates = [d.strftime("%Y-%m-%d") for d in closes.index]

        def row(name, own, lengths):
            """own: which days belong to it"""
            mine = returns[own] if hidden else np.log1p(trend[own])    # what the method told the regimes apart by
            swing = mine.std() * np.sqrt(YEAR) if hidden and len(mine) else swings[own].mean() if not hidden else np.nan
            length = round(np.mean(lengths)) if lengths else 0
            next_month = after[own[:-MONTH]]
            return [name, percent(own.mean()), percent(np.expm1(mine.mean()) if len(mine) else np.nan, 2 if hidden else 1, True), percent(swing),
                    f"{length} day{'s' if length > 1 else ''}" if length else "n/a",
                    percent(next_month.mean() if len(next_month) else np.nan, 1, True)]

        def colored(i):
            """The price while regime i lasts, joined to the day before it so that a single day shows too."""
            own = regimes == i
            return [float(c) if show else None for c, show in zip(closes, own | np.r_[own[1:], False])]

        charts = [{"title": "Price, colored by regime", "dates": dates, "format": "money",
                   "series": [{"name": name, "color": colors[i], "values": colored(i)} for i, name in enumerate(names)]}]
        if hidden:
            charts.append({"title": "Chance of each regime, past 12 months", "dates": dates[-YEAR:], "format": "percent",
                           "series": [{"name": name, "color": colors[i], "values": chances[-YEAR:, i].tolist()} for i, name in enumerate(names)]})
        else:
            charts.append({"title": "The two things it looks at, past 12 months", "dates": dates[-YEAR:], "format": "percent",
                           "series": [{"name": "Return over 3 months", "values": trend[-YEAR:].tolist()},
                                      {"name": "Volatility per year, over 1 month", "values": swings[-YEAR:].tolist()}]})
        since = "The model's own estimate. It counts the chance that today's regime is a different one than it seems." if hidden else "How often it had changed that much later in the past."
        return {
            "headline": f"{symbol}'s regime now: {names[now].lower()}. The chance of another regime in a month is {percent(odds[MONTH])}.",
            "facts": [
                ["Regime now", names[now], f"For {runs[-1][1]} trading day{'s' if runs[-1][1] > 1 else ''} so far."],
                *([["How sure the model is", percent(chances[-1][now]), "The chance it gives this regime today. The rest is spread over the others."]] if hidden else []),
                ["Another regime in a week", percent(odds[5]), since],
                ["Another regime in a month", percent(odds[MONTH]), since],
            ],
            "charts": charts,
            "tables": [
                {"title": "What each regime was like",
                 "head": ["Regime", "Share of days", "Average return per day" if hidden else "Average return over 3 months", "Volatility per year", "Average length", "Average return in the month after"],
                 "rows": [*(row(name, regimes == i, [n for r, n in runs if r == i]) for i, name in enumerate(names)),
                          row("All days", np.ones(len(regimes), bool), [])]},
                {"title": "Chance of each regime one month later", "head": ["From", *(f"To: {name}" for name in names)],
                 "rows": [[name, *(percent(later[MONTH][i, j]) for j in range(count))] for i, name in enumerate(names)]},
            ],
            "notes": [
                "A regime describes how prices have been moving. It is not a signal to buy or sell. Compare the last column with “All days” to see whether a regime said anything about the month after it.",
                *(["The model learns from the size and direction of each day's move. It tells calm from wild much better than up from down, so trust the volatility part of a name more.",
                   "On a single stock, the high volatility regime is often just a few days around earnings.",
                   "The forecasts further up have two Hidden Markov Models with two regimes each. The leaderboard there shows how they would have done on past prices."] if hidden else
                  ["Days are grouped by their 3-month return and 1-month volatility, so a new regime only shows up some time after it began.",
                   "Every day gets the group it is closest to, even when it is close to two. The method doesn't say how sure it is."]),
                "Sideways means the average return is small next to the price swings: less than half of them.",
                "The regimes were learned from the whole period, so earlier days are judged with some hindsight. A week is 5 trading days and a month is 21.",
            ],
        }


MODELS = [HiddenMarkov(), HiddenMarkovVolatility()]
REPORTS = [RegimeReport()]
