"""Smart alerts about three things that need more than a price: what a stock is worth, how risky the account is, and
economic announcements.

alerts.py checks these together with its own kinds and those of more_alerts.py. Every number comes from the section of the
page that shows it: the DCF, Yahoo's company figures, the portfolio risk and the economic calendar. So an alert and the page
can't disagree. Nothing is worked out a second time here.
"""
import time
from datetime import datetime, timedelta

from fastapi import HTTPException

from backend.common.currencies import money
from backend.common.shared import num
from backend.portfolio import portfolios
from backend.portfolio.performance import MARKET_TIME
from backend.portfolio.risk import metrics
from backend.portfolio.risk import portfolio_risk
from backend.portfolio.risk import risk_positions
from backend.portfolio.risk import value_at_risk
from backend.research import dcf
from backend.trade.more_alerts import Account, Later, Unclear, weekdays_until, written
from backend.trade.stock import company

KEEP_SECONDS = 3600         # estimates and risk change slowly, and alerts are checked every few minutes
RETRY_SECONDS = 5 * 60      # after a number couldn't be had
PRICES_APART = 0.25         # between Yahoo's company figures and its latest price. More than this is a stock split that only one of them counts
TOLD_KEPT = 200             # announcements that an alert remembers. The calendar lists fewer than this

VALUES = {"analysts": "Analysts' average target", "dcf": "DCF value, base case"}
MEASURES = {"var95": "Value at Risk, one day at 95%", "var99": "Value at Risk, one day at 99%", "shortfall95": "Expected shortfall, one day at 95%",
            "volatility": "Volatility, a year", "beta": "Beta to the S&P 500"}

TOPICS = {"key": "rates, inflation and jobs", "rates": "interest rates", "inflation": "inflation", "jobs": "jobs", "growth": "growth and retail sales"}
COUNTRIES = {"ANY": "US and Canada", "US": "US", "CA": "Canada"}
ANNOUNCEMENTS = {f"{country}:{topic}": f"{place}: {what}" for country, place in COUNTRIES.items() for topic, what in TOPICS.items()}

# kind: (lowest target, highest target, choices), as in alerts.py
VALUE_KINDS = {"value_discount": (1, 95, tuple(VALUES)), "value_premium": (1, 1000, tuple(VALUES)), "value_change": (1, 500, tuple(VALUES))}
RISK_KINDS = {"risk_above": (0.1, 500, tuple(MEASURES)), "risk_share": (5, 100, None)}
ECONOMY_KINDS = {"economy_soon": (1, 15, tuple(ANNOUNCEMENTS)), "economy_result": (None, None, tuple(ANNOUNCEMENTS))}
KINDS = {**VALUE_KINDS, **RISK_KINDS, **ECONOMY_KINDS}
# These compare with what they told you last and not with a line that is crossed, so they are never "already true"
AFRESH = ("value_change", *ECONOMY_KINDS)

# Alerts that one button turns on. The valuation ones are made for each stock you hold
SETS = {
    "valuation": [{"kind": "value_change", "target": 10, "option": "analysts"}],
    "risk": [{"kind": "risk_above", "target": 3, "option": "var95"}, {"kind": "risk_share", "target": 40, "option": None},
             {"kind": "account_drawdown", "target": 10, "option": None}],
    "economy": [{"kind": "economy_soon", "target": 1, "option": "ANY:key"}, {"kind": "economy_result", "target": None, "option": "ANY:key"}],
}
SET_STOCKS = 10             # the largest holdings that the valuation set covers

kept = {}    # key -> (time to ask again, value, why there is none)


def keep(key, work):
    """What work gives, for an hour. Raises Unclear with the reason if it can't be had."""
    until, value, why = kept.get(key, (0, None, None))
    if time.time() >= until:
        value = why = None
        try:
            value = work()
        except HTTPException as e:
            why = (Later if e.status_code >= 500 else Unclear)(f"Not checked: {e.detail}")
        kept[key] = time.time() + (RETRY_SECONDS if why else KEEP_SECONDS), value, why
    if why:
        raise why
    return value


# ------------------------------------------------------------------ valuation
def estimate(symbol, option, splits):
    """What a share is worth by the page's own numbers, in the stock's currency, and the price that was known with it."""
    if option == "dcf":
        # The automatic numbers of the DCF section, and not the ones you typed there. Past splits are part of the key, because the value is per share
        found = keep(("dcf", symbol, *splits), lambda: dcf.dcf(symbol, None, None, None))
        return next(c["value"] for c in found["cases"] if c["case"] == "base"), found["price"]
    info = company(symbol)
    if info is None:
        raise Later("Yahoo's company figures are unavailable right now")
    if info["quoteType"] != "EQUITY":
        raise Unclear(f"{symbol} is a fund, so analysts give it no target")
    target = num(info.get("targetMeanPrice"))
    if target is None:
        raise Unclear(f"Yahoo has no analysts' target for {symbol}")
    return target, num(info.get("currentPrice"))


def judge_value(alert, stock):
    symbol, kind, target, option, price = alert["symbol"], alert["kind"], alert["target"], alert["option"], stock.price
    value, known = estimate(symbol, option, stock.splits)
    if value is None or value <= 0:
        raise Unclear(f"The estimate for {symbol} is zero or less, so it says nothing about the price")
    if known and abs(price / known - 1) > PRICES_APART:
        raise Unclear("The latest price is far from the one in the company figures, so this waits until they fit")
    dollars, name = lambda n: money(n, alert["currency"]), "analysts' average target" if option == "analysts" else "DCF value"
    if kind == "value_change":
        if option == "dcf" and alert["start"].get("method") != dcf.METHOD:    # the app values differently now, which isn't news about the company
            alert["start"].update(method=dcf.METHOD, value=value)
        before = alert["start"].setdefault("value", value)
        change = (value / before - 1) * 100
        alert["level"] = abs(change)
        met = abs(change) >= target
        if met:    # counts from here on
            alert["start"]["value"], alert["level"] = value, 0
        return met, f"{dollars(value)}, {0 if met else change:+.1f}% so far", (f"{symbol}'s {name} {'rose' if change > 0 else 'fell'} {abs(change):.1f}%, from {dollars(before)} to {dollars(value)}. "
                                                          f"The latest price is {dollars(price)}.")
    below = kind == "value_discount"
    apart = (1 - price / value) * 100 if below else (price / value - 1) * 100
    alert["level"] = apart
    side = "below" if price < value else "above"
    return apart >= target, f"{dollars(price)}, {abs(price / value - 1) * 100:.1f}% {side} {dollars(value)}", \
        f"{symbol} is {apart:.1f}% {side} its {name} of {dollars(value)}, at {dollars(price)}. That is an estimate and can be wrong."


# ------------------------------------------------------------------ risk
def owned(account):
    found = risk_positions.everything(account.now)["holdings"]
    if not found:
        raise Unclear("You don't own anything but cash yet, so there is no risk to measure")
    return found


def measured(account, name, work):
    """work's answer about today's holdings, for an hour or until you trade."""
    now = account.now
    units = tuple(sorted([*((h["symbol"], h["qty"]) for h in now["holdings"]), *((f"{s['symbol']} short", s["qty"]) for s in now.get("shorts", ())), *((o["name"], o["contracts"]) for o in now.get("options", ())),
                          *((b["id"], b["face"]) for b in now.get("bonds", ())), *((m["currency"], m["amount"]) for m in now.get("currencies", ()))]))
    return keep((name, portfolios.current().id, round(now["cash"]), units), lambda: work(owned(account)))


def judge_risk(alert, account):
    kind, target, option = alert["kind"], alert["target"], alert["option"]
    if kind == "risk_share":
        parts = measured(account, "share", lambda holdings: portfolio_risk.by_holding(holdings, account.price))
        largest, whole = max(parts["stocks"], key=lambda p: p["risk"]), parts.get("others")
        part = alert["level"] = largest["risk"] * 100
        return part > target, f"{largest['symbol']} {part:.1f}%", \
            f"{largest['symbol']} causes {part:.1f}% of the ups and downs of your {'account' if whole else 'stocks'}, with {abs(largest['money']) * 100:.1f}% of {'its size' if whole else 'the money in them'}. You asked to be told above {target:g}%."
    if option.startswith(("var", "shortfall")):
        measure, level = option[:-2], option[-2:]
        losses = measured(account, "losses", lambda holdings: value_at_risk.risk_limits(holdings, account.price))
        value = alert["level"] = losses[measure][level] * 100
        what = f"On {100 - int(level)} of 100 days you could lose {'more than that' if measure == 'var' else 'that much on average'}, judging by how today's holdings moved in the past."
        return value > target, f"{value:.2f}%, {money(value / 100 * account.price, alert['currency'])}", \
            f"Your account's {'Value at Risk' if measure == 'var' else 'expected shortfall'} for one day at {level}% rose above {target:g}%. It is {value:.2f}%, or {money(value / 100 * account.price, alert['currency'])}. {what}"
    found = measured(account, "metrics", lambda holdings: metrics.measure(holdings, account.price))["account"]
    if found is None:
        raise Unclear("Too much of your money is in stocks without a year of prices")
    if option == "beta":
        value = alert["level"] = found["beta"]
        return value > target, f"{value:.2f}", f"Your account's beta rose above {target:g}. It is {value:.2f}, so it has moved about {value:.2f} times as much as the S&P 500 over the past year."
    value = alert["level"] = found["volatility"] * 100
    return value > target, f"{value:.1f}%", f"Your account's volatility rose above {target:g}% a year. It is {value:.1f}%, for today's holdings on the past year's prices."


# ------------------------------------------------------------------ economy
class Announcements(Account):
    """The economic calendar in the form of alerts.py's Stock. announcements: Economy.calendar"""
    def __init__(self, announcements):
        self.events = announcements()["events"]
        self.price = 0
        self.closes = [0]
        self.days = [datetime.now(MARKET_TIME).date().isoformat()]


def topic(event):
    """Which of TOPICS an announcement of economy.py belongs to, or None for the smaller ones."""
    name = event["name"]
    if "interest rate decision" in name:
        return "rates"
    if "nflation" in name or name.startswith("Producer prices"):
        return "inflation"
    if name.startswith(("New jobs", "Unemployment rate")):
        return "jobs"
    return "growth" if name.startswith(("GDP", "Retail sales")) else None


def wanted(event, option):
    country, subject = option.split(":")
    found = topic(event)
    return country in ("ANY", event["country"]) and (found in ("rates", "inflation", "jobs") if subject == "key" else found == subject)


def figure(value, unit):
    return f"{value * 1000:,.0f}" if unit == "K" else f"{value:g}{unit}"


def numbers(event, *names):
    """Such as "3.1%, expected 3%, last time 2.9%" """
    words = {"actual": "", "expected": "expected ", "previous": "last time "}
    return ", ".join(f"{words[n]}{figure(event[n], event['unit'])}" for n in names if event[n] is not None)


def judge_economy(alert, calendar, now):
    """Each announcement counts once. The ones that count already when the alert is turned on aren't told."""
    events = [(datetime.fromisoformat(e["time"]).astimezone(MARKET_TIME), e) for e in calendar.events if wanted(e, alert["option"])]
    at, today = datetime.fromtimestamp(now, MARKET_TIME), datetime.fromtimestamp(now, MARKET_TIME).date()
    coming = [(when, e) for when, e in events if when > at]
    reading = f"Next: {coming[0][1]['name']}, {coming[0][1]['country']}, {written(coming[0][0])}" if coming else "Nothing listed yet"
    if alert["kind"] == "economy_soon":
        due = [(when, e) for when, e in coming if weekdays_until(when.date(), today) <= alert["target"]]
    else:
        due = [(when, e) for when, e in events if when <= at + timedelta(hours=1) and e["actual"] is not None]
    key = lambda e: f"{e['time']} {e['country']} {e['name']}"
    first, seen = "seen" not in alert["start"], alert["start"].setdefault("seen", [])
    new = [(when, e) for when, e in due if key(e) not in seen]
    alert["start"]["seen"] = [*seen, *(key(e) for _, e in new)][-TOLD_KEPT:]
    if first or not new:
        return False, reading, ""
    lines = {}    # one for each moment, because several figures often come out together
    for when, e in new:
        figures = numbers(e, *(("expected", "previous") if alert["kind"] == "economy_soon" else ("actual", "expected", "previous")))
        lines.setdefault(when, []).append(f"{e['name']} ({COUNTRIES[e['country']]}){f': {figures}' if figures else ''}")
    if alert["kind"] == "economy_result":
        return True, reading, "\n".join(f"{'; '.join(parts)}." for parts in lines.values())
    clock = lambda when: f"{when:%A}, {written(when)} at {when.hour % 12 or 12}:{when:%M} {when:%p} New York time"
    return True, reading, "\n".join(f"{clock(when)}: {'; '.join(parts)}." for when, parts in lines.items())


def judge_watch(alert, stock, now):
    """As alerts.judge, for the kinds in this file. It writes in alert["start"] what an AFRESH kind has told you."""
    if alert["kind"] in VALUE_KINDS:
        return judge_value(alert, stock)
    if alert["kind"] in RISK_KINDS:
        return judge_risk(alert, stock)
    return judge_economy(alert, stock, now)
