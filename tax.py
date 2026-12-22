"""Estimates the Canadian tax on the account's capital gains and dividends. It never takes tax out of the cash.

Everything is converted to Canadian dollars at the exchange rate of its day, as the Canada Revenue Agency asks, so a
gain can come from the exchange rate alone. A sale's cost is the average cost of all the shares held at that moment.
"""
import time
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

import yfinance as yf
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from performance import fetch_from, trading_date
from tax_rates import PROVINCES, YEAR, income_tax

INCLUDED = 0.5        # the part of a capital gain that is taxed
WITHHELD = 0.15       # the US keeps this much of a dividend paid to a Canadian who filed form W-8BEN
LOSS_DAYS = 30        # buying the stock this many days before or after selling at a loss can cancel the loss
FX_SECONDS = 60 * 60

rates_kept = {}       # start date -> (time, [(date, Canadian dollars per US dollar), ...])
loading = Lock()


def exchange_rates(start):
    with loading:
        when, rows = rates_kept.get(start, (0, None))
        if rows and time.time() - when < FX_SECONDS:
            return rows
        try:
            closes = yf.Ticker("CAD=X").history(start=start)["Close"].dropna()
            rows = [(d.strftime("%Y-%m-%d"), float(c)) for d, c in closes.items()]
        except Exception:
            rows = []
        if not rows:
            raise HTTPException(502, "Exchange rates are unavailable right now. Try again shortly.")
        rates_kept.clear()
        rates_kept[start] = time.time(), rows
        return rows


def rate_on(rows, day):
    """The rate on a day, or the last one before it on a weekend or holiday."""
    return next((rate for d, rate in reversed(rows) if d <= day), rows[0][1])


def tax_year(day):
    """A trade counts in the year it settles, one business day later. That moves the last trading day of a year to the next one."""
    settled = date.fromisoformat(day) + timedelta(days=1)
    while settled.weekday() > 4:
        settled += timedelta(days=1)
    return settled.year


def sales(trades, rates, today):
    """Each sale with its gain in Canadian dollars, oldest first.

    trades: (date, symbol, side, qty, price), oldest first and in today's shares, from splits.py

    A loss is denied ("superficial") for shares that were bought from 30 days before the sale to 30 days after it, and
    are still held at the end of that time. The denied part isn't lost: it is added to the cost of the shares you hold.
    """
    moves = {}
    for day, symbol, side, qty, *_ in trades:
        moves.setdefault(symbol, []).append((day, float(qty if side == "buy" else -qty)))
    pools = {}    # each stock's shares and their total cost
    found = []
    for day, symbol, side, qty, price, *_ in trades:
        qty, amount = float(qty), float(qty * price) * rate_on(rates, day)
        held, cost = pools.get(symbol, (0, 0))
        if side == "buy":
            pools[symbol] = held + qty, cost + amount
            continue
        sold_cost = cost * qty / held
        gain, denied = amount - sold_cost, 0
        sold_on = date.fromisoformat(day)
        first, last = ((sold_on + timedelta(days=d)).isoformat() for d in (-LOSS_DAYS, LOSS_DAYS))
        if gain < 0:
            bought = sum(q for d, q in moves[symbol] if q > 0 and first <= d <= last)
            left = sum(q for d, q in moves[symbol] if d <= last)
            denied = -gain * min(qty, bought, max(left, 0)) / qty
        left = held - qty if held - qty > 1e-6 else 0
        pools[symbol] = left, (cost - sold_cost if left else 0) + denied    # with no shares left, it goes to the next ones bought
        found.append({"date": day, "year": tax_year(day), "symbol": symbol, "qty": qty, "proceeds": amount, "cost": sold_cost,
                      "gain": gain + denied, "denied": denied, "watch_until": last if gain + denied < -0.005 and last >= today else None})
    return found


def years(sold, dividends, rates, income, province, this_year):
    """Each tax year's gains, dividends and the extra tax on them, newest first. Net losses carry forward to later years."""
    paid = [(int(d["date"][:4]), d["amount"] * rate_on(rates, d["date"])) for d in dividends]
    names = [this_year, *(s["year"] for s in sold), *(y for y, _ in paid)]
    result, carried = [], 0
    for year in range(min(names), max(names) + 1):
        mine = [s for s in sold if s["year"] == year]
        net = sum(s["gain"] for s in mine)
        used = min(carried, max(net, 0))
        taxable = (max(net, 0) - used) * INCLUDED
        got = sum(amount for y, amount in paid if y == year)
        base = income_tax(income, province)
        with_dividends = income_tax(income + got, province)
        withheld = got * WITHHELD
        gains_tax = income_tax(income + got + taxable, province) - with_dividends
        # The tax the US kept is a credit against the Canadian tax on the same dividends, but isn't paid back beyond that
        dividend_tax = max(with_dividends - base, withheld)
        result.append({"year": year, "sales": len(mine), "gains": sum(max(s["gain"], 0) for s in mine),
                       "losses": sum(min(s["gain"], 0) for s in mine), "denied": sum(s["denied"] for s in mine),
                       "used_losses": used, "taxable": taxable, "gains_tax": gains_tax, "dividends": got, "withheld": withheld,
                       "dividend_tax": dividend_tax, "tax": gains_tax + dividend_tax, "losses_left": carried - used + max(-net, 0)})
        carried = result[-1]["losses_left"]
    return result[::-1]


def tax_router(connect, clean, load, account):
    """All from app.py, passed in because app.py imports this file."""
    router = APIRouter()

    @router.get("/tax.js")
    def script():
        return FileResponse(Path(__file__).parent / "tax.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/tax")
    def estimate(income: float = 60000, province: str = "ON", symbol: str = "", qty: int = 0):
        """The tax so far. With a symbol and qty, also what selling those shares now would add."""
        if province not in PROVINCES:
            raise HTTPException(400, "Pick a province or territory from the list")
        if not 0 <= income <= 100_000_000:
            raise HTTPException(400, "Other income must be zero or more")
        today = trading_date(datetime.now(timezone.utc).replace(tzinfo=None).isoformat())
        trades, data = load()
        with closing(connect()) as con:
            now = account(con, *data, trades=trades)
        rates = exchange_rates(fetch_from(trades[0][0] if trades else today))
        this_year = tax_year(today)

        def outcome(all_trades):
            sold = sales(all_trades, rates, today)
            return sold, years(sold, now["dividends"], rates, income, province, this_year)

        sold, by_year = outcome(now["trades"])
        result = {"years": by_year, "sales": sold[::-1], "this_year": this_year, "rates_year": YEAR, "today": today,
                  "rate": rates[-1][1], "rate_date": rates[-1][0], "provinces": {k: v[0] for k, v in PROVINCES.items()}, "sale": None}
        if symbol:
            symbol = clean(symbol)
            held = now["positions"].get(symbol, (0, 0))[0]
            if not 1 <= qty <= held:
                raise HTTPException(400, f"You own {held} shares of {symbol}. Enter a number from 1 to {held}." if held else f"You don't own {symbol}")
            if not data[0][symbol]:
                raise HTTPException(404, f"No data for {symbol}")
            after, by_year_after = outcome([*now["trades"], (today, symbol, "sell", qty, data[0][symbol][-1][1])])
            before = next(y for y in by_year if y["year"] == this_year)
            new = next(y for y in by_year_after if y["year"] == this_year)
            result["sale"] = {**after[-1], "extra_tax": new["tax"] - before["tax"]}
        return result

    return router
