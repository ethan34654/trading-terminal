"""What drives the risk of today's holdings: how much each one adds, and which market-wide factors they follow.

Both use today's mix on past prices. They describe the holdings, not what the account did.
"""
import io
import time
import zipfile
from threading import Lock

import numpy as np
import pandas as pd
from fastapi import HTTPException

from forecast_models.factors import CLEAR_T, COLUMNS, KEEP_SECONDS, SITE, load_factors, read_factors, regress
from metrics import MOST_LEFT_OUT, YEAR
from montecarlo import past_returns

MOMENTUM_FILE = "F-F_Momentum_Factor_daily_CSV.zip"
FACTOR_YEARS = 3
FEWEST_DAYS = 120           # with factor data, before the exposures say anything

kept = {}                   # "momentum" -> (time, table)
loading = Lock()


def todays_mix(holdings):
    """Daily returns of the stocks held today, their parts of the money in stocks, why some are left out, and the stock that limits the days.

    The money in stocks left out counts as if it were spread over the others.
    """
    returns, left_out, limited_by = past_returns([h["symbol"] for h in holdings])
    values = pd.Series({h["symbol"]: h["value"] for h in holdings if h["symbol"] not in left_out}, dtype=float)
    if values.sum() < sum(h["value"] for h in holdings) * (1 - MOST_LEFT_OUT) or values.sum() <= 0:
        raise HTTPException(400, "Too much of your money is in stocks without enough past prices: " +
                            "; ".join(f"{s}, because {why}" for s, why in left_out.items()))
    return returns, (values / values.sum()).sort_values(ascending=False), left_out, limited_by


# ------------------------------------------------------------------ risk by holding
def contributions(returns, weights):
    """Each stock's part of the volatility of the mix. The parts add up to all of it (Euler's rule).

    A stock adds its weight times how it moves together with the whole mix, so one that moves against it takes risk away.
    """
    x, w = returns.to_numpy(), np.asarray(weights, float)
    cov = np.cov(x, rowvar=False, ddof=1).reshape(len(w), len(w)) * YEAR
    variance = float(w @ cov @ w)
    if variance <= 1e-12:
        raise HTTPException(400, "These stocks haven't moved, so there is no risk to split up")
    alone = np.sqrt(np.diag(cov))
    return {"volatility": variance ** 0.5, "separately": float(w @ alone), "parts": w * (cov @ w) / variance, "alone": alone}


def by_holding(holdings):
    returns, weights, left_out, _ = todays_mix(holdings)
    past = returns[weights.index].tail(YEAR)
    found = contributions(past, weights)
    rows = [{"symbol": s, "money": float(w), "risk": float(p), "volatility": float(v)}
            for s, w, p, v in zip(weights.index, weights, found["parts"], found["alone"])]
    return {"stocks": sorted(rows, key=lambda r: -r["risk"]), "volatility": found["volatility"], "separately": found["separately"],
            "from": past.index[0].strftime("%Y-%m-%d"), "to": past.index[-1].strftime("%Y-%m-%d"), "left_out": left_out}


# ------------------------------------------------------------------ factors
def load_momentum():
    """Daily returns of past winners minus past losers, from the same source as the other factors."""
    import requests
    with loading:
        hit = kept.get("momentum")
        if hit and time.time() - hit[0] < KEEP_SECONDS:
            return hit[1]
        try:
            reply = requests.get(SITE + MOMENTUM_FILE, timeout=30)
            reply.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(reply.content)) as packed:
                text = packed.read(packed.namelist()[0]).decode("latin-1")
            # The file has one column. A second one lets it be read like the others, which end with the safe rate
            lines = [f"{line},0" if line[:8].isdigit() else line for line in text.splitlines()]
            table = read_factors("\n".join(lines), ["Momentum"])[["Momentum"]]
            if len(table) < YEAR:
                raise ValueError("too few days")
        except Exception:
            if hit:
                return hit[1]
            raise ValueError("The factor data from Kenneth French's website at Dartmouth College isn't available right now. Try again later")
        kept["momentum"] = time.time(), table
        return table


def exposure(returns, weights, factors):
    """How strongly the mix and each stock follow each factor. The stocks' numbers times their weights add up to the mix's."""
    names = [n for n in factors.columns if n != "Safe"]
    days = returns.index.intersection(factors.index)[-FACTOR_YEARS * YEAR:]
    if len(days) < FEWEST_DAYS:
        raise HTTPException(400, "There are too few days with both prices and factor data")
    returns, factors = returns.loc[days], factors.loc[days]

    def row(daily):
        found, errors, explained = regress(daily - factors.Safe, factors[names])
        return {"explained": explained, "alpha": float(found[0] * YEAR), "alpha_clear": bool(abs(found[0]) > CLEAR_T * errors[0]),
                "factors": [{"name": n, "value": float(v), "low": float(v - CLEAR_T * e), "high": float(v + CLEAR_T * e), "clear": bool(abs(v) > CLEAR_T * e)}
                            for n, v, e in zip(names, found[1:], errors[1:])]}

    return {"mix": row(returns[weights.index] @ weights), "stocks": [{"symbol": s, "money": float(weights[s]), **row(returns[s])} for s in weights.index],
            "from": days[0].strftime("%Y-%m-%d"), "to": days[-1].strftime("%Y-%m-%d")}


def by_factor(holdings):
    returns, weights, left_out, limited_by = todays_mix(holdings)
    try:
        factors = load_factors("5")[[*COLUMNS["5"], "Safe"]].join(load_momentum(), how="inner")
    except ValueError as e:
        raise HTTPException(502, str(e))
    found = exposure(returns, weights, factors)
    return {**found, "left_out": left_out, "limited_by": limited_by if len(returns) < FACTOR_YEARS * YEAR else None}
