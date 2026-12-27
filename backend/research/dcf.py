"""DCF valuation for the trading app: value per share in bear, base and bull cases.

The method is ported from src/build_dcf_model.py in the equity-valuation-platform project:
unlevered free cash flow for 5 years plus a Gordon growth terminal value, discounted at WACC.
Statement figures are in $ millions and shares are in millions.

The value is as of today. The forecast starts at the end of the last fiscal year, but the cash made between then and the
latest balance sheet is already in that sheet, or went to the shareholders. So only the cash flows after it count, and each
is discounted for the time that is left until the end of its year.
"""
import time
from datetime import datetime

import pandas as pd
import yfinance as yf
from fastapi import APIRouter, HTTPException, Query

from backend.common.shared import add_script, clean, num
from backend.common.yahoo import with_todays_close
from backend.portfolio.performance import MARKET_TIME
from backend.trails import company as how, traced

MM = 1_000_000
N_PROJ = 5
RISK_FREE = 0.0475       # only used when the live 10-year US Treasury yield is unavailable
EQUITY_PREMIUM = 0.05
LOWEST_DISCOUNT = 0.06   # of an automatic discount rate. Closer to the growth after year 5, the value has no ceiling
NWC = 0.02               # working capital as a share of each year's extra revenue
METHOD = 2               # goes up when the way of valuing changes, so that alerts don't take that for news about the company
TERM_CAPEX = 1.10        # final-year capex relative to D&A
CACHE_SECONDS = 900
GRID_STEP = 0.005        # between neighbouring rates in the sensitivity table

# our name -> yfinance row labels (first match wins)
INCOME = {
    "revenue": ["Total Revenue", "Operating Revenue"],
    "operating_income": ["Operating Income"],
    "pretax_income": ["Pretax Income"],
    "net_income": ["Net Income", "Net Income Common Stockholders"],
    "interest_expense": ["Interest Expense"],
}
BALANCE = {
    "cash": ["Cash And Cash Equivalents"],
    # includes short-term investments, which the Excel models leave out
    "cash_and_investments": ["Cash Cash Equivalents And Short Term Investments"],
    "total_debt": ["Total Debt"],
    "shares": ["Ordinary Shares Number", "Share Issued"],
    "equity": ["Common Stock Equity", "Stockholders Equity"],
    "minority": ["Minority Interest"],    # what others own of the company's subsidiaries
    "preferred": ["Preferred Stock Equity", "Preferred Stock"],
    "receivables": ["Receivables", "Accounts Receivable"],
    "later_receivables": ["Non Current Accounts Receivable"],
}
SHEET = ("cash", "cash_and_investments", "total_debt", "minority", "preferred")    # what the DCF takes from the newest balance sheet
CASHFLOW = {
    "capex": ["Capital Expenditure"],
    "da": ["Depreciation And Amortization", "Depreciation Amortization Depletion"],
}
NAMES = {"revenue": "revenue", "operating_income": "operating income", "capex": "capital expenditure",
         "da": "depreciation and amortization", "cash": "cash", "total_debt": "total debt"}

router = APIRouter()
cache = {}


def rnd(x, step):
    return round(round(x / step) * step, 4)


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


# ------------------------------------------------------------------ data
def in_millions(df, period, labels):
    found = [num(df.at[label, period]) for label in labels if label in df.index and period in df.columns]
    value = next((v for v in found if v is not None), None)
    return None if value is None else value / MM


def read_years(income, balance, cashflow):
    """Last 5 fiscal years that have revenue, oldest first. A new year waits until its balance sheet is out too."""
    years = []
    for period in sorted(income.columns)[::-1]:
        year = {"period_end": pd.Timestamp(period).date().isoformat()}
        for df, fields in ((income, INCOME), (balance, BALANCE), (cashflow, CASHFLOW)):
            for key, labels in fields.items():
                year[key] = in_millions(df, period, labels)
        if year["revenue"]:
            years.append(year)
    if len(years) > 1 and not years[0]["shares"] and years[1]["shares"]:
        years = years[1:]
    return years[:5][::-1]


def latest_sheet(year, quarters):
    """What the company has and owes, from the newest balance sheet. year: the last fiscal year. quarters: yfinance's table.

    A quarter that lacks the cash or the debt that the annual report has is skipped.
    """
    for period in sorted(quarters.columns)[::-1]:
        day = pd.Timestamp(period).date().isoformat()
        if day <= year["period_end"]:
            break
        found = {key: in_millions(quarters, period, BALANCE[key]) for key in SHEET}
        if all(found[key] is not None or year[key] is None for key in ("cash", "cash_and_investments", "total_debt")):
            for key in ("minority", "preferred"):    # nobody has to list them in a quarter
                found[key] = year[key] if found[key] is None else found[key]
            return {"day": day, **found}
    return {"day": year["period_end"], **{key: year[key] for key in SHEET}}


def shares_today(cap, quoted, reported):
    """Millions of shares of the kind that is quoted, so that they fit the price.

    An annual report can count other ones: Berkshire's counts class A shares, BP's the shares in London of which 6 make
    one in New York, and one from before a stock split counts old shares. Then today's market value tells the number.
    """
    if not cap or not quoted:
        return reported
    now = cap / quoted / MM
    return reported if reported and 0.8 < now / reported < 1.25 else now


def lends(sector, last):
    """Whether much of the company's debt pays for loans to its customers, as at Ford, Caterpillar and Deere."""
    owed = (last["receivables"] or 0) + (last["later_receivables"] or 0)
    debt = last["total_debt"] or 0
    return sector in ("Consumer Cyclical", "Industrials") and owed > 0.3 * last["revenue"] and owed > 0.6 * debt and debt > 0.5 * last["revenue"]


NO_DCF = {
    "bank": "A DCF doesn't work for banks, because their free cash flow isn't meaningful",
    "insurer": ("A DCF doesn't work for insurers, because much of the cash they hold is set aside for claims. "
                "Residual income and comparable companies suit them better"),
    "property": ("A DCF doesn't work for real estate trusts, because they pay for new buildings with new debt and shares, "
                 "and count a yearly loss in value that buildings rarely have. "
                 "The Alternatives tab values them by their funds from operations instead"),
    "lender": ("A DCF doesn't work for this company, because much of its debt pays for loans to its customers. "
               "The DCF would subtract that debt without counting the loans, so the value would be far too low"),
    "no operating income": ("Yahoo has no operating income for it, which is usual for lenders and investment firms. "
                            "A DCF can't be worked out without it"),
}


def special(data):
    """What makes the company's debt or cash flow unlike an ordinary company's: a key of NO_DCF, or None."""
    industry = (data["industry"] or "").lower()
    if "bank" in industry:
        return "bank"
    if "insurance" in industry and "brokers" not in industry:
        return "insurer"
    if "reit" in industry.replace("-", " ").replace("—", " ").split():
        return "property"
    if data["lends"]:
        return "lender"
    return "no operating income" if data["years"][-1]["operating_income"] is None else None


def unsuitable(data):
    """Why a DCF can't value this kind of company, or None."""
    return NO_DCF.get(special(data))


def tax_rate(last):
    """The part of profit that went to tax in the company's last year, kept between 12% and 28%, or 21% if it isn't known."""
    pretax, net = last["pretax_income"], last["net_income"]
    return clamp(rnd(1 - net / pretax, 0.005), 0.12, 0.28) if net is not None and pretax else 0.21


def reported(symbol):
    """The company's annual figures in the currency it reports in, whether a DCF suits it or not."""
    hit = cache.get(symbol)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        ticker = yf.Ticker(symbol)
        info = ticker.info or {}
        years = read_years(ticker.income_stmt, ticker.balance_sheet, ticker.cashflow)
        sheet = latest_sheet(years[-1], ticker.quarterly_balance_sheet) if years else None
    except Exception:
        raise HTTPException(502, "Company data unavailable, try again shortly")
    price = num(info.get("currentPrice")) or num(info.get("regularMarketPrice"))
    if not price:
        raise HTTPException(404, f"No data for {symbol}")
    data = {
        "in_usd": info.get("currency") == "USD" and info.get("financialCurrency", "USD") == "USD",
        "symbol": symbol, "name": info.get("longName") or symbol, "sector": info.get("sector"), "industry": info.get("industry"),
        "price": price, "beta": num(info.get("beta")), "years": years, "sheet": sheet,
        "shares": shares_today(num(info.get("marketCap")), price, years[-1]["shares"]) if years else None,
        "lends": bool(years) and lends(info.get("sector"), years[-1]),
    }
    cache[symbol] = (time.time(), data)
    return data


def statements(symbol):
    """The same, for companies that trade and report in US dollars. The others are refused."""
    data = reported(symbol)
    if not data["in_usd"]:
        raise HTTPException(400, "Only companies that trade and report in USD are supported for now")
    return data


def load(symbol):
    data = statements(symbol)
    years = data["years"]
    if years and (why := unsuitable(data)):
        raise HTTPException(400, why)
    if len(years) < 3:
        raise HTTPException(400, f"{symbol} has {len(years)} years of revenue data, and a DCF needs at least 3")
    if not data["shares"]:
        raise HTTPException(400, f"Yahoo has no share count for {symbol}, so there is no value per share")
    return data


def latest_price(symbol):
    """Never cached, so the DCF moves with the chart while load() remembers the financial statements."""
    try:
        ticker = yf.Ticker(symbol)
        return float(with_todays_close(ticker, ticker.history(period="5d", auto_adjust=False))["Close"].dropna().iloc[-1])
    except Exception:
        raise HTTPException(502, "Price data unavailable, try again shortly")


def treasury_yield():
    """Latest 10-year US Treasury yield and its date. The date is None when RISK_FREE stands in."""
    hit = cache.get("^TNX")
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        close = yf.Ticker("^TNX").history(period="5d")["Close"].dropna()
        rate, day = float(close.iloc[-1]) / 100, close.index[-1].date().isoformat()
    except Exception:
        return RISK_FREE, None
    if not 0 < rate < 0.20:
        return RISK_FREE, None
    cache["^TNX"] = (time.time(), (rate, day))
    return rate, day


# ------------------------------------------------------------------ model
def today():
    return datetime.now(MARKET_TIME).date().isoformat()


def years_between(start, end):
    return (pd.Timestamp(end) - pd.Timestamp(start)).days / 365.25


def assumptions(data, risk_free, growth=None, discount=None, terminal=None):
    """Starting assumptions from the company's own history, with the user's numbers on top."""
    years = data["years"]
    last = years[-1]
    revenue = last["revenue"]

    if growth is None:
        span = min(3, len(years) - 1)
        cagr = (revenue / years[-1 - span]["revenue"]) ** (1 / span) - 1
        growth = clamp(rnd(cagr, 0.005), 0.03, 0.20)
    end = min(growth, 0.05)
    base = [growth] + [rnd(growth + (end - growth) * i / (N_PROJ - 1), 0.005) for i in range(1, N_PROJ)]
    terminal = 0.025 if terminal is None else terminal

    margin = last["operating_income"] / revenue
    # A year's change in the bear and bull cases. Half a point is little for Microsoft, but a third of what a drug wholesaler earns
    step = min(0.005, 0.05 * abs(margin))
    tax = tax_rate(last)
    da = rnd(last["da"] / revenue, 0.005) if last["da"] else 0.04
    spend = [abs(y["capex"]) / y["revenue"] for y in years[-2:] if y["capex"] is not None]
    capex = rnd(sum(spend) / len(spend), 0.005) if spend else 0.05

    debt_cost = 0.05
    if last["interest_expense"] and last["total_debt"]:
        debt_cost = clamp(rnd(abs(last["interest_expense"]) / last["total_debt"], 0.005), 0.03, 0.08)
    beta = 1.0 if data["beta"] is None else data["beta"]
    equity_cost = risk_free + beta * EQUITY_PREMIUM
    equity, debt = data["price"] * data["shares"], data["sheet"]["total_debt"] or 0
    wacc = (equity * equity_cost + debt * debt_cost * (1 - tax)) / (equity + debt)

    return {
        "growth": {
            "bear": [round(g - 0.03, 4) if g < 0 else max(round(g - 0.03, 4), 0.0) for g in base],
            "base": base,
            "bull": [round(g + 0.02, 4) for g in base],
        },
        "margin": {
            "bear": [rnd(margin - step * (i + 1), 0.001) for i in range(N_PROJ)],
            "base": [rnd(margin, 0.001)] * N_PROJ,
            "bull": [rnd(margin + step * (i + 1), 0.001) for i in range(N_PROJ)],
        },
        "terminal": {"bear": terminal - 0.005, "base": terminal, "bull": terminal + 0.005},
        "discount": max(wacc, LOWEST_DISCOUNT) if discount is None else discount,
        "wacc": wacc, "raised_from": wacc if discount is None and wacc < LOWEST_DISCOUNT else None,
        "tax": tax, "da": da, "capex": capex, "beta": beta, "equity_cost": equity_cost, "debt_cost": debt_cost,
        "risk_free": risk_free,
    }


def cash_of(sheet):
    return sheet["cash_and_investments"] or sheet["cash"] or 0


def others_part(sheet):
    """What belongs to other owners: minority interest in subsidiaries, and preferred shares. Both at their value in the books."""
    return max(sheet["minority"] or 0, 0) + max(sheet["preferred"] or 0, 0)


def value(data, a, case):
    """Discount one case to today. Value per share is None when growth forever reaches the discount rate.

    Each row has the part of the year's cash flow that comes after the balance sheet, and the years from today to its end.
    """
    last, sheet = data["years"][-1], data["sheet"]
    rate, g_end = a["discount"], a["terminal"][case]
    reported, passed = years_between(last["period_end"], sheet["day"]), years_between(last["period_end"], today())
    final_capex = a["da"] * TERM_CAPEX

    def cash_flow(revenue, previous, margin, capex):
        return revenue * (margin * (1 - a["tax"]) + a["da"] - capex) - NWC * (revenue - previous)

    revenue, pv, rows = last["revenue"], 0, []
    for i in range(N_PROJ):
        previous, revenue = revenue, revenue * (1 + a["growth"][case][i])
        capex = a["capex"] + (final_capex - a["capex"]) * (i + 1) / N_PROJ
        fcf = cash_flow(revenue, previous, a["margin"][case][i], capex)
        part, wait = clamp(i + 1 - reported, 0, 1), i + 1 - passed
        pv += fcf * part / (1 + rate) ** wait
        rows.append({"year": int(last["period_end"][:4]) + i + 1, "growth": a["growth"][case][i],
                     "margin": a["margin"][case][i], "revenue": revenue, "fcf": fcf, "part": part, "wait": wait})

    out = {"case": case, "terminal": g_end, "rows": rows, "value": None, "upside": None, "terminal_share": None}
    if rate > g_end:
        fcf = cash_flow(revenue * (1 + g_end), revenue, a["margin"][case][-1], final_capex)
        pv_terminal = fcf / (rate - g_end) / (1 + rate) ** (N_PROJ - passed)
        enterprise = pv + pv_terminal
        out["value"] = (enterprise - (sheet["total_debt"] or 0) + cash_of(sheet) - others_part(sheet)) / data["shares"]
        out["upside"] = out["value"] / data["price"] - 1
        out["terminal_share"] = pv_terminal / enterprise if enterprise > 0 else None
    return out


def sensitivity(data, a):
    """Base case value per share at nearby discount rates (rows) and terminal growth rates (columns)."""
    def nearby(rate):
        return [round(rate + i * GRID_STEP, 10) for i in range(-2, 3)]

    def cell(discount, terminal):
        if discount <= 0:
            return {"value": None, "upside": None}
        out = value(data, {**a, "discount": discount, "terminal": {"base": terminal}}, "base")
        return {"value": out["value"], "upside": out["upside"]}

    discounts, terminals = nearby(a["discount"]), nearby(a["terminal"]["base"])
    return {"discounts": discounts, "terminals": terminals,
            "cells": [[cell(d, t) for t in terminals] for d in discounts]}


def warnings(data, a, cases, yield_date):
    last = data["years"][-1]
    found = []
    if yield_date is None:
        found.append(f"Today's Treasury yield is unavailable, so the automatic discount rate uses {RISK_FREE:.2%} instead.")
    missing = [name for key, name in NAMES.items()
               if last[key] is None and not (key == "cash" and last["cash_and_investments"])]
    if missing:
        found.append(f"Yahoo has no latest-year {', '.join(missing)}, so this uses stand-in numbers. Don't rely on it.")
    if data["beta"] is None:
        found.append("Yahoo has no beta for this stock, so the discount rate assumes 1.0.")
    if data["sector"] == "Financial Services":
        found.append("This is a financial company. A DCF is usually a poor fit for lenders and insurers.")
    if a["raised_from"] is not None:
        found.append(f"The stock's low beta and the company's debt would give a discount rate of {a['raised_from']:.1%}. The automatic rate is never below "
                     f"{LOWEST_DISCOUNT:.0%}, because the value grows without limit as the rate nears the growth after year 5.")
    if last["shares"] and data["shares"] != last["shares"]:
        found.append(f"The last annual report counts {last['shares']:,.1f} million shares, but today's market value and price mean {data['shares']:,.1f} million. "
                     "That happens with several share classes, foreign shares or a stock split. The value per share uses today's number.")
    if any(c["value"] is None for c in cases):
        found.append("The discount rate must be higher than terminal growth. Cases where it isn't show n/a.")
    if any(c["value"] is not None and c["value"] <= 0 for c in cases):
        found.append("At least one case has a value of zero or less, so this model doesn't suit the company's current results.")
    base = next(c for c in cases if c["case"] == "base")
    if base["terminal_share"] and base["terminal_share"] > 0.85:
        found.append("Over 85% of the base value comes from the years after year 5, so it depends heavily on terminal growth.")
    if a["terminal"]["base"] > a["risk_free"]:
        found.append(f"Terminal growth above the {a['risk_free']:.2%} risk-free rate is hard to defend.")
    return found


# ------------------------------------------------------------------ routes
add_script(router, "research/dcf.js")


@router.get("/api/dcf/{symbol}")
@traced(how.dcf)
def dcf(
    symbol: str,
    growth: float | None = Query(None, ge=-50, le=100),
    discount: float | None = Query(None, gt=0, le=50),
    terminal: float | None = Query(None, ge=-5, le=10),
):
    """growth, discount and terminal are percentages. Leave one out to use the model's own number."""
    symbol = clean(symbol)
    data = {**load(symbol), "price": latest_price(symbol)}
    risk_free, yield_date = treasury_yield()
    a = assumptions(data, risk_free, *(None if x is None else x / 100 for x in (growth, discount, terminal)))
    cases = [value(data, a, case) for case in ("bear", "base", "bull")]
    last, sheet = data["years"][-1], data["sheet"]
    return {
        "symbol": symbol, "name": data["name"], "price": data["price"], "fiscal_year_end": last["period_end"], "sheet_day": sheet["day"], "today": today(),
        "inputs": {"growth": a["growth"]["base"][0], "discount": a["discount"], "terminal": a["terminal"]["base"]},
        "assumptions": {k: a[k] for k in ("tax", "da", "capex", "beta", "equity_cost", "debt_cost", "risk_free")},
        # The rest of what the values were worked out from, in millions. trails.company shows it
        "basis": {"revenue": last["revenue"], "debt": sheet["total_debt"] or 0, "cash": cash_of(sheet), "others": others_part(sheet), "shares": data["shares"], "wacc": a["wacc"],
                  "typed": discount is not None, "premium": EQUITY_PREMIUM, "lowest": LOWEST_DISCOUNT, "stand_in": RISK_FREE, "capex_ratio": TERM_CAPEX},
        "yield_date": yield_date,
        "includes_investments": bool(sheet["cash_and_investments"]),
        "cases": cases, "sensitivity": sensitivity(data, a), "warnings": warnings(data, a, cases, yield_date),
    }
