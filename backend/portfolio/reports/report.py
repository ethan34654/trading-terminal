"""What a report about your portfolio, the market and the economy says, before report_excel.py turns it into a file.

Every number comes from the address that the page itself asks, so a report never shows a second version of a figure. A part
that can't be loaded is left out, and the report says why.
"""
import asyncio
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from urllib.parse import quote, urlencode

import pandas as pd
from fastapi import HTTPException

from backend.common import currencies
from backend.common import ranges
from backend.common.currencies import money
from backend.common.shared import written
from backend.economy import economy_countries
from backend.portfolio import portfolios

log = logging.getLogger("uvicorn.error")

WHOLE = "S&P 500"       # its row among the sectors
MOST_VALUED = 12        # stocks in the valuation table, largest first. Each one takes a few seconds
OUTLOOK_YEARS = 10
MOST_MOVERS = 15        # in each list of US stocks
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
    "days": ("/api/portfolio-time", {"size": "1d", "period": "all"}, "Your portfolio by day"),
    "hours": ("/api/portfolio-time", {"size": "1h", "period": "5d"}, "Your portfolio by hour"),
    "minutes": ("/api/portfolio-time", {"size": "1m", "period": "1d"}, "Your portfolio by minute"),
    "bonds": ("/api/bonds/mine", {}, "Yield and duration of your bonds"),
    "sell": ("/api/sell-ideas", {}, "Stocks to consider selling"),
    "journal": ("/api/journal", {}, "Investment theses"),
    "outcomes": ("/api/journal/results", {}, "Result of each buy"),
    "falls": ("/api/drawdown", {"of": "account"}, "Biggest drops"),
    "rolling": ("/api/drawdown", {"of": "account"}, "Rolling returns"),
    "same": ("/api/benchmarks", {}, "The same money in each benchmark, by day"),    # over the range of "days"
    "together": ("/api/correlation", {}, "Correlation"),
    "overlap": ("/api/xray/overlap", {}, "Overlap of your funds"),
    "moves": ("/api/xray/moves", {}, "Why your funds moved"),
    "abroad": ("/api/currency-market/exposure", {}, "Currency exposure"),
    "mixes": ("/api/optimize", {"body": {}}, "Suggested mixes"),
    "outlook": ("/api/montecarlo", {}, "Range of outcomes"),
    "upcoming": ("/api/upcoming", {}, "Earnings dates and dividends"),
    "targets": ("/api/targets", {}, "Your target mix"),
    "patterns": ("/api/journal/patterns", {}, "Trading patterns"),
    "actions": ("/api/corporate-actions", {}, "Splits, mergers and offers"),
    "tape": ("/api/tape", {}, "Market prices"),
    "market": ("/api/market", {}, "Market sectors"),
    "economy": ("/api/economy", {}, "Economy"),
    "world": ("/api/world", {}, "World indexes"),
    "prices": ("/api/economy/prices", {}, "Currencies and commodities"),
    "calendar": ("/api/economy/calendar", {}, "Economic announcements"),
    "countries": ("/api/economy/countries", {}, "The economy of other countries"),
    "news": ("/api/news", {}, "Headlines"),
}
# What the page can ask in another way, because of something you picked there. The benchmarks and limits you picked are saved in the app itself
PICKED = ("loss", "selling", "why", "mixes", "outlook", "actions", "market", "countries", "tax",
          "benchmarks", "falls", "rolling", "minutes", "hours", "days", "ranges")    # the time ranges of the graphs. ranges: of those that ask for all days, see GRAPHS
TAXED = {"tax": ("/api/tax", "Tax estimate"), "harvest": ("/api/harvest", "Losses that could lower your tax")}    # these need your answers
EFFECTS = {"sectors": "Sectors", "picks": "Stock picks", "cash": "Cash", "currency": "Currencies", "funds": "Funds", "other": "Shorts, options, bonds, currencies",
           "timing": "Time of your trades", "rest": "Small differences"}    # as outperformance.js writes them
METHODS = {"dcf": "DCF", "dividends": "Dividends", "residual": "Residual income", "comparable": "Similar companies"}
# The figures of economy.py, as (key, name). Each has a line for every country that publishes it, and the last two rates only one
RATES = [("policy", "Central bank rate"), ("2y", "2-year government bond"), ("10y", "10-year government bond"), ("slope", "10-year minus 2-year bond"), ("company", "Extra yield of solid US companies"), ("risky", "Extra yield of risky US companies")]
FIGURES = [("cpi", "Inflation, past year"), ("core", "Inflation without food and energy"), ("ppi", "Producer prices, past year"), ("unemployment", "Unemployment"), ("new_jobs", "New jobs in the month, thousands"),
           ("jobs", "Employment growth, past year"), ("gdp", "Economic growth, quarter at a yearly rate"), ("gdp_year", "Economic growth, past year")]
# The graphs of the Economy tab, and what each can show. Each has its own range
GRAPHS = {"policy": ("policy", "2y", "10y"), "inflation": ("cpi", "core", "ppi"), "jobs": ("unemployment", "jobs", "new_jobs"), "growth": ("gdp_year", "gdp"), "slope": ("slope",)}
HISTORY = [("policy", "central bank rate"), ("10y", "10-year bond"), ("2y", "2-year bond"), ("slope", "10-year minus 2-year"), ("cpi", "inflation"), ("core", "core inflation"), ("unemployment", "unemployment")]
PLACES = {"us": "US", "ca": "Canada"}    # as the Economy tab starts
MOST_PLACES = 4                          # that it can show
CASES = {"past": "If the past average continues", "ordinary": "If returns are ordinary"}    # as montecarlo.js writes them
SPANS = [("Day", "day"), ("Week", "week"), ("Month", "month"), ("3 months", "quarter"), ("This year", "ytd"), ("Year", "year")]


@dataclass
class Table:
    """columns: (heading, kind of value). A kind is one of FORMATS in report_excel.py. total: headings to add up below the rows"""
    title: str
    columns: list
    rows: list
    note: str = ""
    total: tuple = ()
    kinds: list = field(default_factory=list)    # of the second column, row by row, if they differ


@dataclass
class Report:
    name: str
    currency: str
    made: datetime
    account: dict
    found: dict                                    # name in ASKED -> its answer
    missing: dict = field(default_factory=dict)    # what is left out -> why
    valued: dict = field(default_factory=dict)     # symbol -> valuation.py's answer, or why there is none
    places: dict = field(default_factory=lambda: dict(PLACES))    # the countries of the economy sheets, by code
    picked: dict = field(default_factory=dict)     # name in PICKED -> the options that were picked on the page

    ranges: dict = field(default_factory=dict)     # {vix or a name in GRAPHS: a range of ranges.py}, if they were picked

    def get(self, name):
        return self.found.get(name) or {}

    def money(self, amount):
        return money(amount, self.currency)


# ------------------------------------------------------------------ loading
def finder(app):
    """A function that asks one of the page's addresses for its answer, about the open portfolio. It calls the app itself, without the network."""
    def ask(path, body=None, **options):
        """body: what to post, for the addresses that take their settings that way."""
        sent = b"" if body is None else json.dumps(body).encode()
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET" if body is None else "POST", "scheme": "http", "root_path": "", "client": None, "server": None,
                 "path": path, "raw_path": quote(path).encode(), "query_string": urlencode(options).encode(),
                 "headers": [(b"host", b"localhost"), (b"content-type", b"application/json"), (b"x-portfolio", str(portfolios.current().id).encode())]}
        status, got = 0, bytearray()

        async def receive():
            return {"type": "http.request", "body": sent, "more_body": False}

        async def send(message):
            nonlocal status
            status = message.get("status", status)
            got.extend(message.get("body", b""))

        try:
            asyncio.run(app(scope, receive, send))
        except Exception as e:    # it was answered with an error first
            log.error("Report: %s failed", path, exc_info=e)
        answer = json.loads(got) if got else {}
        if status != 200:
            raise HTTPException(status or 500, answer.get("detail") or "Something went wrong in the app. The terminal window has the details.")
        return answer
    return ask


def chosen_places(codes):
    """{code: name} of the countries that are on the Economy tab, such as "us,ca,jp"."""
    names = PLACES | {code: about[0] for code, about in economy_countries.COUNTRIES.items()}
    return {code: names[code] for code in list(dict.fromkeys(str(codes or "").split(",")))[:MOST_PLACES] if code in names} or dict(PLACES)


def collect(ask, picked=None):
    """Everything for a report about the open portfolio. Raises if even its holdings can't be loaded, or if it never had a trade.

    picked: {name in PICKED: the options with which the page asks for it now}, so that the report has what you see there. The page
    keeps these in your browser and sends them along. Something that isn't picked, or that isn't possible, is as the page starts.
    """
    picked = {name: options for name, options in (picked or {}).items() if name in PICKED and isinstance(options, dict)}
    account = ask("/api/portfolio")
    mine = portfolios.current()
    if not any(account.get(kind) for kind in ("trades", "other_trades", "bond_trades", "currency_trades")):
        raise HTTPException(400, "This portfolio has no trades yet, so there is nothing to report. Buy something first.")
    report = Report(mine.name, mine.currency, datetime.now(timezone.utc), account, {}, places=chosen_places(picked.pop("countries", {}).get("codes")), ranges=picked.pop("ranges", {}), picked=picked)
    if picked.get("days"):
        picked["same"] = picked["days"]

    def attempt(path, options, more):
        """more: what you picked. If the address refuses that, it is asked again without."""
        both = {**options, "body": options["body"] | more} if "body" in options else options | more
        try:
            return ask(path, **both), None
        except HTTPException as e:
            return attempt(path, options, {}) if more and e.status_code in (400, 404, 422) else (None, str(e.detail))

    held = [h["symbol"] for h in sorted(account["holdings"], key=lambda h: -h["value"])]
    asked = {name: (path, options) for name, (path, options, _) in ASKED.items()}
    asked["why"] = asked["why"][0], {"benchmark": "XIU" if mine.currency == "CAD" else "SPY"}    # as the page starts
    asked["outlook"] = asked["outlook"][0], {"body": {"target": round(max(account["total"], 1), 2), "years": OUTLOOK_YEARS, "monthly": 0}}
    if others := [code for code in report.places if code not in PLACES]:
        asked["countries"] = asked["countries"][0], {"codes": ",".join(others)}
    else:
        del asked["countries"]
    names = {name: called for name, (_, _, called) in ASKED.items()}
    if answers := picked.pop("tax", None):
        asked |= {name: (path, answers) for name, (path, _) in TAXED.items()}
        names |= {name: called for name, (_, called) in TAXED.items()}
    else:
        report.missing["Tax estimate"] = "Pick your country and answer the questions under Tax estimate in the Portfolio tab, and then make the report again"
    with ThreadPoolExecutor(5) as pool:    # each with its own copy of the context, which knows the open portfolio
        jobs = {name: pool.submit(copy_context().run, attempt, *what, picked.get(name, {})) for name, what in asked.items()}
    for name, job in jobs.items():
        answer, problem = job.result()
        if problem:
            report.missing[names[name]] = problem
        else:
            report.found[name] = answer
    # Later and fewer at once, because each one asks Yahoo about several companies
    with ThreadPoolExecutor(3) as pool:
        jobs = {symbol: pool.submit(copy_context().run, attempt, f"/api/valuation/{symbol}", {}, {}) for symbol in held[:MOST_VALUED]}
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
def span(report, name, before=""):
    """The time range that this answer covers, in words, or nothing if it covers all days since the first trade."""
    return ranges.past(report.get(name).get("range"), before)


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
    return text + span(report, "benchmarks", " over the ")


def highlights(report):
    """What stands out, as (heading, sentence). Only what the numbers say, without advice."""
    found = []
    account, total = report.account, report.account["total"]
    if lately := [(name, report.get("days")["compared"][key]) for key, name in (("day", "past day"), ("week", "past 7 days"), ("month", "past month")) if key in report.get("days").get("compared", {})]:
        parts = [f"{'up' if x['gain'] >= 0 else 'down'} {report.money(abs(x['gain']))} over the {name}" for name, x in lately]
        found.append(("Lately", f"The account is {and_list(parts)}."))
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
        found.append(("Risk", f"{top['symbol']} causes {percent(top['risk'], 0)} of the ups and downs with {percent(abs(top['money']), 0)} of {'the account' if report.get('by_holding').get('others') else 'the money in stocks'}."))
    worst = (report.get("risk").get("drop") or {}).get("worst")
    if worst:
        found.append(("Biggest drop", f"The account fell {percent(worst['part'])} from {said(worst['from']['time'])} to {said(worst['to']['time'])}."))
    if loss := report.get("loss"):
        found.append((f"A bad {loss['period']}", f"In 1 {loss['period']} out of {1 / (1 - loss['confidence']):.0f}, today's holdings would have lost {report.money(loss['var_money'])} or more, and {report.money(loss['shortfall_money'])} on average in those {loss['period']}s."))
    if ideas := report.get("sell").get("ideas"):
        found.append(("To look at", f"Simple rules point to selling {and_list([i['symbol'] if i['kind'] == 'all' else 'part of ' + i['symbol'] for i in ideas[:4]])}. The Sell ideas sheet says why."))
    return found


def market_notes(report):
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
        found.append(("Sectors", f"{a['name']} did best over the past month ({a['month']:+.1%}) and {b['name']} worst ({b['month']:+.1%})."))
    if len(world := [i for i in world_rows(report) if i.get("ytd") is not None]) > 1:
        a, b = max(world, key=lambda i: i["ytd"]), min(world, key=lambda i: i["ytd"])
        found.append(("World", f"Of {len(world)} indexes, {a['name']} is up the most this year ({a['ytd']:+.1%}) and {b['name']} did worst ({b['ytd']:+.1%})."))
    calm = report.get("market").get("volatility") or {}
    if calm.get("vix"):
        found.append(("Volatility", f"The VIX is at {calm['vix']:.1f}" + (f", {'higher' if calm['rank'] >= 0.5 else 'lower'} than on {percent(max(calm['rank'], 1 - calm['rank']), 0)} of the days of the past year." if calm.get("rank") is not None else ".")))
    return found


def economy_notes(report):
    """The economy in a few sentences, made from the figures. (heading, sentence)"""
    found = []
    for key, heading, text in (("policy", "Interest rates", "The central bank's rate is"), ("cpi", "Inflation", "Over a year, prices changed"), ("unemployment", "Jobs", "Unemployment is"), ("gdp_year", "Growth", "Over a year and after inflation, the economy changed")):
        dates = {}    # the countries that publish at another pace have figures for another month
        for code, place in report.places.items():
            if line := economy_line(report, code, key):
                figure = f"{line[-1][1]:.2f}%" if key == "policy" else f"{line[-1][1]:.1f}%" if key == "unemployment" else f"{line[-1][1]:+.1f}%"
                dates.setdefault("" if key == "policy" else f" ({period(report, code, key)})", []).append(f"{figure} in {'the ' if place in ('US', 'United Kingdom', 'European Union') else ''}{place}")
        if dates:
            found.append((heading, f"{text} {'; '.join(and_list(places) + when for when, places in dates.items())}."))
    if "us" in report.places and (slope := economy_line(report, "us", "slope")):
        at = slope[-1][1]
        found.insert(1, ("Bonds", f"US 10-year bonds pay {abs(at):.2f} percentage points {'more' if at >= 0 else 'less'} than 2-year ones."))
    if commodities := [c for c in report.get("prices").get("commodities", []) if c.get("month") is not None]:
        a, b = max(commodities, key=lambda c: c["month"]), min(commodities, key=lambda c: c["month"])
        found.append(("Commodities", f"{a['name']} moved up the most over the past month ({a['month']:+.1%}) and {b['name']} down the most ({b['month']:+.1%})." if a["month"] > 0 > b["month"] else f"Over the past month, {a['name']} did best ({a['month']:+.1%}) and {b['name']} worst ({b['month']:+.1%})."))
    if ahead := [e for e in report.get("calendar").get("events", []) if e["time"] > report.get("calendar")["now"]]:
        found.append(("Next", f"{ahead[0]['name'].split(',')[0]} ({PLACES[ahead[0]['country'].lower()]}) comes out on {said(ahead[0]['time'])}."))
    return found


def economy_line(report, country, key):
    """[[day, value]] of one figure, oldest first."""
    return economy_figure(report, country, key).get("points") or []


def economy_figure(report, country, key):
    return next((found for name in ("economy", "countries") if (found := report.get(name).get("series", {}).get(f"{country}_{key}"))), {})


def every(report, country, key):
    """How often a figure comes out. The same one can be monthly in one country and yearly in another."""
    return economy_figure(report, country, key).get("every") or ("quarter" if key.startswith("gdp") else "day" if key in dict(RATES) else "month")


def period(report, country, key):
    """What the latest value is about, such as Nov 2026, Q3 2026 or 2025."""
    last = economy_line(report, country, key)[-1][0]
    return {"day": said, "month": lambda d: f"{day(d):%b %Y}", "quarter": quarter, "year": lambda d: d[:4]}[every(report, country, key)](last)


def quarter(text):
    return f"Q{(int(text[5:7]) + 2) // 3} {text[:4]}"


def world_rows(report):
    return [{**i, "region": region["name"]} for region in report.get("world").get("regions", []) for i in region["indexes"]]


# ------------------------------------------------------------------ tables
def facts(report):
    """The account in single numbers: (name, value, kind)."""
    account, rows = report.account, report.get("benchmarks").get("rows", {})
    yours, (name, other) = rows.get("account") or {}, benchmark(report)
    found = [("Account value", account["total"], "money"), ("Total profit", account["return"], "gain"), ("Return" + span(report, "benchmarks", ", "), yours.get("return"), "change")]
    if other:
        found += [(f"{name} over the same days", other["return"], "change"), (f"Difference from {name}, percentage points", (yours["return"] - other["return"]) * 100, "gain")]
    found += [("Money you put in", account["start"] + sum(c["amount"] for c in account["cash_changes"]), "money"), ("Cash", account["cash"], "money"), ("Realized profit", account["realized"], "gain"),
              ("Dividends received", sum(d["amount"] for d in account["dividends"]), "money"), ("Stocks and funds held", len(account["holdings"]), "number")]
    paid = sum(p["amount"] for p in account.get("interest", ()))
    for name, value in (("Interest received from bonds", paid), ("Single bonds", account.get("bond_value", 0)), ("Other currencies", account.get("currency_value", 0)), ("Short positions and options", derivatives(account))):
        if abs(value) >= 0.005:
            found.append((name, value, "money"))
    return found


def derivatives(account):
    """What closing the short positions and options would bring in."""
    return account["others"] - account.get("bond_value", 0) - account.get("currency_value", 0)


def benchmark_table(report):
    found = report.get("benchmarks")
    about = found.get("about", {})
    rows = [["Your account" if n == "account" else n, "" if n == "account" else about.get(n, ""), r.get("worth"), r.get("earned"), r["return"], r["worst_drop"], r["volatility"], r["sharpe"], r["sortino"], r["beta"]]
            for n, r in found.get("rows", {}).items()]
    note = ""
    if rows:
        note = f"From {said(found['times'][0])} to {said(found['times'][-1])}, dividends included, in {currencies.NAMES[report.currency]}s."
        if found["days"] < found["min_days"]:
            note += f" Volatility and the ratios need {found['min_days']} trading days."
    return Table("Your account and its benchmarks", [("", "text"), ("What it is", "wide"), ("Same money there", "money"), ("Earned", "gain"), ("Return", "change"), ("Biggest drop", "change"), ("Volatility", "percent"), ("Sharpe", "ratio"), ("Sortino", "ratio"), ("Beta", "ratio")], rows, note)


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
    """The days behind the line charts: growth of 100, and how far below its highest value each day was."""
    found, falls = report.get("benchmarks"), report.get("falls")
    lines, below = found.get("lines", {}), {}
    for key, label in (("yours", "Your account, below its high"), ("market", "SPY, below its high")):
        if key in falls.get("below", {}):
            below[label] = dict(zip(falls["times"], falls["below"][key]))
    grown = [dict(zip(found.get("times", []), line)) for line in lines.values()]
    days = sorted({*found.get("times", []), *(t for line in below.values() for t in line)})    # the two graphs can have other ranges
    return Table("Growth of 100", [("Date", "date"), *(("Your account" if n == "account" else n, "ratio") for n in lines), *((label, "change") for label in below)],
                 [[day(t), *(line[t] * 100 if t in line else None for line in grown), *(line.get(t) for line in below.values())] for t in days])


def moment(t):
    """A time of /api/portfolio-time: a day as text, or New York's clock in seconds."""
    return day(t) if isinstance(t, str) else datetime.fromtimestamp(t, timezone.utc).replace(tzinfo=None)


def steps(found):
    """The change of each point from the one before it: [(gain, part of the account)]. The first one is from the start of the range."""
    points = found.get("points", [])
    return [(p["gain"] - b["gain"], p["growth"] / b["growth"] - 1 if b["growth"] else None) for b, p in zip([{"gain": 0, "growth": 1}, *points], points)]


def value_table(report, key):
    """key: days, hours or minutes. By day it also has the same money in each benchmark."""
    found, daily = report.get(key), key == "days"
    same = report.get("same") or report.get("benchmarks")
    others = {f"Same money in {n}": dict(zip(same.get("times", []), line)) for n, line in same.get("worth", {}).items() if n != "account"} if daily else {}
    unit = key[:-1]
    rows = [[moment(p["time"]), p["value"], p["gain"], p["growth"] - 1, gain, part, *(line.get(p["time"]) for line in others.values())] for p, (gain, part) in zip(found.get("points", []), steps(found))]
    return Table(f"Your portfolio by {unit}", [("Date", "date") if daily else ("New York time", "minute"), ("Value", "money"), ("Gain or loss", "gain"), ("Gain or loss, %", "points"), (f"Change from the {unit} before", "gain"), (f"Change from the {unit} before, %", "points"),
                                               *((name, "money") for name in others)], rows)


def compared_table(report):
    names = {"minute": "Past minute", "hour": "Past hour", "day": "Past day", "week": "Past 7 days", "month": "Past month", "year": "Past year", "all": "Since your first trade"}
    found = report.get("days")
    rows = [[name, x["value"], x["gain"], x["part"]] for key, name in names.items() if (x := found.get("compared", {}).get(key))]
    note = "Cash you added or withdrew is not a gain or a loss."
    if found.get("compared_at"):
        note += f" The past minute and hour are up to {moment(found['compared_at']):%b %d, %Y, %H:%M}, New York time."
    return Table("Up or down compared with before", [("Compared with", "text"), ("Worth then", "money"), ("Gain or loss", "gain"), ("Gain or loss, %", "points")], rows, note)


def graph_name(report, key):
    """What the graph of minutes, hours or days shows: the range that was picked for it on the page."""
    period = report.get(key).get("period") or {"minutes": "1d", "hours": "5d", "days": "all"}[key]
    words = "Latest trading day" if period == "1d" else f"Past {period[:-1]} trading days" if period.endswith("d") else ranges.past(period).capitalize() or "Since your first trade"
    return f"{words}, by {key[:-1]}"


def range_table(report):
    """What stands out in the graph of each length, as the page shows it below the graph."""
    rows = []
    for key in ("minutes", "hours", "days"):
        found = report.get(key)
        if points := found.get("points"):
            changes, top, drop = steps(found)[1 if key == "days" else 0:], 1, 0
            for p in points:
                top = max(top, p["growth"])
                drop = min(drop, p["growth"] / top - 1)
            gains = [gain for gain, _ in changes] or [0]
            values = [p["value"] for p in points]
            rows.append([graph_name(report, key), found["base"], values[-1], points[-1]["gain"], points[-1]["growth"] - 1, max(values), min(values), max(gains), min(gains), drop])
    return Table("Each graph in numbers", [("Graph", "wide"), ("At the start", "money"), ("Worth now", "money"), ("Gain or loss", "gain"), ("Gain or loss, %", "points"), ("Highest", "money"), ("Lowest", "money"), ("Best step", "gain"), ("Worst step", "gain"), ("Biggest drop", "points")], rows,
                 "A step is one minute, hour or day of the graph.")


def falls_table(report):
    rows = [[day(f["from"]), day(f["low"]), day(f["back"]), f["depth"], f["days_down"], f["days_up"], "Yes" if f["back"] else "Not yet"] for f in report.get("falls").get("falls", [])]
    return Table("Biggest drops of your account", [("High before", "date"), ("Lowest point", "date"), ("Back at the high", "date"), ("Drop", "change"), ("Trading days down", "number"), ("Trading days back up", "number"), ("Recovered", "text")], rows,
                 f"Measured{words}, with highs counted from its start." if (words := span(report, "falls", " over the ")) else "")


def rolling_table(report):
    rows = []
    for length in (report.get("rolling") or report.get("falls")).get("rolling", []):
        if stats := length.get("stats", {}).get("yours"):
            rows.append([length["name"], stats["latest"], stats["middle"], stats["best"], day(stats["best_day"]), stats["worst"], day(stats["worst_day"]), stats["positive"], length.get("beat")])
    return Table("Returns over every stretch of time", [("Length", "text"), ("Latest", "change"), ("Typical", "change"), ("Best", "change"), ("Best ended", "date"), ("Worst", "change"), ("Worst ended", "date"), ("Made money", "percent"), ("Beat SPY", "percent")], rows,
                 f"Every possible stretch of that length{span(report, 'rolling', ' in the ')}, one starting each day. The last two columns are parts of all stretches.")


def allocation_tables(report):
    inside, total = report.get("inside"), report.account["total"] or 1
    if not inside:
        return []
    cash = report.account["cash"] + derivatives(report.account)
    more = [(name, value) for name, value in (("Your single bonds", report.account.get("bond_value", 0)), ("Your money in other currencies", report.account.get("currency_value", 0))) if value]
    tables = []
    for title, key, note in (("By sector", "sectors", "Counts the sectors inside your funds."), ("By company, inside funds too", "companies", "From the lists that funds publish. A company counts once, however many funds hold it."),
                             ("By country", "countries", "Where each company is based, inside your funds too.")):
        rows = [[r["name"], r.get("title") or "", r["value"], r["value"] / total, ", ".join(r["from"])] for r in inside[key][:MOST_COMPANIES]]
        rest = sum(r["value"] for r in inside[key][MOST_COMPANIES:]) + (inside["smaller"]["value"] if key == "companies" else 0)
        rows += [["Smaller companies" if key == "companies" else "Others", "", rest, rest / total, ""]] if rest > 0.005 else []
        if key == "companies":
            rows += [[r["name"], "", r["value"], r["value"] / total, ", ".join(r["from"])] for r in inside["not_companies"]]
        rows += [[name, "", value, value / total, ""] for name, value in more]
        rows.append(["Cash", "", cash, cash / total, ""])
        columns = [(key[:-3].capitalize() + "y" if key != "sectors" else "Sector", "text"), ("Name", "wide"), ("Value", "money"), ("Part of account", "percent"), ("Held through", "wide")]
        if key != "companies":
            rows, columns = [[r[0], *r[2:]] for r in rows], [columns[0], *columns[2:]]
        tables.append(Table(title, columns, rows, note, ("Value", "Part of account")))
    return tables


def target_table(report):
    """Your own target mix next to what you have. Empty if no targets are set."""
    total, targets = report.account["total"] or 1, report.get("targets")
    parts = {h["symbol"]: h["value"] / total for h in report.account["holdings"]}
    rows = [[s, parts.get(s, 0), targets.get(s, 0) / 100, (parts.get(s, 0) - targets.get(s, 0) / 100), (targets.get(s, 0) / 100 - parts.get(s, 0)) * total] for s in dict.fromkeys([*targets, *parts])] if targets else []
    return Table("Your target mix", [("Stock", "text"), ("Now", "percent"), ("Target", "percent"), ("Above or below", "change"), ("To buy or sell", "gain")], rows, "The targets you saved under Rebalance. A stock without a target counts as 0%.")


def currency_table(report):
    rows = [[r["name"], r["value"], r["part"], r.get("month"), r.get("year"), r.get("gain")] for r in report.get("abroad").get("rows", [])]
    return Table("By currency", [("Currency", "text"), ("Value", "money"), ("Part of account", "percent"), ("Moved in a month", "change"), ("Moved in a year", "change"), ("Made or cost you", "gain")], rows if len(rows) > 1 else [],
                 f"The currencies your stocks trade in, against the {currencies.NAMES[report.currency]}.", ("Value", "Part of account"))


def cash_table(report):
    """All cash by currency, the main one first. Empty if there is only that one."""
    account = report.account
    held = sorted(account.get("currencies", []), key=lambda c: -c["value"])
    every = account["cash"] + account.get("currency_value", 0)
    name = currencies.NAMES[report.currency]
    part = lambda value: value / every if every > 0 else None
    rows = [[f"{name[0].upper()}{name[1:]}, main cash", account["cash"], None, None, account["cash"], None, part(account["cash"])], *([c["name"], c["amount"], c["avg"], c["rate"], c["value"], c["pnl"], part(c["value"])] for c in held)] if held else []
    return Table("Your cash by currency", [("Currency", "wide"), ("Amount", "money"), (f"You paid, {report.currency}", "rate"), (f"Rate now, {report.currency}", "rate"), ("Worth", "money"), ("Profit or loss", "gain"), ("Part of your cash", "percent")], rows,
                 "The amount is in its own currency, and what it is worth in the portfolio's.", ("Worth", "Profit or loss", "Part of your cash"))


def bond_table(report):
    known = {b["id"]: b for b in report.get("bonds").get("bonds", [])}
    rows = [[b["name"], b["currency"], b["face"], b["local_avg"], b["price"] + b["accrued"], b["accrued"], b["value"], b["pnl"], b["rate_pnl"], b["interest"], day(b["next"]), b["next_amount"], day(b["maturity"]),
             None if (y := known.get(b["id"], {}).get("yield")) is None else y / 100, known.get(b["id"], {}).get("duration")] for b in report.account.get("bonds", [])]
    return Table("Your single bonds", [("Bond", "wide"), ("Currency", "text"), ("Face value", "money"), ("You paid per 100", "price"), ("Worth per 100", "price"), ("Of it interest", "price"), ("Value", "money"), ("Profit or loss", "gain"), ("Of it exchange rate", "gain"), ("Interest so far", "money"),
                                       ("Next interest", "date"), ("Its amount", "money"), ("Paid back", "date"), ("Yield", "yield"), ("Duration, years", "ratio")], rows,
                 "Face value is in the bond's own currency. A bond with a duration of 5 loses about 5% when yields rise by 1 point.", ("Value", "Profit or loss", "Of it exchange rate", "Interest so far"))


def bond_fund_table(report):
    """Bond funds in the portfolio, and bonds that you only listed. They count in the scenarios too."""
    found = report.get("bonds")
    part = lambda x: None if x is None else x / 100
    rows = [[f["symbol"], "Fund you hold", f["value"], part(f.get("yield")), f.get("duration"), None] for f in found.get("funds", [])]
    rows += [[b["name"], "Listed by you", b["value"], part(b["yield"]), b["duration"], day(b["maturity"])] for b in found.get("bonds", []) if not b["bought"]]
    return Table("Bond funds and bonds you listed", [("Name", "wide"), ("Kind", "text"), ("Worth", "money"), ("Yield", "yield"), ("Duration, years", "ratio"), ("Matures", "date")], rows, "Bonds you listed are ones you have elsewhere. They don't count in the account.")


def bond_move_table(report):
    every = report.get("bonds").get("all") or {}
    rows = [[f"{m['points']:+g} points" if m["points"] else "No change", m["part"], m["part"] * every["value"]] for m in every.get("moves", [])]
    return Table("If all yields move", [("Yields move by", "text"), ("Change in value", "change"), ("Change in money", "gain")], rows, "Estimated from duration and convexity, right after the move.")


def bond_scenario_table(report):
    every = report.get("bonds").get("all") or {}
    return Table("What could happen to your bonds", [("Scenario", "wide"), ("Change", "gain"), ("Part of your bonds", "change")], [[s["name"], s["change"], s["change"] / every["value"] if every["value"] else None] for s in every.get("scenarios", [])])


def payment_table(report):
    return Table("What your bonds pay each year", [("Year", "text"), ("Coupons", "money"), ("Face value back", "money")], [[str(y["year"]), y["coupons"], y["face"]] for y in report.get("bonds").get("payments", [])], "If every bond is paid on time.", ("Coupons", "Face value back"))


def sell_table(report):
    found = report.get("sell")
    rows = [[i["symbol"], "All" if i["kind"] == "all" else "Part", i["shares"], i["owned"], i["proceeds"], i["gain"], i["weight"], i["weight_after"], ". ".join(i["why"]), ". ".join(i["against"])] for i in found.get("ideas", [])]
    rules = found.get("rules", {})
    return Table("Stocks to consider selling", [("Stock", "text"), ("Sell", "text"), ("Shares", "number"), ("You own", "number"), ("Brings in", "money"), ("Profit or loss", "gain"), ("Part of account", "percent"), ("Part after", "percent"), ("Why sell", "long"), ("Why you might keep it", "long")], rows,
                 f"A stock is listed when its price is below its 200-day average and it scores below {rules['max_score']} of 100, or when it is more than {rules['trim_above']:.0%} of the account. Ideas to test, not advice." if rows else "", ("Brings in", "Profit or loss"))


def keep_table(report):
    found = report.get("sell")
    rows = [[k["symbol"], k["name"], k["value"], k["weight"], k["reason"]] for k in found.get("keep", [])]
    return Table("Stocks the rules would keep", [("Stock", "text"), ("Company", "wide"), ("Value", "money"), ("Part of account", "percent"), ("Why", "long")], rows,
                 "" if found.get("ideas") else "The rules found no reason to sell any of your stocks.")


def score_table(report):
    """The score of each stock you own that has one, lowest first."""
    found = [*report.get("sell").get("ideas", []), *report.get("sell").get("keep", [])]
    return Table("Score of each stock", [("Stock", "text"), ("Score", "number")], sorted(([r["symbol"], r["score"]] for r in found if r["score"] is not None), key=lambda row: row[1]),
                 "Out of 100, from profit, debt, price and trend. Buying ideas need 60, and only a falling stock below 40 is one to sell.")


def tax_tables(report):
    """The tax by year, your sales, the losses you could take, and what the estimate leaves out."""
    tax, harvest = report.get("tax"), report.get("harvest")
    if not tax:
        return []
    unit = currencies.NAMES.get(tax["currency"], tax["currency"])
    rows = [[y["label"], y["gains"], y["losses"], y["taxable"], y["dividends"], y["interest"], y["gains_tax"], y["dividend_tax"], y["income_tax"], y["tax"]] for y in tax["years"]]
    years = Table("Estimated tax by year", [("Tax year", "text"), ("Gains", "money"), ("Losses", "money"), ("Taxable gains", "money"), ("Dividends", "money"), ("Interest", "money"), ("Tax on gains", "money"), ("Tax on dividends", "money"), ("Tax on other income", "money"), ("Total tax", "money")], rows,
                  f"In {unit}s, with the answers you gave under Tax estimate. An estimate, not tax advice.")
    after = harvest.get("after", {})
    losses = Table("Losses you could take this year", [("Stock", "text"), ("Shares", "number"), ("Would bring in", "money"), ("Cost", "money"), ("Loss", "gain"), ("Of it not allowed", "money"), ("Don't buy back until", "date")],
                   [[s["symbol"], s["qty"], s["proceeds"], s["cost"], -s["loss"], s["denied"], day(s["watch_until"])] for s in harvest.get("stocks", [])],
                   f"Selling all of these would change this year's tax by {-harvest['saved']:+,.2f}, to {after['tax']:,.2f}." if after else "", ("Would bring in", "Cost", "Loss"))
    sales = Table("Sales in the estimate", [("Date", "date"), ("What", "wide"), ("Amount", "number"), ("Sold for", "money"), ("Cost", "money"), ("Gain or loss", "gain"), ("Of it not allowed", "money"), ("Tax year", "text")],
                  [[day(s["date"]), s["symbol"], s["qty"], s["proceeds"], s["cost"], s["gain"], s["denied"], str(s["year"])] for s in tax["sales"]])
    return [years, losses, sales, Table("Good to know about this estimate", [("Note", "text")], [[note] for note in tax["notes"]])]


def fund_table(report):
    inside = report.get("inside")
    rows = [[f["symbol"], f["name"], f["value"], f["fee"], f["cost"], f["known"], ", ".join(sorted({x["source"] for x in f["lists"]})), day(min((x["date"] for x in f["lists"] if x["date"]), default=None))] for f in inside.get("fund_rows", [])]
    return Table("Your funds and what they cost", [("Fund", "text"), ("Name", "wide"), ("Value", "money"), ("Yearly fee", "yield"), ("Fee in money", "money"), ("Contents known", "percent"), ("List from", "text"), ("List of", "date")], rows,
                 "Funds take their fee out of their price, so it never shows as a payment.", ("Value", "Fee in money"))


def overlap_table(report):
    rows = [[p["a"], p["b"], p["low"], p["high"]] for p in report.get("overlap").get("pairs", [])]
    return Table("How much your funds overlap", [("Fund", "text"), ("And", "text"), ("At least", "percent"), ("At most", "percent")], rows, "The part of the money that both funds put into the same companies. The two differ when a list isn't complete.")


def hidden_table(report):
    total = report.account["total"] or 1
    rows = [[c["name"], c.get("title") or "", c["direct"], c["value"] - c["direct"], c["value"], c["value"] / total, ", ".join(c["from"])] for c in report.get("inside").get("hidden", [])]
    return Table("Companies you own twice", [("Company", "text"), ("Name", "wide"), ("Own shares", "money"), ("Through funds", "money"), ("Together", "money"), ("Part of account", "percent"), ("Held through", "text")], rows, "You hold their stock, and your funds hold it too.")


def fund_move_table(report):
    found = report.get("moves")
    names = lambda rows: ", ".join(f"{r['symbol']} {report.money(r['gain'])}" for r in rows)
    rows = [[f["symbol"], f["return"], f["gain"], names(f["helped"]), names(f["hurt"])] for f in (found.get("moves") or {}).get("funds", [])]
    return Table("Why your funds moved", [("Fund", "text"), ("Return", "change"), ("Gain or loss", "gain"), ("Helped most", "wide"), ("Hurt most", "wide")], rows, f"From {said(found['from'])} to {said(found['to'])}." if rows else "", ("Gain or loss",))


def fund_company_table(report):
    """The companies inside the funds that moved your money the most, either way."""
    found = (report.get("moves").get("moves") or {}).get("companies", [])
    most = sorted(sorted(found, key=lambda c: -abs(c["gain"]))[:12], key=lambda c: -c["gain"])
    return Table("Companies that moved your funds", [("Company", "text"), ("Name", "wide"), ("Sector", "text"), ("Return", "change"), ("Gain or loss", "gain")], [[c["symbol"], c["name"], c["sector"], c["return"], c["gain"]] for c in most],
                 "The 12 largest effects over the same time, from the money that your funds put into each company.")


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
    found, metrics = report.get("by_holding"), {m["symbol"]: m for m in [*report.get("metrics").get("stocks", []), *report.get("metrics").get("positions", [])]}
    rows = [[r["symbol"], r["money"], r["risk"], r["risk"] - r["money"], r["volatility"], *(metrics.get(r["symbol"], {}).get(k) for k in ("beta", "sharpe", "sortino"))] for r in found.get("stocks", [])]
    return Table("Risk by holding", [("Holding", "wide"), ("Part of the money", "percent"), ("Part of the risk", "percent"), ("Risk minus money", "tilt"), ("Volatility", "percent"), ("Beta", "ratio"), ("Sharpe", "ratio"), ("Sortino", "ratio")], rows,
                 f"Today's holdings on prices from {said(found['from'])} to {said(found['to'])}. The parts are of {'the account, and below zero for what gains when prices fall' if found.get('others') else 'the money in stocks'}." if rows else "")


def stress_table(report):
    rows = [[c["name"], day(c["from"]), day(c["to"]), c["market"], c["account"], c["amount"], c["estimated"]] for c in report.get("stress").get("crashes", [])]
    return Table("Past crashes on today's holdings", [("Crash", "wide"), ("From", "date"), ("To", "date"), ("S&P 500", "change"), ("Your account", "change"), ("Your account, money", "gain"), ("Part estimated", "percent")], rows,
                 "What today's holdings would have done. Stocks that didn't trade yet are estimated from their beta.")


def factor_table(report):
    found = report.get("factors")
    rows = [[f["name"], f["value"], f["low"], f["high"], "Yes" if f["clear"] else "Could be zero"] for f in found.get("mix", {}).get("factors", [])]
    return Table("Factor exposure", [("Factor", "text"), ("Exposure", "ratio"), ("Low", "ratio"), ("High", "ratio"), ("Clear", "text")], rows,
                 f"From {said(found['from'])} to {said(found['to'])}. A market exposure of 1 moves as much as the market. Low and high are the likely range." if rows else "")


def loss_table(report):
    found = report.get("loss")
    rows = [[m["name"], m["var"], m["var_money"], m["shortfall"], m["shortfall_money"]] for m in found.get("methods", [])]
    return Table(f"A bad {found.get('period', 'day')}, worked out in different ways", [("Way of working it out", "wide"), ("Value at risk", "percent"), ("In money", "money"), ("Expected shortfall", "percent"), ("Shortfall in money", "money")], rows,
                 f"In 1 {found['period']} out of {1 / (1 - found['confidence']):.0f} the loss should be at least the value at risk. The shortfall is the average loss in those {found['period']}s." if rows else "")


def sector_risk_table(report):
    rows = [[s["name"], s["money"], s["risk"], s["risk"] - s["money"], ", ".join(s["symbols"])] for s in report.get("by_holding").get("sectors", [])]
    return Table("Risk by sector", [("Sector", "wide"), ("Part of the money", "percent"), ("Part of the risk", "percent"), ("Risk minus money", "tilt"), ("Stocks", "text")], rows)


def worst_day_table(report):
    rows = [[day(w["to"]), w["change"], w["change"] * report.account["total"], w["market"], w["most"], w["most_change"]] for w in report.get("loss").get("worst", [])]
    return Table("Worst days for today's holdings", [("Day", "date"), ("Your account", "change"), ("In today's money", "gain"), ("S&P 500", "change"), ("Hurt most", "text"), ("Its part of the loss", "change")], rows)


def sensitivity_table(report):
    rows = [[e["what"], e["effect"], e["low"], e["high"], "Yes" if e["clear"] else "Could be zero"] for e in report.get("factors").get("economy", [])]
    return Table("What the economy could do to your stocks", [("If this happens", "wide"), ("Your stocks", "change"), ("Low", "change"), ("High", "change"), ("Clear", "text")], rows,
                 "How your holdings moved in past weeks when this happened, after taking out the market's own move.")


def selling_table(report):
    size = next(iter(report.get("selling").get("sizes", [])), {})
    spent = lambda days: "Minutes" if days < 0.01 else f"{days:.1f} days" if days >= 1 else f"{days * 6.5:.1f} hours"
    rows = [[s["symbol"], s["value"], s["grade"], s["part_of_day"], spent(s["markets"]["ordinary"]["days"]), spent(s["markets"]["crisis"]["days"]), s["markets"]["ordinary"]["money"], s["markets"]["crisis"]["money"]] for s in size.get("stocks", [])]
    return Table("How easy each holding is to sell", [("Stock", "text"), ("Value", "money"), ("How easy", "text"), ("Part of a day's trading", "yield"), ("Time to sell", "right"), ("In a crisis", "right"), ("Cost", "money"), ("Cost in a crisis", "money")], rows)


def correlation_table(report):
    found = report.get("together")
    names = found.get("symbols", [])
    note = f"From {said(found['from'])} to {said(found['to'])}. 1 means that two stocks always moved together, and 0 that they had nothing to do with each other." if len(names) > 1 else ""
    return Table("How your holdings move together", [("", "text"), *((n, "ratio") for n in names)], [[n, *row] for n, row in zip(names, found.get("matrix", []))] if len(names) > 1 else [], note)


def alone_table(report):
    found = report.get("together")
    rows = sorted(([n, v] for n, v in zip(found.get("symbols", []), found.get("with_others") or []) if v is not None), key=lambda row: row[1])
    return Table("Average correlation with your other holdings", [("Stock", "text"), ("Correlation", "ratio")], rows if len(rows) > 1 else [], "The lower it is, the more the stock spreads your risk.")


def pair_table(report):
    rows = [[f"{p['a']} and {p['b']}", p["value"]] for p in report.get("together").get("closest", [])]
    return Table("Pairs that move together the most", [("Pair", "text"), ("Correlation", "ratio")], rows)


def mixes(report):
    """(name, the mix, its parts by stock) of today's mix and each suggested one that could be worked out."""
    found = report.get("mixes")
    if not found.get("stocks"):
        return []
    return [("Your mix now", found["current"], [s["current"] for s in found["stocks"]]), *((m["name"], m, m["weights"]) for m in found["mixes"] if m.get("weights"))]


def mix_table(report):
    rows = [[name, m["volatility"], m["beta"], m["worst_drop"], m["made"], m["diversification"], m["stocks"], m.get("aim", "")] for name, m, _ in mixes(report)]
    found = report.get("mixes")
    return Table("Your mix next to five others", [("Mix", "wide"), ("Volatility", "percent"), ("Beta", "ratio"), ("Biggest drop", "change"), ("Return", "change"), ("Diversification ratio", "ratio"), ("Stocks", "number"), ("Aim", "long")], rows,
                 f"What each split of the same stocks would have done from {said(found['from'])} to {said(found['to'])}. They were picked with this past, so the future will be less kind." if rows else "")


def weight_table(report):
    found = mixes(report)
    rows = [[s["symbol"], *(weights[i] for _, _, weights in found)] for i, s in enumerate(report.get("mixes").get("stocks", []))]
    return Table("Part of each stock", [("Stock", "wide"), *((name, "percent") for name, _, _ in found)], rows, f"Of the money in stocks, with at most {report.get('mixes')['limit']:.0%} in one stock." if rows and report.get("mixes").get("limit") else "")


def mix_sector_table(report):
    found = mixes(report)
    names = sorted({n for _, m, _ in found for n in m.get("sectors", {})}, key=lambda n: -found[0][1].get("sectors", {}).get(n, 0))
    return Table("Part of each sector", [("Sector", "wide"), *((name, "percent") for name, _, _ in found)], [[n, *(m.get("sectors", {}).get(n, 0) for _, m, _ in found)] for n in names], "Counts the sectors inside your funds.")


def outlook_tables(report):
    """What the account could be worth each year, in each case: the middle of all runs and the range around it."""
    found, tables = report.get("outlook"), []
    for key, name in CASES.items():
        if case := found.get("cases", {}).get(key):
            rows = [[f"{year} year{'' if year == 1 else 's'}" if year else "Now", *(case["bands"][k][year * 12] for k in ("5", "25", "50", "75", "95"))] for year in range(found["years"] + 1)]
            tables.append(Table(name, [("After", "text"), ("Poor, 1 in 20 is lower", "money"), ("Below average", "money"), ("Middle", "money"), ("Above average", "money"), ("Great, 1 in 20 is higher", "money")], rows,
                                f"{'Your holdings keep the average return they had' if key == 'past' else 'Stocks earn what investors usually ask for above safe bonds'}: {case['average']:.1%} a year."))
    return tables


def chance_table(report):
    found, target = report.get("outlook"), report.picked.get("outlook", {}).get("target")
    rows = [[name, c["average"], c["lose"], *([c["reach"]] if target else []), c["end"]["5"], c["end"]["50"], c["end"]["95"], -c["drop"]["typical"], -c["drop"]["bad"]] for key, name in CASES.items() if (c := found.get("cases", {}).get(key))]
    if not rows:
        return Table("", [], [])
    adding = f"adding {report.money(found['monthly'])} each month" if found["monthly"] else "without adding or taking out money"
    return Table(f"After {found['years']} year{'' if found['years'] == 1 else 's'}", [("Case", "wide"), ("Average return a year", "percent"), ("Chance of a loss", "percent"), *([(f"Chance of {report.money(found['target'])}", "percent")] if target else []),
                 ("Poor", "money"), ("Middle", "money"), ("Great", "money"), ("Typical biggest drop", "change"), ("Bad biggest drop", "change")], rows,
                 f"From {found['runs']:,} made-up futures of today's holdings, {adding}. A range of what is possible, not a forecast.")


def income_table(report):
    found = report.get("upcoming").get("dividends") or {}
    rows = [[s["symbol"], s["value"], s["income"], s["income"] / s["value"] if s["value"] else None, f"{s['a_year']} times a year" if s.get("a_year") else "", day(s["payments"][0]["date"]) if s.get("payments") else None,
             s["payments"][0]["amount"] * s["qty"] * (s.get("rate") or 1) if s.get("payments") else None] for s in found.get("stocks", []) if s.get("income")]
    return Table("Dividends of the next 12 months", [("Stock", "text"), ("Value", "money"), ("Expected dividends", "money"), ("Yield", "yield"), ("Paid", "text"), ("Next date to own it", "date"), ("Next payment", "money")], sorted(rows, key=lambda row: -row[2]),
                 "A forecast from the latest payments. You must own the stock before the date to get the payment.", ("Value", "Expected dividends"))


def income_month_table(report):
    months = {}
    for s in (report.get("upcoming").get("dividends") or {}).get("stocks", []):
        for p in s.get("payments", []):
            months.setdefault(p["date"][:7], {}).setdefault(s["symbol"], []).append(p["amount"] * s["qty"] * (s.get("rate") or 1))
    rows = [[f"{day(m + '-01'):%b %Y}", sum(map(sum, paid.values())), ", ".join(sorted(paid))] for m, paid in sorted(months.items())]
    return Table("Expected dividends by month", [("Month", "text"), ("Dividends", "money"), ("From", "text")], rows, "", ("Dividends",))


def earnings_table(report):
    rows = [[e["symbol"], day(e["from"]), day(e["to"]), "Yes" if e["confirmed"] else "Expected", e["eps"], e["currency"]] for e in (report.get("upcoming").get("earnings") or {}).get("reports", []) if e["held"]]
    return Table("Next earnings reports", [("Stock", "text"), ("From", "date"), ("To", "date"), ("Confirmed", "text"), ("Expected profit per share", "value"), ("Currency", "text")], rows)


def action_table(report):
    """Splits, mergers and new shares of the past two years. Buybacks happen every quarter, so they get one row for each company."""
    rows, start = [], f"{report.made.year - 2}{report.made.date().isoformat()[4:]}"
    for s in report.get("actions").get("stocks", []):
        rows += [[s["symbol"], day(a["date"]), a["kind"].capitalize(), a["title"]] for a in s["actions"] if a["kind"] != "buyback" and a["date"] >= start]
        if abs((shares := s.get("shares") or {}).get("change") or 0) >= 0.0005:
            rows.append([s["symbol"], day(shares["as_of"]), "Share count", f"{abs(shares['change']):.1%} {'more' if shares['change'] > 0 else 'fewer'} shares than in {day(shares['since']):%B %Y}"])
    return Table("What the companies did", [("Stock", "text"), ("Date", "date"), ("Kind", "text"), ("What happened", "text")], sorted(rows, key=lambda row: row[1], reverse=True)[:25],
                 "Splits, mergers and new shares of the past two years. Fewer shares means that each of yours is a larger part of the company.")


def habit_table(report):
    """Patterns in your own trades, worded as journal_patterns.js does."""
    says, rows = {"early": "Too early to say", "none": "No clear pattern", "maybe": "Could be luck"}, []
    for h in report.get("patterns").get("habits", []):
        clear = ("Clear habit" if h["costly"] else "Good habit") if h["unit"] == "share" else "Costs you" if h["costly"] else "In your favor"
        seen = "; ".join(f"{s['name'] or 'Others'}: {s['average']:{'.0%' if h['unit'] == 'share' else '+.1%'}} of {s['count']}" if h["unit"] == "share" else f"{s['name'] or 'Others'}: {s['average']:+.1%} ({s['count']})" for s in h["sides"] if s["average"] is not None)
        rows.append([h["title"], says.get(h["verdict"], clear), h["text"] or seen])
    return Table("Habits", [("Habit", "wide"), ("What it says", "text"), ("Seen so far", "text")], rows, "A habit needs enough trades in several stocks before it means something.")


def sale_facts(report):
    """(name, value, kind) of the finished trades."""
    f = report.get("patterns").get("facts") or {}
    if not f.get("sales"):
        return []
    found = [("Sales", f["sales"], "number"), ("Sales with a profit", f["win_rate"], "percent"), ("Average profit", f["average_win"], "gain"), ("Average loss", -f["average_loss"] if f["average_loss"] is not None else None, "gain"),
             ("Won for each 1 lost", f["profit_factor"], "ratio"), ("Days held, with a profit", f["days_won"], "number"), ("Days held, with a loss", f["days_lost"], "number")]
    return [x for x in found if x[1] is not None]


def reason_table(report):
    group = next((g for g in report.get("patterns").get("groups", []) if g["key"] == "reason"), {"rows": []})
    rows = [[q["name"], q["buys"], q["made_money"], q["cost"], q["profit"], q["profit"] / q["cost"] if q["cost"] else None] for q in group["rows"]]
    return Table("How each reason to buy worked out", [("Reason", "wide"), ("Buys", "number"), ("Made money", "number"), ("Bought for", "money"), ("Profit", "gain"), ("Return", "change")], sorted(rows, key=lambda row: -(row[5] or 0)))


def effect_table(report):
    found = report.get("why")
    rows = [[EFFECTS[k], v] for k, v in found.get("effects", {}).items() if k in EFFECTS and abs(v) > 1e-7]
    return Table(f"Why your return differs from the {found.get('name', 'index')}", [("Effect", "text"), ("Difference it made", "change")], rows,
                 f"From {said(found['from'])} to {said(found['to'])}: you {found['yours']:+.2%}, the index {found['index']:+.2%}. Days that have finished only." if rows else "", ("Difference it made",))


def sector_effect_table(report):
    rows = [[s["name"], s["weight"], s["index_weight"], s["return"], s["index_return"], s["from_sector"], s["from_picks"]] for s in report.get("why").get("sectors", [])]
    return Table("By sector", [("Sector", "wide"), ("You had", "percent"), ("Index had", "percent"), ("Your return", "change"), ("Index return", "change"), ("From the sector's size", "change"), ("From your stocks", "change")], rows,
                 "Average parts over the whole time. The last two columns are parts of the difference above.")


def profit_table(report):
    rows = [[s["symbol"], s["bought"], s["sold"], s["value"], s["dividends"], s["profit"], "Yes" if s["held"] else "No"] for s in report.get("profit").get("stocks", [])]
    return Table("Profit by stock", [("Stock", "wide"), ("Bought for", "money"), ("Sold for", "money"), ("Worth now", "money"), ("Dividends", "money"), ("Profit", "gain"), ("Still held", "text")], rows, "Sold, plus worth now, plus dividends, minus bought.", ("Profit",))


def thesis_table(report):
    """The reasons and notes of every buy of a stock you still hold, newest first, and how that buy did."""
    held, outcomes = {h["symbol"] for h in report.account["holdings"]}, report.get("outcomes")
    rows = []
    for t in report.get("journal").get("trades", []):
        if t["side"] == "buy" and t["symbol"] in held and (t["reason"] or t["note"]):
            result = outcomes.get(str(t["id"])) or {}
            profit = result.get("profit")
            rows.append([t["symbol"], day(t["ts"]), profit, profit / result["cost"] if profit is not None and result["cost"] else None, t["reason"], t["note"]])
    return Table("Why you own what you own", [("Stock", "text"), ("Bought", "date"), ("Profit of this buy", "gain"), ("Return", "change"), ("Reason", "wide"), ("Your thesis", "long")], rows,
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
    rows = [[s["name"], s["fund"], *(s.get(k) for _, k in SPANS)] for s in sorted(report.get("market").get("sectors") or [], key=lambda s: -(s.get("month") or -9))]
    return Table("US sectors", [("Sector", "wide"), ("Fund", "text"), *((n, "change") for n, _ in SPANS)], rows, "Returns of the sector funds, best month first.")


def breadth_facts(report):
    """(name, value, kind) of all US stocks that the Market tab follows, and of the market's nerves."""
    stocks, calm = report.get("market").get("stocks") or {}, report.get("market").get("volatility") or {}
    return [f for f in [("Large and mid-size US stocks", stocks.get("count"), "number"), ("Rose on the day", stocks.get("rising"), "number"), ("Fell on the day", stocks.get("falling"), "number"),
                        ("Above their 50-day average", stocks.get("over_50"), "percent"), ("Above their 200-day average", stocks.get("over_200"), "percent"),
                        ("At their highest price in a year", stocks.get("highs_count"), "number"), ("At their lowest price in a year", stocks.get("lows_count"), "number"),
                        ("VIX, expected volatility of the S&P 500", calm.get("vix"), "ratio"), ("The same for 3 months", calm.get("vix_3m"), "ratio"), ("The same for the Nasdaq 100", calm.get("nasdaq"), "ratio"),
                        ("What the S&P 500 really did, past month", calm.get("actual"), "ratio")] if f[1] is not None]


def breadth_table(report):
    rows = [[name, n["rising"], n["falling"], n["flat"], n["rising"] / max(sum(n.values()), 1)] for name, n in ((report.get("market").get("stocks") or {}).get("sectors") or {}).items()]
    return Table("Stocks that rose and fell, by sector", [("Sector", "wide"), ("Rose", "number"), ("Fell", "number"), ("Unchanged", "number"), ("Part that rose", "percent")], sorted(rows, key=lambda row: -row[4]), "Large and mid-size US stocks on the latest trading day.")


def rotation_table(report):
    """Where each sector stands against the S&P 500 now and a month ago, as on the Market tab."""
    says = {"leading": "Leading", "weakening": "Weakening", "improving": "Improving", "lagging": "Lagging"}
    order = list(says)
    rows = [[r["name"], says[r["trail"][-1]["group"]], r["trail"][-1]["ahead"], r["trail"][-1]["lately"], says[r["trail"][0]["group"]], day(r["trail"][0]["date"])] for r in (report.get("market").get("rotation") or {}).get("quarter", []) if r["trail"]]
    return Table("Which sectors gain on the market", [("Sector", "wide"), ("Now", "text"), ("Ahead of the S&P 500", "change"), ("Lately", "change"), ("Before", "text"), ("On", "date")], sorted(rows, key=lambda row: (order.index(row[1].lower()), -row[2])),
                 "Over 3 months. Leading: ahead and still gaining. Weakening: ahead but losing ground. Improving: behind but gaining. Lagging: behind and losing ground.")


def mover_tables(report):
    stocks, tables = report.get("market").get("stocks") or {}, []
    for title, key, note in (("Biggest gains", "gainers", "On the latest trading day, among large and mid-size US stocks."), ("Biggest losses", "losers", "On the latest trading day, among large and mid-size US stocks."),
                             ("At their highest price in a year", "highs", f"The largest companies of {stocks.get('highs_count', 0):,}."), ("At their lowest price in a year", "lows", f"The largest companies of {stocks.get('lows_count', 0):,}.")):
        found = stocks.get(key) or []
        rows = [[s["symbol"], s["name"], s["sector"], s["cap"], s["price"], s["change"] / 100] for s in found[:MOST_MOVERS]]
        tables.append(Table(title, [("Stock", "text"), ("Company", "wide"), ("Sector", "wide"), ("Company value, billions", "value"), ("Price", "price"), ("Change on the day", "change")], rows, note))
    return tables


def world_table(report):
    rows = [[i["name"], i["region"], i["place"], i["price"], *(i.get(k) for _, k in SPANS), day(i["date"])] for i in world_rows(report)]
    return Table("World indexes", [("Index", "text"), ("Region", "text"), ("Place", "text"), ("Latest", "value"), *((n, "change") for n, _ in SPANS), ("Date", "date")], rows, "In each index's own currency. Most leave out dividends.")


def vix_range(report):
    """The points of the VIX over the range picked on the Market tab, and that range."""
    points = (report.get("market").get("volatility") or {}).get("history", [])
    days = [p["time"] for p in points]
    period = ranges.usable(days, report.ranges.get("vix") or "1y")    # as the page starts
    return points[ranges.start_of(days, period):], period


def vix_table(report):
    points, period = vix_range(report)
    return Table("VIX", [("Date", "date"), ("VIX", "ratio")], [[day(p["time"]), p["value"]] for p in points], (ranges.past(period).capitalize() or "All days there are") + ".")


def at(line, when):
    """The latest value of a line on or before a day, or None. when: such as 2026-01-31."""
    return next((value for d, value in reversed(line) if d <= when), None)


def ago(text, months):
    """The same day some months earlier. Never a day that the month doesn't have."""
    count = int(text[:4]) * 12 + int(text[5:7]) - 1 - months
    return f"{count // 12}-{count % 12 + 1:02}-{min(int(text[8:10]), 28):02}"


def economy_table(report):
    """The latest value of every figure in each country, next to a year earlier."""
    now = economy_line(report, "us", "gdp_now")
    rows, kinds = [], []
    for key, name in [*RATES[:3], *FIGURES, *([("gdp_now", f"Growth estimate, {quarter(now[-1][0])}")] if now else [])]:
        cells, size = [], 1 if key == "new_jobs" else 100
        for code in report.places:
            line = economy_line(report, code, key)
            before = at(line, ago(line[-1][0], 12)) if line else None
            cells += [line[-1][1] / size, None if before is None else before / size, period(report, code, key)] if line else [None] * 3
        if any(c is not None for c in cells):
            rows.append([name, *cells])
            kinds.append("jobs" if key == "new_jobs" else "yield")
    columns = [(text, kind) for place in report.places.values() for text, kind in ((place, "yield"), (f"{place}, a year earlier", "yield"), (f"{place}, for", "right"))]
    notes = ["The US central bank rate is the upper end of its range."] * ("us" in report.places) + ["The growth estimate is the Atlanta Fed's running one, not an official figure."] * bool(now and "us" in report.places) + ["An empty cell has no free source, or none that answers right now."]
    return Table("The economy now", [("Figure", "wide"), *columns], rows, " ".join(notes), kinds=kinds)


def rate_table(report):
    rows = []
    for code, place in report.places.items():
        for key, name in RATES:
            if line := economy_line(report, code, key):
                now = line[-1][1]
                rows.append([name if key in ("company", "risky") else f"{place}: {name[0].lower() + name[1:]}", now / 100, *(None if (v := at(line, ago(line[-1][0], m))) is None else v / 100 for m in (1, 3, 12, 60)),
                             None if (v := at(line, ago(line[-1][0], 12))) is None else (now - v) / 100, period(report, code, key)])
    return Table("Interest rates now and before", [("Rate", "wide"), ("Now", "yield"), ("A month ago", "yield"), ("3 months ago", "yield"), ("A year ago", "yield"), ("5 years ago", "yield"), ("Change in a year, points", "points"), ("For", "right")], rows,
                 "A 10-year bond that pays less than a 2-year one often came before a recession." + (" The extra yields are what companies pay above the government." if "us" in report.places else ""))


def economy_shown(report, code, key, otherwise=""):
    """The points of a figure that its graph in the Economy tab shows: those of the picked range, or else those since a day."""
    graph = next(name for name, keys in GRAPHS.items() if key in keys)
    since = ranges.first_day([[d for d, _ in economy_line(report, place, key)] for place in report.places], report.ranges[graph]) if graph in report.ranges else otherwise
    return [(d, value) for d, value in economy_line(report, code, key) if d >= since]


def month_grid(report, names, otherwise=""):
    """The last value of each figure in each month: [(first day of the month, {country_key: value})], oldest first. names: see published"""
    found = {}
    for name, _ in names:
        for d, value in economy_shown(report, *name.split("_", 1), otherwise):
            found.setdefault(d[:7], {})[name] = value
    return [(day(m + "-01"), found[m]) for m in sorted(found)]


def published(report, keys, *paces):
    """[(country_key, heading)] of the figures that a country has. keys: (key, what to call it). paces: how often it comes out, or any."""
    return [(f"{code}_{key}", f"{place} {called}") for key, called in keys for code, place in report.places.items() if economy_line(report, code, key) and (not paces or every(report, code, key) in paces)]


def month_figures(report):
    """The monthly figures over the time that their graphs in the Economy tab show, or else the past year."""
    names, jobs = published(report, (("cpi", "inflation"), ("core", "core inflation"), ("unemployment", "unemployment")), "month"), published(report, (("new_jobs", "new jobs, thousands"),), "month")
    rows = [[f"{month:%b %Y}", *(None if (v := values.get(n)) is None else v / 100 for n, _ in names), *(values.get(n) for n, _ in jobs)] for month, values in month_grid(report, names + jobs)]
    rows = [row for row in rows if any(c is not None for c in row[1:])][-12 if "inflation" not in report.ranges else 0:]
    return Table("Month by month", [("Month", "text"), *((label, "yield") for _, label in names), *((label, "jobs") for _, label in jobs)], rows, "Core inflation leaves out food and energy. An empty cell isn't published yet, or is outside the time that its graph shows.")


def growth_table(report):
    names = published(report, (("gdp_year", "past year"), ("gdp", "quarter at a yearly rate")), "quarter")
    lines = {n: dict(economy_shown(report, *n.split("_", 1))) for n, _ in names}
    rows = [[quarter(d), *(None if (v := lines[n].get(d)) is None else v / 100 for n, _ in names)] for d in sorted({d for line in lines.values() for d in line})[-12 if "growth" not in report.ranges else 0:]]
    return Table("Economic growth by quarter", [("Quarter", "text"), *((label, "change") for _, label in names)], rows, "After inflation.")


def history_table(report):
    """By month, for the charts: the time that each graph in the Economy tab shows, or else ten years. Those start in a January, so that the years on the axis are where they belong."""
    names = published(report, HISTORY)
    rows = [[month, *(None if (v := values.get(n)) is None else v / 100 for n, _ in names)] for month, values in month_grid(report, names, f"{report.made.year - 9}-01-01")]
    return Table("Economy by month", [("Month", "date"), *((label, "yield") for _, label in names)], [row for row in rows if any(c is not None for c in row[1:])])


def moving_table(report, key):
    """key: currencies or commodities"""
    rows = [[p["name"], p["about"], p["price"], *(p.get(k) for _, k in SPANS), day(p["date"])] for p in report.get("prices").get(key, [])]
    return Table(key.capitalize(), [("Pair" if key == "currencies" else "Commodity", "wide"), ("What it is", "wide"), ("Latest", "price"), *((n, "change") for n, _ in SPANS), ("Date", "date")], rows)


def event_tables(report):
    """The announcements that are out, and those to come."""
    found = report.get("calendar")
    value = lambda x, unit: None if x is None else f"{x:,g}{'%' if unit == '%' else ' thousand' if unit == 'K' else ''}"
    split = {"To come": [], "Already out": []}
    for e in found.get("events", []):
        if e["actual"] is None:
            if e["time"] > found["now"]:
                split["To come"].append([utc_time(e["time"]), PLACES[e["country"].lower()], e["name"], value(e["previous"], e["unit"])])
        else:
            split["Already out"].append([utc_time(e["time"]), PLACES[e["country"].lower()], e["name"], value(e["actual"], e["unit"]), value(e["previous"], e["unit"])])
    columns = [("Time (UTC)", "minute"), ("Country", "text"), ("Announcement", "long")]
    return [Table("To come", [*columns, ("Last time", "right")], split["To come"]), Table("Already out", [*columns, ("Result", "right"), ("Time before", "right")], split["Already out"][::-1])]


def utc_time(text):
    return datetime.fromisoformat(text).astimezone(timezone.utc).replace(tzinfo=None)


def news_table(report):
    rows = [[day(a["time"]), a["title"], ", ".join(a["about"]), a["source"], a["url"]] for a in report.get("news").get("articles", [])]
    return Table("Headlines", [("Date", "date"), ("Headline", "long"), ("About", "text"), ("Source", "wide"), ("Link", "link")], rows)


def method_table(report):
    """How each figure is worked out, from what, and how fresh that is. The risk figures bring their own description."""
    risk_free = report.get("benchmarks").get("risk_free")
    rate = f"The safe return is the average {report.get('benchmarks').get('risk_free_name')} over that time, {risk_free:.2%}. " if risk_free is not None else ""
    end = lambda name, key="to": day(report.get(name).get(key))
    price_days = [h["price_date"] for h in report.account["holdings"]]
    rows = [
        ["Account value", "Cash + shares × latest price + short positions, options, bonds and other currencies", "Market price", "Yahoo Finance, and iShares for bonds", day(max(price_days, default=None)), "Can be delayed by 15 minutes or more, or be the last close"],
        ["Return", "Growth of the account day by day, so that adding or withdrawing cash doesn't count as profit", "Calculated", "Your trades, Yahoo Finance", day((report.get("benchmarks").get("times") or [None])[-1]), "Dividends are included on both sides"],
        ["Sharpe and Sortino ratio", "(Yearly average return − safe return) ÷ volatility. Sortino only counts days below the safe return as risk", "Calculated", "Yahoo Finance", day(report.get("benchmarks").get("risk_free_day")), f"{rate}Needs {report.get('benchmarks').get('min_days', 60)} trading days"],
        ["Volatility and beta", "Standard deviation of daily returns × √252. Beta = covariance with SPY ÷ variance of SPY", "Calculated", "Yahoo Finance", end("metrics"), "Today's holdings on the past year"],
        ["Risk by holding", "Weight × covariance with the whole mix ÷ variance of the mix, so that the parts add up to 100%", "Calculated", "Yahoo Finance", end("by_holding"), "A stock that moves against the rest takes risk away"],
        ["Factor exposure", "Regression of daily returns on the Fama-French five factors and momentum", "Calculated", "Kenneth French, Dartmouth College", end("factors"), "The factor data arrives one to two months late"],
        ["Past crashes", "Each stock's own return in the crash, or beta × the market if it didn't trade yet, at the exchange rates of those days", "Estimate", "Yahoo Finance, Federal Reserve", end("stress"), "A new crash can be different"],
        ["Attribution", "Brinson-Fachler for each day, linked over time with Cariño's method", "Calculated", "Fund companies' lists, Yahoo Finance", end("why"), "The index's sectors are rebuilt from its companies"],
        ["DCF", "5 years of free cash flow + a value for the years after, both discounted at WACC", "Estimate", "Company reports through Yahoo Finance", report.made.date(), "Automatic assumptions. Change them in Research"],
        ["Similar companies", "Middle value from P/E, forward P/E, EV/EBITDA, price to sales and price to book of the industry's largest companies", "Estimate", "Yahoo Finance", report.made.date(), "The companies are picked by the app"],
        ["Dividends and residual income", "Future dividends, or book value + profit above what investors ask for, in today's money", "Estimate", "Company reports through Yahoo Finance", report.made.date(), "Only suits some companies"],
        ["Portfolio over time", "Gain = worth now − worth at the start − cash you added + cash you withdrew. Percentages link the change of every point", "Calculated", "Your trades, Yahoo Finance", day((report.get("days").get("points") or [{"time": None}])[-1]["time"]), "Bonds, options and exchange rates get one price a day"],
        ["Single bonds", "Price per 100 plus the interest since the last coupon, × face value ÷ 100 × exchange rate", "Calculated", "iShares fund lists", min((d for b in report.account.get("bonds", []) if (d := day(b["price_date"]))), default=None), "The last evening's price, carried on to today"],
        ["Sell ideas", "Fixed rules: a falling stock with a low score, or too much of the account in one company", "Estimate", "Yahoo Finance", report.made.date(), "The rules weren't tested on past prices"],
        ["Tax estimate", "The tax rules of the country you chose, on your sales, dividends and interest", "Estimate", "Your trades and answers", report.made.date(), "Deductions and other income can change it"],
        ["Biggest drops", "How far each day's growth was below its highest value until then", "Calculated", "Yahoo Finance", day((report.get("falls").get("times") or [None])[-1]), "Dividends are included"],
        ["What your funds hold", "Value of a fund × the part of each company in its published list, added to the shares you own yourself", "Calculated", "The fund companies' own lists, Yahoo Finance", min((d for f in fund_table(report).rows if (d := f[-1])), default=None), "The day is that of the oldest list"],
        ["Correlation", "Covariance of the daily returns of two stocks ÷ the product of their standard deviations", "Calculated", "Yahoo Finance", end("together"), "It tends to rise in a crash"],
        ["Other mixes", "Each method picks the weights that suit its aim best, from the returns and covariances of the past year", "Estimate", "Yahoo Finance", end("mixes"), "Suggested mix explains and changes each method"],
        ["Outlook", "Random futures from the volatility and beta of today's holdings, month by month", "Estimate", "Yahoo Finance", end("outlook"), "What happens can still be outside the range"],
        ["Dividend forecast", "Shares × the latest payment, repeated on the same dates of the next 12 months", "Estimate", "Yahoo Finance", report.made.date(), "Companies can raise, cut or skip a payment"],
        ["US stocks, sectors and world indexes", "Latest price ÷ the price at the start of each period − 1", "Market price", "Yahoo Finance", day((report.get("market").get("volatility") or {}).get("date")), "Sectors are the funds that follow them"],
        ["Economy", "As published. Growth over a year is the latest figure ÷ the one a year earlier − 1", "Published figure", and_list(sorted({x for name in ("economy", "countries") for f in report.get(name).get("series", {}).values() for x in f["source"].split(", ")})), report.made.date(), "Agencies often correct older figures later"],
    ]
    needs = {"Attribution": report.get("why").get("effects"), "Biggest drops": "falls" in report.found, "Portfolio over time": report.get("days").get("points"), "Single bonds": report.account.get("bonds"), "Sell ideas": "sell" in report.found, "Tax estimate": "tax" in report.found, "What your funds hold": fund_table(report).rows, "Correlation": correlation_table(report).rows, "Other mixes": mixes(report),
             "Outlook": "outlook" in report.found, "Dividend forecast": income_table(report).rows, "US stocks, sectors and world indexes": "market" in report.found, "Economy": "economy" in report.found}
    absent = {name for name, found in needs.items() if not found}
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
    if failed := sorted({x for name in ("economy", "countries") for x in report.get(name).get("failed", [])}):
        rows.append(["Some economy figures", f"No answer from {and_list(failed)}, so some figures are missing or older"])
    return Table("Left out", [("What", "wide"), ("Why", "long")], rows)
