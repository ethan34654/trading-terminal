"""Vector autoregression (VAR): several markets forecast together, each from the latest moves of all of them."""
import numpy as np
import pandas as pd

from .base import YEAR, Forecast, Model, Report

YIELDS = {"^TNX", "^FVX", "^TYX", "^IRX"}    # these change in percentage points, everything else in percent
GROUPS = {"world": ["SPY", "^TNX", "CAD=X", "CL=F"], "fear": ["SPY", "^TNX", "GC=F", "^VIX"]}
NAMES = {"SPY": "S&P 500 (SPY)", "^TNX": "10-year Treasury yield", "CAD=X": "US dollar in Canadian dollars", "CL=F": "Oil", "GC=F": "Gold", "^VIX": "VIX"}


def changes(closes):
    """Log returns, or percentage points / 100 for yields. One column per ticker."""
    return pd.DataFrame({s: c.diff() / 100 if s in YIELDS else np.log(c).diff() for s, c in closes.items()}).dropna()


def lagged(data, lags, start):
    """The rows to explain, from start on, and what explains them: a constant and the lags before each row."""
    return data[start:], np.column_stack([np.ones(len(data) - start), *(data[start - k:len(data) - k] for k in range(1, lags + 1))])


def fit_var(data, lags):
    """Constants, one matrix per lag, the covariance of the surprises, and the leftover squares. data: one row per step."""
    y, x = lagged(data, lags, lags)
    found = np.linalg.lstsq(x, y, rcond=None)[0]
    left = y - x @ found
    count = data.shape[1]
    return found[0], [found[1 + k * count:1 + (k + 1) * count].T for k in range(lags)], left.T @ left / (len(y) - x.shape[1]), (left ** 2).sum(axis=0)


def choose_lags(data, most, least=0):
    """How many past steps to use by BIC, which adds one only if it clearly helps."""
    def bic(lags):
        y, x = lagged(data, lags, most)    # the same rows for all, or they couldn't be compared
        left = y - x @ np.linalg.lstsq(x, y, rcond=None)[0]
        return np.linalg.slogdet(left.T @ left / len(y))[1] + np.log(len(y)) / len(y) * lags * data.shape[1] ** 2
    return min(range(least, most + 1), key=bic)


def predict(fitted, data, steps):
    """The total change after 1, 2, 3... steps and its standard deviation, one column per market."""
    constant, matrices, surprises, _ = fitted
    size, lags = len(constant), len(matrices)
    known = list(data[len(data) - lags:])
    for _ in range(steps):
        known.append(constant + sum(m @ known[-k] for k, m in enumerate(matrices, 1)))
    # How a surprise today works through: into each later step, and added up
    ripple, total, variance, spreads = [np.eye(size)], np.zeros((size, size)), np.zeros(size), []
    for step in range(steps):
        if step:
            ripple.append(sum((ripple[step - k] @ m for k, m in enumerate(matrices, 1) if k <= step), np.zeros((size, size))))
        total = total + ripple[step]
        variance = variance + np.diag(total @ surprises @ total.T)
        spreads.append(np.sqrt(variance))
    return np.cumsum(known[lags:], axis=0), np.array(spreads)


def helps(data, lags, target, source):
    """The chance to see at least this much help from source's past in predicting target if there is none (a Granger test).

    It allows for weeks of very different size, or a few wild ones such as in March 2020 could make a link look certain.
    """
    from scipy.stats import chi2
    y, x = lagged(data, lags, lags)
    inverse = np.linalg.inv(x.T @ x)
    found = inverse @ x.T @ y[:, target]
    left = y[:, target] - x @ found
    unsure = inverse @ (x * (left ** 2)[:, None]).T @ x @ inverse * len(y) / (len(y) - x.shape[1])
    tested = [1 + k * data.shape[1] + source for k in range(lags)]
    return float(chi2.sf(found[tested] @ np.linalg.solve(unsure[np.ix_(tested, tested)], found[tested]), lags))


class Var(Model):
    key, name, category = "var", "VAR with other markets", "Advanced"
    about = "Forecasts the stock together with the S&P 500, Treasury yields, the Canadian dollar and oil, each from the latest moves of all of them."
    assumes = "Moves in one market reach the others over the next days, in the same way every time."
    # Funds for the currency and oil, because they close at the same moment as the stock. Later prices would leak news into the test
    extra = ("SPY", "^TNX", "FXC", "USO")
    min_days, refit_days = 500, 63

    def table(self, past):
        closes = {"stock": past.prices.Close, **{s: past.extra[s].Close for s in self.extra}}
        data = changes(closes)
        # A stock that is one of the markets, or always moves like one, adds nothing new
        same = [s for s in self.extra if data[s].std() < 1e-12 or abs(np.corrcoef(data[s], data.stock)[0, 1]) > 0.9999]
        return data.drop(columns=same).to_numpy()

    def fit(self, past, horizon):
        data = self.table(past)
        if len(data) < 250:
            raise ValueError("the other markets have too few prices")
        return fit_var(data, choose_lags(data, 5))

    def forecast(self, fitted, past, horizon):
        data = self.table(past)
        centers, spreads = predict(fitted, data, horizon)
        lags = len(fitted[1])
        return Forecast.normal(centers[:, 0], spreads[:, 0], f"Uses the last {lags} day{'s' if lags > 1 else ''} of every market" if lags else "No link between the markets' past and future found, so it expects average growth")


class VarReport(Report):
    key, name, category = "markets", "How markets move each other (VAR)", "Several markets"
    about = "Models a stock and four markets together, week by week: which ones move at the same time, whose past helps predict another, and where the model expects each to go."
    inputs = [
        {"name": "symbol", "label": "Stock", "type": "ticker", "value": ""},
        {"name": "group", "label": "Together with", "type": "select", "value": "world",
         "options": [["world", "S&P 500, Treasury yield, USD/CAD, oil"], ["fear", "S&P 500, Treasury yield, gold, VIX"]]},
        {"name": "years", "label": "Past prices", "type": "select", "value": "10", "options": [["5", "5 years"], ["10", "10 years"], ["15", "15 years"]]},
        {"name": "weeks", "label": "Look ahead", "type": "select", "value": "4", "options": [["1", "1 week"], ["4", "4 weeks"], ["13", "13 weeks"]]},
    ]

    def run(self, load, values):
        symbols, ahead = list(dict.fromkeys([values["symbol"], *GROUPS[values["group"]]])), int(values["weeks"])
        daily = {s: load(s).Close for s in symbols}
        last = min(c.index[-1] for c in daily.values())
        # Weeks, because these markets close at different hours. By day, the one that closes last would seem to predict the others
        closes = pd.DataFrame({s: c.resample("W-FRI").last() for s, c in daily.items()}).ffill().dropna()
        closes = closes[closes.index <= last].iloc[-int(values["years"]) * 52 - 1:]
        table = changes(closes)
        if len(table) < 150:
            raise ValueError(f"{symbols[0]} has less than three years of prices")
        data = table.to_numpy()
        if np.linalg.matrix_rank(np.corrcoef(data.T), tol=1e-4) < len(symbols):
            raise ValueError(f"{symbols[0]} moves exactly like one of the markets, so there is nothing to compare")
        lags = choose_lags(data, 4, least=1)
        centers, spreads = predict(fit_var(data, lags), data, ahead)
        names = [NAMES.get(s, s) for s in symbols]

        # The test: from each past week of the last two years, the next week, from what was known then
        tests = range(len(data) - 104, len(data))
        misses, plain, fitted = [], [], None
        for n, week in enumerate(tests):
            if n % 13 == 0:
                fitted = fit_var(data[:week], lags)
            misses.append(data[week] - predict(fitted, data[:week], 1)[0][0])
            plain.append(data[week] - data[:week].mean(axis=0))
        error, simple = (np.sqrt(np.mean(np.square(m), axis=0)) for m in (misses, plain))

        chances = {(i, j): helps(data, lags, i, j) for i in range(len(symbols)) for j in range(len(symbols)) if i != j}
        strict = 0.05 / len(chances)    # many pairs are tried at once, so one of them easily looks good by luck
        links = [f"{names[j]} on {names[i]}" for (i, j), p in chances.items() if p < strict]
        together = np.corrcoef(data.T)
        pair = max(chances, key=lambda k: abs(together[k]))

        def size(symbol, value):
            return f"{value * 100:+.2f} points" if symbol in YIELDS else f"{np.expm1(value):+.1%}"

        forecasts = []
        for n, s in enumerate(symbols):
            now, low, middle, high = closes[s].iloc[-1], *(centers[-1, n] + z * spreads[-1, n] for z in (-1.2816, 0, 1.2816))
            level = (lambda v: f"{now + v * 100:.2f}%") if s in YIELDS else (lambda v: f"{now * np.exp(v):,.{2 if now >= 10 else 4}f}")
            forecasts.append([names[n], level(0), level(middle), size(s, middle), f"{level(low)} to {level(high)}",
                              f"{(error[n] / simple[n] - 1):+.1%}"])
        return {
            "headline": (f"{len(links)} clear link{'s' if len(links) > 1 else ''} from one week to the next: {', '.join(links)}." if links else "No market's past clearly helps predict another here. They move together, but not one after the other."),
            "facts": [["Closest pair", f"{together[pair]:+.2f}", f"{names[pair[0]]} and {names[pair[1]]}, in the same week. 1 is always together, −1 always opposite, 0 no link."],
                      ["Weeks of memory", str(lags), "How many past weeks the model uses for each forecast."],
                      ["Beat a plain average", f"{int((error < simple).sum())} of {len(symbols)}", "Markets where its one-week forecasts missed by less over the past two years. A small win can be luck."]],
            "tables": [{"title": f"Forecast {ahead} week{'s' if ahead > 1 else ''} after {closes.index[-1]:%b %d, %Y}", "head": ["Market", "Then", "Forecast", "Change", "Likely range (8 out of 10)", "Error against a plain average"], "rows": forecasts},
                       {"title": "Does one market's past help predict another?", "head": ["Predicting", *(f"From {n}" for n in names)],
                        "rows": [[names[i], *("–" if i == j else "Clearly" if chances[i, j] < strict else "Maybe" if chances[i, j] < 0.05 else "No" for j in range(len(symbols)))] for i in range(len(symbols))]},
                       {"title": "How they move in the same week (correlation)", "head": ["", *names], "rows": [[names[i], *(f"{v:+.2f}" for v in together[i])] for i in range(len(symbols))]}],
            "charts": [{"title": "Total change since the start, counted in typical weeks of each market", "dates": [d.strftime("%Y-%m-%d") for d in table.index], "format": "number",
                        "series": [{"name": names[n], "values": (table[s].cumsum() / table[s].std()).tolist()} for n, s in enumerate(symbols)]}],
            "notes": ["In the chart, +10 means a rise as large as 10 typical weekly moves of that market. This way calm and wild markets fit in one picture.",
                      "“Clearly” holds even though many pairs are tried at once. “Maybe” would show up by luck in about 1 of 20 pairs. Neither means that one market causes the other.",
                      "A negative error against the plain average means the model missed by less than always expecting the average week.",
                      "Only whole weeks count, so the forecast starts at the last finished one.",
                      "To forecast a stock with this method and test it, pick “VAR with other markets” in the lab above."],
        }


MODELS = [Var()]
REPORTS = [VarReport()]
