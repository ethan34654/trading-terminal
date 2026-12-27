"""Two more ranges for the valuation football field in football.js, next to the ones from valuation.py.

The stock's own past multiples come from SEC reports and past prices. Takeover multiples are typed in by the user, because no free
source has reliable ones.
"""
import bisect
from contextlib import closing
from datetime import date, timedelta
from statistics import median, quantiles
from typing import Literal

import yfinance as yf
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.common.shared import add_script, num
from backend.news.upcoming import remember
from backend.research import dcf
from backend.research.company_research import sec
from backend.research.company_research.filings import number_of
from backend.research.valuation import NoValue, clean, load

REPORT_DAYS = 45        # after a quarter ends, its figures are out
FEWEST_WEEKS = 52       # with a multiple, before its usual range means anything
OLDEST_REPORT = 200     # days since the end of the latest quarter
PRICE_SECONDS = 6 * 3600
MAX_DEALS = 20
PAST = {"P/E": "Net income", "Price to sales": "Revenue", "Price to operating cash flow": "Cash from operations"}
DEAL_FIGURES = {"EV/EBITDA": "ebitda", "EV/Sales": "totalRevenue", "P/E": "netIncomeToCommon"}


def middle_half(values):
    """(25th percentile, median, 75th percentile)"""
    return quantiles(values, n=4, method="inclusive") if len(values) > 1 else [values[0]] * 3


def combine(parts):
    """The middle of what several multiples say, for the low end, the middle and the high end."""
    return {key: median(p[key] for p in parts) for key in ("low", "mid", "high")}


# ------------------------------------------------------------------ its own past multiples
def last_year(points):
    """{end of a quarter: total of the four quarters up to it}. points: [(end, value, growth), ...], oldest first."""
    return {points[i][0]: sum(p[1] for p in points[i - 3:i + 1]) for i in range(3, len(points))
            if 260 <= sec.length(points[i - 3][0], points[i][0]) <= 290}


def shares_on(day, known):
    """Number of shares on a day, on a straight line between the known ones. known: [(date, shares), ...], oldest first."""
    if day <= known[0][0]:
        return known[0][1]
    for (a, before), (b, after) in zip(known, known[1:]):
        if day <= b:
            return before + (after - before) * (day - a).days / (b - a).days
    return known[-1][1]


def weekly_multiples(closes, totals, shares):
    """[(day, multiple), ...] by week, from figures that were out by then. Weeks after a loss have none."""
    ends = sorted(totals)
    out = [date.fromisoformat(e) + timedelta(days=REPORT_DAYS) for e in ends]
    found = []
    for day, close in closes:
        at = bisect.bisect_right(out, day) - 1
        if at >= 0 and totals[ends[at]] > 0:
            found.append((day, close * shares_on(day, shares) / totals[ends[at]]))
    return found


def past_multiples(closes, totals, shares):
    return [multiple for _, multiple in weekly_multiples(closes, totals, shares)]


def fetch_past(symbol):
    """Weekly closes and yearly share counts, both in today's shares."""
    ticker = yf.Ticker(symbol)
    closes = [(d.date(), float(c)) for d, c in ticker.history(period="5y", interval="1wk", auto_adjust=False)["Close"].dropna().items()]
    if not closes:
        raise ValueError("no prices")
    statement, name = ticker.income_stmt, "Diluted Average Shares"
    counts = statement.loc[name].dropna() if name in statement.index else {}
    # The average over a year is about what it was in the middle of it
    return closes, sorted((d.date() - timedelta(days=182), float(n)) for d, n in counts.items())


def is_current(totals):
    return bool(totals) and (date.today() - date.fromisoformat(max(totals))).days <= OLDEST_REPORT


def past_figures(data):
    """(weekly closes, share counts by day, today's number of shares, {figure: its quarters from the SEC})"""
    symbol, info = data["symbol"], data["info"]
    cap, quoted = num(info.get("marketCap")), num(info.get("currentPrice")) or data["price"]
    past, _ = remember(("past multiples", symbol), lambda: fetch_past(symbol), PRICE_SECONDS)
    if not past or not cap:
        raise NoValue("Yahoo didn't give its past prices or its market value.")
    closes, counts = past
    now = cap / quoted
    shares = [*counts, (date.today(), now)]
    if not counts or any(not 0.55 < b / a < 1.8 for (_, a), (_, b) in zip(shares, shares[1:])):
        raise NoValue("Its past share counts are missing or don't fit together, so past multiples would be wrong.")
    try:
        cik = number_of(symbol)[0]
    except HTTPException:
        cik = None
    reports = sec.long_history(symbol, cik)
    if not reports:
        raise NoValue("Its quarterly reports couldn't be found at the SEC. Most foreign companies don't file them, and Yahoo sometimes doesn't say where a company's are.")
    return closes, shares, now, {f["name"]: f["points"] for f in reports["quarters"]}


def historical_range(data):
    info = data["info"]
    closes, shares, now, quarterly = past_figures(data)
    parts, skipped = [], []
    for name, figure in PAST.items():
        if name == "Price to operating cash flow" and info.get("sector") == "Financial Services":
            continue    # deposits and loans swing it, so it says nothing
        totals = last_year(quarterly.get(figure, []))
        if not is_current(totals):
            continue
        latest, usual = totals[max(totals)], past_multiples(closes, totals, shares)
        if latest <= 0 or len(usual) < FEWEST_WEEKS:
            skipped.append(name)
            continue
        low, mid, high = middle_half(usual)
        parts.append({"name": name, "multiples": [low, mid, high], "own": data["price"] * now / latest, "weeks": len(usual),
                      **{key: m * latest / now for key, m in (("low", low), ("mid", mid), ("high", high))}})
    if not parts:
        raise NoValue("It has made losses for too long to have usual multiples." if skipped else "The SEC doesn't have enough quarterly reports of it.")
    years = max(p["weeks"] for p in parts) / 52
    return {**combine(parts), "parts": parts, "about": f"The middle half of its own multiples over the past {years:.0f} years, on the profit, sales and cash flow of its last four quarters."}


# ------------------------------------------------------------------ takeovers the user typed in
def deal_value(info, measure, multiple, lends=False):
    """Value per share if a buyer paid this multiple for the company, or None if its figures don't allow it.

    lends: whether its debt pays for loans to its customers, so that it says nothing about what shareholders would get.
    """
    cap, quoted, enterprise, figure = (num(info.get(k)) for k in ("marketCap", "currentPrice", "enterpriseValue", DEAL_FIGURES[measure]))
    if not cap or not quoted or not figure or figure <= 0:
        return None
    if measure == "P/E":
        return multiple * figure / (cap / quoted)
    if enterprise is None or lends or info.get("sector") == "Financial Services":
        return None
    value = (multiple * figure - (enterprise - cap)) / (cap / quoted)
    return value if value > 0 else None


def deal_range(info, deals, lends=False):
    """deals: [{id, name, measure, multiple}, ...]"""
    deals = [{**d, "value": deal_value(info, d["measure"], d["multiple"], lends)} for d in deals]
    values = [d["value"] for d in deals if d["value"] is not None]
    result = {"low": None, "mid": None, "high": None, "deals": deals, "missing": None, "about": None}
    if values:
        return {**result, "low": min(values), "mid": median(values), "high": max(values),
                "about": f"Lowest to highest of the {len(values)} takeover{'s' * (len(values) > 1)} you added."}
    return {**result, "missing": "None of the multiples you added work with this company's figures." if deals else
            "No free source has reliable takeover multiples. Add the ones you know below."}


# ------------------------------------------------------------------ routes
class Deal(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    measure: Literal["EV/EBITDA", "EV/Sales", "P/E"]
    multiple: float = Field(gt=0, le=1000)


def football_field_router(connect_trades):
    router = APIRouter()

    def connect():
        con = connect_trades()
        con.execute("CREATE TABLE IF NOT EXISTS takeovers (id INTEGER PRIMARY KEY, symbol TEXT, name TEXT, measure TEXT, multiple REAL)")
        return con

    def saved(symbol):
        with closing(connect()) as con:
            rows = con.execute("SELECT id, name, measure, multiple FROM takeovers WHERE symbol = ? ORDER BY id", (symbol,)).fetchall()
        return [dict(zip(("id", "name", "measure", "multiple"), r)) for r in rows]

    def deals_of(data):
        try:
            lends = dcf.statements(data["symbol"])["lends"]
        except HTTPException:
            lends = False
        return deal_range(data["info"], saved(data["symbol"]), lends)

    add_script(router, "research/takeovers.js")

    @router.get("/api/football-field/{symbol}")
    def field(symbol: str):
        data = load(clean(symbol))
        try:
            past = {"missing": None, **historical_range(data)}
        except NoValue as e:
            past = {"low": None, "mid": None, "high": None, "missing": str(e)}
        return {"symbol": data["symbol"], "history": past, "takeovers": deals_of(data)}

    @router.post("/api/football-field/{symbol}/deals")
    def add_deal(symbol: str, deal: Deal):
        data = load(clean(symbol))
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            if con.execute("SELECT COUNT(*) FROM takeovers WHERE symbol = ?", (data["symbol"],)).fetchone()[0] >= MAX_DEALS:
                raise HTTPException(400, f"You can add up to {MAX_DEALS} takeovers for one company")
            con.execute("INSERT INTO takeovers (symbol, name, measure, multiple) VALUES (?, ?, ?, ?)", (data["symbol"], deal.name.strip(), deal.measure, deal.multiple))
            con.execute("COMMIT")
        return deals_of(data)

    @router.delete("/api/football-field/{symbol}/deals/{number}")
    def remove_deal(symbol: str, number: int):
        data = load(clean(symbol))
        with closing(connect()) as con:
            con.execute("DELETE FROM takeovers WHERE id = ? AND symbol = ?", (number, data["symbol"]))
        return deals_of(data)

    return router
