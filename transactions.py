"""Transaction log: everything that ever moved cash or shares in the account, and every order, with the cash after each step.

It is worked out from the saved trades, orders, cash changes and dividends each time, so it can't drift away from them.
The last balance is checked against the cash the rest of the app shows.
"""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from holding_changes import saved_changes
from orders import opening

KINDS = {"buy": "Buy", "sell": "Sell", "dividend": "Dividend", "cash": "Cash added or removed", "order": "Order", "split": "Stock split", "change": "Merger or spin-off"}


def has(con, table):
    return con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone() is not None


def query(con, table, sql):
    """The rows as dicts, or none if the section that makes the table was never used."""
    if not has(con, table):
        return []
    found = con.execute(sql)
    names = [c[0] for c in found.description]
    return [dict(zip(names, row)) for row in found]


def seconds(ts):
    return datetime.fromisoformat(ts).replace(tzinfo=timezone.utc).timestamp()


def shares(n):
    return f"{n:,g} share{'' if n == 1 else 's'}"


def order_text(o):
    price = f"${o['price']:,.2f}"
    if o["kind"] == "stop-limit" and o["limit_price"]:
        price += f", limit ${o['limit_price']:,.2f}"
    return f"{o['kind'].capitalize()} order to {o['side']} {shares(o['qty'])} at {price}"


def entries(con, start, now=None):
    """Every transaction, oldest first, with the cash after each one that changed it.

    start: the cash the account began with. now: app.py's account(), or None if prices are unavailable. Then splits and
    mergers are left out, and there are no balances, because a leftover part of a share may have been paid out in cash.
    """
    found = []

    def add(when, kind, text, symbol="", amount=0.0, qty=None, price=None, ref="", note="", day=None):
        # day: for what has a date but no time. It counts from the market's opening.
        found.append({"time": when, "day": day, "kind": kind, "symbol": symbol, "text": text, "qty": qty, "price": price,
                      "amount": float(amount), "ref": ref, "note": note})

    orders = query(con, "orders", "SELECT id, placed, symbol, side, kind, qty, price, limit_price, status, closed, note, trade_id FROM orders ORDER BY id")
    by_order = {o["trade_id"]: o for o in orders if o["trade_id"]}
    reinvested = {r["trade_id"] for r in query(con, "reinvested", "SELECT trade_id FROM reinvested WHERE trade_id IS NOT NULL")}
    for t in query(con, "trades", "SELECT id, ts, symbol, side, qty, price FROM trades ORDER BY id"):
        order = by_order.get(t["id"])
        how = f"order {order['id']} filled" if order else "reinvested dividends" if t["id"] in reinvested else "at the latest price"
        cost = t["qty"] * t["price"]
        add(seconds(t["ts"]), t["side"], f"{'Bought' if t['side'] == 'buy' else 'Sold'} {shares(t['qty'])}, {how}", t["symbol"],
            -cost if t["side"] == "buy" else cost, t["qty"], t["price"], f"Trade {t['id']}")
    for o in orders:
        add(o["placed"], "order", f"{order_text(o)}, placed", o["symbol"], ref=f"Order {o['id']}", note=o["note"] if o["status"] == "waiting" else "")
        if o["status"] == "cancelled":
            add(o["closed"], "order", f"{order_text(o)}, cancelled", o["symbol"], ref=f"Order {o['id']}", note=o["note"] or "")
    for c in query(con, "cash_changes", "SELECT id, ts, amount FROM cash_changes ORDER BY id"):
        add(seconds(c["ts"]), "cash", "You added cash" if c["amount"] > 0 else "You removed cash", amount=c["amount"], ref=f"Cash {c['id']}")
    dividends = now["dividends"] if now else query(con, "dividends", "SELECT symbol, date, shares, per_share, amount FROM dividends ORDER BY date, symbol")
    for d in dividends:
        add(opening(d["date"]), "dividend", f"Dividend for {shares(d['shares'])}", d["symbol"], d["amount"], d["shares"], d["per_share"], day=d["date"])
    if now:
        for s in now["splits"]:
            add(opening(s["date"]), "split", f"Split {s['new']}-for-{s['old']}", s["symbol"], s["cash"], day=s["date"],
                note="The leftover part of a share was paid out in cash" if s["cash"] else "")
        recorded = {c["id"]: c for c in saved_changes(con)}
        for s in now["swaps"]:
            c = recorded.get(s["id"])
            if c:
                got = f", received {shares(s['received'])} of {c['new_symbol']}" if c["new_symbol"] else ""
                add(opening(s["date"]), "change", f"{c['kind'].capitalize()} for {shares(s['shares'])}{got}", c["symbol"], s["cash"], day=s["date"], ref=f"Change {c['id']}")

    # Splits come before that day's other changes, and an order is placed before it is filled
    rank = {"split": 0, "change": 1, "dividend": 2, "order": 3}
    found.sort(key=lambda e: (e["time"], rank.get(e["kind"], 4)))
    cash = start
    for e in found:
        cash += e["amount"]
        e["balance"] = round(cash, 2) + 0.0 if now else None
    return found


def load_log(connect, load, account, start):
    """The log, newest first, and whether it adds up to the account's cash."""
    now, problem = None, None
    try:
        _, data = load()
    except HTTPException as e:
        problem = e.detail
    with closing(connect()) as con:
        if not problem:
            try:
                now = account(con, *data)
            except HTTPException as e:
                problem = e.detail
        found = entries(con, start, now)
    last = found[-1]["balance"] if found else start
    return {"entries": found[::-1], "kinds": KINDS, "start": start, "problem": problem,
            "cash": now and now["cash"], "matches": bool(now) and abs(last - now["cash"]) < 0.011}


def transactions_router(connect, load, account, start):
    router = APIRouter()

    @router.get("/transactions.js")
    def script():
        return FileResponse(Path(__file__).parent / "transactions.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/transactions")
    def listing():
        return load_log(connect, load, account, start)

    return router
