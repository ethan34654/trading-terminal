"""More kinds of smart alerts: about your whole account, coming dates, and more prices and indicators.

alerts.py checks these together with its own kinds, so they share one list, one limit and the same notifications.
An alert about the account has no stock, so its symbol is empty.
"""
from datetime import date, datetime, timedelta

from fastapi import HTTPException

from backend.common.currencies import money
from backend.news.upcoming import fetch_calendar, next_earnings, remember
from backend.portfolio.performance import MARKET_TIME
from backend.trade.technical import BAND_DAYS, SIGNAL, SLOW, bollinger, macd

ACCOUNT = ""                # the symbol of an alert about the whole account
YEAR_DAYS = 252             # trading days
MACD_DAYS = 100             # with fewer, where the averages started still shows

# kind: (lowest target, highest target, choices), as in alerts.py
STOCK_KINDS = {
    "day_rise": (0.5, 999, None), "gain": (0.5, 10000, None),
    "year_high": (None, None, None), "year_low": (None, None, None),
    "band_above": (None, None, None), "band_below": (None, None, None),
    "macd_above": (None, None, None), "macd_below": (None, None, None),
    "earnings_soon": (1, 30, None), "ex_dividend_soon": (1, 30, None),
}
ACCOUNT_KINDS = {
    "total_above": (0.01, 1e12, None), "total_below": (0.01, 1e12, None),
    "account_day_drop": (0.5, 99, None), "account_drawdown": (0.5, 99, None),
    "stock_weight": (1, 100, None), "sector_weight": (1, 100, None),
    "cash_below": (0.01, 1e12, None),
}
KINDS = {**STOCK_KINDS, **ACCOUNT_KINDS}
NEEDS_COST = ("loss", "gain")
DAILY = ("day_drop", "day_rise", "account_day_drop", "year_high", "year_low")    # start over each day, so a second day in a row counts too
AT_CLOSE = ("macd_above", "macd_below")
DATES = ("earnings_soon", "ex_dividend_soon")


class Unclear(Exception):
    """The condition can't be judged right now. The text says why."""


class Later(Unclear):
    """The same, because a source didn't answer. It is worth asking again in some minutes, also when the market is closed."""


def weekdays_until(day, today):
    """Weekdays from today to a date, so that Monday is one day after Friday. Holidays count as ordinary days."""
    return sum((today + timedelta(days=n)).weekday() < 5 for n in range(1, (day - today).days + 1))


def written(day):
    return f"{day:%B} {day.day}"


class Account:
    """What the checks need about the account, in the form of alerts.py's Stock. The daily history is only read if an alert needs it."""
    splits = ()

    def __init__(self, portfolio, performance, risk):
        self.performance, self.risk = performance, risk
        self.now = portfolio()
        self.price = self.now["total"]
        self.days = [datetime.now(MARKET_TIME).date().isoformat()]
        self.closes = [self.price]
        self.read = {}

    def start(self):
        return {"day": self.days[-1], "high": self.price, "low": self.price}

    def split_ahead(self, now):
        return False    # app.py's account already handles splits

    def once(self, name):
        if name not in self.read:
            try:
                self.read[name] = getattr(self, name)()
            except HTTPException as e:
                raise Unclear(f"Not checked: {e.detail}")
        return self.read[name]


def judge_account(alert, account):
    """As alerts.judge, for the kinds about the whole account."""
    kind, target, total = alert["kind"], alert["target"], account.price
    dollars = lambda n: money(n, alert["currency"])
    if kind in ("total_above", "total_below"):
        above = kind == "total_above"
        alert["level"] = total
        return (total >= target if above else total <= target), dollars(total), f"Your account {'rose' if above else 'fell'} to {dollars(total)}. You asked to be told at {dollars(target)}."
    if kind == "cash_below":
        cash = alert["level"] = account.now["free"]    # without what backs short positions and sold options
        what = "cash" if cash == account.now["cash"] else "free cash"
        return cash < target, dollars(cash), f"Your {what} fell below {dollars(target)}. It is {dollars(cash)}."
    if kind == "account_day_drop":
        points = account.once("performance")["points"]
        if len(points) < 2:
            raise Unclear("There is no previous close to compare your account with yet")
        if points[-1]["time"] != account.days[-1]:
            return False, "No prices from today yet", ""    # otherwise the last trading day's drop would count again
        change = (points[-1]["growth"] / points[-2]["growth"] - 1) * 100    # growth leaves out cash you add or withdraw
        alert["level"] = -change
        return change <= -target, f"{change:+.1f}% on the day", f"Your account is down {-change:.1f}% since the previous close, at {dollars(total)}."
    found = account.once("risk")
    if kind == "account_drawdown":
        if not found["drop"]:
            raise Unclear("There is no daily history of your account yet" if "drop_error" not in found else f"Not checked: {found['drop_error']}")
        below = alert["level"] = found["drop"]["below_high"] * 100
        return below >= target, f"{below:.1f}% below its high", f"Your account is {below:.1f}% below its highest value so far, at {dollars(total)}. Cash you added or withdrew isn't counted."
    if kind == "stock_weight":
        parts, what = found["stocks"], "one stock"
    else:
        parts, what = [s for s in found["sectors"] if s["name"] not in ("Funds", "Unknown sector")], "one sector"
    if not parts:
        return False, "No stocks" if kind == "stock_weight" else "No sectors", ""
    largest = max(parts, key=lambda p: p["weight"])
    part = alert["level"] = largest["weight"] * 100
    return part > target, f"{largest['name']} {part:.1f}%", f"{largest['name']} is {part:.1f}% of your account. You asked to be told above {target:g}% in {what}."


def judge_date(alert, today):
    symbol, soon = alert["symbol"], alert["target"]
    found, _ = remember(("calendar", symbol), lambda: fetch_calendar(symbol))
    if found is None:
        raise Unclear("Yahoo didn't give a calendar for this one. Funds don't have one")
    if alert["kind"] == "earnings_soon":
        report = next_earnings(found, today)
        day = report and date.fromisoformat(report["from"])
        sure = " Yahoo marks that date as an estimate, so it can move." if report and not report["confirmed"] else ""
        text = lambda left: f"{symbol} is expected to report earnings {left}, on {written(day)}.{sure}"
    else:
        day = found.get("Ex-Dividend Date")
        day = day if day and day >= today else None
        text = lambda left: f"{symbol}'s ex-dividend date is {left}, on {written(day)}. To get the dividend, you need to own it before that day."
    if day is None:
        return False, "No date yet", ""
    days = alert["level"] = weekdays_until(day, today)
    left = "today" if day == today else f"in {max(days, 1)} weekday{'' if days <= 1 else 's'}"
    return days <= soon, f"{written(day)}, {left}", text(left)


def judge_more(alert, stock, held, closes, today):
    """As alerts.judge, for the kinds in this file. closes: pandas closes, without today's unfinished one for AT_CLOSE kinds."""
    symbol, kind, target, price = alert["symbol"], alert["kind"], alert["target"], stock.price
    dollars = lambda n: money(n, alert["currency"])
    if kind in ACCOUNT_KINDS:
        return judge_account(alert, stock)
    if kind in DATES:
        return judge_date(alert, today)
    if kind == "day_rise":
        if len(stock.closes) < 2:
            raise Unclear("There is no previous close yet")
        change = alert["level"] = (price / stock.closes[-2] - 1) * 100
        return change >= target, f"{change:+.1f}% on the day", f"{symbol} is up {change:.1f}% since the previous close, at {dollars(price)}."
    if kind == "gain":
        if symbol not in held:
            raise Unclear(f"You don't hold {symbol}")
        cost, counted = held[symbol]
        change = alert["level"] = (price / cost - 1) * 100
        return change >= target, f"{change:+.1f}% from your cost", f"{symbol} is {change:.1f}% above your average cost of {dollars(cost)}{counted}, at {dollars(price)}."
    if kind in ("year_high", "year_low"):
        if len(stock.days) <= YEAR_DAYS:
            raise Unclear("It needs a year of prices")
        above = kind == "year_high"
        limit = max(stock.highs[-YEAR_DAYS - 1:-1]) if above else min(stock.lows[-YEAR_DAYS - 1:-1])
        high, low = (price, price) if alert["met"] else stock.since(alert["start"])
        return (high > limit if above else low < limit), f"{dollars(price)}, {'high' if above else 'low'} {dollars(limit)}", \
            f"{symbol} {'rose above its highest' if above else 'fell below its lowest'} price of the past year, {dollars(limit)}. The latest price is {dollars(price)}."
    if kind in ("band_above", "band_below"):
        if len(closes) < BAND_DAYS:
            raise Unclear(f"Bollinger Bands need {BAND_DAYS} days of prices")
        above = kind == "band_above"
        band = float(bollinger(closes)[0 if above else 1].iloc[-1])
        return (price > band if above else price < band), f"{dollars(price)}, band {dollars(band)}", \
            f"{symbol} {'rose above its upper' if above else 'fell below its lower'} Bollinger Band, {dollars(band)}. The latest price is {dollars(price)}."
    if len(closes) < max(MACD_DAYS, SLOW + SIGNAL):
        raise Unclear(f"MACD needs {MACD_DAYS} days of prices")
    line, signal = (float(s.iloc[-1]) for s in macd(closes))
    above = kind == "macd_above"
    return (line > signal if above else line < signal), f"MACD {line:.2f}, signal {signal:.2f}", \
        f"{symbol}'s MACD crossed {'above' if above else 'below'} its signal line at the close: {line:.2f} and {signal:.2f}."
