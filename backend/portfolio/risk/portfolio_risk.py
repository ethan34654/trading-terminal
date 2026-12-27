"""What drives the risk of today's holdings: how much each one adds, which market-wide factors they follow, and how they react
to interest rates, oil, the dollar and credit.

Both use today's mix on past prices. They describe the holdings, not what the account did.
"""
import io
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.common.shared import method
from backend.forecast.forecast_models.factors import CLEAR_T, COLUMNS, KEEP_SECONDS, SITE, load_factors, read_factors, regress
from backend.portfolio.montecarlo import load, past_returns
from backend.portfolio.risk.metrics import FUND, MOST_LEFT_OUT, YEAR
from backend.portfolio.risk.risk import UNKNOWN, sector_of
from backend.portfolio.risk.risk_positions import add_returns, described, others, shares, underlying

MOMENTUM_FILE = "F-F_Momentum_Factor_daily_CSV.zip"
FACTOR_YEARS = 3
FEWEST_DAYS = 120           # with factor data, before the exposures say anything
TAIL_YEARS = 3
TAIL = 0.05                 # the part of days that count as the worst ones
WEEKS = 156
FEWEST_WEEKS = 52
YAHOO, FRENCH = "Yahoo Finance", "Kenneth French's data library, Dartmouth College"

# What the economy does: (key, name, Yahoo tickers, the move that is asked about, how to say it). A yield moves in points and the others in percent.
# With two tickers it is the first one's return minus the second one's
ECONOMY = [
    ("rates", "Interest rates", ("^TNX",), 0.25, "The 10-year US Treasury yield rises by 0.25 points"),
    ("oil", "Oil", ("CL=F",), 0.10, "Oil gets 10% more expensive"),
    ("dollar", "US dollar", ("DX-Y.NYB",), 0.02, "The US dollar gains 2% against other large currencies"),
    ("credit", "Credit fear", ("HYG", "IEF"), -0.02, "Bonds of risky companies fall 2% behind government bonds"),
]

kept = {}                   # "momentum" -> (time, table)
loading = Lock()


def todays_mix(holdings, total=None):
    """Daily returns of the stocks held today, their parts of the money in stocks, why some are left out, and the stock that limits the days.

    The money in stocks left out counts as if it were spread over the others. With other positions from risk_positions.py in holdings, the
    parts are of the whole account instead, whose value is total. Those of short positions are below zero.
    """
    stocks, more = shares(holdings), others(holdings)
    returns, missing, limited_by = past_returns(list(dict.fromkeys([*(h["symbol"] for h in stocks), *underlying(more)])))
    left_out = {h["symbol"]: missing[h["symbol"]] for h in stocks if h["symbol"] in missing}
    values = pd.Series({h["symbol"]: h["value"] for h in stocks if h["symbol"] not in left_out}, dtype=float)
    invested = sum(h["value"] for h in stocks)
    if values.sum() < invested * (1 - MOST_LEFT_OUT) or values.sum() <= 0 and (invested > 0 or not more):
        raise HTTPException(400, "Too much of your money is in stocks without enough past prices: " +
                            "; ".join(f"{s}, because {why}" for s, why in left_out.items()))
    if not more:
        return returns, (values / values.sum()).sort_values(ascending=False), left_out, limited_by
    if total is None or total <= 0:
        raise HTTPException(400, "Your account has no money left, so its risk can't be measured")
    values *= invested / values.sum() if invested > 0 else 1
    weights = pd.concat([values, pd.Series({h["symbol"]: h["value"] for h in more}, dtype=float)]) / total
    returns = add_returns(returns, more, missing, FUND)
    returns.attrs["missing"] = missing    # also stocks that are only behind a short position or an option
    return returns, weights.sort_values(key=abs, ascending=False), left_out, limited_by


def about_others(holdings, returns, full=False):
    return described(holdings, returns.attrs.get("missing"), full)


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
    return {"volatility": variance ** 0.5, "separately": float(np.abs(w) @ alone), "parts": w * (cov @ w) / variance, "alone": alone}


def worst_days(returns, weights, part=TAIL):
    """The average loss of the mix on its worst days, and each stock's part of it. The parts add up to 1.

    None if the mix gained on them, because then there is no loss to split.
    """
    x, w = returns.to_numpy(), np.asarray(weights, float)
    mix = x @ w
    count = max(int(np.ceil(len(mix) * part - 1e-9)), 1)
    worst = np.argsort(mix, kind="stable")[:count]
    lost = -mix[worst].mean()
    return {"days": count, "loss": float(lost), "parts": -(x[worst] * w).mean(axis=0) / lost} if lost > 1e-9 else None


def sold(returns, weights):
    """For each stock: the volatility of the mix after selling all of it and keeping the money as cash."""
    x, w = returns.to_numpy(), np.asarray(weights, float)
    mix = x @ w
    return np.array([np.std(mix - x[:, i] * w[i], ddof=1) for i in range(len(w))]) * YEAR ** 0.5


def by_holding(holdings, total=None):
    """total: the value of the account, which is only needed with other positions than shares."""
    returns, weights, left_out, _ = todays_mix(holdings, total)
    about, kinds = about_others(holdings, returns), {h["symbol"]: h["kind"] for h in others(holdings)}
    whole = "your account" if about else "the mix"
    returns = returns[weights.index]
    past, longer = returns.tail(YEAR), returns.tail(TAIL_YEARS * YEAR)
    found, worst, without = contributions(past, weights), worst_days(longer, weights), sold(past, weights)
    with ThreadPoolExecutor(4) as pool:
        sectors = dict(zip(weights.index, pool.map(lambda s: kinds.get(s) or sector_of(s), weights.index)))
    rows = [{"symbol": s, "sector": sectors[s] or UNKNOWN, "money": float(w), "risk": float(p), "volatility": float(v),
             "worst_days": None if worst is None else float(worst["parts"][i]), "without": float(without[i])}
            for i, (s, w, p, v) in enumerate(zip(weights.index, weights, found["parts"], found["alone"]))]
    by_sector = {}
    for row in rows:
        part = by_sector.setdefault(row["sector"], {"name": row["sector"], "money": 0, "risk": 0, "symbols": []})
        part["money"] += row["money"]
        part["risk"] += row["risk"]
        part["symbols"].append(row["symbol"])
    last = past.index[-1].strftime("%Y-%m-%d")
    return {"others": about, "stocks": sorted(rows, key=lambda r: -r["risk"]), "sectors": sorted(by_sector.values(), key=lambda r: -r["risk"]),
            "volatility": found["volatility"], "separately": found["separately"],
            "no_sector": [s for s in weights.index if sectors[s] is None], "worst": worst and {"days": worst["days"], "loss": worst["loss"], "from": longer.index[0].strftime("%Y-%m-%d")},
            "from": past.index[0].strftime("%Y-%m-%d"), "to": last, "left_out": left_out,
            "method": method("Risk contribution", "Part of the risk = weight × covariance with the mix ÷ variance of the mix. "
                             "Part of the worst days = weight × the stock's average return on those days ÷ the mix's average return on them.", [
                ("Weights", "Today's value of each position ÷ account value" if about else "Today's value of each holding ÷ all holdings", "text", "calculated", "Your trades and the latest prices", None),
                ("Daily returns", len(past), "number", "market price", f"{YAHOO}, closes adjusted for splits and dividends", last),
                ("Days for the worst days", len(longer), "number", "market price", YAHOO, last),
                ("Part of days that count as the worst", TAIL, "percent", "calculated", "Fixed in the app", None),
                ("Trading days in a year", YEAR, "number", "calculated", "Fixed in the app", None),
                (f"Volatility of {whole}", found["volatility"], "percent", "calculated", "From the returns above", last),
            ], ["Both kinds of parts add up to 100%."])}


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
        above = daily - factors.Safe
        found, errors, explained = regress(above, factors[names])
        variance = float(np.var(above, ddof=1))
        # A factor's part of the risk is its exposure times how it moved with the whole. The parts add up to what is explained
        risk = {n: float(v * np.cov(factors[n], above)[0, 1] / variance) if variance > 0 else 0.0 for n, v in zip(names, found[1:])}
        return {"explained": explained, "alpha": float(found[0] * YEAR), "alpha_clear": bool(abs(found[0]) > CLEAR_T * errors[0]),
                "factors": [{"name": n, "value": float(v), "low": float(v - CLEAR_T * e), "high": float(v + CLEAR_T * e), "clear": bool(abs(v) > CLEAR_T * e),
                             "risk": risk[n], "earned": float(v * factors[n].mean() * YEAR)}
                            for n, v, e in zip(names, found[1:], errors[1:])]}

    return {"mix": row(returns[weights.index] @ weights), "stocks": [{"symbol": s, "money": float(weights[s]), **row(returns[s])} for s in weights.index],
            "from": days[0].strftime("%Y-%m-%d"), "to": days[-1].strftime("%Y-%m-%d")}


def weekly(growth, difference=False):
    """Changes over whole weeks. difference: in points, for a yield."""
    ends = growth.resample("W-FRI").last()
    return ends.diff() if difference else ends.pct_change(fill_method=None)


def reactions(mix, market, series):
    """How the mix moved when something in the economy did, beyond what the stock market as a whole did that week.

    mix and market: daily returns. series: key -> prices of its tickers. Weeks are used, because these markets close at other hours.
    """
    own, all_stocks = weekly((1 + mix).cumprod()), weekly((1 + market).cumprod())
    found = []
    for key, name, tickers, move, what in ECONOMY:
        prices = series.get(key)
        if not prices or any(p is None for p in prices):
            continue
        on_days = [p.reindex(mix.index, method="ffill") for p in prices]
        changes = [weekly(p, key == "rates") for p in on_days]
        moved = changes[0] if len(changes) == 1 else changes[0] - changes[1]
        table = pd.DataFrame({"mix": own, "market": all_stocks, "moved": moved}).dropna()
        table = table[table.index <= mix.index[-1] + pd.offsets.BDay(1) - pd.Timedelta(days=1)].tail(WEEKS)    # without an unfinished week
        if len(table) < FEWEST_WEEKS or table.moved.std() < 1e-9:
            continue
        values, errors, _ = regress(table.mix, table[["market", "moved"]])
        effect, wide = float(values[2] * move), float(CLEAR_T * errors[2] * abs(move))
        found.append({"key": key, "name": name, "tickers": list(tickers), "what": what, "effect": effect, "low": effect - wide, "high": effect + wide,
                      "clear": abs(effect) > wide, "weeks": len(table)})
    return found


def economy_prices():
    tickers = list(dict.fromkeys(t for _, _, some, _, _ in ECONOMY for t in some))
    with ThreadPoolExecutor(4) as pool:
        loaded = dict(zip(tickers, pool.map(load, tickers)))
    return {key: [loaded[t] for t in some] for key, _, some, _, _ in ECONOMY}


def by_factor(holdings, total=None):
    returns, weights, left_out, limited_by = todays_mix(holdings, total)
    try:
        factors = load_factors("5")[[*COLUMNS["5"], "Safe"]].join(load_momentum(), how="inner")
    except ValueError as e:
        raise HTTPException(502, str(e))
    found = exposure(returns, weights, factors)
    last = returns.index[-1].strftime("%Y-%m-%d")
    return {**found, "others": about_others(holdings, returns), "economy": reactions(returns[weights.index] @ weights, returns[FUND], economy_prices()), "economy_to": last,
            "left_out": left_out, "limited_by": limited_by if len(returns) < FACTOR_YEARS * YEAR else None,
            "method": method("Factor exposure", "Return above the safe rate = constant + sum of (exposure × factor return) + the rest. Least squares on daily returns. "
                             "A factor's part of the risk = exposure × covariance of the factor with your stocks ÷ variance of your stocks.", [
                ("Daily returns of your stocks", "Today's weights on every past day", "text", "market price", f"{YAHOO}, adjusted for splits and dividends", found["to"]),
                ("Factor returns and safe rate", "Market, size, value, quality, investment, momentum", "text", "published data", FRENCH, found["to"]),
                ("Rates, oil, dollar, credit", ", ".join(t for _, _, some, _, _ in ECONOMY for t in some), "text", "market price", YAHOO, last),
                ("Needed to count as clear", CLEAR_T, "number", "calculated", "Standard errors away from 0, Newey-West with 5 lags", None),
                ("Moves explained", found["mix"]["explained"], "percent", "calculated", "R² of the fit", found["to"]),
            ], ["The reactions to the economy are a separate fit on weekly returns, each one next to the S&P 500 (SPY)."])}
