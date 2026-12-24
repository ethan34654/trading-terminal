"""What a portfolio report says, before it is turned into an Excel file or slides.

Every number comes from the address that the page itself asks, so a report never shows a second version of a figure. A part
that can't be loaded is left out, and the report says why. report_excel.py and report_slides.py write the files.
"""
import asyncio
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from urllib.parse import quote, urlencode

from fastapi import HTTPException

import currencies
import portfolios
from currencies import money
from shared import written

log = logging.getLogger("uvicorn.error")

WHOLE = "S&P 500"       # its row among the sectors
MOST_VALUED = 12        # stocks in the valuation table, largest first. Each one takes a few seconds
MOST_COMPANIES = 25     # in the table of what the funds hold too
# What the report needs: name -> (the page's address for it, its options, what it is called when it is missing)
ASKED = {
    "benchmarks": ("/api/benchmarks", {}, "Benchmark comparison"),
    "risk": ("/api/risk", {}, "Sectors and biggest drop"),
    "metrics": ("/api/metrics", {}, "Volatility and beta by stock"),
    "loss": ("/api/value-at-risk", {}, "Value at risk"),
    "by_holding": ("/api/risk-by-holding", {}, "Risk by holding"),
    "factors": ("/api/factor-exposure", {}, "Factor exposure"),
    "selling": ("/api/liquidity", {}, "Liquidity"),
    "stress": ("/api/stress", {}, "Past crashes"),
    "why": ("/api/outperformance", {}, "Attribution"),
    "profit": ("/api/attribution", {}, "Profit by stock"),
    "inside": ("/api/xray", {}, "Companies inside your funds"),
    "journal": ("/api/journal", {}, "Investment theses"),
    "outcomes": ("/api/journal/results", {}, "Result of each buy"),
    "tape": ("/api/tape", {}, "Market prices"),
    "market": ("/api/market", {}, "Market sectors"),
    "economy": ("/api/economy", {}, "Economy"),
    "news": ("/api/news", {}, "Headlines"),
}
EFFECTS = {"sectors": "Sectors", "picks": "Stock picks", "cash": "Cash", "currency": "Currencies", "funds": "Funds", "other": "Shorts and options",
           "timing": "Time of your trades", "rest": "Small differences"}    # as outperformance.js writes them
METHODS = {"dcf": "DCF", "dividends": "Dividends", "residual": "Residual income", "comparable": "Similar companies"}
ECONOMY = [("policy", "Central bank rate, upper end"), ("cpi", "Inflation, past year"), ("core", "Inflation without food and energy"), ("unemployment", "Unemployment"), ("10y", "10-year government bond yield"), ("gdp_year", "Economic growth, past year")]


@dataclass
class Table:
    """columns: (heading, kind of value). A kind is one of FORMATS in report_excel.py. total: headings to add up below the rows"""
    title: str
    columns: list
    rows: list
    note: str = ""
    total: tuple = ()


@dataclass
class Report:
    name: str
    currency: str
    made: datetime
    account: dict
    found: dict                                    # name in ASKED -> its answer
    missing: dict = field(default_factory=dict)    # what is left out -> why
    valued: dict = field(default_factory=dict)     # symbol -> valuation.py's answer, or why there is none

    def get(self, name):
        return self.found.get(name) or {}

    def money(self, amount):
        return money(amount, self.currency)


# ------------------------------------------------------------------ loading
def finder(app):
    """A function that asks one of the page's addresses for its answer, about the open portfolio. It calls the app itself, without the network."""
    def ask(path, **options):
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http", "root_path": "", "client": None, "server": None,
                 "path": path, "raw_path": quote(path).encode(), "query_string": urlencode(options).encode(),
                 "headers": [(b"host", b"localhost"), (b"x-portfolio", str(portfolios.current().id).encode())]}
        status, body = 0, bytearray()

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            nonlocal status
            status = message.get("status", status)
            body.extend(message.get("body", b""))

        try:
            asyncio.run(app(scope, receive, send))
        except Exception as e:    # it was answered with an error first
            log.error("Report: %s failed", path, exc_info=e)
        answer = json.loads(body) if body else {}
        if status != 200:
            raise HTTPException(status or 500, answer.get("detail") or "Something went wrong in the app. The terminal window has the details.")
        return answer
    return ask


def collect(ask):
    """Everything for a report about the open portfolio. Raises if even its holdings can't be loaded, or if it never had a trade."""
    account = ask("/api/portfolio")
    mine = portfolios.current()
    if not (account["trades"] or account["other_trades"]):
        raise HTTPException(400, "This portfolio has no trades yet, so there is nothing to report. Buy a stock first.")
    report = Report(mine.name, mine.currency, datetime.now(timezone.utc), account, {})

    def attempt(path, options):
        try:
            return ask(path, **options), None
        except HTTPException as e:
            return None, str(e.detail)

    held = [h["symbol"] for h in sorted(account["holdings"], key=lambda h: -h["value"])]
    asked = {name: (path, options) for name, (path, options, _) in ASKED.items()}
    asked["why"] = asked["why"][0], {"benchmark": "XIU" if mine.currency == "CAD" else "SPY"}    # as the page starts
    with ThreadPoolExecutor(5) as pool:    # each with its own copy of the context, which knows the open portfolio
        jobs = {name: pool.submit(copy_context().run, attempt, *what) for name, what in asked.items()}
    for name, job in jobs.items():
        answer, problem = job.result()
        if problem:
            report.missing[ASKED[name][2]] = problem
        else:
            report.found[name] = answer
    # Later and fewer at once, because each one asks Yahoo about several companies
    with ThreadPoolExecutor(3) as pool:
        jobs = {symbol: pool.submit(copy_context().run, attempt, f"/api/valuation/{symbol}", {}) for symbol in held[:MOST_VALUED]}
    for symbol, job in jobs.items():
        answer, problem = job.result()
        report.valued[symbol] = answer or problem
    return report


# ------------------------------------------------------------------ small tools
def day(text):
    return date.fromisoformat(text[:10]) if text else None


def said(text):
    return written(day(text)) if text else ""


def percent(x, digits=1):
    return f"{abs(x) * 100:.{digits}f}%"


def points(x):
    n = f"{abs(x) * 100:.1f}"
    return f"{n} percentage point{'' if n == '1.0' else 's'}"


def and_list(names):
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]])) if names else ""


def benchmark(report):
    """(name, its row) of the benchmark that sentences compare with: SPY if it is picked, or else the first one."""
    rows = {name: row for name, row in report.get("benchmarks").get("rows", {}).items() if name != "account"}
    name = "SPY" if "SPY" in rows else next(iter(rows), None)
    return name, rows.get(name)


# ------------------------------------------------------------------ sentences
def headline(report):
    """The whole report in one sentence."""
    yours = report.get("benchmarks").get("rows", {}).get("account")
    if not yours:
        return f"The account is worth {report.money(report.account['total'])}"
    text = f"{'Up' if yours['return'] > 0 else 'Down'} {percent(yours['return'])}" if abs(yours["return"]) >= 0.0005 else "Unchanged"
    name, other = benchmark(report)
    if other:
        ahead = yours["return"] - other["return"]
        text += f", {points(ahead)} {'ahead of' if ahead >= 0 else 'behind'} {name}" if abs(ahead) >= 0.0005 else f", the same as {name}"
    return text


def highlights(report):
    """What stands out, as (heading, sentence). Only what the numbers say, without advice."""
    found = []
    account, total = report.account, report.account["total"]
    if effects := report.get("why").get("effects"):
        largest = sorted(((EFFECTS[k], v) for k, v in effects.items() if k != "rest" and abs(v) >= 0.0005), key=lambda e: -abs(e[1]))[:2]
        parts = [f"{name.lower()} {'added' if v > 0 else 'cost'} {points(v)}" for name, v in largest]
        if parts:
            found.append(("Return", f"Against the {report.get('why')['name']}, {' and '.join(parts)}."))
    if stocks := report.get("profit").get("stocks"):
        best, worst = stocks[0], stocks[-1]
        parts = [f"{best['symbol']} made the most, {report.money(best['profit'])}"] if best["profit"] > 0 else []
        parts += [f"{worst['symbol']} lost the most, {report.money(-worst['profit'])}"] if worst["profit"] < 0 else []
        if parts:
            found.append(("Profit", f"{', and '.join(parts)}, dividends included."))
    over = report.get("inside").get("warnings", [])
    if over:
        parts = [f"{w['name']} is {percent(w['weight'])} of the account, above your {w['limit']:.0f}% limit" for w in over[:2]]
        found.append(("Concentration", f"{' and '.join(parts)}, counting what your funds hold."))
    elif account["holdings"] and total > 0:
        largest = max(account["holdings"], key=lambda h: h["value"])
        found.append(("Concentration", f"The largest holding is {largest['symbol']}, at {percent(largest['value'] / total)} of the account."))
    if len(risky := report.get("by_holding").get("stocks", [])) > 1:
        top = max(risky, key=lambda r: r["risk"])
        found.append(("Risk", f"{top['symbol']} causes {percent(top['risk'], 0)} of the ups and downs with {percent(top['money'], 0)} of the money in stocks."))
    worst = (report.get("risk").get("drop") or {}).get("worst")
    if worst:
        found.append(("Biggest drop", f"The account fell {percent(worst['part'])} from {said(worst['from']['time'])} to {said(worst['to']['time'])}."))
    if loss := report.get("loss"):
        found.append(("A bad day", f"On 1 day in 20, today's holdings would have lost {report.money(loss['var_money'])} or more, and {report.money(loss['shortfall_money'])} on average on those days."))
    return found


def commentary(report):
    """The market in a few sentences, made from the figures. (heading, sentence)"""
    found = []
    tape = {i["name"]: i for i in report.get("tape").get("items", [])}
    sectors = sorted((s for s in report.get("market").get("sectors") or [] if s.get("month") is not None and s["name"] != WHOLE), key=lambda s: -s["month"])
    if "S&P 500" in tape:
        i = tape["S&P 500"]
        text = f"The S&P 500 closed at {i['price']:,.0f} on {said(i['date'])}, {'up' if i['change'] >= 0 else 'down'} {percent(i['change'], 2)} on the day."
        found.append(("Stocks", text if not report.get("tape").get("open") else text.replace("closed at", "was at").replace(" on the day", " that day")))
    if stocks := report.get("market").get("stocks"):
        found.append(("Breadth", f"{stocks['rising']:,} of {stocks['count']:,} large and mid-size US stocks rose, and {percent(stocks['over_200'], 0)} are above their 200-day average."))
    if len(sectors) > 1:
        a, b = sectors[0], sectors[-1]
        move = lambda s: f"{'+' if s['month'] >= 0 else '-'}{percent(s['month'])}"
        found.append(("Sectors", f"{a['name']} did best over the past month ({move(a)}) and {b['name']} worst ({move(b)})."))
    calm = report.get("market").get("volatility") or {}
    if calm.get("vix"):
        found.append(("Volatility", f"The VIX is at {calm['vix']:.1f}" + (f", {'higher' if calm['rank'] >= 0.5 else 'lower'} than on {percent(max(calm['rank'], 1 - calm['rank']), 0)} of the days of the past year." if calm.get("rank") is not None else ".")))
    latest = economy_latest(report)
    if {"policy", "cpi", "unemployment"} <= set(latest):
        where, bank = ("Canadian", "The Bank of Canada's rate is") if report.currency == "CAD" else ("US", "The Federal Reserve's rate goes up to")
        found.append(("Economy", f"{bank} {latest['policy'][1]:.2f}%. {where} prices rose {latest['cpi'][1]:.1f}% in the year to {day(latest['cpi'][0]):%B}, and unemployment was {latest['unemployment'][1]:.1f}%."))
    return found


def economy_latest(report):
    """{name in ECONOMY: (date, value, source)} of the portfolio's own country, or the US."""
    series, country = report.get("economy").get("series", {}), "ca" if report.currency == "CAD" else "us"
    return {key: (*series[f"{country}_{key}"]["points"][-1], series[f"{country}_{key}"]["source"]) for key, _ in ECONOMY if series.get(f"{country}_{key}", {}).get("points")}


# ------------------------------------------------------------------ tables
def facts(report):
    """The account in single numbers: (name, value, kind)."""
    account, rows = report.account, report.get("benchmarks").get("rows", {})
    yours, (name, other) = rows.get("account") or {}, benchmark(report)
    found = [("Account value", account["total"], "money"), ("Total profit", account["return"], "gain"), ("Return", yours.get("return"), "change")]
    if other:
        found += [(f"{name} over the same days", other["return"], "change"), (f"Difference from {name}, percentage points", (yours["return"] - other["return"]) * 100, "gain")]
    found += [("Money you put in", account["start"] + sum(c["amount"] for c in account["cash_changes"]), "money"), ("Cash", account["cash"], "money"), ("Realized profit", account["realized"], "gain"),
              ("Dividends received", sum(d["amount"] for d in account["dividends"]), "money"), ("Stocks and funds held", len(account["holdings"]), "number")]
    if account["others"]:
        found.append(("Short positions and options", account["others"], "money"))
    return found


def benchmark_table(report):
    found = report.get("benchmarks")
    about = found.get("about", {})
    rows = [["Your account" if n == "account" else n, "" if n == "account" else about.get(n, ""), r["return"], r["worst_drop"], r["volatility"], r["sharpe"], r["sortino"], r["beta"]]
            for n, r in found.get("rows", {}).items()]
    note = ""
    if rows:
        note = f"From {said(found['times'][0])} to {said(found['times'][-1])}, dividends included, in {currencies.NAMES[report.currency]}s."
        if found["days"] < found["min_days"]:
            note += f" Volatility and the ratios need {found['min_days']} trading days."
    return Table("Your account and its benchmarks", [("", "text"), ("What it is", "wide"), ("Return", "change"), ("Biggest drop", "change"), ("Volatility", "percent"), ("Sharpe", "ratio"), ("Sortino", "ratio"), ("Beta", "ratio")], rows, note)


def month_table(report):
    """The return of each calendar month, from the last value of the month before."""
    found = report.get("benchmarks")
    times, lines = found.get("times", []), found.get("lines", {})
    ends = [i for i, t in enumerate(times) if i == len(times) - 1 or t[:7] != times[i + 1][:7]]
    rows = []
    for before, now in zip([0, *ends], ends):
        if now > before:
            rows.append([f"{day(times[now]):%b %Y}", *(line[now] / line[before] - 1 for line in lines.values())])
    return Table("Return by month", [("Month", "text"), *(("Your account" if n == "account" else n, "change") for n in lines)], rows[::-1], "The first and last month may not be whole.")


def daily_table(report):
    found = report.get("benchmarks")
    lines = found.get("lines", {})
    return Table("Growth of 100", [("Date", "date"), *(("Your account" if n == "account" else n, "ratio") for n in lines)],
                 [[day(t), *(line[i] * 100 for line in lines.values())] for i, t in enumerate(found.get("times", []))])


def allocation_tables(report):
    inside, total = report.get("inside"), report.account["total"] or 1
    if not inside:
        return []
    cash = report.account["cash"] + report.account["others"]
    tables = []
    for title, key, note in (("By sector", "sectors", "Counts the sectors inside your funds."), ("By company, inside funds too", "companies", "From the lists that funds publish. A company counts once, however many funds hold it."),
                             ("By country", "countries", "Where each company is based, inside your funds too.")):
        rows = [[r["name"], r.get("title") or "", r["value"], r["value"] / total, ", ".join(r["from"])] for r in inside[key][:MOST_COMPANIES]]
        rest = sum(r["value"] for r in inside[key][MOST_COMPANIES:]) + (inside["smaller"]["value"] if key == "companies" else 0)
        rows += [["Smaller companies" if key == "companies" else "Others", "", rest, rest / total, ""]] if rest > 0.005 else []
        if key == "companies":
            rows += [[r["name"], "", r["value"], r["value"] / total, ", ".join(r["from"])] for r in inside["not_companies"]]
        rows.append(["Cash", "", cash, cash / total, ""])
        columns = [(key[:-3].capitalize() + "y" if key != "sectors" else "Sector", "text"), ("Name", "wide"), ("Value", "money"), ("Part of account", "percent"), ("Held through", "wide")]
        if key != "companies":
            rows, columns = [[r[0], *r[2:]] for r in rows], [columns[0], *columns[2:]]
        tables.append(Table(title, columns, rows, note, ("Value", "Part of account")))
    return tables


def risk_facts(report):
    """(name, value, kind) of the whole account."""
    metrics, loss, inside = report.get("metrics"), report.get("loss"), report.get("by_holding")
    whole, worst = metrics.get("account") or {}, (report.get("risk").get("drop") or {}).get("worst")
    found = [("Volatility, a year", whole.get("volatility"), "percent"), ("Beta to SPY", whole.get("beta"), "ratio"),
             ("Sharpe ratio of the stocks", (metrics.get("together") or {}).get("sharpe"), "ratio"), ("Sortino ratio of the stocks", (metrics.get("together") or {}).get("sortino"), "ratio"),
             ("Biggest drop so far", -worst["part"] if worst else None, "change")]
    if loss:
        chance = f"{loss['confidence']:.0%}, 1 {loss['period']}"
        found += [(f"Value at risk ({chance})", loss["var"], "percent"), ("Value at risk, money", loss["var_money"], "money"),
                  (f"Expected shortfall ({chance})", loss["shortfall"], "percent"), ("Expected shortfall, money", loss["shortfall_money"], "money"),
                  ("Value at risk of the S&P 500", loss["market"]["var"], "percent")]
    if len(inside.get("stocks", [])) > 1:
        found.append(("Risk removed by spreading", 1 - inside["volatility"] / inside["separately"], "percent"))
    if market := next((m for m in (report.get("selling").get("sizes") or [{}])[0].get("markets", []) if m["key"] == "crisis"), None):
        found.append(("Time to sell everything in a crisis", "Under 1 day" if market["days"] < 1 else f"{market['days']:.0f} days", "right"))
        if market["cost"] >= 0.0005:
            found.append(("Cost of selling in a crisis", market["cost"], "percent"))
    return [f for f in found if f[1] is not None]


def holding_risk_table(report):
    found, metrics = report.get("by_holding"), {m["symbol"]: m for m in report.get("metrics").get("stocks", [])}
    rows = [[r["symbol"], r["money"], r["risk"], r["risk"] - r["money"], r["volatility"], *(metrics.get(r["symbol"], {}).get(k) for k in ("beta", "sharpe", "sortino"))] for r in found.get("stocks", [])]
    return Table("Risk by holding", [("Stock", "text"), ("Part of the money", "percent"), ("Part of the risk", "percent"), ("Risk minus money", "tilt"), ("Volatility", "percent"), ("Beta", "ratio"), ("Sharpe", "ratio"), ("Sortino", "ratio")], rows,
                 f"Today's holdings on prices from {said(found['from'])} to {said(found['to'])}. The parts are of the money in stocks." if rows else "")


def stress_table(report):
    rows = [[c["name"], day(c["from"]), day(c["to"]), c["market"], c["account"], c["amount"], c["estimated"]] for c in report.get("stress").get("crashes", [])]
    return Table("Past crashes on today's holdings", [("Crash", "wide"), ("From", "date"), ("To", "date"), ("S&P 500", "change"), ("Your account", "change"), ("Your account, money", "gain"), ("Part estimated", "percent")], rows,
                 "What today's holdings would have done. Stocks that didn't trade yet are estimated from their beta.")


def factor_table(report):
    found = report.get("factors")
    rows = [[f["name"], f["value"], f["low"], f["high"], "Yes" if f["clear"] else "Could be zero"] for f in found.get("mix", {}).get("factors", [])]
    return Table("Factor exposure", [("Factor", "text"), ("Exposure", "ratio"), ("Low", "ratio"), ("High", "ratio"), ("Clear", "text")], rows,
                 f"From {said(found['from'])} to {said(found['to'])}. A market exposure of 1 moves as much as the market. Low and high are the likely range." if rows else "")


def effect_table(report):
    found = report.get("why")
    rows = [[EFFECTS[k], v] for k, v in found.get("effects", {}).items() if k in EFFECTS and abs(v) > 1e-7]
    return Table(f"Why your return differs from the {found.get('name', 'index')}", [("Effect", "text"), ("Difference it made", "change")], rows,
                 f"From {said(found['from'])} to {said(found['to'])}: you {found['yours']:+.2%}, the index {found['index']:+.2%}. Days that have finished only." if rows else "", ("Difference it made",))


def sector_effect_table(report):
    rows = [[s["name"], s["weight"], s["index_weight"], s["return"], s["index_return"], s["from_sector"], s["from_picks"]] for s in report.get("why").get("sectors", [])]
    return Table("By sector", [("Sector", "wide"), ("You had", "percent"), ("Index had", "percent"), ("Your return", "change"), ("Index return", "change"), ("From the sector's size", "change"), ("From your stocks", "change")], rows,
                 "Average parts over the whole time. The last two columns are parts of the difference above.")


def period_table(report):
    rows = [[p["name"], p["yours"], p["index"], p["yours"] - p["index"]] for p in report.get("why").get("periods", [])]
    return Table("Against the index over time", [("Period", "text"), ("You", "change"), ("Index", "change"), ("Difference", "change")], rows)


def profit_table(report):
    rows = [[s["symbol"], s["bought"], s["sold"], s["value"], s["dividends"], s["profit"], "Yes" if s["held"] else "No"] for s in report.get("profit").get("stocks", [])]
    return Table("Profit by stock", [("Stock", "text"), ("Bought for", "money"), ("Sold for", "money"), ("Worth now", "money"), ("Dividends", "money"), ("Profit", "gain"), ("Still held", "text")], rows, "Sold, plus worth now, plus dividends, minus bought.", ("Profit",))


def thesis_table(report):
    """The reasons and notes of every buy of a stock you still hold, newest first, and how that buy did."""
    held, outcomes = {h["symbol"] for h in report.account["holdings"]}, report.get("outcomes")
    rows = []
    for t in report.get("journal").get("trades", []):
        if t["side"] == "buy" and t["symbol"] in held and (t["reason"] or t["note"]):
            result = outcomes.get(str(t["id"])) or {}
            profit = result.get("profit")
            rows.append([t["symbol"], day(t["ts"]), t["reason"], t["note"], profit, profit / result["cost"] if profit is not None and result["cost"] else None])
    return Table("Why you own what you own", [("Stock", "text"), ("Bought", "date"), ("Reason", "wide"), ("Your thesis", "long"), ("Profit of this buy", "gain"), ("Return", "change")], rows,
                 "From your trading journal, in your own words.")


def without_thesis(report):
    told = {row[0] for row in thesis_table(report).rows}
    return [h["symbol"] for h in report.account["holdings"] if h["symbol"] not in told]


def valuation_table(report):
    """Each method's value per share. A cell is empty where the method doesn't suit the company."""
    rows = []
    for symbol, found in report.valued.items():
        if isinstance(found, str):
            continue
        models = {m["model"]: m for m in found["models"]}
        dcf, reverse, market = models["dcf"], models["reverse"], found["market"]
        rows.append([symbol, found["name"], found["price"], dcf["value"], dcf.get("low"), dcf.get("high"), *((models[m]["value"] for m in METHODS if m != "dcf")), market.get("targetLowPrice"), market.get("targetHighPrice"),
                     reverse.get("implied"), reverse.get("past")])
    return Table("Value per share by method", [("Stock", "text"), ("Company", "wide"), ("Price", "price"), ("DCF", "value"), ("DCF, bear", "value"), ("DCF, bull", "value"), ("Dividends", "value"), ("Residual income", "value"), ("Similar companies", "value"),
                 ("Lowest analyst target", "value"), ("Highest analyst target", "value"), ("Sales growth the price assumes", "percent"), ("Past sales growth", "percent")], rows,
                 "In US dollars, with the app's automatic numbers. The methods often disagree, so read them as a range and not as a target. Green is above today's price, red is below.")


def not_valued(report):
    """(stock, method or "All", why) for every gap in the valuation table."""
    rows = []
    for symbol, found in report.valued.items():
        if isinstance(found, str):
            rows.append([symbol, "All", found])
        else:
            rows += [[symbol, METHODS[m["model"]], m["missing"] or next(iter(m.get("warnings", ())), "")] for m in found["models"] if m["model"] in METHODS and m["value"] is None]
    held = sorted(report.account["holdings"], key=lambda h: -h["value"])
    rows += [[h["symbol"], "All", f"Only the {MOST_VALUED} largest holdings are valued in a report"] for h in held[MOST_VALUED:]]
    return Table("Not valued", [("Stock", "text"), ("Method", "wide"), ("Why", "long")], rows)


def price_table(report):
    """What the market bar shows. A yield's change is in percentage points."""
    rows = [[i["name"], f"{i['price']:,.{i['digits']}f}{'%' if i['yield'] else ''}", f"{i['change']:+.2f} points" if i["yield"] else f"{i['change']:+.2%}", day(i["date"])] for i in report.get("tape").get("items", [])]
    return Table("Market prices", [("Market", "text"), ("Latest", "right"), ("Change on the day", "signed"), ("Date", "date")], rows)


def market_sector_table(report):
    rows = [[s["name"], s["fund"], *(s.get(k) for k in ("day", "week", "month", "quarter", "ytd", "year"))] for s in sorted(report.get("market").get("sectors") or [], key=lambda s: -(s.get("month") or -9))]
    return Table("US sectors", [("Sector", "wide"), ("Fund", "text"), *((n, "change") for n in ("Day", "Week", "Month", "3 months", "This year", "Year"))], rows, "Returns of the sector funds, best month first.")


def economy_table(report):
    latest, where = economy_latest(report), "Canada" if report.currency == "CAD" else "United States"
    rows = [[name, latest[key][1] / 100, day(latest[key][0]), latest[key][2]] for key, name in ECONOMY if key in latest]
    return Table(f"Economy, {where}", [("Figure", "wide"), ("Latest", "percent"), ("For", "date"), ("Source", "wide")], rows)


def news_table(report):
    rows = [[day(a["time"]), a["title"], ", ".join(a["about"]), a["source"], a["url"]] for a in report.get("news").get("articles", [])]
    return Table("Headlines", [("Date", "date"), ("Headline", "long"), ("About", "text"), ("Source", "wide"), ("Link", "link")], rows)


def method_table(report):
    """How each figure is worked out, from what, and how fresh that is. The risk figures bring their own description."""
    risk_free = report.get("benchmarks").get("risk_free")
    rate = f"The safe return is the 10-year Treasury yield, {risk_free:.2%}. " if risk_free else ""
    end = lambda name, key="to": day(report.get(name).get(key))
    price_days = [h["price_date"] for h in report.account["holdings"]]
    rows = [
        ["Account value", "Cash + shares × latest price + short positions and options", "Market price", "Yahoo Finance", day(max(price_days, default=None)), "Can be delayed by 15 minutes or more, or be the last close"],
        ["Return", "Growth of the account day by day, so that adding or withdrawing cash doesn't count as profit", "Calculated", "Your trades, Yahoo Finance", day((report.get("benchmarks").get("times") or [None])[-1]), "Dividends are included on both sides"],
        ["Sharpe and Sortino ratio", "(Yearly average return − safe return) ÷ volatility. Sortino only counts days below the safe return as risk", "Calculated", "Yahoo Finance", day(report.get("benchmarks").get("risk_free_day")), f"{rate}Needs {report.get('benchmarks').get('min_days', 60)} trading days"],
        ["Volatility and beta", "Standard deviation of daily returns × √252. Beta = covariance with SPY ÷ variance of SPY", "Calculated", "Yahoo Finance", end("metrics"), "Today's holdings on the past year"],
        ["Risk by holding", "Weight × covariance with the whole mix ÷ variance of the mix, so that the parts add up to 100%", "Calculated", "Yahoo Finance", end("by_holding"), "A stock that moves against the rest takes risk away"],
        ["Factor exposure", "Regression of daily returns on the Fama-French five factors and momentum", "Calculated", "Kenneth French, Dartmouth College", end("factors"), "The factor data arrives one to two months late"],
        ["Past crashes", "Each stock's own return in the crash, or beta × the market if it didn't trade yet", "Estimate", "Yahoo Finance", end("stress"), "A new crash can be different"],
        ["Attribution", "Brinson-Fachler for each day, linked over time with Cariño's method", "Calculated", "Fund companies' lists, Yahoo Finance", end("why"), "The index's sectors are rebuilt from its companies"],
        ["DCF", "5 years of free cash flow + a value for the years after, both discounted at WACC", "Estimate", "Company reports through Yahoo Finance", report.made.date(), "Automatic assumptions. Change them in Research"],
        ["Similar companies", "Middle value from P/E, forward P/E, EV/EBITDA, price to sales and price to book of the industry's largest companies", "Estimate", "Yahoo Finance", report.made.date(), "The companies are picked by the app"],
        ["Dividends and residual income", "Future dividends, or book value + profit above what investors ask for, in today's money", "Estimate", "Company reports through Yahoo Finance", report.made.date(), "Only suits some companies"],
        ["Market commentary", "Sentences filled in with the figures in the tables next to them", "Market price", "Yahoo Finance, FRED, Statistics Canada, Bank of Canada", report.made.date(), "Headlines link to their publisher"],
    ]
    absent = set() if report.get("why").get("effects") else {"Attribution"}
    if all(isinstance(v, str) for v in report.valued.values()):
        absent |= {"DCF", "Similar companies", "Dividends and residual income"}
    rows = [row for row in rows if row[0] not in absent]
    for name in ("loss", "selling"):
        if about := report.get(name).get("method"):
            rows.insert(5, [about["name"], about["formula"], "Calculated", "Yahoo Finance", end(name), " ".join(about["notes"])])
    return Table("How the numbers were made", [("Figure", "wide"), ("How it is worked out", "long"), ("Kind", "text"), ("Source", "wide"), ("Data up to", "date"), ("Good to know", "long")], rows)


def input_table(report):
    """What went into the figures that describe their own inputs."""
    rows = []
    for name in ("loss", "selling"):
        about = report.get(name).get("method") or {"inputs": []}
        for i in about["inputs"]:
            value = i["value"]
            if not isinstance(value, str) and value is not None:
                value = f"{value:.2%}" if i["unit"] == "percent" else report.money(value) if i["unit"] == "money" else f"{value:,.4g}"
            rows.append([about["name"], i["name"], value or "", i["kind"].capitalize(), i["source"], day(i["as_of"])])
    return Table("Inputs of the risk figures", [("Figure", "wide"), ("Input", "long"), ("Value", "wide"), ("Kind", "text"), ("Source", "long"), ("Data up to", "date")], rows)


def missing_table(report):
    rows = [[what, why] for what, why in report.missing.items()]
    lost = report.get("benchmarks").get("missing")
    if lost:
        rows.append([f"Benchmarks {and_list(lost)}", "Yahoo had no prices for them over the whole time"])
    if "why" in report.found and not report.get("why").get("effects"):
        rows.append(["Attribution", "It needs at least one finished trading day after the first trade"])
    left = {**(report.get("metrics").get("left_out") or {}), **(report.get("loss").get("left_out") or {})}
    rows += [[f"{s} in the risk figures", why] for s, why in left.items()]
    if report.get("economy").get("failed"):
        rows.append(["Some economy figures", f"No answer from {and_list(report.get('economy')['failed'])}, so older figures may be shown"])
    return Table("Left out", [("What", "wide"), ("Why", "long")], rows)
