"""Buying and selling single bonds, and exchanging money into other currencies, with paper money.

bond_positions.py knows what a bond is worth and what it pays, and positions.py counts both in the account. This file checks and
saves the trades.

A bond trades at the price that iShares gave it on the last evening, carried on to today, plus the interest since the last
coupon. A currency trades at Yahoo's latest rate. There are no fees and no gap between buying and selling prices, as for stocks here.
"""
from contextlib import closing
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.bonds import bond_lists
from backend.bonds import bond_math
from backend.bonds import bond_positions
from backend.bonds.bond_positions import ODD_INTEREST, label, smallest
from backend.common import currencies
from backend.common.shared import add_script
from backend.common.yahoo import is_old
from backend.portfolio import positions
from backend.portfolio.performance import MARKET_TIME
from backend.portfolio.portfolios import current
from backend.portfolio.positions import CALENDAR, CURRENCY_NAMES, Money, utc, written
from backend.portfolio.practice import Practice, check_room

NO_CENTS = ("JPY", "KRW")
TINY = 0.005


class BondTrade(BaseModel):
    id: str = Field(min_length=1, max_length=20)
    side: str = Field(pattern="^(buy|sell)$")
    face: float = Field(gt=0, le=1e9, allow_inf_nan=False)
    preview: bool = False       # only says what it would do


class CurrencyTrade(BaseModel):
    sell: str = Field(max_length=3)
    buy: str = Field(max_length=3)
    amount: float = Field(gt=0, le=1e12, allow_inf_nan=False)
    of: str = Field("sell", pattern="^(sell|buy)$")    # which of the two the amount is
    preview: bool = False


def cents(amount, currency):
    return round(amount, 0 if currency in NO_CENTS else 2)


def amount_text(amount, currency):
    return f"{amount:,.{0 if currency in NO_CENTS else 2}f} {currency}"


def insert_exchange(con, sold, sold_amount, bought, bought_amount, value):
    """Saves an exchange. value: what it was worth in the portfolio's currency"""
    con.execute("INSERT INTO main.currency_trades (portfolio, ts, sold, sold_amount, bought, bought_amount, value) VALUES (this_portfolio(), ?, ?, ?, ?, ?, ?)",
                (utc(positions.clock()), sold, sold_amount, bought, bought_amount, value))


def pay_from_held(con, now, currency, local, value):
    """Turns money held in a stock's currency into the cash that buys it. local: the cost in that currency. value: in the portfolio's"""
    if currency not in CURRENCY_NAMES or currency == current().currency:
        raise HTTPException(400, "This stock can only be paid for with your main cash")
    need, have = cents(local, currency), now["book"].money.get(Money(currency), (0, 0))[0] if not now["book"].empty else 0
    if need > have + (1 if currency in NO_CENTS else 0.01):
        raise HTTPException(400, f"This costs {currencies.money(need, currency)}, and you hold {currencies.money(have, currency)}. Buy fewer shares, exchange more money first, or pay with your main cash.")
    insert_exchange(con, currency, min(need, have), current().currency, value, value)


def keep_proceeds(con, currency, local, value):
    """Turns what a sale brought in into money in the stock's own currency."""
    if currency not in CURRENCY_NAMES or currency == current().currency:
        raise HTTPException(400, "What this stock brings in can only go to your main cash")
    insert_exchange(con, current().currency, value, currency, cents(local, currency), value)


def why_not_bond(b, today):
    """Why a bond from the lists can't be bought here, or None."""
    maturity = date.fromisoformat(b["maturity"])
    if (maturity - today).days < 2:
        return "This bond is about to be paid back, so it can't be bought anymore"
    if is_old(b["date"]):
        return f"The newest price of this bond is from {written(b['date'])}, which is too old to buy at. Try again later."
    issued = b["issued"] and date.fromisoformat(b["issued"])
    there = bond_math.built_up(b["coupon"], maturity, date.fromisoformat(b["date"]), issued)
    if abs(b["worth"] - b["price"] - there) > ODD_INTEREST or b["kind"] == "tips" and not issued:
        return "This bond doesn't pay interest twice a year on the usual days, or has stopped paying. The app couldn't work out what it pays you, so it can't be bought here."
    return None


class Exchange:
    """connect, load and account: app.py's connect, load_traded and account."""
    def __init__(self, connect, load, account):
        self.connect, self.load, self.account = connect, load, account
        self.router = APIRouter()
        add_script(self.router, "currencies/exchange.js")
        self.router.add_api_route("/api/currencies", lambda: {"names": CURRENCY_NAMES}, methods=["GET"])
        self.router.add_api_route("/api/bonds/trade", self.trade_bond, methods=["POST"])
        self.router.add_api_route("/api/currencies/exchange", self.exchange, methods=["POST"])
        self.router.add_api_route("/api/bonds/tradable/{name}", self.tradable, methods=["GET"])

    @staticmethod
    def today():
        return positions.clock().astimezone(MARKET_TIME).date()

    def tradable(self, name: str):
        """Whether a bond can be bought here, and in which steps."""
        b = bond_lists.every()[0].get(name)
        return {"problem": why_not_bond(b, self.today()) if b else "iShares no longer lists this bond, so it can't be bought", "step": smallest(b["kind"]) if b else None}

    def trade_bond(self, order: BondTrade):
        today, home = self.today(), current().currency
        b = bond_lists.every()[0].get(order.id)
        if order.side == "buy":
            if not b:
                raise HTTPException(404, "iShares no longer lists this bond, or didn't send its lists. Try again in 15 minutes")
            if problem := why_not_bond(b, today):
                raise HTTPException(400, problem)
            step = smallest(b["kind"])
            if order.face % step:
                raise HTTPException(400, f"This bond trades in steps of {currencies.money(step, b['currency']).removesuffix('.00')} of face value")
            bond_positions.refresh(self.connect, b)
        _, data = self.load(CALENDAR)
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")    # leaving without COMMIT undoes everything
            before = self.account(con, *data)
            key = next((k for k in before["book"].bonds if k.id == order.id), None)
            if order.side == "sell":
                have = before["book"].bonds[key][0] * 100 if key else 0
                if order.face > have + TINY:
                    raise HTTPException(400, f"You own {have:,.0f} of face value of this bond" if have else "You don't own this bond")
                priced, about = before["book"].priced[key], before["book"].priced[key].about
                if abs(have - order.face) > TINY and order.face % smallest(about["kind"]):
                    raise HTTPException(400, f"This bond trades in steps of {smallest(about['kind']):,} of face value")
            else:
                priced, about = bond_positions.priced(con, b), b
                if b["kind"] == "tips" and not bond_positions.index_known(priced.months, today):
                    raise HTTPException(502, "The inflation figures that set this bond's price aren't available right now. Try again in 15 minutes")
            price, interest, factor = priced.parts(today)
            rate = currencies.rate(about["currency"], home)
            value = order.face / 100 * (price + interest) * factor * rate
            bond_positions.insert(con, utc(positions.clock()), about, order.side, order.face, price, interest, factor, value)
            after = self.account(con, *data)
            check_room(before, after)
            if not order.preview:
                con.execute("COMMIT")
        day, coupon = priced.next_coupon(today)
        return {"bond": order.id, "name": label(about), "side": order.side, "face": order.face, "currency": about["currency"], "price": price, "accrued": interest, "factor": factor, "value": value, "rate": rate,
                "price_date": priced.last_known(today)[0], "maturity": about["maturity"], "next": day, "next_amount": coupon * order.face / 100, "kind": about["kind"], **Practice.change(before, after)}

    def exchange(self, order: CurrencyTrade):
        sell, buy, home = order.sell.upper(), order.buy.upper(), current().currency
        if sell not in CURRENCY_NAMES or buy not in CURRENCY_NAMES:
            raise HTTPException(400, "Pick two currencies from the lists")
        if sell == buy:
            raise HTTPException(400, "Pick two different currencies")
        today = self.today().isoformat()
        for code in (sell, buy):
            if is_old(day := currencies.per_dollar(code, today)[0][-1]) and code != "USD":
                raise HTTPException(400, f"The newest exchange rate of the {CURRENCY_NAMES[code]} is from {written(day)}, which is too old to use")
        rate = currencies.rate(sell, buy)
        sold = cents(order.amount if order.of == "sell" else order.amount / rate, sell)
        _, data = self.load(CALENDAR)
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            before = self.account(con, *data)
            if sell != home:
                have = before["book"].money.get(Money(sell), (0, 0))[0]
                if sold > have + (1 if sell in NO_CENTS else 0.01):
                    raise HTTPException(400, f"You have {amount_text(have, sell)}" + (f", and this needs {amount_text(sold, sell)}" if have else ". Buy some first, with money you have"))
                sold = min(sold, have)
            bought = cents(order.amount if order.of == "buy" and sold * rate >= order.amount * 0.999 else sold * rate, buy)
            if not sold or not bought:
                raise HTTPException(400, "This amount is too small to exchange")
            value = sold if sell == home else bought if buy == home else sold * currencies.rate(sell, home)
            insert_exchange(con, sell, sold, buy, bought, value)
            after = self.account(con, *data)
            check_room(before, after)
            if not order.preview:
                con.execute("COMMIT")
        return {"sold": sell, "sold_amount": sold, "bought": buy, "bought_amount": bought, "rate": rate, "value": value, **Practice.change(before, after)}
