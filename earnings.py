"""One company's past earnings: profit per share and sales against what analysts expected, growth, and the price after each report.

Yahoo has past estimates for profit but not for sales. So the app saves each sales estimate before a report comes out,
for the stocks you trade, watch or look up here, and compares it with the real sales afterwards.
"""
import logging
import threading
from bisect import bisect_left, bisect_right
from contextlib import asynccontextmanager, closing
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean, median

import pandas as pd
import yfinance as yf
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

import upcoming
from performance import MARKET_TIME
from stock import FUNDS, company
from suggest import num
from valuation import clean

REPORTS = 24             # asked from Yahoo, which includes up to 4 that are still to come
CHECK_SECONDS = 3600     # between rounds of saving estimates. upcoming.py asks Yahoo at most every 12 hours.
MAX_SAVED = 100          # stocks whose estimates are saved
MOVED_DAYS = 45          # how far a report can move from its expected date
MARKET = "^GSPC"

INCOME = {"sales": ("Total Revenue", "Operating Revenue"), "profit": ("Net Income Common Stockholders", "Net Income"),
          "eps": ("Diluted EPS", "Basic EPS")}


# ------------------------------------------------------------------ data
def fetch_reports(symbol):
    """[(time of the report in New York, expected profit per share, actual one), ...], newest first."""
    found = yf.Ticker(symbol).get_earnings_dates(limit=REPORTS)
    if found is None or found.empty:
        raise ValueError("no reports")
    found = found[~found.index.duplicated()]
    return [(when.tz_convert(MARKET_TIME).to_pydatetime(), num(row["EPS Estimate"]), num(row["Reported EPS"]))
            for when, row in found.iterrows()]


def read_statement(table):
    """[{end, sales, profit, eps}, ...], oldest first."""
    rows = []
    for end in sorted(table.columns):
        row = {"end": pd.Timestamp(end).date()}
        for key, labels in INCOME.items():
            row[key] = next((v for l in labels if l in table.index and (v := num(table.at[l, end])) is not None), None)
        if row["sales"] is not None or row["profit"] is not None:
            rows.append(row)
    return rows


def fetch_statements(symbol):
    ticker = yf.Ticker(symbol)
    found = {"years": read_statement(ticker.income_stmt), "quarters": read_statement(ticker.quarterly_income_stmt)}
    if not found["years"] and not found["quarters"]:
        raise ValueError("no statements")
    return found


def closes(symbol, now):
    """Finished trading days as [(date, close), ...], adjusted for splits and dividends. Empty if Yahoo doesn't answer."""
    try:
        data = yf.Ticker(symbol).history(period="10y", auto_adjust=True)["Close"].dropna()
    except Exception:
        return []
    today = now.date() if now.hour >= 16 else now.date() - timedelta(days=1)
    return [(d.date(), float(c)) for d, c in data.items() if d.date() <= today]


# ------------------------------------------------------------------ figures
def surprise(actual, expected):
    return (actual - expected) / abs(expected) if actual is not None and expected else None


def growth(new, old):
    """None when there is no sensible percentage, as after a loss."""
    return new / old - 1 if new is not None and old is not None and old > 0 else None


def timing(when):
    if when.hour == 0:
        return "unknown"    # Yahoo gives midnight when it only knows the day
    return "before" if when.hour < 10 else "after" if when.hour >= 16 else "during"


def reaction(days, prices, market, when):
    """The price change from the last close before the news to the first close after it, and to 5 trading days after the first of those.

    days, prices: finished trading days and their closes. market: {day: S&P 500 close}
    """
    day, at = when.date(), timing(when)
    base = (bisect_right(days, day) if at == "after" else bisect_left(days, day)) - 1
    first = base + (2 if at == "unknown" else 1)    # one of these two days had the news
    result = {"day": None, "market": None, "week": None}
    if base < 0 or first >= len(days) or (days[first] - day).days > 7:
        return result
    result["day"] = prices[first] / prices[base] - 1
    if days[base] in market and days[first] in market:
        result["market"] = market[days[first]] / market[days[base]] - 1
    if base + 5 < len(days):
        result["week"] = prices[base + 5] / prices[base] - 1
    return result


def quarter_of(reported, quarters):
    """The quarter a report was about: the last one that ended at most 100 days before it."""
    return next((q for q in reversed(quarters) if 0 < (reported - q["end"]).days <= 100), None)


def year_before(items, day):
    """The item reported about a year before the day. items: [(date, item), ...]"""
    close = [(abs((day - d).days - 365), i) for d, i in items if 320 <= (day - d).days <= 410]
    return min(close, key=lambda c: c[0])[1] if close else None


def past_reports(reports, quarters, saved, stock, market):
    """One row for each report that is out, newest first.

    saved: [(time it was saved, expected report date, expected sales), ...]
    """
    out = [r for r in reports if r[2] is not None]
    dated = [(when.date(), actual) for when, _, actual in out]
    days, prices = [d for d, _ in stock], [c for _, c in stock]
    market = dict(market)
    ends = [(q["end"], q) for q in quarters]
    rows, used = [], set()
    for when, expected, actual in out:
        day = when.date()
        quarter = quarter_of(day, quarters)
        if quarter and quarter["end"] in used:
            quarter = None
        if quarter:
            used.add(quarter["end"])
        sales = quarter and quarter["sales"]
        before = [s for s in saved if s[0] < when.timestamp() and abs((s[1] - day).days) <= MOVED_DAYS]
        expected_sales = max(before)[2] if before else None
        year_ago = quarter and year_before(ends, quarter["end"])
        rows.append({
            "date": day.isoformat(), "timing": timing(when), "quarter_end": quarter and quarter["end"].isoformat(),
            "expected": expected, "actual": actual, "surprise": surprise(actual, expected),
            "eps_growth": growth(actual, year_before(dated, day)),
            "expected_sales": expected_sales, "sales": sales, "sales_surprise": surprise(sales, expected_sales),
            "sales_growth": growth(sales, year_ago["sales"]) if year_ago else None,
            **reaction(days, prices, market, when),
        })
    return rows


def summary(rows):
    judged = [r for r in rows if r["surprise"] is not None]
    moves = [r for r in rows if r["day"] is not None]

    def average(kept):
        found = [r["day"] for r in moves if r["surprise"] is not None and kept(r["actual"] - r["expected"])]
        return {"count": len(found), "average": mean(found) if found else None}

    return {
        "judged": len(judged), "beat": sum(r["actual"] > r["expected"] for r in judged), "met": sum(r["actual"] == r["expected"] for r in judged),
        "surprise": median(r["surprise"] for r in judged) if judged else None,
        "moves": len(moves), "typical_move": mean(abs(r["day"]) for r in moves) if moves else None,
        "after_beat": average(lambda x: x > 0), "after_miss": average(lambda x: x < 0),
    }


def yearly(years):
    rows = []
    for i, y in enumerate(years):
        # A missing year in between would make this look like one year's growth
        old = years[i - 1] if i and 350 <= (y["end"] - years[i - 1]["end"]).days <= 380 else {}
        rows.append({**y, "end": y["end"].isoformat(), **{f"{k}_growth": growth(y[k], old.get(k)) for k in INCOME}})
    return rows[::-1]


# ------------------------------------------------------------------ page
class Earnings:
    def __init__(self, connect):
        self.connect_trades = connect
        self.stopping = threading.Event()
        self.router = APIRouter(lifespan=self.lifespan)
        self.router.add_api_route("/earnings.js", self.script, methods=["GET"])
        self.router.add_api_route("/api/earnings/{symbol}", self.analysis, methods=["GET"])

    def connect(self):
        con = self.connect_trades()
        # The newest estimate for each expected report date. saved is in seconds, report is a date.
        con.execute("CREATE TABLE IF NOT EXISTS sales_estimates (symbol TEXT, report TEXT, saved REAL, sales REAL, PRIMARY KEY (symbol, report))")
        return con

    def calendar(self, con, symbol, today):
        """Yahoo's calendar for a stock. Saves its sales estimate if the report is still to come."""
        found, checked = upcoming.remember(("calendar", symbol), lambda: upcoming.fetch_calendar(symbol))
        report = upcoming.next_earnings(found, today) if found else None
        sales = num(found.get("Revenue Average")) if found else None
        if report and sales and date.fromisoformat(report["from"]) > today:
            con.execute("INSERT OR REPLACE INTO sales_estimates VALUES (?, ?, ?, ?)", (symbol, report["from"], checked, sales))
        return report and {**report, "sales": sales}

    def save_estimates(self):
        today = datetime.now(MARKET_TIME).date()
        with closing(self.connect()) as con:
            symbols = [s for (s,) in con.execute(
                "SELECT symbol FROM watchlist UNION SELECT symbol FROM trades "
                "UNION SELECT symbol FROM sales_estimates WHERE report > ? LIMIT ?",
                ((today - timedelta(days=100)).isoformat(), MAX_SAVED))]
            for symbol in symbols:
                if self.stopping.is_set():
                    return
                with upcoming.loading:
                    self.calendar(con, symbol, today)

    @asynccontextmanager
    async def lifespan(self, app):
        self.stopping.clear()
        threading.Thread(target=self.watch, daemon=True).start()
        yield
        self.stopping.set()

    def watch(self):
        while not self.stopping.wait(60):    # the page's own first load comes first
            try:
                self.save_estimates()
            except Exception:
                logging.getLogger("uvicorn.error").exception("Saving the sales estimates failed")
            self.stopping.wait(CHECK_SECONDS)

    def script(self):
        return FileResponse(Path(__file__).parent / "earnings.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    def analysis(self, symbol: str):
        """Past reports of one company, its yearly growth and its next report."""
        symbol = clean(symbol)
        info = company(symbol) or {}
        if info.get("quoteType") in FUNDS:
            raise HTTPException(400, f"{symbol} is a fund, and funds don't report earnings")
        now = datetime.now(MARKET_TIME)
        reports = upcoming.remember(("reports", symbol), lambda: fetch_reports(symbol))[0]
        statements = upcoming.remember(("statements", symbol), lambda: fetch_statements(symbol))[0]
        if reports is None and statements is None:
            raise HTTPException(502, f"Yahoo has no earnings for {symbol} right now. Check the ticker, or try again in 15 minutes.")
        currency = info.get("financialCurrency") or "USD"
        with closing(self.connect()) as con:
            following = self.calendar(con, symbol, now.date())
            if following and currency != "USD":
                following["sales"] = None    # Yahoo doesn't say which currency the estimate is in
            saved = [(at, date.fromisoformat(day), sales) for at, day, sales in
                     con.execute("SELECT saved, report, sales FROM sales_estimates WHERE symbol = ?", (symbol,)) if currency == "USD"]
        rows = past_reports(reports or [], (statements or {}).get("quarters", []), saved,
                            closes(symbol, now) if reports else [], closes(MARKET, now) if reports else [])
        return {"symbol": symbol, "name": info.get("longName") or symbol, "currency": currency, "today": now.date().isoformat(),
                "next": following, "reports": rows, "summary": summary(rows), "years": yearly((statements or {}).get("years", [])),
                "missing": [name for name, found in (("reports", reports), ("statements", statements)) if found is None]}
