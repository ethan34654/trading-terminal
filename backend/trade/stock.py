"""One stock's details: its price over the past year, financial ratios, and what the company does.

Every number comes with the period it covers. A number Yahoo doesn't have comes back as None with the reason, never as zero.
"""
import time
from datetime import datetime, timedelta, timezone

import yfinance as yf

from backend.common.currencies import SMALL_UNITS
from backend.common.shared import num, written

COMPANY_SECONDS = 3600    # company figures change once a quarter. Ratios still use the latest price.
FUNDS = ("ETF", "MUTUALFUND")
NO_FIGURE = "Yahoo has no figure for it"

cache = {}    # symbol -> (time, info)


def incomplete(info):
    """Whether Yahoo sent a company's prices but refused its statements, which it does at times. Asking again usually works."""
    return info["quoteType"] == "EQUITY" and "sector" not in info and "profitMargins" not in info


def company(symbol):
    """Yahoo's company data, or None if it doesn't answer."""
    hit = cache.get(symbol)
    if hit and time.time() - hit[0] < COMPANY_SECONDS:
        return hit[1]
    try:
        info = yf.Ticker(symbol).info or {}
        info["quoteType"]    # missing when Yahoo doesn't really answer
    except Exception:
        return None
    if not incomplete(info):
        cache[symbol] = (time.time(), info)
    return info


def fact(name, value, kind, period, missing=NO_FIGURE):
    """kind tells stock.js how to write the value: times, percent, money, big money, count or number."""
    return {"name": name, "value": value, "kind": kind, "period": period, "missing": None if value is not None else missing}


def over(a, b):
    return a / b if a is not None and b is not None and b > 0 else None


# ------------------------------------------------------------------ price
def price_facts(data):
    """data: a year of daily prices, adjusted for splits but not dividends."""
    price, first = float(data.Close.iloc[-1]), data.index[0]
    full_year = first <= data.index[-1] - timedelta(days=355)
    period = "Past year" if full_year else f"Since {written(first)}, the first price Yahoo has"
    volume = data.Volume.iloc[:-1].tail(63)    # today's isn't complete
    return [
        fact("Highest price", float(data.High.max()), "money", period),
        fact("Lowest price", float(data.Low.min()), "money", period),
        fact("Price change", price / float(data.Close.iloc[0]) - 1, "change", f"{period}, without dividends"),
        fact("Shares traded a day", float(volume.mean()) if len(volume) else None, "count",
             "Average of the past 3 months" if len(volume) == 63 else f"Average of the past {len(volume)} trading days"),
    ]


# ------------------------------------------------------------------ ratios
def dividend_facts(info, price, year):
    rate, paid = num(info.get("dividendRate")), num(info.get("trailingAnnualDividendRate"))
    none = "It paid no dividend in the past 12 months" if paid == 0 and not rate else NO_FIGURE
    return [
        fact("Dividend yield", over(rate or None, price), "percent", "Next 12 months if the current dividend continues, at the latest price", none),
        fact("Payout ratio", num(info.get("payoutRatio")) or None, "percent", f"Dividends as part of profit, {year}", none),
    ]


def company_groups(info, price):
    ended = num(info.get("mostRecentQuarter"))
    ended = written(datetime.fromtimestamp(ended, timezone.utc)) if ended else None
    year = f"12 months to {ended}" if ended else "past 12 months"
    quarter = f"Quarter to {ended}" if ended else "Latest quarter"
    at = f"at {ended}" if ended else "at the end of the latest quarter"

    get = lambda key: num(info.get(key))
    priced_in, units = SMALL_UNITS.get(info.get("currency"), (info.get("currency") or "USD", 1))
    quoted, cap = get("currentPrice"), get("marketCap")
    quoted = quoted / units if quoted else price
    value = cap / quoted * price if cap else None
    eps, ahead, book = get("trailingEps"), get("forwardEps"), get("bookValue")
    sales, profit, cash_flow = get("totalRevenue"), get("netIncomeToCommon"), get("freeCashflow")
    debt, ebitda, enterprise = get("totalDebt"), get("ebitda"), get("enterpriseValue")
    debt_to_equity = get("debtToEquity")

    pe = over(price, eps)
    pe_missing = "It made a loss, so there is no P/E" if eps is not None and eps <= 0 else NO_FIGURE
    if pe and value and profit and profit > 0 and not 1 / 1.4 < pe / (value / profit) < 1.4:
        # Right after a stock split, profit per share can still be in old shares. The stock ideas check for this too.
        pe, pe_missing = None, "Yahoo's profit per share and total profit don't match, so it can't be trusted"
    book_missing = "It owes more than it owns" if book is not None and book <= 0 else NO_FIGURE
    equity = over(debt * 100 if debt else None, debt_to_equity)
    if book and book > 0 and value and equity and not 1 / 3 < book * value / price / equity < 3:
        # Yahoo can give the book value of another share class, such as Berkshire's class A for a class B share
        book, book_missing = None, "Yahoo's book value per share doesn't match the company's total, so it can't be trusted"
    ebitda_missing = "Earnings before interest, tax and depreciation were negative" if ebitda is not None and ebitda <= 0 else NO_FIGURE

    priced = [
        fact("P/E", pe, "times", f"Price compared with profit per share, {year}", pe_missing),
        fact("Forward P/E", over(price, ahead), "times", "Price compared with the profit per share analysts expect for the next fiscal year",
             "Analysts expect a loss" if ahead is not None and ahead <= 0 else NO_FIGURE),
        fact("Price to sales", over(value, sales), "times", f"Market value compared with sales, {year}"),
        fact("Price to book", over(price, book), "times", f"Price compared with assets minus debts per share, {at}", book_missing),
        fact("EV/EBITDA", over(enterprise, ebitda), "times", f"Market value plus debt minus cash, compared with earnings before interest, tax and depreciation, {year}", ebitda_missing),
        fact("Free cash flow yield", over(cash_flow, value), "percent", f"Free cash flow as part of market value, {year}"),
    ]
    debts = [
        fact("Debt to equity", None if debt_to_equity is None or (book is not None and book <= 0) else debt_to_equity / 100, "times",
             f"Debt compared with assets minus debts, {at}", book_missing),
        fact("Debt to EBITDA", over(debt, ebitda), "times", f"Debt {at}, compared with earnings before interest, tax and depreciation, {year}", ebitda_missing),
        fact("Current ratio", get("currentRatio"), "times", f"Cash and what it is due within a year, compared with the bills it must pay within a year, {at}"),
    ]
    if info.get("sector") == "Financial Services":
        for f in (*priced, *debts):
            if f["name"] in ("EV/EBITDA", "Free cash flow yield", "Debt to EBITDA"):
                f.update(value=None, missing="Not a useful measure for most financial companies")
    reports_in = info.get("financialCurrency") or "USD"
    if reports_in != priced_in:
        # These mix a price in one currency with company figures in another
        for f in priced:
            f.update(value=None, missing=f"The company reports in {reports_in} and its price is in {priced_in}")

    return [
        {"name": "Value", "facts": [fact("Market value", value, "big money", "All its shares at the latest price"), *priced]},
        {"name": "Profit and growth", "facts": [
            fact("Gross margin", get("grossMargins") or None, "percent", f"Part of sales left after the cost of making what it sells, {year}"),
            fact("Profit margin", get("profitMargins"), "percent", f"Part of sales kept as profit, {year}"),
            fact("Return on equity", None if book is not None and book <= 0 else get("returnOnEquity"), "percent",
                 f"Profit compared with assets minus debts, {year}", book_missing),
            fact("Sales growth", get("revenueGrowth"), "change", f"{quarter}, against the same quarter a year earlier"),
            fact("Profit growth", get("earningsQuarterlyGrowth"), "change", f"{quarter}, against the same quarter a year earlier"),
        ]},
        {"name": "Debt", "facts": debts},
        {"name": "Dividends and price swings", "facts": [
            *dividend_facts(info, price, year),
            # In US dollars, Risk and beta below shows the same number
            *([] if info.get("currency") == "USD" else [fact("Beta", get("beta"), "number", "How much it moves with its home market, where 1 is the same. Past 5 years, by month")]),
        ]},
    ]


def fund_groups(info):
    expense = num(info.get("netExpenseRatio"))    # already in percent, unlike the rest
    return [{"name": "Fund", "facts": [
        fact("Money in the fund", num(info.get("totalAssets")), "big money", "Latest figure from Yahoo"),
        fact("Yearly fee", None if expense is None else expense / 100, "small percent", "Part of your money the fund takes each year, latest figure"),
        fact("Yield", num(info.get("yield")), "percent", "Income paid out, past 12 months"),
        fact("Beta", num(info.get("beta3Year")), "number", "How much it moves with its market, where 1 is the same. Past 3 years, by month"),
    ]}]


def details(symbol, data):
    """data: a year of daily prices, adjusted for splits but not dividends."""
    price = float(data.Close.iloc[-1])
    previous = float(data.Close.iloc[-2]) if len(data) > 1 else None
    info = company(symbol)
    groups = [{"name": "Price", "facts": price_facts(data)}]
    result = {"symbol": symbol, "name": symbol, "price": price, "price_date": written(data.index[-1]),
              "change": None if previous is None else price - previous,
              "percent": None if previous is None else price / previous - 1,
              "fund": False, "about": "", "kind": "", "company_missing": info is None, "groups": groups}
    if info is None:
        return result
    fund = info["quoteType"] in FUNDS
    if fund:
        groups += fund_groups(info)
    elif info["quoteType"] == "EQUITY":
        groups[:0] = company_groups(info, price)
    kind = [info.get("category"), info.get("fundFamily")] if fund else [info.get("sector"), info.get("industry")]
    return {**result, "name": info.get("longName") or info.get("shortName") or symbol, "fund": fund,
            "about": info.get("longBusinessSummary") or "", "kind": ", ".join(k for k in kind if k)}
