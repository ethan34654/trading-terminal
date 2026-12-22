"""Stock screener: filters you set, run over Yahoo's lists of US-listed stocks, with alerts when a new stock passes a saved screen.

Yahoo's sector lists give up to 250 stocks per request, with the figures the filters use, so the whole round takes about
20 requests. A background thread repeats it every 30 minutes of market hours, but only once a screen is saved.
Sales growth, margins and debt aren't in those lists. figures.py reads them per company, only for stocks that pass the other filters.

A figure Yahoo doesn't have is never guessed: the stock is listed as one that couldn't be judged. Alerts compare a stock
with the last time it could be judged, so a gap in Yahoo's data doesn't turn into a "new" match.
"""
import json
import logging
import re
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator, model_validator

from figures import NEVER, Figures
from orders import CLOSES, is_open
from performance import MARKET_TIME

LIST_URL = "https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved"
PAGE = 250              # the most Yahoo sends at once
MAX_PAGES = 12          # per sector. The longest list has 5
SECTORS = ["Basic Materials", "Communication Services", "Consumer Cyclical", "Consumer Defensive", "Energy",
           "Financial Services", "Healthcare", "Industrials", "Real Estate", "Technology", "Utilities"]
FIELDS = ["symbol", "longName", "shortName", "currency", "financialCurrency", "marketCap", "regularMarketPrice", "regularMarketTime",
          "firstTradeDateMilliseconds", "trailingPE", "epsTrailingTwelveMonths", "forwardPE", "epsForward", "bookValue", "priceToBook",
          "dividendYield", "dividendRate", "trailingAnnualDividendYield", "fiftyTwoWeekChangePercent",
          "fiftyTwoWeekHighChangePercent", "twoHundredDayAverageChangePercent", "averageDailyVolume3Month"]

CHECK_SECONDS = 30 * 60
RETRY_SECONDS = 15 * 60         # after a failed download, so a Yahoo outage isn't hammered
LATE_SECONDS = 30 * 60          # the last check of a day waits this long after the close, for prices that arrive late
OLD_PRICE_SECONDS = 10 * 86400
REPEAT_SECONDS = 86400          # a stock that keeps crossing a limit is announced once a day per screen
SCREEN_LIMIT = 10
SHOWN = 200                     # stocks per list on the page. The counts cover all of them
ALERTS_SHOWN = 50

# key: (label, unit, what it means)
METRICS = {
    "cap": ("Market value", "$ billion", "Price times the number of shares"),
    "price": ("Price", "$", "Yahoo's lists only include stocks above $5"),
    "volume": ("Traded per day", "$ million", "Average daily shares over 3 months, times the price"),
    "pe": ("P/E", "", "Price divided by the past year's profit per share. A company with a loss never passes"),
    "forward_pe": ("Forward P/E", "", "Price divided by analysts' profit forecast. An expected loss never passes"),
    "pb": ("Price to book", "", "Price divided by what the company owns minus what it owes, per share. Only for companies that report in US dollars"),
    "roe": ("Return on equity", "%", "The past year's profit as a part of what shareholders own. Only for companies that report in US dollars"),
    "growth": ("Sales growth", "%", "The latest quarter's sales against the same quarter a year earlier"),
    "margin": ("Profit margin", "%", "The part of the past year's sales kept as profit"),
    "debt_equity": ("Debt to equity", "", "Debt divided by what the company owns minus what it owes. 1 means as much debt as equity. Banks and insurers usually have a lot"),
    "cash_margin": ("Free cash flow", "% of sales", "Cash left over the past year after running the business and investing in it. At least 0 means it didn't spend more than it brought in. Says little about banks and insurers"),
    "dividend": ("Dividend yield", "%", "Yearly dividend at the current rate, as a part of the price. 0 means none"),
    "year": ("Change over a year", "%", "Price only, without dividends"),
    "high": ("Distance from 1-year high", "%", "0 is at the high, and -20 is 20% below it"),
    "average": ("Distance from 200-day average", "%", "Above 0 means the price is over its average"),
}
FROM_STATEMENTS = ["growth", "margin", "debt_equity", "cash_margin"]    # one request per company, so they are looked up last


class Limits(BaseModel):
    min: float | None = Field(None, allow_inf_nan=False)
    max: float | None = Field(None, allow_inf_nan=False)

    @model_validator(mode="after")
    def in_order(self):
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("The lowest value is above the highest")
        return self


class Rules(BaseModel):
    sectors: list[str] = []     # empty means all
    filters: dict[str, Limits] = {}

    @field_validator("sectors")
    @classmethod
    def known_sectors(cls, sectors):
        if set(sectors) - set(SECTORS):
            raise ValueError("Unknown sector")
        return [s for s in SECTORS if s in sectors]

    @field_validator("filters")
    @classmethod
    def known_filters(cls, filters):
        if set(filters) - set(METRICS):
            raise ValueError("Unknown filter")
        return {k: filters[k] for k in METRICS if k in filters and (filters[k].min is not None or filters[k].max is not None)}


class Screen(BaseModel):
    name: str = Field(max_length=60)
    rules: Rules

    @field_validator("name")
    @classmethod
    def tidy(cls, name):
        return " ".join(name.split())


class Seen(BaseModel):
    up_to: int


# ------------------------------------------------------------------ data
def num(x):
    return float(x) if isinstance(x, (int, float)) and abs(x) < float("inf") else None    # also turns NaN into None


def figures(q, now):
    """A stock's value for each filter: a number, NEVER, or None where Yahoo has no usable figure."""
    price, quoted = num(q.get("regularMarketPrice")), num(q.get("regularMarketTime"))
    if not price or not quoted or now - quoted > OLD_PRICE_SECONDS or q.get("currency") != "USD":
        return dict.fromkeys(METRICS)
    eps, eps_next, book = num(q.get("epsTrailingTwelveMonths")), num(q.get("epsForward")), num(q.get("bookValue"))
    pb, volume = num(q.get("priceToBook")), num(q.get("averageDailyVolume3Month"))
    # Foreign companies' book value comes in their own currency, and Berkshire's B shares get the book value of an A share
    if q.get("financialCurrency") != "USD" or not book or pb is None or 0 <= pb < 0.05:
        pb = roe = None
    elif book < 0:
        pb = roe = NEVER
    else:
        roe = None if eps is None else eps / book * 100

    rate, paid = num(q.get("dividendRate")), num(q.get("trailingAnnualDividendYield"))
    if num(q.get("dividendYield")) is None and rate is None:
        dividend = None
    elif not rate and paid:
        dividend = None    # paid over the past year but no current rate, so it may have stopped or Yahoo may be behind
    else:
        dividend = (rate or 0) / price * 100

    listed = num(q.get("firstTradeDateMilliseconds"))
    days = (now - listed / 1000) / 86400 if listed is not None else 0
    percent = lambda key, scale=1: None if num(q.get(key)) is None else num(q.get(key)) * scale
    return {
        "cap": (num(q.get("marketCap")) or 0) / 1e9 or None,    # Yahoo sends 0 when it doesn't know
        "price": price,
        "volume": volume * price / 1e6 if volume is not None else None,
        "pe": NEVER if eps is not None and eps <= 0 else num(q.get("trailingPE")),
        "forward_pe": NEVER if eps_next is not None and eps_next <= 0 else num(q.get("forwardPE")),
        "pb": pb, "roe": roe, "dividend": dividend,
        # For a newer stock, Yahoo measures these from its first day instead
        "year": percent("fiftyTwoWeekChangePercent") if days >= 365 else None,
        "high": percent("fiftyTwoWeekHighChangePercent", 100),
        "average": percent("twoHundredDayAverageChangePercent", 100) if days >= 295 else None,    # 200 trading days
    }


def fetch_page(sector, start):
    url = (f"{LIST_URL}?scrIds=ms_{sector.lower().replace(' ', '_')}&count={PAGE}&start={start}"
           f"&fields={','.join(FIELDS)}")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=20) as reply:
        result = json.load(reply)["finance"]["result"][0]
    return result["quotes"], int(result["total"])


def fetch_sector(sector):
    """One sector's stocks as {symbol: stock}, and how many of Yahoo's list are missing from it."""
    quotes = {}
    # The order can shift between two pages, and then a stock is sent twice and another one not at all. A second read finds most.
    for _ in range(2):
        for page in range(MAX_PAGES):
            rows, total = fetch_page(sector, page * PAGE)
            quotes.update((q["symbol"], q) for q in rows if q.get("symbol"))
            if not rows or (page + 1) * PAGE >= total:
                break
        if len(quotes) >= total:
            break
    if not quotes:
        raise ValueError(f"No stocks for {sector}")
    now = time.time()
    stocks = {}
    for symbol, q in quotes.items():
        if re.search(r"-(P[A-Z]?|UN|WT|RI)$", symbol):
            continue    # preferred shares, units, warrants and rights, some of which Yahoo lists with the ordinary shares' figures
        stocks[symbol] = {"symbol": symbol, "name": q.get("longName") or q.get("shortName") or symbol, "sector": sector,
                          **dict.fromkeys(METRICS), **figures(q, now)}
    return stocks, max(0, total - len(quotes))


# ------------------------------------------------------------------ rules
def judge(stock, rules):
    """True or False, or None with the missing figures if they decide it."""
    if rules.sectors and stock["sector"] not in rules.sectors:
        return False, []
    missing = []
    for key, limits in rules.filters.items():
        value = stock[key]
        if value is None:
            missing.append(key)
        elif value == NEVER or (limits.min is not None and value < limits.min) or (limits.max is not None and value > limits.max):
            return False, []
    return (None, missing) if missing else (True, [])


def compare(stocks, rules, state, known):
    """The stocks that newly pass, and every stock's latest known result.

    state: {symbol: True, False, or None if it could never be judged}
    known: sectors whose whole list was read before, so a stock that isn't in state is new to the list
    """
    new, after = [], dict(state)
    for symbol, stock in stocks.items():
        passed, _ = judge(stock, rules)
        if passed is None:
            after.setdefault(symbol, None)
            continue
        if passed and (state[symbol] is False if symbol in state else stock["sector"] in known):
            new.append(stock)
        after[symbol] = passed
    return new, after


def last_session_end(now):
    """When the prices of the latest finished weekday had all arrived, in seconds."""
    day = datetime.fromtimestamp(now, MARKET_TIME).replace(hour=0, minute=0, second=0, microsecond=0)
    while True:
        end = (day + timedelta(minutes=CLOSES)).timestamp() + LATE_SECONDS
        if day.weekday() < 5 and end <= now:
            return end
        day -= timedelta(days=1)


class Screener:
    def __init__(self, connect):
        self.connect_trades = connect
        self.figures = Figures(connect)
        self.loading = threading.Lock()    # one round of downloads at a time, and one comparison with the saved screens
        self.stopping = threading.Event()
        self.lists = {}         # sector -> {"stocks", "short", "at"} from its last successful download
        self.failed = []        # sectors that the last round couldn't read
        self.tried = 0          # when the last round finished
        self.busy = False
        self.problem = ""
        self.router = APIRouter(lifespan=self.lifespan)
        for path, method, work in [
            ("/screener.js", "GET", self.script), ("/api/screener", "GET", self.overview), ("/api/screener/run", "POST", self.run_once),
            ("/api/screener/seen", "POST", self.seen), ("/api/screener/screens", "POST", self.create),
            ("/api/screener/screens/{screen_id}", "PUT", self.change), ("/api/screener/screens/{screen_id}", "DELETE", self.delete),
        ]:
            self.router.add_api_route(path, work, methods=[method])

    def connect(self):
        con = self.connect_trades()
        # state and known are what compare() needs from the previous check
        con.execute(
            "CREATE TABLE IF NOT EXISTS screens ("
            "id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE, rules TEXT, created REAL,"
            "checked REAL, state TEXT DEFAULT '{}', known TEXT DEFAULT '[]')"
        )
        con.execute(
            "CREATE TABLE IF NOT EXISTS screen_alerts ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, screen_id INTEGER, symbol TEXT, name TEXT, at REAL, price REAL, seen INTEGER DEFAULT 0)"
        )
        return con

    # Downloads and checks. Call these with self.loading held.

    def due(self, now):
        if not self.lists or self.failed:
            return now - self.tried >= RETRY_SECONDS
        if is_open(now):
            return now - self.tried >= CHECK_SECONDS
        return self.tried < last_session_end(now)

    def load(self):
        self.busy = True
        try:
            gave_up = threading.Event()

            def read(sector):
                if gave_up.is_set():
                    return None
                try:
                    stocks, short = fetch_sector(sector)
                    return {"stocks": stocks, "short": short, "at": time.time()}
                except Exception as e:
                    if getattr(e, "code", None) == 429:
                        gave_up.set()    # Yahoo asks to slow down
                    logging.getLogger("uvicorn.error").warning("Screener: couldn't read Yahoo's %s list: %s", sector, e)
                    return None

            with ThreadPoolExecutor(3) as pool:
                read_now = dict(zip(SECTORS, pool.map(read, SECTORS)))
            self.failed = [s for s, found in read_now.items() if not found]
            self.lists.update({s: found for s, found in read_now.items() if found})
        finally:
            self.tried = time.time()
            self.busy = False

    def stocks(self):
        return {symbol: stock for found in self.lists.values() for symbol, stock in found["stocks"].items()}

    def add_figures(self, stocks, rules):
        """The same stocks, with the figures from financial statements that these rules need, and how many Yahoo didn't answer for.

        Only stocks that pass every other filter are looked up. The others fail whatever these figures are.
        """
        needed = [k for k in FROM_STATEMENTS if k in rules.filters]
        if not needed:
            return stocks, 0
        others = Rules(sectors=rules.sectors, filters={k: v for k, v in rules.filters.items() if k not in needed})
        found, failed = self.figures.get([symbol for symbol, stock in stocks.items() if judge(stock, others)[0] is not False])
        return {symbol: {**stock, **{k: found[symbol][k] for k in FROM_STATEMENTS}} if symbol in found else stock
                for symbol, stock in stocks.items()}, len(failed)

    def compare_saved(self):
        """Compares every saved screen with its previous check, and saves an alert for each stock that newly passes."""
        read = [s for s in self.lists if s not in self.failed]
        if not read:
            return
        stocks = {k: v for k, v in self.stocks().items() if v["sector"] in read}
        now = time.time()
        with closing(self.connect()) as con:
            # Downloads come before the transaction, so that trades can still be saved meanwhile
            ready = {text: self.add_figures(stocks, Rules.model_validate_json(text))[0]
                     for (text,) in con.execute("SELECT DISTINCT rules FROM screens").fetchall()}
            con.execute("BEGIN IMMEDIATE")
            for screen_id, rules, state, known in con.execute("SELECT id, rules, state, known FROM screens").fetchall():
                known = set(json.loads(known))
                new, state = compare(ready[rules], Rules.model_validate_json(rules), json.loads(state), known)
                recent = {s for (s,) in con.execute("SELECT symbol FROM screen_alerts WHERE screen_id = ? AND at > ?",
                                                    (screen_id, now - REPEAT_SECONDS))}
                con.executemany("INSERT INTO screen_alerts (screen_id, symbol, name, at, price) VALUES (?, ?, ?, ?, ?)",
                                [(screen_id, s["symbol"], s["name"], now, s["price"]) for s in new if s["symbol"] not in recent])
                known |= {s for s in read if not self.lists[s]["short"]}
                con.execute("UPDATE screens SET state = ?, known = ?, checked = ? WHERE id = ?",
                            (json.dumps(state), json.dumps(sorted(known)), now, screen_id))
            con.execute("COMMIT")

    def refresh_if_due(self):
        if self.due(time.time()):
            self.load()
            self.compare_saved()

    @asynccontextmanager
    async def lifespan(self, app):
        self.stopping.clear()
        threading.Thread(target=self.watch, daemon=True).start()
        yield
        self.stopping.set()

    def watch(self):
        while not self.stopping.is_set():
            try:
                with closing(self.connect()) as con:
                    saved = con.execute("SELECT COUNT(*) FROM screens").fetchone()[0]
                if saved:
                    with self.loading:
                        self.refresh_if_due()
                self.problem = ""
            except Exception:
                logging.getLogger("uvicorn.error").exception("Checking the saved screens failed")
                self.problem = "Something went wrong in the last check. The terminal window has the details."
            self.stopping.wait(60)

    # Requests from the page

    def script(self):
        return FileResponse(Path(__file__).parent / "screener.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    def coverage(self):
        """Which stocks the figures on the page cover, and when they were read."""
        lists = dict(self.lists)
        return {
            "stocks": sum(len(found["stocks"]) for found in lists.values()), "short": sum(found["short"] for found in lists.values()),
            "at": min((found["at"] for s, found in lists.items() if s not in self.failed), default=None),
            "failed": [{"sector": s, "at": lists[s]["at"] if s in lists else None} for s in self.failed],
        }

    def overview(self):
        """Everything the page polls for. Reads nothing from Yahoo."""
        with closing(self.connect()) as con:
            saved = con.execute("SELECT id, name, rules, checked, state FROM screens ORDER BY id").fetchall()
            alerts = con.execute("SELECT id, screen_id, symbol, name, at, price, seen FROM screen_alerts ORDER BY id DESC LIMIT ?",
                                 (ALERTS_SHOWN,)).fetchall()
            unseen = con.execute("SELECT COUNT(*) FROM screen_alerts WHERE NOT seen").fetchone()[0]
        states = {row[0]: json.loads(row[4]) for row in saved}
        names = {row[0]: row[1] for row in saved}
        return {
            "metrics": [{"key": k, "label": label, "unit": unit, "help": text} for k, (label, unit, text) in METRICS.items()],
            "sectors": SECTORS,
            "screens": [{"id": i, "name": name, "rules": json.loads(rules), "checked": checked,
                         "passing": sum(v is True for v in states[i].values())} for i, name, rules, checked, _ in saved],
            "alerts": [{"id": i, "screen_id": screen, "screen": names[screen], "symbol": symbol, "name": name, "at": at, "price": price,
                        "seen": bool(seen), "passes": states[screen].get(symbol) is True} for i, screen, symbol, name, at, price, seen in alerts],
            "unseen": unseen, "busy": self.busy, "problem": self.problem, "open": is_open(time.time()),
            "reading": self.figures.progress, "coverage": self.coverage(),
        }

    def run_once(self, rules: Rules):
        with self.loading:
            self.refresh_if_due()
            stocks, no_answer = self.add_figures(self.stocks(), rules)
            coverage = {**self.coverage(), "no_answer": no_answer}
        if not stocks:
            raise HTTPException(502, "Yahoo's stock lists are unavailable, try again in 15 minutes")
        passed, unclear = [], []
        for stock in stocks.values():
            result, missing = judge(stock, rules)
            if result:
                passed.append(stock)
            elif result is None:
                unclear.append({**stock, "missing": missing})
        for found in (passed, unclear):
            found.sort(key=lambda s: (-(s["cap"] or 0), s["symbol"]))
        return {"passed": passed[:SHOWN], "passed_count": len(passed), "unclear": unclear[:SHOWN], "unclear_count": len(unclear),
                "rules": rules, "coverage": coverage}

    def save(self, screen, screen_id=None):
        """Saves a screen. The stocks that pass it now are its starting point, so they don't cause alerts."""
        if not screen.name:
            raise HTTPException(400, "Give the screen a name")
        if not screen.rules.filters and not screen.rules.sectors:
            raise HTTPException(400, "Set at least one filter first")
        rules = screen.rules.model_dump_json()
        with self.loading:
            self.refresh_if_due()
            with closing(self.connect()) as con:
                con.execute("BEGIN IMMEDIATE")
                if con.execute("SELECT 1 FROM screens WHERE name = ? AND id IS NOT ?", (screen.name, screen_id)).fetchone():
                    raise HTTPException(400, f"You already have a screen called {screen.name}")
                if screen_id is None:
                    if con.execute("SELECT COUNT(*) FROM screens").fetchone()[0] >= SCREEN_LIMIT:
                        raise HTTPException(400, f"You can save up to {SCREEN_LIMIT} screens. Delete one first.")
                    screen_id = con.execute("INSERT INTO screens (name, rules, created) VALUES (?, ?, ?)",
                                            (screen.name, rules, time.time())).lastrowid
                else:
                    old = con.execute("SELECT rules FROM screens WHERE id = ?", (screen_id,)).fetchone()
                    if not old:
                        raise HTTPException(404, "That screen was deleted")
                    con.execute("UPDATE screens SET name = ? WHERE id = ?", (screen.name, screen_id))
                    if old[0] != rules:    # other filters pass other stocks, which isn't news about those stocks
                        con.execute("UPDATE screens SET rules = ?, state = '{}', known = '[]', checked = NULL WHERE id = ?", (rules, screen_id))
                con.execute("COMMIT")
            self.compare_saved()
        return {"id": screen_id, "name": screen.name}

    def create(self, screen: Screen):
        return self.save(screen)

    def change(self, screen_id: int, screen: Screen):
        return self.save(screen, screen_id)

    def delete(self, screen_id: int):
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("DELETE FROM screen_alerts WHERE screen_id = ?", (screen_id,))
            con.execute("DELETE FROM screens WHERE id = ?", (screen_id,))
            con.execute("COMMIT")
        return {"id": screen_id}

    def seen(self, seen: Seen):
        with closing(self.connect()) as con:
            con.execute("UPDATE screen_alerts SET seen = 1 WHERE id <= ?", (seen.up_to,))
        return {}
