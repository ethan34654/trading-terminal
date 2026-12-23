"""What the AutoTrader keeps in trades.db.

Its trades and dividends are in the same tables as everyone else's, under a portfolio of its own (see portfolios.py). So
splits, dividends, cash and performance are worked out by the same code as for the manual portfolios. The tables here
hold what only the AutoTrader has. Making them changes nothing that was in the file.
"""
import json
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone

import portfolios

from .risk import Limits

TABLES = """
CREATE TABLE IF NOT EXISTS main.autotrader (id INTEGER PRIMARY KEY CHECK (id = 1), portfolio INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'stopped',
    owner TEXT, note TEXT DEFAULT '', changed REAL, limits TEXT NOT NULL, blocked_day TEXT, created REAL);
CREATE TABLE IF NOT EXISTS main.autotrader_strategies (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, kind TEXT, setup TEXT, status TEXT DEFAULT 'paused', created REAL);
CREATE TABLE IF NOT EXISTS main.autotrader_orders (id INTEGER PRIMARY KEY AUTOINCREMENT, strategy INTEGER, symbol TEXT, side TEXT, qty INTEGER, status TEXT DEFAULT 'pending',
    key TEXT, code TEXT, reason TEXT, by_hand INTEGER DEFAULT 0, created REAL, closed REAL, trade_id INTEGER, price REAL, fill REAL, costs REAL, note TEXT DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS main.autotrader_once ON autotrader_orders (key) WHERE status != 'cancelled';
CREATE UNIQUE INDEX IF NOT EXISTS main.autotrader_one_waiting ON autotrader_orders (symbol) WHERE status = 'pending';
CREATE TABLE IF NOT EXISTS main.autotrader_log (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, kind TEXT, strategy INTEGER, symbol TEXT, text TEXT, key TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS main.autotrader_tests (strategy INTEGER PRIMARY KEY, at REAL, setup TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS main.autotrader_sectors (symbol TEXT PRIMARY KEY, sector TEXT)
"""
ORDER_COLUMNS = ("id", "strategy", "symbol", "side", "qty", "status", "key", "code", "reason", "by_hand", "created", "closed", "trade_id", "price", "fill", "costs", "note")
NAME = "AutoTrader account"
QUIET = ("signal", "hold")     # the kinds of log lines that didn't lead to anything by themselves


@dataclass(frozen=True)
class Account:
    portfolio: portfolios.Portfolio
    state: str              # running, paused or stopped
    owner: str              # the running app that pressed Resume. A restarted app is another one
    note: str
    changed: float
    limits: Limits
    blocked_day: str        # the last day that reached the daily loss limit
    created: float


def make_tables(con):
    for table in TABLES.split(";"):
        con.execute(table)


def account(con):
    """The AutoTrader's account, or None before it was made."""
    row = con.execute("SELECT portfolio, state, owner, note, changed, limits, blocked_day, created FROM main.autotrader").fetchone()
    if not row:
        return None
    portfolio = portfolios.Portfolio(*con.execute("SELECT id, name, currency, start FROM main.portfolios WHERE id = ?", (row[0],)).fetchone())
    return Account(portfolio, row[1], row[2] or "", row[3] or "", row[4], Limits(**json.loads(row[5])), row[6] or "", row[7])


def create(con, start):
    """A new portfolio in US dollars that only the AutoTrader can use. Inside a transaction."""
    name, n = NAME, 1
    while con.execute("SELECT 1 FROM main.portfolios WHERE name = ?", (name,)).fetchone():
        n += 1
        name = f"{NAME} {n}"
    now = time.time()
    made = con.execute("INSERT INTO main.portfolios (name, currency, start, created) VALUES (?, 'USD', ?, ?)", (name, start, now)).lastrowid
    con.execute("INSERT INTO main.automatic_accounts (portfolio) VALUES (?)", (made,))
    con.execute("INSERT INTO main.autotrader (id, portfolio, limits, changed, created) VALUES (1, ?, ?, ?, ?)", (made, Limits().model_dump_json(), now, now))


def set_state(con, state, note="", owner=None):
    con.execute("UPDATE main.autotrader SET state = ?, note = ?, owner = ?, changed = ?", (state, note, owner, time.time()))


def log(con, kind, text, strategy=None, symbol=None, key=None):
    """Adds a line to the activity log. A line with a key that is there already is left out."""
    con.execute("INSERT OR IGNORE INTO main.autotrader_log (at, kind, strategy, symbol, text, key) VALUES (?, ?, ?, ?, ?, ?)", (time.time(), kind, strategy, symbol, text, key))


def change_cash(con, portfolio, amount, now):
    """Saved like cash added to or removed from any other portfolio, so it is never counted as a gain or a loss."""
    ts = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    con.execute("INSERT INTO main.cash_changes (portfolio, ts, amount) VALUES (?, ?, ?)", (portfolio, ts, amount))


def strategies(con, deleted=False):
    """[{id, name, kind, status, created, settings, symbols, size, stop_loss, take_profit}, ...]"""
    found = con.execute("SELECT id, name, kind, status, created, setup FROM main.autotrader_strategies ORDER BY id").fetchall()
    return [{"id": i, "name": name, "kind": kind, "status": status, "created": created, **json.loads(setup)}
            for i, name, kind, status, created, setup in found if deleted or status != "deleted"]


def orders(con, where="1", *values):
    found = con.execute(f"SELECT {', '.join(ORDER_COLUMNS)} FROM main.autotrader_orders WHERE {where}", values)
    return [dict(zip(ORDER_COLUMNS, row)) for row in found]


def cancel_waiting(con, note, by_hand_too=False):
    """Cancels the orders that haven't filled yet, and writes that down."""
    waiting = orders(con, "status = 'pending'" + ("" if by_hand_too else " AND NOT by_hand"))
    for o in waiting:
        cancel(con, o, note)
    return len(waiting)


def cancel(con, order, note):
    con.execute("UPDATE main.autotrader_orders SET status = 'cancelled', closed = ?, note = ? WHERE id = ?", (time.time(), note, order["id"]))
    log(con, "cancel", f"Cancelled the order to {order['side']} {order['qty']} {order['symbol']}: {note}", order["strategy"], order["symbol"])


def holders(con):
    """{stock: the buy order behind the shares held now}, for the stocks whose latest filled order is a buy."""
    latest = {}
    for o in orders(con, "status = 'filled' ORDER BY id"):
        latest[o["symbol"]] = o
    return {s: o for s, o in latest.items() if o["side"] == "buy"}


def opener(connect):
    """connect with the tables above."""
    def open_file():
        con = connect()
        try:
            make_tables(con)
        except BaseException:
            con.close()
            raise
        return con
    return open_file


def read(connect):
    with closing(connect()) as con:
        return account(con)
