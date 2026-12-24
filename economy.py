"""Economy dashboard: interest rates, inflation, jobs, growth, bonds, currencies, commodities and coming announcements,
for the United States and Canada side by side. economy_countries.py has the other countries that can be added.

Every source is free and needs no account or key:
- the Federal Reserve and the Bank of Canada, for interest rates and government bond yields
- FRED, the data site of the Federal Reserve Bank of St. Louis, for the other US figures
- Statistics Canada, for the other Canadian figures
- Yahoo, for currencies, commodities and the calendar

Downloads are kept in trades.db for some hours, because most figures change once a month.
"""
import csv
import io
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, time as dtime, timedelta, timezone
from threading import Lock

import requests
import yfinance as yf
from fastapi import APIRouter, HTTPException

import economy_countries as others
from market import changes
from performance import MARKET_TIME
from shared import add_script

YEARS = 11                   # one more than the page can show, because yearly changes need a year before the first
KEEP_SECONDS = 6 * 3600
PRICE_SECONDS = 10 * 60
RETRY_SECONDS = 15 * 60      # after a failed download, so an outage isn't hammered
TIMEOUT = 20

# All days since 1962, because the Fed keeps that file ready. For a shorter one it answers nothing until it has made it
FED_URL = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series=bf17364827e38702b42a58cf8eaa3f78&lastobs="
           "&from=&to=&filetype=csv&label=include&layout=seriescolumn&type=package")
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={id}&cosd={start}"
BOC_URL = "https://www.bankofcanada.ca/valet/observations/{ids}/json?start_date={start}"
STATCAN_URL = "https://www150.statcan.gc.ca/t1/wds/rest/getDataFromVectorsAndLatestNPeriods"

# Years to maturity -> the source's own name
FED_CURVE = {0.25: "RIFLGFCM03_N.B", 0.5: "RIFLGFCM06_N.B", 1: "RIFLGFCY01_N.B", 2: "RIFLGFCY02_N.B", 3: "RIFLGFCY03_N.B",
             5: "RIFLGFCY05_N.B", 7: "RIFLGFCY07_N.B", 10: "RIFLGFCY10_N.B", 30: "RIFLGFCY30_N.B"}
BOC_CURVE = {0.25: "TB.CDN.90D.MID", 0.5: "TB.CDN.180D.MID", 1: "TB.CDN.1Y.MID", 2: "BD.CDN.2YR.DQ.YLD", 3: "BD.CDN.3YR.DQ.YLD",
             5: "BD.CDN.5YR.DQ.YLD", 7: "BD.CDN.7YR.DQ.YLD", 10: "BD.CDN.10YR.DQ.YLD", 30: "BD.CDN.LONG.DQ.YLD"}
BOC_POLICY = "V39079"
FRED = ("DFEDTARL", "DFEDTARU", "CPIAUCNS", "CPILFENS", "PPIFID", "UNRATE", "PAYEMS", "GDPC1", "GDPNOW", "BAA10Y", "BAMLH0A0HYM2")
STATCAN = {"cpi": 41690973, "core": 41691233, "ppi": 1230995983, "unemployment": 2062815, "employment": 2062811, "gdp": 62305752}

CURRENCIES = {"CAD=X": ("USD/CAD", "Canadian dollars for 1 US dollar"), "EURCAD=X": ("EUR/CAD", "Canadian dollars for 1 euro"),
              "GBPCAD=X": ("GBP/CAD", "Canadian dollars for 1 British pound"), "CADJPY=X": ("CAD/JPY", "Japanese yen for 1 Canadian dollar"),
              "EURUSD=X": ("EUR/USD", "US dollars for 1 euro"), "GBPUSD=X": ("GBP/USD", "US dollars for 1 British pound"),
              "JPY=X": ("USD/JPY", "Japanese yen for 1 US dollar"), "DX-Y.NYB": ("US dollar index", "The US dollar against six other currencies")}
COMMODITIES = {"CL=F": ("Oil, WTI", "US dollars a barrel, US oil"), "BZ=F": ("Oil, Brent", "US dollars a barrel, the world's yardstick"),
               "NG=F": ("Natural gas", "US dollars per million British thermal units"),
               "COAL": ("Coal", "US dollars a tonne, Australian coal"), "GC=F": ("Gold", "US dollars an ounce"),
               "SI=F": ("Silver", "US dollars an ounce"), "HG=F": ("Copper", "US dollars a pound"),
               "PL=F": ("Platinum", "US dollars an ounce"),
               "PA=F": ("Palladium", "US dollars an ounce"),
               "HO=F": ("Heating oil", "US dollars a gallon"),
               "RB=F": ("Gasoline", "US dollars a gallon"),
               "ZC=F": ("Corn", "US cents a bushel"),
               "ZW=F": ("Wheat", "US cents a bushel"),
               "ZS=F": ("Soybeans", "US cents a bushel"),
               "KC=F": ("Coffee", "US cents a pound"),
               "SB=F": ("Sugar", "US cents a pound"),
               "CC=F": ("Cocoa", "US dollars a tonne"),
               "CT=F": ("Cotton", "US cents a pound"),
               "LE=F": ("Live cattle", "US cents a pound"),
               "HE=F": ("Lean hogs", "US cents a pound")}
# FRED's name for those that have no free daily price. These are the International Monetary Fund's averages of each month
MONTHLY = {"COAL": "PCOALAUUSDM"}

log = logging.getLogger("uvicorn.error")


# ------------------------------------------------------------------ reading the sources
# Each gives {series: [[day, value], ...]}, oldest first
def number(text):
    try:
        found = float(text)
    except (TypeError, ValueError):
        return None
    return found if found == found else None


def rows_of(pairs):
    return sorted([day, value] for day, text in pairs if (value := number(text)) is not None)


def read_fed(text):
    """The Fed's file: some lines about each series, a heading with their names, and one line per day."""
    lines = list(csv.reader(io.StringIO(text)))
    top = next(i for i, line in enumerate(lines) if line and line[0] == "Time Period")
    return {name: rows_of((line[0], line[at]) for line in lines[top + 1:] if len(line) > at)
            for at, name in enumerate(lines[top]) if at}


def read_fred(text):
    lines = list(csv.reader(io.StringIO(text)))
    return {name: rows_of((line[0], line[at]) for line in lines[1:] if len(line) > at) for at, name in enumerate(lines[0]) if at}


def read_boc(found):
    days = found["observations"]
    names = {name for day in days for name in day if name != "d"}
    return {name: rows_of((day["d"], day[name].get("v")) for day in days if name in day) for name in names}


def read_statcan(found):
    names = {vector: name for name, vector in STATCAN.items()}
    series = {}
    for part in found:
        if part.get("status") == "SUCCESS":
            series[names[part["object"]["vectorId"]]] = rows_of((p["refPer"], p["value"]) for p in part["object"]["vectorDataPoint"])
    return series


def ask(url, **options):
    # Doesn't pose as a browser, because FRED leaves scripts that do without an answer
    reply = requests.request(options.pop("method", "GET"), url, timeout=TIMEOUT, **options)
    reply.raise_for_status()
    return reply


def first_day():
    return date.today() - timedelta(days=366 * YEARS)


def fetch_fed():
    start = first_day().isoformat()
    for _ in range(3):
        text = ask(FED_URL).text
        if text.strip():
            return {name: [row for row in rows if row[0] >= start] for name, rows in read_fed(text).items() if name in FED_CURVE.values()}
        time.sleep(2)
    raise ValueError("an empty answer")


def fetch_boc():
    return read_boc(ask(BOC_URL.format(ids=",".join([BOC_POLICY, *BOC_CURVE.values()]), start=first_day())).json())


def fetch_statcan():
    return read_statcan(ask(STATCAN_URL, method="POST", json=[{"vectorId": v, "latestN": YEARS * 12} for v in STATCAN.values()]).json())


def fetch_fred(name):
    return read_fred(ask(FRED_URL.format(id=name, start=first_day())).text)


SOURCES = {"fed": fetch_fed, "boc": fetch_boc, "statcan": fetch_statcan, **{f"fred {name}": (lambda name=name: fetch_fred(name)) for name in FRED}}
SOURCE_NAMES = {"fed": "the Federal Reserve", "boc": "the Bank of Canada", "statcan": "Statistics Canada", "fred": "FRED",
                "bis": "the Bank for International Settlements", "country": "FRED", "ecb": "FRED", "eurostat": "Eurostat"}


def other_sources(codes):
    """The downloads for the countries that were added. The BIS sends all countries at once."""
    found = {}
    if any(code != "eu" and code not in others.EURO for code in codes):
        found["bis policy"] = lambda: others.fetch_bis("policy", ask, rows_of, weekly, first_day())
    if any(code != "eu" for code in codes):
        found["bis cpi"] = lambda: others.fetch_bis("cpi", ask, rows_of, weekly, first_day())
    if any(code == "eu" or code in others.EURO for code in codes):
        found["ecb"] = lambda: {"XM": weekly(fetch_fred(others.ECB_RATE)[others.ECB_RATE])}
    if "eu" in codes:
        found["eurostat"] = lambda: others.fetch_eurostat(ask, rows_of, first_day())
    return {**found, **{f"country {code}": (lambda code=code: others.fetch_fred(code, ask, read_fred, FRED_URL, first_day())) for code in codes}}


# ------------------------------------------------------------------ working the figures out
def months_back(day, months):
    year, month = divmod(int(day[:4]) * 12 + int(day[5:7]) - 1 - months, 12)
    return f"{year}-{month + 1:02d}"


def change(rows, months, work):
    """work(value, the value some months before) for each month that has both. A month that was never published leaves a gap."""
    known = {day[:7]: value for day, value in rows}
    return [[day, work(value, known[then])] for day, value in rows if known.get(then := months_back(day, months))]


def yearly(rows):
    return change(rows, 12, lambda now, then: (now / then - 1) * 100)


def annualized(rows):
    return change(rows, 3, lambda now, then: ((now / then) ** 4 - 1) * 100)


def monthly_change(rows):
    return change(rows, 1, lambda now, then: now - then)


def gap(long, short):
    known = dict(map(tuple, short))
    return [[day, value - known[day]] for day, value in long if day in known]


def weekly(rows):
    """The last value of each week, because ten years of days are more than a chart can show."""
    kept = {date.fromisoformat(day).isocalendar()[:2]: [day, value] for day, value in rows}
    return list(kept.values())


def curve(series, names):
    """The newest yields by years to maturity, and those of a year earlier."""
    found = {years: series[name] for years, name in names.items() if series.get(name)}
    if not found:
        return None
    newest = max(rows[-1][0] for rows in found.values())
    then = (date.fromisoformat(newest) - timedelta(days=365)).isoformat()

    def on(day):
        points = []
        for years, rows in found.items():
            before = [row for row in rows[-600:] if row[0] <= day]
            if before and (date.fromisoformat(day) - date.fromisoformat(before[-1][0])).days <= 10:    # leaves out a maturity that is no longer published
                points.append([years, before[-1][1]])
        return {"day": day, "points": points}
    return {"now": on(newest), "year_ago": on(then)}


def figures(raw):
    """raw: {source: its series}. Everything the page shows, as {name: {"points", "source"}}, and the two yield curves."""
    fed, boc, statcan = (raw.get(s) or {} for s in ("fed", "boc", "statcan"))
    fred = {name: (raw.get(f"fred {name}") or {}).get(name) or [] for name in FRED}
    found = {}

    def add(name, rows, source):
        if rows:
            found[name] = {"points": [[day, round(value, 4)] for day, value in rows], "source": source}

    add("us_policy", weekly(fred["DFEDTARU"]), "FRED")
    add("us_policy_low", fred["DFEDTARL"][-1:], "FRED")
    add("ca_policy", weekly(boc.get(BOC_POLICY, [])), "Bank of Canada")
    for years in (2, 10):
        add(f"us_{years}y", weekly(fed.get(FED_CURVE[years], [])), "Federal Reserve")
        add(f"ca_{years}y", weekly(boc.get(BOC_CURVE[years], [])), "Bank of Canada")
    add("us_slope", weekly(gap(fed.get(FED_CURVE[10], []), fed.get(FED_CURVE[2], []))), "Federal Reserve")
    add("ca_slope", weekly(gap(boc.get(BOC_CURVE[10], []), boc.get(BOC_CURVE[2], []))), "Bank of Canada")
    add("us_company", weekly(fred["BAA10Y"]), "Moody's, through FRED")
    add("us_risky", weekly(fred["BAMLH0A0HYM2"]), "ICE BofA, through FRED")

    for name, us in (("cpi", "CPIAUCNS"), ("core", "CPILFENS"), ("ppi", "PPIFID")):
        add(f"us_{name}", yearly(fred[us]), "Bureau of Labor Statistics, through FRED")
        add(f"ca_{name}", yearly(statcan.get(name, [])), "Statistics Canada")
    add("us_unemployment", fred["UNRATE"], "Bureau of Labor Statistics, through FRED")
    add("ca_unemployment", statcan.get("unemployment", []), "Statistics Canada")
    for country, rows, source in (("us", fred["PAYEMS"], "Bureau of Labor Statistics, through FRED"), ("ca", statcan.get("employment", []), "Statistics Canada")):
        add(f"{country}_jobs", yearly(rows), source)
        add(f"{country}_new_jobs", monthly_change(rows), source)    # in thousands of people
    for country, rows, source in (("us", fred["GDPC1"], "Bureau of Economic Analysis, through FRED"), ("ca", statcan.get("gdp", []), "Statistics Canada")):
        add(f"{country}_gdp", annualized(rows), source)
        add(f"{country}_gdp_year", yearly(rows), source)
    add("us_gdp_now", fred["GDPNOW"][-1:], "Federal Reserve Bank of Atlanta, through FRED")
    return found, {"us": curve(fed, FED_CURVE), "ca": curve(boc, BOC_CURVE)}


# ------------------------------------------------------------------ currencies and commodities
def fetch_price(symbol):
    for _ in range(2):    # Yahoo sometimes sends only the latest day, and all of them when asked again
        data = yf.Ticker(symbol).history(period="5y", auto_adjust=False).dropna(subset=["Close"])
        if len(data) > 1:
            break
    else:
        raise ValueError(f"No past prices for {symbol}")
    return {d.strftime("%Y-%m-%d"): float(c) for d, c in data["Close"].items()}


def price_row(symbol, name, about, closes):
    days, monthly = list(closes), symbol in MONTHLY
    moves = {**changes(closes), **({"day": None, "week": None} if monthly else {})}    # a monthly average says nothing about a day or a week
    return {"symbol": symbol, "name": name, "about": about, "monthly": monthly, "price": closes[days[-1]], "date": days[-1], **moves,
            "points": [[day, round(value, 4)] for day, value in weekly(list(closes.items()))]}


# ------------------------------------------------------------------ calendar
# Yahoo's name for an announcement -> ours. It lists hundreds, and these are the ones that move markets most
EVENTS = {
    "US": {"FOMC Decision Fed Funds Tgt Rate": ("Fed interest rate decision", "%"), "CPI YY, NSA": ("Inflation (CPI), past year", "%"),
           "Core CPI YY, NSA": ("Inflation without food and energy, past year", "%"), "PPI Final Demand YY": ("Producer prices, past year", "%"),
           "PCE Price Index YY *": ("PCE inflation, past year", "%"), "Core PCE Price Index YY*": ("PCE inflation without food and energy, the one the Fed watches", "%"),
           "Non-Farm Payrolls": ("New jobs", "K"), "Unemployment Rate": ("Unemployment rate", "%"), "Initial Jobless Clm *": ("New unemployment claims, past week", "K"),
           "GDP Advance": ("GDP growth, first estimate, yearly rate", "%"), "GDP 2nd Estimate": ("GDP growth, second estimate, yearly rate", "%"),
           "GDP Final": ("GDP growth, final estimate, yearly rate", "%"), "Retail Sales MM": ("Retail sales, past month", "%"),
           "ISM Manufacturing PMI": ("Factory activity (ISM), above 50 means growth", ""), "ISM N-Mfg PMI": ("Services activity (ISM), above 50 means growth", ""),
           "Consumer Confidence*": ("Consumer confidence", "")},
    "CA": {"BoC Rate Decision": ("Bank of Canada interest rate decision", "%"), "CPI Inflation YY": ("Inflation (CPI), past year", "%"),
           "Producer Prices YY": ("Producer prices, past year", "%"), "Employment Change": ("New jobs", "K"), "Unemployment Rate": ("Unemployment rate", "%"),
           "GDP MM": ("GDP growth, past month", "%"), "GDP QQ Annualized": ("GDP growth, yearly rate", "%"), "Retail Sales MM": ("Retail sales, past month", "%"),
           "Trade Balance C$*": ("Trade balance, billions of Canadian dollars", ""), "Ivey PMI SA": ("Business activity (Ivey), above 50 means growth", "")},
}
# Yahoo lists announcements only about three weeks ahead. The banks publish these a year ahead, at federalreserve.gov/monetarypolicy/fomccalendars.htm
# and bankofcanada.ca/press/upcoming-events. After the last one, a decision shows up once Yahoo lists it.
DECISIONS = {"US": ("FOMC Decision Fed Funds Tgt Rate", dtime(14, 0), ("2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15", "2027-10-27", "2027-11-17")),
             "CA": ("BoC Rate Decision", dtime(9, 45), ("2027-01-27", "2027-03-03", "2027-04-28", "2027-06-02", "2027-07-21", "2027-09-08", "2027-10-27", "2027-12-08"))}
CALENDAR_BACK, CALENDAR_AHEAD, CHUNK = 7, 45, 4    # days. Yahoo sends 100 announcements at most, and a busy week has more


def fetch_events(country, start, end):
    """Yahoo's own answer. yfinance's table of it shows a 0, such as unchanged retail sales, as missing."""
    from yfinance.calendars import _CALENDAR_URL_, PREDEFINED_CALENDARS, CalendarQuery, Calendars
    query = CalendarQuery("and", [CalendarQuery("gte", ["startdatetime", start.isoformat()]), CalendarQuery("lt", ["startdatetime", end.isoformat()]),
                                  CalendarQuery("eq", ["country_code", country])])
    body = {"entityIdType": "economic_event", "sortField": "startdatetime", "sortType": "ASC", "size": 100, "offset": 0, "query": query.to_dict(),
            "includeFields": PREDEFINED_CALENDARS["economic_event"]["includeFields"]}
    return Calendars()._data.post(_CALENDAR_URL_, params={"lang": "en-US", "region": "US"}, body=body).json()["finance"]["result"][0]["documents"][0]


def read_events(answer, country):
    labels, found = [column["label"] for column in answer["columns"]], []
    for values in answer["rows"]:
        row = dict(zip(labels, values))
        name, unit = EVENTS[country].get(row["Event"], (None, None))
        if name:
            found.append({"time": datetime.fromisoformat(row["Event Time"].replace("Z", "+00:00")).isoformat(), "country": country, "name": name, "unit": unit,
                          "period": row["For"] if row["For"] not in (None, "", "N/A") else None,
                          "actual": number(row["Actual"]), "expected": number(row["Market Expectation"]), "previous": number(row["Prior to This"])})
    return found


def fetch_calendar():
    today = datetime.now(MARKET_TIME).date()
    parts = [(country, today + timedelta(days=at)) for country in EVENTS for at in range(-CALENDAR_BACK, CALENDAR_AHEAD, CHUNK)]
    with ThreadPoolExecutor(6) as pool:
        tables = pool.map(lambda p: read_events(fetch_events(p[0], p[1], p[1] + timedelta(days=CHUNK)), p[0]), parts)
    events = {(e["time"], e["country"], e["name"]): e for found in tables for e in found}
    if not events:
        raise ValueError("no announcements")    # there are some every week
    return list(events.values())


def add_decisions(events, today):
    """The events with the next interest rate decision of each central bank, unless Yahoo already lists it."""
    events = list(events)
    for country, (key, hour, days) in DECISIONS.items():
        name, unit = EVENTS[country][key]
        day = next((d for d in days if d >= today.isoformat()), None)
        if day and not any(e["name"] == name and e["time"][:10] == day for e in events):
            when = datetime.combine(date.fromisoformat(day), hour, MARKET_TIME).astimezone(timezone.utc)
            events.append({"time": when.isoformat(), "country": country, "name": name, "unit": unit, "period": None, "actual": None, "expected": None, "previous": None})
    return sorted(events, key=lambda e: (e["time"], e["country"], e["name"]))


# ------------------------------------------------------------------ web
class Economy:
    def __init__(self, connect):
        self.connect = connect
        self.loading = {"figures": Lock(), "countries": Lock(), "prices": Lock(), "calendar": Lock()}    # two open tabs share one round of downloads
        self.tried = {}
        self.router = APIRouter()
        for path, work in (("/api/economy", self.overview), ("/api/economy/countries", self.countries),
                           ("/api/economy/prices", self.prices), ("/api/economy/calendar", self.calendar)):
            self.router.add_api_route(path, work, methods=["GET"])
        add_script(self.router, "economy.js")

    # ---- downloads, kept in trades.db
    def saved(self):
        with closing(self.connect()) as con:
            con.execute("CREATE TABLE IF NOT EXISTS economy_downloads (name TEXT PRIMARY KEY, at REAL, body TEXT)")
            return {name: (at, json.loads(body)) for name, at, body in con.execute("SELECT name, at, body FROM economy_downloads")}

    def refresh(self, wanted, keep):
        """{name: (time it was downloaded, value)} and the names that failed. wanted: {name: how to download it}. A failure keeps the older value."""
        saved, now = self.saved(), time.time()
        due = [name for name in wanted if now - saved.get(name, (0,))[0] >= keep and now - self.tried.get(name, 0) >= RETRY_SECONDS]

        def load(name):
            try:
                value = wanted[name]()
                if not value or isinstance(value, dict) and not all(value.values()):
                    raise ValueError("an empty answer")
                return name, value
            except Exception as e:
                log.warning("Economy: couldn't read %s: %s", name, e)
                return name, None

        with ThreadPoolExecutor(6) as pool:
            for name, value in pool.map(load, due):
                if value is None:
                    self.tried[name] = now
                else:
                    self.tried.pop(name, None)
                    saved[name] = now, value
                    with closing(self.connect()) as con:
                        con.execute("INSERT OR REPLACE INTO economy_downloads VALUES (?, ?, ?)", (name, now, json.dumps(value)))
        return {name: saved[name] for name in wanted if name in saved}, [name for name in wanted if name in self.tried]

    # ---- pages
    def overview(self):
        """Interest rates, inflation, jobs, growth and bonds."""
        with self.loading["figures"]:
            found, failed = self.refresh(SOURCES, KEEP_SECONDS)
        if not found:
            raise HTTPException(502, "None of the statistics sites answered. Check your internet connection and try again in 15 minutes")
        series, curves = figures({name: value for name, (_, value) in found.items()})
        return {"series": series, "curves": curves, "at": min(at for at, _ in found.values()),
                "failed": sorted({SOURCE_NAMES[name.split()[0]] for name in failed})}

    def countries(self, codes: str = ""):
        """The same figures of other countries. codes: such as "de,jp". Without any, only the list to choose from."""
        wanted = list(dict.fromkeys(code for code in codes.lower().split(",") if code))
        if unknown := [code for code in wanted if code not in others.COUNTRIES]:
            raise HTTPException(400, f"No figures for {', '.join(unknown)}")
        found, failed = {}, []
        if wanted:
            with self.loading["countries"]:
                found, failed = self.refresh(other_sources(wanted), KEEP_SECONDS)
        value = lambda name: found[name][1] if name in found else {}
        series, policy = {}, {**value("bis policy"), **value("ecb")}
        for code in wanted:
            own = {**value(f"country {code}"), **(value("eurostat") if code == "eu" else {})}
            series.update(others.figures(code, policy, value("bis cpi"), own, yearly, annualized))
        return {"names": {code: about[0] for code, about in others.COUNTRIES.items()}, "lacking": others.LACKING, "series": series,
                "failed": sorted({SOURCE_NAMES[name.split()[0]] for name in failed})}

    def prices(self):
        """Currencies and commodities, with their moves over several periods."""
        names = {**CURRENCIES, **COMMODITIES}
        with self.loading["prices"]:
            found, failed = self.refresh({f"price {s}": (lambda s=s: fetch_price(s)) for s in names if s not in MONTHLY}, PRICE_SECONDS)
            months, late = self.refresh({f"price {s}": (lambda name=name: dict(fetch_fred(name)[name])) for s, name in MONTHLY.items()}, KEEP_SECONDS)
        if not found:
            raise HTTPException(502, "Yahoo didn't send any prices. Try again in 15 minutes")
        every = {**found, **months}
        rows = lambda group: [price_row(s, *about, every[f"price {s}"][1]) for s, about in group.items() if f"price {s}" in every]
        return {"currencies": rows(CURRENCIES), "commodities": rows(COMMODITIES), "at": min(at for at, _ in found.values()),
                "failed": [names[name[6:]][0] for name in failed + late]}

    def calendar(self):
        """The main US and Canadian announcements of the past week and the coming weeks."""
        with self.loading["calendar"]:
            found, failed = self.refresh({"calendar": fetch_calendar}, KEEP_SECONDS / 6)
        if not found:
            raise HTTPException(502, "Yahoo didn't send the calendar. Try again in 15 minutes")
        at, events = found["calendar"]
        return {"events": add_decisions(events, datetime.now(MARKET_TIME).date()), "at": at, "failed": bool(failed), "now": datetime.now(timezone.utc).isoformat()}
