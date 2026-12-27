"""Portfolio X-ray: what the account really depends on, counting what its funds hold, and how its stocks move together.

look_through.py works out the exposure. This file asks Yahoo about each holding, warns about too much in one place and
answers the page.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import numpy as np
import yfinance as yf
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.common.shared import add_script
from backend.common.yahoo import RETRY_SECONDS
from backend.portfolio import look_through
from backend.portfolio.risk.metrics import FUND, YEAR, daily_returns, today
from backend.research import funds
from backend.trade.stock import FUNDS as FUND_KINDS, company, incomplete
from backend.trails import risk as how, traced

KEEP_SECONDS = 12 * 3600
LIMITS = {"company": 20, "sector": 40}    # percent of the whole account, until the user picks their own
MOST_SHOWN = 15                           # stocks in the correlation table, largest first
kept = {}      # symbol -> (time, facts)
failed = {}    # symbol -> time, so an outage isn't hammered every 3 minutes


# ------------------------------------------------------------------ exposure
def fetch(symbol):
    info = company(symbol)
    empty = {"name": symbol, "fund": False, "sector": None, "country": None, "currency": None, "sectors": {}, "assets": {}, "fee": None, "bets": False, "opened": True}
    if info is None and kind_of(symbol) in FUND_KINDS:
        return {**empty, "fund": True, "opened": False}    # without this, a fund would pass for one large company
    if info is None or incomplete(info):
        raise ValueError("no company data")
    facts = {**empty, "name": info.get("longName") or info.get("shortName") or symbol, "fund": info["quoteType"] in FUND_KINDS,
             "sector": info.get("sector"), "country": info.get("country"), "currency": info.get("financialCurrency")}
    if facts["fund"]:
        profile = funds.profile_of(symbol)
        facts["assets"] = {a["name"]: a["part"] for a in profile.get("assets", [])}
        in_stocks = min(max(facts["assets"].get("Stocks", 0 if facts["assets"] else 1), 0), 1)    # sector parts are of the fund's stocks only
        facts["sectors"] = {s["name"]: s["part"] * in_stocks for s in profile.get("sectors", [])}
        facts.update(fee=funds.yearly_fee(info, profile), bets=funds.bets(info), opened=bool(profile))
    return facts


def kind_of(symbol):
    """What Yahoo's prices say a symbol is, such as ETF. They often still come when its company data doesn't."""
    ticker = yf.Ticker(symbol)
    ticker.history(period="5d")
    return ticker.history_metadata.get("instrumentType")


def facts_for(symbol):
    """What Yahoo says about a stock or fund, or None if it doesn't answer."""
    hit = kept.get(symbol)
    if hit and time.time() - hit[0] < (KEEP_SECONDS if hit[1]["opened"] else RETRY_SECONDS):
        return hit[1]
    if time.time() - failed.get(symbol, 0) < RETRY_SECONDS:
        return hit and hit[1]
    try:
        facts = fetch(symbol)
    except Exception:
        failed[symbol] = time.time()
        return hit and hit[1]
    kept[symbol] = (time.time(), facts)
    return facts


def warnings(found, total, limits):
    """Companies and sectors that are a bigger part of the account than their limit, furthest over first."""
    over = []
    for kind, rows, skip in (("company", found["companies"], look_through.NOT_COMPANIES), ("sector", found["sectors"], look_through.NOT_SECTORS)):
        for row in rows:
            weight = row["value"] / total if total > 0 else 0
            if row["name"] not in skip and weight * 100 > limits[kind]:
                over.append({"kind": kind, "name": row["name"], "weight": weight, "limit": limits[kind],
                             "over": row["value"] - total * limits[kind] / 100, "from": list(row["from"])})
    return sorted(over, key=lambda w: w["limit"] / 100 - w["weight"])


# ------------------------------------------------------------------ moving together
def together(holdings):
    """How the stocks held today moved relative to each other over the past year."""
    value = {h["symbol"]: h["value"] for h in holdings}
    returns, left_out = daily_returns(list(value))
    past = returns.tail(YEAR)
    symbols = sorted((s for s in value if s not in left_out and past[s].std() > 1e-9), key=lambda s: -value[s])
    result = {"symbols": symbols[:MOST_SHOWN], "count": len(symbols), "left_out": left_out,
              "from": past.index[0].strftime("%Y-%m-%d"), "to": past.index[-1].strftime("%Y-%m-%d")}
    if len(symbols) < 2:
        return result
    x = past[symbols].to_numpy()
    weights = np.array([value[s] for s in symbols]) / sum(value[s] for s in symbols)
    corr = np.corrcoef(x, rowvar=False)
    pairs = [{"a": symbols[i], "b": symbols[j], "value": float(corr[i, j])} for i in range(len(symbols)) for j in range(i)]
    mix = x @ weights
    # The diversification ratio squared (Choueifaty): with equal amounts of n unrelated, equally jumpy stocks it is n
    separate = (weights @ x.std(axis=0, ddof=1) / mix.std(ddof=1)) ** 2
    others = (corr.sum(axis=1) - 1) / (len(symbols) - 1)    # each stock's average with the rest
    return {**result, "with_others": others[:MOST_SHOWN].tolist(), "matrix": corr[:MOST_SHOWN, :MOST_SHOWN].tolist(), "separate": float(separate),
            "average": float(np.mean([p["value"] for p in pairs])),
            "closest": sorted(pairs, key=lambda p: -p["value"])[:3],
            "market": float(np.corrcoef(mix, past[FUND])[0, 1] ** 2)}


# ------------------------------------------------------------------ web
class Limits(BaseModel):
    company: float = Field(ge=1, le=100)
    sector: float = Field(ge=1, le=100)


def xray_router(portfolio, connect):
    """portfolio and connect: app.py's, passed in because app.py imports this file."""
    router = APIRouter()

    def table(con):
        con.execute("CREATE TABLE IF NOT EXISTS xray_limits (kind TEXT PRIMARY KEY, percent REAL)")
        return con

    add_script(router, "portfolio/xray.js")

    def opened():
        """The account, what Yahoo says about each holding, what is in each fund, and look_through's answer."""
        account = portfolio()
        holdings = account["holdings"]
        symbols = [h["symbol"] for h in holdings]
        with ThreadPoolExecutor(4) as pool:
            facts = dict(zip(symbols, pool.map(facts_for, symbols)))
        founds = look_through.open_all([s for s in symbols if facts[s] and facts[s]["fund"] and not facts[s]["bets"]])
        return account, facts, founds, look_through.look(holdings, facts, founds, look_through.reference(founds.values()))

    @router.get("/api/xray")
    @traced(how.xray)
    def xray():
        account, facts, founds, found = opened()
        holdings, total = account["holdings"], account["total"]
        with closing(table(connect())) as con:
            limits = {**LIMITS, **dict(con.execute("SELECT kind, percent FROM xray_limits"))}
        rows = look_through.fund_rows(holdings, facts, founds)
        kinds = [r for r in found["companies"] if r["name"] in look_through.NOT_COMPANIES]
        named = [r for r in found["companies"] if r["name"] not in look_through.NOT_COMPANIES]
        rest = named[look_through.SHOWN:]
        return {"companies": named[:look_through.SHOWN], "smaller": {"count": len(rest), "value": sum(r["value"] for r in rest), "direct": sum(r["direct"] for r in rest)},
                "not_companies": kinds, "sectors": found["sectors"], "countries": found["countries"], "gray": [*look_through.NOT_SECTORS, look_through.NO_COUNTRY],
                "summary": look_through.summary(found, holdings, facts), "hidden": look_through.hidden(found, facts), "fund_rows": rows, "fees": look_through.fees(rows),
                "currency": account["currency"], "total": total, "cash": account["cash"] - account["bond_value"] - account["currency_value"], "bonds": account["bond_value"], "other_currencies": account["currency_value"], "limits": limits, "warnings": warnings(found, total, limits),
                "funds": [r["symbol"] for r in rows], "closed_funds": [r["symbol"] for r in rows if r["answered"] and not r["bets"] and not r["known"]],
                "unknown": [h["symbol"] for h in holdings if facts[h["symbol"]] is None or not facts[h["symbol"]]["opened"]], "methods": look_through.METHODS}

    @router.get("/api/xray/overlap")
    def fund_overlaps():
        """How much each pair of your funds has in common."""
        account, facts, founds, _ = opened()
        return look_through.overlaps(look_through.fund_rows(account["holdings"], facts, founds), founds, facts)

    @router.get("/api/xray/moves")
    def fund_moves(period: str = "quarter"):
        """Which companies inside your funds moved them."""
        if period not in look_through.PERIODS:
            raise HTTPException(400, "Pick a period from the list")
        account, facts, founds, found = opened()
        rows = look_through.fund_rows(account["holdings"], facts, founds)
        if not rows:
            return {"moves": None}
        returns, first, last = look_through.returns_since(look_through.to_price(found, rows), today() - look_through.PERIODS[period], account["currency"])
        return {"moves": look_through.moves(found, rows, returns), "from": first, "to": last, "currency": account["currency"]}

    @router.post("/api/xray/limits")
    def set_limits(limits: Limits):
        with closing(table(connect())) as con:
            con.executemany("INSERT OR REPLACE INTO xray_limits VALUES (?, ?)", limits.model_dump().items())
        return limits

    @router.get("/api/correlation")
    @traced(how.correlation)
    def correlation():
        holdings = portfolio()["holdings"]
        return together(holdings) if holdings else {"symbols": [], "count": 0, "left_out": {}}

    return router
