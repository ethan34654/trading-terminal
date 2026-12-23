"""Estimates the tax on the account's gains and dividends in the country you live in. It never takes tax out of the cash.

Amounts are converted to that country's money at the exchange rate of their day, so a gain can come from the exchange
rate alone. The rules are in tax_countries.py, and how each country works out a sale's cost is in tax_lots.py.
"""
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

import yfinance as yf
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from performance import fetch_from, trading_date
from tax_countries import COUNTRIES, NOT_ADVICE
from tax_lots import DAYS, shift

FX_SECONDS = 60 * 60

rates_kept = {}       # (currency, start date) -> (time, [(date, price of a US dollar), ...])
loading = Lock()


def exchange_rates(currency, start):
    if currency == "USD":
        return [(start, 1.0)]
    with loading:
        when, rows = rates_kept.get((currency, start), (0, None))
        if rows and time.time() - when < FX_SECONDS:
            return rows
        try:
            closes = yf.Ticker(f"{currency}=X").history(start=start)["Close"].dropna()
            rows = [(d.strftime("%Y-%m-%d"), float(c)) for d, c in closes.items()]
        except Exception:
            rows = []
        if not rows:
            raise HTTPException(502, "Exchange rates are unavailable right now. Try again shortly.")
        rates_kept[currency, start] = time.time(), rows
        return rows


def rate_on(rows, day):
    """The rate on a day, or the last one before it on a weekend or holiday."""
    return next((rate for d, rate in reversed(rows) if d <= day), rows[0][1])


def outcome(country, person, trades, dividends, rates, today):
    """Every sale, oldest first, and every tax year's gains, dividends and tax, newest first."""
    def rate(day):
        return rate_on(rates, day)

    sold = country.sales(trades, rate)
    for s in sold:
        s["year"] = country.trade_year(s["date"])
        last = shift(s["date"], DAYS)
        s["watch_until"] = last if country.watch and s["gain"] < -0.005 and last >= today else None
    paid = [(country.year_of(d["date"]), d["amount"] * rate(d["date"])) for d in dividends]
    names = [country.trade_year(today), *(s["year"] for s in sold), *(y for y, _ in paid)]
    years, carried = [], {}
    for year in range(min(names), max(names) + 1):
        mine = [s for s in sold if s["year"] == year]
        got = sum(amount for y, amount in paid if y == year)
        gains_tax, dividend_tax, taxable, carried = country.year(person, mine, got, carried)
        withheld = got * (person.get("us_rate", country.withheld * 100) / 100)
        years.append({"year": year, "label": country.label(year), "sales": len(mine), "gains": sum(max(s["gain"], 0) for s in mine),
                      "losses": sum(min(s["gain"], 0) for s in mine), "taxable": taxable, "gains_tax": gains_tax, "dividends": got,
                      "withheld": withheld, "dividend_tax": dividend_tax, "tax": gains_tax + dividend_tax,
                      "losses_left": sum(carried.values())})
    return sold, years[::-1]


def describe(c):
    """What the page needs to ask the person about this country."""
    return {"name": c.name, "currency": c.currency, "asks_income": c.asks_income,
            "choice": c.choice and {"question": c.choice[0], "options": c.choice[1], "usual": c.choice[2]},
            "extras": [{"key": key, "question": question, "usual": usual} for key, question, usual in c.extras]}


def who(country, income, choice, typed):
    """The country's rules and the person's answers, checked. typed: the percentages, some of which the country may not ask for."""
    if country not in COUNTRIES:
        raise HTTPException(400, "Pick a country from the list")
    c = COUNTRIES[country]
    if not 0 <= income <= 1_000_000_000:    # also refuses NaN
        raise HTTPException(400, "Other income must be zero or more")
    person = {"income": income}
    if c.choice:
        if choice not in c.choice[1]:
            raise HTTPException(400, f"{c.choice[0]}: pick one from the list")
        person["choice"] = choice
    for key, question, _ in c.extras:
        if not 0 <= typed[key] <= 100:
            raise HTTPException(400, f"{question.removesuffix(', %')} must be between 0% and 100%")
        person[key] = typed[key]
    return c, person


def tax_router(connect, clean, load, account):
    """All from app.py, passed in because app.py imports this file."""
    router = APIRouter()

    @router.get("/tax.js")
    def script():
        return FileResponse(Path(__file__).parent / "tax.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/tax/countries")
    def countries():
        return {code: describe(c) for code, c in COUNTRIES.items()}

    @router.get("/api/tax")
    def estimate(country: str, income: float = 0, choice: str = "", state: float = 0, gains_rate: float = 0, dividends_rate: float = 0,
                 us_rate: float = 30, symbol: str = "", qty: int = 0):
        """The tax so far. With a symbol and qty, also what selling those shares now would add."""
        c, person = who(country, income, choice, {"state": state, "gains_rate": gains_rate, "dividends_rate": dividends_rate, "us_rate": us_rate})
        today = trading_date(datetime.now(timezone.utc).replace(tzinfo=None).isoformat())
        trades, data = load()
        with closing(connect()) as con:
            now = account(con, *data, trades=trades)
        rates = exchange_rates(c.currency, fetch_from(trades[0][0] if trades else today))
        this_year = c.trade_year(today)
        sold, years = outcome(c, person, now["trades"], now["dividends"], rates, today)
        result = {"years": years, "sales": sold[::-1], "this_year": this_year, "this_label": c.label(this_year), "rates_label": c.label(c.rates_year),
                  "currency": c.currency, "terms": c.terms, "watch": c.watch,
                  "other_years": any(y["year"] != c.rates_year for y in years), "rate": rates[-1][1], "rate_date": rates[-1][0],
                  "notes": [*c.notes, NOT_ADVICE], "sale": None}
        if symbol:
            symbol = clean(symbol)
            held = now["positions"].get(symbol, (0, 0))[0]
            if not 1 <= qty <= held:
                raise HTTPException(400, f"You own {held} shares of {symbol}. Enter a number from 1 to {held}." if held else f"You don't own {symbol}")
            if not data[0][symbol]:
                raise HTTPException(404, f"No data for {symbol}")
            new_sale = (today, symbol, "sell", qty, data[0][symbol][-1][1])
            after, years_after = outcome(c, person, [*now["trades"], new_sale], now["dividends"], rates, today)

            def total(rows):
                return next(y for y in rows if y["year"] == this_year)["tax"]
            result["sale"] = {**after[-1], "extra_tax": total(years_after) - total(years)}
        return result

    return router
