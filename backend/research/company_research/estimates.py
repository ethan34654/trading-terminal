"""What analysts expect of one company: estimates, how they changed, price targets, ratings and past surprises.

These are other people's estimates, collected by Yahoo. The app's own forecasts are never mixed in.
"""
from datetime import datetime, timezone

import yfinance as yf
from fastapi import HTTPException

from backend.common.shared import num, records
from backend.news.upcoming import remember

from .common import day, growth, head, open_company

PERIODS = {"0q": "This quarter", "+1q": "Next quarter", "0y": "This fiscal year", "+1y": "Next fiscal year"}
AGO = (("90daysAgo", 90), ("60daysAgo", 60), ("30daysAgo", 30), ("7daysAgo", 7), ("current", 0))
RATINGS = (("strongBuy", "Strong buy"), ("buy", "Buy"), ("hold", "Hold"), ("sell", "Sell"), ("strongSell", "Strong sell"))


def fetch(symbol):
    ticker, found = yf.Ticker(symbol), {}
    for name in ("earnings_estimate", "revenue_estimate", "eps_trend", "eps_revisions", "recommendations", "earnings_history"):
        found[name] = records(getattr(ticker, name))
    found["targets"] = ticker.analyst_price_targets or {}
    if not any(found.values()):
        raise ValueError("no estimates")
    return found


def add_months(when, months):
    """The month that many months after, as 2026-12. The exact day differs by company."""
    month = when.year * 12 + when.month - 1 + months
    return f"{month // 12}-{month % 12 + 1:02d}"


def period_ends(info):
    """The month each estimated period ends in, as far as Yahoo says."""
    def moment(key):
        return datetime.fromtimestamp(info[key], timezone.utc) if num(info.get(key)) else None

    ends, quarter, year = {}, moment("mostRecentQuarter"), moment("lastFiscalYearEnd")
    if quarter:
        ends |= {"0q": add_months(quarter, 3), "+1q": add_months(quarter, 6)}
    if year:
        ends |= {"0y": add_months(year, 12), "+1y": add_months(year, 24)}
    return ends


def expected(rows, year_ago):
    """{period: {average, low, high, analysts, year_ago, growth, currency}}"""
    found = {}
    for row in rows:
        average = num(row.get("avg"))
        if row.get("period") in PERIODS and average is not None:
            old = num(row.get(year_ago))
            found[row["period"]] = {"average": average, "low": num(row.get("low")), "high": num(row.get("high")), "analysts": num(row.get("numberOfAnalysts")),
                                    "year_ago": old, "growth": growth(average, old), "currency": row.get("currency")}
    return found


def revisions(trend, counts):
    """How the average estimate moved over 90 days, and how many analysts raised or lowered theirs in the past 30."""
    counted = {row.get("period"): row for row in counts}
    found = {}
    for row in trend:
        points = [(ago, num(row.get(key))) for key, ago in AGO]
        if row.get("period") not in PERIODS or any(v is None for _, v in points):
            continue
        count = counted.get(row["period"], {})
        found[row["period"]] = {"points": points, "change": points[-1][1] - points[0][1], "percent": growth(points[-1][1], points[0][1]),
                                "up": num(count.get("upLast30days")), "down": num(count.get("downLast30days"))}
    return found


def rating_months(rows):
    """[{months_ago, counts, total}, ...], newest first."""
    found = []
    for row in rows:
        counts = [int(num(row.get(key)) or 0) for key, _ in RATINGS]
        if sum(counts):
            found.append({"months_ago": -int(str(row.get("period", "0m")).rstrip("m") or 0), "counts": counts, "total": sum(counts)})
    return sorted(found, key=lambda r: r["months_ago"])


def price_targets(found, analysts):
    values = {key: num(found.get(key)) for key in ("current", "low", "mean", "median", "high")}
    if not values["current"] or not values["mean"]:
        return None
    return {**values, "analysts": analysts, "upside": values["mean"] / values["current"] - 1}


def surprises(rows):
    found = []
    for row in rows:
        actual, guess = num(row.get("epsActual")), num(row.get("epsEstimate"))
        if actual is not None and guess is not None and day(row.get("quarter")):
            found.append({"quarter": day(row["quarter"]), "actual": actual, "expected": guess,
                          "surprise": (actual - guess) / abs(guess) if guess else None})
    return sorted(found, key=lambda r: r["quarter"], reverse=True)


def report(symbol: str):
    symbol, info = open_company(symbol)
    found, checked = remember(("estimates", symbol), lambda: fetch(symbol))
    if found is None:
        raise HTTPException(502, f"Yahoo has no analyst estimates for {symbol} right now. Small companies often have none. Otherwise, try again in 15 minutes.")
    eps, sales = expected(found["earnings_estimate"], "yearAgoEps"), expected(found["revenue_estimate"], "yearAgoRevenue")
    moved, ends = revisions(found["eps_trend"], found["eps_revisions"]), period_ends(info)
    return {**head(symbol, info, "Analysts' estimates, collected by Yahoo Finance", checked),
            "periods": [{"key": key, "name": name, "ends": ends.get(key), "eps": eps.get(key), "sales": sales.get(key), "revisions": moved.get(key)}
                        for key, name in PERIODS.items() if key in eps or key in sales],
            "targets": price_targets(found["targets"], num(info.get("numberOfAnalystOpinions"))),
            "rating_names": [name for _, name in RATINGS], "ratings": rating_months(found["recommendations"]),
            "surprises": surprises(found["earnings_history"])}
