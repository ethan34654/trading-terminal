"""Corporate actions of the stocks you hold, watch or look up: splits, possible spin-offs, special dividends, merger papers,
share buybacks and new shares.

Everything comes from Yahoo. holding_changes.py is the part that changes what you hold.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from threading import Lock

import pandas as pd
import yfinance as yf
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from events import web_link
from holding_changes import looks_odd
from performance import MARKET_TIME
from stock import FUNDS, company
from suggest import num
from upcoming import remember, split_one_offs

ROOT = Path(__file__).parent
PAST_YEARS = 5
MAX_STOCKS = 30          # in one list, to limit requests
SAME_DEAL_DAYS = 120     # merger papers this close together are shown as one line
SHARE_JUMP = 0.02        # growth in the share count within a quarter that counts as an event

# The forms companies file with the US market regulator around a deal or a sale of shares
MERGER = {"425", "DEFM14A", "PREM14A", "DEFM14C", "PREM14C", "S-4", "S-4/A", "F-4", "F-4/A", "SC TO-T", "SC TO-T/A", "SC 14D9", "SC 14D9/A", "SC 13E3", "SC 13E3/A"}
SPIN_OFF = {"10-12B", "10-12B/A", "10-12G", "10-12G/A"}
OWN_TENDER = {"SC TO-I", "SC TO-I/A"}
NEW_SHARES = {"S-1", "S-1/A", "S-3", "S-3/A", "S-3ASR", "F-1", "F-3", "F-3ASR", "424B1", "424B4", "424B5"}

FLOWS = {    # labels in Yahoo's cash flow statement
    "dividends": ("Common Stock Dividend Paid", "Cash Dividends Paid"), "free": ("Free Cash Flow",), "operating": ("Operating Cash Flow",),
    "bought_back": ("Repurchase Of Capital Stock", "Common Stock Payments"), "issued": ("Issuance Of Capital Stock", "Common Stock Issuance"),
}
BALANCE = {"shares": ("Ordinary Shares Number", "Share Issued"), "debt": ("Total Debt",), "cash": ("Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents")}

loading = Lock()         # two open tabs share one round of downloads


# ------------------------------------------------------------------ data
def fetch_payments(symbol):
    """Every dividend and split Yahoo has, oldest first, in today's shares, and the latest close."""
    ticker = yf.Ticker(symbol)
    data = ticker.history(period="max", auto_adjust=False)
    closes = data["Close"].dropna() if not data.empty else data
    if closes.empty:
        raise ValueError("no prices")    # an outage looks the same as a delisted stock
    past = lambda column: [(d.date(), float(x)) for d, x in data[column].items() if x > 0] if column in data else []
    return {"dividends": past("Dividends"), "splits": [(d, r) for d, r in past("Stock Splits") if r != 1], "price": float(closes.iloc[-1]),
            "price_date": closes.index[-1].date(), "currency": ticker.history_metadata.get("currency")}


def rows_of(cash_flow, balance):
    """[{end, dividends, free, operating, bought_back, issued, shares, debt, cash}, ...], oldest first. Money that went out is positive."""
    rows = {}
    for table, labels in ((cash_flow, FLOWS), (balance, BALANCE)):
        for end in table.columns:
            row = rows.setdefault(pd.Timestamp(end).date(), dict.fromkeys((*FLOWS, *BALANCE)))
            for key, names in labels.items():
                row[key] = next((v for n in names if n in table.index and (v := num(table.at[n, end])) is not None), None)
    for row in rows.values():
        for key in ("dividends", "bought_back"):
            row[key] = None if row[key] is None else max(-row[key], 0)    # Yahoo writes these as negative numbers
    return [{"end": end, **row} for end, row in sorted(rows.items()) if any(v is not None for v in row.values())]


def fetch_flows(symbol):
    ticker = yf.Ticker(symbol)
    found = {"years": rows_of(ticker.cashflow, ticker.balance_sheet), "quarters": rows_of(ticker.quarterly_cashflow, ticker.quarterly_balance_sheet)}
    if not found["years"] and not found["quarters"]:
        raise ValueError("no statements")
    return found


def fetch_filings(symbol):
    return [{"date": f["date"], "type": str(f["type"]), "url": web_link(f.get("edgarUrl"))} for f in yf.Ticker(symbol).sec_filings or []
            if isinstance(f.get("date"), date) and f.get("type")]


# ------------------------------------------------------------------ actions
def written(day):
    return f"{day:%b} {day.day}, {day.year}"


def big(x):
    for size, word in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million")):
        if abs(x) >= size:
            return f"{x / size:,.1f} {word}"
    return f"{x:,.0f}"


def action(kind, day, title, detail="", url=""):
    return {"kind": kind, "date": day.isoformat(), "title": title, "detail": detail, "url": url}


def split_actions(splits):
    found = []
    for day, ratio in splits:
        r = Fraction(ratio).limit_denominator(10000)
        name = f"{r.numerator}-for-{r.denominator}"
        if looks_odd(ratio):
            found.append(action("spin-off", day, f"Yahoo lists a {name} split",
                                "An odd ratio like this usually means that the company spun off a part of itself, or paid a small dividend in shares."))
        elif ratio > 1:
            found.append(action("split", day, f"{name} stock split", f"Each share became {float(r):g}, at a lower price. The total value stayed the same."))
        else:
            found.append(action("reverse", day, f"{name} reverse split", f"Every {float(1 / r):g} shares became one, at a higher price. The total value stayed the same."))
    return found


def special_dividends(dividends, currency="USD"):
    return [action("special", d, f"Special dividend of {'$' if currency == 'USD' else currency + ' '}{a:,.4g} per share", "Much larger than its regular dividends, and not repeated since.")
            for d, a in split_one_offs(dividends)[1]]


def filing_actions(filings):
    """Merger papers, spin-off papers and share offerings. Papers of the same kind that are close together become one line."""
    names = {
        "merger": ("Filed merger or takeover papers", "The company is one side of a deal, or was at the time. The papers say which and on what terms."),
        "spin-off": ("Filed papers to list a new company", "This form usually comes before a spin-off."),
        "buyback": ("Offered to buy back its own shares or bonds", "A tender offer to its own investors."),
        "new shares": ("Registered new shares or bonds for sale", "This allows a sale and doesn't mean that one happened."),
    }
    groups = []
    for f in sorted(filings, key=lambda f: f["date"]):
        kind = next((k for k, forms in (("merger", MERGER), ("spin-off", SPIN_OFF), ("buyback", OWN_TENDER), ("new shares", NEW_SHARES)) if f["type"] in forms), None)
        if not kind:
            continue
        group = next((g for g in reversed(groups) if g["kind"] == kind), None)
        if group and (f["date"] - group["last"]).days <= SAME_DEAL_DAYS:
            group.update(last=f["date"], url=f["url"] or group["url"], count=group["count"] + 1)
            group["forms"].add(f["type"])
        else:
            groups.append({"kind": kind, "first": f["date"], "last": f["date"], "url": f["url"], "count": 1, "forms": {f["type"]}})
    found = []
    for g in groups:
        title, detail = names[g["kind"]]
        many = f" {g['count']} papers since {written(g['first'])}." if g["count"] > 1 else ""
        found.append(action(g["kind"], g["last"], title, f"{detail}{many} Form {', '.join(sorted(g['forms']))}.", g["url"]))
    return found


def flow_actions(quarters, splits, currency):
    """Quarters in which a company bought back shares, or its share count jumped."""
    found = []
    for i, q in enumerate(quarters):
        if q["bought_back"]:
            found.append(action("buyback", q["end"], f"Bought back {'$' if currency == 'USD' else currency + ' '}{big(q['bought_back'])} of its own shares", "In the quarter that ended on this day."))
        old = quarters[i - 1] if i and 80 <= (q["end"] - quarters[i - 1]["end"]).days <= 100 else None
        if not old or not old["shares"] or not q["shares"] or any(old["end"] < d <= q["end"] for d, _ in splits):
            continue
        growth = q["shares"] / old["shares"] - 1
        if growth >= SHARE_JUMP:
            found.append(action("new shares", q["end"], f"Share count grew {growth * 100:.1f}% in a quarter",
                                f"From {big(old['shares'])} to {big(q['shares'])}. New shares make each old one a smaller part of the company."))
    return found


def share_change(flows):
    """What the last fiscal years did to the share count, and the money behind it."""
    years = [{k: y[k] for k in ("bought_back", "issued", "shares")} | {"end": y["end"].isoformat()} for y in flows["years"]]
    counted = [r for r in [*flows["years"], *flows["quarters"]] if r["shares"]]
    if not counted:
        return {"years": years, "shares": None, "change": None, "since": None}
    last = max(counted, key=lambda r: r["end"])
    before = [r for r in counted if 350 <= (last["end"] - r["end"]).days <= 380]
    return {"years": years, "shares": last["shares"], "as_of": last["end"].isoformat(),
            "change": last["shares"] / before[0]["shares"] - 1 if before else None, "since": before[0]["end"].isoformat() if before else None}


def look_up(symbol, today):
    """One stock's actions, newest first, its share count, when it was checked and what couldn't be read."""
    first = today - timedelta(days=PAST_YEARS * 366)
    info = company(symbol) or {}
    fund = info.get("quoteType") in FUNDS
    result = {"symbol": symbol, "name": info.get("longName") or symbol, "fund": fund, "currency": info.get("financialCurrency") or "USD",
              "actions": [], "shares": None, "failed": [], "checked_at": None}
    paid, at = remember(("all payments", symbol), lambda: fetch_payments(symbol))
    times = [at]
    if paid is None:
        result["failed"].append("splits and dividends")
    else:
        result["actions"] += [*split_actions(paid["splits"]), *special_dividends(paid["dividends"], paid["currency"])]
    if not fund:
        flows, at = remember(("cash flows", symbol), lambda: fetch_flows(symbol))
        times.append(at)
        if flows is None:
            result["failed"].append("buybacks and share counts")
        else:
            result["actions"] += flow_actions(flows["quarters"], (paid or {}).get("splits", []), result["currency"])
            result["shares"] = share_change(flows)
        filings, at = remember(("deal filings", symbol), lambda: fetch_filings(symbol))
        times.append(at)
        if filings is None:
            result["failed"].append("company filings")
        else:
            result["actions"] += filing_actions(filings)
    result["actions"] = sorted((a for a in result["actions"] if a["date"] >= first.isoformat()), key=lambda a: a["date"], reverse=True)
    result["checked_at"] = min((t for t in times if t), default=None)
    return result


# ------------------------------------------------------------------ web
def corporate_actions_router(connect, clean, load_traded, account):
    """All from app.py, passed in because app.py imports this file."""
    router = APIRouter()

    @router.get("/corporate_actions.js")
    def script():
        return FileResponse(ROOT / "corporate_actions.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/corporate-actions")
    def listing(stocks: str = "held", symbol: str = ""):
        """stocks: held, watched or one, which looks up the symbol."""
        if stocks == "held":
            trades, data = load_traded()
            with closing(connect()) as con:
                symbols = sorted(account(con, *data, trades=trades)["positions"])
        elif stocks == "watched":
            with closing(connect()) as con:
                symbols = [s for (s,) in con.execute("SELECT symbol FROM watchlist ORDER BY id")]
        elif stocks == "one":
            symbols = [clean(symbol)]
        else:
            raise HTTPException(400, "Unknown list of stocks")
        today = datetime.now(MARKET_TIME).date()
        with loading, ThreadPoolExecutor(4) as pool:
            found = list(pool.map(lambda s: look_up(s, today), symbols[:MAX_STOCKS]))
        if stocks == "one" and len(found[0]["failed"]) == 3:
            raise HTTPException(502, f"Yahoo has nothing for {symbols[0]} right now. Check the ticker, or try again in 15 minutes.")
        times = [f["checked_at"] for f in found if f["checked_at"]]
        return {"stocks": found, "left_out": symbols[MAX_STOCKS:], "years": PAST_YEARS, "checked_at": min(times, default=time.time())}

    return router
