"""Private investments: firms and funds on an exchange that own or lend to private companies, and the private holdings you enter yourself.

Nobody publishes prices of private funds for free, so there are only two honest ways to follow them. The first is what trades on an
exchange: the firms that run such funds, funds of private companies, and funds that lend to them. The second is your own list, where you
type what you paid in, what you got back and what the holding is worth now. For those this file works out what professionals look at:

- the money multiple (TVPI): everything you got back plus today's worth, per unit of money paid in
- the yearly return (IRR): the one interest rate at which all payments and today's worth balance
- against the S&P 500 (the Kaplan-Schoar public market equivalent): the same money, put in and taken out on the same days, in SPY
"""
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from backend.common import currencies
from backend.common import ranges
from backend.common.shared import add_script, num
from backend.common.yahoo import finished_closes
from backend.news.upcoming import remember
from backend.portfolio import portfolios
from backend.portfolio.risk.metrics import YEAR
from backend.trade.stock import company, over
from backend.trails import markets as how, traced

log = logging.getLogger("uvicorn.error")

GROUPS = {"firms": "Firms that run private funds", "funds": "Funds of private companies", "lenders": "Funds that lend to private companies"}
# Picked by hand: the largest of each group that trade every day
LISTED = {
    "BX": ("Blackstone", "firms"), "KKR": ("KKR", "firms"), "APO": ("Apollo", "firms"), "BN": ("Brookfield", "firms"), "ARES": ("Ares", "firms"), "CG": ("Carlyle", "firms"),
    "TPG": ("TPG", "firms"), "OWL": ("Blue Owl", "firms"), "EQT.ST": ("EQT, Sweden", "firms"), "PGHN.SW": ("Partners Group, Switzerland", "firms"),
    "III.L": ("3i Group, UK", "funds"), "HVPE.L": ("HarbourVest Global Private Equity, UK", "funds"), "PIN.L": ("Pantheon International, UK", "funds"), "HGT.L": ("HgCapital Trust, UK", "funds"),
    "ARCC": ("Ares Capital", "lenders"), "OBDC": ("Blue Owl Capital", "lenders"), "BXSL": ("Blackstone Secured Lending", "lenders"), "MAIN": ("Main Street Capital", "lenders"),
    "FSK": ("FS KKR Capital", "lenders"), "GBDC": ("Golub Capital BDC", "lenders")}
MARKET = "SPY"
YEARS = 5
SPIKE = 0.1
FEW_DAYS = 200                    # with fewer days, no volatility or beta

KINDS = {"property": "Property", "equity": "Private equity or venture fund", "company": "Private company", "credit": "Private lending", "other": "Something else"}
MOST, MOST_FLOWS = 50, 300
OLD_WORTH_DAYS = 400              # a value typed longer ago than this is marked as old


# ------------------------------------------------------------------ listed ones
def without_spikes(closes):
    """Leaves out a day that is more than SPIKE above or below both the day before and the day after, in the same direction. Yahoo
    has such days for London. The newest day stays, because nothing shows yet whether it is right."""
    steps = np.log(closes).diff()
    after = steps.shift(-1)
    return closes[~((steps.abs() > SPIKE) & (after.abs() > SPIKE) & (steps * after < 0) & ((steps + after).abs() < SPIKE / 2))]


def per_year(closes, years):
    """The return a year up to the last day, or None without prices that far back."""
    last = closes.index[-1]
    before = closes[closes.index <= last - pd.DateOffset(years=years)]
    return float((closes.iloc[-1] / before.iloc[-1]) ** (1 / years) - 1) if len(before) and (last - before.index[-1]).days < 366 * years + 15 else None


def biggest_drop(closes):
    return float((closes / closes.cummax() - 1).min())


def by_range(closes, days):
    """{range: the return and the biggest drop in it, or None if it started trading later}. days: those of the page's graph, so that both start on the same one."""
    found = {}
    for period in [*ranges.possible(days), ranges.ALL]:
        start = pd.Timestamp(days[ranges.start_of(days, period)])
        first = max(closes.index.searchsorted(start, side="right") - 1, 0)    # its last price up to that day
        part = closes.iloc[first:]
        known = (part.index[0] - start).days <= 14    # as in group_lines, which waits 10 trading days for a price
        found[period] = {"return": float(part.iloc[-1] / part.iloc[0] - 1), "drop": biggest_drop(part)} if known else None
    return found


def figures_of(closes, market, days):
    """closes: in US dollars, with dividends. market: the S&P 500's. days: those of the graph. Beta is from weeks, because the exchanges close at different hours."""
    past = closes.iloc[-YEAR:].pct_change(fill_method=None).dropna()
    weeks = pd.concat([closes, market], axis=1, sort=True).ffill().resample("W-FRI").last().pct_change(fill_method=None).dropna().iloc[-104:]
    return {"year": per_year(closes, 1), "three": per_year(closes, 3), "five": per_year(closes, 5), "ranges": by_range(closes, days),
            "volatility": float(past.std() * YEAR ** 0.5) if len(past) >= FEW_DAYS else None,
            "beta": float(weeks.iloc[:, 0].cov(weeks.iloc[:, 1]) / weeks.iloc[:, 1].var()) if len(weeks) >= 52 else None}


def group_lines(closes, market):
    """{group: [[day, value]]}: 100 dollars split evenly over the group's members at the start and then left alone, one value a week. All start on the same day."""
    table = pd.DataFrame({**closes, MARKET: market}).sort_index().ffill()
    table = table[table.index.isin(market.index)]
    start = table.index[0]
    whole = table.loc[:, table.iloc[:10].notna().any()].bfill(limit=10)    # one that is newer than the chart can't be in it
    grown = whole / whole.loc[start] * 100
    lines = {}
    for name in [*GROUPS, MARKET]:
        members = [s for s in grown if (s == MARKET if name == MARKET else s != MARKET and LISTED[s][1] == name)]
        if members:
            line = grown[members].mean(axis=1)
            line = pd.concat([line.iloc[::5], line.iloc[-1:]])
            lines[name] = {"members": members, "rows": [[d.strftime("%Y-%m-%d"), round(float(v), 2)] for d, v in line[~line.index.duplicated()].items()]}
    return lines


def load_listed():
    start = pd.Timestamp(date.today()) - pd.DateOffset(years=YEARS, days=12)
    with ThreadPoolExecutor(8) as pool:
        found = dict(zip([*LISTED, MARKET], pool.map(lambda s: finished_closes(s, start), [*LISTED, MARKET])))
    with ThreadPoolExecutor(2) as pool:    # more at once, and Yahoo refuses company data to the whole page for a while
        infos = dict(zip(LISTED, pool.map(lambda s: company(s) or {}, LISTED)))
    market = found.pop(MARKET)
    if market is None:
        raise ValueError("no prices for the S&P 500")
    closes = currencies.convert_closes({s: without_spikes(c) for s, c in found.items() if c is not None}, "USD")
    if not closes:
        raise ValueError("no prices")
    lines = group_lines({s: c.dropna() for s, c in closes.items()}, market)
    days = [d for d, _ in lines[MARKET]["rows"]]
    rows = []
    for symbol, prices in closes.items():
        info, (name, group) = infos[symbol], LISTED[symbol]
        prices = prices.dropna()
        price = (num(info.get("currentPrice")) or 0) / currencies.SMALL_UNITS.get(info.get("currency"), ("", 1))[1]    # dividends of London stocks are in pounds and their prices in pence
        same = currencies.SMALL_UNITS.get(info.get("currency"), (info.get("currency"),))[0] == info.get("financialCurrency")    # or the price and the book value don't match
        rows.append({"symbol": symbol, "name": name, "group": group, **figures_of(prices, market, days), "day": prices.index[-1].strftime("%Y-%m-%d"),
                     "yield": over(num(info.get("dividendRate")) or num(info.get("trailingAnnualDividendRate")), price),
                     "book": num(info.get("priceToBook")) if same and group != "firms" else None})
    return {"rows": rows, "market": figures_of(market, market, days), "lines": lines, "groups": GROUPS,
            "missing": [LISTED[s][0] for s in LISTED if s not in closes], "day": market.index[-1].strftime("%Y-%m-%d"),
            "method": "Returns are in US dollars with dividends counted, from Yahoo Finance's daily prices. Beta compares the weekly returns of the past two years with SPY's."}


# ------------------------------------------------------------------ your own: arithmetic
def balance_at(rate, flows, end):
    """What payments grow to by the last day at a yearly rate. flows: [(date, amount)], positive for money you put in."""
    return sum(amount * (1 + rate) ** ((end - day).days / 365) for day, amount in flows)


def yearly_return(flows, worth, end):
    """The IRR, or None if there is none, or if the first payment is less than a year ago, when a yearly number would mislead."""
    if not flows or (end - min(d for d, _ in flows)).days < 365 or not any(a > 0 for _, a in flows):
        return None
    gap = lambda rate: balance_at(rate, flows, end) - worth
    low, high = -0.9999, 10.0
    if gap(low) > 0 or gap(high) < 0:
        return None
    for _ in range(100):
        middle = (low + high) / 2
        low, high = (middle, high) if gap(middle) < 0 else (low, middle)
    return (low + high) / 2


def against_market(flows, worth, end, price):
    """The Kaplan-Schoar public market equivalent: all you got, against all you paid in, both grown with the S&P 500 up to the last day.

    Above 1 the investment did better than the S&P 500. price: gives SPY with dividends on a day, or None.
    """
    last = price(end)
    prices = [(price(day), amount) for day, amount in flows]
    if not last or not prices or any(not p for p, _ in prices):
        return None
    paid = sum(a * last / p for p, a in prices if a > 0)
    received = sum(-a * last / p for p, a in prices if a < 0)
    return (received + worth) / paid if paid else None


def measure(item, flows, price):
    """item: a saved line. flows: [(date, amount)]. The figures of one investment, in its own currency."""
    end = date.fromisoformat(item["day"])
    paid, received, worth = sum(a for _, a in flows if a > 0), sum(-a for _, a in flows if a < 0), item["value"] - item["owed"]
    counted = [f for f in flows if f[0] <= end]
    late = len(counted) < len(flows)    # money moved after the value was set, so the value doesn't know about it
    return {"paid": paid, "received": received, "net": worth, "gain": received + worth - paid if paid else None,
            "multiple": (received + worth) / paid if paid else None, "returned": received / paid if paid else None,
            "irr": None if late else yearly_return(counted, worth, end), "market": None if late else against_market(counted, worth, end, price), "late": late,
            "owed_part": item["owed"] / item["value"] if item["value"] else None, "income_yield": item["income"] / item["value"] if item["value"] and item["income"] else None,
            "old": (date.today() - end).days > OLD_WORTH_DAYS}


# ------------------------------------------------------------------ your own: saved in trades.db
class Item(BaseModel):
    kind: str
    name: str = Field(max_length=80)
    currency: str
    value: float = Field(ge=0, le=1e12, allow_inf_nan=False)
    day: date
    owed: float = Field(0, ge=0, le=1e12, allow_inf_nan=False)
    income: float = Field(0, ge=-1e12, le=1e12, allow_inf_nan=False)

    @field_validator("name")
    @classmethod
    def tidy(cls, name):
        if not (name := " ".join(name.split())):
            raise ValueError("Give it a name")
        return name

    @field_validator("kind")
    @classmethod
    def known_kind(cls, kind):
        if kind not in KINDS:
            raise ValueError("Pick a kind from the list")
        return kind

    @field_validator("currency")
    @classmethod
    def known_currency(cls, currency):
        if currency not in currencies.NAMES:
            raise ValueError("Pick a currency from the list")
        return currency

    @field_validator("day")
    @classmethod
    def not_ahead(cls, day):
        return past(day)


class Flow(BaseModel):
    day: date
    amount: float = Field(ge=-1e12, le=1e12, allow_inf_nan=False)    # positive for money you put in

    @field_validator("day")
    @classmethod
    def not_ahead(cls, day):
        return past(day)

    @model_validator(mode="after")
    def something(self):
        if abs(self.amount) < 0.005:
            raise ValueError("Type an amount above 0")
        return self


class New(Item):
    flows: list[Flow] = Field([], max_length=MOST_FLOWS)


def past(day):
    if not date(1950, 1, 1) <= day <= date.today():
        raise ValueError("Use a day between 1950 and today")
    return day


def open_book(connect):
    con = connect()
    con.execute("CREATE TABLE IF NOT EXISTS main.private_investments (id INTEGER PRIMARY KEY AUTOINCREMENT, portfolio INTEGER NOT NULL, kind TEXT NOT NULL, name TEXT NOT NULL,"
                " currency TEXT NOT NULL, value REAL NOT NULL, day TEXT NOT NULL, owed REAL NOT NULL, income REAL NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS main.private_flows (id INTEGER PRIMARY KEY, investment INTEGER NOT NULL, day TEXT NOT NULL, amount REAL NOT NULL)")
    return con


COLUMNS = ("kind", "name", "currency", "value", "day", "owed", "income")


def everything(connect, home):
    """Your private investments with what they are worth in the portfolio's currency. Needs no prices apart from exchange rates."""
    with closing(open_book(connect)) as con:
        rows = [dict(zip(("id", *COLUMNS), row)) for row in con.execute(f"SELECT id, {', '.join(COLUMNS)} FROM main.private_investments WHERE portfolio = this_portfolio() ORDER BY id")]
        flows = con.execute("SELECT f.id, investment, f.day, amount FROM main.private_flows f JOIN main.private_investments i ON i.id = investment WHERE portfolio = this_portfolio() ORDER BY f.day, f.id").fetchall()
    for row in rows:
        row["rate"] = currencies.rate(row["currency"], home)
        row["worth"] = (row["value"] - row["owed"]) * row["rate"]
        row["flows"] = [{"id": n, "day": day, "amount": amount} for n, i, day, amount in flows if i == row["id"]]
    return rows


def market_prices(rows):
    """{currency: a function that gives SPY with dividends in that currency on a day, or None before its first one}."""
    days = [f["day"] for r in rows for f in r["flows"]]
    if not days:
        return {}
    start = pd.Timestamp(min(days)) - pd.DateOffset(days=10)
    closes = finished_closes(MARKET, start)
    if closes is None:
        return {}

    def reader(currency):
        own = closes if currency == "USD" else currencies.convert_closes({MARKET: closes}, currency)[MARKET].dropna()

        def price(day):
            until = own[own.index <= pd.Timestamp(day)]
            return float(until.iloc[-1]) if len(until) and (pd.Timestamp(day) - until.index[-1]).days <= 10 else None
        return price
    return {c: reader(c) for c in {r["currency"] for r in rows}}


METHOD = {
    "multiple": {"name": "Money multiple (TVPI)", "how": "Everything you got back plus what it is worth now after debt, divided by everything you paid in"},
    "returned": {"name": "Paid back (DPI)", "how": "Everything you got back, divided by everything you paid in"},
    "irr": {"name": "Return a year (IRR)", "how": "The yearly interest rate at which everything you paid in would have grown to what you got back and what it is worth now. Left out in the first year"},
    "market": {"name": "Against the S&P 500 (PME)", "how": "What you got back and what it is worth now, divided by what you paid in, after both grew with SPY and its dividends from the day of each payment. Above 1 means it beat the S&P 500"},
    "owed_part": {"name": "Debt", "how": "What you still owe on it, as a part of what it is worth"},
    "income_yield": {"name": "Income", "how": "What it leaves you in a year after costs, before loan payments, as a part of what it is worth"},
}


def private_investments_router(connect, portfolio):
    router = APIRouter()
    add_script(router, "alternatives/private_investments.js")

    @router.get("/api/private/listed")
    @traced(how.private_listed)
    def listed():
        found = remember(("listed private", str(date.today())), load_listed)[0]
        if not found:
            raise HTTPException(502, "Yahoo didn't send these prices. Try again in 15 minutes")
        return found

    @router.get("/api/private/mine")
    @traced(how.private_mine)
    def mine():
        home = portfolios.current().currency
        rows = everything(connect, home)
        prices = market_prices(rows)
        for row in rows:
            row.update(measure(row, [(date.fromisoformat(f["day"]), f["amount"]) for f in row["flows"]], prices.get(row["currency"], lambda day: None)))
        problem, total = "", None
        try:
            total = portfolio()["total"]
        except HTTPException as e:
            problem = e.detail
        return {"currency": home, "rows": rows, "worth": sum(r["worth"] for r in rows), "owed": sum(r["owed"] * r["rate"] for r in rows), "income": sum(r["income"] * r["rate"] for r in rows),
                "paid": sum(r["paid"] * r["rate"] for r in rows), "received": sum(r["received"] * r["rate"] for r in rows), "account": total, "problem": problem, "kinds": KINDS, "currencies": currencies.NAMES, "method": METHOD}

    def own(con, number):
        if not con.execute("SELECT 1 FROM main.private_investments WHERE id = ? AND portfolio = this_portfolio()", (number,)).fetchone():
            raise HTTPException(404, "This investment is no longer in your list")

    @router.post("/api/private/mine")
    def add(new: New):
        with closing(open_book(connect)) as con:
            con.execute("BEGIN IMMEDIATE")
            if con.execute("SELECT COUNT(*) FROM main.private_investments WHERE portfolio = this_portfolio()").fetchone()[0] >= MOST:
                raise HTTPException(400, f"The list can have up to {MOST} investments. Remove one first")
            number = con.execute(f"INSERT INTO main.private_investments (portfolio, {', '.join(COLUMNS)}) VALUES (this_portfolio(), ?, ?, ?, ?, ?, ?, ?)", values(new)).lastrowid
            con.executemany("INSERT INTO main.private_flows (investment, day, amount) VALUES (?, ?, ?)", [(number, f.day.isoformat(), f.amount) for f in new.flows])
            con.execute("COMMIT")
        return {"id": number}

    @router.put("/api/private/mine/{number}")
    def change(number: int, item: Item):
        with closing(open_book(connect)) as con:
            own(con, number)
            con.execute(f"UPDATE main.private_investments SET {', '.join(f'{c} = ?' for c in COLUMNS)} WHERE id = ?", (*values(item), number))
        return {"id": number}

    @router.delete("/api/private/mine/{number}")
    def remove(number: int):
        with closing(open_book(connect)) as con:
            con.execute("BEGIN IMMEDIATE")
            own(con, number)
            con.execute("DELETE FROM main.private_flows WHERE investment = ?", (number,))
            con.execute("DELETE FROM main.private_investments WHERE id = ?", (number,))
            con.execute("COMMIT")
        return {"id": number}

    @router.post("/api/private/mine/{number}/flows")
    def add_flow(number: int, flow: Flow):
        with closing(open_book(connect)) as con:
            con.execute("BEGIN IMMEDIATE")
            own(con, number)
            if con.execute("SELECT COUNT(*) FROM main.private_flows WHERE investment = ?", (number,)).fetchone()[0] >= MOST_FLOWS:
                raise HTTPException(400, f"An investment can have up to {MOST_FLOWS} payments")
            con.execute("INSERT INTO main.private_flows (investment, day, amount) VALUES (?, ?, ?)", (number, flow.day.isoformat(), flow.amount))
            con.execute("COMMIT")
        return {"id": number}

    @router.delete("/api/private/mine/{number}/flows/{flow}")
    def remove_flow(number: int, flow: int):
        with closing(open_book(connect)) as con:
            own(con, number)
            con.execute("DELETE FROM main.private_flows WHERE id = ? AND investment = ?", (flow, number))
        return {"id": number}

    def values(item):
        return tuple(getattr(item, c).isoformat() if c == "day" else getattr(item, c) for c in COLUMNS)

    return router
