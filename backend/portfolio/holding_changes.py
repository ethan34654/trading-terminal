"""Mergers and spin-offs that change what you hold.

Free data doesn't say what holders received, so you record the terms once and the app works out the rest. Nothing here
changes a saved trade: like splits, the swaps are worked out from the trades each time, and removing a record undoes it.
"""
from contextlib import closing
from datetime import date, datetime, timedelta
from fractions import Fraction

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.common import currencies
from backend.portfolio import portfolios
from backend.portfolio.performance import MARKET_TIME, trading_date

COLUMNS = ("id", "kind", "symbol", "date", "new_symbol", "new_shares", "per_shares", "cash", "price", "part")
MATCH_DAYS = 3      # between the day you typed and the day Yahoo lists the spin-off as a split
PRICE_DAYS = 7      # how long after the change the new stock may have its first price
MISFIT = 2          # times too much or too little for the terms to fit the prices


class Change(BaseModel):
    kind: str = Field(pattern="^(merger|spin-off)$")
    symbol: str
    date: date
    new_symbol: str = ""
    new_shares: float = Field(0, ge=0, le=1_000_000, allow_inf_nan=False)
    per_shares: float = Field(1, gt=0, le=1_000_000, allow_inf_nan=False)
    cash: float = Field(0, ge=0, le=1_000_000, allow_inf_nan=False)


# ------------------------------------------------------------------ saved changes
def saved_changes(con):
    """Every recorded merger and spin-off, oldest first.

    Holders got new_shares of new_symbol for every per_shares of symbol, and cash per share. price is the new stock's on that
    day, in that day's shares, and part is how much of the cost goes to a spun-off company. Both are saved so that the past
    never moves. cash and price are in the portfolio's currency.
    """
    return [dict(zip(COLUMNS, row)) for row in con.execute(f"SELECT {', '.join(COLUMNS)} FROM holding_changes ORDER BY date, id")]


def received(con):
    """The stocks that holders got from them."""
    return [s for (s,) in con.execute("SELECT DISTINCT new_symbol FROM holding_changes WHERE new_symbol != ''")]


def shorted(con):
    """[(date, symbol), ...] of every short sale."""
    return [(trading_date(ts), s) for ts, s in con.execute("SELECT ts, symbol FROM short_trades WHERE side = 'short'")]


# ------------------------------------------------------------------ working out a swap. splits.py calls these
def looks_odd(ratio):
    """Whether Yahoo's split is more likely a spin-off or a small stock dividend, such as 1253-for-1000."""
    ratio = Fraction(ratio).limit_denominator(10000)
    return min(ratio.numerator, ratio.denominator) > 20


def days_apart(a, b):
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def average(trades, symbol):
    """The average cost of a share held after these trades."""
    held = avg = 0
    for _, s, side, qty, price, *_ in trades:
        if s != symbol:
            continue
        if side == "buy":
            avg = (held * avg + qty * price) / (held + qty)
        held += qty if side == "buy" else -qty
    return avg


def exchange(action, day, shares, units, avg, old_ahead, new_ahead, is_listed):
    """The trades that swap a holding, what is left of it, the whole new shares, and a summary.

    shares: held, in that day's shares. units: the same in today's shares, before the change.
    old_ahead, new_ahead: today's shares for each share of that day. is_listed: whether Yahoo lists it as a split.

    What you paid goes along with the shares, so a swap by itself is neither a profit nor a loss. Cash is a sale, and
    a leftover part of a new share is sold at its price of that day, as after a split.
    """
    old, new, price = action["symbol"], action["new_symbol"], action["price"]
    got = shares * Fraction(str(action["new_shares"])) / Fraction(str(action["per_shares"]))
    rows, kept, moved, cash = [], 0, 0.0, 0.0
    if action["kind"] == "merger":
        paid = action["cash"] * float(shares)
        for_cash = Fraction(paid / (paid + float(got) * price)).limit_denominator(1_000_000) if got else Fraction(1)
        if paid and for_cash:
            rows.append((day, old, "sell", units * for_cash, paid / float(units * for_cash)))
            cash += paid
        if for_cash < 1:
            rows.append((day, old, "sell", units * (1 - for_cash), avg))
            moved = float(units * (1 - for_cash)) * avg
    else:
        kept = shares
        if is_listed:    # Yahoo's split turned the new company's value into extra old shares, so those are what is swapped
            extra = units - shares * old_ahead
            rows.append((day, old, "sell", extra, avg))
            moved = float(extra) * avg
        else:
            rows += [(day, old, "sell", units, avg), (day, old, "buy", units, avg * (1 - action["part"]))]
            moved = float(units) * avg * action["part"]
    if got:
        rows.append((day, new, "buy", got * new_ahead, moved / float(got * new_ahead)))
        part = got - got // 1
        if part:
            rows.append((day, new, "sell", part * new_ahead, price / float(new_ahead)))
            cash += float(part) * price
    # Everything bought here was paid for with other shares, not with cash
    swapped = sum(float(q) * p for _, _, side, q, p in rows if side == "buy")
    return rows, kept, got // 1, {"id": action["id"], "date": day, "shares": float(shares), "received": int(got // 1), "cash": cash,
                                  "moved": swapped}


# ------------------------------------------------------------------ checks before saving
def split_factor(splits, day):
    """Today's shares for each share of that day."""
    total = 1
    for d, ratio in splits:
        if d > day:
            total *= ratio
    return total


def price_on(closes, splits, day):
    """The first close from that day on, in that day's shares, or None if there is none within a week."""
    found = next((c for d, c in closes if d >= day), None)
    first = next((d for d, _ in closes if d >= day), None)
    return found * split_factor(splits, day) if first and days_apart(first, day) <= PRICE_DAYS else None


def price_before(closes, splits, day):
    found = [c for d, c in closes if d < day]
    # A split on the day itself counts too, because this is the price from before it
    return found[-1] * split_factor([s for s in splits if s[0] >= day], (date.fromisoformat(day) - timedelta(days=1)).isoformat()) if found else None


def money(x):
    return currencies.money(x, portfolios.current().currency)


def fits(change, closes, splits):
    """The new stock's price and its part of the cost, after checking that the terms fit the prices."""
    old, new, day = change["symbol"], change["new_symbol"], change["date"]
    each = change["new_shares"] / change["per_shares"]
    price = None
    if new:
        price = price_on(closes[new], splits[new], day)
        if price is None:
            raise HTTPException(400, f"Yahoo has no price for {new} on or just after that day. Check the ticker and the date. If it only just started trading, try again after the market closes.")
    before = price_before(closes[old], splits[old], day)
    if change["kind"] == "merger":
        if any(d > (date.fromisoformat(day) + timedelta(days=PRICE_DAYS)).isoformat() for d, _ in closes[old]):
            raise HTTPException(400, f"{old} still has prices after that day, so it doesn't look bought or renamed yet. Check the date.")
        worth = change["cash"] + (each * price if new else 0)
        if before and not 1 / MISFIT < worth / before < MISFIT:
            raise HTTPException(400, f"That comes to {money(worth)} for a share of {old}, which last closed at {money(before)}. Check the numbers.")
        return price, None
    after = price_on(closes[old], splits[old], day)
    if after is None:
        raise HTTPException(400, f"Yahoo has no price for {old} on or just after that day. Check the date.")
    worth = each * price
    marked = [r for d, r in splits[old] if looks_odd(r) and r > 1 and days_apart(d, day) <= MATCH_DAYS]
    if marked and not 1 / MISFIT < worth / (after * (marked[0] - 1)) < MISFIT:
        raise HTTPException(400, f"That gives {money(worth)} of {new} for each share of {old}, but the price of {old} was lowered by about {money(after * (marked[0] - 1))}. Check the numbers.")
    if before and not marked and worth > before:
        raise HTTPException(400, f"That gives {money(worth)} of {new} for each share of {old}, which was worth only {money(before)}. Check the numbers.")
    return price, worth / (worth + after)


def ever_short(trades):
    """The first stock of which more was sold than held at some moment, or None."""
    held = {}
    for _, symbol, side, qty, *_ in trades:
        held[symbol] = held.get(symbol, 0) + (qty if side == "buy" else -qty)
        if held[symbol] < -1e-9:
            return symbol
    return None


# ------------------------------------------------------------------ web
def holding_changes_router(connect, clean, load, account):
    """All from app.py, passed in because app.py imports this file."""
    router = APIRouter()

    @router.get("/api/holding-changes")
    def listing():
        """What you recorded and what it did, and held stocks that may need a record."""
        trades, data = load()
        closes, splits, _ = data
        with closing(connect()) as con:
            changes = saved_changes(con)
            now = account(con, *data, trades=trades)
        did = {s["id"]: s for s in [*now["book"].swaps, *now["swaps"]]}
        newest = max((rows[-1][0] for rows in closes.values() if rows), default=None)
        hints = []
        for symbol in [*now["positions"], *now["book"].shorts]:
            rows = closes[symbol]
            if not rows or days_apart(rows[-1][0], newest) > PRICE_DAYS:
                hints.append({"kind": "merger", "symbol": symbol, "date": rows[-1][0] if rows else None})
        used = [(c["symbol"], c["date"]) for c in changes if c["kind"] == "spin-off"]
        for s in now["splits"]:
            if looks_odd(Fraction(s["new"], s["old"])) and s["new"] > s["old"] and s["symbol"] in now["positions"] and not any(
                    symbol == s["symbol"] and days_apart(day, s["date"]) <= MATCH_DAYS for symbol, day in used):
                hints.append({"kind": "spin-off", "symbol": s["symbol"], "date": s["date"], "new": s["new"], "old": s["old"]})
        return {"changes": [{**c, "did": did.get(c["id"])} for c in reversed(changes)], "hints": hints,
                "held": sorted({*now["positions"], *now["book"].shorts})}

    @router.post("/api/holding-changes")
    def record(item: Change):
        symbol, new = clean(item.symbol), clean(item.new_symbol) if item.new_symbol.strip() else ""
        day = item.date.isoformat()
        change = {"kind": item.kind, "symbol": symbol, "date": day, "new_symbol": new, "new_shares": item.new_shares if new else 0,
                  "per_shares": item.per_shares, "cash": item.cash if item.kind == "merger" else 0}
        if new == symbol:
            raise HTTPException(400, "The new ticker must differ from the old one")
        if new and not item.new_shares:
            raise HTTPException(400, f"Enter how many shares of {new} holders got")
        if item.new_shares and not new:
            raise HTTPException(400, "Enter the ticker of the new shares")
        if not new and not (item.kind == "merger" and item.cash):
            raise HTTPException(400, "Enter what holders got: cash, new shares or both" if item.kind == "merger" else "Enter the ticker of the new company")
        if item.date > datetime.now(MARKET_TIME).date():
            raise HTTPException(400, "That day hasn't come yet. Record it once it has happened.")
        trades, data = load(*filter(None, [new]))
        closes, splits, _ = data
        with closing(connect()) as con:
            short = shorted(con)
        if not any(s == symbol and d < day for d, s in [*((t[0], t[1]) for t in trades), *short]):
            raise HTTPException(400, f"You didn't own {symbol} before that day, so nothing would change")
        if item.kind == "spin-off" and (near := [d for d, r in splits[symbol] if looks_odd(r) and r > 1 and days_apart(d, day) <= MATCH_DAYS]):
            change["date"] = day = min(near, key=lambda d: days_apart(d, day))    # the prices changed on Yahoo's day
        if change["cash"]:    # typed in the stock's own currency
            change["cash"] *= currencies.rate(currencies.currency_of(symbol), portfolios.current().currency, day)
        change["price"], change["part"] = fits(change, closes, splits)
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")    # no trade can come in between until this is saved. An error undoes it.
            if any(c["symbol"] == symbol and days_apart(c["date"], day) <= MATCH_DAYS for c in saved_changes(con)):
                raise HTTPException(400, f"You already recorded a change to {symbol} around that day. Remove it first.")
            had_cash = account(con, *data)["cash"]
            names = COLUMNS[1:]
            made = con.execute(f"INSERT INTO main.holding_changes (portfolio, {', '.join(names)}) VALUES (this_portfolio(), {', '.join('?' * len(names))})",
                               [change[n] for n in names]).lastrowid
            now = account(con, *data)
            did = next((s for s in [*now["swaps"], *now["book"].swaps] if s["id"] == made), None)
            if not did:
                raise HTTPException(400, f"You didn't own {symbol} at the start of that day, so nothing would change")
            check(con, now, had_cash)
            con.execute("COMMIT")
        worth = change["cash"] + (change["new_shares"] / change["per_shares"] * change["price"] if new else 0)
        return {**change, "id": made, "did": did, "worth": worth, "checked": bool(price_before(closes[symbol], splits[symbol], day))}

    @router.delete("/api/holding-changes/{change_id}")
    def remove(change_id: int):
        data = load()[1]
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            change = next((c for c in saved_changes(con) if c["id"] == change_id), None)
            if not change:
                raise HTTPException(404, "That record doesn't exist anymore")
            had_cash = account(con, *data)["cash"]
            con.execute("DELETE FROM main.holding_changes WHERE portfolio = this_portfolio() AND id = ?", (change_id,))
            if data[0].get(change["new_symbol"]):
                # cash.py keeps a paid dividend even if it can't work it out anymore, so drop them first. The ones that still count come back.
                for table in ("dividends", "short_dividends"):
                    con.execute(f"DELETE FROM main.{table} WHERE portfolio = this_portfolio() AND symbol = ? AND date >= ?", (change["new_symbol"], change["date"]))
            check(con, account(con, *data), had_cash)
            con.execute("COMMIT")
        return {"id": change_id}

    def check(con, now, had_cash):
        """Refuses a change that later trades or records don't agree with."""
        short = ever_short(now["trades"])
        if short:
            raise HTTPException(400, f"You later sold more shares of {short} than you would have had, so this doesn't fit your trades")
        if len({s["id"] for s in [*now["swaps"], *now["book"].swaps]}) < len(saved_changes(con)):
            raise HTTPException(400, "Another change you recorded depends on this one. Remove the later one first.")
        if now["cash"] < -0.005 and now["cash"] < had_cash:
            raise HTTPException(400, "You have already spent cash that this would take away, so your cash would go below zero")

    return router
