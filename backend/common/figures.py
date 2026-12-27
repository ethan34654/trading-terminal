"""Company figures from financial statements: sales growth, profit margin, debt and free cash flow.

Yahoo's stock lists leave these out, so they take one request per company. They only change when a company reports, so each
answer is kept in trades.db for a day. Just after a report Yahoo can have the new sales but not yet the new debt, so each figure
uses the latest quarter that is complete for it, at most one behind. A figure Yahoo doesn't have is None and never guessed.
"""
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from urllib.parse import quote
from backend.common.yahoo import get_json

URL = "https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/"
KEEP_SECONDS = 86400
OLD_SECONDS = 14 * 86400        # figures this old still stand in when Yahoo doesn't answer
RETRY_SECONDS = 15 * 60         # after a failed download, so a Yahoo outage isn't hammered
BEHIND_DAYS = 100               # one quarter
OLD_QUARTER_DAYS = 270          # a company this far behind has stopped reporting, or Yahoo has stopped listening
SINCE = 1420070400              # Yahoo sends about 4 years and 5 quarters, however early this is
NEVER = "never"     # the figure can't exist, such as the P/E of a company with a loss. Unlike a missing one, that fails a filter

PERIODS = {"quarterly": "3M", "trailing": "TTM", "annual": "12M"}
SALES = "EQ2CG"     # Yahoo's code for total sales, which it often leaves empty under the plain name. yfinance uses it too
TYPES = [f"{period}{name}" for name in ("TotalRevenue", "OperatingRevenue") for period in PERIODS]
TYPES += [f"{SALES}_{code}" for code in PERIODS.values()]
TYPES += ["trailingNetIncomeCommonStockholders", "annualNetIncomeCommonStockholders", "trailingFreeCashFlow",
          "quarterlyTotalDebt", "quarterlyStockholdersEquity"]

NOTHING = {"quarter": None, "growth": None, "margin": None, "debt_equity": None, "cash_margin": None, "sales_years": [], "profit_years": []}


def series(result):
    """{type: {date: value}} from Yahoo's answer."""
    found = {}
    for part in result:
        kind = part["meta"]["type"][0]
        points = {}
        for p in part.get(kind) or []:
            value = p and (p.get("reportedValue") or p.get("restatedValue"))
            if value and isinstance(value.get("raw"), (int, float)):
                points[p["asOfDate"]] = float(value["raw"])
        found[kind] = points
    return found


def year_before(points, day):
    """The value from the same quarter a year earlier. Quarters can end on slightly different days."""
    end = date.fromisoformat(day)
    return next((v for d, v in points.items() if 350 <= (end - date.fromisoformat(d)).days <= 380), None)


def work_out(result, today):
    """The figures from Yahoo's answer. Percentages are in percent, as in the screener."""
    found = series(result)
    get = lambda kind: found.get(kind) or {}
    sales = {p: get(f"{p}TotalRevenue") or get(f"{SALES}_{code}") or get(f"{p}OperatingRevenue") for p, code in PERIODS.items()}
    equity, debt = get("quarterlyStockholdersEquity"), get("quarterlyTotalDebt")
    figures = {**NOTHING, "sales_years": sorted(sales["annual"].items()), "profit_years": sorted(get("annualNetIncomeCommonStockholders").items())}

    quarters = [*equity, *sales["quarterly"], *sales["trailing"]]
    if not quarters or (today - date.fromisoformat(max(quarters))).days > OLD_QUARTER_DAYS:
        return figures
    quarter = figures["quarter"] = max(quarters)

    def latest(*points):
        """The values on the latest day that all of them have, or None if that is more than a quarter behind."""
        days = set.intersection(*(set(p) for p in points))
        if days and (date.fromisoformat(quarter) - date.fromisoformat(max(days))).days <= BEHIND_DAYS:
            return [max(days), *(p[max(days)] for p in points)]
        return None

    if now := latest(sales["quarterly"]):
        before = year_before(sales["quarterly"], now[0])
        if before is not None:
            figures["growth"] = (now[1] / before - 1) * 100 if before > 0 else NEVER

    for key, kind in (("margin", "trailingNetIncomeCommonStockholders"), ("cash_margin", "trailingFreeCashFlow")):
        both, alone = latest(get(kind), sales["trailing"]), latest(get(kind))
        if both and both[2] > 0:
            figures[key] = both[1] / both[2] * 100
        elif alone and alone[1] <= 0 and (both or not sales["trailing"]):
            figures[key] = NEVER    # no sales to compare with, and it lost money too

    if (owned := latest(equity)) and owned[1] <= 0:
        figures["debt_equity"] = NEVER    # it owes more than it owns
    elif both := latest(debt, equity):
        figures["debt_equity"] = both[1] / both[2] if both[2] > 0 else NEVER
    return figures


def fetch(symbol):
    url = f"{URL}{quote(symbol)}?symbol={quote(symbol)}&type={','.join(TYPES)}&period1={SINCE}&period2={int(time.time()) + 86400}"
    return work_out(get_json(url)["timeseries"]["result"] or [], date.today())


class Figures:
    """Keeps what fetch finds for each company in one table of trades.db. real_estate.py uses it too, with its own figures."""
    def __init__(self, connect, find=None, table="company_figures"):
        self.connect_trades = connect
        self.find = find or (lambda symbol: fetch(symbol))
        self.table = table
        self.loading = threading.Lock()     # one round of downloads at a time
        self.kept = None                    # symbol -> (time, figures), the same as in trades.db
        self.failed = {}                    # symbol -> time
        self.progress = None                # (done, total) during a long round

    def connect(self):
        con = self.connect_trades()
        con.execute(f"CREATE TABLE IF NOT EXISTS {self.table} (symbol TEXT PRIMARY KEY, at REAL, figures TEXT)")
        return con

    def get(self, symbols):
        """{symbol: figures} for the companies Yahoo answered for, and the symbols it didn't."""
        with self.loading:
            if self.kept is None:
                with closing(self.connect()) as con:
                    self.kept = {s: (at, json.loads(text)) for s, at, text in con.execute(f"SELECT symbol, at, figures FROM {self.table}")}
            now = time.time()
            wanted = [s for s in symbols if now - self.kept.get(s, (0,))[0] > KEEP_SECONDS and now - self.failed.get(s, 0) > RETRY_SECONDS]
            if wanted:
                self.download(wanted)
            found = {s: self.kept[s][1] for s in symbols if s in self.kept and now - self.kept[s][0] < OLD_SECONDS}
        return found, [s for s in symbols if s not in found]

    def download(self, symbols):
        gave_up = threading.Event()
        new = {}
        self.progress = (0, len(symbols))

        def read(symbol):
            try:
                if gave_up.is_set():
                    raise ConnectionError("Yahoo asked to slow down")
                new[symbol] = (time.time(), self.find(symbol))
                self.failed.pop(symbol, None)
            except Exception as e:
                if getattr(e, "code", None) == 429:
                    gave_up.set()
                self.failed[symbol] = time.time()

        try:
            with ThreadPoolExecutor(8) as pool:
                for done, _ in enumerate(pool.map(read, symbols), 1):
                    self.progress = (done, len(symbols))
        finally:
            self.progress = None
            self.kept.update(new)
            with closing(self.connect()) as con:
                con.execute("BEGIN")
                con.executemany(f"INSERT OR REPLACE INTO {self.table} VALUES (?, ?, ?)",
                                [(s, at, json.dumps(figures)) for s, (at, figures) in new.items()])
                con.execute("COMMIT")
        if len(new) < len(symbols):
            logging.getLogger("uvicorn.error").warning("Company figures: Yahoo didn't answer for %d of %d companies", len(symbols) - len(new), len(symbols))
