"""Events and news for each stock you hold or watch: earnings, dividends, splits, insider trades, analyst ratings and SEC reports.

Everything comes from Yahoo. Each stock takes about 8 requests, so events are kept for 12 hours and news for one hour.
"""
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

import yfinance as yf
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from news import for_stock
from performance import MARKET_TIME
from upcoming import FUNDS, fetch_calendar, next_earnings, remember

PAST_DAYS = 365
NEWS_SECONDS = 3600
MAX_STOCKS = 30         # in one list, to limit requests
ANNOUNCEMENTS = ("8-K", "8-K/A", "6-K", "6-K/A")    # what US and foreign companies file when something important happens
RATINGS = {"up": "raised its rating", "down": "lowered its rating", "init": "started covering it"}
INSIDER = [(r"^sale", "sold"), (r"^purchase", "bought"), (r"award|grant", "was awarded"), (r"gift", "gave away"),
           (r"conversion|exercise", "got from options")]

loading = Lock()        # two open tabs share one round of downloads


# ------------------------------------------------------------------ data
def fetch_payments(symbol):
    """A year of dividends and stock splits."""
    data = yf.Ticker(symbol).history(period="1y", auto_adjust=False)
    if data.empty:
        raise ValueError("no prices")
    past = lambda column: [(d.date(), float(x)) for d, x in data[column].items() if x > 0] if column in data else []
    return {"dividends": past("Dividends"), "splits": [(d, r) for d, r in past("Stock Splits") if r != 1]}


def fetch_company(symbol):
    """The last earnings report, analyst ratings, insider trades and SEC reports, as yfinance gives them."""
    ticker = yf.Ticker(symbol)
    info = ticker.info or {}
    if not info.get("quoteType"):
        raise ValueError("no answer")    # so that an outage doesn't look like a company without events
    found = {"fund": info["quoteType"] in FUNDS, "reported": info.get("earningsTimestamp"), "failed": []}
    parts = {"ratings": lambda: records(ticker.upgrades_downgrades), "insiders": lambda: records(ticker.insider_transactions),
             "filings": lambda: list(ticker.sec_filings or [])}
    for name, load in parts.items():
        try:
            found[name] = [] if found["fund"] else load()
        except Exception:
            found[name] = []
            found["failed"].append(name)
    return found


def records(frame):
    return [] if frame is None or frame.empty else frame.reset_index().to_dict("records")


# ------------------------------------------------------------------ events
def number(x):
    return float(x) if isinstance(x, (int, float)) and abs(x) < float("inf") else None    # also turns NaN into None


def text(x):
    return " ".join(x.split()) if isinstance(x, str) else ""


def web_link(url):
    url = text(url)
    try:
        return url if urlsplit(url).scheme in ("http", "https") and urlsplit(url).hostname else ""
    except ValueError:
        return ""


def dollars(x):
    return f"${x:,.2f}".removesuffix(".00")


def event(kind, day, title, detail="", url="", source="Yahoo Finance"):
    return {"kind": kind, "time": day.isoformat(), "title": title, "detail": detail, "url": url, "source": source}


def payment_events(paid):
    found = [event("dividend", d, f"Dividend of {dollars(a) if round(a, 2) == a else f'${a:.4g}'} per share",
                   "First day without the dividend. Owners from before this day get it.") for d, a in paid["dividends"]]
    for day, ratio in paid["splits"]:
        r = Fraction(ratio).limit_denominator(1000)
        found.append(event("split", day, f"{r.numerator}-for-{r.denominator} stock split"))
    return found


def calendar_events(dates, today):
    """What Yahoo's calendar has from today on."""
    found = []
    if report := next_earnings(dates, today):
        first, last = date.fromisoformat(report["from"]), date.fromisoformat(report["to"])
        detail = "Confirmed date" if report["confirmed"] else "Estimated date, so it can move"
        if last != first:
            detail = f"Expected between {first:%b} {first.day} and {last:%b} {last.day}"
        found.append(event("earnings", max(first, today), "Earnings report", detail))
    without, paid = dates.get("Ex-Dividend Date"), dates.get("Dividend Date")
    if without and without > today:    # today's is already among the past payments, with its amount
        found.append(event("dividend", without, "First day without the next dividend", "Own the stock before this day to get it."))
    if paid and paid >= today:
        found.append(event("dividend", paid, "Dividend is paid out", "In this app, the money arrives on the first day without the dividend instead."))
    return found


def rating_events(rows):
    """Upgrades, downgrades and first ratings. Repeats of the same rating are left out."""
    found = []
    for row in rows:
        what, when = RATINGS.get(row.get("Action")), row.get("GradeDate")
        firm, to, before = text(row.get("Firm")), text(row.get("ToGrade")), text(row.get("FromGrade"))
        if not what or not firm or when is None or when != when:
            continue
        rating = f" at {to}" if to and row["Action"] == "init" else f" to {to}" if to else ""
        if rating and before and before != to and row["Action"] != "init":
            rating += f" from {before}"
        target, old = number(row.get("currentPriceTarget")), number(row.get("priorPriceTarget"))
        detail = f"Price target {dollars(target)}" + (f", before {dollars(old)}" if old and old != target else "") if target else ""
        found.append(event("rating", when.date(), f"{firm} {what}{rating}", detail))
    return found


def insider_events(rows):
    found = []
    for row in rows:
        when, shares, value = row.get("Start Date"), number(row.get("Shares")), number(row.get("Value"))
        who, role, what = text(row.get("Insider")), text(row.get("Position")), text(row.get("Text"))
        if not who or not shares or when is None or when != when:
            continue
        verb = next((v for pattern, v in INSIDER if re.search(pattern, what.lower())), None)
        amount = f"{shares:,.0f} share{'' if shares == 1 else 's'}"
        title = f"{who.title()}{f' ({role})' if role else ''} " + (f"{verb} {amount}" if verb else f"reported a change of {amount}")
        found.append(event("insider", when.date(), title, ". ".join(filter(None, [f"Worth {dollars(round(value))}" if value else "", what])),
                           web_link(row.get("URL"))))
    return found


def filing_events(rows):
    found = []
    for row in rows:
        if row.get("type") in ANNOUNCEMENTS and isinstance(row.get("date"), date):
            found.append(event("filing", row["date"], text(row.get("title")) or "Company announcement",
                               f"Form {row['type']}, filed with the US market regulator (SEC)", web_link(row.get("edgarUrl"))))
    return found


def company_events(company, today):
    found = [*rating_events(company["ratings"]), *insider_events(company["insiders"]), *filing_events(company["filings"])]
    if number(company["reported"]):
        day = datetime.fromtimestamp(company["reported"], MARKET_TIME).date()
        if day < today:
            found.append(event("earnings", day, "Reported earnings"))
    return found


def tidy(symbol, found, today):
    """The past year's and coming events of one stock, once each, with a key that stays the same between downloads."""
    kept = {}
    for e in found:
        if e["time"][:10] < (today - timedelta(days=PAST_DAYS)).isoformat():
            continue
        key = e["url"] if e["kind"] == "news" else "|".join((symbol, e["kind"], e["time"], e["title"], *([e["detail"]] if e["kind"] == "insider" else [])))    # one person can sell twice in a day
        kept.setdefault(key, {**e, "key": key, "about": [symbol], "coming": e["kind"] != "news" and e["time"] >= today.isoformat()})
    return kept


def stock_events(symbol, today):
    """One stock's events by key, and what couldn't be read."""
    found, failed = [], []

    def part(name, key, fetch, turn_into, keep=None):
        value, _ = remember((key, symbol), fetch, **({"keep": keep} if keep else {}))
        if value is None:
            failed.append(name)
        else:
            found.extend(turn_into(value))
        return value

    part("dividends and splits", "payments", lambda: fetch_payments(symbol), payment_events)
    company = part("company events", "company events", lambda: fetch_company(symbol), lambda c: company_events(c, today))
    if company:
        names = {"ratings": "analyst ratings", "insiders": "insider trades", "filings": "SEC reports"}
        failed.extend(names[f] for f in company["failed"])
    if not (company and company["fund"]):    # funds don't report earnings
        part("coming dates", "calendar", lambda: fetch_calendar(symbol), lambda c: calendar_events(c, today))
    part("news", "stock news", lambda: for_stock(symbol), lambda articles: [
        {"kind": "news", "time": a["time"].isoformat(), "title": a["title"], "detail": a["summary"], "url": a["url"], "source": a["source"]}
        for a in articles], NEWS_SECONDS)
    return tidy(symbol, found, today), failed


def all_events(symbols, today):
    with loading, ThreadPoolExecutor(4) as pool:
        loaded = dict(zip(symbols, pool.map(lambda s: stock_events(s, today), symbols)))
    merged = {}
    for symbol, (events, _) in loaded.items():
        for key, e in events.items():
            if key in merged:
                merged[key]["about"].append(symbol)    # the same article under several of your stocks
            else:
                merged[key] = e
    return {"events": sorted(merged.values(), key=lambda e: e["time"], reverse=True),
            "failed": [{"symbol": s, "what": failed} for s, (_, failed) in loaded.items() if failed]}


# ------------------------------------------------------------------ page
def events_router(connect, portfolio):
    router = APIRouter()

    @router.get("/events.js")
    def script():
        return FileResponse(Path(__file__).parent / "events.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/events")
    def listing(stocks: str = "held"):
        """Events of the stocks you hold (held) or of your watchlist (watched)."""
        problem = None
        if stocks == "held":
            try:
                symbols = [h["symbol"] for h in sorted(portfolio()["holdings"], key=lambda h: -h["value"])]
            except HTTPException as e:
                problem = e.detail    # prices are unavailable, so include sold stocks rather than miss one you hold
                with closing(connect()) as con:
                    symbols = [s for (s,) in con.execute("SELECT DISTINCT symbol FROM trades")]
        elif stocks == "watched":
            with closing(connect()) as con:
                symbols = [s for (s,) in con.execute("SELECT symbol FROM watchlist ORDER BY id")]
        else:
            raise HTTPException(400, "Unknown list of stocks")
        today = datetime.now(MARKET_TIME).date()
        return {**all_events(symbols[:MAX_STOCKS], today), "stocks": symbols[:MAX_STOCKS], "left_out": symbols[MAX_STOCKS:],
                "today": today.isoformat(), "problem": problem}

    return router
