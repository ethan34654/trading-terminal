"""Real estate: what US real estate funds (REITs) cost and earn, the housing market, and how much of your money is in property.

A REIT owns buildings, or lends to people who do, and pays out most of its profit. Ordinary profit says little about one,
because it counts a yearly loss in value (depreciation) that buildings rarely have. The industry uses funds from operations (FFO):

    FFO = profit for ordinary shareholders + depreciation - one-off gains and losses, such as those from selling buildings

Companies publish their own FFO in press releases, which no free source collects. This app works it out from the statements at
Yahoo, so it is an estimate and is named one everywhere. It leaves out depreciation inside joint ventures, which makes it too low for
the few REITs that own much that way. Mortgage REITs own loans and no buildings, so they get no FFO.

Every answer has the inputs of its numbers and, under "method", how they were worked out and where they come from.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from statistics import median
from urllib.parse import quote

import pandas as pd
import yfinance as yf
from fastapi import APIRouter, HTTPException

import currencies
import economy
import private_investments
import xray
from figures import SINCE, URL, Figures, series
from market import SPARK_STOCKS, changes, fetch_closes
from screener import MAX_PAGES, PAGE, fetch_page
from shared import add_script, clean, num
from stock import FUNDS, company, over
from upcoming import remember
from yahoo import finished_closes, get_json

log = logging.getLogger("uvicorn.error")

SECTOR = "Real Estate"
LEAST_VALUE = 1e9               # smaller REITs aren't in the table, but can be opened by ticker
LIST_SECONDS = 15 * 60          # how long the list with its prices is kept
CLOSES_SECONDS = 3 * 3600
OLD_DAYS = 480                  # a yearly report this old is no longer the latest
JOINT = 0.08                    # profit from joint ventures as a part of FFO, above which the page says that FFO is too low
APART = (0.65, 1.5)             # FFO is checked against earnings minus interest. Further apart than this, the page says it is unsure
# Yahoo's names for what a REIT owns -> ours. Self storage is among the warehouses there
KINDS = {"Healthcare Facilities": "Healthcare", "Industrial": "Warehouses and storage", "Retail": "Shops and malls", "Residential": "Housing", "Office": "Offices",
         "Hotel & Motel": "Hotels", "Specialty": "Towers, data centers and other", "Diversified": "Mixed", "Mortgage": "Mortgage lenders"}
LENDERS, OTHER_KIND, COMPANIES = "Mortgage lenders", "Other", "Property companies"
FIELDS = ["symbol", "longName", "shortName", "currency", "financialCurrency", "industry", "marketCap", "sharesOutstanding", "regularMarketPrice", "regularMarketTime",
          "dividendRate", "priceToBook", "averageDailyVolume3Month"]
FUND, MARKET = "VNQ", "SPY"     # all US REITs together, and the S&P 500

LINES = {"profit": "NetIncomeCommonStockholders", "depreciation": "ReconciledDepreciation", "one_off": "TotalUnusualItems", "joint": "EarningsLossesFromEquityInvestments",
         "earnings": "NormalizedEBITDA", "interest": "InterestExpense", "sales": "OperatingRevenue"}
BALANCE = {"debt": "TotalDebt", "cash": "CashAndCashEquivalents", "preferred": "PreferredStock", "shares": "OrdinarySharesNumber"}

METHOD = {
    "ffo": {"name": "Funds from operations (FFO), estimated", "how": "Profit for ordinary shareholders, plus depreciation, minus one-off gains and losses, over the past four reported quarters",
            "source": "Financial statements at Yahoo Finance", "kind": "estimate"},
    "p_ffo": {"name": "Price to FFO", "how": "The latest price divided by estimated FFO per share. FFO per share uses the shares there are today", "source": "Yahoo Finance", "kind": "estimate"},
    "yield": {"name": "Dividend yield", "how": "A year of dividends at the current rate, divided by the latest price", "source": "Yahoo Finance", "kind": "calculated"},
    "payout": {"name": "Paid out", "how": "A year of dividends at the current rate, divided by estimated FFO per share", "source": "Yahoo Finance", "kind": "estimate"},
    "property_yield": {"name": "Property yield", "how": "Earnings before interest, tax, depreciation and one-offs over the past four quarters, divided by market value plus debt and preferred shares minus cash. "
                       "Close to what the industry calls the implied cap rate, but lower, because the costs of running the company are taken off", "source": "Yahoo Finance", "kind": "estimate"},
    "debt_part": {"name": "Debt", "how": "Debt minus cash, as a part of market value plus debt and preferred shares minus cash", "source": "Yahoo Finance", "kind": "calculated"},
    "cover": {"name": "Interest cover", "how": "Earnings before interest, tax, depreciation and one-offs, divided by interest, over the past four quarters", "source": "Yahoo Finance", "kind": "calculated"},
    "growth": {"name": "FFO growth", "how": "Estimated FFO per share of the latest fiscal year against the year before, each with the average number of shares of its year", "source": "Yahoo Finance", "kind": "estimate"},
}

# FRED's name: (name, unit, source)
HOUSING = {
    "MORTGAGE30US": ("30-year mortgage rate, US", "percent", "Freddie Mac, through FRED"),
    "DGS10": ("10-year government bond, US", "percent", "Federal Reserve, through FRED"),
    "CSUSHPISA": ("US house prices", "index", "S&P Case-Shiller, through FRED"),
    "MSPUS": ("Middle price of a new house, US", "dollars", "US Census Bureau, through FRED"),
    "QUSR628BIS": ("US", "index", "Bank for International Settlements, through FRED"),
    "QCAR628BIS": ("Canada", "index", "Bank for International Settlements, through FRED"),
    "COMREPUSQ159N": ("US commercial property prices, change in a year", "percent", "Bank for International Settlements, through FRED"),
    "DRCRELEXFACBS": ("Late payments on commercial property loans, US", "percent", "Federal Reserve, through FRED"),
    "RRVRUSQ156N": ("Empty rental homes, US", "percent", "US Census Bureau, through FRED"),
}
SINCE_YEARS = 20
DOWN_PAYMENT, LOAN_MONTHS = 0.2, 360


# ------------------------------------------------------------------ figures of one REIT
def kind_of(industry):
    """What a REIT owns, from Yahoo's industry such as "REIT—Retail" or "REIT - Retail". None for a company that isn't one."""
    text = (industry or "").replace("—", "-").strip()
    if not text.startswith("REIT"):
        return None
    return KINDS.get(text.removeprefix("REIT").strip(" -"), OTHER_KIND)


def ffo_of(line):
    """Estimated FFO, or None without a profit or depreciation. Yahoo leaves one-offs out when there were none."""
    if line.get("profit") is None or line.get("depreciation") is None:
        return None
    return line["profit"] + line["depreciation"] - (line.get("one_off") or 0)


def work_out(result, today):
    """The figures from Yahoo's answer: {"year": the past four quarters or None, "years": [...], "balance": the latest one}."""
    found = series(result)
    get = lambda period, name: found.get(f"{period}{name}") or {}

    def line(period, end):
        values = {key: get(period, name).get(end) for key, name in LINES.items()}
        return {"end": end, **values, "ffo": ffo_of(values)}

    ends = sorted(get("annual", LINES["profit"]))
    years = [{**line("annual", end), "shares": get("annual", BALANCE["shares"]).get(end)} for end in ends]
    rolling = [line("trailing", end) for end in sorted(get("trailing", LINES["profit"]))]
    whole = [y for y in rolling + years if y["ffo"] is not None and (today - date.fromisoformat(y["end"])).days <= OLD_DAYS]
    debts = [end for end in get("quarterly", BALANCE["debt"])]
    day = max(debts, default=None)
    balance = {"end": day, **{key: get("quarterly", name).get(day) for key, name in BALANCE.items()}} if day else None
    return {"year": max(whole, key=lambda y: y["end"], default=None), "years": years, "balance": balance}


TYPES = [f"{period}{name}" for period in ("annual", "trailing") for name in LINES.values()] + [f"quarterly{name}" for name in BALANCE.values()] + [f"annual{BALANCE['shares']}"]


def fetch(symbol):
    url = f"{URL}{quote(symbol)}?symbol={quote(symbol)}&type={','.join(TYPES)}&period1={SINCE}&period2={int(time.time()) + 86400}"
    return work_out(get_json(url)["timeseries"]["result"] or [], date.today())


def per_share_years(years):
    """[{"end", "ffo"}] per share. Shares are the average of the start and the end of the year, because REITs sell new ones all the time."""
    found = []
    for before, now in zip([None, *years], years):
        shares = [y["shares"] for y in (before, now) if y and y["shares"]]
        found.append({"end": now["end"], "ffo": now["ffo"] / (sum(shares) / len(shares)) if now["ffo"] is not None and now["shares"] else None})
    return found


def doubt(year):
    """Why the estimate may be off: "joint" for much property in joint ventures, "apart" if another way to get there disagrees, or None."""
    if year["ffo"] > 0 and abs(year["joint"] or 0) / year["ffo"] > JOINT:
        return "joint"
    if year["earnings"] is None:
        return None
    check = year["earnings"] - (year["interest"] or 0)
    return None if check > 0 and APART[0] <= year["ffo"] / check <= APART[1] else "apart"


def value_of(q, figures):
    """A line of the table. q: price, cap, shares and dividend. figures: work_out's or None."""
    kind, price, cap, paid = q["kind"], q["price"], q["cap"], q["dividend"]
    row = {**q, "yield": over(paid, price), "ffo": None, "p_ffo": None, "payout": None, "property_yield": None, "debt_part": None, "cover": None, "growth": None,
           "doubt": None, "until": None, "balance_day": None}
    if not figures or not q["comparable"]:
        return row
    year, balance = figures["year"], figures["balance"]
    whole = None
    if balance and cap and balance["debt"] is not None:
        owed = balance["debt"] - (balance["cash"] or 0)
        whole = cap + owed + (balance["preferred"] or 0)
        row.update(debt_part=over(owed, whole), balance_day=balance["end"])
    if year:
        row.update(until=year["end"], cover=over(year["earnings"], year["interest"]))
    if kind == LENDERS or not year:    # a lender's debt pays for its loans, so FFO and a property yield say nothing about it
        return {**row, "cover": None, "debt_part": None if kind == LENDERS else row["debt_part"]}
    row["ffo"] = over(year["ffo"], q["shares"])
    row.update(p_ffo=over(price, row["ffo"]), payout=over(paid, row["ffo"]), property_yield=over(year["earnings"], whole), doubt=doubt(year))
    yearly = [y["ffo"] for y in per_share_years(figures["years"])]
    if len(yearly) > 1 and None not in yearly[-2:] and yearly[-2] > 0 and yearly[-1] < 2 * yearly[-2]:    # after a very low year a percentage says nothing
        row["growth"] = yearly[-1] / yearly[-2] - 1
    return row


# ------------------------------------------------------------------ all of them
def listed(q):
    """What value_of needs of a stock in Yahoo's list, or None for one that isn't a REIT's ordinary shares."""
    kind, price, cap = kind_of(q.get("industry")), num(q.get("regularMarketPrice")), num(q.get("marketCap"))
    if not kind or not price or not cap or q.get("currency") != "USD" or "-P" in q["symbol"]:
        return None
    return {"symbol": q["symbol"], "name": q.get("longName") or q.get("shortName") or q["symbol"], "kind": kind, "price": price, "cap": cap, "shares": num(q.get("sharesOutstanding")),
            "dividend": num(q.get("dividendRate")), "currency": "USD", "comparable": q.get("financialCurrency") in (None, "USD"), "at": num(q.get("regularMarketTime")),
            "book": num(q.get("priceToBook")) or None}


def fetch_list():
    found = {}
    for page in range(MAX_PAGES):
        rows, total = fetch_page(SECTOR, page * PAGE, FIELDS)
        found.update((q["symbol"], listed(q)) for q in rows if q.get("symbol"))
        if not rows or (page + 1) * PAGE >= total:
            break
    found = {s: q for s, q in found.items() if q}
    if not found:
        raise ValueError("no REITs")
    return found


def reit_list():
    """{symbol: listed's answer}, or {} without an answer."""
    return remember(("REIT list", ""), fetch_list, LIST_SECONDS)[0] or {}


def fetch_moves(symbols):
    """{symbol: price change over each period}. A part that fails only leaves its own stocks out."""
    def part(some):
        try:
            return fetch_closes(some)
        except Exception as e:
            log.warning("Real estate: Yahoo didn't send some prices: %s", e)
            return {}
    parts = [symbols[i:i + SPARK_STOCKS] for i in range(0, len(symbols), SPARK_STOCKS)]
    with ThreadPoolExecutor(4) as pool:
        closes = {s: c for found in pool.map(part, parts) for s, c in found.items()}
    if not closes:
        raise ValueError("no prices")
    return {s: changes(c) for s, c in closes.items()}


def middle(rows, key):
    known = [r[key] for r in rows if r[key] is not None]
    return median(known) if known else None


def weighted(rows, key):
    """The average by market value, as a fund of them would have moved."""
    known = [r for r in rows if r[key] is not None]
    return sum(r["cap"] * r[key] for r in known) / sum(r["cap"] for r in known) if known else None


def by_kind(rows):
    found = []
    for kind in dict.fromkeys(r["kind"] for r in rows):
        own = [r for r in rows if r["kind"] == kind]
        found.append({"kind": kind, "count": len(own), "cap": sum(r["cap"] for r in own), **{k: weighted(own, k) for k in ("month", "ytd", "year")},
                      **{k: middle(own, k) for k in ("yield", "p_ffo", "property_yield", "debt_part", "payout", "growth", "book")}})
    return sorted(found, key=lambda k: -k["cap"])


def past_year(symbol):
    """How much a fund returned in a year with dividends, and up to which day. None if Yahoo doesn't answer."""
    closes = finished_closes(symbol, pd.Timestamp(date.today()) - pd.DateOffset(years=1, days=20))
    if closes is None:
        return None
    last = closes.index[-1]
    before = closes[closes.index <= last - pd.DateOffset(years=1)]
    return {"change": float(closes.iloc[-1] / before.iloc[-1] - 1), "day": last.strftime("%Y-%m-%d")} if len(before) else None


# ------------------------------------------------------------------ the housing market
def fetch_series(name):
    start = date.today().replace(day=1)
    rows = economy.read_fred(economy.ask(economy.FRED_URL.format(id=name, start=start.replace(year=start.year - SINCE_YEARS))).text)[name]
    if not rows:
        raise ValueError("no figures")
    return [[str(day), value] for day, value in rows]


def fred(name):
    return remember(("FRED", name), lambda: fetch_series(name))[0]


def year_before(rows):
    """The value a year before the last one, or None if there is a gap."""
    last = date.fromisoformat(rows[-1][0])
    found = [(abs((last - date.fromisoformat(d)).days - 365), v) for d, v in rows]
    gap, value = min(found)
    return value if gap <= 20 else None


def payment(price, rate):
    """What a new loan for a home costs each month: price without the down payment, over 30 years. rate: percent a year."""
    loan, monthly = price * (1 - DOWN_PAYMENT), rate / 1200
    return loan / LOAN_MONTHS if not monthly else loan * monthly / (1 - (1 + monthly) ** -LOAN_MONTHS)


def thin(rows):
    """One value a week from daily ones."""
    return rows[::5] + rows[-1:] if len(rows) > 2000 else rows


def housing():
    with ThreadPoolExecutor(5) as pool:
        found = dict(zip(HOUSING, pool.map(fred, HOUSING)))
    if not any(found.values()):
        raise HTTPException(502, "FRED didn't send any figures. Try again in 15 minutes")
    shown = {}
    for key, rows in found.items():
        if rows:
            name, unit, source = HOUSING[key]
            shown[key] = {"name": name, "unit": unit, "source": source, "now": rows[-1][1], "day": rows[-1][0], "before": year_before(rows), "rows": thin(rows)}
    home = None
    if "MSPUS" in shown and "MORTGAGE30US" in shown:
        price, rate = shown["MSPUS"], shown["MORTGAGE30US"]
        home = {"price": price["now"], "rate": rate["now"], "down": DOWN_PAYMENT, "payment": payment(price["now"], rate["now"]),
                "before": payment(price["before"], rate["before"]) if price["before"] and rate["before"] else None}
    return {"series": shown, "home": home, "missing": [HOUSING[k][0] for k, rows in found.items() if not rows]}


# ------------------------------------------------------------------ your own real estate
def inside_fund(symbol):
    """{"part": of the fund that is real estate, "companies": [{"symbol", "name", "part"}], ...}, or None if nobody says what it holds."""
    try:
        from look_through import sector_inside
    except ImportError:    # without the part of the app that opens funds, Yahoo's sectors and ten largest holdings have to do
        facts = xray.facts_for(symbol)
        if not facts or not facts["sectors"]:
            return None
        return {"part": facts["sectors"].get(SECTOR, 0), "companies": facts["companies"], "source": "Yahoo Finance", "date": None}
    return sector_inside(symbol, SECTOR)


def look_at(holding):
    """What of one holding is real estate: {"symbol", "value", "part", "fund", "kinds": {kind: part of the holding}}, or None if nobody knows."""
    symbol, facts = holding["symbol"], xray.facts_for(holding["symbol"])
    if facts is None:
        q = reit_list().get(symbol)    # another list of Yahoo's, which answers when its company data doesn't
        return q and {"symbol": symbol, "name": q["name"], "value": holding["value"], "fund": False, "part": 1, "kinds": {q["kind"]: 1}, "source": "Yahoo Finance", "date": None}
    row = {"symbol": symbol, "name": facts["name"], "value": holding["value"], "fund": facts["fund"], "part": 0, "kinds": {}, "source": "Yahoo Finance", "date": None}
    if not facts["fund"]:
        if facts["sector"] == SECTOR:
            kind = kind_of((company(symbol) or {}).get("industry")) or COMPANIES
            row.update(part=1, kinds={kind: 1})
        return row
    found = inside_fund(symbol)
    if found is None:
        return None
    known, kinds = reit_list() if found["part"] else {}, {}
    for c in found["companies"]:
        if q := known.get(c["symbol"]):
            kinds[q["kind"]] = kinds.get(q["kind"], 0) + c["part"]
    scale = min(1, found["part"] / sum(kinds.values())) if kinds else 1
    return {**row, "part": found["part"], "kinds": {k: p * scale for k, p in kinds.items()}, "source": found.get("source"), "date": found.get("date")}


UNSORTED, OWN = "In funds, kind not known", "Your own property"


def mine(account, own):
    """account: app.py's portfolio. own: private_investments.everything's rows."""
    holdings = account["holdings"]
    with ThreadPoolExecutor(4) as pool:
        looked = list(pool.map(look_at, holdings))
    rows, kinds = [], {}
    for h, r in zip(holdings, looked):
        if not r or r["part"] < 0.0005:
            continue
        amount = r["value"] * r["part"]
        rows.append({**{k: r[k] for k in ("symbol", "name", "value", "part", "source", "date")}, "where": "fund" if r["fund"] else "stock", "amount": amount})
        for kind, part in r["kinds"].items():
            kinds[kind] = kinds.get(kind, 0) + r["value"] * part
        left = amount - r["value"] * sum(r["kinds"].values())
        if left > amount * 0.005:
            kinds[UNSORTED] = kinds.get(UNSORTED, 0) + left
    private = sum(i["worth"] for i in own)
    for i in own:
        if i["kind"] == "property":
            rows.append({"symbol": None, "name": i["name"], "value": i["worth"], "part": 1, "where": "own", "amount": i["worth"], "source": "Entered by you", "date": i["day"],
                         "whole": i["value"] * i["rate"], "owed": i["owed"] * i["rate"]})
            kinds[OWN] = kinds.get(OWN, 0) + i["worth"]
    totals = {where: sum(r["amount"] for r in rows if r["where"] == where) for where in ("stock", "fund", "own")}
    return {"currency": account["currency"], "rows": sorted(rows, key=lambda r: -r["amount"]), "kinds": sorted(([k, v] for k, v in kinds.items()), key=lambda k: -k[1]), "totals": totals,
            "total": sum(totals.values()), "account": account["total"], "private": private, "everything": account["total"] + private,
            "unknown": [h["symbol"] for h, r in zip(holdings, looked) if r is None],
            "method": "Real estate stocks count in full, funds with the part that is in real estate, and your own property with what it is worth minus what you still owe on it. "
                      "The whole is your account plus your private investments."}


# ------------------------------------------------------------------ web
def real_estate_router(connect, portfolio):
    router = APIRouter()
    add_script(router, "real_estate.js")
    book = Figures(connect, lambda symbol: fetch(symbol), "reit_figures")

    def rows_for(quotes):
        figures, _ = book.get([q["symbol"] for q in quotes])
        return [value_of(q, figures.get(q["symbol"])) for q in quotes]

    @router.get("/api/reits")
    def overview():
        """Every US-listed REIT above a billion dollars, the middle of each kind, and how all of them did."""
        everyone = reit_list()
        if not everyone:
            raise HTTPException(502, "Yahoo's list of REITs is unavailable. Try again in 15 minutes")
        quotes = [q for q in everyone.values() if q["cap"] >= LEAST_VALUE]
        with ThreadPoolExecutor(5) as pool:
            moves = pool.submit(lambda: remember(("REIT prices", ""), lambda: fetch_moves([q["symbol"] for q in quotes]), CLOSES_SECONDS)[0] or {})
            rows, fund, stocks, bond = pool.submit(rows_for, quotes), pool.submit(past_year, FUND), pool.submit(past_year, MARKET), pool.submit(fred, "DGS10")
            rows, moves, fund, stocks, bond = (job.result() for job in (rows, moves, fund, stocks, bond))
        none = dict.fromkeys(("day", "month", "ytd", "year"))
        rows = sorted(({**r, **{k: moves.get(r["symbol"], none).get(k) for k in none}} for r in rows), key=lambda r: -r["cap"])
        owners = [r for r in rows if r["kind"] != LENDERS]
        return {"rows": rows, "kinds": by_kind(rows), "middle": {k: middle(owners, k) for k in ("yield", "p_ffo", "property_yield", "debt_part", "payout")},
                "fund": fund, "stocks": stocks, "bond": {"rate": bond[-1][1] / 100, "day": bond[-1][0]} if bond else None, "least": LEAST_VALUE,
                "at": max(r["at"] or 0 for r in rows), "missing": [r["symbol"] for r in rows if r["until"] is None and r["comparable"] and r["kind"] != LENDERS], "method": METHOD}

    @router.get("/api/reits/{symbol}")
    def one(symbol: str):
        """One REIT with the steps from its profit to its FFO, and its FFO and dividends over the years."""
        symbol = clean(symbol)
        q = reit_list().get(symbol)
        if not q:
            info = company(symbol)
            if info is None:
                raise HTTPException(502, "Yahoo didn't answer. Try again in a few minutes")
            kind, price = kind_of(info.get("industry")), num(info.get("currentPrice")) or num(info.get("regularMarketPrice"))
            if not kind or not price:
                raise HTTPException(400, f"{symbol} is a fund. The section ETFs and funds in Research shows what it holds" if info.get("quoteType") in FUNDS else f"Yahoo doesn't list {symbol} as a real estate investment trust (REIT)")
            currency = info.get("currency") or currencies.currency_of(symbol)
            q = {"symbol": symbol, "name": info.get("longName") or symbol, "kind": kind, "price": price, "cap": num(info.get("marketCap")), "shares": num(info.get("sharesOutstanding")),
                 "dividend": num(info.get("dividendRate")), "currency": currency, "comparable": currency == "USD" and info.get("financialCurrency") in (None, "USD"), "at": num(info.get("regularMarketTime")),
                 "book": num(info.get("priceToBook")) if info.get("financialCurrency") == currency else None}
        figures = book.get([symbol])[0].get(symbol) if q["comparable"] else None
        row = value_of(q, figures)
        year, balance = (figures or {}).get("year"), (figures or {}).get("balance")
        steps = None
        if year and row["ffo"] is not None:
            steps = [["Profit for ordinary shareholders", year["profit"]], ["Depreciation, added back", year["depreciation"]],
                     ["One-off gains and losses, taken out", -(year["one_off"] or 0)], ["Estimated FFO", year["ffo"]]]
        paid = remember(("REIT dividends", symbol), lambda: yf.Ticker(symbol).dividends)[0]
        by_year = {}
        if paid is not None:
            for day, amount in paid.items():
                by_year[day.year] = by_year.get(day.year, 0) + float(amount)
        years = [{**y, "paid": by_year.get(int(y["end"][:4]))} for y in per_share_years(figures["years"])] if figures and q["kind"] != LENDERS else []
        why = ("It reports by other rules or in another currency than US dollars, and those statements don't have what FFO needs" if not q["comparable"]
               else "Yahoo didn't send its statements. Try again in 15 minutes" if not figures else "It lends money and owns no buildings, so FFO doesn't suit it. Look at its price to book instead" if q["kind"] == LENDERS
               else "Yahoo has no complete year of figures for it" if row["ffo"] is None else None)
        return {**row, "steps": steps, "years": years, "inputs": {"year": year, "balance": balance}, "why": why, "method": METHOD}

    @router.get("/api/housing")
    def home_prices():
        return housing()

    @router.get("/api/real-estate/mine")
    def my_real_estate():
        account = portfolio()
        return mine(account, private_investments.everything(connect, account["currency"]))

    return router
