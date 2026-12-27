"""Several separate paper accounts, called portfolios, in one trades.db.

Trades, short sales, options, bonds, other currencies, cash, dividends, orders, alerts, reinvesting, targets and recorded mergers belong to one portfolio. The
watchlist, saved articles and screens are shared by all of them.

connect() opens trades.db for one portfolio. Reading from trades, orders and so on then gives only what belongs to it,
because temporary views with those names stand in front of the real tables. Views can't be written to, so code that
saves something names the real table and the portfolio:

    INSERT INTO main.trades (portfolio, symbol, ...) VALUES (this_portfolio(), ?, ...)

The app once had an AutoTrader, with a portfolio of its own. A trades.db from then lists that portfolio in the table
automatic_accounts. It and its trades stay in the file, but nothing shows or uses them.

Forgetting that is an error and never ends up in the wrong portfolio. The portfolio is the one the page shows, which
comes along with each request. Background checks go through all of them with use().
"""
import json
import logging
import sqlite3
import time
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from datetime import datetime
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from backend.common import currencies
from backend.common.shared import add_script

VERSION = 3                # of the tables below, kept in the file as its user_version
MOST = 10                  # portfolios. Each one is checked by itself in the background
NAME_LENGTH = 40
CHOICE = "trading_portfolio"    # the cookie with the portfolio that the page shows

# What belongs to one portfolio: {table: the columns that its view shows}
PERSONAL = {
    # price is in the portfolio's currency. local_price is what the stock cost in its own
    "trades": "id, ts, symbol, side, qty, price, COALESCE(currency, 'USD') AS currency, COALESCE(local_price, price) AS local_price",
    "cash_changes": "id, ts, amount",
    "dividends": "symbol, date, shares, per_share, amount",
    # prices of orders and alerts are in the stock's currency
    "orders": "id, placed, symbol, side, kind, qty, price, status, since, basis, closed, fill, note, limit_price, triggered, trade_id, currency",
    "smart_alerts": "id, symbol, kind, target, option, basis, met, start, reading, note, status, fired, message, seen, currency",
    "reinvested": "id, symbol, amount, trade_id",
    "reinvest_periods": "id, first, last",
    "targets": "symbol, percent, rowid AS place",
    "holding_changes": "id, kind, symbol, date, new_symbol, new_shares, per_shares, cash, price, part",
    # price and stock are per share. An option's qty is in contracts of 100 shares, and local_price, strike and stock are in US dollars
    "short_trades": "id, ts, symbol, side, qty, price, currency, local_price, note",
    "short_dividends": "symbol, date, shares, per_share, amount",
    "option_trades": "id, ts, symbol, kind, strike, expiry, side, qty, price, local_price, stock, note, trade_id",
    # price and accrued are for each 100 of face value, in the bond's currency. value is all of that in the portfolio's
    "bond_trades": "id, ts, bond, side, face, price, accrued, factor, value, currency, details",
    "bond_payments": "bond, date, kind, face, per_100, amount",
    # value is what the exchange was worth in the portfolio's currency
    "currency_trades": "id, ts, sold, sold_amount, bought, bought_amount, value",
}
# As the app made them before it had portfolios. A file from then may lack some of them.
FIRST_TABLES = """
CREATE TABLE IF NOT EXISTS trades (id INTEGER PRIMARY KEY, ts TEXT DEFAULT CURRENT_TIMESTAMP, symbol TEXT, side TEXT, qty INTEGER, price REAL);
CREATE TABLE IF NOT EXISTS cash_changes (id INTEGER PRIMARY KEY, ts TEXT DEFAULT CURRENT_TIMESTAMP, amount REAL);
CREATE TABLE IF NOT EXISTS dividends (symbol TEXT, date TEXT, shares REAL, per_share REAL, amount REAL, PRIMARY KEY (symbol, date));
CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY, placed REAL, symbol TEXT, side TEXT, kind TEXT, qty INTEGER, price REAL,
    status TEXT DEFAULT 'waiting', since REAL, basis REAL, closed REAL, fill REAL, note TEXT DEFAULT '', limit_price REAL, triggered REAL, trade_id INTEGER);
CREATE TABLE IF NOT EXISTS smart_alerts (id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, kind TEXT, target REAL, option TEXT, basis REAL, met INTEGER,
    start TEXT, reading TEXT DEFAULT '', note TEXT DEFAULT '', status TEXT DEFAULT 'on', fired REAL, message TEXT DEFAULT '', seen INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS reinvested (id INTEGER PRIMARY KEY, symbol TEXT, amount REAL, trade_id INTEGER);
CREATE TABLE IF NOT EXISTS reinvest_periods (id INTEGER PRIMARY KEY, first TEXT, last TEXT);
CREATE TABLE IF NOT EXISTS targets (symbol TEXT PRIMARY KEY, percent REAL);
CREATE TABLE IF NOT EXISTS holding_changes (id INTEGER PRIMARY KEY, kind TEXT, symbol TEXT, date TEXT, new_symbol TEXT, new_shares REAL,
    per_shares REAL, cash REAL, price REAL, part REAL);
CREATE TABLE IF NOT EXISTS journal (trade_id INTEGER PRIMARY KEY, reason TEXT, note TEXT, updated REAL)
"""
LATER_ORDER_COLUMNS = {"limit_price": "REAL", "triggered": "REAL", "trade_id": "INTEGER"}    # that the oldest files don't have
# These two allowed one row per stock, so they are made again with one per stock and portfolio
REMADE = {
    "dividends": "(portfolio INTEGER NOT NULL, symbol TEXT, date TEXT, shares REAL, per_share REAL, amount REAL, PRIMARY KEY (portfolio, symbol, date))",
    "targets": "(portfolio INTEGER NOT NULL, symbol TEXT, percent REAL, PRIMARY KEY (portfolio, symbol))",
}
NEW_COLUMNS = {"trades": ("currency TEXT", "local_price REAL"), "orders": ("currency TEXT DEFAULT 'USD'",), "smart_alerts": ("currency TEXT DEFAULT 'USD'",)}

# Version 2 added short selling and options. positions.py says how they work. Nothing in the older tables changed.
SECOND_TABLES = """
CREATE TABLE main.short_trades (id INTEGER PRIMARY KEY, portfolio INTEGER NOT NULL, ts TEXT NOT NULL, symbol TEXT, side TEXT, qty INTEGER, price REAL,
    currency TEXT, local_price REAL, note TEXT DEFAULT '');
CREATE TABLE main.short_dividends (portfolio INTEGER NOT NULL, symbol TEXT, date TEXT, shares REAL, per_share REAL, amount REAL, PRIMARY KEY (portfolio, symbol, date));
CREATE TABLE main.option_trades (id INTEGER PRIMARY KEY, portfolio INTEGER NOT NULL, ts TEXT NOT NULL, symbol TEXT, kind TEXT, strike REAL, expiry TEXT, side TEXT,
    qty REAL, price REAL, local_price REAL, stock REAL, note TEXT DEFAULT '', trade_id INTEGER);
CREATE UNIQUE INDEX main.expired_once ON option_trades (portfolio, symbol, kind, strike, expiry) WHERE note = 'expired';
CREATE TABLE main.option_prices (symbol TEXT, kind TEXT, strike REAL, expiry TEXT, day TEXT, price REAL, stock REAL, at REAL, PRIMARY KEY (symbol, kind, strike, expiry, day))
"""

# Version 3 added bonds and other currencies. bond_positions.py says how the bonds work. Nothing in the older tables changed.
THIRD_TABLES = """
CREATE TABLE main.bond_trades (id INTEGER PRIMARY KEY, portfolio INTEGER NOT NULL, ts TEXT NOT NULL, bond TEXT, side TEXT, face REAL, price REAL, accrued REAL, factor REAL,
    value REAL, currency TEXT, details TEXT);
CREATE TABLE main.bond_payments (portfolio INTEGER NOT NULL, bond TEXT, date TEXT, kind TEXT, face REAL, per_100 REAL, amount REAL, PRIMARY KEY (portfolio, bond, date, kind));
CREATE TABLE main.bond_prices (bond TEXT, day TEXT, price REAL, coupon REAL, PRIMARY KEY (bond, day));
CREATE TABLE main.inflation_index (month TEXT PRIMARY KEY, value REAL);
CREATE TABLE main.currency_trades (id INTEGER PRIMARY KEY, portfolio INTEGER NOT NULL, ts TEXT NOT NULL, sold TEXT, sold_amount REAL, bought TEXT, bought_amount REAL, value REAL)
"""

log = logging.getLogger("uvicorn.error")
upgrading = Lock()


@dataclass(frozen=True)
class Portfolio:
    id: int
    name: str
    currency: str
    start: float           # the cash it began with


# The account from before there were portfolios. It can be renamed, but not removed, and its currency never changes.
FIRST = Portfolio(1, "Main portfolio", "USD", 100000)
chosen = ContextVar("portfolio", default=FIRST)


def current():
    return chosen.get()


@contextmanager
def use(portfolio):
    """Everything inside works on this portfolio."""
    before = chosen.set(portfolio)
    try:
        yield portfolio
    finally:
        chosen.reset(before)


# ------------------------------------------------------------------ the file
def connect(path):
    """trades.db as the current portfolio sees it."""
    con = sqlite3.connect(path, isolation_level=None)
    try:
        if con.execute("PRAGMA user_version").fetchone()[0] < VERSION:
            with upgrading:
                upgrade(con, Path(path))
        number = current().id
        con.create_function("this_portfolio", 0, lambda: number)
        con.execute("PRAGMA temp_store = MEMORY")
        for table, columns in PERSONAL.items():
            con.execute(f"CREATE TEMP VIEW {table} AS SELECT {columns} FROM main.{table} WHERE portfolio = {number:d}")
    except BaseException:
        con.close()
        raise
    return con


def table_names(con):
    return {name for (name,) in con.execute("SELECT name FROM main.sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}


def rows_in(con, table):
    return con.execute(f'SELECT COUNT(*) FROM main."{table}"').fetchone()[0]


def copy_checked(path, target):
    """Writes a copy of the file at path to target, and checks that it reads back the same. Nothing is left behind if that fails."""
    partial = target.with_suffix(".partial")
    try:
        partial.unlink(missing_ok=True)
        # A connection of its own, because it sees the file without what others have changed but not finished
        with closing(sqlite3.connect(path)) as source, closing(sqlite3.connect(partial)) as copy:
            source.backup(copy)
            if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or any(
                    rows_in(copy, t) != rows_in(source, t) for t in table_names(source)):
                raise OSError("the copy differs from the original")
        partial.replace(target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise


def back_up(path, con):
    """Writes a checked copy of trades.db next to it and returns its path. con has to keep others from writing meanwhile."""
    stem = f"{path.stem}-backup-{datetime.now():%Y-%m-%d}"
    target = path.with_name(f"{stem}.db")
    n = 1
    while target.exists():    # never over an older copy
        n += 1
        target = path.with_name(f"{stem}-{n}.db")
    try:
        copy_checked(path, target)
    except (OSError, sqlite3.Error) as e:
        log.exception("Copying %s failed", path)
        raise HTTPException(500, f"Your trades couldn't be copied to a backup, so nothing was changed ({e}). Check that the disk isn't full, then reload the page.")
    return target


def complete_orders(con):
    """Adds the newer columns to the orders of the oldest files, and finds the trade that each filled order made."""
    have = {row[1] for row in con.execute("PRAGMA main.table_info(orders)")}
    for name, kind in LATER_ORDER_COLUMNS.items():
        if name not in have:
            con.execute(f"ALTER TABLE main.orders ADD COLUMN {name} {kind}")
    if "trade_id" in have:
        return
    filled = con.execute("SELECT id, symbol, side, qty, fill, closed FROM main.orders WHERE status = 'filled' ORDER BY closed, id").fetchall()
    for order_id, symbol, side, qty, fill, closed in filled:
        con.execute("UPDATE main.orders SET trade_id = (SELECT MIN(id) FROM main.trades WHERE symbol = ? AND side = ? AND qty = ? AND price = ? "
                    "AND ts >= strftime('%Y-%m-%d %H:%M:%S', ?, 'unixepoch') AND id NOT IN (SELECT trade_id FROM main.orders WHERE trade_id IS NOT NULL)) "
                    "WHERE id = ?", (symbol, side, qty, fill, int(closed), order_id))


def upgrade(con, path):
    """Makes the tables, or brings an older file up to date.

    An older file is copied first. Then either all of the change is saved or none of it.
    """
    con.execute("BEGIN IMMEDIATE")    # nobody else can write until this is done
    try:
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if version >= VERSION:    # another request was first
            con.execute("ROLLBACK")
            return
        if table_names(con):
            log.info("Saved a copy of your trades as %s before changing the file", back_up(path, con).name)
        if version < 1:
            add_portfolios(con)
        for since, tables in ((2, SECOND_TABLES), (3, THIRD_TABLES)):
            for table in tables.split(";") if version < since else ():
                con.execute(table)
        con.execute(f"PRAGMA user_version = {VERSION}")
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise


def add_portfolios(con):
    """Turns the account of a file from before version 1 into the first portfolio, and checks that every row reads back the same."""
    for table in FIRST_TABLES.split(";"):
        con.execute(table)
    complete_orders(con)

    def everything(where=""):
        found = {}
        for table, columns in OLD_COLUMNS.items():
            found[table] = con.execute(f"SELECT {columns} FROM main.{table} {where} ORDER BY rowid").fetchall()
        return found

    before = everything()
    for table in OLD_COLUMNS:
        if table in REMADE:
            con.execute(f"ALTER TABLE main.{table} RENAME TO old_{table}")
            con.execute(f"CREATE TABLE main.{table} {REMADE[table]}")
            con.execute(f"INSERT INTO main.{table} (portfolio, {OLD_COLUMNS[table]}) SELECT 1, {OLD_COLUMNS[table]} FROM main.old_{table} ORDER BY rowid")
            con.execute(f"DROP TABLE main.old_{table}")
            continue
        for column in ("portfolio INTEGER NOT NULL DEFAULT 1", *NEW_COLUMNS.get(table, ())):
            con.execute(f"ALTER TABLE main.{table} ADD COLUMN {column}")
    con.execute("CREATE TABLE main.portfolios (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE COLLATE NOCASE, currency TEXT, start REAL,"
                "benchmarks TEXT, created REAL)")    # AUTOINCREMENT, so that a page that still shows a removed one can't reach another
    con.execute("INSERT INTO main.portfolios (id, name, currency, start, created) VALUES (?, ?, ?, ?, ?)", (*asdict(FIRST).values(), time.time()))
    if everything("WHERE portfolio = 1") != before:
        raise HTTPException(500, "Your trades didn't read back the same after the change, so it was undone. Nothing was lost.")


OLD_COLUMNS = {
    "trades": "id, ts, symbol, side, qty, price", "cash_changes": "id, ts, amount", "dividends": "symbol, date, shares, per_share, amount",
    "orders": "id, placed, symbol, side, kind, qty, price, status, since, basis, closed, fill, note, limit_price, triggered, trade_id",
    "smart_alerts": "id, symbol, kind, target, option, basis, met, start, reading, note, status, fired, message, seen",
    "reinvested": "id, symbol, amount, trade_id", "reinvest_periods": "id, first, last", "targets": "symbol, percent",
    "holding_changes": "id, kind, symbol, date, new_symbol, new_shares, per_shares, cash, price, part",
}


# ------------------------------------------------------------------ portfolios
def saved(con):
    """The person's portfolios, without the account of the former AutoTrader if the file has one."""
    unused = {number for (number,) in con.execute("SELECT portfolio FROM automatic_accounts")} if "automatic_accounts" in table_names(con) else set()
    return [Portfolio(*row) for row in con.execute("SELECT id, name, currency, start FROM portfolios ORDER BY id") if row[0] not in unused]


def every(connect):
    """All portfolios, for the background checks."""
    with closing(connect()) as con:
        return saved(con)


class Named(BaseModel):
    name: str = Field(max_length=NAME_LENGTH)

    @field_validator("name")
    @classmethod
    def tidy(cls, name):
        name = " ".join(name.split())
        if not name:
            raise ValueError("Empty name")
        return name


class New(Named):
    currency: str
    start: float = Field(ge=1, le=1_000_000_000, allow_inf_nan=False)


class ChoosePortfolio:
    """Works out which portfolio each request is about.

    The page names its own in a header, so that two windows can show different ones. Plain links, such as downloads,
    can't send a header and use the cookie.
    """
    def __init__(self, app, connect):
        self.app, self.connect = app, connect

    def find(self, asked, cookie):
        with closing(self.connect()) as con:
            by_id = {str(p.id): p for p in saved(con)}
        if asked:
            return by_id.get(asked)
        return by_id.get(cookie) or by_id["1"]

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not (scope["path"] == "/" or scope["path"].startswith("/api/")):
            return await self.app(scope, receive, send)
        headers = {name: value.decode("latin-1") for name, value in scope["headers"] if name in (b"x-portfolio", b"cookie")}
        try:
            cookie = SimpleCookie(headers.get(b"cookie", "")).get(CHOICE)
        except CookieError:
            cookie = None
        try:
            found = await run_in_threadpool(self.find, headers.get(b"x-portfolio"), cookie and cookie.value)
        except HTTPException as e:
            return await JSONResponse({"detail": e.detail}, e.status_code)(scope, receive, send)
        if not found:
            return await JSONResponse({"detail": "This portfolio was removed. Reload the page."}, 410)(scope, receive, send)
        with use(found):
            await self.app(scope, receive, send)


def page(path):
    """index.html, told which portfolio it shows. Its scripts need the currency before they can write any amount."""
    told = json.dumps(asdict(current())).replace("<", "\\u003c")
    return Path(path).read_text(encoding="utf-8").replace("/* PORTFOLIO */ null", told, 1)


def portfolios_router(connect, path, whole):
    """connect and whole: app.py's connect and portfolio. path: a function that gives where trades.db is."""
    router = APIRouter()

    add_script(router, "portfolio/portfolios.js")

    @router.get("/api/portfolios")
    def listing():
        """Needs no prices."""
        return {"portfolios": [asdict(p) for p in every(connect)], "current": current().id, "most": MOST, "currencies": currencies.NAMES}

    @router.get("/api/portfolios/values")
    def values():
        """What each one is worth, and all of them together in the current one's currency."""
        rows, total, target = [], 0, current().currency
        for p in every(connect):
            row = {"id": p.id}
            try:
                with use(p):
                    now = whole()
                row.update(total=now["total"], cash=now["cash"], put_in=p.start + sum(c["amount"] for c in now["cash_changes"]), stocks=len(now["holdings"]))
                row["return"] = now["return"]
                if total is not None:
                    total += now["total"] * currencies.rate(p.currency, target)
            except HTTPException as e:
                row["error"], total = e.detail, None
            rows.append(row)
        return {"portfolios": rows, "together": total, "currency": target}

    def refuse_taken(con, name, number=0):
        if con.execute("SELECT 1 FROM portfolios WHERE name = ? AND id != ?", (name, number)).fetchone():
            raise HTTPException(400, f"You already have a portfolio called {name}")

    @router.post("/api/portfolios")
    def add(new: New):
        if new.currency not in currencies.NAMES:
            raise HTTPException(400, "Pick a currency from the list")
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            if len(saved(con)) >= MOST:
                raise HTTPException(400, f"You can have up to {MOST} portfolios. Remove one first.")
            refuse_taken(con, new.name)
            start = round(new.start, 2)
            made = con.execute("INSERT INTO portfolios (name, currency, start, created) VALUES (?, ?, ?, ?)", (new.name, new.currency, start, time.time())).lastrowid
            con.execute("COMMIT")
        return asdict(Portfolio(made, new.name, new.currency, start))

    @router.put("/api/portfolios/{number}")
    def rename(number: int, new: Named):
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            refuse_taken(con, new.name, number)
            if number not in {p.id for p in saved(con)}:
                raise HTTPException(404, "That portfolio was removed")
            con.execute("UPDATE portfolios SET name = ? WHERE id = ?", (new.name, number))
            con.execute("COMMIT")
        return {"id": number, "name": new.name}

    @router.delete("/api/portfolios/{number}")
    def remove(number: int):
        """Removes a portfolio with its trades, orders, alerts and notes, after saving a copy of the whole file."""
        if number == FIRST.id:
            raise HTTPException(400, "Your first portfolio can't be removed")
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            if number not in {p.id for p in saved(con)}:
                raise HTTPException(404, "That portfolio was removed already")
            copy = back_up(Path(path()), con)
            con.execute("DELETE FROM journal WHERE trade_id IN (SELECT id FROM main.trades WHERE portfolio = ?)", (number,))
            for table in PERSONAL:
                con.execute(f"DELETE FROM main.{table} WHERE portfolio = ?", (number,))
            if "bond_list" in table_names(con):    # bonds.py makes it when you first open its tab
                con.execute("DELETE FROM main.bond_list WHERE portfolio = ?", (number,))
            if "private_investments" in table_names(con):    # private_investments.py, in the same way
                con.execute("DELETE FROM main.private_flows WHERE investment IN (SELECT id FROM main.private_investments WHERE portfolio = ?)", (number,))
                con.execute("DELETE FROM main.private_investments WHERE portfolio = ?", (number,))
            con.execute("DELETE FROM portfolios WHERE id = ?", (number,))
            con.execute("COMMIT")
        return {"id": number, "copy": copy.name}

    return router
