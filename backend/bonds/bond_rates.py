"""What governments and companies pay to borrow: yield curves on any day since 1962, and credit spreads by rating.

Free sources, all without a key:
- the Federal Reserve, for US Treasury yields, and the Bank of Canada, for Canadian ones
- Eurostat, for the European Central Bank's curve of the euro governments with the best rating, such as Germany
- FRED, for Treasury yields above inflation, the spreads of ICE BofA's bond indexes and those of Moody's

ICE lets FRED show only its last three years. Moody's go back to 1986, but only for two ratings.
Every download is kept in trades.db for some hours. The curves have thousands of days, so they are saved as columns.
"""
import json
import logging
import time
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, timedelta
from threading import Lock

from backend.economy import economy

KEEP_SECONDS = 3 * 3600     # they come out once a day
RETRY_SECONDS = 15 * 60
OLD_DAYS = 10             # a yield older than this no longer belongs to a day's curve
MONTH = 1 / 12

FED = {MONTH: "RIFLGFCM01_N.B", **economy.FED_CURVE, 20: "RIFLGFCY20_N.B"}
REAL = {years: f"DFII{years}" for years in (5, 7, 10, 20, 30)}
EURO_URL = ("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/irt_euryld_d?yld_curv=PAR&bonds=CGB_EA_AAA&sinceTimePeriod=2004-09-06"
            "&maturity=M3&maturity=M6&maturity=Y1&maturity=Y2&maturity=Y3&maturity=Y5&maturity=Y7&maturity=Y10&maturity=Y20&maturity=Y30")
COUNTRIES = {"us": ("United States", "Federal Reserve"), "ca": ("Canada", "Bank of Canada"),
             "eu": ("Euro area", "European Central Bank, through Eurostat"), "real": ("US, above inflation", "Federal Reserve, through FRED")}
HISTORY = {"us": (0.25, 2, 10, 30), "ca": (0.25, 2, 10, 30), "eu": (0.25, 2, 10, 30), "real": (5, 10, 30)}

# Rating -> FRED's names for its spread over Treasuries and its yield
RATINGS = {"AAA": ("BAMLC0A1CAAA", "BAMLC0A1CAAAEY"), "AA": ("BAMLC0A2CAA", "BAMLC0A2CAAEY"), "A": ("BAMLC0A3CA", "BAMLC0A3CAEY"),
           "BBB": ("BAMLC0A4CBBB", "BAMLC0A4CBBBEY"), "BB": ("BAMLH0A1HYBB", "BAMLH0A1HYBBEY"), "B": ("BAMLH0A2HYB", "BAMLH0A2HYBEY"),
           "CCC or lower": ("BAMLH0A3HYC", "BAMLH0A3HYCEY")}
ALL = {"All investment grade": ("BAMLC0A0CM", "BAMLC0A0CMEY"), "All high yield": ("BAMLH0A0HYM2", "BAMLH0A0HYM2EY")}
LONG = {"Moody's Aaa, since 1983": "AAA10Y", "Moody's Baa, since 1986": "BAA10Y"}    # over the 10-year Treasury
EXPECTED = {"T5YIE": 5, "T10YIE": 10}    # inflation that makes ordinary and inflation-protected Treasuries pay the same

log = logging.getLogger("uvicorn.error")


# ------------------------------------------------------------------ downloads
def columns(series):
    """{name: [[day, value], ...]} as one list of days and a column for each name."""
    maps = {name: dict(map(tuple, rows)) for name, rows in series.items()}
    days = sorted(set().union(*maps.values()))
    if not days:
        raise ValueError("no yields")
    return {"days": days, "values": {str(name): [found.get(day) for day in days] for name, found in maps.items()}}


def by_years(series, names):
    return columns({years: series[name] for years, name in names.items() if series.get(name)})


def read_euro(found):
    """Eurostat counts its values through maturities and then days."""
    places = {name: found["dimension"][name]["category"]["index"] for name in ("maturity", "time")}
    wide, series = len(places["time"]), {}
    for name, at in places["maturity"].items():
        years = int(name[1:]) / 12 if name[0] == "M" else int(name[1:])
        series[years] = [[day, round(value, 3)] for day, n in places["time"].items() if (value := found["value"].get(str(at * wide + n))) is not None]
    return columns(series)


def fetch_us():
    for _ in range(3):
        if (text := economy.ask(economy.FED_URL).text).strip():
            return by_years(economy.read_fed(text), FED)
        time.sleep(2)
    raise ValueError("an empty answer")


def fetch_ca():
    return by_years(economy.read_boc(economy.ask(economy.BOC_URL.format(ids=",".join(economy.BOC_CURVE.values()), start="2001-01-01")).json()), economy.BOC_CURVE)


def fred(name):
    return economy.read_fred(economy.ask(economy.FRED_URL.format(id=name, start="1962-01-01")).text)[name]


def fetch_real():
    with ThreadPoolExecutor(3) as pool:
        return by_years(dict(zip(REAL.values(), pool.map(fred, REAL.values()))), REAL)


CURVES = {"us": fetch_us, "ca": fetch_ca, "eu": lambda: read_euro(economy.ask(EURO_URL).json()), "real": fetch_real}
SPREADS = [name for pair in [*RATINGS.values(), *ALL.values()] for name in pair] + list(LONG.values()) + list(EXPECTED)


class Rates:
    def __init__(self, connect):
        self.connect = connect
        self.kept, self.tried = {}, {}    # name -> (time, value)
        self.locks = {"curves": Lock(), "spreads": Lock()}    # two open tabs share one round of downloads

    def get(self, group, wanted):
        """{name: value} and the names whose download failed. wanted: {name: how to download it}. A failure keeps the older value."""
        with self.locks[group], closing(self.connect()) as con:
            con.execute("CREATE TABLE IF NOT EXISTS bond_downloads (name TEXT PRIMARY KEY, at REAL, body TEXT)")
            for name in wanted:
                if name not in self.kept and (row := con.execute("SELECT at, body FROM bond_downloads WHERE name = ?", (name,)).fetchone()):
                    self.kept[name] = row[0], json.loads(row[1])
            now = time.time()
            due = [n for n in wanted if now - self.kept.get(n, (0,))[0] >= KEEP_SECONDS and now - self.tried.get(n, 0) >= RETRY_SECONDS]

            def load(name):
                try:
                    value = wanted[name]()
                    if not value:
                        raise ValueError("an empty answer")
                    return name, value
                except Exception as e:
                    log.warning("Bonds: couldn't read %s: %s", name, e)
                    return name, None

            with ThreadPoolExecutor(6) as pool:
                for name, value in pool.map(load, due):
                    if value is None:
                        self.tried[name] = now
                        continue
                    self.tried.pop(name, None)
                    self.kept[name] = now, value
                    con.execute("INSERT OR REPLACE INTO bond_downloads VALUES (?, ?, ?)", (name, now, json.dumps(value)))
            return {n: self.kept[n][1] for n in wanted if n in self.kept}, [n for n in wanted if n in self.tried]

    def curves(self, countries=tuple(CURVES)):
        return self.get("curves", {c: CURVES[c] for c in countries})

    def spreads(self):
        return self.get("spreads", {name: (lambda name=name: fred(name)) for name in SPREADS})


# ------------------------------------------------------------------ yield curves
def curve_on(found, day):
    """{years: yield} of the last days up to this one. found: from columns()"""
    end = bisect_right(found["days"], day)
    first = (date.fromisoformat(day) - timedelta(days=OLD_DAYS)).isoformat()
    points = {}
    for years, values in found["values"].items():
        for i in range(end - 1, -1, -1):
            if found["days"][i] < first:
                break
            if values[i] is not None:
                points[float(years)] = values[i]
                break
    return dict(sorted(points.items()))


def on_curve(points, years):
    """The yield for any number of years, on a straight line between the two nearest. The ends stay flat."""
    if not points:
        return None
    known = list(points.items())
    if years <= known[0][0]:
        return known[0][1]
    for (a, low), (b, high) in zip(known, known[1:]):
        if years <= b:
            return low + (high - low) * (years - a) / (b - a)
    return known[-1][1]


def history(found, years, since):
    """One value a week, or a month for more than ten years: {"days": [...], "values": {years: [...]}}"""
    start = bisect_right(found["days"], since)
    days = found["days"][start:]
    if not days:
        return {"days": [], "values": {}}
    long = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days > 3700
    last = {day[:7] if long else date.fromisoformat(day).isocalendar()[:2]: i for i, day in enumerate(days, start)}
    kept = list(last.values())
    return {"days": [found["days"][i] for i in kept], "values": {str(y): [found["values"][str(y)][i] for i in kept] for y in years if str(y) in found["values"]}}


def at_or_before(rows, day):
    """The last value up to this day, if it isn't much older."""
    i = bisect_right(rows, [day, float("inf")])
    return rows[i - 1][1] if i and (date.fromisoformat(day) - date.fromisoformat(rows[i - 1][0])).days <= OLD_DAYS else None


def ago(day, days):
    return (date.fromisoformat(day) - timedelta(days=days)).isoformat()


# ------------------------------------------------------------------ credit spreads
def spread_rows(found):
    """One row for each rating, best first: its spread now, earlier, and the range of all days that FRED may show."""
    rows = []
    for name, (spread, rate) in {**RATINGS, **ALL}.items():
        if not (past := found.get(spread)):
            continue
        day, now = past[-1]
        values = sorted(v for _, v in past)
        rows.append({"name": name, "group": name in ALL, "day": day, "now": now, "yield": at_or_before(found.get(rate) or [], day),
                     "month": at_or_before(past, ago(day, 30)), "year": at_or_before(past, ago(day, 365)), "low": values[0], "high": values[-1],
                     "middle": values[len(values) // 2], "wider": sum(v < now for v in values) / len(values), "since": past[0][0]})
    return rows
