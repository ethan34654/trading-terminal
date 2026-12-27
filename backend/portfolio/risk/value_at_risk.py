"""Value at risk and expected shortfall: how much the account could lose over a day, a week or a month.

Both use today's mix on past prices, with cash included as money that doesn't move. Value at risk (VaR) is the loss that is only
passed on the worst days, and expected shortfall is the average loss on those days. Three methods answer the same question:
the past as it was, the past scaled to how wild the market is now, and a normal distribution. Options are priced again for
every past move, because they don't gain and lose in a straight line.
"""
import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.common.ranges import possible, start_of, usable
from backend.common.shared import method
from backend.portfolio.risk.metrics import FUND, YEAR
from backend.portfolio.risk.portfolio_risk import YAHOO, about_others, todays_mix
from backend.portfolio.risk.risk_positions import OPTION, option_gain, shares

CONFIDENCE = (0.90, 0.95, 0.975, 0.99)
PERIODS = {1: "day", 5: "week", 21: "month"}    # trading days
YEARS = (1, 3, 5, 10)
MEMORY = 0.94               # how much of yesterday's variance carries over, as in RiskMetrics
WARM_UP = 60                # days before the running volatility is used
SMALLEST_SD = 1e-6
FEWEST_PERIODS = 5          # separate periods beyond the limit. With fewer, the answer hangs on one or two events
TEST_WINDOW, TEST_DAYS, FEWEST_TEST_DAYS = 500, 5 * YEAR, 250
UNLIKELY = 0.05             # a check with a lower chance than this counts as failed
WORST = 5
BARS = 40

METHODS = {"past": "The past as it was", "now": "The past at today's volatility", "normal": "Normal distribution"}


# ------------------------------------------------------------------ the figures
def beyond(results, confidence):
    """(VaR, expected shortfall) as losses above 0: the mildest and the average of the worst results."""
    ordered = np.sort(np.asarray(results, float))
    count = max(int(np.ceil(len(ordered) * (1 - confidence) - 1e-9)), 1)
    return float(-ordered[count - 1]), float(-ordered[:count].mean())


def normal(mean, sd, confidence):
    from scipy.special import ndtri
    z = float(ndtri(confidence))
    density = np.exp(-z * z / 2) / np.sqrt(2 * np.pi)
    return float(z * sd - mean), float(sd * density / (1 - confidence) - mean)


def over(daily, days):
    """The return over each run of days, by its last day."""
    if days == 1:
        return daily
    grown = np.log1p(daily.clip(lower=-0.999999)).rolling(days).sum().dropna()
    return np.expm1(grown)


def running_sd(daily):
    """The volatility expected for each day from the days before it, newest days first in weight. One more value than there are days: the next day's."""
    values = daily.to_numpy()
    variance = np.empty(len(values) + 1)
    variance[0] = np.mean(values[:WARM_UP] ** 2)
    for i, r in enumerate(values):
        variance[i + 1] = MEMORY * variance[i] + (1 - MEMORY) * r * r
    return np.maximum(np.sqrt(variance), SMALLEST_SD)


def larger(daily):
    """What each past return is multiplied by, to be as large as it would be at the volatility expected for the next day."""
    sd = running_sd(daily)
    return sd[-1] / sd[:-1]


def three_ways(daily, days, confidence, results=None):
    """results: a function that gives the returns over the period for a scale of the past ones. Without it, the daily ones are compounded."""
    results = results or (lambda scale: over(daily * scale, days))
    plain, scaled = results(1), results(larger(daily))
    found = {"past": beyond(plain, confidence), "now": beyond(scaled, confidence),
             "normal": normal(daily.mean() * days, daily.std(ddof=1) * days ** 0.5, confidence)}
    return [{"key": k, "name": METHODS[k], "var": max(v, 0.0), "shortfall": max(s, 0.0)} for k, (v, s) in found.items()], plain


# ------------------------------------------------------------------ the check
def chance_of(passed, days, expected):
    """How likely so odd a number of passed limits is if the limit is right (Kupiec's test)."""
    from scipy.special import chdtrc, xlogy
    share = passed / days
    fit = xlogy(days - passed, 1 - expected) + xlogy(passed, expected)
    best = xlogy(days - passed, 1 - share) + xlogy(passed, share)
    return float(chdtrc(1, max(2 * (best - fit), 0)))


def check(daily, confidence, period="all"):
    """One-day limits set each day from the days before it only, and how often the next day passed them. None with too few days.

    period: how much of the tested days to look at. The limits themselves always come from all days before.
    """
    tested = min(len(daily) - TEST_WINDOW, TEST_DAYS)
    if tested < FEWEST_TEST_DAYS:
        return None
    days = [d.strftime("%Y-%m-%d") for d in daily.index[-tested:]]
    period = usable(days, period, FEWEST_TEST_DAYS)
    tested -= start_of(days, period)
    sd = pd.Series(running_sd(daily)[:-1], index=daily.index)
    lowest = lambda series: series.rolling(TEST_WINDOW).quantile(1 - confidence, interpolation="lower").shift(1)
    before = daily.rolling(TEST_WINDOW)
    limits = {"past": -lowest(daily), "now": -lowest(daily / sd) * sd,
              "normal": pd.Series(normal(0, 1, confidence)[0] * before.std().shift(1) - before.mean().shift(1), index=daily.index)}
    real, due = daily.tail(tested), tested * (1 - confidence)
    rows = []
    for key, limit in limits.items():
        passed = int((-real > limit.tail(tested)).sum())
        chance = chance_of(passed, tested, 1 - confidence)
        rows.append({"key": key, "name": METHODS[key], "passed": passed, "chance": chance,
                     "verdict": "fits" if chance >= UNLIKELY else "too calm" if passed > due else "too careful"})
    return {"days": tested, "expected": due, "window": TEST_WINDOW, "range": period, "ranges": possible(days, FEWEST_TEST_DAYS), "rows": rows, "times": [d.strftime("%Y-%m-%d") for d in real.index],
            "returns": real.round(5).tolist(), "limits": {k: limits[k].tail(tested).round(5).tolist() for k in ("past", "now")}}


# ------------------------------------------------------------------ what the page draws
def bars(results, limit):
    """Counts of the results in even steps, with a step that ends at the loss limit. The rarest at both ends share the outer bars."""
    values = np.asarray(results)
    low, high = np.quantile(values, [0.001, 0.999])
    width = max((high - low) / BARS, 1e-6)
    first = -limit - width * max(np.ceil((-limit - low) / width), 1)
    count = max(int(np.ceil((high - first) / width)), 2)
    place = np.clip(np.ceil((values - first) / width - 1e-9).astype(int) - 1, 0, count - 1)
    return {"from": float(first), "width": float(width), "parts": (np.bincount(place, minlength=count) / len(values)).tolist()}


def worst_periods(results, days, stocks, market, options=None):
    """The worst results that don't overlap, with the holding that cost the most in each. stocks: daily returns times weights.

    options: a column for each option with what it did over the whole period up to each day.
    """
    found, taken = [], []
    order = results.sort_values()
    place = {day: i for i, day in enumerate(stocks.index)}
    for day, value in order.items():
        end = place[day]
        if value >= 0 or len(found) == WORST:
            break
        if any(abs(end - other) < days for other in taken):
            continue
        taken.append(end)
        parts = stocks.iloc[end - days + 1:end + 1].sum()
        if options is not None:
            parts = pd.concat([parts, options.loc[day]])
        most = parts.idxmin()
        found.append({"from": stocks.index[end - days + 1].strftime("%Y-%m-%d"), "to": day.strftime("%Y-%m-%d"), "change": float(value),
                      "market": float(market[day]), "most": most, "most_change": float(parts[most])})
    return found


class Mix:
    """What today's account would have done on past days, cash included, and what todays_mix says about the stocks."""
    def __init__(self, holdings, total):
        if total <= 0:
            raise HTTPException(400, "Your account has no money left, so its risk can't be measured")
        self.returns, weights, self.left_out, self.limited_by = todays_mix(holdings, total)
        self.about, self.total = about_others(holdings, self.returns, full=True), total
        self.in_stocks = min(sum(h["value"] for h in shares(holdings)) / total, 1)
        self.options = [h for h in holdings if h.get("kind") == OPTION]
        # The parts of the account in everything but options and cash, which doesn't move
        self.weights = weights.drop([h["symbol"] for h in self.options]) * (1 if self.about else self.in_stocks)

    def of_options(self, days, scale=1, last=None):
        """What each option gained over each run of days, as a part of the account. None without options. last: only this many of the newest days"""
        if not self.options:
            return None
        table = self.returns if last is None else self.returns.tail(last)
        run = lambda name: over(table[name] * scale, days)
        return pd.DataFrame({h["symbol"]: pd.Series(option_gain(h, run(f"{h['symbol']}: stock"), run(f"{h['symbol']}: dollar"), days), table.index[days - 1:]) / self.total for h in self.options})

    def over(self, days, scale=1, last=None):
        """The account's return over each run of days."""
        table = self.returns if last is None else self.returns.tail(last)
        found, options = over((table[self.weights.index] @ self.weights) * scale, days), self.of_options(days, scale, last)
        return found if options is None else found + options.sum(axis=1)


def risk_limits(holdings, total, years=5):
    """One-day value at risk and expected shortfall at 95% and 99%, as parts of the whole account above 0. For the alerts and reports.

    The same figures as the first ones on the page, by the method "past".
    """
    daily = Mix(holdings, total).over(1).tail(years * YEAR)
    found = {f"{c * 100:g}": [max(x, 0.0) for x in beyond(daily, c)] for c in (0.95, 0.99)}
    return {"var": {c: v for c, (v, _) in found.items()}, "shortfall": {c: s for c, (_, s) in found.items()},
            "from": daily.index[0].strftime("%Y-%m-%d"), "to": daily.index[-1].strftime("%Y-%m-%d")}


def measure(holdings, total, confidence=0.95, days=1, years=5, tested="all"):
    """The account's value at risk and expected shortfall, as parts of the account ("var", "shortfall") and as money.

    holdings, total: app.py's portfolio. The figures at the top level are those of the method "past".
    """
    if confidence not in CONFIDENCE or days not in PERIODS or years not in YEARS:
        raise HTTPException(400, "Invalid choice")
    mix = Mix(holdings, total)
    returns, in_stocks, left_out, limited_by = mix.returns, mix.in_stocks, mix.left_out, mix.limited_by
    every = mix.over(1)
    daily = every.tail(years * YEAR)
    ways, results = three_ways(daily, days, confidence, lambda scale: mix.over(days, scale, len(daily)))
    var, shortfall = ways[0]["var"], ways[0]["shortfall"]
    sd = running_sd(daily)
    now, usual = float(sd[-1] * YEAR ** 0.5), float(daily.std(ddof=1) * YEAR ** 0.5)
    last = daily.index[-1].strftime("%Y-%m-%d")
    market = over(returns[FUND].tail(len(daily)), days)
    separate = len(daily) / days * (1 - confidence)
    return {
        "confidence": confidence, "days": days, "period": PERIODS[days], "years": years, "total": total, "others": mix.about, "in_stocks": in_stocks,
        "var": var, "shortfall": shortfall, "var_money": var * total, "shortfall_money": shortfall * total,
        "methods": [{**w, "var_money": w["var"] * total, "shortfall_money": w["shortfall"] * total} for w in ways],
        "market": dict(zip(("var", "shortfall"), (max(x, 0.0) for x in beyond(market, confidence)))),
        "volatility_now": now, "volatility_usual": usual, "few": separate < FEWEST_PERIODS, "separate": separate,
        "bars": bars(results, var), "worst": worst_periods(results, days, returns[mix.weights.index].tail(len(daily)) * mix.weights, market, mix.of_options(days, last=len(daily))),
        "check": check(every, confidence, tested), "from": daily.index[0].strftime("%Y-%m-%d"), "to": last, "left_out": left_out,
        "limited_by": limited_by if len(returns) < years * YEAR else None,
        "method": method("Value at risk and expected shortfall",
                         "VaR = the smallest of the worst (1 − confidence) results. Expected shortfall = the average of those results. "
                         "Result = today's weights × each stock's past return, compounded over the period.", [
            ("Account value", total, "money", "market price", "Your cash and the latest prices", None),
            ("Part in stocks", in_stocks, "percent", "calculated", "Holdings ÷ account" + (". Your other positions are counted too" if mix.about else ""), None),
            ("Daily returns used", len(daily), "number", "market price", f"{YAHOO}, closes adjusted for splits and dividends", last),
            ("Results compared", len(results), "number", "calculated", f"Every run of {days} trading day{'s' * (days > 1)}. Longer runs overlap", last),
            ("Confidence", confidence, "percent", "your choice", "The box above", None),
            ("Volatility now, a year", now, "percent", "calculated", f"Running average with a memory of {MEMORY}", last),
            ("Volatility in the period, a year", usual, "percent", "calculated", "Standard deviation × √252", last),
        ], ["“At today's volatility” multiplies each past return by volatility now ÷ volatility then.",
            "“Normal distribution” uses only the average and the standard deviation, with the standard deviation growing by the square root of the days."])}
