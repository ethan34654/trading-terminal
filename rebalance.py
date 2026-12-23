"""Rebalancing: the trades that would bring the account back to the parts you chose. It never places a trade."""
from contextlib import closing
from math import ceil
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

MOST_TARGETS = 50


class Plan(BaseModel):
    targets: dict[str, float]                      # percent of the whole account
    ignore: float = Field(1, ge=0, le=100)         # leave a stock alone if it is off by no more than this many points


def plan(held, prices, cash, targets, ignore):
    """{symbol: shares to own afterwards}, and the cash left.

    held: {symbol: (shares, average cost)}. prices: for every stock held or with a target. targets: {symbol: percent}.
    A stock without a target stays as it is. Shares are whole, and the buys never cost more than the cash and the sells.
    """
    total = cash + sum(qty * prices[s] for s, (qty, _) in held.items())
    after = {s: qty for s, (qty, _) in held.items()}
    for symbol, percent in targets.items():
        now = after.get(symbol, 0)
        off = percent - now * prices[symbol] / total * 100
        # A target of 0 means selling all of it, however little is left
        after[symbol] = 0 if percent == 0 else now if abs(off) <= ignore else round(total * percent / 100 / prices[symbol])

    def before(symbol):
        return held.get(symbol, (0, 0))[0]

    def left():
        return cash - sum((qty - before(s)) * prices[s] for s, qty in after.items())

    # Rounding up, or stocks left slightly above their target, can cost more than there is. Trim the buys furthest above target.
    while (missing := -left()) > 0.005:
        symbol = max((s for s in after if after[s] > before(s)), key=lambda s: after[s] * prices[s] - total * targets[s] / 100)
        over = after[symbol] * prices[symbol] - total * targets[symbol] / 100
        shares = ceil(min(missing, max(over, 0)) / prices[symbol]) or 1
        after[symbol] -= min(shares, after[symbol] - before(symbol))
    return after, max(left(), 0)


def rebalance_router(connect_trades, clean, load, account):
    """All from app.py, passed in because app.py imports this file."""
    router = APIRouter()

    def connect():
        con = connect_trades()
        con.execute("CREATE TABLE IF NOT EXISTS targets (symbol TEXT PRIMARY KEY, percent REAL)")
        return con

    @router.get("/rebalance.js")
    def script():
        return FileResponse(Path(__file__).parent / "rebalance.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/targets")
    def saved():
        with closing(connect()) as con:
            return dict(con.execute("SELECT symbol, percent FROM targets ORDER BY rowid"))

    @router.post("/api/rebalance")
    def suggest(item: Plan):
        """Saves the targets, and suggests the trades that reach them."""
        targets = {clean(s): percent for s, percent in item.targets.items()}
        if not targets:
            raise HTTPException(400, "Set a target for at least one stock")
        if len(targets) > MOST_TARGETS:
            raise HTTPException(400, f"You can set targets for up to {MOST_TARGETS} stocks")
        if not all(0 <= percent <= 100 for percent in targets.values()):    # also refuses NaN
            raise HTTPException(400, "Each target must be between 0% and 100%")
        trades, data = load(*targets)
        closes = data[0]
        with closing(connect()) as con:
            now = account(con, *data, trades=trades)
        held = now["positions"]
        for symbol in {*held, *targets}:
            if not closes[symbol]:
                raise HTTPException(404, f"No data for {symbol}")
        prices = {s: closes[s][-1][1] for s in {*held, *targets}}
        total = now["cash"] + sum(qty * prices[s] for s, (qty, _) in held.items())
        if total <= 0:
            raise HTTPException(400, "Your account is empty. Add cash first.")
        kept = sum(qty * prices[s] for s, (qty, _) in held.items() if s not in targets) / total * 100
        asked = sum(targets.values())
        if asked + kept > 100.005:
            raise HTTPException(400, f"Your targets add up to {asked:.1f}%" + (f", and the stocks without a target are {kept:.1f}%" if kept else "")
                                + ". Together they can't be more than 100%.")
        after, cash = plan(held, prices, now["cash"], targets, item.ignore)
        with closing(connect()) as con:
            con.execute("BEGIN")
            con.execute("DELETE FROM targets")
            con.executemany("INSERT INTO targets VALUES (?, ?)", targets.items())
            con.execute("COMMIT")
        stocks = []
        for symbol in [*held, *(s for s in targets if s not in held)]:
            qty, avg = held.get(symbol, (0, 0))
            change = after[symbol] - qty
            stocks.append({"symbol": symbol, "price": prices[symbol], "target": targets.get(symbol),
                           "now": qty * prices[symbol] / total * 100, "after": after[symbol] * prices[symbol] / total * 100,
                           "shares": change, "profit": -change * (prices[symbol] - avg) if change < 0 else 0})
        return {"stocks": stocks, "total": total, "ignore": item.ignore,
                "cash": {"now": now["cash"] / total * 100, "after": cash / total * 100, "amount": cash, "target": max(100 - asked - kept, 0)}}

    return router
