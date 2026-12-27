"""Where the account's profit came from, stock by stock. benchmarks.py compares it with indices and funds."""
from contextlib import closing

from fastapi import APIRouter, HTTPException

from backend.common.shared import add_script
from backend.portfolio.portfolios import current
from backend.portfolio.positions import Series, first_moment, title
from backend.trails import account as how, traced


# ------------------------------------------------------------------ attribution
def attribution(now, closes, start_cash):
    """Each stock's profit so far: what it was sold for, is worth now and paid in dividends, minus what it cost.

    A stock's short sales are a row of their own, and so are all its options together, each bond and each other currency.
    """
    rows = {}
    for _, symbol, side, qty, price, *_ in now["trades"]:
        row = rows.setdefault(symbol, {"symbol": symbol, "bought": 0, "sold": 0, "value": 0, "dividends": 0})
        row["bought" if side == "buy" else "sold"] += float(qty * price)
    for d in now["dividends"]:
        rows[d["symbol"]]["dividends"] += d["amount"]
    for symbol, (qty, _) in now["positions"].items():
        if not closes[symbol]:
            raise HTTPException(404, f"No data for {symbol}")
        rows[symbol]["value"] = qty * closes[symbol][-1][1]
    book = now["book"]

    def other(symbol, what):
        return rows.setdefault((symbol, what), {"symbol": f"{symbol} {what}".strip(), "stock": symbol, "bought": 0, "sold": 0, "value": 0, "dividends": 0})

    for _, key, side, qty, price in book.trades:
        row = other(key.removeprefix("short:"), "short sales") if isinstance(key, str) else other(key.symbol, "options") if isinstance(key, Series) else other(title(key), "")
        row["bought" if side == "buy" else "sold"] += float(qty * price)
    for d in book.dividends:
        other(d["symbol"], "short sales")["dividends"] += d["amount"]
    for p in book.interest:
        other(p["name"], "")["dividends"] += p["amount"]
    for key, (amount, _) in [*book.bonds.items(), *book.money.items()] if not book.empty else ():
        other(title(key), "").update(value=amount * book.other_price(key), held=True)
    if not book.empty:
        for row in book.short_list():
            other(row["symbol"], "short sales").update(value=row["value"], held=True)
        for row in book.option_list():
            found = other(row["symbol"], "options")
            found["value"] += row["value"]
            found["held"] = True
    for row in rows.values():
        row["profit"] = row["sold"] + row["value"] + row["dividends"] - row["bought"]
        row["held"] = row.get("held", False) if "stock" in row else row["symbol"] in now["positions"]
    total = now["cash"] + sum(r["value"] for r in rows.values()) - start_cash - sum(c["amount"] for c in now["changes"])
    other = total - sum(r["profit"] for r in rows.values())    # anything else that ever changes the cash
    return {"stocks": sorted(rows.values(), key=lambda r: -r["profit"]), "total": total, "other": other if abs(other) >= 0.01 else 0}


def most_put_in(changes, first_ts, start_cash):
    """The most money the account has had put in at one time, as in app.py's performance."""
    now = most = start_cash + sum(c["amount"] for c in changes if c["ts"] <= first_ts)
    for c in changes:
        if c["ts"] > first_ts:
            now += c["amount"]
            most = max(most, now)
    return most


# ------------------------------------------------------------------ web
def results_router(connect, load_traded, account):
    """All from app.py, passed in because app.py imports this file."""
    router = APIRouter()

    add_script(router, "portfolio/results.js")

    @router.get("/api/attribution")
    @traced(how.attribution)
    def profit_by_stock():
        trades, data = load_traded()
        with closing(connect()) as con:
            first_ts = first_moment(con)
        if not first_ts:
            return {"stocks": [], "total": 0, "other": 0}
        with closing(connect()) as con:
            now = account(con, *data, trades=trades)
        start_cash = current().start
        return {**attribution(now, data[0], start_cash), "most_put_in": most_put_in(now["changes"], first_ts, start_cash)}

    return router
