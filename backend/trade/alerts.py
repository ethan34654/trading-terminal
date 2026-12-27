"""Smart alerts: tells you once when a stock's price, RSI, moving averages, drop or valuation reaches what you set.
more_alerts.py adds alerts about the whole account, coming dates, and more prices and indicators. watch_alerts.py adds
what a stock is worth, the risk of the account and economic announcements.

A background thread reads each stock's daily prices every two minutes while the market is open, so no browser tab has
to be open. An alert goes off when its condition becomes true. If it is true already when you turn the alert on, the
alert waits until it stops being true and then happens again. After it goes off, it stays off until you turn it on again,
unless it repeats. Then it stays on, and what it said is added to the list of alerts that went off, at most once a day.

An alert belongs to the portfolio it was made in, and the page also mentions the ones that went off in another. Its symbol
is empty if it is about the whole account. target is in the stock's own currency, or the portfolio's if it is about the
account, and in the shares of the day of basis. met is whether the condition was true at the last check, and start is the
newest day's prices when it last became untrue. basis and fired are in seconds. start also holds what the newer alerts need,
so that older files don't have to change: whether it repeats, the day it last did, the number behind reading as level, and
what watch_alerts.py has told you.
"""
import json
import logging
import threading
import time
from contextlib import asynccontextmanager, closing
from datetime import datetime
from fractions import Fraction
from typing import Literal

import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.common import currencies
from backend.common.currencies import money
from backend.common.shared import add_script
from backend.ideas.screener import last_session_end
from backend.portfolio import portfolios
from backend.portfolio.performance import MARKET_TIME
from backend.trade import more_alerts
from backend.trade import watch_alerts
from backend.trade.more_alerts import ACCOUNT, ACCOUNT_KINDS, AT_CLOSE, DAILY, DATES, NEEDS_COST, Account, Later, Unclear, judge_more
from backend.trade.orders import LATE_MINUTES, is_open, opening
from backend.trade.stock import company, company_groups
from backend.trade.watch_alerts import AFRESH, ANNOUNCEMENTS, ECONOMY_KINDS, MEASURES, SET_STOCKS, SETS, VALUES, Announcements, judge_watch

CHECK_SECONDS = 2 * 60
RETRY_SECONDS = 5 * 60      # after a failed download
ON_LIMIT = 60
STOCK_LIMIT = 20            # each stock with an alert is a request to Yahoo at every check
CALENDAR_SECONDS = 5 * 60   # between looks at the economic calendar, at any hour. The app asks Yahoo for it less often
DONE_SHOWN = 50
RSI_DAYS = 14
BIG_MOVE = 20               # percent. Such a move can also be a stock split that Yahoo hasn't reported yet

RATIOS = ("P/E", "Forward P/E", "Price to sales", "Price to book", "EV/EBITDA")    # names from stock.py
AVERAGES = {"1/20": (1, 20), "20/50": (20, 50), "50/200": (50, 200)}
# kind: (lowest target, highest target, choices for the option)
KINDS = {
    "price_above": (0.01, 1000000, None), "price_below": (0.01, 1000000, None),
    "rsi_above": (50, 99, None), "rsi_below": (1, 50, None),
    "cross_above": (None, None, tuple(AVERAGES)), "cross_below": (None, None, tuple(AVERAGES)),
    "day_drop": (0.5, 99, None), "loss": (0.5, 99, None),
    "ratio_below": (0.01, 10000, RATIOS), "ratio_above": (0.01, 10000, RATIOS),
    **more_alerts.KINDS, **watch_alerts.KINDS,
}
NO_STOCK = (*ACCOUNT_KINDS, *watch_alerts.RISK_KINDS, *ECONOMY_KINDS)
CALENDAR = "economy", 0     # where alerts about announcements are read from. No ticker is in small letters
KEPT = ("repeat", "told", "value", "method", "seen")    # what start keeps when the prices in it are replaced
PRICES = ("price_above", "price_below")
COLUMNS = ("id", "symbol", "kind", "target", "option", "basis", "met", "start", "reading", "note", "status", "fired", "message", "seen", "currency")


class NewAlert(BaseModel):
    symbol: str = ""    # not used by the kinds about the whole account
    kind: str
    target: float | None = Field(None, allow_inf_nan=False)
    option: str | None = None
    repeat: bool = False


class NewSet(BaseModel):
    name: Literal["valuation", "risk", "economy"]


class Seen(BaseModel):
    up_to: float


def rsi(closes, days=RSI_DAYS):
    """Wilder's relative strength index of the last close, from 0 to 100."""
    if len(closes) < days * 5:    # fewer and the starting point still shows
        raise Unclear(f"RSI needs at least {days * 5} days of prices")
    moves = [b - a for a, b in zip(closes, closes[1:])]
    up = sum(max(m, 0) for m in moves[:days]) / days
    down = sum(max(-m, 0) for m in moves[:days]) / days
    for m in moves[days:]:
        up = (up * (days - 1) + max(m, 0)) / days
        down = (down * (days - 1) + max(-m, 0)) / days
    return 50.0 if up == down == 0 else 100 * up / (up + down)


def percent(n):
    return f"{n:.1f}%"


def average_name(days):
    return "price" if days == 1 else f"{days}-day average"


def finished_closes(days, closes, now):
    """The closes of the days that are over, so a cross can't undo itself before the market closes."""
    today = datetime.fromtimestamp(now, MARKET_TIME).date().isoformat()
    over = days[-1] < today or last_session_end(now) >= opening(today)
    return closes if over else closes[:-1]


class Stock:
    """What the checks need about one stock: two years of daily prices, not adjusted for dividends."""
    def __init__(self, data, splits):
        self.days = [d.strftime("%Y-%m-%d") for d in data.index]
        self.highs, self.lows, self.closes = data.High.tolist(), data.Low.tolist(), data.Close.tolist()
        self.splits = splits
        self.price = self.closes[-1]

    def start(self):
        """The newest day so far. Its high and low from before the alert was turned on don't count."""
        return {"day": self.days[-1], "high": self.highs[-1], "low": self.lows[-1]}

    def since(self, start):
        """The highest and lowest price since start."""
        highs, lows = [self.price], [self.price]
        for day, high, low in zip(self.days, self.highs, self.lows):
            if day > start["day"] or (day == start["day"] and high > start["high"]):
                highs.append(high)
            if day > start["day"] or (day == start["day"] and low < start["low"]):
                lows.append(low)
        return max(highs), min(lows)

    def split_ahead(self, now):
        """Whether a split takes effect at the next open. Until then, past prices can already be in the new shares."""
        return any(opening(day) > now for day, _ in self.splits)


def adjust_for_splits(alert, stock, now):
    """Restates a target price in the shares after each split since it was set."""
    for day, ratio in stock.splits:
        begins = opening(day)
        if begins <= alert["basis"] or begins > now:
            continue
        ratio = float(Fraction(ratio).limit_denominator(10000))
        if alert["kind"] in PRICES:
            alert["target"] /= ratio
        if "value" in alert["start"]:
            alert["start"]["value"] /= ratio
        alert["start"].update(high=alert["start"]["high"] / ratio, low=alert["start"]["low"] / ratio)
        alert["basis"] = begins


def restart(alert, stock):
    """Forgets the prices from before now, and nothing else."""
    alert["start"] = {**stock.start(), **{k: v for k, v in alert.get("start", {}).items() if k in KEPT}}


def judge(alert, stock, held, now):
    """Whether the condition is true, the current value as text, and what to say if the alert goes off.

    held: {symbol: (average cost, what to say about its exchange rate)}. Raises Unclear when it can't be judged.
    alert["level"] becomes the number that is compared with target, if there is one.
    """
    symbol, kind, target, option = (alert[k] for k in ("symbol", "kind", "target", "option"))
    price, alert["level"] = stock.price, None
    if kind in watch_alerts.KINDS:
        return judge_watch(alert, stock, now)
    if kind in more_alerts.KINDS:
        closes = finished_closes(stock.days, stock.closes, now) if kind in AT_CLOSE else stock.closes
        return judge_more(alert, stock, held, pd.Series(closes, dtype=float), datetime.fromtimestamp(now, MARKET_TIME).date())
    dollars = lambda n: money(n, alert["currency"])
    if kind in PRICES:
        high, low = stock.since(alert["start"])
        above = kind == "price_above"
        # While it waits to stop being true, only the latest price counts
        extreme = price if alert["met"] else high if above else low
        alert["level"] = price
        met = extreme >= target if above else extreme <= target
        text = f"{symbol} {'rose' if above else 'fell'} to {dollars(target)}. The latest price is {dollars(price)}."
        return met, dollars(price), text
    if kind in ("rsi_above", "rsi_below"):
        value = alert["level"] = rsi(stock.closes)
        above = kind == "rsi_above"
        text = f"{symbol}'s RSI {'rose above' if above else 'fell below'} {target:g} ({'overbought' if above else 'oversold'}). It is {value:.1f}."
        return value > target if above else value < target, f"RSI {value:.1f}", text
    if kind in ("cross_above", "cross_below"):
        fast, slow = AVERAGES[option]
        closes = finished_closes(stock.days, stock.closes, now)
        if len(closes) < slow:
            raise Unclear(f"The {slow}-day average needs {slow} days of prices")
        short, long = (sum(closes[-n:]) / n for n in (fast, slow))
        above = kind == "cross_above"
        text = (f"{symbol}'s {average_name(fast)} crossed {'above' if above else 'below'} its {average_name(slow)} at the close: "
                f"{dollars(short)} and {dollars(long)}.")
        return short > long if above else short < long, f"{dollars(short)} and {dollars(long)}", text
    if kind == "day_drop":
        if len(stock.closes) < 2:
            raise Unclear("There is no previous close yet")
        change = (price / stock.closes[-2] - 1) * 100
        alert["level"] = -change
        return change <= -target, f"{change:+.1f}% on the day", f"{symbol} is down {percent(-change)} since the previous close, at {dollars(price)}."
    if kind == "loss":
        if symbol not in held:
            raise Unclear(f"You don't hold {symbol}")
        cost, counted = held[symbol]
        change = (price / cost - 1) * 100
        alert["level"] = -change
        return change <= -target, f"{change:+.1f}% from your cost", f"{symbol} is {percent(-change)} below your average cost of {dollars(cost)}{counted}, at {dollars(price)}."
    value = alert["level"] = ratio(symbol, option, price)
    above = kind == "ratio_above"
    return (value > target if above else value < target), f"{option} {value:.1f}", \
        f"{symbol}'s {option} {'rose above' if above else 'fell below'} {target:g}. It is {value:.2f}, at {dollars(price)}."


def ratio(symbol, name, price):
    info = company(symbol)
    if info is None:
        raise Later("Yahoo's company figures are unavailable right now")
    if info["quoteType"] != "EQUITY":
        raise Unclear(f"{symbol} is a fund, so it has no {name}")
    found = next(f for group in company_groups(info, price) for f in group["facts"] if f["name"] == name)
    if found["value"] is None:
        raise Unclear(f"No {name}: {found['missing']}")
    return found["value"]


class AlertBook:
    def __init__(self, connect, clean, download, portfolio, performance, risk, announcements=None):
        self.connect = connect
        self.clean = clean
        self.download = download
        self.portfolio = portfolio
        self.performance = performance
        self.risk = risk
        self.announcements = announcements    # Economy.calendar
        self.stopping = threading.Event()
        self.tried = {}         # {source: when its prices were last asked for}
        self.failed = set()     # sources whose last download failed
        self.checked = None     # when the last check that read prices finished
        self.problem = ""
        self.router = APIRouter(lifespan=self.lifespan)
        for path, method, work in [
            ("/api/alerts", "GET", self.listing), ("/api/alerts", "POST", self.create),
            ("/api/alerts/seen", "POST", self.seen), ("/api/alerts/set", "POST", self.create_set), ("/api/alerts/{alert_id}/on", "POST", self.turn_on),
            ("/api/alerts/{alert_id}", "DELETE", self.delete),
        ]:
            self.router.add_api_route(path, work, methods=[method])
        add_script(self.router, "trade/alerts.js")

    def rows(self, con, where, *values):
        found = [dict(zip(COLUMNS, row)) for row in con.execute(f"SELECT {', '.join(COLUMNS)} FROM smart_alerts WHERE {where}", values)]
        for alert in found:
            alert["start"] = json.loads(alert["start"])
        return found

    # Requests from the page

    def listing(self):
        """Everything the page polls for. Reads nothing from Yahoo."""
        with closing(self.connect()) as con:
            on = self.rows(con, "status = 'on' ORDER BY id DESC")
            done = self.rows(con, "status = 'done' ORDER BY fired DESC, id DESC LIMIT ?", DONE_SHOWN)
            unseen = con.execute("SELECT COUNT(*) FROM smart_alerts WHERE status = 'done' AND NOT seen").fetchone()[0]
            elsewhere = [dict(zip(("id", "symbol", "kind", "message", "fired", "portfolio", "name"), row)) for row in con.execute(
                "SELECT a.id, symbol, kind, message, fired, p.id, p.name FROM main.smart_alerts a JOIN portfolios p ON p.id = a.portfolio "
                "WHERE status = 'done' AND NOT seen AND p.id != this_portfolio() ORDER BY fired DESC LIMIT ?", (DONE_SHOWN,))]
        return {"on": on, "done": done, "unseen": unseen, "elsewhere": elsewhere, "checked": self.checked, "problem": self.problem,
                "open": is_open(time.time()), "ratios": RATIOS, "values": VALUES, "measures": MEASURES, "announcements": ANNOUNCEMENTS,
                "sets": {name: sum(self.like(a, made) for a in on for made in parts) for name, parts in SETS.items()}}

    def like(self, alert, made):
        """Whether an alert watches the same thing as one of a set, at whichever number."""
        return (alert["kind"], alert["option"]) == (made["kind"], made["option"])

    def load(self, symbol, kind):
        if kind in ECONOMY_KINDS:
            return Announcements(self.announcements)
        if symbol == ACCOUNT:
            return Account(self.portfolio, self.performance, self.risk)
        data, splits, _ = self.download(symbol, "2y", False)
        return Stock(data, splits)

    def begin(self, alert, stock):
        """Sets what the alert compares with from now on."""
        now = time.time()
        alert["currency"] = portfolios.current().currency if alert["symbol"] == ACCOUNT else currencies.currency_of(alert["symbol"])
        if stock.split_ahead(now):
            raise HTTPException(400, f"{alert['symbol']} splits its shares today. Set the alert after the market opens at 9:30 AM New York time.")
        if alert["kind"] in PRICES and "basis" in alert:
            adjust_for_splits(alert, stock, now)    # it may have split since the alert went off
        alert.update(basis=now, start={**stock.start(), "repeat": alert.get("start", {}).get("repeat", False)}, met=False)
        try:
            # Without prices from before now, a price alert is judged by the latest price alone
            alert["met"], alert["reading"], _ = judge(alert, stock, self.costs() if alert["kind"] in NEEDS_COST else {}, now)
        except Unclear as e:
            raise HTTPException(400, str(e))
        alert["start"]["level"] = alert["level"]
        return alert

    def costs(self):
        """What the shares of the current portfolio cost on average, at today's exchange rate."""
        own = portfolios.current().currency
        return {h["symbol"]: (h["avg"] / h["rate"], "" if h["currency"] == own else f" counted in {own}") for h in self.portfolio()["holdings"]}

    def check_room(self, con, symbol):
        if con.execute("SELECT COUNT(*) FROM smart_alerts WHERE status = 'on'").fetchone()[0] >= ON_LIMIT:
            raise HTTPException(400, f"Up to {ON_LIMIT} alerts can be on at once. Delete one first.")
        stocks = {s for (s,) in con.execute("SELECT DISTINCT symbol FROM smart_alerts WHERE status = 'on' AND symbol != ''")}
        if symbol != ACCOUNT and symbol not in stocks and len(stocks) >= STOCK_LIMIT:
            raise HTTPException(400, f"Alerts can watch up to {STOCK_LIMIT} different stocks at once. Delete the ones of another stock first.")

    def create(self, new: NewAlert):
        if new.kind not in KINDS:
            raise HTTPException(400, "Pick what the alert is for")
        lowest, highest, options = KINDS[new.kind]
        if options and new.option not in options:
            raise HTTPException(400, "Pick one of the choices in the list")
        if lowest is not None and (new.target is None or not lowest <= new.target <= highest):
            raise HTTPException(400, f"Use a number from {lowest:g} to {highest:,g}")
        symbol = ACCOUNT if new.kind in NO_STOCK else self.clean(new.symbol)
        if symbol != ACCOUNT and not currencies.keeps_new_york_hours(symbol):
            raise HTTPException(400, "Alerts only work for stocks on US and Canadian markets for now")
        alert = self.begin({"symbol": symbol, "kind": new.kind, "target": new.target if lowest is not None else None,
                            "option": new.option if options else None, "start": {"repeat": new.repeat}}, self.load(symbol, new.kind))
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            self.check_room(con, symbol)
            alert["id"] = con.execute(
                "INSERT INTO main.smart_alerts (portfolio, symbol, kind, target, option, basis, met, start, reading, currency) "
                "VALUES (this_portfolio(), ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (alert["symbol"], alert["kind"], alert["target"], alert["option"], alert["basis"], alert["met"],
                 json.dumps(alert["start"]), alert["reading"], alert["currency"])).lastrowid
            con.execute("COMMIT")
        return alert

    def create_set(self, chosen: NewSet):
        """Turns on the alerts of one set that aren't on yet. What can't be watched is named with the reason, and the rest still goes on."""
        with closing(self.connect()) as con:
            on = self.rows(con, "status = 'on'")
        symbols = [ACCOUNT]
        if chosen.name == "valuation":
            symbols = [h["symbol"] for h in sorted(self.portfolio()["holdings"], key=lambda h: -h["value"])][:SET_STOCKS]
            if not symbols:
                raise HTTPException(400, "You don't own any stocks yet, so there is nothing to value. Set an alert for one stock below.")
        made, skipped = 0, []
        for symbol in symbols:
            for part in SETS[chosen.name]:
                if any(a["symbol"] == symbol and self.like(a, part) for a in on):
                    continue
                try:
                    self.create(NewAlert(symbol=symbol, repeat=True, **part))
                    made += 1
                except HTTPException as e:
                    skipped.append(f"{symbol}: {e.detail}" if symbol else e.detail)
        return {"made": made, "skipped": list(dict.fromkeys(skipped))}

    def turn_on(self, alert_id: int):
        with closing(self.connect()) as con:
            found = self.rows(con, "id = ? AND status = 'done'", alert_id)
        if not found:
            raise HTTPException(409, "That alert was deleted or is on already")
        alert = self.begin(found[0], self.load(found[0]["symbol"], found[0]["kind"]))
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            self.check_room(con, alert["symbol"])
            con.execute("UPDATE main.smart_alerts SET status = 'on', target = ?, basis = ?, met = ?, start = ?, reading = ?, note = '', seen = 1 "
                        "WHERE portfolio = this_portfolio() AND id = ? AND status = 'done'",
                        (alert["target"], alert["basis"], alert["met"], json.dumps(alert["start"]), alert["reading"], alert_id))
            con.execute("COMMIT")
        return alert

    def delete(self, alert_id: int):
        with closing(self.connect()) as con:
            con.execute("DELETE FROM main.smart_alerts WHERE portfolio = this_portfolio() AND id = ?", (alert_id,))
        return {"id": alert_id}

    def seen(self, seen: Seen):
        with closing(self.connect()) as con:
            con.execute("UPDATE main.smart_alerts SET seen = 1 WHERE portfolio = this_portfolio() AND status = 'done' AND fired <= ?", (seen.up_to,))
        return {}

    # The background check

    @asynccontextmanager
    async def lifespan(self, app):
        self.stopping.clear()
        threading.Thread(target=self.run, daemon=True).start()
        yield
        self.stopping.set()

    def run(self):
        while not self.stopping.is_set():
            try:
                self.check(time.time())
                self.problem = ""
            except Exception:
                logging.getLogger("uvicorn.error").exception("Checking the smart alerts failed")
                self.problem = "Something went wrong in the last check. The terminal window has the details."
            self.stopping.wait(30)

    def source(self, alert):
        """What an alert is read from: a stock or the economic calendar, which portfolios share, or the account of one portfolio."""
        if alert["kind"] in ECONOMY_KINDS:
            return CALENDAR
        return alert["symbol"], alert["portfolio"] if alert["symbol"] == ACCOUNT else 0

    def due(self, source, now):
        tried = self.tried.get(source, 0)
        if source in self.failed:
            return now - tried >= RETRY_SECONDS
        if source == CALENDAR:
            return now - tried >= CALENDAR_SECONDS    # many results come out before the market opens
        # When the market is closed, one check after the day's last prices is enough
        return now - tried >= CHECK_SECONDS if is_open(now, LATE_MINUTES) else tried < last_session_end(now)

    def check(self, now):
        """All portfolios at once, so that a stock with alerts in several of them is one request."""
        alerts, accounts = [], {}
        for portfolio in portfolios.every(self.connect):
            with portfolios.use(portfolio), closing(self.connect()) as con:
                found = self.rows(con, "status = 'on' ORDER BY id")
            alerts += [{**a, "portfolio": portfolio.id} for a in found]
            accounts[portfolio.id] = portfolio
        due = sorted({self.source(a) for a in alerts if self.due(self.source(a), now)})
        if not due:
            return
        held, held_problem = {}, {}    # by portfolio
        for number in {a["portfolio"] for a in alerts if a["kind"] in NEEDS_COST and self.source(a) in due}:
            with portfolios.use(accounts[number]):
                try:
                    held[number] = self.costs()
                except HTTPException as e:
                    held_problem[number] = e.detail
        for source in due:    # one at a time, because there is no hurry
            if self.stopping.is_set():
                return
            own = [a for a in alerts if self.source(a) == source]
            with portfolios.use(accounts[own[0]["portfolio"]]):    # matters for an account, whose history is only read when an alert needs it
                stock, problem = None, ""
                try:
                    stock = self.load(own[0]["symbol"], own[0]["kind"])
                    self.failed.discard(source)
                except HTTPException as e:
                    self.failed.add(source)
                    problem = f"Not checked: {e.detail}"
                self.tried[source] = now
                for alert in own:
                    number = alert["portfolio"]
                    self.update(alert, stock, held.get(number, {}), held_problem.get(number, "") if alert["kind"] in NEEDS_COST and not problem else problem, now)
        self.checked = time.time()

    def update(self, alert, stock, held, problem, now):
        """Judges one alert and saves the result, unless it was deleted meanwhile."""
        basis, message = alert["basis"], ""
        if not problem and stock.split_ahead(now):
            problem = "It splits its shares today, so this waits for the market to open"
        if not problem:
            if alert["kind"] in (*PRICES, "value_change"):
                adjust_for_splits(alert, stock, now)
            if alert["kind"] in DAILY and alert["start"]["day"] != stock.days[-1]:
                alert["met"] = False
                restart(alert, stock)    # a new day's drop counts, even if the day before had one too
            try:
                met, alert["reading"], text = judge(alert, stock, held, now)
                if met and not alert["met"]:
                    message = text + self.split_doubt(alert, stock)
                if alert["met"] and not met:
                    restart(alert, stock)
                alert["met"] = met and alert["kind"] not in AFRESH
                alert["start"]["level"] = alert["level"]
            except Unclear as e:
                problem = str(e)
                if isinstance(e, Later):
                    self.failed.add(self.source(alert))
        repeats, today = alert["start"].get("repeat"), datetime.fromtimestamp(now, MARKET_TIME).date().isoformat()
        if message and repeats and alert["kind"] not in AFRESH:    # a price can cross the same line many times a day
            message = "" if alert["start"].get("told") == today else message
            alert["start"]["told"] = today
        with closing(self.connect()) as con:
            con.execute("UPDATE main.smart_alerts SET target = ?, basis = ?, met = ?, start = ?, reading = ?, note = ? WHERE id = ? AND status = 'on' AND basis = ?",
                        (alert["target"], alert["basis"], alert["met"], json.dumps(alert["start"]), alert["reading"], problem, alert["id"], basis))
            if message and repeats:
                con.execute("INSERT INTO main.smart_alerts (portfolio, symbol, kind, target, option, basis, met, start, reading, status, fired, message, seen, currency) "
                            "SELECT portfolio, symbol, kind, target, option, basis, met, start, reading, 'done', ?, ?, 0, currency FROM main.smart_alerts "
                            "WHERE id = ? AND status = 'on' AND basis = ?", (time.time(), message, alert["id"], alert["basis"]))
            elif message:
                con.execute("UPDATE main.smart_alerts SET status = 'done', fired = ?, message = ?, seen = 0 WHERE id = ? AND status = 'on' AND basis = ?",
                            (time.time(), message, alert["id"], alert["basis"]))

    def split_doubt(self, alert, stock):
        if alert["kind"].startswith("cross") or alert["kind"] in AT_CLOSE + DATES or len(stock.closes) < 2 or abs(stock.price / stock.closes[-2] - 1) * 100 < BIG_MOVE:
            return ""
        return " The price moved more than 20% in a day. If the stock just split, this can be a false alarm."
