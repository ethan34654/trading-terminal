"""Portfolio X-ray: what the account really depends on, counting what its funds hold, and how its stocks move together.

A fund's biggest holdings and its sectors come from Yahoo, so Apple inside SPY counts as Apple. Yahoo doesn't say which
countries or currencies a fund depends on, so funds keep their own row there.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import numpy as np
import yfinance as yf
from fastapi import APIRouter
from pydantic import BaseModel, Field

from metrics import FUND, YEAR, daily_returns
from risk import FUNDS, UNKNOWN
from shared import add_script, num
from stock import FUNDS as FUND_KINDS, company, incomplete
from yahoo import RETRY_SECONDS

KEEP_SECONDS = 12 * 3600
LIMITS = {"company": 20, "sector": 40}    # percent of the whole account, until the user picks their own
MOST_SHOWN = 15                           # stocks in the correlation table, largest first
OTHER = "Smaller companies in your funds"
NO_COUNTRY, NO_CURRENCY = "Unknown country", "Unknown currency"
SECTORS = {"realestate": "Real Estate", "consumer_cyclical": "Consumer Cyclical", "basic_materials": "Basic Materials",
           "consumer_defensive": "Consumer Defensive", "technology": "Technology", "communication_services": "Communication Services",
           "financial_services": "Financial Services", "utilities": "Utilities", "industrials": "Industrials",
           "energy": "Energy", "healthcare": "Healthcare"}    # Yahoo's names inside funds -> its names for stocks
SAME_COMPANY = {"GOOG": "GOOGL", "BRK-A": "BRK-B", "FOX": "FOXA", "NWS": "NWSA", "UA": "UAA"}    # two share classes

kept = {}      # symbol -> (time, facts)
failed = {}    # symbol -> time, so an outage isn't hammered every 3 minutes


# ------------------------------------------------------------------ exposure
def fetch(symbol):
    info = company(symbol)
    if info is None or incomplete(info):
        raise ValueError("no company data")
    kind = info["quoteType"]
    facts = {"name": info.get("longName") or info.get("shortName") or symbol, "fund": kind in FUND_KINDS,
             "sector": info.get("sector"), "country": info.get("country"), "currency": info.get("financialCurrency"),
             "companies": [], "sectors": {}, "opened": True}
    if facts["fund"]:
        try:
            data = yf.Ticker(symbol).funds_data
            facts["companies"] = [{"symbol": str(s or "").upper(), "name": str(row["Name"]), "part": float(row["Holding Percent"])}
                                  for s, row in data.top_holdings.iterrows() if num(row["Holding Percent"])]
            in_stocks = num((data.asset_classes or {}).get("stockPosition"))
            in_stocks = 1 if in_stocks is None else min(max(in_stocks, 0), 1)    # sector parts are of the fund's stocks only
            facts["sectors"] = {SECTORS.get(s, s): part * in_stocks for s, part in (data.sector_weightings or {}).items() if num(part)}
        except Exception:
            facts["opened"] = False
    return facts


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


def exposure(holdings, facts):
    """The money behind each company, sector, country and currency. Each list adds up to the value of the holdings."""
    companies, sectors, countries, currencies = {}, {}, {}, {}

    def add(parts, name, value, source, title=None):
        row = parts.setdefault(name, {"name": name, "title": title, "value": 0, "from": {}})
        row["value"] += value
        row["from"][source] = row["from"].get(source, 0) + value

    for h in holdings:
        symbol, value, f = h["symbol"], h["value"], facts[h["symbol"]]
        if f is None or not f["fund"]:
            f = f or {"name": None, "sector": None, "country": None, "currency": None}
            add(companies, SAME_COMPANY.get(symbol, symbol), value, symbol, f["name"])
            add(sectors, f["sector"] or UNKNOWN, value, symbol)
            add(countries, f["country"] or NO_COUNTRY, value, symbol)
            add(currencies, f["currency"] or NO_CURRENCY, value, symbol)
            continue
        for parts in (countries, currencies):
            add(parts, FUNDS, value, symbol)
        for parts, inside, rest in (
            (companies, [(SAME_COMPANY.get(c["symbol"], c["symbol"]) or c["name"], c["part"], c["name"]) for c in f["companies"]], OTHER),
            (sectors, [(name, part, None) for name, part in f["sectors"].items()], FUNDS),
        ):
            scale = 1 / max(1, sum(part for _, part, _ in inside))    # rounding can take the parts just over 100%
            for name, part, title in inside:
                add(parts, name, value * part * scale, symbol, title)
            left = value * (1 - scale * sum(part for _, part, _ in inside))
            if left > value * 0.0005:
                add(parts, rest, left, symbol)

    return {name: sorted(parts.values(), key=lambda p: -p["value"]) for name, parts in
            (("companies", companies), ("sectors", sectors), ("countries", countries), ("currencies", currencies))}


def warnings(found, total, limits):
    """Companies and sectors that are a bigger part of the account than their limit, furthest over first."""
    over = []
    for kind, rows, skip in (("company", found["companies"], (OTHER,)), ("sector", found["sectors"], (FUNDS, UNKNOWN))):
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

    add_script(router, "xray.js")

    @router.get("/api/xray")
    def xray():
        account = portfolio()
        holdings, total = account["holdings"], account["total"]
        with closing(table(connect())) as con:
            limits = {**LIMITS, **dict(con.execute("SELECT kind, percent FROM xray_limits"))}
        symbols = [h["symbol"] for h in holdings]
        with ThreadPoolExecutor(4) as pool:
            facts = dict(zip(symbols, pool.map(facts_for, symbols)))
        found = exposure(holdings, facts)
        return {**found, "currency": account["currency"], "traded_in": sorted({h["currency"] for h in holdings}), "total": total, "cash": account["cash"], "limits": limits, "warnings": warnings(found, total, limits),
                "funds": [s for s in symbols if facts[s] and facts[s]["fund"]],
                "closed_funds": [s for s in symbols if facts[s] and not facts[s]["opened"]],
                "unknown": [s for s in symbols if facts[s] is None]}

    @router.post("/api/xray/limits")
    def set_limits(limits: Limits):
        with closing(table(connect())) as con:
            con.executemany("INSERT OR REPLACE INTO xray_limits VALUES (?, ?)", limits.model_dump().items())
        return limits

    @router.get("/api/correlation")
    def correlation():
        holdings = portfolio()["holdings"]
        return together(holdings) if holdings else {"symbols": [], "count": 0, "left_out": {}}

    return router
