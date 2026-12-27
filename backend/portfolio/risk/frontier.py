"""Efficient frontier: every sensible way to split money over some stocks, by risk and return (Markowitz, 1952).

The frontier holds the mixes with the least risk for their return. Risk comes from a year's volatility and covariance,
which are fairly steady. The return is either the past average, which says little about the future, or the return that is
fair for each stock's market risk (CAPM). So there is always a check on a year that the mixes were chosen without.
"""
from typing import Literal

import numpy as np
from fastapi import HTTPException
from pydantic import BaseModel, Field
from scipy.optimize import minimize, minimize_scalar

from backend.common import short_rate
from backend.portfolio import portfolios
from backend.portfolio.mixes import covariance, steadiest
from backend.portfolio.montecarlo import past_returns
from backend.portfolio.risk.metrics import FUND, YEAR, beta, volatility
from backend.research.dcf import EQUITY_PREMIUM, treasury_yield

FEWEST, MOST = 2, 15        # stocks
CLOUD = 5000                # random mixes
STEPS = 40                  # points on the frontier
TINY = 0.0005               # a smaller part is only rounding
SEED = 7                    # the same stocks give the same random mixes


class Ask(BaseModel):
    symbols: list[str] = Field(min_length=1, max_length=100)
    years: Literal[1, 3, 5, 10] = 5
    limit: int = Field(100, ge=5, le=100)             # percent of the mix in one stock, at most
    returns: Literal["past", "fair"] = "past"


# ------------------------------------------------------------------ the mathematics
def tidy(w):
    w = np.where(w < TINY, 0, w)
    return w / w.sum()


def highest_return(means, most):
    """Fills the stocks with the highest return up to the limit."""
    w, left = np.zeros(len(means)), 1.0
    for i in np.argsort(-means):
        w[i] = min(most, left)
        left -= w[i]
    return w


def least_risk(cov, means, goal, most, start):
    """The weights with the lowest variance that reach a return, add up to 1 and stay between 0 and most."""
    size = np.trace(cov) / len(cov)    # so the numbers are near 1, whatever the stocks
    found = minimize(lambda w: w @ cov @ w / size, start, jac=lambda w: 2 * cov @ w / size, method="SLSQP", bounds=[(0, most)] * len(cov),
                     constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1, "jac": lambda w: np.ones(len(w))},
                                  {"type": "eq", "fun": lambda w: (w @ means - goal) * 10, "jac": lambda w: means * 10}],
                     options={"maxiter": 500, "ftol": 1e-12})
    w = np.clip(found.x, 0, most)
    return w / w.sum()


def frontier(means, cov, most):
    """Weights from the lowest risk to the highest return, in even steps of return."""
    low, high = steadiest(cov, most), highest_return(means, most)
    if (high - low) @ means < 1e-6:
        return [low]
    goals = np.linspace(low @ means, high @ means, STEPS)
    path = [low]
    for goal in goals[1:-1]:
        # Starting between the last point and the end, which already reaches the goal
        last = path[-1]
        part = (goal - last @ means) / ((high - last) @ means)
        path.append(least_risk(cov, means, goal, most, last + np.clip(part, 0, 1) * (high - last)))
    return [*path, high]


def best_ratio(path, means, cov, most, safe):
    """The mix with the highest return above the safe rate for its risk (the maximum Sharpe ratio)."""
    def ratio(w):
        return (w @ means - safe) / np.sqrt(w @ cov @ w)

    best = int(np.argmax([ratio(w) for w in path]))
    around = path[max(best - 1, 0)], path[min(best + 1, len(path) - 1)]
    low, high = (w @ means for w in around)
    if high - low < 1e-9:
        return path[best]
    found = minimize_scalar(lambda goal: -ratio(least_risk(cov, means, goal, most, path[best])), bounds=(low, high), method="bounded")
    w = least_risk(cov, means, found.x, most, path[best])
    return w if ratio(w) > ratio(path[best]) else path[best]


def random_mixes(n, most, count=CLOUD, seed=SEED):
    """Random weights that respect the limit. Some are spread evenly and others lean on a few stocks, so they fill the whole area."""
    rng = np.random.default_rng(seed)
    parts = [rng.dirichlet(np.full(n, a), count // 4) for a in (1, 0.5, 0.2, 0.1)]
    w = np.concatenate(parts)
    for _ in range(100):
        over = w > most + 1e-9
        if not over.any():
            break
        spare = np.where(over, w - most, 0).sum(axis=1, keepdims=True)
        w = np.minimum(w, most)
        room = most - w
        w += room * spare / np.maximum(room.sum(axis=1, keepdims=True), 1e-12)
    return w


# ------------------------------------------------------------------ the answer
def expected(returns, symbols, how, safe):
    """Each stock's expected return in a year."""
    if how == "past":
        return returns[symbols].mean().to_numpy() * YEAR
    return np.array([safe + beta(returns[s], returns[FUND]) * EQUITY_PREMIUM for s in symbols])


def safe_rate(days, how):
    """The safe return to measure against: what cash earned over these days for past returns, or the 10-year yield for fair ones, which look ahead."""
    if how == "past":
        return short_rate.over(days, portfolios.current().currency)
    rate, day = treasury_yield()
    return {"risk_free": rate, "risk_free_day": day, "risk_free_name": "10-year US Treasury yield", "risk_free_source": "Yahoo Finance"}


def fair_check(returns, symbols, how, most):
    """Mixes chosen without the past year, and what that year did to them. None if there are too few prices."""
    before, after = returns.iloc[:-YEAR], returns.iloc[-YEAR:]
    if len(before) < YEAR:
        return None
    safe = safe_rate(before.index, how)["risk_free"]
    means, cov = expected(before, symbols, how, safe), covariance(before[symbols].to_numpy()) * YEAR
    path = frontier(means, cov, most)
    seen = after[symbols].to_numpy()

    def row(name, daily, w=None):
        return {"name": name, "promised": None if w is None else float(w @ means), "made": float(np.prod(1 + daily) - 1), "volatility": volatility(daily)}

    best, calm, equal = best_ratio(path, means, cov, most, safe), path[0], np.full(len(symbols), 1 / len(symbols))
    return {"from": after.index[0].strftime("%Y-%m-%d"), "learned_from": before.index[0].strftime("%Y-%m-%d"),
            "rows": [row("Best return for the risk", seen @ best, best), row("Lowest risk", seen @ calm, calm),
                     row("Equal split", seen @ equal), row(f"S&P 500 ({FUND})", after[FUND].to_numpy())]}


def explore(ask, holdings, total, clean):
    symbols = list(dict.fromkeys(clean(s) for s in ask.symbols))
    if not FEWEST <= len(symbols) <= MOST:
        raise HTTPException(400, f"Pick from {FEWEST} to {MOST} stocks")
    returns, left_out, limited_by = past_returns(symbols)
    symbols = [s for s in symbols if s not in left_out]
    if len(symbols) < FEWEST:
        raise HTTPException(400, f"Fewer than {FEWEST} of these stocks can be used. " + "; ".join(f"{s}: {why}" for s, why in left_out.items()))
    most = ask.limit / 100
    if most * len(symbols) < 1.0001:
        raise HTTPException(400, f"With at most {ask.limit}% in one stock, you need at least {int(1.0001 / most) + 1} stocks")
    wanted = ask.years * YEAR
    limited_by = limited_by if len(returns) < wanted else None
    returns = returns.tail(wanted)
    known = safe_rate(returns.index, ask.returns)
    safe = known["risk_free"]
    means, cov = expected(returns, symbols, ask.returns, safe), covariance(returns[symbols].to_numpy()) * YEAR

    def point(w):
        w = tidy(w)
        return {"weights": w.tolist(), "return": float(w @ means), "volatility": float(np.sqrt(w @ cov @ w))}

    path = frontier(means, cov, most)
    cloud = random_mixes(len(symbols), most)
    held = {h["symbol"]: h for h in holdings}
    values = np.array([held[s]["value"] if s in held else 0.0 for s in symbols])
    return {
        "symbols": symbols, "from": returns.index[0].strftime("%Y-%m-%d"), "to": returns.index[-1].strftime("%Y-%m-%d"),
        "days": len(returns), "limited_by": limited_by, "left_out": left_out, "limit": ask.limit, "returns": ask.returns,
        "safe": safe, "safe_day": known["risk_free_day"], "safe_name": known["risk_free_name"], "safe_source": known["risk_free_source"], "premium": EQUITY_PREMIUM,
        "stocks": [{"symbol": s, "return": float(m), "volatility": float(np.sqrt(v))} for s, m, v in zip(symbols, means, np.diag(cov))],
        "frontier": [point(w) for w in path], "best": point(best_ratio(path, means, cov, most, safe)),
        "equal": point(np.full(len(symbols), 1 / len(symbols))), "current": point(values / values.sum()) if values.sum() > 0 else None,
        # As whole tenths of a percent, because there are thousands
        "cloud": {"weights": np.rint(cloud * 1000).astype(int).tolist(), "return": np.round(cloud @ means, 5).tolist(),
                  "volatility": np.round(np.sqrt(np.einsum("ij,jk,ik->i", cloud, cov, cloud)), 5).tolist()},
        "check": fair_check(returns, symbols, ask.returns, most),
        # The part of the account to split when the mix goes to Rebalance: what these stocks are now, or else the cash
        "share": float(values.sum() / total) if values.sum() > 0 else max(1 - sum(h["value"] for h in holdings) / total, 0) if total > 0 else 0,
        "owned": bool(values.sum() > 0),
    }
