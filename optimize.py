"""Suggested mix: how to split the money in stocks, by five methods under the same limits. It never places a trade.

The methods are in mixes.py. This file gathers what they need: a year of prices, each stock's sector and kind of investment,
and for Black-Litterman what each company is worth. How stocks move, and move together, is steadier over time than their
returns, so only two of the methods use an expected return, and those say so.

A mix always looks good on the prices it was chosen from. The fair check picks each mix from the year before, then
measures it on the past year, which it hasn't seen.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from typing import Literal

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import currencies
import portfolios
from backtest import START, worst_drop
from dcf import EQUITY_PREMIUM, treasury_yield
from frontier import expected
from funds import profile_of
from metrics import FUND, YEAR, beta, daily_returns, latest_price, volatility
from mixes import (CONFIDENCE, LEAST, METHODS, Group, Impossible, Rules, best_tradeoff, blend, covariance, covariance_and_pull, diversification,
                   highest_return, lowest_risk, market_returns, most_diversified, risk_of, risk_parity, risk_parts, steadiest, without_crumbs)
from shared import add_script, num
from stock import FUNDS, company, incomplete
from xray import SAME_COMPANY, SECTORS

MIN_STOCKS = 3
MOST, MOST_WITH_FEW = 0.25, 0.40    # of the money in stocks in one stock. With few stocks, 25% leaves no choice
FEW = 6                             # fewer stocks than this is few
KINDS = ("Stocks", "Bonds", "Commodities", "Crypto", "Cash", "Other")    # of investment. Funds are split into what they hold
WHOLE_FUND = {"commodit": "Commodities", "digital assets": "Crypto"}     # part of Yahoo's category -> kind, where Yahoo's list only says "Other"


class Limit(BaseModel):
    """In percent of the mix."""
    kind: Literal["stock", "sector", "type"]
    name: str = Field(min_length=1, max_length=40)
    least: float = Field(0, ge=0, le=100)
    most: float = Field(100, ge=0, le=100)


class View(BaseModel):
    """What you expect: symbol returns percent a year, or beats another stock by that much."""
    symbol: str
    beats: str | None = None
    percent: float = Field(ge=-90, le=200)
    confidence: Literal["low", "medium", "high"] = "medium"


class Ask(BaseModel):
    stocks: Literal["all", "owned"] = "all"
    most: float | None = Field(None, ge=1, le=100)       # percent of the mix in one stock. None is the usual limit
    least: float = Field(0, ge=0, le=30)                 # and at least this much in every stock
    sector: float | None = Field(None, ge=1, le=100)     # in any one sector
    cash: float | None = Field(None, ge=0, le=99)        # percent of the account to keep in cash. None leaves the cash alone
    risk: float | None = Field(None, ge=1, le=200)       # Mean-variance: the volatility you accept. None is that of your mix today
    returns: Literal["fair", "past"] = "fair"            # Mean-variance: the expected returns
    limits: list[Limit] = Field([], max_length=60)
    views: list[View] = Field([], max_length=20)


def limit(n):
    return MOST if n >= FEW else MOST_WITH_FEW


# ------------------------------------------------------------------ what the stocks are
def look_up(symbol, currency):
    """{name, sectors and kinds: how much of it is in each, worth: its market value, or a fund's assets, in that currency}. Empty parts if Yahoo doesn't say."""
    info = company(symbol)
    if info is None or incomplete(info):
        return {"name": symbol, "sectors": {}, "kinds": {}, "worth": None, "fund": False}
    fund = info["quoteType"] in FUNDS
    worth = num(info.get("totalAssets") if fund else info.get("marketCap"))
    if worth:
        unit = info.get("currency") or "USD"
        try:
            worth *= currencies.rate(currencies.SMALL_UNITS.get(unit, (unit, 1))[0], currency)
        except Exception:
            worth = None
    found = {"name": info.get("longName") or info.get("shortName") or symbol, "worth": worth or None, "fund": fund}
    if not fund:
        kind = "Crypto" if info["quoteType"] == "CRYPTOCURRENCY" else "Stocks" if info["quoteType"] == "EQUITY" else "Other"
        return {**found, "sectors": {info["sector"]: 1.0} if info.get("sector") else {}, "kinds": {kind: 1.0}}
    category = (info.get("category") or "").lower()
    whole = next((kind for word, kind in WHOLE_FUND.items() if word in category), None)
    if whole:
        return {**found, "sectors": {}, "kinds": {whole: 1.0}}
    profile = profile_of(symbol)
    kinds = {}
    for row in profile.get("assets", []):
        kind = row["name"] if row["name"] in KINDS else "Other"
        kinds[kind] = kinds.get(kind, 0) + max(row["part"], 0)
    size = max(sum(kinds.values()), 1)    # rounding can take the parts just over 100%
    kinds = {kind: part / size for kind, part in kinds.items()}
    # Yahoo's sector parts are of the fund's stocks only
    return {**found, "sectors": {row["name"]: row["part"] * kinds.get("Stocks", 0) for row in profile.get("sectors", [])}, "kinds": kinds}


def rules_for(ask, symbols, facts):
    """The limits of the page for these stocks, and the ones that don't fit any of them."""
    n = len(symbols)
    most = np.full(n, limit(n) if ask.most is None else ask.most / 100)
    least = np.minimum(np.full(n, ask.least / 100), most)
    own = {(x.kind, x.name) for x in ask.limits}
    groups, unused = [], []

    def parts(kind, name):
        return np.array([facts[s]["sectors" if kind == "sector" else "kinds"].get(name, 0.0) for s in symbols])

    for x in ask.limits:
        if x.least > x.most:
            raise HTTPException(400, f"The least for {x.name} is above its most")
        if x.kind == "stock":
            name = x.name.strip().upper()
            if name in symbols:
                least[symbols.index(name)], most[symbols.index(name)] = x.least / 100, x.most / 100
                continue
        elif parts(x.kind, x.name).any():
            groups.append(Group(x.name, parts(x.kind, x.name), x.least / 100, x.most / 100))
            continue
        if x.least > 0:
            raise HTTPException(400, f"You asked for at least {x.least:g}% in {x.name}, but none of the stocks to choose from has any")
        unused.append(x.name)
    if ask.sector is not None:
        for name in SECTORS.values():
            if ("sector", name) not in own and parts("sector", name).any():
                groups.append(Group(name, parts("sector", name), 0, ask.sector / 100))
    return Rules(least, most, groups), unused


def explain(rules, n):
    """Why no mix meets the limits, in words."""
    if rules.least.sum() > 1 + 1e-9:
        return f"The smallest parts you ask for add up to {rules.least.sum():.0%}, which is more than the whole mix. Lower them."
    if rules.most.sum() < 1 - 1e-9:
        return f"With these limits, {n} stocks can hold at most {rules.most.sum():.0%} of the money. Allow more in one stock, or add stocks to your watchlist."
    names = rules.in_the_way()
    if names:
        return f"No mix of these stocks meets all your limits. Loosen the one for {' or '.join(names)}."
    return "No mix of these stocks meets all your limits together. Loosen some of them, or add stocks from other sectors to your watchlist."


# ------------------------------------------------------------------ the mixes
def views_of(ask, symbols, safe):
    """Views as mixes.blend wants them, and the ones about stocks that aren't here."""
    usable, unused = [], []
    for v in ask.views:
        about, other = v.symbol.strip().upper(), v.beats.strip().upper() if v.beats else None
        if about == other:
            raise HTTPException(400, f"{about} can't beat itself. Pick two different stocks")
        if about not in symbols or other and other not in symbols:
            unused.append(about if about not in symbols else other)
            continue
        p = np.zeros(len(symbols))
        p[symbols.index(about)] = 1
        if other:
            p[symbols.index(other)] = -1
        # What one stock has over another has no safe rate in it
        usable.append((p, v.percent / 100 - (0 if other else safe), CONFIDENCE[v.confidence]))
    return usable, unused


def market_weights(symbols, facts, growth=None):
    """Each stock's part of what they are all worth together. growth: how much each rose since the day to go back to. None if nobody knows."""
    worth = np.array([facts[s]["worth"] or 0.0 for s in symbols])
    firms = [SAME_COMPANY.get(s, s) for s in symbols]
    worth = worth / np.array([firms.count(f) for f in firms])    # Yahoo gives both share classes the value of the whole company
    if growth is not None:
        worth = worth / growth
    return worth / worth.sum() if worth.sum() > 0 else None


def pick_all(cov, rules, means, risk, market, aversion, views):
    """{method: weights}. Without market weights there is no Black-Litterman."""
    calm = risk_of(lowest_risk(cov, rules), cov)

    def part(keep):
        return cov[np.ix_(keep, keep)]

    def returning(keep, rules):
        # Fewer stocks may not be able to stay within a risk that all of them could
        if len(keep) < len(cov) and calm < risk <= risk_of(lowest_risk(part(keep), rules), part(keep)):
            raise Impossible
        return highest_return(means[keep], part(keep), rules, risk)

    found = {
        "steady": without_crumbs(lambda keep, r: lowest_risk(part(keep), r), rules),
        "parity": risk_parity(cov, rules),    # every stock has a part here, however small
        "spread": without_crumbs(lambda keep, r: most_diversified(part(keep), r), rules),
        "return": without_crumbs(returning, rules),
    }
    if market is not None:
        blended = blend(market_returns(cov, market, aversion), cov, views)
        found["views"] = without_crumbs(lambda keep, r: best_tradeoff(blended[keep], part(keep), r, aversion), rules)
    return found


def spread_over(symbols, weights, facts, what):
    """{sector or kind: part of the mix}"""
    found = {}
    for s, w in zip(symbols, weights):
        for name, part in facts[s][what].items():
            found[name] = found.get(name, 0) + float(w * part)
    return found


def optimize(ask, account, watched):
    """account: app.py's portfolio. watched: symbols to consider as well."""
    held = {h["symbol"]: h for h in account["holdings"]}
    symbols = list(dict.fromkeys([*held, *watched]))
    if len(symbols) < MIN_STOCKS:
        return {"too_few": len(symbols), "min_stocks": MIN_STOCKS, "left_out": {}}
    returns, left_out = daily_returns(symbols)
    symbols = [s for s in symbols if s not in left_out]
    if len(symbols) < MIN_STOCKS:
        return {"too_few": len(symbols), "min_stocks": MIN_STOCKS, "left_out": left_out}

    n = len(symbols)
    with ThreadPoolExecutor(4) as pool:
        facts = dict(zip(symbols, pool.map(look_up, symbols, [portfolios.current().currency] * n)))
    rules, unused_limits = rules_for(ask, symbols, facts)
    if rules.possible() is None:
        raise HTTPException(400, explain(rules, n))
    safe, safe_day = treasury_yield()
    views, unused_views = views_of(ask, symbols, safe)

    past, before = returns.tail(YEAR), returns.iloc[-2 * YEAR:-YEAR]
    too_new = [s for s in symbols if before[s].isna().any()]
    seen = past[symbols].to_numpy()
    prices = {s: held[s]["price"] if s in held else latest_price(s) for s in symbols}
    values = np.array([held[s]["value"] if s in held else 0.0 for s in symbols])
    owned = float(values.sum())
    now = values / owned if owned else None
    # The money to split: what is in these stocks, and with a cash target also the free cash above it, or less if there is too little
    total, free = account["total"], account["free"]
    invested = owned if ask.cash is None else owned + free - total * ask.cash / 100
    if ask.cash is not None and invested <= 0:
        raise HTTPException(400, f"Keeping {ask.cash:g}% of your account in cash leaves nothing for these stocks")

    def inputs(window, growth=None):
        """What the methods work from in one year of prices."""
        cov, pull = covariance_and_pull(window[symbols].to_numpy())
        cov = cov * YEAR
        start = now if now is not None else np.full(n, 1 / n)
        aversion = EQUITY_PREMIUM / float(np.var(window[FUND], ddof=1) * YEAR)
        return {"cov": cov, "pull": pull, "means": expected(window, symbols, ask.returns, safe), "risk": ask.risk / 100 if ask.risk else risk_of(start, cov),
                "market": market_weights(symbols, facts, growth), "aversion": aversion}

    def picks(x, views):
        try:
            return pick_all(x["cov"], rules, x["means"], x["risk"], x["market"], x["aversion"], views)
        except (Impossible, RuntimeError):
            raise HTTPException(400, "The limits are so tight that no mix could be worked out. Loosen one of them.")

    def measure(weights):
        r = seen @ weights
        return {"volatility": volatility(r), "beta": beta(r, past[FUND]), "worst_drop": worst_drop([START, *(START * np.cumprod(1 + r))]), "made": float(np.prod(1 + r) - 1)}

    x = inputs(past)
    cov = x["cov"]
    chosen = picks(x, views)
    # The check has no views, because today's know what happened since. Company values go back to a year ago with the price
    earlier = picks(inputs(before, np.prod(1 + seen, axis=0)), []) if len(before) == YEAR and not too_new else {}

    def about(weights):
        return {**measure(weights), "diversification": diversification(weights, cov), "stocks": int((weights > 0).sum()),
                "sectors": spread_over(symbols, weights, facts, "sectors"), "kinds": spread_over(symbols, weights, facts, "kinds")}

    implied = blended = None
    if x["market"] is not None:
        implied = market_returns(cov, x["market"], x["aversion"])
        blended = blend(implied, cov, views)

    def mix(key, weights):
        name, aim, formula = METHODS[key]
        means = x["means"] if key == "return" else blended + safe if key == "views" else None
        parts = risk_parts(weights, cov)
        return {"key": key, "name": name, "aim": aim, "formula": formula, **about(weights), "expected": None if means is None else float(weights @ means),
                "expected_now": None if means is None or now is None else float(now @ means), "check": measure(earlier[key]) if key in earlier else None,
                "weights": weights.tolist(), "risk": parts.tolist(),
                "shares": [round(w * invested / prices[s]) - (held[s]["qty"] if s in held else 0) for s, w in zip(symbols, weights)] if invested else None}

    return {
        "from": past.index[0].strftime("%Y-%m-%d"), "to": past.index[-1].strftime("%Y-%m-%d"), "invested": invested, "owned": owned,
        "share": invested / total if total > 0 else 0, "cash": {"now": free / total if total > 0 else 0, "after": (free + owned - invested) / total if total > 0 else 0},
        "limit": float(limit(n) if ask.most is None else ask.most / 100), "least": LEAST, "left_out": left_out, "too_new": too_new,
        "stocks": [{"symbol": s, "name": facts[s]["name"], "current": None if now is None else float(now[i]), "volatility": volatility(past[s]), "owned": held[s]["qty"] if s in held else 0,
                    "price": prices[s]} for i, s in enumerate(symbols)],
        "current": None if now is None else about(now), "equal": about(np.full(n, 1 / n)), "mixes": [mix(key, w) for key, w in chosen.items()],
        "groups": [{"name": g.name, "least": g.least, "most": g.most} for g in rules.groups],
        "market": None if implied is None else [{"symbol": s, "weight": float(x["market"][i]), "implied": float(implied[i] + safe), "blended": float(blended[i] + safe), "known": facts[s]["worth"] is not None}
                                                for i, s in enumerate(symbols)],
        "no_sector": [s for s in symbols if not facts[s]["sectors"] and not set(facts[s]["kinds"]) & {"Bonds", "Commodities", "Crypto"}],
        "unused": sorted({*unused_limits, *unused_views}),
        # Everything else that went into the calculation, so that it can be shown and repeated
        "inputs": {"days": len(past), "check_from": before.index[0].strftime("%Y-%m-%d") if earlier else None, "check_to": before.index[-1].strftime("%Y-%m-%d") if earlier else None,
                   "pull": x["pull"], "safe": safe, "safe_day": safe_day, "premium": EQUITY_PREMIUM, "aversion": x["aversion"], "risk": x["risk"], "risk_is": "asked" if ask.risk else "yours" if owned else "equal",
                   "returns": ask.returns, "expected": x["means"].tolist(), "confidence": CONFIDENCE},
    }


def optimize_router(portfolio, connect):
    """portfolio and connect: app.py's, passed in because app.py imports this file."""
    router = APIRouter()

    add_script(router, "optimize.js")

    @router.post("/api/optimize")
    def suggest_mix(ask: Ask):
        watched = []
        if ask.stocks == "all":
            with closing(connect()) as con:
                watched = [s for (s,) in con.execute("SELECT symbol FROM watchlist ORDER BY id")]
        return optimize(ask, portfolio(), watched)

    return router
