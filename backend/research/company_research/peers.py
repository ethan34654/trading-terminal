"""One company's ratios next to its industry's and its competitors'.

The industry figure is a median, so half of the companies are above it and half below, and one extreme company can't move it.
It covers the largest companies on Yahoo's list for the industry, without the company itself. The competitors are the ones the
valuation calculators start with, unless you name your own. A company without a figure is left out of that figure only, and
every figure says how many companies it comes from.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from statistics import median, quantiles

from fastapi import HTTPException, Query

from backend.common.currencies import SMALL_UNITS
from backend.common.shared import clean, num
from backend.research.dcf import latest_price
from backend.research.valuation import MAX_PEERS, industry_peers, largest_others
from backend.trade.stock import company, company_groups

from .common import head, open_company

LARGEST = 30        # companies behind an industry figure. Each takes a request to Yahoo
FEWEST = 5          # with a figure, or there is no industry figure
WORKERS = 8
REFUSED = "Yahoo didn't give its figures"
SKIP = ("Market value",)    # says how big a company is, and not how good or expensive


def patiently(symbols):
    """{symbol: from read}. Yahoo sometimes refuses the first requests after the app starts, so those are asked for once more."""
    with ThreadPoolExecutor(WORKERS) as pool:
        found = dict(zip(symbols, pool.map(read, symbols)))
        if refused := [s for s, c in found.items() if c["problem"] == REFUSED]:
            time.sleep(1)
            found.update(zip(refused, pool.map(read, refused)))
    return found


def in_whole_units(price, info):
    """London's prices come in pence, and the ratios need pounds."""
    return price / SMALL_UNITS.get(info.get("currency"), (None, 1))[1]


def ratios(info, price):
    """[(group, fact), ...], the same facts as on the stock's own page."""
    return [(group["name"], f) for group in company_groups(info, price) for f in group["facts"] if f["name"] not in SKIP]


def read(symbol):
    """One other company, with its ratios or the problem that keeps it out."""
    info = company(symbol)
    if info is None:
        return {"symbol": symbol, "name": symbol, "problem": REFUSED}
    found = {"symbol": symbol, "name": info.get("longName") or info.get("shortName") or symbol}
    price = num(info.get("currentPrice")) or num(info.get("regularMarketPrice"))
    if info["quoteType"] != "EQUITY":
        return {**found, "problem": "not a single company"}
    if not price:
        return {**found, "problem": "Yahoo has no price for it"}
    return {**found, "problem": None, "industry": info.get("industry") or "",
            "cap": num(info.get("marketCap")) if info.get("currency") == "USD" else None,
            "values": {f["name"]: f["value"] for _, f in ratios(info, in_whole_units(price, info))}}


def summary(own, values, fewest):
    """The median of the others' values, the range of their middle half, and how many are below and above the company's own."""
    values = [v for v in values if v is not None]
    enough = len(values) >= fewest
    low, _, high = quantiles(values, n=4, method="inclusive") if enough and len(values) > 1 else (None, None, None)
    return {"median": median(values) if enough else None, "low": low, "high": high, "count": len(values),
            "below": None if own is None else sum(v < own for v in values), "above": None if own is None else sum(v > own for v in values)}


def benchmark(info):
    """(what kind of group, its name, its companies, how many others the industry has on Yahoo's list). The sector stands in for an industry with too few companies on Yahoo's list."""
    listed = largest_others(info) or largest_others(info)    # again, because no list at all is more often a refused request
    if len(listed) < FEWEST and (wider := largest_others(info, "sector")):
        return "sector", info.get("sector") or "", wider[:LARGEST], len(listed)
    return "industry", info.get("industry") or "", listed[:LARGEST], len(listed)


def measures(own, industry, competitors):
    """own: from ratios. industry and competitors: from read, only those without a problem."""
    found = []
    for group, f in own:
        name = f["name"]
        theirs = {c["symbol"]: c["values"].get(name) for c in competitors}
        found.append({"group": group, **f, "industry": summary(f["value"], [c["values"].get(name) for c in industry], FEWEST),
                      "competitors": summary(f["value"], theirs.values(), 2), "each": theirs})
    return found


def report(symbol: str, competitors: str | None = Query(None, max_length=120)):
    """competitors: your own tickers with commas between them. Without it, the app picks them."""
    symbol, info = open_company(symbol)
    for wait in (1, 3):
        if not info:
            time.sleep(wait)
            info = company(symbol)
    if not info:
        raise HTTPException(502, "Company data unavailable. Check the ticker, or try again shortly.")
    if info["quoteType"] != "EQUITY":
        raise HTTPException(400, f"{symbol} isn't a single company, so it has no industry to compare it with")
    chosen = None if competitors is None else [c for c in dict.fromkeys(clean(t) for t in competitors.replace(",", " ").split()) if c != symbol]
    if chosen is not None and not chosen:
        raise HTTPException(400, "Type at least one other ticker")
    if chosen and len(chosen) > MAX_PEERS:
        raise HTTPException(400, f"Pick at most {MAX_PEERS} competitors")
    price = in_whole_units(latest_price(symbol), info)
    kind, name, listed, in_industry = benchmark(info)
    rivals = chosen or industry_peers(info)
    read_all = patiently(list(dict.fromkeys([*listed, *rivals])))
    group = [read_all[s] for s in listed if not read_all[s]["problem"]]
    shown = [read_all[s] for s in rivals]
    return {**head(symbol, info, "Yahoo Finance", time.time()),
            "industry": {"kind": kind, "name": name, "own_industry": info.get("industry") or "", "listed": in_industry, "asked": len(listed), "answered": len(group), "fewest": FEWEST},
            "cap": num(info.get("marketCap")) if info.get("currency") == "USD" else None, "chosen": chosen is not None,
            "competitors": [{k: v for k, v in c.items() if k != "values"} for c in shown],
            "measures": measures(ratios(info, price), group, [c for c in shown if not c["problem"]])}
