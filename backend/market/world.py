"""World indexes: the main stock indexes of the Americas, Europe and Asia Pacific, for the Market tab.

Three requests to Yahoo: one for the latest prices of all of them, and two for the closes of the past year.
"""
import logging
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from yfinance.data import YfData

from backend.common.shared import add_script, num
from backend.common.yahoo import Together, get_json
from backend.market.market import SPARK_STOCKS, SPARK_URL, changes
from backend.trails import markets as how, traced

KEEP_SECONDS = 5 * 60
POINTS = 60              # of each small line
QUOTE_URL = "https://query1.finance.yahoo.com/v7/finance/quote"
REGIONS = {    # region: {Yahoo's name: (what the page calls it, where it is)}
    "Americas": {
        "^GSPC": ("S&P 500", "United States"), "^IXIC": ("Nasdaq Composite", "United States"), "^DJI": ("Dow Jones", "United States"),
        "^RUT": ("Russell 2000", "United States"), "^GSPTSE": ("S&P/TSX", "Canada"), "^BVSP": ("Bovespa", "Brazil"), "^MXX": ("IPC", "Mexico")},
    "Europe": {
        "^STOXX": ("STOXX 600", "17 countries"), "^FTSE": ("FTSE 100", "United Kingdom"), "^GDAXI": ("DAX", "Germany"), "^FCHI": ("CAC 40", "France"),
        "^SSMI": ("SMI", "Switzerland"), "FTSEMIB.MI": ("FTSE MIB", "Italy"), "^IBEX": ("IBEX 35", "Spain"), "^AEX": ("AEX", "Netherlands")},
    "Asia Pacific": {
        "^N225": ("Nikkei 225", "Japan"), "000001.SS": ("Shanghai Composite", "China"), "^HSI": ("Hang Seng", "Hong Kong"), "^NSEI": ("Nifty 50", "India"),
        "^KS11": ("KOSPI", "South Korea"), "^TWII": ("TAIEX", "Taiwan"), "^AXJO": ("S&P/ASX 200", "Australia"), "^STI": ("Straits Times", "Singapore")},
}
SYMBOLS = [symbol for indexes in REGIONS.values() for symbol in indexes]

log = logging.getLogger("uvicorn.error")
answers = Together(KEEP_SECONDS)
router = APIRouter()
add_script(router, "market/world.js")


def fetch_quotes():
    """The latest price of each index, by symbol."""
    found = YfData().get_raw_json(QUOTE_URL, params={"symbols": ",".join(SYMBOLS)})    # yfinance has the key that Yahoo wants for this
    return {q["symbol"]: q for q in found["quoteResponse"]["result"]}


def fetch_past(symbols):
    """A year of closes as [(time, close)] by symbol, for up to SPARK_STOCKS indexes. A bit more than a year, so that the year has its first close."""
    found = get_json(f"{SPARK_URL}?symbols={quote(','.join(symbols))}&range=2y&interval=1d")
    return {s: list(zip(f.get("timestamp") or [], f.get("close") or [])) for s, f in found.items() if f}


def index_row(symbol, name, place, q, past):
    """What the page shows of one index, or None without a latest price. past: [(time, close)], oldest first."""
    price, move, at = (num(q.get(k)) for k in ("regularMarketPrice", "regularMarketChangePercent", "regularMarketTime"))
    if not price or price < 0 or at is None:
        return None
    ahead = (num(q.get("gmtOffSetMilliseconds")) or 0) / 1000
    day = lambda t: datetime.fromtimestamp(t + ahead, timezone.utc).date().isoformat()    # the date at the exchange
    today = day(at)
    closes = {day(t): c for t, c in past if num(c) and c > 0 and day(t) < today}
    closes[today] = price    # Yahoo's list of closes often lacks the newest one for hours
    row = {"symbol": symbol, "name": name, "place": place, "price": price, "at": at, "date": today, "open": q.get("marketState") == "REGULAR"}
    row.update(changes(closes))
    row["day"] = None if move is None else move / 100    # that list can also lack the day before, and then its last step covers two days
    year_ago = str(int(today[:4]) - 1) + today[4:]
    year = [c for d, c in closes.items() if d >= year_ago]
    enough = row["year"] is not None
    step = (len(year) - 1) / (POINTS - 1)
    row["line"] = [year[round(i * step)] for i in range(POINTS)] if enough and len(year) >= POINTS else []
    return row


def load():
    quotes = fetch_quotes()
    past, failed = {}, False
    for start in range(0, len(SYMBOLS), SPARK_STOCKS):
        try:
            past.update(fetch_past(SYMBOLS[start:start + SPARK_STOCKS]))
        except Exception as e:
            log.warning("World indexes: couldn't read past prices: %s", e)
            failed = True
    regions, missing = [], []
    for region, indexes in REGIONS.items():
        rows = []
        for symbol, (name, place) in indexes.items():
            row = index_row(symbol, name, place, quotes.get(symbol, {}), past.get(symbol, []))
            rows.append(row) if row else missing.append(name)
        regions.append({"name": region, "indexes": rows})
    if not any(r["indexes"] for r in regions):
        raise ValueError("no prices")
    return {"regions": regions, "missing": missing, "failed": failed}


@router.get("/api/world")
@traced(how.world)
def world():
    try:
        return answers.get("world", load)
    except Exception as e:
        log.warning("World indexes: %s", e)
        raise HTTPException(502, "Yahoo's index prices are unavailable, try again in a few minutes")
