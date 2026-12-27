"""How well a company can carry its debt: interest coverage, what it owes and owns, and a bankruptcy risk score.

The score is Edward Altman's Z''-score of 1995. His first one, of 1968, was made for manufacturers and uses the share price.
This version works for other businesses too and needs only the company's books, so it can be compared between companies and years.
Both leave out financial companies, whose debt is what they work with.

Interest coverage is operating income over interest, the same as in Financial statements and in Risk and beta.
"""
import time
from datetime import date

from fastapi import HTTPException

from backend.common.currencies import SMALL_UNITS
from backend.common.shared import num
from backend.research import dcf
from backend.trade.stock import company_groups
from backend.trade.stock_risk import LARGE, kind_of, usual_rating

from .common import head, open_company
from .long import history

SAFE, DISTRESS = 2.6, 1.1
FIRST_SAFE, FIRST_DISTRESS = 2.99, 1.81        # of the score of 1968
THIN = 2.5              # times the interest. Companies below it are usually rated as risky to lend to
OLD_DAYS = 460          # since the end of the latest fiscal year. The next annual report should be out by then
WEIGHTS = [    # (key, what it compares, what it says, weight)
    ("working", "Working capital ÷ total assets", "Whether it can pay the bills of the coming year", 6.56),
    ("retained", "Retained earnings ÷ total assets", "Profit it has kept since it began", 3.26),
    ("earning", "Profit before interest and tax ÷ total assets", "What its business earns now", 6.72),
    ("equity", "Shareholders' equity ÷ total liabilities", "How much of it belongs to the owners rather than to lenders", 1.05),
]
NO_COVER = {
    "bank": "A bank pays interest to its savers and earns it on its loans, so interest is a normal cost of its business",
    "insurer": "An insurer's largest debts are claims it will pay, so its interest says little",
    "lender": "Much of its debt pays for loans to its customers, so part of its interest is a normal cost of its business",
    "no operating income": "Yahoo has no operating income for it, which is usual for lenders and investment firms",
    "broker": "Brokers and investment banks borrow to trade and lend, so interest is a normal cost of their business",
}
NO_SCORE = {
    "financial": "The score wasn't made for financial companies. Money they owe to customers and lenders is what they work with, so it would look like trouble",
    "property": "The score doesn't suit real estate companies. They pay out nearly all of their profit and own their buildings with loans, so even healthy ones score low",
    "lender": "Much of its debt pays for loans to its customers, so the score would make it look weaker than it is",
}


# ------------------------------------------------------------------ the score
def parts_of(line, ebit):
    """{key of WEIGHTS: ratio}, or None if a figure is missing."""
    get = line.get
    needed = [get(k) for k in ("current_assets", "current_liabilities", "retained", "equity", "assets", "liabilities")]
    if ebit is None or any(v is None for v in needed) or get("assets") <= 0 or get("liabilities") <= 0:
        return None
    current, due, retained, equity, assets, owed = needed
    return {"working": (current - due) / assets, "retained": retained / assets, "earning": ebit / assets, "equity": equity / owed}


def score(line, ebit):
    ratios = parts_of(line, ebit)
    return ratios and sum(weight * ratios[key] for key, _, _, weight in WEIGHTS)


def first_score(line, ebit, cap):
    """The one of 1968. cap: today's market value, in the currency of the books."""
    ratios = parts_of(line, ebit)
    if not ratios or not cap or line.get("sales") is None:
        return None
    return 1.2 * ratios["working"] + 1.4 * ratios["retained"] + 3.3 * ratios["earning"] + 0.6 * cap / line["liabilities"] + line["sales"] / line["assets"]


def zone(value, safe=SAFE, distress=DISTRESS):
    return None if value is None else "safe" if value > safe else "distress" if value < distress else "between"


# ------------------------------------------------------------------ profit and interest
def before_interest(line):
    """Profit before interest and tax. A company that doesn't list its interest usually has little of it, so it counts as none."""
    pretax = line.get("pretax")
    return line.get("operating") if pretax is None else pretax + abs(line.get("interest") or 0)


def cover(line):
    """How many times operating income pays the interest, or None."""
    profit, interest = line.get("operating"), abs(line.get("interest") or 0)
    return profit / interest if profit is not None and interest else None


def last_year(quarters, end):
    """The four quarters up to a day added up, or None if one of them or all of its figures are missing."""
    ends = [e for e in sorted(quarters, reverse=True) if e <= end][:4]
    if len(ends) < 4 or not 260 <= (ends[0] - ends[3]).days <= 290:
        return None
    found = {}
    for key in ("operating", "interest", "pretax", "sales"):
        values = [quarters[e].get(key) for e in ends]
        found[key] = None if None in values else sum(values)
    return found


def scores(lines, quarterly=False):
    """{end: score}. A quarter's score uses the profit of the four quarters up to it."""
    found = {}
    for end, line in lines.items():
        profit = last_year(lines, end) if quarterly else line
        found[end] = score(line, before_interest(profit)) if profit else None
    return found


# ------------------------------------------------------------------ what doesn't fit
def open_patiently(symbol):
    """open_company, but asks again when Yahoo refuses, which it does at times. Without its industry, the app can't tell whether it is a bank."""
    for wait in (0, 1, 3):
        time.sleep(wait)
        symbol, info = open_company(symbol)
        if info.get("industry"):
            return symbol, info
    raise HTTPException(502, f"Yahoo's company data for {symbol} is unavailable right now. Check the ticker, or try again shortly.")


def kinds(symbol, info):
    """(why there is no interest coverage or None, why there is no score or None)"""
    data = dcf.reported(symbol)
    kind = kind_of(data) if data["years"] else None
    no_cover = NO_COVER.get(kind)
    if info.get("sector") == "Financial Services" or kind in ("bank", "insurer", "broker", "no operating income"):
        return no_cover, NO_SCORE["financial"]
    return no_cover, NO_SCORE["property"] if kind == "property" or info.get("sector") == "Real Estate" else NO_SCORE.get(kind)


def market_value(info):
    """In the currency of the company's books, or None if its shares trade in another one."""
    traded = SMALL_UNITS.get(info.get("currency"), (info.get("currency"),))[0]
    return num(info.get("marketCap")) if traded and traded == info.get("financialCurrency", traded) else None


def cautions(info, line, end, value, first):
    """What makes this company's score say less, in sentences."""
    found = []
    if (date.today() - end).days > OLD_DAYS:
        found.append("These figures are more than 15 months old, and much can have changed.")
    if (line.get("equity") or 0) < 0:
        found.append("It owes more than it owns on paper. That can come from years of losses, but also from buying back many of its own shares, which a healthy company can do.")
    if (line.get("retained") or 0) < 0:
        found.append("It has lost or paid out more than it earned since it began. The score is hard on young companies for that, even when they grow fast.")
    if info.get("sector") == "Utilities":
        found.append("Utilities borrow a lot against steady, regulated income. They often score low without being in trouble.")
    if value is not None and first is not None and {zone(value), zone(first, FIRST_SAFE, FIRST_DISTRESS)} == {"safe", "distress"}:
        found.append("The two versions of the score say opposite things about this company, so don't lean on either.")
    return found


# ------------------------------------------------------------------ route
def report(symbol: str):
    symbol, info = open_patiently(symbol)
    no_cover, no_score = kinds(symbol, info)
    currency = info.get("financialCurrency") or info.get("currency")
    lines, checked = history(symbol, currency)
    years, quarters = lines["years"], lines["quarters"]
    end = max((e for e, line in years.items() if line.get("assets") is not None and before_interest(line) is not None), default=None)
    if end is None:
        raise HTTPException(502, f"Yahoo has no complete yearly figures for {symbol}")
    line, cap = years[end], market_value(info)
    ebit = before_interest(line)

    times = None if no_cover else cover(line)
    rating = usual_rating(times) if times is not None and currency == "USD" and (cap or 0) >= LARGE * dcf.MM else None
    older = max((e for e, x in years.items() if cover(x) is not None), default=None)
    newest = max((e for e, x in quarters.items() if e > end and x.get("operating") is not None), default=None)
    recent = last_year(quarters, newest) if newest else None
    coverage = {"value": times, "missing": no_cover or (None if times is not None else "Yahoo has no interest cost for this year"),
                "profit": line.get("operating"), "interest": None if line.get("interest") is None else abs(line["interest"]),
                "thin": THIN, "rating": rating and rating[0],
                "older": None if no_cover or times is not None or not older else {"end": older.isoformat(), "value": cover(years[older])},
                "recent": None if no_cover or not recent or cover(recent) is None else {"end": newest.isoformat(), "value": cover(recent)}}

    ratios, value = parts_of(line, ebit), None if no_score else score(line, ebit)
    first = None if no_score else first_score(line, ebit, cap)
    by_quarter = {} if no_score else {e: v for e, v in scores(quarters, True).items() if v is not None}
    now = max(by_quarter, default=None)
    result = {
        "value": value, "zone": zone(value), "safe": SAFE, "distress": DISTRESS,
        "missing": no_score or (None if value is not None else "Its reports don't have all the figures the score needs, such as current assets or retained earnings"),
        "parts": [] if value is None else [{"name": name, "about": about, "ratio": ratios[key], "weight": weight, "points": weight * ratios[key]} for key, name, about, weight in WEIGHTS],
        "first": first, "first_zone": zone(first, FIRST_SAFE, FIRST_DISTRESS), "first_safe": FIRST_SAFE, "first_distress": FIRST_DISTRESS,
        "recent": {"end": now.isoformat(), "value": by_quarter[now], "zone": zone(by_quarter[now])} if now and now > end else None,
        "cautions": [] if value is None else cautions(info, line, end, value, first),
    }
    data = dcf.reported(symbol)
    owed = next((y["total_debt"] for y in data["years"] if y["period_end"] == end.isoformat()), None)
    price = num(info.get("currentPrice")) or num(info.get("regularMarketPrice"))
    facts = next((g["facts"] for g in company_groups(info, price / SMALL_UNITS.get(info.get("currency"), (None, 1))[1]) if g["name"] == "Debt"), []) if price else []
    yearly = {} if no_score else scores(years)
    past = [{"end": e.isoformat(), "score": yearly.get(e), "cover": None if no_cover else cover(years[e])} for e in sorted(years)]
    return {**head(symbol, info, "Yahoo Finance" + (" and the company's reports to the SEC" if len(years) > 6 else ""), checked),
            "currency": currency, "year_end": end.isoformat(), "coverage": coverage, "score": result,
            "debt": None if owed is None else owed * dcf.MM, "cash": line.get("cash"), "due": line.get("short_debt"), "facts": facts,
            "history": [p for p in past if p["score"] is not None or p["cover"] is not None]}
