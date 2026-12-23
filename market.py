"""Market dashboard: sectors, biggest moves, new highs and lows, breadth, volatility and mood.

Two sources, both from Yahoo and only read while the Market tab is open:
- its lists of US-listed stocks (about 18 requests), for everything that counts or ranks stocks
- daily prices of 11 sector funds, a few indexes and three other funds, for sectors, volatility and mood
"""
import json
import logging
import re
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from math import log, sqrt
from pathlib import Path
from statistics import mean, stdev
from threading import Lock
from urllib.parse import quote

import yfinance as yf
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from orders import is_open
from performance import MARKET_TIME
from screener import LIST_URL, MAX_PAGES, PAGE, last_session_end

KEEP_SECONDS = 10 * 60      # while the market is open, and before trying again after a failure
SECTOR_FUNDS = {
    "Technology": "XLK", "Communication Services": "XLC", "Consumer Cyclical": "XLY", "Consumer Defensive": "XLP",
    "Energy": "XLE", "Financial Services": "XLF", "Healthcare": "XLV", "Industrials": "XLI",
    "Basic Materials": "XLB", "Real Estate": "XLRE", "Utilities": "XLU",
}
SP500, VIX, VIX_3M, NASDAQ_VIX = "^GSPC", "^VIX", "^VIX3M", "^VXN"
STOCKS, EQUAL_WEIGHT, RISKY_BONDS, SAFE_BONDS = "SPY", "RSP", "HYG", "IEF"
PRICES = [*SECTOR_FUNDS.values(), SP500, VIX, VIX_3M, NASDAQ_VIX, STOCKS, EQUAL_WEIGHT, RISKY_BONDS, SAFE_BONDS]
FIELDS = ["symbol", "longName", "shortName", "currency", "marketCap", "regularMarketPrice", "regularMarketTime", "regularMarketChangePercent",
          "regularMarketDayHigh", "regularMarketDayLow", "fiftyTwoWeekHigh", "fiftyTwoWeekLow", "fiftyDayAverageChangePercent",
          "twoHundredDayAverageChangePercent", "firstTradeDateMilliseconds"]
SIZES = (0, 2, 10, 200)     # smallest market value, in billions of dollars
SPARK_URL = "https://query1.finance.yahoo.com/v8/finance/spark"
SPARK_STOCKS = 20           # the most Yahoo sends at once
COMPANIES = 60              # in a sector's heatmap. Smaller ones would be too small to see
MOVERS = 10
EXTREMES = 50               # new highs or lows listed. The counts cover all of them
YEAR_DAYS = 252             # trading days
MIN_SIGNALS = 3             # fewer than this say too little about the market's mood


# ------------------------------------------------------------------ data
def fetch_page(sector, start):
    url = f"{LIST_URL}?scrIds=ms_{sector.lower().replace(' ', '_')}&count={PAGE}&start={start}&fields={','.join(FIELDS)}"
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=20) as reply:
        result = json.load(reply)["finance"]["result"][0]
    return result["quotes"], int(result["total"])


def fetch_sector(sector):
    """One sector's stocks from Yahoo's list, by symbol."""
    quotes = {}
    for page in range(MAX_PAGES):
        rows, total = fetch_page(sector, page * PAGE)
        quotes.update((q["symbol"], q) for q in rows if q.get("symbol"))
        if not rows or (page + 1) * PAGE >= total:
            break
    if not quotes:
        raise ValueError(f"No stocks for {sector}")
    return {symbol: stock for symbol, q in quotes.items() if (stock := read_stock(q, sector))}


def read_stock(q, sector):
    """The figures this page needs, or None for a listing that isn't a company's ordinary shares."""
    needed = [q.get(k) for k in ("marketCap", "regularMarketPrice", "regularMarketTime", "regularMarketChangePercent")]
    # Preferred shares, bonds and closed-end funds have no market value in these lists
    if not all(isinstance(x, (int, float)) for x in needed) or not needed[0] or q.get("currency") != "USD":
        return None
    if re.search(r"-(P[A-Z]?|UN|WT|RI)$", q["symbol"]):
        return None
    cap, price, quoted, change = needed
    listed = q.get("firstTradeDateMilliseconds")
    year_old = listed is not None and quoted - listed / 1000 >= 365 * 86400    # a newer stock has no 1-year high yet
    high, low = q.get("fiftyTwoWeekHigh"), q.get("fiftyTwoWeekLow")
    day_high, day_low = q.get("regularMarketDayHigh"), q.get("regularMarketDayLow")
    return {
        "symbol": q["symbol"], "name": q.get("longName") or q.get("shortName") or q["symbol"], "sector": sector,
        "cap": cap / 1e9, "price": price, "change": change,
        "date": datetime.fromtimestamp(quoted, MARKET_TIME).date().isoformat(),
        # Yahoo's 1-year range already includes today, so touching its edge today means a new high or low
        "new_high": bool(year_old and high and day_high and day_high >= high),
        "new_low": bool(year_old and low and day_low and day_low <= low),
        "over_50": q.get("fiftyDayAverageChangePercent"), "over_200": q.get("twoHundredDayAverageChangePercent"),
    }


def fetch_prices(symbol):
    """Two years of daily closes as {date: close}, and the same with dividends added back."""
    data = yf.Ticker(symbol).history(period="2y", auto_adjust=False).dropna(subset=["Close"])
    if data.empty:
        raise ValueError(f"No prices for {symbol}")
    days = [d.strftime("%Y-%m-%d") for d in data.index]
    return {"close": dict(zip(days, data["Close"].tolist())), "total": dict(zip(days, data["Adj Close"].tolist()))}


def fetch_closes(symbols, span="2y"):
    """Daily closes for up to SPARK_STOCKS stocks, as {symbol: {date: close}}."""
    url = f"{SPARK_URL}?symbols={quote(','.join(symbols))}&range={span}&interval=1d"
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=20) as reply:
        found = json.load(reply)
    day = lambda t: datetime.fromtimestamp(t, MARKET_TIME).date().isoformat()
    closes = {s: {day(t): c for t, c in zip(f.get("timestamp") or [], f.get("close") or []) if c} for s, f in found.items() if f}
    return {s: c for s, c in closes.items() if c}


# ------------------------------------------------------------------ stocks
def latest_session(stocks):
    """The newest day that at least a quarter of the stocks have traded on. Just after the open, most still show the day before."""
    days = Counter(s["date"] for s in stocks)
    return max((d for d, n in days.items() if n >= len(stocks) / 4), default=None)


def count_moves(stocks):
    rising, falling = sum(s["change"] > 0 for s in stocks), sum(s["change"] < 0 for s in stocks)
    return {"rising": rising, "falling": falling, "flat": len(stocks) - rising - falling}


def share_above(stocks, key):
    known = [s[key] for s in stocks if s[key] is not None]
    return sum(x > 0 for x in known) / len(known) if known else None


def stock_summary(stocks, size):
    """Breadth, movers, and new highs and lows of the stocks worth at least `size` billion dollars."""
    day = latest_session(stocks)
    traded = [s for s in stocks if s["date"] == day and s["cap"] >= size]    # others haven't traded that day, so they have no move to show
    brief = lambda rows: [{k: s[k] for k in ("symbol", "name", "sector", "cap", "price", "change")} for s in rows]
    ranked = sorted(traded, key=lambda s: (-s["change"], s["symbol"]))
    by_size = sorted(traded, key=lambda s: (-s["cap"], s["symbol"]))
    highs, lows = [s for s in by_size if s["new_high"]], [s for s in by_size if s["new_low"]]
    return {
        "day": day, "count": len(traded), **count_moves(traded),
        "over_50": share_above(traded, "over_50"), "over_200": share_above(traded, "over_200"),
        "gainers": brief([s for s in ranked if s["change"] > 0][:MOVERS]),
        "losers": brief([s for s in reversed(ranked) if s["change"] < 0][:MOVERS]),
        "highs": brief(highs[:EXTREMES]), "highs_count": len(highs), "lows": brief(lows[:EXTREMES]), "lows_count": len(lows),
        "sectors": {sector: count_moves([s for s in traded if s["sector"] == sector]) for sector in SECTOR_FUNDS},
    }


def largest_companies(stocks):
    """The largest companies, once each. Every share class of a company comes with the value of the whole company."""
    kept = {}
    for s in sorted(stocks, key=lambda s: (-s["cap"], s["symbol"])):
        kept.setdefault(s["name"], s)
    return list(kept.values())[:COMPANIES]


# ------------------------------------------------------------------ prices
def months_before(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    for last in range(day.day, 0, -1):
        try:
            return date(year, month + 1, last)
        except ValueError:
            pass    # such as 31 June


def changes(closes):
    """Price change over each period up to the latest close, as a part of the earlier price. closes: {date: close}, oldest first."""
    days = list(closes)
    today = date.fromisoformat(days[-1])
    starts = {"week": today - timedelta(days=7), "month": months_before(today, 1), "quarter": months_before(today, 3),
              "ytd": date(today.year - 1, 12, 31), "year": months_before(today, 12)}
    found = {"day": days[-2] if len(days) > 1 else None}
    for name, start in starts.items():
        found[name] = max((d for d in days if d <= start.isoformat()), default=None)
    return {name: closes[days[-1]] / closes[d] - 1 if d else None for name, d in found.items()}


def sector_rows(prices):
    rows = [{"name": name, "fund": fund, "date": list(prices[fund]["close"])[-1], **changes(prices[fund]["close"])}
            for name, fund in SECTOR_FUNDS.items() if fund in prices]
    rows.sort(key=lambda r: -(r["day"] or 0))
    if SP500 in prices:
        rows.append({"name": "S&P 500", "fund": None, "date": list(prices[SP500]["close"])[-1], **changes(prices[SP500]["close"])})
    return rows


def rank(values):
    """Where the last value stands among all of them, from 0 (lowest) to 1 (highest)."""
    last, others = values[-1], values[:-1]
    return (sum(v < last for v in others) + sum(v == last for v in others) / 2) / len(others)


def volatility(prices):
    """How much the market moves and is expected to move, or None without the VIX."""
    if VIX not in prices:
        return None
    vix = list(prices[VIX]["close"].items())[-YEAR_DAYS:]
    levels = [v for _, v in vix]
    result = {"date": vix[-1][0], "vix": levels[-1], "change": levels[-1] - levels[-2] if len(levels) > 1 else None,
              "rank": rank(levels) if len(levels) > 100 else None, "daily": levels[-1] / sqrt(YEAR_DAYS),
              "history": [{"time": d, "value": v} for d, v in vix], "vix_3m": None, "nasdaq": None, "actual": None}
    for name, symbol in (("vix_3m", VIX_3M), ("nasdaq", NASDAQ_VIX)):
        if symbol in prices:
            result[name] = list(prices[symbol]["close"].values())[-1]
    if SP500 in prices:
        closes = list(prices[SP500]["close"].values())[-21:]
        result["actual"] = stdev(log(b / a) for a, b in zip(closes, closes[1:])) * sqrt(YEAR_DAYS) * 100
    return result


def mood(prices):
    """The app's own mood score from 0 (fear) to 100 (greed), or None with too few signals.

    Each signal is ranked against its own past year, so 50 is an ordinary day for it. The score is their plain average.
    """
    if STOCKS not in prices:
        return None
    # Only days that every source has, because the VIX also gets values on some days without stock trading
    used = [s for s in (STOCKS, SP500, VIX, EQUAL_WEIGHT, RISKY_BONDS, SAFE_BONDS) if s in prices]
    days = sorted(set.intersection(*(set(prices[s]["close"]) for s in used)))
    series = {s: [prices[s]["total"][d] for d in days] for s in used}

    def over_average(symbol, length):
        v = series[symbol]
        return [v[i] / mean(v[i - length + 1:i + 1]) - 1 for i in range(length - 1, len(v))]

    def lead(symbol, other):
        """How much more one gained than the other over 20 trading days."""
        a, b = series[symbol], series[other]
        return [a[i] / a[i - 20] - b[i] / b[i - 20] for i in range(20, len(a))]

    signals = [
        ("trend", [SP500], lambda: over_average(SP500, 125), 1),
        ("vix", [VIX], lambda: over_average(VIX, 50), -1),    # a high VIX is a sign of fear
        ("bonds", [STOCKS, SAFE_BONDS], lambda: lead(STOCKS, SAFE_BONDS), 1),
        ("junk", [RISKY_BONDS, SAFE_BONDS], lambda: lead(RISKY_BONDS, SAFE_BONDS), 1),
        ("broad", [EQUAL_WEIGHT, STOCKS], lambda: lead(EQUAL_WEIGHT, STOCKS), 1),
    ]
    found, past = [], {5: [], 21: []}
    for key, needs, work, sign in signals:
        if not all(s in used for s in needs):
            continue
        values = [sign * v for v in work()]
        if len(values) < YEAR_DAYS + max(past):
            continue
        found.append({"key": key, "value": sign * values[-1], "score": rank(values[-YEAR_DAYS:]) * 100})
        for ago, scores in past.items():
            scores.append(rank(values[-YEAR_DAYS - ago:-ago]) * 100)
    if len(found) < MIN_SIGNALS:
        return None
    return {"date": days[-1], "score": mean(s["score"] for s in found), "week_ago": mean(past[5]), "month_ago": mean(past[21]),
            "signals": found, "of": len(signals)}


# ------------------------------------------------------------------ page
class Market:
    def __init__(self):
        self.loading = Lock()    # two open tabs share one round of downloads
        self.found = {"stocks": {}, "prices": {}}      # what -> {sector or symbol: its last successful download}
        self.failed = {"stocks": [], "prices": []}
        self.tried = 0
        self.companies = {}    # sector -> its heatmap, until the stock lists are read again
        self.router = APIRouter()
        self.router.add_api_route("/market.js", self.script, methods=["GET"])
        self.router.add_api_route("/api/market", self.overview, methods=["GET"])
        self.router.add_api_route("/api/market/companies", self.sector_companies, methods=["GET"])

    def due(self, now):
        if now - self.tried < KEEP_SECONDS:
            return False
        return is_open(now) or self.tried < last_session_end(now) or any(self.failed.values())

    def load(self):
        def attempt(job):
            what, fetch, name = job
            try:
                return fetch(name)
            except Exception as e:
                logging.getLogger("uvicorn.error").warning("Market: couldn't read %s: %s", name, e)
                return None

        jobs = [("stocks", fetch_sector, s) for s in SECTOR_FUNDS] + [("prices", fetch_prices, s) for s in PRICES]
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(attempt, jobs))
        self.failed = {"stocks": [], "prices": []}
        for (what, _, name), result in zip(jobs, results):
            if result:
                self.found[what][name] = result
            else:
                self.failed[what].append(name)
                self.found[what].pop(name, None)    # old prices next to new ones would look like today's
        self.tried = time.time()
        self.companies = {}

    def script(self):
        return FileResponse(Path(__file__).parent / "market.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    def overview(self, size: int = 2):
        if size not in SIZES:
            raise HTTPException(400, "Unknown company size")
        with self.loading:
            if self.due(time.time()):
                self.load()
            lists, prices, failed, at = dict(self.found["stocks"]), dict(self.found["prices"]), self.failed, self.tried
        if not lists and not prices:
            raise HTTPException(502, "Yahoo's market data is unavailable, try again in 10 minutes")
        # A few stocks are in two sectors' lists, and this keeps one of each
        stocks = list({symbol: s for found in lists.values() for symbol, s in found.items()}.values())
        return {"at": at, "open": is_open(time.time()), "size": size, "stocks": stock_summary(stocks, size) if stocks else None,
                "sectors": sector_rows(prices), "volatility": volatility(prices), "mood": mood(prices),
                "failed": {"stocks": failed["stocks"], "prices": failed["prices"]}}

    def sector_companies(self, sector: str):
        """The largest companies of one sector, with their price change over each period."""
        if sector not in SECTOR_FUNDS:
            raise HTTPException(400, "Unknown sector")
        with self.loading:
            if self.due(time.time()):
                self.load()
            if sector in self.companies:
                return self.companies[sector]
            if sector not in self.found["stocks"]:
                raise HTTPException(502, f"Yahoo's list of {sector} stocks is unavailable, try again in 10 minutes")
            stocks = list(self.found["stocks"][sector].values())
            session = latest_session([s for found in self.found["stocks"].values() for s in found.values()])
            companies = largest_companies(stocks)
            symbols = [s["symbol"] for s in companies]
            closes, failed = {}, False
            for start in range(0, len(symbols), SPARK_STOCKS):
                try:
                    closes.update(fetch_closes(symbols[start:start + SPARK_STOCKS]))
                except Exception as e:
                    logging.getLogger("uvicorn.error").warning("Market: couldn't read past prices of %s stocks: %s", sector, e)
                    failed = True
            rows = []
            for s in companies:
                past = changes(closes[s["symbol"]]) if s["symbol"] in closes else {}
                rows.append({**{k: s[k] for k in ("symbol", "name", "cap", "price")},
                             **{k: past.get(k) for k in ("week", "month", "quarter", "ytd", "year")},
                             # From the same list as the biggest moves, so that both show the same number
                             "day": s["change"] / 100 if s["date"] == session else None})
            result = {"sector": sector, "fund": SECTOR_FUNDS[sector], "companies": rows, "count": len(stocks), "failed": failed}
            if not failed:
                self.companies[sector] = result
            return result
