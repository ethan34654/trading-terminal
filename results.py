"""Where the account's profit came from, stock by stock. benchmarks.py compares it with indices and funds."""
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from portfolios import current

ROOT = Path(__file__).parent


# ------------------------------------------------------------------ attribution
def attribution(now, closes, start_cash):
    """Each stock's profit so far: what it was sold for, is worth now and paid in dividends, minus what it cost."""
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
    for row in rows.values():
        row["profit"] = row["sold"] + row["value"] + row["dividends"] - row["bought"]
        row["held"] = row["symbol"] in now["positions"]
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

    @router.get("/results.js")
    def script():
        return FileResponse(ROOT / "results.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/attribution")
    def profit_by_stock():
        trades, data = load_traded()
        if not trades:
            return {"stocks": [], "total": 0, "other": 0}
        with closing(connect()) as con:
            now = account(con, *data, trades=trades)
            first_ts = con.execute("SELECT MIN(ts) FROM trades").fetchone()[0]
        start_cash = current().start
        return {**attribution(now, data[0], start_cash), "most_put_in": most_put_in(now["changes"], first_ts, start_cash)}

    return router
