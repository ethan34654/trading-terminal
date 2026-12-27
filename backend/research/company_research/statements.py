"""Income statement, balance sheet and cash flow of one company, by year and by quarter, with ratios and comparisons.

Yahoo has about 4 years and 5 quarters. The SEC has a few main figures for much longer, for companies that file there.
"""
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import yfinance as yf
from fastapi import HTTPException

from backend.common.shared import num
from backend.news.upcoming import remember

from . import filings, sec
from .common import growth, head, open_company

# (key, name, Yahoo's names for it, how to write it, whether it's a total)
INCOME = [
    ("sales", "Revenue", ("Total Revenue", "Operating Revenue"), "money", True),
    ("cost", "Cost of revenue", ("Cost Of Revenue",), "money", False),
    ("gross", "Gross profit", ("Gross Profit",), "money", True),
    ("research", "Research and development", ("Research And Development",), "money", False),
    ("selling", "Selling, general and administrative", ("Selling General And Administration",), "money", False),
    ("operating_costs", "All operating expenses", ("Operating Expense",), "money", False),
    ("operating", "Operating income", ("Operating Income", "Total Operating Income As Reported"), "money", True),
    ("net_interest", "Interest earned minus interest paid", ("Net Interest Income",), "money", False),
    ("interest", "Interest expense", ("Interest Expense",), "money", False),
    ("pretax", "Income before tax", ("Pretax Income",), "money", False),
    ("tax", "Income tax", ("Tax Provision",), "money", False),
    ("profit", "Net income", ("Net Income Common Stockholders", "Net Income"), "money", True),
    ("eps", "Earnings per share, diluted", ("Diluted EPS",), "per share", False),
    ("shares", "Average shares, diluted", ("Diluted Average Shares",), "count", False),
]
BALANCE = [
    ("cash", "Cash and short-term investments", ("Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"), "money", False),
    ("receivables", "Receivables", ("Receivables", "Accounts Receivable"), "money", False),
    ("inventory", "Inventory", ("Inventory",), "money", False),
    ("current_assets", "Current assets", ("Current Assets",), "money", True),
    ("loans", "Loans to customers", ("Net Loan",), "money", False),
    ("property", "Property and equipment", ("Net PPE",), "money", False),
    ("investments", "Long-term investments", ("Investments And Advances",), "money", False),
    ("goodwill", "Goodwill and intangible assets", ("Goodwill And Other Intangible Assets",), "money", False),
    ("assets", "Total assets", ("Total Assets",), "money", True),
    ("payable", "Accounts payable", ("Accounts Payable",), "money", False),
    ("short_debt", "Debt due within a year", ("Current Debt And Capital Lease Obligation", "Current Debt"), "money", False),
    ("current_liabilities", "Current liabilities", ("Current Liabilities",), "money", True),
    ("long_debt", "Long-term debt", ("Long Term Debt And Capital Lease Obligation", "Long Term Debt"), "money", False),
    ("liabilities", "Total liabilities", ("Total Liabilities Net Minority Interest",), "money", True),
    ("retained", "Retained earnings", ("Retained Earnings",), "money", False),
    ("equity", "Shareholders' equity", ("Stockholders Equity", "Common Stock Equity"), "money", True),
]
CASH = [
    ("start_profit", "Net income", ("Net Income From Continuing Operations", "Net Income"), "money", False),
    ("depreciation", "Depreciation and amortization", ("Depreciation And Amortization", "Depreciation Amortization Depletion"), "money", False),
    ("stock_pay", "Pay in stock", ("Stock Based Compensation",), "money", False),
    ("working", "Change in working capital", ("Change In Working Capital",), "money", False),
    ("operating_cash", "Cash from operations", ("Operating Cash Flow",), "money", True),
    ("capex", "Capital expenditure", ("Capital Expenditure",), "money", False),
    ("acquisitions", "Businesses bought and sold", ("Net Business Purchase And Sale",), "money", False),
    ("investing", "Cash from investing", ("Investing Cash Flow",), "money", True),
    ("borrowed", "Debt taken on minus repaid", ("Net Issuance Payments Of Debt",), "money", False),
    ("buybacks", "Shares bought back", ("Repurchase Of Capital Stock",), "money", False),
    ("dividends", "Dividends paid", ("Cash Dividends Paid", "Common Stock Dividend Paid"), "money", False),
    ("financing", "Cash from financing", ("Financing Cash Flow",), "money", True),
    ("free_cash", "Free cash flow", ("Free Cash Flow",), "money", True),
]
PAID_OUT = ("capex", "buybacks", "dividends")    # always negative, so a larger outflow counts as growth
STATEMENTS = {
    "income": ("Income statement", INCOME, "sales", ("income_stmt", "quarterly_income_stmt")),
    "balance": ("Balance sheet", BALANCE, "assets", ("balance_sheet", "quarterly_balance_sheet")),
    "cash": ("Cash flow", CASH, "sales", ("cashflow", "quarterly_cashflow")),
}
SHOWN = {"years": 5, "quarters": 8}


# ------------------------------------------------------------------ data
def read(table, rows):
    """{end of the period: {key: value}} from one of yfinance's tables."""
    found = {}
    for end in table.columns:
        values = {key: next((v for l in labels if l in table.index and (v := num(table.at[l, end])) is not None), None)
                  for key, _, labels, _, _ in rows}
        if sum(v is not None for v in values.values()) >= 3:    # Yahoo's oldest column is often nearly empty
            found[pd.Timestamp(end).date()] = values
    return found


def fetch(symbol):
    ticker = yf.Ticker(symbol)
    wanted = [(name, span, attribute) for name, (_, _, _, attributes) in STATEMENTS.items()
              for span, attribute in zip(("years", "quarters"), attributes)]
    ticker.income_stmt    # the first request signs in, which the others then share
    with ThreadPoolExecutor(4) as pool:
        tables = list(pool.map(lambda w: getattr(ticker, w[2]), wanted))
    found = {"years": {}, "quarters": {}}
    for (name, span, _), table in zip(wanted, tables):
        found[span][name] = read(table, STATEMENTS[name][1])
    if not any(part for span in found.values() for part in span.values()):
        raise ValueError("no statements")
    return found


# ------------------------------------------------------------------ figures
def before(end, ends, low, high):
    """The period that ended between low and high days earlier, or None if Yahoo has no such period."""
    return next((e for e in ends if low <= (end - e).days <= high), None)


def over(a, b):
    return a / b if a is not None and b is not None and b > 0 else None


def change(key, new, old):
    return growth(-new, -old) if key in PAID_OUT and new is not None and old is not None else growth(new, old)


def lines(name, periods, sales, ends):
    """One statement as rows with a value for each period, its part of revenue or of total assets, and its growth."""
    _, rows, base, _ = STATEMENTS[name]
    result = []
    for key, label, _, kind, total in rows:
        values = [periods.get(e, {}).get(key) for e in ends]
        if all(v is None for v in values):
            continue
        bases = [(periods.get(e, {}).get("assets") if base == "assets" else sales.get(e)) for e in ends]

        def against(low, high):
            return [change(key, v, periods.get(before(e, periods, low, high), {}).get(key)) for e, v in zip(ends, values)]

        result.append({"key": key, "name": label, "kind": kind, "total": total, "values": values,
                       "part": [over(v, b) if kind == "money" else None for v, b in zip(values, bases)],
                       "year": against(350, 380), "quarter": against(80, 100)})
    return result


def ratios(income, balance, cash, ends, yearly, financial):
    """[{name, about, kind, values}, ...]. Returns on assets and equity need a whole year of profit."""
    def row(name, about, kind, work):
        values = [work(income.get(e, {}).get, balance.get(e, {}).get, cash.get(e, {}).get) for e in ends]
        return {"name": name, "about": about, "kind": kind, "values": values}

    found = [
        row("Gross margin", "Gross profit as part of revenue", "percent", lambda i, b, c: over(i("gross"), i("sales"))),
        row("Operating margin", "Operating income as part of revenue", "percent", lambda i, b, c: over(i("operating"), i("sales"))),
        row("Net margin", "Net income as part of revenue", "percent", lambda i, b, c: over(i("profit"), i("sales"))),
        row("Free cash flow margin", "Free cash flow as part of revenue", "percent", lambda i, b, c: over(c("free_cash"), i("sales"))),
        row("Current ratio", "Current assets compared with current liabilities", "times", lambda i, b, c: over(b("current_assets"), b("current_liabilities"))),
        row("Debt to equity", "All debt compared with shareholders' equity", "times",
            lambda i, b, c: over((b("short_debt") or 0) + b("long_debt"), b("equity")) if b("long_debt") is not None else None),
        row("Interest cover", "Operating income compared with interest expense", "times", lambda i, b, c: over(i("operating"), i("interest"))),
    ]
    if yearly:
        found += [
            row("Return on equity", "Net income compared with equity at the end of the year", "percent", lambda i, b, c: over(i("profit"), b("equity"))),
            row("Return on assets", "Net income compared with total assets at the end of the year", "percent", lambda i, b, c: over(i("profit"), b("assets"))),
            row("Asset turnover", "Revenue compared with total assets at the end of the year", "times", lambda i, b, c: over(i("sales"), b("assets"))),
        ]
    if financial:    # customers' money flows through a bank's cash and debt, so these say little
        found = [r for r in found if r["name"] not in ("Free cash flow margin", "Interest cover", "Debt to equity")]
    return [r for r in found if any(v is not None for v in r["values"])]


def span_report(parts, span, financial=False):
    """parts: {income, balance, cash}, each {end: {key: value}}"""
    ends = sorted({e for periods in parts.values() for e in periods}, reverse=True)[:SHOWN[span]]
    sales = {e: v.get("sales") for e, v in parts["income"].items()}
    return {"ends": [e.isoformat() for e in ends],
            "statements": [{"key": name, "name": STATEMENTS[name][0], "rows": lines(name, parts[name], sales, ends)} for name in STATEMENTS],
            "ratios": ratios(parts["income"], parts["balance"], parts["cash"], ends, span == "years", financial)}


def report(symbol: str):
    symbol, info = open_company(symbol)
    found, checked = remember(("all statements", symbol), lambda: fetch(symbol))
    if found is None:
        raise HTTPException(502, f"Yahoo has no financial statements for {symbol} right now. Check the ticker, or try again in 15 minutes.")
    financial = info.get("sector") == "Financial Services"
    return {**head(symbol, info, "Yahoo Finance", checked), "currency": info.get("financialCurrency"),
            "years": span_report(found["years"], "years", financial), "quarters": span_report(found["quarters"], "quarters", financial),
            "long": sec.long_history(symbol, filings.number_of(symbol)[0])}
