"""What changes the cash besides trades: dividends, and money you add or remove.

Both have their own table in trades.db, and nothing here changes a trade.
"""
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from performance import MARKET_TIME, trading_date

SAME_DIVIDEND_DAYS = 3    # if Yahoo moves a dividend's date by this little, it's a correction and not a second payment


class Change(BaseModel):
    kind: str = Field(pattern="^(add|remove)$")
    amount: float = Field(ge=0.01, le=1000000000)


def create_tables(con):
    con.execute("CREATE TABLE IF NOT EXISTS cash_changes (id INTEGER PRIMARY KEY, ts TEXT DEFAULT CURRENT_TIMESTAMP, amount REAL)")
    # shares and per_share are in the shares of the ex-dividend date
    con.execute("CREATE TABLE IF NOT EXISTS dividends (symbol TEXT, date TEXT, shares REAL, per_share REAL, amount REAL,"
                "PRIMARY KEY (symbol, date))")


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


def pay_dividends(con, trades, splits, paid):
    """Every dividend so far, oldest first, after saving the new ones.

    They are worked out from the trades each time, so one can't be missed while the app is off or be paid twice.
    The saved copy keeps a payment if Yahoo later stops listing it, for example because the stock was delisted.
    """
    saved = {(s, day): tuple(rest) for s, day, *rest in con.execute("SELECT symbol, date, shares, per_share, amount FROM dividends")}
    now = earned(trades, splits, paid)

    def replaced(symbol, day):
        return any(s == symbol and abs(date.fromisoformat(d) - date.fromisoformat(day)) <= timedelta(days=SAME_DIVIDEND_DAYS)
                   for s, d in now)

    result = {**{key: row for key, row in saved.items() if not replaced(*key)}, **now}
    for key in saved.keys() - result.keys():
        con.execute("DELETE FROM dividends WHERE symbol = ? AND date = ?", key)
    for key, row in result.items():
        if saved.get(key) != row:
            con.execute("INSERT OR REPLACE INTO dividends VALUES (?, ?, ?, ?, ?)", (*key, *row))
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


def cash_router(connect, load, account):
    """load and account: app.py's, passed in because app.py imports this file."""
    router = APIRouter()

    @router.get("/cash.js")
    def script():
        return FileResponse(Path(__file__).parent / "cash.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/cashflow.js")
    def flow_script():
        return FileResponse(Path(__file__).parent / "cashflow.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.post("/api/cash")
    def change(item: Change):
        amount = round(item.amount, 2)
        data = load()[1] if item.kind == "remove" else None    # adding needs no prices, so it works without Yahoo
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")    # no trade can spend the same cash until this is saved
            if item.kind == "remove":
                cash = account(con, *data)["cash"]
                if amount > round(cash, 2):
                    raise HTTPException(400, f"You have ${max(cash, 0):,.2f} in cash, so you can't remove more than that. Sell some shares first to free up more.")
                amount = -min(amount, cash)    # the page shows whole cents, so removing all of it may round up
            con.execute("INSERT INTO cash_changes (amount) VALUES (?)", (amount,))
            con.execute("COMMIT")
        return {"amount": amount}

    return router
