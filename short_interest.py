"""Short interest: how many shares are sold short, how long they would take to buy back, and how that changed over the years.

Exchanges collect every broker's short positions twice a month. FINRA publishes them for all US stocks, free and without a key.
Yahoo's two latest reports stand in when FINRA doesn't answer. Borrow fees come from one broker's public list, and nothing is
estimated when that list doesn't have a stock.
"""
import csv
import io
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from ftplib import FTP
from pathlib import Path
from urllib.request import Request, urlopen

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from currencies import currency_of
from stock import company
from suggest import num
from upcoming import remember

FINRA = "https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest"
AGENT = "trading-terminal research client"
TIMEOUT = 20
MAX_REPORTS = 1000           # FINRA's own limit is higher. There are 24 a year
REPORT_SECONDS = 6 * 3600    # reports come out twice a month
# Interactive Brokers describes this public list at https://ibkb.interactivebrokers.com/article/2024
FEE_HOST, FEE_USER, FEE_FILE = "ftp2.interactivebrokers.com", "shortstock", "usa.txt"
FEE_SECONDS = 3600

# From where a figure counts as a sign of a possible squeeze. Common rules of thumb, not proven limits.
CROWDED, SLOW, PRICEY = 0.20, 5, 0.10    # part of the float short, days to cover, borrow fee a year
RISING, CLIMBING, BUSY = 0.10, 0.10, 1.5    # more shares short than last report, price in a month, trading against normal


# ------------------------------------------------------------------ reports
def finra_symbol(symbol):
    """BRK-B is BRKB at FINRA. A dot stays, because it marks another country's exchange, and FINRA has none of those."""
    return re.sub(r"-([A-Z])$", r"\1", symbol)


def fetch_finra(symbol):
    """FINRA's reports for one stock, oldest first, in the shares of their own day."""
    body = {"limit": MAX_REPORTS, "compareFilters": [{"compareType": "EQUAL", "fieldName": "symbolCode", "fieldValue": finra_symbol(symbol)}]}
    request = Request(FINRA, json.dumps(body).encode(), {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": AGENT})
    with urlopen(request, timeout=TIMEOUT) as reply:
        text = reply.read()
    return read_finra(json.loads(text) if text.strip() else [])    # an empty reply means it has no such stock


def read_finra(rows):
    found = {}
    for r in rows:
        short, day = num(r.get("currentShortPositionQuantity")), r.get("settlementDate")
        if short is not None and day:
            found[day[:10]] = {"date": day[:10], "short": short, "volume": num(r.get("averageDailyVolumeQuantity")) or None}
    return [found[d] for d in sorted(found)]


def from_yahoo(info):
    """The latest report and the one a month before, which is all Yahoo has. Already in today's shares."""
    day = lambda key: datetime.fromtimestamp(info[key], timezone.utc).strftime("%Y-%m-%d") if num(info.get(key)) else None
    found = []
    for when, shares, days in (("sharesShortPreviousMonthDate", "sharesShortPriorMonth", None), ("dateShortInterest", "sharesShort", "shortRatio")):
        short, date = num(info.get(shares)), day(when)
        if short is not None and date:
            ratio = num(info.get(days)) if days else None
            found.append({"date": date, "short": short, "volume": short / ratio if ratio else None})
    return found


def in_todays_shares(reports, splits):
    """splits: [(date, new shares per old share), ...]"""
    result = []
    for r in reports:
        ratio = 1
        for day, new in splits:
            if day > r["date"]:
                ratio *= new
        result.append({**r, "short": r["short"] * ratio, "volume": r["volume"] and r["volume"] * ratio})
    return result


def history(reports, floating, closes):
    """Adds the part of today's float, days to cover, change and price to each report. closes: [(date, price), ...], oldest first."""
    rows, before, at, price = [], None, 0, None
    for r in reports:
        while at < len(closes) and closes[at][0] <= r["date"]:
            price = closes[at][1]
            at += 1
        rows.append({"date": r["date"], "short": r["short"], "percent": r["short"] / floating if floating else None,
                     "days": r["short"] / r["volume"] if r["volume"] else None, "change": r["short"] / before - 1 if before else None, "price": price})
        before = r["short"]
    return rows


# ------------------------------------------------------------------ borrow fee
def fetch_fees():
    """{symbol: {fee, available, more}} for US stocks, and when the broker made the list."""
    parts = []
    with FTP(FEE_HOST, timeout=TIMEOUT) as ftp:
        ftp.login(FEE_USER, "")
        ftp.retrbinary(f"RETR {FEE_FILE}", parts.append)
    return read_fees(b"".join(parts).decode("utf-8", "replace"))


def read_fees(text):
    """Finds columns by their names, so a changed file gives an error and never a wrong fee."""
    made, columns, found = None, None, {}
    for row in csv.reader(io.StringIO(text), delimiter="|", quoting=csv.QUOTE_NONE):
        if row and row[0] == "#BOF":
            made = " ".join(row[1:3]).strip() or None
        elif row and row[0] == "#SYM":
            names = [name.lstrip("#").strip().upper() for name in row]
            columns = [names.index(name) for name in ("SYM", "CUR", "FEERATE", "AVAILABLE")]    # ValueError if one is gone
        elif row and not row[0].startswith("#"):
            if columns is None:
                break
            if len(row) <= max(columns):
                continue
            symbol, currency, fee, available = (row[i].strip() for i in columns)
            fee = num(fee)
            if currency == "USD" and fee is not None:
                found[symbol] = {"fee": fee / 100, "available": num(available.lstrip(">")), "more": available.startswith(">")}
    if not found:
        raise ValueError("not the list this expects")
    return {"made": made, "fees": found}


def borrow_fee(symbol):
    """fee is a fraction a year, or None with the reason in missing."""
    listed, checked = remember(("borrow fees",), fetch_fees, FEE_SECONDS)
    if not listed:
        return {"fee": None, "missing": "The broker's public list can't be reached right now, and no other free source is reliable enough to show"}
    hit = listed["fees"].get(symbol.replace("-", " "))    # share classes are written as BRK B
    if not hit:
        return {"fee": None, "missing": "It isn't on the broker's public list, which can mean it has no shares to lend"}
    return {**hit, "missing": None, "made": listed["made"], "downloaded": datetime.fromtimestamp(checked, timezone.utc).isoformat()}


# ------------------------------------------------------------------ squeeze signs
def signs(row, closes, volumes, fee=None):
    """What could set off or feed a short squeeze. met is None when the figure isn't known. row: the latest of history()."""
    month = closes[-1] / closes[-22] - 1 if len(closes) > 21 else None
    normal = sum(volumes[-68:-5]) / 63 if len(volumes) >= 68 else None
    busy = sum(volumes[-5:]) / 5 / normal if normal else None
    found = [
        ("crowded", "pressure", row["percent"], CROWDED), ("slow", "pressure", row["days"], SLOW), ("fee", "pressure", fee, PRICEY),
        ("rising", "pressure", row["change"], RISING), ("climbing", "trigger", month, CLIMBING), ("busy", "trigger", busy, BUSY),
    ]
    return [{"key": key, "group": group, "value": value, "limit": limit, "met": None if value is None else value >= limit} for key, group, value, limit in found]


def rank(rows):
    """The part of past reports with fewer shares short than the latest, or None with under a year of them."""
    past = [r["short"] for r in rows[:-1]]
    return sum(s < rows[-1]["short"] for s in past) / len(past) if len(past) >= 24 else None


# ------------------------------------------------------------------ routes
def short_interest_router(clean, download):
    """clean and download: app.py's"""
    router = APIRouter()

    @router.get("/short_interest.js")
    def script():
        return FileResponse(Path(__file__).parent / "short_interest.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/short-interest/{symbol}")
    def report(symbol: str):
        symbol = clean(symbol)
        with ThreadPoolExecutor(3) as pool:
            official = pool.submit(remember, ("short interest", symbol), lambda: fetch_finra(symbol), REPORT_SECONDS)
            about = pool.submit(company, symbol)
            data, splits, _ = download(symbol, "5y", False)
            (reports, checked), info = official.result(), about.result() or {}
        full = bool(reports)
        if full:
            first = data.index[0].strftime("%Y-%m-%d")    # splits from before it aren't known
            reports = in_todays_shares([r for r in reports if r["date"] >= first] or reports[-1:], splits)
        else:
            reports, checked = from_yahoo(info), time.time()
        if not reports:
            raise HTTPException(404, f"No short interest found for {symbol}. Free reports only cover stocks that trade in the US.")
        floating = num(info.get("floatShares"))
        if floating and floating < reports[-1]["short"] / 3:
            floating = None    # more than three times the float can't be right
        closes = [(d.strftime("%Y-%m-%d"), float(c)) for d, c in data.Close.items()]
        rows = history(reports, floating, closes)
        volumes = [float(v) for v in data.Volume]
        return {
            "symbol": symbol, "name": info.get("longName") or info.get("shortName") or symbol, "currency": currency_of(symbol),
            "price": closes[-1][1], "float": floating, "full": full, "source": "FINRA" if full else "Yahoo Finance",
            "downloaded": datetime.fromtimestamp(checked, timezone.utc).isoformat(), "latest": rows[-1], "rows": rows, "rank": rank(rows),
            "old": datetime.fromisoformat(rows[-1]["date"]) < datetime.now() - timedelta(days=60),
            "signs": signs(rows[-1], [c for _, c in closes], volumes),
        }

    @router.get("/api/short-interest/{symbol}/fee")
    def fee(symbol: str):
        """On its own, because the list is large and the rest shouldn't wait for it."""
        found = borrow_fee(clean(symbol))
        return {**found, "limit": PRICEY, "met": None if found["fee"] is None else found["fee"] >= PRICEY}

    return router
