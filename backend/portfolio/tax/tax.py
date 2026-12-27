"""Estimates the tax on the account's gains, dividends and interest in the country you live in. It never takes tax out of the cash.

Amounts are converted to that country's money at the exchange rate of their day, so a gain can come from the exchange
rate alone. The rules are in tax_countries.py, and how each country works out a sale's cost is in tax_lots.py. Bonds and money in other
currencies come from tax_others.py. Short sales and options aren't in the estimate.
"""
from contextlib import closing
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from backend.common import currencies
from backend.common.shared import add_script
from backend.portfolio import portfolios
from backend.portfolio.performance import fetch_from, trading_date
from backend.portfolio.tax.tax_countries import COUNTRIES, NOT_ADVICE
from backend.portfolio.tax.tax_lots import DAYS, shift
from backend.portfolio.tax.tax_others import Others
from backend.trails import account as how, traced


def exchange_rates(currency, start, own="USD"):
    """[(date, price of one unit of own), ...] in a currency, since start. own: the portfolio's currency."""
    if currency == own:
        return [(start, 1.0)]
    days = sorted({day for unit in (own, currency) if unit != "USD" for day in currencies.per_dollar(unit, start)[0]})
    on = currencies.converter(own, currency, start)
    return [(day, on(day)) for day in days]


ABROAD = ("All dividends are taxed as if a US company paid them. For stocks from other countries, such as Canadian ones, both the tax "
          "at home and the part kept abroad can differ.")


def rate_on(rows, day):
    """The rate on a day, or the last one before it on a weekend or holiday."""
    return next((rate for d, rate in reversed(rows) if d <= day), rows[0][1])


def outcome(country, person, trades, dividends, rates, today, others=None):
    """Every sale, oldest first, and every tax year's gains, dividends, interest and tax, newest first. others: tax_others.py's, or None

    On one day, the sales of shares come last.
    """
    def rate(day):
        return rate_on(rates, day)

    sold = [{**s, "what": "stock"} for s in country.sales(trades, rate)]
    earned = []
    if others:
        more = [{**s, "what": "bond"} for s in country.bond_sales(others.bonds, rate)] + [{**s, "what": "currency"} for s in country.money_sales(others.without(country.currency), rate)]
        sold = sorted([*({**s, "symbol": others.names[s["symbol"]]} for s in more), *sold], key=lambda s: s["date"])
        earned = [(country.year_of(day), amount, amount if taxed else 0) for day, amount, taxed in others.received(rate)]
    for s in sold:
        s["treated"] = {"stock": "gain", "bond": country.bonds_as, "currency": country.money_as}[s["what"]]
        s["year"] = country.trade_year(s["date"])
        last = shift(s["date"], DAYS)
        s["watch_until"] = last if country.watch and s["treated"] == "gain" and s["gain"] < -0.005 and last >= today else None
    paid = [(country.year_of(d["date"]), d["amount"] * rate(d["date"])) for d in dividends]
    names = [country.trade_year(today), *(s["year"] for s in sold), *(y for y, _ in paid), *(y for y, _, _ in earned)]
    years, carried = [], {}
    for year in range(min(names), max(names) + 1):
        sales = [s for s in sold if s["year"] == year]
        mine = [s for s in sales if s["treated"] == "gain"]
        interest = sum(amount for y, amount, _ in earned if y == year)
        like_income = {what: sum(s["gain"] for s in sales if s["treated"] == "income" and s["what"] == what) for what in ("bond", "currency")}
        got = sum(amount for y, amount in paid if y == year)
        income = {"interest": interest, "state": sum(amount for y, _, amount in earned if y == year), **like_income}
        gains_tax, dividend_tax, income_tax, taxable, carried = country.whole_year(person, country.counted(mine), got, income, carried)
        withheld = got * (person.get("us_rate", country.withheld * 100) / 100)
        years.append({"year": year, "label": country.label(year), "sales": len(sales), "interest": interest, "as_income": sum(like_income.values()), "income_tax": income_tax, "gains": sum(max(s["gain"], 0) for s in mine),
                      "losses": sum(min(s["gain"], 0) for s in mine), "taxable": taxable, "gains_tax": gains_tax, "dividends": got,
                      "withheld": withheld, "dividend_tax": dividend_tax, "tax": gains_tax + dividend_tax + income_tax,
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

    add_script(router, "portfolio/tax/tax.js")

    @router.get("/api/tax/countries")
    def countries():
        return {code: describe(c) for code, c in COUNTRIES.items()}

    @router.get("/api/tax")
    @traced(how.tax)
    def estimate(country: str, income: float = 0, choice: str = "", state: float = 0, gains_rate: float = 0, dividends_rate: float = 0,
                 us_rate: float = 30, symbol: str = "", qty: int = 0):
        """The tax so far. With a symbol and qty, also what selling those shares now would add."""
        c, person = who(country, income, choice, {"state": state, "gains_rate": gains_rate, "dividends_rate": dividends_rate, "us_rate": us_rate})
        today = trading_date(datetime.now(timezone.utc).replace(tzinfo=None).isoformat())
        trades, data = load()
        with closing(connect()) as con:
            now = account(con, *data, trades=trades)
        others = Others(now["book"])
        own = portfolios.current().currency
        rates = exchange_rates(c.currency, fetch_from(min([today, *(t[0] for t in trades[:1]), *([others.first] if others else [])])), own)
        this_year = c.trade_year(today)
        sold, years = outcome(c, person, now["trades"], now["dividends"], rates, today, others)
        result = {"years": years, "sales": sold[::-1], "this_year": this_year, "this_label": c.label(this_year), "rates_label": c.label(c.rates_year),
                  "currency": c.currency, "own": own, "terms": c.terms, "watch": c.watch,
                  "other_years": any(y["year"] != c.rates_year for y in years), "rate": rates[-1][1], "rate_date": rates[-1][0],
                  "notes": [*c.notes, *([ABROAD] if any(currencies.currency_of(t[1]) != "USD" for t in trades) else []), *(c.other_notes if others else []), NOT_ADVICE], "others": bool(others), "sale": None}
        if symbol:
            symbol = clean(symbol)
            held = now["positions"].get(symbol, (0, 0))[0]
            if not 1 <= qty <= held:
                raise HTTPException(400, f"You own {held} shares of {symbol}. Enter a number from 1 to {held}." if held else f"You don't own {symbol}")
            if not data[0][symbol]:
                raise HTTPException(404, f"No data for {symbol}")
            new_sale = (today, symbol, "sell", qty, data[0][symbol][-1][1])
            after, years_after = outcome(c, person, [*now["trades"], new_sale], now["dividends"], rates, today, others)

            def total(rows):
                return next(y for y in rows if y["year"] == this_year)["tax"]
            result["sale"] = {**after[-1], "extra_tax": total(years_after) - total(years)}
        return result

    return router
