"""What changes the cash besides trades: dividends, and money you add or remove.

Both have their own table in trades.db, and nothing here changes a trade. Amounts are in the portfolio's currency.
"""
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.common.currencies import money
from backend.common.shared import add_script
from backend.portfolio.performance import MARKET_TIME, trading_date
from backend.portfolio.portfolios import current

SAME_DIVIDEND_DAYS = 3    # if Yahoo moves a dividend's date by this little, it's a correction and not a second payment


class Change(BaseModel):
    kind: str = Field(pattern="^(add|remove)$")
    amount: float = Field(ge=0.01, le=1000000000)


# ------------------------------------------------------------------ dividends
def earned(trades, splits, paid):
    """{(symbol, ex-dividend date): (shares, per share, amount)} for every dividend the account had shares for.

    trades: (date, symbol, side, qty, price), restated in today's shares by splits.py
    paid: {symbol: [(ex-dividend date, amount per share), ...]}. Yahoo gives past dividends in today's shares too,
    so the two are multiplied as they are. Splits are only used to show the numbers of that day.
    """
    found = {}
    moves = {}    # each stock's trades as (date, shares in or out)
    for day, symbol, side, qty, *_ in trades:
        moves.setdefault(symbol, []).append((day, qty if side == "buy" else -qty))
    for symbol, dividends in paid.items():
        for day, per_share in dividends:
            # A share bought on the ex-dividend date itself comes without the dividend, and one sold that day keeps it
            shares = sum(qty for d, qty in moves.get(symbol, ()) if d < day)
            amount = round(float(shares) * per_share, 2)
            if amount <= 0:
                continue
            since = 1
            for split_day, ratio in splits.get(symbol, ()):
                if split_day > day:
                    since *= ratio
            found[symbol, day] = round(float(shares) / since, 6), round(per_share * since, 6), amount
    return found


def pay_dividends(con, trades, splits, paid, table="dividends"):
    """Every dividend so far, oldest first, after saving the new ones.

    They are worked out from the trades each time, so one can't be missed while the app is off or be paid twice.
    table is short_dividends for the ones that a short seller owes. Shares and per share are in the shares of the ex-dividend date. The saved copy keeps a payment if Yahoo later stops listing it, for example because the stock was delisted.
    """
    saved = {(s, day): tuple(rest) for s, day, *rest in con.execute(f"SELECT symbol, date, shares, per_share, amount FROM {table}")}
    now = earned(trades, splits, paid)

    def replaced(symbol, day):
        return any(s == symbol and abs(date.fromisoformat(d) - date.fromisoformat(day)) <= timedelta(days=SAME_DIVIDEND_DAYS)
                   for s, d in now)

    result = {**{key: row for key, row in saved.items() if not replaced(*key)}, **now}
    for key in saved.keys() - result.keys():
        con.execute(f"DELETE FROM main.{table} WHERE portfolio = this_portfolio() AND symbol = ? AND date = ?", key)
    for key, row in result.items():
        if saved.get(key) != row:
            con.execute(f"INSERT OR REPLACE INTO main.{table} VALUES (this_portfolio(), ?, ?, ?, ?, ?)", (*key, *row))
    return [{"symbol": s, "date": day, "shares": shares, "per_share": per_share, "amount": amount}
            for (s, day), (shares, per_share, amount) in sorted(result.items(), key=lambda r: (r[0][1], r[0][0]))]


# ------------------------------------------------------------------ added and removed cash
def cash_changes(con):
    """[{ts, date, amount}, ...], oldest first. Removed cash is negative."""
    return [{"ts": ts, "date": trading_date(ts), "amount": amount}
            for ts, amount in con.execute("SELECT ts, amount FROM cash_changes ORDER BY id")]


def counts_from(ts):
    """The New York date a change belongs to in the daily history. After the 4 PM close, that's the next day."""
    ny = datetime.fromisoformat(ts).replace(tzinfo=timezone.utc).astimezone(MARKET_TIME)
    return (ny.replace(tzinfo=None) + timedelta(hours=8)).date().isoformat()


def cash_days(start, trades, dividends, changes):
    """[(date, cash at the end of that day), ...] for each day the cash changed, oldest first.

    trades: in today's shares, as replay in app.py takes them. dividends and changes: account's in app.py
    """
    moves = {}
    for day, _, side, qty, price, *_ in trades:
        moves[day] = moves.get(day, 0) + float(qty * price) * (1 if side == "sell" else -1)
    for x in [*dividends, *changes]:
        moves[x["date"]] = moves.get(x["date"], 0) + x["amount"]
    found, cash = [], start
    for day in sorted(moves):
        cash += moves[day]
        found.append((day, round(cash, 2) + 0.0))
    return found


def cash_parts(trades, others, paid, changes, swaps=()):
    """[(date, what, amount), ...]: what moved the cash on each day, in the rows of the page's table, so that it can add up any range of days.

    trades, changes, swaps: account's in app.py. others: {what: trades} and paid: {what: payments} for everything else.
    """
    moves = {}
    def add(day, what, amount):
        moves[day, what] = moves.get((day, what), 0) + float(amount)
    for day, _, side, qty, price, *_ in trades:
        add(day, "sold" if side == "sell" else "bought", qty * price * (1 if side == "sell" else -1))
    for s in swaps:    # the cost that went from one stock to another counts as a sale and a purchase, but no cash moved
        add(s["date"], "sold", -s["moved"])
        add(s["date"], "bought", s["moved"])
    for what, rows in others.items():
        for day, _, side, qty, price, *_ in rows:
            add(day, what, qty * price * (1 if side == "sell" else -1))
    for what, rows in paid.items():
        for x in rows:
            add(x["date"], what, x["amount"])
    for c in changes:
        add(c["date"], "added" if c["amount"] > 0 else "withdrawn", c["amount"])
    return [(day, what, round(amount, 6)) for (day, what), amount in sorted(moves.items())]


def cash_router(connect, load, account):
    """load and account: app.py's, passed in because app.py imports this file."""
    router = APIRouter()

    add_script(router, "portfolio/cash.js")
    add_script(router, "portfolio/cashflow.js")

    @router.post("/api/cash")
    def change(item: Change):
        amount = round(item.amount, 2)
        data = load()[1] if item.kind == "remove" else None    # adding needs no prices, so it works without Yahoo
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")    # no trade can spend the same cash until this is saved
            if item.kind == "remove":
                now = account(con, *data)
                cash = now["free"]
                if amount > round(cash, 2):
                    rest = "The rest is invested. Sell something first to take out more." if now["cash"] == cash else "The rest is invested, or backs your short positions and sold options."
                    raise HTTPException(400, f"You can withdraw up to {money(max(cash, 0), current().currency)}. {rest}")
                amount = -min(amount, cash)    # the page shows whole cents, so removing all of it may round up
            con.execute("INSERT INTO main.cash_changes (portfolio, amount) VALUES (this_portfolio(), ?)", (amount,))
            con.execute("COMMIT")
        return {"amount": amount}

    return router
