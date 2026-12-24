"""The mathematics of Suggested mix: five ways to split money over some stocks, all under the same limits.

Each method takes yearly covariances (and some of them expected returns) and gives weights that add up to 1. Nothing here
knows about prices, Yahoo or the page, so every number can be worked out again from the inputs that optimize.py sends along.
"""
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import linprog, minimize

LEAST = 0.02                # a smaller part isn't worth owning, so it becomes zero
CONFIDENCE = {"low": 0.25, "medium": 0.5, "high": 0.75}    # how far one view moves the market's return towards yours

# key: the name, what it looks for, and its formula. w: weights, Σ: covariances, σ: volatilities, μ: expected returns
METHODS = {
    "steady": ("Lowest risk", "The split that moved up and down the least.", "Smallest w′Σw"),
    "parity": ("Risk parity", "Every stock adds the same amount of risk, so calm stocks get more money than jumpy ones.", "wᵢ(Σw)ᵢ equal for every stock"),
    "spread": ("Maximum diversification", "Favors stocks that move differently from each other, compared with how much each one swings alone.", "Largest w′σ ÷ √(w′Σw)"),
    "return": ("Mean-variance", "The highest expected return for the risk you accept.", "Largest w′μ, with √(w′Σw) no higher than your risk"),
    "views": ("Black-Litterman", "Starts from what the whole market owns, then leans towards your own expectations.", "Largest w′μ − ½δw′Σw, with μ blended from the market and your views"),
}


class Impossible(Exception):
    """No mix meets all the limits."""


# ------------------------------------------------------------------ risk
def covariance_and_pull(returns):
    """Ledoit and Wolf's (2004) estimate: the sample covariance, pulled towards equal variances and no correlation. And how far (0 to 1)."""
    x = returns - returns.mean(axis=0)
    days, n = x.shape
    sample = x.T @ x / days
    target = np.eye(n) * np.trace(sample) / n
    distance = ((sample - target) ** 2).sum()
    noise = (((x ** 2).T @ (x ** 2)) / days - sample ** 2).sum() / days
    part = min(1, noise / distance) if distance > 0 else 0
    return part * target + (1 - part) * sample, float(part)


def covariance(returns):
    return covariance_and_pull(returns)[0]


def risk_of(w, cov):
    return float(np.sqrt(w @ cov @ w))


def risk_parts(w, cov):
    """Each stock's part of the risk of the mix. They add up to 1."""
    return w * (cov @ w) / (w @ cov @ w)


def diversification(w, cov):
    """The average volatility of the stocks over the volatility of the mix (Choueifaty and Coignard, 2008). 1 means that mixing them helps nothing."""
    return float(w @ np.sqrt(np.diag(cov)) / risk_of(w, cov))


# ------------------------------------------------------------------ limits
@dataclass
class Group:
    """A limit on several stocks together. parts: how much of each stock counts, such as 0.36 for the technology in a fund."""
    name: str
    parts: np.ndarray
    least: float = 0.0
    most: float = 1.0


@dataclass
class Rules:
    least: np.ndarray       # for each stock
    most: np.ndarray
    groups: list = field(default_factory=list)

    def only(self, keep):
        """The same rules for some of the stocks."""
        return Rules(self.least[keep], self.most[keep], [Group(g.name, g.parts[keep], g.least, g.most) for g in self.groups])

    def inequalities(self):
        """A and b, for A w <= b."""
        rows = [(g.parts, g.most) for g in self.groups if g.most < 1] + [(-g.parts, -g.least) for g in self.groups if g.least > 0]
        return np.array([r for r, _ in rows]).reshape(len(rows), len(self.least)), np.array([b for _, b in rows])

    def possible(self):
        """Some weights that meet the rules, or None."""
        if (self.least > self.most).any():
            return None
        a, b = self.inequalities()
        n = len(self.least)
        found = linprog(np.zeros(n), A_ub=a if len(b) else None, b_ub=b if len(b) else None, A_eq=np.ones((1, n)), b_eq=[1], bounds=list(zip(self.least, self.most)))
        return found.x if found.success else None

    def met_by(self, w, slack=1e-6):
        a, b = self.inequalities()
        return bool((w >= self.least - slack).all() and (w <= self.most + slack).all() and (a @ w <= b + slack).all())

    def in_the_way(self):
        """The names of the group limits of which each one, if it were gone, would make the rest possible."""
        return [g.name for i, g in enumerate(self.groups) if Rules(self.least, self.most, self.groups[:i] + self.groups[i + 1:]).possible() is not None]


def solve(work, slope, rules, start, extra=()):
    """The weights with the lowest work that meet the rules and add up to 1. work and slope should be of a size near 1."""
    a, b = rules.inequalities()
    n = len(start)
    demands = [{"type": "eq", "fun": lambda w: w.sum() - 1, "jac": lambda w: np.ones(n)}, *extra]
    if len(b):
        demands.append({"type": "ineq", "fun": lambda w: b - a @ w, "jac": lambda w: -a})
    found = minimize(work, start, jac=slope, method="SLSQP", bounds=list(zip(rules.least, rules.most)), constraints=demands, options={"maxiter": 1000, "ftol": 1e-12})
    w = np.clip(found.x, rules.least, rules.most)
    if not rules.met_by(w, 1e-4) or abs(w.sum() - 1) > 1e-4:
        raise RuntimeError(f"no mix found: {found.message}")
    return w / w.sum()


def beginning(rules):
    """The mix nearest to an equal split that meets the rules."""
    start = rules.possible()
    if start is None:
        raise Impossible
    even = np.full(len(start), 1 / len(start))
    return even if rules.met_by(even) else solve(lambda w: ((w - even) ** 2).sum(), lambda w: 2 * (w - even), rules, start)


# ------------------------------------------------------------------ the five methods
def steadiest(cov, most):
    """The weights with the lowest variance that add up to 1, with none below 0 or above most."""
    n = len(cov)
    w = np.full(n, 1 / n)
    for _ in range(100_000):
        slope = cov @ w
        add = np.argmin(np.where(w < most - 1e-12, slope, np.inf))
        cut = np.argmax(np.where(w > 1e-12, slope, -np.inf))
        gap = slope[cut] - slope[add]
        if gap <= 1e-8 * (w @ slope):    # no pair of stocks is left where moving money helps
            break
        curve = cov[add, add] + cov[cut, cut] - 2 * cov[add, cut]
        step = min(gap / curve if curve > 0 else np.inf, most - w[add], w[cut])
        w[add] += step
        w[cut] -= step
    return w


def lowest_risk(cov, rules):
    size = np.trace(cov) / len(cov)
    return solve(lambda w: w @ cov @ w / size, lambda w: 2 * cov @ w / size, rules, beginning(rules))


def equal_risk(cov):
    """Weights where every stock adds the same risk, without other rules. Goes stock by stock (Griveau-Billion, Richard and Roncalli, 2013)."""
    n = len(cov)
    x = 1 / np.sqrt(np.diag(cov))
    x /= np.sqrt(x @ cov @ x)
    for _ in range(10_000):
        before = x.copy()
        for i in range(n):
            others = cov[i] @ x - cov[i, i] * x[i]
            x[i] = (-others + np.sqrt(others ** 2 + 4 * cov[i, i] / n)) / (2 * cov[i, i])
        if np.abs(x - before).max() <= 1e-10 * x.max():
            break
    return x / x.sum()


def risk_parity(cov, rules):
    """Equal risk from every stock, or as close to it as the rules allow."""
    ideal = equal_risk(cov)
    if rules.met_by(ideal):
        return ideal
    n = len(cov)

    def off(w):
        return risk_parts(w, cov) - 1 / n

    def slope(w):
        pull = cov @ w
        variance = w @ pull
        each = (np.diag(pull) + w[:, None] * cov) / variance - np.outer(w * pull, 2 * pull) / variance ** 2    # row i: how part i changes with each weight
        return 2 * n * each.T @ off(w)

    start = beginning(rules)
    nearest = solve(lambda w: ((w - ideal) ** 2).sum() * n, lambda w: 2 * n * (w - ideal), rules, start)
    return solve(lambda w: n * (off(w) ** 2).sum(), slope, rules, nearest)


def most_diversified(cov, rules):
    alone = np.sqrt(np.diag(cov))

    def work(w):
        return -np.log(w @ alone) + 0.5 * np.log(w @ cov @ w)

    return solve(work, lambda w: -alone / (w @ alone) + cov @ w / (w @ cov @ w), rules, beginning(rules))


def highest_return(means, cov, rules, risk):
    """The highest expected return with a volatility of at most risk. Without such a mix, the one with the lowest risk."""
    calm = lowest_risk(cov, rules)
    if risk_of(calm, cov) >= risk:
        return calm
    size = max(np.ptp(means), 1e-6)
    ceiling = {"type": "ineq", "fun": lambda w: 1 - w @ cov @ w / risk ** 2, "jac": lambda w: -2 * cov @ w / risk ** 2}
    return solve(lambda w: -(w @ means) / size, lambda w: -means / size, rules, calm, [ceiling])


def market_returns(cov, market, aversion):
    """The returns above the safe rate at which the market's own weights are the best mix."""
    return aversion * cov @ market


def blend(implied, cov, views):
    """Black and Litterman's (1992) returns above the safe rate. views: [(weights of the stocks it is about, its return, confidence from 0 to 1)].

    The doubt about each view follows He and Litterman, scaled by the confidence. So a single view with a confidence of a half
    ends halfway between the market's return and yours, and their τ drops out.
    """
    if not views:
        return implied
    about = np.array([p for p, _, _ in views])
    asked = np.array([q for _, q, _ in views])
    spread = about @ cov @ about.T
    doubt = np.diag([(1 - c) / c * spread[i, i] for i, (_, _, c) in enumerate(views)])
    return implied + cov @ about.T @ np.linalg.solve(spread + doubt, asked - about @ implied)


def best_tradeoff(means, cov, rules, aversion):
    """The highest return after a charge for risk. means: above the safe rate."""
    size = aversion * np.trace(cov) / len(cov)
    return solve(lambda w: (0.5 * aversion * w @ cov @ w - w @ means) / size, lambda w: (aversion * cov @ w - means) / size, rules, beginning(rules))


def without_crumbs(pick, rules):
    """Leaves out parts that are too small to matter, and picks again. pick(keep, rules) gives the weights of the stocks in keep."""
    n = len(rules.least)
    keep = np.arange(n)
    w = pick(keep, rules)
    while True:
        big = (w >= LEAST) | (rules.least[keep] > 0)
        if big.all() or not big.any():
            break
        try:
            fewer = pick(keep[big], rules.only(keep[big]))
        except (Impossible, RuntimeError):    # the limits need the small parts
            break
        keep, w = keep[big], fewer
    weights = np.zeros(n)
    weights[keep] = w
    return weights
