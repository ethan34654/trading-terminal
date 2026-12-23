"""The AutoTrader's requests: its account, strategies, limits, activity and tests on past prices."""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from itertools import accumulate
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import forecast
import portfolios
from benchmarks import against_funds
from dcf import treasury_yield
from performance import IndexFund, trading_date

from . import history, risk, store
from .engine import Engine, ny_day
from .risk import Limits
from .strategies import KINDS, MOST_STOCKS, checked, fields_of

ROOT = Path(__file__).parent
MOST_STRATEGIES = 10
START = 25_000
FUNDS = ("SPY", "QQQ")
STARTER_STOCKS = "AAPL MSFT NVDA AMZN GOOGL JPM XOM JNJ PG CAT".split()
STARTERS = (("average", "active"), ("rsi", "active"), ("momentum", "active"), ("forecast", "paused"))    # the last one waits for you to read its warning
PAGE = 100
LIMIT_NAMES = {"position": "most in one stock", "invested": "most in stocks", "sector": "most in one sector", "positions": "most stocks at once", "trades": "most trades a day",
               "daily_loss": "daily loss limit", "pause_on_loss": "pause at the daily loss limit", "stop_loss": "stop-loss", "take_profit": "take-profit", "cooldown": "wait after a stop-loss",
               "spread": "spread", "slippage": "slippage", "commission": "commission"}


class Begin(BaseModel):
    start: float = Field(START, ge=100, le=1_000_000_000, allow_inf_nan=False)
    starters: bool = True


class Cash(BaseModel):
    kind: str = Field("add", pattern="^(add|remove)$")
    amount: float = Field(ge=0.01, le=1_000_000_000, allow_inf_nan=False)


class Restart(BaseModel):
    start: float = Field(ge=100, le=1_000_000_000, allow_inf_nan=False)


class State(BaseModel):
    state: str = Field(pattern="^(running|paused|stopped)$")


class Status(BaseModel):
    status: str = Field(pattern="^(active|paused)$")


class Strategy(BaseModel):
    name: str = Field(max_length=40)
    kind: str
    settings: dict = {}
    symbols: list[str] = Field(min_length=1, max_length=MOST_STOCKS)
    size: float = Field(10, ge=0.5, le=100)            # percent of the account per trade
    stop_loss: float = Field(0, ge=0, le=90)           # 0 uses the account's
    take_profit: float = Field(0, ge=0, le=1000)


class Test(BaseModel):
    years: int = 5


class Cancelled(Exception):
    pass


def model_choices():
    return [[m.key, m.name] for m in forecast.MODELS.values() if m.kind == "price" and not m.baseline]


def day_line(times, bars, shares, cash, filled, added=()):
    """What the account was worth at each of the times, from what it is now and the trades and cash changes since then, undone one by one.

    bars: {stock: its (start of the minute, open, ...)}. shares, cash: now. filled: the day's orders, oldest first.
    added: [(when, amount), ...], the cash you added. Withdrawn cash is negative.
    """
    shares, left, places, worth = dict(shares), list(filled), {s: len(rows) - 1 for s, rows in bars.items()}, []
    for t in reversed(times):
        while left and left[-1]["closed"] > t:
            o = left.pop()
            sign = 1 if o["side"] == "buy" else -1
            cash += sign * o["qty"] * o["fill"]
            shares[o["symbol"]] = shares.get(o["symbol"], 0) - sign * o["qty"]
        value = cash - sum(amount for when, amount in added if when > t)
        for symbol, qty in shares.items():
            rows = bars[symbol]
            while places[symbol] and rows[places[symbol]][0] > t:    # the newest price at that time, or the day's first one
                places[symbol] -= 1
            value += qty * rows[places[symbol]][1]
        worth.append(value)
    return worth[::-1]


def market_line(times, prices, start, added):
    """The same money in the market: what it was worth at each of the times. Added cash goes in, and withdrawn cash comes out, at the next price or at the last one."""
    fund, left, worth = IndexFund(start, prices[0]), sorted(a for a in added if a[0] > times[0]), []
    for t, price in zip(times, prices):
        while left and (left[0][0] <= t or t == times[-1]):
            fund.move(left.pop(0)[1], price)
        worth.append(fund.value(price))
    return worth


def autotrader_router(connect, clean, market_data, saved_trades, whole_account, portfolio, performance, path):
    """All from app.py, passed in because app.py imports this file. path: a function that gives where trades.db is."""
    engine = Engine(connect, market_data, saved_trades, whole_account)
    connect = engine.connect
    tests, testing = {}, threading.Lock()    # strategy id -> the run in progress or the last error. One test at a time

    @asynccontextmanager
    async def lifespan(app):
        engine.start()
        yield
        engine.stop()

    router = APIRouter(lifespan=lifespan)
    router.engine = engine    # for the tests

    def account():
        found = store.read(connect)
        if not found:
            raise HTTPException(404, "Create the AutoTrader's account first")
        return found

    def change(work):
        """Runs work(con) in one transaction."""
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            if not store.account(con):
                raise HTTPException(404, "Create the AutoTrader's account first")
            result = work(con)
            con.execute("COMMIT")
        engine.wake.set()
        return result

    def strategy_in(con, number):
        found = next((s for s in store.strategies(con) if s["id"] == number), None)
        if not found:
            raise HTTPException(404, "That strategy was deleted")
        return found

    setup_of = lambda s: {k: s[k] for k in ("settings", "symbols", "size", "stop_loss", "take_profit")}

    # ------------------------------------------------------------------ the account and its state
    @router.get("/autotrader.js")
    def script():
        return FileResponse(ROOT / "page.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/autotrader")
    def overview():
        """The state, strategies and limits. Needs no prices, so it answers at once."""
        models = model_choices()
        about = {"kinds": [{"key": k.key, "name": k.name, "about": k.about, "warning": k.warning, "fields": fields_of(k, models)} for k in KINDS.values()],
                 "most_stocks": MOST_STOCKS, "most_strategies": MOST_STRATEGIES, "test_years": history.YEARS, "default_start": START}
        with closing(connect()) as con:
            now = store.account(con)
            if not now:
                return {"exists": False, **about}
            strategies = store.strategies(con)
            tested = {i: {"at": at, "current": setup == json.dumps(setup_of(s))} for s in strategies for i, at, setup in
                      con.execute("SELECT strategy, at, setup FROM main.autotrader_tests WHERE strategy = ?", (s["id"],))}
            waiting = store.orders(con, "status = 'pending' ORDER BY id DESC")
            feed = log_rows(con, "kind NOT IN ('signal', 'hold', 'order')", (), 8)
        return {"exists": True, **about, "state": now.state, "note": now.note, "changed": now.changed, "start": now.portfolio.start, "created": now.created,
                "limits": now.limits.model_dump(), "engine": engine.status, "strategies": [{**s, "test": tested.get(s["id"])} for s in strategies],
                "waiting": [{k: o[k] for k in ("id", "symbol", "side", "qty", "reason", "by_hand", "created")} for o in waiting], "feed": feed}

    @router.post("/api/autotrader")
    def begin(new: Begin):
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            if store.account(con):
                raise HTTPException(400, "The AutoTrader already has an account")
            store.create(con, round(new.start, 2))
            store.log(con, "state", f"Created the account with ${new.start:,.2f}. It is stopped until you press Start.")
            for key, status in STARTERS if new.starters else ():
                kind = KINDS[key]
                setup = {"settings": checked(kind, {}, model_choices()), "symbols": STARTER_STOCKS, "size": 10, "stop_loss": 0, "take_profit": 0}
                con.execute("INSERT INTO main.autotrader_strategies (name, kind, setup, status, created) VALUES (?, ?, ?, ?, ?)", (kind.name, key, json.dumps(setup), status, time.time()))
            con.execute("COMMIT")
        return {}

    @router.post("/api/autotrader/state")
    def switch(new: State):
        """Start or resume, pause, or stop. None of them sells anything."""
        def work(con):
            before = store.account(con).state
            if new.state == "running":
                if before == "running" and store.account(con).owner == engine.token:
                    return
                if not any(s["status"] == "active" for s in store.strategies(con)):
                    raise HTTPException(400, "Switch on at least one strategy first")
                store.cancel_waiting(con, "it was from before you pressed Resume")    # the engine looks at the market again
                store.set_state(con, "running", owner=engine.token)
                store.log(con, "state", "You started it." if before == "stopped" else "You resumed it.")
            elif new.state == "paused":
                if before != "running":
                    raise HTTPException(400, "It isn't running")
                store.set_state(con, "paused", "You paused it")
                store.log(con, "state", "You paused it. Positions stay as they are.")
            else:
                store.set_state(con, "stopped", "You stopped it")
                count = store.cancel_waiting(con, "you stopped the AutoTrader", by_hand_too=True)
                store.log(con, "state", f"You stopped it. {count or 'No'} waiting order{'' if count == 1 else 's'} cancelled. Positions stay as they are.")
        change(work)
        return {"state": new.state}

    @router.post("/api/autotrader/cash")
    def change_cash(new: Cash):
        amount = round(new.amount, 2)
        if new.kind == "remove":
            return {"amount": -engine.withdraw(amount)}

        def work(con):
            store.change_cash(con, store.account(con).portfolio.id, amount, time.time())
            store.log(con, "settings", f"You added ${amount:,.2f} in cash.")
        change(work)
        return {"amount": amount}

    @router.post("/api/autotrader/start-over")
    def start_over(new: Restart):
        """Empties the account and gives it new cash, after saving a copy of the whole file. Strategies and limits stay."""
        with engine.checking, closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            now = store.account(con)
            if not now:
                raise HTTPException(404, "Create the AutoTrader's account first")
            if now.state == "running":
                raise HTTPException(400, "Pause or stop it first")
            copy = portfolios.back_up(Path(path()), con)
            for table in portfolios.PERSONAL:
                con.execute(f"DELETE FROM main.{table} WHERE portfolio = ?", (now.portfolio.id,))
            con.execute("DELETE FROM main.autotrader_orders")
            con.execute("DELETE FROM main.autotrader_log")
            con.execute("UPDATE main.portfolios SET start = ? WHERE id = ?", (round(new.start, 2), now.portfolio.id))
            con.execute("UPDATE main.autotrader SET blocked_day = NULL, state = 'stopped', note = '', created = ?", (time.time(),))
            store.log(con, "state", f"Started over with ${new.start:,.2f}. The account from before is in {copy.name}.")
            con.execute("COMMIT")
            engine.kept = None
        return {"copy": copy.name}

    @router.put("/api/autotrader/limits")
    def set_limits(new: Limits):
        def work(con):
            old, values = store.account(con).limits.model_dump(), new.model_dump()
            con.execute("UPDATE main.autotrader SET limits = ?", (new.model_dump_json(),))
            say = lambda v: ("on" if v else "off") if isinstance(v, bool) else f"{v:g}"
            changed = [f"{LIMIT_NAMES[k]} from {say(old[k])} to {say(values[k])}" for k in values if values[k] != old[k]]
            if changed:
                store.log(con, "settings", f"You changed the limits: {', '.join(changed)}.")
        change(work)
        return new.model_dump()

    # ------------------------------------------------------------------ strategies
    def tidy(sent: Strategy, before=()):
        """The checked strategy as (name, kind, setup)."""
        kind = KINDS.get(sent.kind)
        if not kind:
            raise HTTPException(400, "Unknown kind of strategy")
        try:
            settings = checked(kind, sent.settings, model_choices())
        except ValueError as e:
            raise HTTPException(400, str(e))
        symbols = list(dict.fromkeys(clean(s) for s in sent.symbols if s.strip()))
        if not symbols or (kind.key == "momentum" and len(symbols) < 2):
            raise HTTPException(400, "Momentum compares stocks, so pick at least 2" if symbols else "Pick at least one stock")

        def problem(symbol):
            try:
                forecast.load_stock(symbol)
            except forecast.Problem as e:
                return f"{symbol}: {e}"
        new = [s for s in symbols if s not in before]
        with ThreadPoolExecutor(4) as pool:
            problems = [p for p in pool.map(problem, new) if p]
        if problems:
            raise HTTPException(400, " ".join(problems[:3]))
        return " ".join(sent.name.split()) or kind.name, kind.key, {"settings": settings, "symbols": symbols, "size": sent.size, "stop_loss": sent.stop_loss, "take_profit": sent.take_profit}

    @router.post("/api/autotrader/strategies")
    def add(sent: Strategy):
        name, kind, setup = tidy(sent)

        def work(con):
            if len(store.strategies(con)) >= MOST_STRATEGIES:
                raise HTTPException(400, f"You can have up to {MOST_STRATEGIES} strategies. Delete one first.")
            made = con.execute("INSERT INTO main.autotrader_strategies (name, kind, setup, created) VALUES (?, ?, ?, ?)", (name, kind, json.dumps(setup), time.time())).lastrowid
            store.log(con, "settings", f"You added the strategy {name}. It is paused until you switch it on.", made)
            return {"id": made}
        return change(work)

    @router.put("/api/autotrader/strategies/{number}")
    def edit(number: int, sent: Strategy):
        with closing(connect()) as con:
            old = strategy_in(con, number)
        if sent.kind != old["kind"]:
            raise HTTPException(400, "A strategy keeps its kind. Add a new one instead.")
        name, _, setup = tidy(sent, old["symbols"])

        def work(con):
            strategy_in(con, number)
            con.execute("UPDATE main.autotrader_strategies SET name = ?, setup = ? WHERE id = ?", (name, json.dumps(setup), number))
            store.log(con, "settings", f"You changed the strategy {name}.", number)
            return {"id": number}
        return change(work)

    @router.post("/api/autotrader/strategies/{number}/status")
    def set_status(number: int, new: Status):
        def work(con):
            strategy = strategy_in(con, number)
            if strategy["status"] == new.status:
                return
            con.execute("UPDATE main.autotrader_strategies SET status = ? WHERE id = ?", (new.status, number))
            if new.status == "paused":
                for order in store.orders(con, "status = 'pending' AND NOT by_hand AND strategy = ?", number):
                    store.cancel(con, order, "you paused its strategy")
            store.log(con, "settings", f"You {'switched on' if new.status == 'active' else 'paused'} the strategy {strategy['name']}.", number)
        change(work)
        return {"status": new.status}

    @router.delete("/api/autotrader/strategies/{number}")
    def delete(number: int):
        """Its trades stay in the history. What it owns stays too, guarded by the stop-loss and take-profit, until you sell it."""
        def work(con):
            strategy = strategy_in(con, number)
            con.execute("UPDATE main.autotrader_strategies SET status = 'deleted' WHERE id = ?", (number,))
            con.execute("DELETE FROM main.autotrader_tests WHERE strategy = ?", (number,))
            for order in store.orders(con, "status = 'pending' AND NOT by_hand AND strategy = ?", number):
                store.cancel(con, order, "you deleted its strategy")
            store.log(con, "settings", f"You deleted the strategy {strategy['name']}.", number)
        change(work)
        return {"id": number}

    # ------------------------------------------------------------------ results
    def finished(orders):
        """[(buy order, sell order), ...], oldest first. A position is always bought and sold as a whole."""
        bought, pairs = {}, []
        for o in orders:
            if o["side"] == "buy":
                bought[o["symbol"]] = o
            elif o["symbol"] in bought:
                pairs.append((bought.pop(o["symbol"]), o))
        return pairs, bought

    @router.get("/api/autotrader/account")
    def values():
        """What the account and each strategy are worth now. Needs prices."""
        auto = account()
        with portfolios.use(auto.portfolio):
            now = portfolio()
        engine.learn_sectors({h["symbol"] for h in now["holdings"]})
        with closing(connect()) as con:
            filled = store.orders(con, "status = 'filled' ORDER BY id")
            strategies = {s["id"]: s for s in store.strategies(con, deleted=True)}
        pairs, owned = finished(filled)
        rows = {i: {"id": i, "name": s["name"], "deleted": s["status"] == "deleted", "realized": 0.0, "open": 0.0, "dividends": 0.0, "positions": 0, "closed": 0, "wins": 0} for i, s in strategies.items()}
        for buy, sell in pairs:
            profit, row = sell["fill"] * sell["qty"] - buy["fill"] * buy["qty"], rows[buy["strategy"]]
            row["realized"] += profit
            row["closed"] += 1
            row["wins"] += profit > 0
        spans = [(b["symbol"], trading_ts(b), trading_ts(s), b["strategy"]) for b, s in pairs] + [(b["symbol"], trading_ts(b), "9999", b["strategy"]) for b in owned.values()]
        for d in now["dividends"]:
            owner = next((o for symbol, first, last, o in spans if symbol == d["symbol"] and first < d["date"] <= last), None)
            if owner:
                rows[owner]["dividends"] += d["amount"]
        positions = []
        for h in sorted(now["holdings"], key=lambda h: -h["value"]):
            buy = owned.get(h["symbol"])
            strategy = strategies.get(buy["strategy"]) if buy else None
            if strategy:
                rows[strategy["id"]]["open"] += h["pnl"]
                rows[strategy["id"]]["positions"] += 1
            stop, profit = risk.exit_levels(h["avg"], auto.limits, *((strategy["stop_loss"], strategy["take_profit"]) if strategy else (0, 0)))
            positions.append({**{k: h[k] for k in ("symbol", "qty", "avg", "price", "value", "pnl")}, "weight": h["value"] / now["total"] if now["total"] else 0,
                              "strategy": strategy["name"] if strategy else "", "paused": bool(strategy and strategy["status"] == "paused"), "stop": stop, "profit": profit,
                              "since": buy and buy["closed"], "reason": buy and buy["reason"], "sector": engine.sectors.get(h["symbol"])})
        sectors = {}
        for p in positions:
            sectors[p["sector"] or "Unknown sector"] = sectors.get(p["sector"] or "Unknown sector", 0) + p["weight"]
        today = now["today"] if now["today"] and now["today"]["date"] == trading_date(time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())) else None
        start, changes = auto.portfolio.start, [c["amount"] for c in now["cash_changes"]]
        put_in = list(accumulate([start, *changes]))
        for row in rows.values():
            row["profit"] = row["realized"] + row["open"] + row["dividends"]
            row["return"] = row["profit"] / max(put_in)
        top = max(sectors.items(), key=lambda s: s[1], default=None)
        return {"total": now["total"], "cash": now["cash"], "start": start, "added": sum(c for c in changes if c > 0), "withdrawn": -sum(c for c in changes if c < 0), "return": total_return(auto, now, put_in[-1]), "profit": now["return"], "today": now["today"], "trades": len(filled),
                "costs": sum(o["costs"] or 0 for o in filled), "positions": positions, "strategies": [r for r in rows.values() if not r["deleted"] or r["closed"] or r["positions"]],
                "use": {"position": max((p["weight"] for p in positions), default=0), "invested": 1 - now["cash"] / now["total"] if now["total"] else 0, "sector": top[1] if top else 0, "sector_name": top[0] if top else "",
                        "positions": len(positions), "trades": sum(trading_ts(o) == trading_date(time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())) for o in filled),
                        "daily_loss": max(0, -(today["percent"] or 0) / 100) if today else 0}}

    def total_return(auto, now, put_in):
        """Without the effect of added and withdrawn cash: a gain from before it isn't spread over the new money too. None if the history can't be loaded."""
        first = min((t[0] for t in now["trades"]), default=None)
        if not first or all(c["ts"] <= first for c in now["cash_changes"]):
            return now["return"] / put_in if put_in > 0.005 else 0
        try:
            with portfolios.use(auto.portfolio):
                points = performance()["points"]
        except HTTPException:
            return None
        last = points[-1]
        return last["growth"] * (now["total"] / last["account"] if last["account"] > 0.005 else 1) - 1    # prices can move between the two downloads

    def trading_ts(order):
        return trading_date(time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(order["closed"])))

    @router.get("/api/autotrader/performance")
    def curve():
        """The account day by day since its first trade, next to the market and to your own portfolio."""
        auto, own = account(), portfolios.current()
        with portfolios.use(auto.portfolio):
            found = performance()
            points = found["points"]
            if len(points) < 2:
                return {"first_trade": found["first_trade"], "points": points, "rows": {}, "missing": []}
            compared = against_funds(points, list(FUNDS))
        result = {"first_trade": found["first_trade"], "points": [{**{k: p[k] for k in ("time", "account", "sp500")}, "put_in": put_in} for p, put_in in zip(points, accumulate([points[0]["account"], *(p["changed"] for p in points[1:])]))],
                  "rows": compared["rows"], "missing": compared["missing"], "min_days": compared["min_days"], "days": compared["days"], "own": None}
        try:
            mine = [p for p in performance()["points"] if p["time"] >= points[0]["time"]]
            if len(mine) > 1:
                result["own"] = {"name": own.name, "from": mine[0]["time"], "return": mine[-1]["growth"] / mine[0]["growth"] - 1}
        except HTTPException:
            pass    # the rest doesn't need it
        return result

    @router.get("/api/autotrader/today")
    def today():
        """The account minute by minute on the latest trading day, next to the same money in the market. Worked out from
        that day's trades and prices, so it has no gaps from when the app was closed."""
        auto = account()
        with portfolios.use(auto.portfolio):
            now = portfolio()
        with closing(connect()) as con:
            filled = store.orders(con, "status = 'filled' ORDER BY id")
        market = engine.minutes([forecast.MARKET])[forecast.MARKET]
        if not market:
            raise HTTPException(502, "Yahoo isn't sending the day's prices right now")
        filled = [o for o in filled if o["closed"] >= market[0][0]]
        shares = {h["symbol"]: h["qty"] for h in now["holdings"]}
        bars = engine.minutes(sorted({*shares, *(o["symbol"] for o in filled)}))
        missing = sorted(s for s, found in bars.items() if not found)
        times = [t for t, *_ in market if t + 60 > auto.created]    # from the minute it was made in
        if not times or missing:
            return {"day": ny_day(market[0][0]), "points": [], "missing": missing}
        added = [(datetime.fromisoformat(c["ts"]).replace(tzinfo=timezone.utc).timestamp(), c["amount"]) for c in now["cash_changes"]]
        account_at = day_line(times, bars, shares, now["cash"], filled, added)
        account_at[-1] = now["total"]    # the newest price can be a little newer than the last minute's
        worth = {t: price for t, price, *_ in market}
        market_at = market_line(times, [worth[t] for t in times], account_at[0], added)
        put_in = market_line(times, [1] * len(times), auto.portfolio.start + sum(amount for when, amount in added if when <= times[0]), added)
        return {"day": ny_day(times[0]), "missing": [], "points": [{"time": int(t), "account": a, "sp500": m, "put_in": p} for t, a, m, p in zip(times, account_at, market_at, put_in)]}

    @router.get("/api/autotrader/trades")
    def trades(shown: int = PAGE):
        with closing(connect()) as con:
            filled = store.orders(con, "status = 'filled' ORDER BY id")
            names = {s["id"]: s["name"] for s in store.strategies(con, deleted=True)}
        profit = {sell["id"]: sell["fill"] * sell["qty"] - buy["fill"] * buy["qty"] for buy, sell in finished(filled)[0]}
        keys = ("id", "symbol", "side", "qty", "price", "fill", "costs", "closed", "reason", "code")
        return {"count": len(filled), "trades": [{**{k: o[k] for k in keys}, "strategy": names.get(o["strategy"], ""), "profit": profit.get(o["id"])} for o in filled[::-1][:max(1, min(shown, 5000))]]}

    def log_rows(con, where, values, count):
        names = dict(con.execute("SELECT id, name FROM main.autotrader_strategies"))
        found = con.execute(f"SELECT id, at, kind, strategy, symbol, text FROM main.autotrader_log WHERE {where} ORDER BY id DESC LIMIT ?", (*values, count))
        return [{"id": i, "at": at, "kind": kind, "strategy": names.get(strategy, ""), "symbol": symbol or "", "text": text} for i, at, kind, strategy, symbol, text in found]

    @router.get("/api/autotrader/log")
    def activity(before: int = 0, everything: bool = False):
        where = "1" if everything else f"kind NOT IN ({', '.join(repr(k) for k in store.QUIET)})"
        with closing(connect()) as con:
            rows = log_rows(con, f"{where} AND (? = 0 OR id < ?)", (before, before), PAGE + 1)
        return {"rows": rows[:PAGE], "more": len(rows) > PAGE}

    @router.post("/api/autotrader/positions/{symbol}/sell")
    def sell(symbol: str):
        engine.sell_by_hand(clean(symbol))
        return {}

    # ------------------------------------------------------------------ tests on past prices
    def work(run, strategy, limits, years):
        def tell(part, name):
            if run["cancelled"]:
                raise Cancelled
            run["progress"] = {"part": part, "name": name}

        with testing:
            try:
                tell(0, "past prices")
                symbols = strategy["symbols"]
                frames, left_out = {}, {}
                for symbol in symbols:
                    try:
                        frames[symbol] = forecast.load_stock(symbol)
                    except forecast.Problem as e:
                        left_out[symbol] = str(e)
                if not frames:
                    raise ValueError("Yahoo didn't send prices for these stocks. Try again in 15 minutes")
                engine.learn_sectors(set(symbols))
                unknown = [s for s in symbols if s not in engine.sectors]
                settings = {**strategy["settings"], "stop_loss": strategy["stop_loss"], "take_profit": strategy["take_profit"]}
                result = history.test(strategy["kind"], settings, symbols, strategy["size"], limits, years, frames, forecast.load(forecast.MARKET),
                                      lambda s: engine.sectors.get(s, "Unknown sector"), treasury_yield()[0], tell)
                result = forecast.clean_numbers({**result, "left_out": left_out, "unknown_sector": unknown})
                with closing(connect()) as con:
                    con.execute("INSERT OR REPLACE INTO main.autotrader_tests VALUES (?, ?, ?, ?)", (strategy["id"], time.time(), json.dumps(setup_of(strategy)), json.dumps(result)))
                run["done"] = True
            except Cancelled:
                run["error"] = "Stopped."
            except (ValueError, forecast.Problem) as e:
                run["error"] = str(e)
            except Exception:
                forecast.log.exception("The AutoTrader's test failed")
                run["error"] = "Something went wrong in the test. The terminal window shows the details."

    @router.post("/api/autotrader/strategies/{number}/test")
    def start_test(number: int, ask: Test):
        if ask.years not in history.YEARS:
            raise HTTPException(400, "Invalid period")
        with closing(connect()) as con:
            strategy = strategy_in(con, number)
        if number in tests:
            tests[number]["cancelled"] = True
        run = tests[number] = {"progress": {"part": 0, "name": ""}, "error": None, "done": False, "cancelled": False}
        threading.Thread(target=work, args=(run, strategy, account().limits, ask.years), daemon=True).start()
        return {}

    @router.get("/api/autotrader/strategies/{number}/test")
    def look(number: int):
        run = tests.get(number)
        if run and not run["done"] and not run["error"]:
            return {"progress": run["progress"], "result": None, "error": None}
        with closing(connect()) as con:
            strategy = strategy_in(con, number)
            row = con.execute("SELECT at, setup, result FROM main.autotrader_tests WHERE strategy = ?", (number,)).fetchone()
        error = run["error"] if run else None
        return {"progress": None, "error": error, "result": {**json.loads(row[2]), "at": row[0], "current": row[1] == json.dumps(setup_of(strategy))} if row else None}

    @router.delete("/api/autotrader/strategies/{number}/test")
    def stop_test(number: int):
        if number in tests:
            tests[number]["cancelled"] = True
        return {}

    return router
