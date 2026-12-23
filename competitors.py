"""Two to five companies side by side: value, growth, profit, debt and past performance, with the leader of each.

The ratios are the ones on the stock's own page, from stock.py, so the two always agree. Yearly growth comes from figures.py and
past performance from daily prices. A company without a figure can't lead on it, and the page says why it is missing.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from figures import Figures
from stock import NO_FIGURE, company, company_groups, fact, incomplete, written

FEWEST, MOST = 2, 5
YEARS = 3       # of yearly growth. Yahoo has about 4 fiscal years, which is 3 steps
LOW, HIGH = "low", "high"

# category: (what leading it means, {measure: which value leads})
CATEGORIES = {
    "Value": ("Cheapest", {
        "P/E": LOW, "Forward P/E": LOW, "Price to sales": LOW, "Price to book": LOW, "EV/EBITDA": LOW, "Free cash flow yield": HIGH}),
    "Growth": ("Fastest growing", {
        "Sales growth": HIGH, "Profit growth": HIGH, "Sales growth a year": HIGH, "Profit growth a year": HIGH}),
    "Profit": ("Most profitable", {"Gross margin": HIGH, "Profit margin": HIGH, "Return on equity": HIGH}),
    "Debt": ("Least debt", {"Debt to equity": LOW, "Debt to EBITDA": LOW, "Current ratio": HIGH}),
    "Past performance": ("Best past performance", {
        "Return over 1 year": HIGH, "Return over 3 years": HIGH, "Return over 5 years": HIGH, "Biggest drop": HIGH}),    # drops are negative
}


def yearly_growth(name, points):
    """Average growth a year over the last YEARS fiscal years. points: [(date, value), ...], oldest first."""
    if len(points) <= YEARS:
        return fact(name, None, "change", "", f"Yahoo doesn't have {YEARS + 1} fiscal years of it")
    (start, before), (end, now) = points[-YEARS - 1], points[-1]
    period = f"Average a year, fiscal {start[:4]} to {end[:4]}"
    if before <= 0 or now <= 0:
        return fact(name, None, "change", period, "It was zero or negative at the start or the end, so there is no growth rate")
    return fact(name, (now / before) ** (1 / YEARS) - 1, "change", period)


def performance_facts(closes):
    """closes: five years of daily prices, adjusted for splits and dividends."""
    first, last, facts = closes.index[0], closes.index[-1], []
    too_new = f"Its prices only go back to {written(first)}"
    for years in (1, 3, 5):
        start = last - pd.DateOffset(years=years)
        before = closes[closes.index <= start + timedelta(days=5)]    # Yahoo's five years can start a few days late
        facts.append(fact(f"Return over {years} year{'s' * (years > 1)}", float(closes.iloc[-1] / before.iloc[-1]) - 1 if len(before) else None,
                          "change", "Total, with dividends", too_new))
    full = first <= last - pd.DateOffset(years=5) + timedelta(days=5)
    drop = float((closes / closes.cummax() - 1).min())
    return [*facts, fact("Biggest drop", drop if full else None, "change", "From a high to a later low, past 5 years", too_new)]


def lead(names, facts, better):
    """The symbols that lead one measure: none if fewer than two companies have it, and several if they tie."""
    values = {s: facts[s]["value"] for s in names if facts[s]["value"] is not None}
    if len(values) < 2:
        return []
    best = (min if better == LOW else max)(values.values())
    leaders = [s for s, v in values.items() if v == best]
    return leaders if len(leaders) < len(values) else []


def compare(companies):
    """companies: {symbol: {measure: fact}}. The categories with their rows, each with its leaders."""
    categories = []
    for name, (title, measures) in CATEGORIES.items():
        rows, wins = [], dict.fromkeys(companies, 0)
        for measure, better in measures.items():
            facts = {s: found[measure] for s, found in companies.items()}
            leaders = lead(companies, facts, better)
            for s in leaders:
                wins[s] += 1
            rows.append({"name": measure, "better": better, "facts": facts, "leaders": leaders})
        most = max(wins.values())
        categories.append({"name": name, "title": title, "rows": rows, "leaders": [s for s, n in wins.items() if n and n == most],
                           "wins": most, "compared": sum(bool(r["leaders"]) for r in rows)})
    return categories


def together(closes):
    """What $100 in each stock became, over the days that all of them have, as {symbol: [{time, value}, ...]}."""
    prices = pd.DataFrame(closes).dropna()
    return {s: [{"time": d.strftime("%Y-%m-%d"), "value": round(float(v), 2)} for d, v in (prices[s] / prices[s].iloc[0] * 100).items()]
            for s in prices} if len(prices) > 1 else {}


def competitors_router(connect, clean, history):
    """clean and history: app.py's, passed in because app.py imports this file."""
    router = APIRouter()
    figures = Figures(connect)

    def read(symbol):
        try:
            prices = history(symbol, "5y")
        except HTTPException as e:
            raise HTTPException(e.status_code, f"{symbol}: {e.detail}")
        for wait in (0, 1, 3):    # Yahoo sometimes refuses the first requests after the app starts
            time.sleep(wait)
            info = company(symbol)
            if info and not incomplete(info):
                break
        else:
            raise HTTPException(502, f"Yahoo's company figures for {symbol} are unavailable, try again shortly")
        if info["quoteType"] != "EQUITY":
            raise HTTPException(400, f"{symbol} isn't a single company, so its figures can't be compared")
        closes = prices.Close
        closes.index = closes.index.tz_localize(None).normalize()
        facts = {f["name"]: f for group in company_groups(info, float(closes.iloc[-1])) for f in group["facts"]}
        facts.update((f["name"], f) for f in performance_facts(closes))
        return info, closes, facts

    @router.get("/competitors.js")
    def script():
        return FileResponse(Path(__file__).parent / "competitors.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/competitors")
    def competitors(symbols: str):
        symbols = list(dict.fromkeys(clean(s) for s in symbols.split(",") if s.strip()))
        if not FEWEST <= len(symbols) <= MOST:
            raise HTTPException(400, f"Pick {FEWEST} to {MOST} different companies")
        with ThreadPoolExecutor(MOST) as pool:
            loaded = dict(zip(symbols, pool.map(read, symbols)))
        yearly, _ = figures.get(symbols)
        for s, (_, _, facts) in loaded.items():
            for name, key in (("Sales growth a year", "sales_years"), ("Profit growth a year", "profit_years")):
                facts[name] = yearly_growth(name, yearly[s][key]) if s in yearly else fact(name, None, "change", "", NO_FIGURE)
        return {
            "companies": [{"symbol": s, "name": info.get("longName") or info.get("shortName") or s, "sector": info.get("sector") or "",
                           "industry": info.get("industry") or "", "price": float(closes.iloc[-1]), "value": facts["Market value"]["value"]}
                          for s, (info, closes, facts) in loaded.items()],
            "categories": compare({s: facts for s, (_, _, facts) in loaded.items()}),
            "lines": together({s: closes for s, (_, closes, _) in loaded.items()}),
        }

    return router
