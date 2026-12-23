"""Dividends of one stock: its history, growth, payout ratios, a sustainability score, dates and expected income.

The score is a rule of thumb made of a few checks, all listed on the page. It isn't a forecast.
"""
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from corporate_actions import fetch_flows, fetch_payments
from earnings import fetch_statements
from performance import MARKET_TIME
from stock import FUNDS, company
from suggest import num
from upcoming import fetch_calendar, forecast, payments_a_year, remember, split_one_offs
from valuation import clean

SAME = 0.005             # a change smaller than this is rounding, for example after a split
RECORD_YEARS = 10        # without a cut, for the full score
MIN_WEIGHT = 50          # points of checks that must be possible before there is a score
LEVELS = ((75, "Looks well covered"), (50, "Covered, with weak spots"), (0, "At risk of a cut"))


# ------------------------------------------------------------------ history
def by_year(regular, special):
    """[{year, regular, special, count, last}, ...], oldest first, with every year in between."""
    if not regular and not special:
        return []
    days = [d.year for d, _ in (*regular, *special)]
    rows = {y: {"year": y, "regular": 0, "special": 0, "count": 0, "last": None} for y in range(min(days), max(days) + 1)}
    for d, a in regular:
        rows[d.year]["regular"] += a
        rows[d.year]["count"] += 1
        rows[d.year]["last"] = a
    for d, a in special:
        rows[d.year]["special"] += a
    return list(rows.values())


def growth_rate(regular, years, today):
    """The yearly growth of the dividend over some years, or None if the payments can't be compared.

    It compares the latest year of payments with the same number of payments that many years earlier. Calendar years would
    be off for the many companies whose January payment sometimes falls in December.
    """
    if len(regular) < 2:
        return None
    n = payments_a_year(regular)
    if len(regular) < n * (years + 1) or (today - regular[-1][0]).days > 365 / n * 1.5 + 15:
        return None
    then = regular[len(regular) - n * (years + 1):len(regular) - n * years]
    if abs((regular[-1][0] - then[-1][0]).days - 365.25 * years) > max(45, 365 / n / 2):
        return None    # it paid more or less often at the time
    old = sum(a for _, a in then)
    return (sum(a for _, a in regular[-n:]) / old) ** (1 / years) - 1


def record(regular, today):
    """Years in a row with a raise and without a cut, up to now, and the year of the last cut.

    Each year's last payment is compared with the one a year before. A year without a payment is a cut.
    """
    result = {"raises": 0, "no_cut": 0, "last_cut": None, "since": regular[0][0].year if regular else None}
    if not regular:
        return result
    last = {}
    for d, a in regular:
        last[d.year] = a
    raising = True
    end = today.year if today.year in last else today.year - 1    # this year's first payment may still come
    if end not in last:    # it stopped
        return {**result, "last_cut": max(last) + 1}
    for year in range(end, regular[0][0].year, -1):
        now, before = last.get(year, 0), last.get(year - 1, 0)
        if now < before * (1 - SAME):
            result["last_cut"] = year
            break
        if raising and now > before * (1 + SAME):
            result["raises"] += 1
        elif year != today.year:    # there may still be a raise this year
            raising = False
        result["no_cut"] += 1
    return result


# ------------------------------------------------------------------ payout
def payout_rows(flows, statements):
    """What part of profit and free cash flow went to dividends: the past 12 months if known, then each fiscal year, newest first."""
    def merge(kind):
        profits = {r["end"]: r["profit"] for r in statements.get(kind, [])}
        return [{**r, "profit": profits.get(r["end"])} for r in flows.get(kind, [])]

    def row(label, end, r):
        ratio = lambda part: r["dividends"] / part if r["dividends"] is not None and part is not None and part > 0 else None
        return {"label": label, "end": end.isoformat(), **{k: r[k] for k in ("dividends", "profit", "free", "operating")},
                "of_profit": ratio(r["profit"]), "of_free": ratio(r["free"]), "of_operating": ratio(r["operating"])}

    years = [row("year", y["end"], y) for y in merge("years") if y["dividends"] is not None]
    last = merge("quarters")[-4:]
    if len(last) == 4 and 260 <= (last[-1]["end"] - last[0]["end"]).days <= 290 and (not years or last[-1]["end"].isoformat() > years[-1]["end"]):
        total = {k: sum(q[k] for q in last) if all(q[k] is not None for q in last) else None for k in ("dividends", "profit", "free", "operating")}
        if total["dividends"] is not None:
            years.append(row("12 months", last[-1]["end"], total))
    return years[::-1]


def scale(value, best, worst):
    """1 at best or better, 0 at worst or beyond, and in between on a straight line."""
    return min(max((worst - value) / (worst - best), 0), 1)


def pct(x):
    return f"{x * 100:.0f}%"


def sustainability(payouts, past, info, profits):
    """A score from 0 to 100, its label and every check behind it. The score is None if too little is known.

    payouts: payout_rows'. past: record's. profits: of each fiscal year, oldest first.
    """
    checks = []
    sector, now = info.get("sector"), payouts[0] if payouts else None
    bank, property_owner = sector == "Financial Services", sector == "Real Estate"

    def check(name, points, share, found, rule):
        checks.append({"name": name, "points": points, "got": None if share is None else points * share, "found": found, "rule": rule})

    def cover(name, amount, ratio, best, worst, rule):
        if now is None or amount is None:
            return check(name, 25, None, "Not available", rule)
        if ratio is None:
            return check(name, 25, 0, "There was none, so it paid from savings or debt", rule)
        check(name, 25, scale(ratio, best, worst), f"{pct(ratio)} went to dividends", rule)

    if property_owner:    # their profit is lowered by the wear of buildings, which costs no cash
        cover("Paid from operating cash flow", now and now["operating"], now and now["of_operating"], 0.7, 1.1, "Full points up to 70%, none from 110%")
    else:
        cover("Paid from profit", now and now["profit"], now and now["of_profit"], 0.5, 1, "Full points up to 50%, none from 100%")
        if not bank:      # free cash flow and debt mean something else at a bank or insurer
            cover("Paid from free cash flow", now and now["free"], now and now["of_free"], 0.6, 1.1, "Full points up to 60%, none from 110%")
    if not bank:
        debt, cash, ebitda = num(info.get("totalDebt")), num(info.get("totalCash")), num(info.get("ebitda"))
        best, worst = (5, 9) if property_owner else (1.5, 5)
        rule = f"Debt minus cash, compared with yearly earnings before interest, tax and depreciation. Full points up to {best}×, none from {worst}×"
        if debt is None or ebitda is None:
            check("Debt", 20, None, "Not available", rule)
        elif ebitda <= 0:
            check("Debt", 20, 0, "Those earnings were negative", rule)
        else:
            times = (debt - (cash or 0)) / ebitda
            check("Debt", 20, scale(times, best, worst), f"{times:.1f}×" if times > 0 else "More cash than debt", rule)
    if past["since"] is not None:
        check("No cuts", 20, min(past["no_cut"] / RECORD_YEARS, 1), f"{past['no_cut']} year{'' if past['no_cut'] == 1 else 's'} in a row", f"Full points from {RECORD_YEARS} years")
    known = [p for p in profits if p is not None]
    rule = "The part of the last fiscal years with a profit"
    check("Steady profit", 10, sum(p > 0 for p in known) / len(known) if len(known) >= 3 else None,
          f"{sum(p > 0 for p in known)} of {len(known)} years" if len(known) >= 3 else "Not available", rule)

    usable = [c for c in checks if c["got"] is not None]
    weight = sum(c["points"] for c in usable)
    covered = any(c["name"].startswith("Paid from") for c in usable)
    if weight < MIN_WEIGHT - (15 if property_owner or bank else 0) or not covered:
        return {"score": None, "label": None, "checks": checks}
    score = round(sum(c["got"] for c in usable) / weight * 100)
    return {"score": score, "label": next(label for least, label in LEVELS if score >= least), "checks": checks}


# ------------------------------------------------------------------ projection
def project(price, a_year, per_share, shares, years, growth, price_growth):
    """Dividend income year by year, with every payment put back into the stock and with payments kept as cash.

    per_share: the dividends of the first year. The dividend grows once a year, the price a little with every payment.
    """
    rows, owned, kept = [], shares, 0
    for year in range(1, years + 1):
        each = per_share * (1 + growth) ** (year - 1) / a_year
        income = 0
        for payment in range(1, a_year + 1):
            now = price * (1 + price_growth) ** (year - 1 + payment / a_year)
            income += owned * each
            owned += owned * each / now
        kept += shares * each * a_year
        end = price * (1 + price_growth) ** year
        rows.append({"year": year, "shares": owned, "income": income, "value": owned * end,
                     "cash_income": shares * each * a_year, "cash_value": shares * end + kept})
    return rows


# ------------------------------------------------------------------ web
def dividend_center_router(portfolio):
    """portfolio: app.py's, passed in because app.py imports this file."""
    router = APIRouter()

    @router.get("/dividend_center.js")
    def script():
        return FileResponse(Path(__file__).parent / "dividend_center.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/dividend-center/{symbol}")
    def center(symbol: str):
        symbol = clean(symbol)
        found, checked = remember(("all payments", symbol), lambda: fetch_payments(symbol))
        if found is None:
            raise HTTPException(502, f"Yahoo has no prices for {symbol} right now. Check the ticker, or try again in 15 minutes.")
        if found["currency"] != "USD":
            raise HTTPException(400, "Only USD stocks are supported for now")
        info = company(symbol) or {}
        fund = info.get("quoteType") in FUNDS
        today = datetime.now(MARKET_TIME).date()
        regular, special = split_one_offs(found["dividends"])
        result = {"symbol": symbol, "name": info.get("longName") or symbol, "fund": fund, "price": found["price"], "price_date": found["price_date"].isoformat(),
                  "checked_at": checked, "today": today.isoformat(), "currency": info.get("financialCurrency") or "USD", "pays": bool(found["dividends"])}
        if not found["dividends"]:
            return result
        dates = statements = flows = None
        times = [checked]
        if not fund:
            dates, _ = remember(("calendar", symbol), lambda: fetch_calendar(symbol))
            statements, at = remember(("statements", symbol), lambda: fetch_statements(symbol))
            flows, flows_at = remember(("cash flows", symbol), lambda: fetch_flows(symbol))
            times += [at, flows_at]
        past = record(regular, today)
        expected = forecast(found["dividends"], fund, (dates or {}).get("Ex-Dividend Date"), today)
        income = sum(p["amount"] for p in expected["payments"])
        payouts = payout_rows(flows or {}, statements or {})
        year_ago = today - timedelta(days=365)
        held = None
        try:
            held = next((h["qty"] for h in portfolio()["holdings"] if h["symbol"] == symbol), 0)
        except HTTPException:
            pass    # the rest doesn't need your holdings
        return {**result, "checked_at": min(t for t in times if t), "held": held, "expected": expected, "per_share": income,
                "yield": income / found["price"], "paid_past_year": sum(a for d, a in found["dividends"] if d > year_ago),
                "growth": {n: growth_rate(regular, n, today) for n in (1, 3, 5, 10)}, "record": past, "years": by_year(regular, special),
                "payments": [{"date": d.isoformat(), "amount": a, "special": (d, a) in special} for d, a in reversed(found["dividends"])],
                "payouts": payouts, "statements_missing": not fund and (statements is None or flows is None),
                # A stock that has stopped paying has no dividend left to score
                "score": None if fund or not income else sustainability(payouts, past, info, [y["profit"] for y in (statements or {}).get("years", [])])}

    @router.get("/api/dividend-projection")
    def projection(price: float = Query(gt=0, le=1e7), a_year: int = Query(ge=1, le=52), per_share: float = Query(gt=0, le=1e6),
                   shares: float = Query(gt=0, le=1e9), years: int = Query(10, ge=1, le=40),
                   growth: float = Query(0, ge=-50, le=50), price_growth: float = Query(0, ge=-50, le=50)):
        """growth and price_growth: percent a year."""
        return project(price, a_year, per_share, shares, years, growth / 100, price_growth / 100)

    return router
