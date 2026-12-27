"""Four more ways to value a stock, next to the DCF in dcf.py: dividend discount, residual income, comparable companies and reverse DCF.

Every starting number comes from the company's own figures, and the user can replace any of them. A model that doesn't
suit a company says why instead of giving a number.
"""
import re
import time
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from typing import Literal

import yfinance as yf
from fastapi import APIRouter, HTTPException, Query

from backend.common.shared import TICKER, add_script, clean, num
from backend.news.upcoming import fetch_dividends, payments_a_year, remember, split_one_offs
from backend.research import dcf
from backend.research.dcf import EQUITY_PREMIUM, LOWEST_DISCOUNT, clamp, latest_price, rnd, treasury_yield
from backend.trade.stock import company, company_groups
from backend.trails import company as how, traced

GROWTH_YEARS = 5         # of the dividend's first growth rate
TERMINAL = 0.025         # the same start as the DCF
EDGE_YEARS = 10          # until a company's return on equity has faded to what investors ask for
STEPS = (-0.01, -0.005, 0, 0.005, 0.01)     # around the discount rate in the tables
WIDE_STEPS = (-0.04, -0.02, 0, 0.02, 0.04)  # around growth or return on equity
AUTO_PEERS = 6
MAX_PEERS = 8
MIN_PEERS = 2            # with a usable multiple, or that multiple isn't used
MOST_APART = 10          # times the lowest multiple of the companies the app picked. Beyond that they have too little in common
PEER_SECONDS = 24 * 3600
LOWEST_GROWTH, HIGHEST_GROWTH = -0.50, 1.00     # searched by the reverse DCF
MULTIPLES = ("P/E", "Forward P/E", "EV/EBITDA", "Price to sales", "Price to book")

LENDS = "Much of its debt pays for loans to its customers, so this multiple doesn't mean much"

router = APIRouter()
peer_cache = {}    # industry or sector -> (time, [(symbol, name), ...])


class NoValue(Exception):
    """The model doesn't suit this company, or a number it needs is missing."""


def load(symbol):
    info = company(symbol)
    if info is None:
        raise HTTPException(502, "Company data unavailable. Check the ticker, or try again shortly.")
    if info["quoteType"] != "EQUITY":
        raise HTTPException(400, f"{symbol} isn't a single company, so these methods don't fit")
    if info.get("currency") != "USD" or (info.get("financialCurrency") or "USD") != "USD":
        raise HTTPException(400, "Only companies that trade and report in USD are supported for now")
    return {"symbol": symbol, "name": info.get("longName") or symbol, "info": info, "price": latest_price(symbol)}


def equity_cost(info, discount, warnings):
    """What shareholders could ask for a year: the 10-year Treasury yield plus beta times the extra return of stocks."""
    if discount is not None:
        return discount
    risk_free, day = treasury_yield()
    beta = num(info.get("beta"))
    if day is None:
        warnings.append(f"Today's Treasury yield is unavailable, so the automatic discount rate uses {risk_free:.2%} instead.")
    if beta is None:
        beta = 1.0
        warnings.append("Yahoo has no beta for this stock, so the discount rate assumes 1.0.")
    rate = risk_free + beta * EQUITY_PREMIUM
    if rate < LOWEST_DISCOUNT:
        warnings.append(f"The stock's low beta would give a discount rate of {rate:.1%}. The automatic rate is never below {LOWEST_DISCOUNT:.0%}, because the value grows without limit as it nears the growth rate.")
    return max(rate, LOWEST_DISCOUNT)


def grid(rows, columns, value):
    def cell(r, c):
        try:
            return value(r, c)
        except NoValue:
            return None
    return {"rows": rows, "columns": columns, "cells": [[cell(r, c) for c in columns] for r in rows]}


def around(middle, steps):
    return [round(middle + s, 10) for s in steps]


# ------------------------------------------------------------------ dividend discount
def dividend_value(dividend, growth, terminal, discount):
    """Dividends at one growth rate for 5 years and at another forever, in today's money. Also gives the part after year 5.

    dividend: that of the first year. Yahoo's is already an estimate for the next 12 months, so it grows from the second year on.
    """
    if discount <= terminal:
        raise NoValue("The discount rate must be higher than the growth after year 5.")
    total = 0
    for year in range(1, GROWTH_YEARS + 1):
        dividend *= 1 if year == 1 else 1 + growth
        total += dividend / (1 + discount) ** year
    later = dividend * (1 + terminal) / (discount - terminal) / (1 + discount) ** GROWTH_YEARS
    return total + later, later


def dividend_growth(paid):
    """Yearly growth of regular dividends over the past 3 years, or None if they don't go back that far."""
    regular, _ = split_one_offs(paid)
    if len(regular) < 2:
        return None
    a_year = payments_a_year(regular)
    amounts = [a for _, a in regular]
    if len(amounts) < 4 * a_year:
        return None
    return (sum(amounts[-a_year:]) / sum(amounts[-4 * a_year:-3 * a_year])) ** (1 / 3) - 1


def dividend_discount(data, growth=None, terminal=None, discount=None):
    info, warnings = data["info"], []
    dividend = num(info.get("dividendRate"))
    if not dividend:
        if num(info.get("trailingAnnualDividendRate")):
            raise NoValue("Yahoo has no current dividend for it, so there is nothing to project.")
        raise NoValue("It pays no dividend, so this method can't value it.")
    past = None
    if growth is None:
        history = remember(("dividends", data["symbol"], ()), lambda: fetch_dividends(data["symbol"]))[0]
        past = dividend_growth(history["paid"]) if history else None
        if past is None:
            growth = TERMINAL
            warnings.append(f"There aren't 4 years of dividends to measure growth from, so it starts at {TERMINAL:.1%}.")
        else:
            growth = clamp(rnd(past, 0.005), -0.05, 0.12)
            if abs(growth - past) > 0.005:
                warnings.append(f"The dividend changed by {past:+.1%} a year over the past 3 years. The automatic number stays between -5% and 12%, because faster changes rarely last.")
    terminal = TERMINAL if terminal is None else terminal
    discount = equity_cost(info, discount, warnings)
    value, later = dividend_value(dividend, growth, terminal, discount)
    payout = num(info.get("payoutRatio"))
    if payout and payout > 1:
        warnings.append(f"It pays out {payout:.0%} of its profit, which can't go on forever. The dividend may be cut.")
    elif payout and payout < 0.3:
        warnings.append(f"It pays out only {payout:.0%} of its profit. This method ignores the rest, so it probably undervalues the company.")
    if discount - terminal < 0.03:
        warnings.append("The discount rate is close to the growth after year 5, so small changes move the value a lot.")
    return {
        "value": value, "inputs": {"growth": growth, "terminal": terminal, "discount": discount}, "warnings": warnings,
        "facts": {"dividend": dividend, "past_growth": past, "payout": payout, "later_share": later / value},
        "grid": grid(around(discount, STEPS), around(growth, WIDE_STEPS), lambda r, c: dividend_value(dividend, c, terminal, r)[0]),
    }


# ------------------------------------------------------------------ residual income
def residual_value(book, roe, growth, years, discount):
    """Book value plus the profit above what shareholders ask for. The gap closes in a straight line over the years."""
    if discount <= 0:
        raise NoValue("The discount rate must be above zero.")
    value = start = book
    rows = []
    for year in range(1, years + 1):
        rate = discount + (roe - discount) * (1 - (year - 1) / years)
        extra = (rate - discount) * book
        value += extra / (1 + discount) ** year
        rows.append({"year": year, "roe": rate, "book": book, "extra": extra})
        book *= 1 + growth
    return value, value - start, rows


def per_share(yahoos, total, info):
    """Yahoo's figure per share, or the company's total over today's shares if the two are far apart.

    Yahoo can give the one of another share class: a class A share of Berkshire is worth 1,500 class B shares.
    """
    cap, quoted = num(info.get("marketCap")), num(info.get("currentPrice"))
    if not cap or not quoted or not total:
        return yahoos
    own = total / (cap / quoted)
    # A different sign is newer news, not another share class. Classes and foreign shares differ by 2 times or more
    return own if not yahoos or (yahoos * own > 0 and not 1 / 1.8 < yahoos / own < 1.8) else yahoos


def residual_income(data, roe=None, book_growth=None, years=None, discount=None):
    info, warnings = data["info"], []
    try:
        reported = dcf.statements(data["symbol"])["years"]
    except HTTPException:
        reported = []
    equity = reported[-1]["equity"] if reported else None
    book = per_share(num(info.get("bookValue")), equity and equity * dcf.MM, info)
    eps = per_share(num(info.get("trailingEps")), num(info.get("netIncomeToCommon")), info)
    if book is None:
        raise NoValue("Yahoo has no book value for it.")
    if book <= 0:
        raise NoValue("It owes more than it owns, so there is no book value to start from.")
    if roe is None:
        if eps is None:
            raise NoValue("Yahoo has no profit per share for it.")
        roe = eps / book
    if book_growth is None:
        payout = num(info.get("payoutRatio")) or 0
        book_growth = clamp(rnd(roe * (1 - payout), 0.005), 0.0, 0.08)
    years = EDGE_YEARS if years is None else years
    discount = equity_cost(info, discount, warnings)
    value, extra, rows = residual_value(book, roe, book_growth, years, discount)
    if roe > 0.4:
        warnings.append(f"A return on equity of {roe:.0%} usually means book value is small, often after share buybacks or because its brands and software aren't counted. This method fits such companies poorly.")
    elif roe < 0:
        warnings.append("It made a loss, and this assumes the loss shrinks until its return is what shareholders ask for.")
    if value <= 0:
        warnings.append("The value is zero or less, so this model doesn't suit the company's current results.")
    return {
        "value": value, "inputs": {"roe": roe, "book_growth": book_growth, "years": years, "discount": discount}, "warnings": warnings,
        "facts": {"book": book, "eps": eps, "extra": extra}, "rows": rows,
        "grid": grid(around(discount, STEPS), around(roe, WIDE_STEPS), lambda r, c: residual_value(book, c, book_growth, years, r)[0]),
    }


# ------------------------------------------------------------------ comparable companies
def largest_others(info, group="industry"):
    """Up to 50 of the largest other companies in Yahoo's industry or sector, one share class each, largest first."""
    key = info.get(f"{group}Key")
    if not key:
        return []
    hit = peer_cache.get(key)
    if not hit or time.time() - hit[0] > PEER_SECONDS:
        try:
            top = (yf.Industry if group == "industry" else yf.Sector)(key).top_companies
            hit = time.time(), [(str(s), str(n)) for s, n in top["name"].items()]
        except Exception:
            return []
        peer_cache[key] = hit
    seen, found = {info.get("longName"), info.get("shortName")}, []
    for symbol, name in hit[1]:
        if name not in seen and symbol != info.get("symbol") and TICKER.fullmatch(symbol):
            seen.add(name)
            found.append(symbol)
    return found


def industry_peers(info):
    """The companies the app picks as similar: the largest others in the same industry."""
    return largest_others(info)[:AUTO_PEERS]


def multiples(info, price):
    """{name: (value or None, why it is missing)}, worked out the same way as in the stock details."""
    facts = {f["name"]: f for group in company_groups(info, price) for f in group["facts"]}
    return {name: (facts[name]["value"], facts[name]["missing"]) for name in MULTIPLES}


def peer_row(symbol):
    info = company(symbol)
    if info is None:
        return {"symbol": symbol, "problem": "Yahoo didn't give its figures"}
    if info["quoteType"] != "EQUITY":
        return {"symbol": symbol, "problem": "Not a single company"}
    price = num(info.get("currentPrice")) or num(info.get("regularMarketPrice"))
    if not price or info.get("currency") != "USD" or (info.get("financialCurrency") or "USD") != "USD":
        return {"symbol": symbol, "problem": "Doesn't both trade and report in US dollars"}
    return {"symbol": symbol, "name": info.get("longName") or symbol, "cap": num(info.get("marketCap")),
            "multiples": {name: value for name, (value, _) in multiples(info, price).items()}}


def comparable(data, peers=None, premium=None, use=None):
    info, price, warnings = data["info"], data["price"], []
    automatic = peers is None
    peers = industry_peers(info) if automatic else [p for p in dict.fromkeys(peers) if p != data["symbol"]]
    if len(peers) < MIN_PEERS:
        raise NoValue(f"Yahoo gave no list of similar companies. Type at least {MIN_PEERS} tickers to compare it with." if automatic
                      else f"Type at least {MIN_PEERS} other tickers to compare it with.")
    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(peer_row, peers))
    premium = premium or 0
    own = multiples(info, price)
    quoted, cap = num(info.get("currentPrice")) or price, num(info.get("marketCap"))
    enterprise = num(info.get("enterpriseValue"))
    try:
        lends = dcf.statements(data["symbol"])["lends"]
    except HTTPException:
        lends = False
    methods = []
    for name in MULTIPLES:
        mine, missing = own[name]
        theirs = [r["multiples"][name] for r in rows if "multiples" in r and r["multiples"][name] is not None]
        method = {"name": name, "own": mine, "peers": len(theirs), "median": median(theirs) if theirs else None,
                  "value": None, "missing": missing, "used": use is None or name in use}
        methods.append(method)
        if mine is None:
            continue
        if len(theirs) < MIN_PEERS:
            method["missing"] = f"Fewer than {MIN_PEERS} of the other companies have it"
            continue
        if automatic and max(theirs) > MOST_APART * min(theirs):
            method["missing"] = "The other companies are too far apart on it, so their middle says nothing"
            continue
        ratio = method["median"] * (1 + premium) / mine
        if name != "EV/EBITDA":
            method["value"] = price * ratio
        elif lends:
            method["missing"] = LENDS
        elif not cap:
            method["missing"] = "Yahoo has no market value for it"
        else:
            # Lenders are paid first, so what isn't the shareholders' stays the same when the whole company's value changes
            worth = (enterprise * ratio - (enterprise - cap)) / cap * quoted
            if worth > 0:
                method["value"] = worth
            else:
                method["missing"] = "At this multiple the whole company would be worth less than its debt"
    values = [m["value"] for m in methods if m["value"] is not None and m["used"]]
    if values:
        value = median(values)
        if max(values) > 3 * min(values):
            warnings.append("The multiples disagree a lot, so the middle value says little. Check whether these companies are really similar.")
    else:
        value = None
        warnings.append("The largest companies in its industry are too different from it or from each other. Type similar ones in Valuation calculators to compare it with."
                        if automatic and use is None else "None of the ticked multiples can be used, so there is no value.")
    if automatic:
        warnings.append("These are the largest companies in the same industry on Yahoo. They can differ in size and growth, so replace any that don't fit.")
    return {"value": value, "inputs": {"premium": premium, "peers": ", ".join(peers)}, "warnings": warnings,
            "methods": methods, "peers": rows, "low": min(values, default=None), "high": max(values, default=None)}


# ------------------------------------------------------------------ reverse DCF
def crossings(f, low, high, cells=150):
    """Every point where f changes sign, found by halving each cell where it does."""
    points = [low + (high - low) * i / cells for i in range(cells + 1)]
    found = []
    for a, b in zip(points, points[1:]):
        if (f(a) > 0) == (f(b) > 0):
            continue
        rising = f(b) > 0
        for _ in range(40):
            middle = (a + b) / 2
            a, b = (a, middle) if (f(middle) > 0) == rising else (middle, b)
        found.append((a + b) / 2)
    return found


def growth_path(growth):
    """The DCF's yearly growth, without its rounding, so the value moves smoothly."""
    end = min(growth, 0.05)
    return [growth + (end - growth) * i / (dcf.N_PROJ - 1) for i in range(dcf.N_PROJ)]


def reverse_dcf(data, discount=None, terminal=None, margin=None):
    try:
        company_years = {**dcf.load(data["symbol"]), "price": data["price"]}
    except HTTPException as e:
        raise NoValue(f"{e.detail}.")
    years, warnings = company_years["years"], []
    risk_free, day = treasury_yield()
    a = dcf.assumptions(company_years, risk_free, discount=discount, terminal=terminal)
    if margin is not None:
        a["margin"]["base"] = [margin] * dcf.N_PROJ
    if a["discount"] <= a["terminal"]["base"]:
        raise NoValue("The discount rate must be higher than the growth after year 5.")

    def value(growth):
        return dcf.value(company_years, {**a, "growth": {"base": growth_path(growth)}}, "base")["value"]

    span = min(3, len(years) - 1)
    past = (years[-1]["revenue"] / years[-1 - span]["revenue"]) ** (1 / span) - 1
    found = crossings(lambda g: value(g) - data["price"], LOWEST_GROWTH, HIGHEST_GROWTH)
    growth = min(found, key=lambda g: abs(g - past)) if found else None
    average = None
    if growth is None:
        warnings.append(f"No sales growth from {LOWEST_GROWTH:.0%} to {HIGHEST_GROWTH:.0%} gives today's price at this profit margin. "
                        "Try a different margin, because the market may expect it to change.")
    else:
        total = 1
        for g in growth_path(growth):
            total *= 1 + g
        average = total ** (1 / dcf.N_PROJ) - 1
    # The checks of the bear, base and bull values don't apply here, so they get a stand-in that passes
    warnings += dcf.warnings(company_years, a, [{"case": "base", "value": 1, "terminal_share": None}], day)
    middle = rnd(past if growth is None else growth, 0.01)
    nearby = [g for g in around(middle, (-0.10, -0.05, 0, 0.05, 0.10)) if g > -1]
    return {
        "value": None, "implied": growth, "average": average, "past": past, "past_years": span,
        "inputs": {"discount": a["discount"], "terminal": a["terminal"]["base"], "margin": a["margin"]["base"][0]},
        "warnings": warnings, "fiscal_year_end": years[-1]["period_end"],
        "table": [{"growth": g, "value": value(g)} for g in nearby],
    }


# ------------------------------------------------------------------ routes
MODELS = {"dividends": dividend_discount, "residual": residual_income, "comparable": comparable, "reverse": reverse_dcf}


def run(data, model, **changes):
    try:
        result = MODELS[model](data, **changes)
    except NoValue as e:
        return {"model": model, "value": None, "missing": str(e)}
    value = result["value"]
    return {"model": model, "missing": None, **result, "upside": None if value is None else value / data["price"] - 1}


def field_range(result):
    """The low and high end of one method's bar in the football field, or why it has none. A share can't be worth less than nothing."""
    value = result["value"]
    if value is None:
        return {"low": None, "high": None, "why": result["missing"] or next(iter(result.get("warnings", ())), "It gives no value.")}
    if value <= 0:
        return {"low": None, "high": None, "why": "It comes out at zero or less, because the company's current profit is too low for its spending and debt. This method doesn't suit it now."}
    values = [c for row in result["grid"]["cells"] for c in row if c is not None] if "grid" in result else [result["low"], result["high"], value]
    low, high, why = min(values), max(values), None
    if low < 0:
        why = "Its weakest case comes out below zero, so the bar starts at $0. That makes this method a poor guide for this company."
    elif high > 4 * low:
        why = "The two ends are far apart, so this method is a poor guide for this company."
    return {"low": max(low, 0), "high": high, "why": why}


MARKET = ("fiftyTwoWeekLow", "fiftyTwoWeekHigh", "targetLowPrice", "targetHighPrice", "shortPercentOfFloat",
          "shortRatio", "sharesShort", "sharesShortPriorMonth")


add_script(router, "research/football.js")
add_script(router, "research/valuation.js")


@router.get("/api/valuation/{symbol}")
@traced(how.valuation)
def every_model(symbol: str):
    """Every method with its automatic numbers."""
    data = load(clean(symbol))

    def simple_dcf():
        try:
            found = dcf.dcf(data["symbol"], None, None, None)
        except HTTPException as e:
            return {"model": "dcf", "value": None, "missing": f"{e.detail}."}
        base = next(c for c in found["cases"] if c["case"] == "base")
        value = base["value"]
        values = [c["value"] for c in found["cases"] if c["value"] is not None]
        return {"model": "dcf", "low": min(values, default=None), "high": max(values, default=None), "value": value, "upside": None if value is None else value / data["price"] - 1,
                "missing": None if value is not None else "The discount rate isn't above the growth after year 5."}

    with ThreadPoolExecutor(5) as pool:
        first = pool.submit(simple_dcf)
        results = list(pool.map(lambda m: run(data, m), MODELS))
    results = [first.result(), *results]
    for r in results:
        if r["model"] != "reverse":
            r["range"] = field_range(r)
    return {"symbol": data["symbol"], "name": data["name"], "price": data["price"], "models": results,
            "market": {k: data["info"].get(k) for k in MARKET}}


Percent = Query(None, ge=-50, le=100)


@router.get("/api/valuation/{symbol}/{model}")
def one_model(
    symbol: str, model: Literal["dividends", "residual", "comparable", "reverse"],
    growth: float | None = Percent, terminal: float | None = Query(None, ge=-5, le=10),
    discount: float | None = Query(None, gt=0, le=50), roe: float | None = Query(None, ge=-100, le=300),
    book_growth: float | None = Query(None, ge=-20, le=30), years: int | None = Query(None, ge=1, le=30),
    margin: float | None = Percent, premium: float | None = Query(None, ge=-90, le=200),
    peers: str | None = Query(None, max_length=120), use: str | None = Query(None, max_length=120),
):
    """One method. Rates are percentages. Leave one out to use the automatic number."""
    data = load(clean(symbol))
    rate = lambda x: None if x is None else x / 100
    if model == "dividends":
        changes = {"growth": rate(growth), "terminal": rate(terminal), "discount": rate(discount)}
    elif model == "residual":
        changes = {"roe": rate(roe), "book_growth": rate(book_growth), "years": years, "discount": rate(discount)}
    elif model == "reverse":
        changes = {"discount": rate(discount), "terminal": rate(terminal), "margin": rate(margin)}
    else:
        listed = None if peers is None else [clean(p) for p in re.split(r"[,\s]+", peers) if p]
        if listed and len(listed) > MAX_PEERS:
            raise HTTPException(400, f"Compare it with at most {MAX_PEERS} companies")
        changes = {"peers": listed, "premium": rate(premium), "use": None if use is None else use.split(",")}
    return {"symbol": data["symbol"], "name": data["name"], "price": data["price"], **run(data, model, **changes)}
