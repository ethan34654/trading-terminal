"""Any figure of several companies over time, for the chart in company_numbers.js.

Everything comes from what other sections already use, so a number is the same in both places: amounts and ratios from Financial
statements (with older ones from the SEC, see company_research/long.py), multiples such as P/E from the valuation football field,
and interest coverage and the bankruptcy score from Debt health. Each company is its own request, so one that fails doesn't stop the others.
"""
from bisect import bisect_right
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException

from backend.common import currencies
from backend.common.shared import add_script
from backend.research import football_field
from backend.research.company_research import debt, long, statements
from backend.research.company_research.common import head
from backend.research.valuation import NoValue, load
from backend.trails import company as how, traced

SCORE = "Bankruptcy risk score"
MULTIPLES = {"P/E": "Market value compared with the profit of the past four reported quarters", "Price to sales": "Market value compared with the sales of the past four reported quarters",
             "Price to operating cash flow": "Market value compared with the cash from operations of the past four reported quarters",
             "Price to book": "Market value compared with shareholders' equity in the latest report"}
MARGINS = ("Gross margin", "Operating margin", "Net margin", "Free cash flow margin", "Return on equity", "Return on assets", "Asset turnover")
HEALTH = ("Interest cover", "Debt to equity", "Current ratio")
BANKS_SKIP = ("Free cash flow margin", "Debt to equity")

router = APIRouter()
add_script(router, "research/company_numbers.js")


def catalogue():
    """[{group, measures: [{key, name, kind, about, level}, ...]}, ...] for the menu. level: whether it is from one day and not over a period."""
    # Ratios are worked out for a made-up company, to get their names and descriptions
    ones = [{"gross": 40.0, "sales": 100.0, "operating": 20.0, "profit": 10.0, "interest": 2.0}, {"assets": 200.0, "equity": 50.0, "short_debt": 5.0, "long_debt": 20.0,
            "current_assets": 60.0, "current_liabilities": 40.0}, {"free_cash": 9.0}]
    known = {r["name"]: r for r in statements.ratios(*({None: one} for one in ones), [None], True, False)}
    ratio = lambda name: {"key": name, "name": name, "kind": known[name]["kind"], "about": known[name]["about"], "level": False}
    groups = [
        {"group": "Value", "measures": [{"key": name, "name": name, "kind": "times", "about": about, "level": True} for name, about in MULTIPLES.items()]},
        {"group": "Margins and returns", "measures": [ratio(name) for name in MARGINS]},
        {"group": "Debt and health", "measures": [*(ratio(name) for name in HEALTH), {"key": SCORE, "name": SCORE, "kind": "score", "level": True,
                                                  "about": "Altman's Z''-score, from its books. Above 2.6 is the low-risk zone and below 1.1 the high-risk zone. A rough guide"}]},
    ]
    for name, (title, rows, _, _) in statements.STATEMENTS.items():
        groups.append({"group": title, "measures": [{"key": key, "name": label, "kind": kind, "about": "", "level": name == "balance"} for key, label, _, kind, _ in rows if key != "start_profit"]})
    return groups


# ------------------------------------------------------------------ figures
def by_period(lines, span, no_cover, no_score, bank):
    """{"ends": [...], "values": {key: [...]}, "growth": {key: [...]}}, oldest first."""
    ends = sorted(lines)
    values, growth = {}, {}
    for _, rows, _, _ in statements.STATEMENTS.values():
        for key, *_ in rows:
            found = [lines[e].get(key) for e in ends]
            if any(v is not None for v in found):
                values[key] = found
                growth[key] = [statements.change(key, v, lines.get(statements.before(e, ends, 350, 380), {}).get(key)) for e, v in zip(ends, found)]
    for r in statements.ratios(lines, lines, lines, ends, span == "years", False):
        if not (no_cover and r["name"] in ("Interest cover", "Debt to equity") or bank and r["name"] in BANKS_SKIP):
            values[r["name"]] = r["values"]
    if not no_score:
        scores = debt.scores(lines, span == "quarters")
        if any(v is not None for v in scores.values()):
            values[SCORE] = [scores[e] for e in ends]
    return {"ends": [e.isoformat() for e in ends], "values": values, "growth": growth}


def multiples(symbol, quarters):
    """({name: [[day, multiple], ...]}, why there are none or None), by week. The last point is from the latest price and report."""
    try:
        data = load(symbol)
        closes, shares, now, quarterly = football_field.past_figures(data)
    except NoValue as e:
        return {}, str(e)
    except HTTPException as e:
        return {}, e.detail
    totals = {name: football_field.last_year(quarterly.get(figure, [])) for name, figure in football_field.PAST.items()}
    totals["Price to book"] = {e.isoformat(): line["equity"] for e, line in quarters.items() if line.get("equity") is not None}
    if data["info"].get("sector") == "Financial Services":
        del totals["Price to operating cash flow"]    # deposits and loans swing it, so it says nothing
    found = {}
    for name, figures in totals.items():
        if not football_field.is_current(figures):
            continue
        latest, today = figures[max(figures)], date.today()
        points = [(d, m) for d, m in football_field.weekly_multiples(closes, figures, shares) if (today - d).days >= 7]
        if latest > 0:
            points.append((today, data["price"] * now / latest))
        if points:
            found[name] = [[d.isoformat(), m] for d, m in points]
    return found, None


def to_dollars(currency, ends, days):
    """{"over": [...], "at": [...]}: units per US dollar on average over the days up to each end, and on that day. None if Yahoo has no rates."""
    if currency == "USD" or not ends:
        return None
    try:
        known, rates = currencies.per_dollar(currency, (date.fromisoformat(ends[0]) - timedelta(days=days)).isoformat())
    except Exception:
        return None
    result = {"over": [], "at": []}
    for end in ends:
        last = bisect_right(known, end)
        first = bisect_right(known, (date.fromisoformat(end) - timedelta(days=days)).isoformat())
        part = rates[first:last]
        result["at"].append(rates[last - 1] if last else None)
        result["over"].append(sum(part) / len(part) if part else None)
    return result


# ------------------------------------------------------------------ routes
@router.get("/api/company-numbers")
def measures():
    return catalogue()


@router.get("/api/company-numbers/{symbol}")
@traced(how.company_numbers)
def numbers(symbol: str):
    symbol, info = debt.open_patiently(symbol)
    no_cover, no_score = debt.kinds(symbol, info)
    currency = info.get("financialCurrency") or info.get("currency")
    lines, checked = long.history(symbol, currency)
    bank = info.get("sector") == "Financial Services"
    spans = {span: by_period(lines[span], span, no_cover, no_score, bank) for span in ("years", "quarters")}
    for (span, days) in (("years", 365), ("quarters", 91)):
        spans[span]["per_dollar"] = to_dollars(currency, spans[span]["ends"], days)
    weekly, no_multiples = multiples(symbol, lines["quarters"])
    missing = {**dict.fromkeys(("Interest cover", "Debt to equity") if no_cover else (), no_cover), **({SCORE: no_score} if no_score else {}),
               **(dict.fromkeys(MULTIPLES, no_multiples) if no_multiples else {})}
    return {**head(symbol, info, "Yahoo Finance and SEC", checked), "currency": currency, "spans": spans, "weeks": weekly, "missing": missing}
