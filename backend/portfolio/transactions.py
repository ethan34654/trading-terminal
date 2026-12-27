"""Transaction log: everything that ever moved cash or shares in the account, and every order, with the cash after each step.

It covers the open portfolio, with amounts in its currency. It is worked out from the saved trades, orders, cash changes and dividends each time, so it can't drift away from them.
The last balance is checked against the cash the rest of the app shows.
"""
from contextlib import closing
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from backend.bonds import bond_positions
from backend.common.currencies import money
from backend.common.shared import add_script
from backend.portfolio import portfolios
from backend.portfolio.holding_changes import saved_changes
from backend.portfolio.positions import EXPIRED, FORCED, SHARES, currency_rows, strike_text
from backend.portfolio.positions import written as day_text
from backend.trade.orders import opening
from backend.trails import account as how, traced

KINDS = {"buy": "Buy", "sell": "Sell", "dividend": "Dividend", "cash": "Cash added or withdrawn", "order": "Order", "split": "Stock split", "change": "Merger or spin-off", "short": "Short sale", "option": "Option", "bond": "Bond", "interest": "Bond interest", "currency": "Currency exchange"}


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
    price = money(o["price"], o["currency"])    # orders are in the stock's own currency
    if o["kind"] == "stop-limit" and o["limit_price"]:
        price += f", limit {money(o['limit_price'], o['currency'])}"
    return f"{o['kind'].capitalize()} order to {o['side']} {shares(o['qty'])} at {price}"


def entries(con, start, now=None):
    """Every transaction, oldest first, with the cash after each one that changed it.

    start: the cash the account began with. now: app.py's account(), or None if prices are unavailable. Then splits and
    mergers are left out, and there are no balances, because a leftover part of a share may have been paid out in cash.
    """
    found = []

    def add(when, kind, text, symbol="", amount=0.0, qty=None, price=None, ref="", note="", day=None, local=None):
        # local: (price, currency) if the stock trades in another one. day: for what has a date but no time. It counts from the market's opening.
        found.append({"time": when, "day": day, "kind": kind, "symbol": symbol, "text": text, "qty": qty, "price": price, "local": local,
                      "amount": float(amount), "ref": ref, "note": note})

    orders = query(con, "orders", "SELECT id, placed, symbol, side, kind, qty, price, limit_price, status, closed, note, trade_id, currency FROM orders ORDER BY id")
    by_order = {o["trade_id"]: o for o in orders if o["trade_id"]}
    reinvested = {r["trade_id"] for r in query(con, "reinvested", "SELECT trade_id FROM reinvested WHERE trade_id IS NOT NULL")}
    by_option = {number for (number,) in con.execute("SELECT trade_id FROM option_trades WHERE trade_id IS NOT NULL")}
    for t in query(con, "trades", "SELECT id, ts, symbol, side, qty, price, currency, local_price FROM trades ORDER BY id"):
        order = by_order.get(t["id"])
        how = f"order {order['id']} filled" if order else "reinvested dividends" if t["id"] in reinvested else "because an option you had sold expired" if t["id"] in by_option else "at the latest price"
        cost = t["qty"] * t["price"]
        add(seconds(t["ts"]), t["side"], f"{'Bought' if t['side'] == 'buy' else 'Sold'} {shares(t['qty'])}, {how}", t["symbol"],
            -cost if t["side"] == "buy" else cost, t["qty"], t["price"], f"Trade {t['id']}",
            local=None if t["currency"] == portfolios.current().currency else (t["local_price"], t["currency"]))
    forced = "The app bought this back, because too little cash was behind it"
    for t in query(con, "short_trades", "SELECT id, ts, symbol, side, qty, price, currency, local_price, note FROM short_trades ORDER BY id"):
        amount = t["qty"] * t["price"]
        add(seconds(t["ts"]), "short", f"{'Shorted' if t['side'] == 'short' else 'Bought back'} {shares(t['qty'])}", t["symbol"], amount if t["side"] == "short" else -amount, t["qty"], t["price"], f"Short sale {t['id']}",
            forced if t["note"] == FORCED else "", local=None if t["currency"] == portfolios.current().currency else (t["local_price"], t["currency"]))
    for t in query(con, "option_trades", "SELECT id, ts, symbol, kind, strike, expiry, side, qty, price, local_price, stock, note, trade_id FROM option_trades ORDER BY id"):
        amount, over = t["qty"] * SHARES * t["price"], t["note"] == EXPIRED
        what = f"{t['qty']:g} contract{'' if t['qty'] == 1 else 's'}, {strike_text(t['strike'])} {t['kind']} until {day_text(t['expiry'])}"
        add(seconds(t["ts"]), "option", f"Expired: {what}, with {t['symbol']} at {money(t['stock'])}" if over else f"{'Bought' if t['side'] == 'buy' else 'Sold'} {what}", t["symbol"], amount if t["side"] == "sell" else -amount,
            t["qty"] * SHARES, t["price"], f"Option {t['id']}", forced if t["note"] == FORCED else "It ended without value" if over and not t["price"] else "" if over else t["note"],
            local=None if portfolios.current().currency == "USD" else (t["local_price"], "USD"))
    for d in now["book"].dividends if now else query(con, "short_dividends", "SELECT symbol, date, shares, per_share, -amount AS amount FROM short_dividends ORDER BY date, symbol"):
        add(opening(d["date"]), "dividend", f"Dividend you owed for {shares(d['shares'])} you were short", d["symbol"], d["amount"], d["shares"], d["per_share"], day=d["date"])
    home = portfolios.current().currency
    for t in bond_positions.rows_of(con):
        local = None if t["currency"] == home else ((t["price"] + t["accrued"]) * t["factor"], t["currency"])
        grown = f", times {t['factor']:.4f} for inflation" if t["factor"] != 1 else ""
        add(seconds(t["ts"]), "bond", f"{'Bought' if t['side'] == 'buy' else 'Sold'} {money(t['face'], t['currency'])} of face value of {bond_positions.label(t['details'])}, at {t['price']:.2f} plus {t['accrued']:.2f} of interest{grown}",
            amount=t["value"] if t["side"] == "sell" else -t["value"], qty=t["face"] / 100, price=t["value"] / t["face"] * 100, ref=f"Bond {t['id']}", note="The price is for each 100 of face value", local=local)
    for t in currency_rows(con):
        add(seconds(t["ts"]), "currency", f"Exchanged {money(t['sold_amount'], t['sold'])} for {money(t['bought_amount'], t['bought'])}", amount=t["value"] if t["bought"] == home else -t["value"] if t["sold"] == home else 0, ref=f"Exchange {t['id']}",
            note=f"1 {t['sold']} was {t['bought_amount'] / t['sold_amount']:,.6g} {t['bought']}")
    if now:
        paid, back = now["book"].interest, now["book"].repaid
    else:
        names = {t["bond"]: bond_positions.label(t["details"]) for t in bond_positions.rows_of(con)}
        rows = [{**p, "name": names.get(p["bond"], p["bond"])} for p in query(con, "bond_payments", "SELECT bond, date, kind, face, per_100, amount FROM bond_payments ORDER BY date, bond")]
        paid, back = [[p for p in rows if p["kind"] == kind] for kind in ("interest", "face")]
    for p in paid:
        add(opening(p["date"]), "interest", f"Interest of {p['per_100']:.4g} for each 100 of {p['name']}", amount=p["amount"], qty=p["face"] / 100, price=p["amount"] / p["face"] * 100, day=p["date"])
    for p in back:
        add(opening(p["date"]), "bond", f"{p['name']} was paid back at its maturity", amount=p["amount"], qty=p["face"] / 100, price=p["amount"] / p["face"] * 100, day=p["date"])
    for o in orders:
        add(o["placed"], "order", f"{order_text(o)}, placed", o["symbol"], ref=f"Order {o['id']}", note=o["note"] if o["status"] == "waiting" else "")
        if o["status"] == "cancelled":
            add(o["closed"], "order", f"{order_text(o)}, cancelled", o["symbol"], ref=f"Order {o['id']}", note=o["note"] or "")
    for c in query(con, "cash_changes", "SELECT id, ts, amount FROM cash_changes ORDER BY id"):
        add(seconds(c["ts"]), "cash", "You added cash" if c["amount"] > 0 else "You withdrew cash", amount=c["amount"], ref=f"Cash {c['id']}")
    dividends = now["dividends"] if now else query(con, "dividends", "SELECT symbol, date, shares, per_share, amount FROM dividends ORDER BY date, symbol")
    for d in dividends:
        add(opening(d["date"]), "dividend", f"Dividend for {shares(d['shares'])}", d["symbol"], d["amount"], d["shares"], d["per_share"], day=d["date"])
    if now:
        for s in [*now["splits"], *now["book"].split_notes]:
            add(opening(s["date"]), "split", f"Split {s['new']}-for-{s['old']}", s["symbol"], s["cash"], day=s["date"],
                note="The leftover part of a share was paid out in cash" if s["cash"] > 0 else "The leftover part of a share you were short was bought back" if s["cash"] else "")
        recorded = {c["id"]: c for c in saved_changes(con)}
        for s in now["swaps"]:
            c = recorded.get(s["id"])
            if c:
                got = f", received {shares(s['received'])} of {c['new_symbol']}" if c["new_symbol"] else ""
                add(opening(s["date"]), "change", f"{c['kind'].capitalize()} for {shares(s['shares'])}{got}", c["symbol"], s["cash"], day=s["date"], ref=f"Change {c['id']}")
        for s in now["book"].swaps:
            c = recorded[s["id"]]
            got = f", now short {shares(s['received'])} of {c['new_symbol']}" if c["new_symbol"] else ""
            add(opening(s["date"]), "change", f"{c['kind'].capitalize()} for {shares(s['shares'])} you were short{got}", c["symbol"], s["cash"], day=s["date"], ref=f"Change {c['id']}")

    # Splits come before that day's other changes, and an order is placed before it is filled
    rank = {"split": 0, "change": 1, "dividend": 2, "order": 3}
    found.sort(key=lambda e: (e["time"], rank.get(e["kind"], 4)))
    cash = start
    for e in found:
        cash += e["amount"]
        e["balance"] = round(cash, 2) + 0.0 if now else None
    return found


def load_log(connect, load, account):
    """The log, newest first, and whether it adds up to the account's cash."""
    now, problem, start = None, None, portfolios.current().start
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


def transactions_router(connect, load, account):
    router = APIRouter()

    add_script(router, "portfolio/transactions.js")

    @router.get("/api/transactions")
    @traced(how.transactions)
    def listing():
        return load_log(connect, load, account)

    return router
