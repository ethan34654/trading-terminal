"""Data quality: whether each source answers and is up to date, whether the prices and company figures of your stocks
have holes, and whether two sources agree on the same number.

Each source gets a small real request, the kind the app itself makes. The results are kept in trades.db, so the page can
show how reliable a source has been. To add a source, add a Source to SOURCES.
"""
import logging
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from threading import Lock
from typing import Callable

import numpy as np
import yfinance as yf
from fastapi import APIRouter, HTTPException

from backend.bonds import bond_lists
from backend.bonds import bond_rates
from backend.common import figures
from backend.common import search
from backend.common.shared import add_script
from backend.economy import economy
from backend.forecast.forecast import finished_day
from backend.forecast.forecast_models.factors import load_factors
from backend.ideas.screener import SECTORS, fetch_page
from backend.news import news
from backend.portfolio.performance import MARKET_TIME
from backend.research import fund_companies
from backend.research import short_interest
from backend.research.company_research import company_bonds, filings, sec
from backend.trade.stock import NO_FIGURE, details

MARKET = "SPY"                  # its days are the trading days, and it always has prices
COMPANY = "AAPL"                # the company that the checks of company data ask about
ROUND_SECONDS = 30 * 60         # opening the page checks again after this long
SOONEST_SECONDS = 60            # and the button after this long
STOCK_SECONDS = 3600
KEEP_DAYS = 90
SHOWN = 30                      # past checks of a source
MOST_STOCKS = 20
YEARS = "5y"

log = logging.getLogger("uvicorn.error")


def today():
    return datetime.now(MARKET_TIME).date()


def weekdays_since(day, now):
    return int(np.busday_count(day, now))


# ------------------------------------------------------------------ sources
@dataclass(frozen=True)
class Reading:
    """What a source answered."""
    newest: date | None = None    # the day of its newest figure, if it has days
    parts: int = 1                # how many series were asked for
    behind: tuple = ()            # the names of those that are missing or no longer updated
    problem: str = ""             # anything else that is wrong with an answer that did come


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    gives: str
    used: str                     # where in the app
    check: Callable[[], Reading]
    late: int | None = None       # weekdays after which its newest figure counts as out of date


def days_allowed(rows):
    """Weekdays that a series may lag, by how often it comes out. The day of a monthly figure is the month's first."""
    days = [date.fromisoformat(day) for day, _ in rows[-13:]]
    gap = statistics.median((b - a).days for a, b in zip(days, days[1:])) if len(days) > 1 else 1
    return 5 if gap <= 7 else 60 if gap <= 45 else 175


def read_series(series, wanted, names, now):
    """series: {name: [[day, value], ...]}. names: what to call them on the page."""
    behind = [n for n in wanted if not series.get(n) or weekdays_since(series[n][-1][0], now) > days_allowed(series[n])]
    newest = max((rows[-1][0] for rows in series.values() if rows), default=None)
    if newest is None:
        raise ValueError("no figures")
    return Reading(date.fromisoformat(newest), len(wanted), tuple(names.get(n, n) for n in behind))


def curve_names(curve):
    return {name: f"{years:g}-year yield" for years, name in curve.items()}


def check_fred():
    def fetch(name):
        try:
            return economy.fetch_fred(name).get(name)
        except Exception:
            return None

    with ThreadPoolExecutor(4) as pool:
        return read_series(dict(zip(economy.FRED, pool.map(fetch, economy.FRED))), economy.FRED, {}, today())


def check_bis():
    start = today() - timedelta(days=60)
    found = economy.others.fetch_bis("policy", economy.ask, economy.rows_of, economy.weekly, start)
    return read_series(found, economy.others.POLICY_AREAS, {}, today())


def market_days(period):
    """(the days that should have a closing price by now, those that do). Yahoo can list a day for hours before its closing price."""
    closes = yf.Ticker(MARKET).history(period=period, auto_adjust=False)["Close"]
    closes = closes[closes.index.tz_localize(None) <= finished_day()]
    text = lambda index: [d.strftime("%Y-%m-%d") for d in index]
    return text(closes.index), text(closes.dropna().index)


def check_prices():
    listed, priced = market_days("5d")
    late = [d for d in listed if d > priced[-1]]
    return Reading(date.fromisoformat(priced[-1]), problem=f"The closing price of {', '.join(late)} isn't in yet" if late else "")


def check_company():
    info = yf.Ticker(COMPANY).info
    wanted = ("marketCap", "trailingEps", "totalRevenue", "profitMargins", "sector")
    return Reading(datetime.fromtimestamp(info["mostRecentQuarter"], timezone.utc).date(), len(wanted), tuple(k for k in wanted if info.get(k) is None))


def check_statements():
    return Reading(date.fromisoformat(figures.fetch(COMPANY)["quarter"]))


def check_options():
    if not yf.Ticker(MARKET).options:
        raise ValueError("no options")
    return Reading()


def check_lists():
    quotes, _ = fetch_page(SECTORS[0], 0)
    return Reading(datetime.fromtimestamp(max(q["regularMarketTime"] for q in quotes), MARKET_TIME).date())


def check_search():
    if not search.find("microsoft"):
        raise ValueError("no matches")
    return Reading()


def check_calendar():
    if not economy.fetch_calendar():
        raise ValueError("no announcements")
    return Reading()


def check_feed(name, url):
    return Reading(max(a["time"] for a in news.from_feed(name, url) if a).astimezone(MARKET_TIME).date())


def check_sec():
    return Reading(date.fromisoformat(max(sec.get_json("https://data.sec.gov/submissions/CIK0000320193.json")["filings"]["recent"]["filingDate"])))


def check_treasury():
    return Reading(company_bonds.newest_day(today()))


def check_finra():
    return Reading(date.fromisoformat(short_interest.fetch_finra(COMPANY)[-1]["date"]))


def check_fees():
    short_interest.fetch_fees()    # an error if the list can't be read
    return Reading()


def check_bonds():
    rows, day = bond_lists.read_bonds(fund_companies.ishares_file("GOVT"))
    return Reading(date.fromisoformat(day), problem="" if all(b["price"] and b["ytw"] is not None for b in rows) else "Some bonds came without a price or a yield")


def check_euro():
    found = bond_rates.CURVES["eu"]()
    return Reading(date.fromisoformat(found["days"][-1]), len(found["values"]))


def check_funds():
    def newest(fund):
        try:
            _, _, day = fund_companies.full_list(fund, {"fundFamily": fund_companies.EXAMPLES[fund]})
            return date.fromisoformat(day)
        except Exception:
            return None

    with ThreadPoolExecutor(5) as pool:
        days = dict(zip(fund_companies.EXAMPLES, pool.map(newest, fund_companies.EXAMPLES)))
    # Vanguard's lists are of the end of a month and come out weeks later
    behind = [f"{fund_companies.EXAMPLES[fund]} ({fund})" for fund, day in days.items() if day is None or weekdays_since(day, today()) > (50 if fund == "VOO" else 7)]
    return Reading(max(day for day in days.values() if day), len(days), tuple(behind))


SOURCES = [
    Source("yahoo prices", "Yahoo prices", "Daily prices, splits and dividends", "Almost everywhere", check_prices, 2),
    Source("yahoo company", "Yahoo company data", "Ratios, sectors and descriptions", "Trade, Ideas, Portfolio", check_company, 110),
    Source("yahoo statements", "Yahoo financial statements", "Sales, profit and debt", "Ideas, Research, Alternatives", check_statements, 110),
    Source("yahoo options", "Yahoo options", "Option prices", "Options", check_options),
    Source("yahoo lists", "Yahoo stock lists", "Every US stock by sector", "Ideas, Market, Alternatives", check_lists, 2),
    Source("yahoo search", "Yahoo search", "Company names and tickers", "Every ticker box", check_search),
    Source("yahoo calendar", "Yahoo economic calendar", "Coming announcements", "Economy, Portfolio", check_calendar),
    Source("yahoo news", "Yahoo news", "Articles about your stocks", "News", lambda: check_feed(None, news.YAHOO + COMPANY), 3),
    Source("wsj", "The Wall Street Journal", "Market news", "News", lambda: check_feed("", news.FEEDS["The Wall Street Journal"]), 3),
    Source("marketwatch", "MarketWatch", "Market news", "News", lambda: check_feed("", news.FEEDS["MarketWatch"]), 3),
    Source("fed news", "Federal Reserve news", "Interest rate statements", "News", lambda: check_feed("", news.FEEDS["Federal Reserve"]), 45),
    Source("fed", "Federal Reserve rates", "US government bond yields", "Economy, Bonds",
           lambda: read_series(economy.fetch_fed(), economy.FED_CURVE.values(), curve_names(economy.FED_CURVE), today()), 5),
    Source("fred", "FRED", "US inflation, jobs, growth, credit spreads and house prices", "Economy, Bonds, Alternatives", check_fred, 5),
    Source("boc", "Bank of Canada", "Canadian rates and bond yields", "Economy, Bonds",
           lambda: read_series(economy.fetch_boc(), [economy.BOC_POLICY, *economy.BOC_CURVE.values()],
                               {economy.BOC_POLICY: "policy rate", **curve_names(economy.BOC_CURVE)}, today()), 5),
    Source("statcan", "Statistics Canada", "Canadian inflation, jobs and growth", "Economy",
           lambda: read_series(economy.fetch_statcan(), economy.STATCAN, {}, today()), 60),
    Source("bis", "Bank for International Settlements", "Interest rates of countries you add", "Economy", check_bis, 14),
    Source("sec", "SEC", "Company filings", "Research", check_sec, 45),
    Source("fund companies", "Fund companies' own sites", "Everything that funds hold", "Research", check_funds, 7),
    Source("bonds", "iShares bond lists", "Prices and yields of single bonds", "Bonds", check_bonds, 7),
    Source("euro curve", "Eurostat yield curve", "Euro government bond yields", "Bonds", check_euro, 7),
    Source("treasury", "US Treasury", "Government bond yields for credit spreads", "Research", check_treasury, 5),
    Source("finra", "FINRA", "Short interest reports, twice a month", "Research", check_finra, 30),
    Source("borrow fees", "Interactive Brokers' list", "Borrow fees for short sellers", "Research", check_fees),
    Source("french", "Kenneth French's data library", "Factor returns", "Forecast, Portfolio", lambda: Reading(load_factors("5").index[-1].date()), 70),
]


def run_check(source, now):
    """One line of the table: (status, seconds, newest day, note)."""
    started = time.time()
    try:
        found = source.check()
    except Exception as e:
        log.warning("Data quality: %s didn't answer: %s", source.name, e)
        return "down", time.time() - started, None, "It didn't answer, or its answer couldn't be read"
    seconds = time.time() - started
    newest = found.newest.isoformat() if found.newest else None
    if source.late is not None and weekdays_since(found.newest, now) > source.late:
        return "late", seconds, newest, "Its newest figure is older than it should be"
    if found.problem:
        return "partial", seconds, newest, found.problem
    if found.behind:
        return "partial", seconds, newest, f"{found.parts - len(found.behind)} of {found.parts} figures are up to date. Missing or old: {', '.join(found.behind)}"
    return "ok", seconds, newest, f"All {found.parts} figures are up to date" if found.parts > 1 else ""


# ------------------------------------------------------------------ your stocks
SPLITS = [n / m for n, m in ((2, 1), (3, 1), (3, 2), (4, 1), (5, 1), (6, 1), (7, 1), (8, 1), (10, 1), (15, 1), (20, 1), (25, 1), (50, 1))]
BIG_MOVE = 0.25


def like_a_split(ratio):
    """Whether a day's price change is what a split, or a reverse one, would look like if Yahoo hadn't listed it."""
    return any(abs(r / s - 1) < 0.02 for r in (ratio, 1 / ratio) for s in SPLITS)


def check_history(data, expected, now):
    """What is odd about a stock's daily prices. data: adjusted for splits. expected: the days it should have, or None if it keeps other holidays."""
    days = [d.strftime("%Y-%m-%d") for d in data.index]
    missing = sorted({d for d in expected if days[0] <= d <= days[-1]} - set(days)) if expected else []
    behind = sum(d > days[-1] for d in expected) if expected else max(0, weekdays_since(days[-1], now) - 2)
    slack = 1.001    # rounding
    broken = data[(data.Close > data.High * slack) | (data.Close * slack < data.Low) | (data.High * slack < data.Low) | (data.Low <= 0)]
    ratios = (data.Close / data.Close.shift()).iloc[1:]
    moves = [{"day": d.strftime("%Y-%m-%d"), "change": float(r - 1), "split": like_a_split(r)} for d, r in ratios.items() if r - 1 > BIG_MOVE or r - 1 < -BIG_MOVE]
    return {"from": days[0], "newest": days[-1], "count": len(days), "behind": behind, "missing": missing,
            "broken": [d.strftime("%Y-%m-%d") for d in broken.index], "moves": moves}


def figure_gaps(groups):
    """(how many figures there are, the names of the ones Yahoo doesn't have). One that can't exist, such as a P/E of a loss, isn't a gap."""
    facts = [f for g in groups if g["name"] != "Price" for f in g["facts"]]
    return len(facts), [f["name"] for f in facts if f["value"] is None and f["missing"] == NO_FIGURE]


def compare_sales(yahoo, official):
    """Yearly sales in both places as [{"year", "yahoo", "sec", "gap"}]. A fiscal year's end can differ by some days."""
    found = []
    for end, value in yahoo:
        match = next((v for e, v in official if abs((date.fromisoformat(e) - date.fromisoformat(end)).days) <= 7), None)
        if match:
            found.append({"year": end, "yahoo": value, "sec": match, "gap": value / match - 1})
    return found


def sales_check(symbol):
    """compare_sales for a company that files with the SEC, or None."""
    try:
        official = sec.long_history(symbol, filings.number_of(symbol)[0])
        rows = next((r["points"] for r in (official or {}).get("years", []) if r["name"] == "Revenue"), None)
        return compare_sales(figures.fetch(symbol)["sales_years"], [(end, value) for end, value, _ in rows]) or None if rows else None
    except Exception as e:
        log.warning("Data quality: couldn't compare the sales of %s: %s", symbol, e)
        return None


def judge(row):
    """Adds a status and the reasons for it."""
    history, problems, look = row["history"], [], []
    count = lambda n, one, more: f"{n} {one if n == 1 else more}"
    if history["behind"] == 1:
        look.append(f"The latest closing price isn't in yet. The newest is from {history['newest']}")
    elif history["behind"]:
        problems.append(f"Its newest price is from {history['newest']}, {history['behind']} trading days behind")
    if splits := [m["day"] for m in history["moves"] if m["split"]]:
        problems.append(f"The price jumped like in a stock split on {', '.join(splits)}, but Yahoo lists none")
    if history["broken"]:
        look.append(f"{count(len(history['broken']), 'day has', 'days have')} a closing price outside that day's range")
    if history["missing"]:
        look.append(f"{count(len(history['missing']), 'trading day is', 'trading days are')} missing")
    if row["company_missing"]:
        look.append("Yahoo didn't send its company figures")
    elif row["figures"] and len(row["gaps"]) > row["figures"] * 0.25:
        look.append(f"Yahoo lacks {len(row['gaps'])} of {row['figures']} company figures")
    if row["sales"] and any(abs(s["gap"]) > 0.02 for s in row["sales"]):
        look.append("Its yearly sales at Yahoo and in its SEC filings differ")
    return {**row, "status": "problem" if problems else "look" if look else "ok", "reasons": problems + look}


# ------------------------------------------------------------------ two sources for one number
def compare_series(ours, official, percent):
    """How far apart two series are on the days both have. {day: value}. In percent, or in points for figures that are percentages already."""
    days = sorted(ours.keys() & official.keys())
    if not days:
        return None
    gaps = [(ours[d] / official[d] - 1) * 100 if percent else ours[d] - official[d] for d in days]
    widest = max(range(len(days)), key=lambda i: abs(gaps[i]))
    return {"days": len(days), "day": days[-1], "ours": ours[days[-1]], "official": official[days[-1]],
            "typical": statistics.median(abs(g) for g in gaps), "widest": gaps[widest], "widest_day": days[widest]}


def yahoo_closes(symbol):
    closes = yf.Ticker(symbol).history(period="3mo", auto_adjust=False)["Close"].dropna()
    # Leaves today out, because its price still moves
    return {d.strftime("%Y-%m-%d"): float(c) for d, c in closes.items() if d.date() < today()}


def fred(name):
    return dict(economy.read_fred(economy.ask(economy.FRED_URL.format(id=name, start=today() - timedelta(days=100))).text)[name])


def boc(name):
    return dict(economy.read_boc(economy.ask(economy.BOC_URL.format(ids=name, start=today() - timedelta(days=100))).json())[name])


# (name, Yahoo's ticker, the official source, how to read it, in percent, the typical gap that is still fine, why they differ a little)
PAIRS = [
    ("S&P 500", "^GSPC", "S&P Dow Jones, through FRED", lambda: fred("SP500"), True, 0.05, "Both are the closing value, so they should match."),
    ("10-year US Treasury yield", "^TNX", "The US Treasury, through FRED", lambda: fred("DGS10"), False, 0.05, "Yahoo's is the last trade of the day, and the official one is estimated from many bonds at 3:30 PM."),
    ("US dollar in Canadian dollars", "CAD=X", "Bank of Canada", lambda: boc("FXUSDCAD"), True, 0.5, "They are read at different hours, and currencies trade around the clock."),
]


def check_pair(pair):
    name, symbol, source, official, percent, fine, why = pair
    row = {"name": name, "source": source, "percent": percent, "fine": fine, "why": why, "found": None, "status": "down"}
    try:
        found = compare_series(yahoo_closes(symbol), official(), percent)
    except Exception as e:
        log.warning("Data quality: couldn't compare %s: %s", name, e)
        return row
    return {**row, "found": found, "status": "down" if found is None else "ok" if found["typical"] <= fine else "look"}


# ------------------------------------------------------------------ web
class DataQuality:
    def __init__(self, connect_trades, download, portfolio):
        """download and portfolio: app.py's prices and account."""
        self.connect_trades, self.download, self.portfolio = connect_trades, download, portfolio
        self.checking, self.comparing, self.stocks_lock = Lock(), Lock(), Lock()
        self.pairs = 0, []
        self.stocks = {}      # symbol -> (time, row)
        self.router = APIRouter()
        for path, work in (("/api/quality/sources", self.sources),
                           ("/api/quality/pairs", self.agreement), ("/api/quality/stocks", self.my_stocks)):
            self.router.add_api_route(path, work, methods=["GET"])
        add_script(self.router, "data_models/data_quality.js")

    def connect(self):
        con = self.connect_trades()
        con.execute("CREATE TABLE IF NOT EXISTS source_checks (source TEXT, at REAL, status TEXT, seconds REAL, newest TEXT, note TEXT, PRIMARY KEY (source, at))")
        return con

    def sources(self, fresh: bool = False):
        """Every source with its past checks, oldest first. Checks them all first if the last time was too long ago."""
        with self.checking:
            with closing(self.connect()) as con:
                last = con.execute("SELECT MAX(at) FROM source_checks").fetchone()[0] or 0
            if time.time() - last > (SOONEST_SECONDS if fresh else ROUND_SECONDS):
                now, at = today(), time.time()
                with ThreadPoolExecutor(6) as pool:
                    found = list(pool.map(lambda s: run_check(s, now), SOURCES))
                if all(status == "down" for status, *_ in found):    # says more about this computer's connection than about the sources
                    raise HTTPException(502, "None of the sources answered. Check your internet connection and try again")
                with closing(self.connect()) as con:
                    con.execute("BEGIN")
                    con.executemany("INSERT INTO source_checks VALUES (?, ?, ?, ?, ?, ?)", [(s.key, at, *f) for s, f in zip(SOURCES, found)])
                    con.execute("DELETE FROM source_checks WHERE at < ?", (at - KEEP_DAYS * 86400,))
                    con.execute("COMMIT")
            with closing(self.connect()) as con:
                rows = con.execute("SELECT source, at, status, seconds, newest, note FROM source_checks ORDER BY at").fetchall()
        checks = {s.key: [] for s in SOURCES}
        for source, *check in rows:
            if source in checks:
                checks[source].append(dict(zip(("at", "status", "seconds", "newest", "note"), check)))
        return {"at": max(r[1] for r in rows), "keep_days": KEEP_DAYS, "sources": [
            {"key": s.key, "name": s.name, "gives": s.gives, "used": s.used, **found[-1], "checks": found[-SHOWN:], "count": len(found),
             "answered": sum(c["status"] != "down" for c in found)} for s in SOURCES if (found := checks[s.key])]}

    def agreement(self):
        with self.comparing:
            at, rows = self.pairs
            if time.time() - at > ROUND_SECONDS:
                with ThreadPoolExecutor(3) as pool:
                    rows = list(pool.map(check_pair, PAIRS))
                if any(r["status"] != "down" for r in rows):
                    self.pairs = time.time(), rows
        return rows

    def check_stock(self, symbol, days):
        at, row = self.stocks.get(symbol, (0, None))
        if time.time() - at < STOCK_SECONDS:
            return row
        try:
            data = self.download(symbol, YEARS, adjust=False)[0]
        except HTTPException as e:
            return {"symbol": symbol, "status": "problem", "reasons": [f"No prices: {e.detail}"], "history": None}
        found = details(symbol, data)
        count, gaps = figure_gaps(found["groups"])
        # Other countries have their own holidays, so their days can't be compared with New York's
        history = check_history(data, None if "." in symbol else days, today())
        row = judge({"symbol": symbol, "name": found["name"], "history": history, "figures": count, "gaps": gaps,
                     "company_missing": found["company_missing"], "sales": None if found["fund"] else sales_check(symbol)})
        if not row["company_missing"]:
            self.stocks[symbol] = time.time(), row
        return row

    def my_stocks(self):
        """The stocks you hold, largest first, and then the ones you watch."""
        with closing(self.connect()) as con:
            watched = [s for (s,) in con.execute("SELECT symbol FROM watchlist ORDER BY id")]
            traded = [s for (s,) in con.execute("SELECT DISTINCT symbol FROM trades")]
        try:
            held = [h["symbol"] for h in sorted(self.portfolio()["holdings"], key=lambda h: -h["value"])]
        except HTTPException:
            held = traded
        symbols = list(dict.fromkeys([*held, *watched]))
        with self.stocks_lock:
            try:
                days = market_days(YEARS)[0] if symbols else []
            except Exception:
                raise HTTPException(502, "Yahoo didn't send prices. Try again in some minutes")
            with ThreadPoolExecutor(4) as pool:
                rows = list(pool.map(lambda s: self.check_stock(s, days), symbols[:MOST_STOCKS]))
        return {"stocks": rows, "left_out": symbols[MOST_STOCKS:]}
