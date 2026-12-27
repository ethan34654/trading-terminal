"""One company's filings with the SEC: annual and quarterly reports, announcements, proxy statements and insider trades.

The SEC's own list is complete. Yahoo's list adds older reports and gives the SEC's number for the company, and stands in when the SEC doesn't answer.
"""
import re
from collections import Counter
from datetime import date, timedelta

import yfinance as yf
from fastapi import HTTPException

from backend.common.shared import records, words
from backend.news.events import insider_events
from backend.news.upcoming import remember

from . import sec
from .common import head, open_company

ARCHIVE = "https://www.sec.gov/Archives/edgar/data"
MAX_OLDER = 4            # extra pages of older filings to read. Banks file thousands a year.
WANTED_DAYS = 5 * 365
FILINGS_SECONDS = 3600
MAX_LISTED = 2000
MAX_PRICE_SHEETS = 50    # banks file thousands, one for each note they sell

GROUPS = {"annual": "Annual reports", "quarterly": "Quarterly reports", "announcement": "Announcements", "proxy": "Proxy statements",
          "insider": "Insider trades", "owner": "Large owners", "offering": "New shares and debt", "other": "Other"}
FORMS = [    # (pattern, group, name)
    (r"10-KT?", "annual", "Annual report"), (r"(20|40)-F", "annual", "Annual report of a foreign company"), (r"ARS", "annual", "Annual report to shareholders"),
    (r"10-QT?", "quarterly", "Quarterly report"), (r"8-K.*", "announcement", "Announcement"), (r"6-K", "announcement", "Announcement of a foreign company"),
    (r"DEF 14A", "proxy", "Proxy statement"), (r"DEFA14A", "proxy", "Extra proxy material"), (r"PRE ?C? ?14A|PREC14A|DEF[CMR]14A|PREM14A", "proxy", "Proxy statement"),
    (r"PX14A6[GN]", "proxy", "Letter from a shareholder about a vote"),
    (r"3", "insider", "First report of an insider's shares"), (r"4", "insider", "Insider trade"), (r"5", "insider", "Yearly report of insider trades"),
    (r"144", "insider", "Plan of an insider to sell"),
    (r"(SC|SCHEDULE) 13D", "owner", "Owner of over 5% that may seek influence"), (r"(SC|SCHEDULE) 13G", "owner", "Passive owner of over 5%"),
    (r"S-8", "offering", "Shares for employees"), (r"[SF]-\d+.*|424B\d|FWP", "offering", "Offer of shares or debt"),
    (r"NT 10-[KQ]", "other", "Late report notice"), (r"11-K", "other", "Annual report of an employee savings plan"), (r"SD", "other", "Conflict minerals report"),
    (r"25-NSE", "other", "Removal of a security from an exchange"), (r"UPLOAD", "other", "Letter from the SEC"), (r"CORRESP", "other", "Letter to the SEC"),
]
ITEMS = {    # what an 8-K is about
    "1.01": "New major agreement", "1.02": "End of a major agreement", "1.03": "Bankruptcy", "1.05": "Cybersecurity incident",
    "2.01": "Business bought or sold", "2.02": "Results", "2.03": "New debt", "2.04": "Debt due early", "2.05": "Restructuring costs", "2.06": "Write-down",
    "3.01": "Delisting notice", "3.02": "Private sale of shares", "3.03": "Change to shareholders' rights",
    "4.01": "New auditor", "4.02": "Past results can't be relied on", "5.01": "Change of control", "5.02": "Change of directors or executives",
    "5.03": "Change to the company's rules", "5.07": "Results of a shareholder vote", "7.01": "Information for investors", "8.01": "Other events",
}

# ------------------------------------------------------------------ list
def kind_of(form):
    base = form.removesuffix("/A")
    group, name = next(((g, n) for pattern, g, n in FORMS if re.fullmatch(pattern, base)), ("other", f"Form {base}"))
    return group, name + (", corrected" if form.endswith("/A") else "")


def filing(cik, accession, form, filed, period="", document="", about=""):
    group, name = kind_of(form)
    folder = f"{ARCHIVE}/{cik}/{accession.replace('-', '')}"
    return {"id": accession, "form": form, "group": group, "name": name, "filed": filed, "period": period or None, "about": about,
            "url": f"{folder}/{document}" if document else f"{folder}/{accession}-index.htm"}


def from_sec(cik, columns):
    """Filings from the SEC's lists, which hold one column for each detail."""
    found = []
    for accession, form, filed, period, items, document in zip(*(columns[c] for c in ("accessionNumber", "form", "filingDate", "reportDate", "items", "primaryDocument"))):
        about = ", ".join(ITEMS[i] for i in items.split(",") if i in ITEMS) if form.startswith("8-K") else ""
        found.append(filing(cik, accession, form, filed, period, document, about))
    return found


def fetch_sec(cik):
    company = sec.get_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
    found = from_sec(cik, company["filings"]["recent"])
    enough = (date.today() - timedelta(days=WANTED_DAYS)).isoformat()
    for page in company["filings"].get("files", [])[:MAX_OLDER]:
        if found and found[-1]["filed"] < enough:
            break
        found += from_sec(cik, sec.get_json(f"https://data.sec.gov/submissions/{page['name']}"))
    return {"tickers": company.get("tickers") or [], "filings": found}


def from_yahoo(rows):
    found = []
    for row in rows:
        # The end of Yahoo's link holds the SEC's numbers for the filing and the company
        match = re.search(r"/(\d{10}-\d{2}-\d{6})_(\d+)$", row.get("edgarUrl") or "")
        if match and row.get("type") and isinstance(row.get("date"), date):
            about = words(row.get("title")) if row["type"].startswith(("8-K", "6-K")) else ""
            found.append({**filing(int(match[2]), match[1], row["type"], row["date"].isoformat(), about=about), "cik": int(match[2])})
    return found


def fetch_yahoo(symbol):
    found = from_yahoo(yf.Ticker(symbol).sec_filings or [])
    if not found and symbol.endswith("-B"):
        found = from_yahoo(yf.Ticker(symbol[:-1] + "A").sec_filings or [])    # Yahoo lists some companies' filings under one kind of share only
    return found


def official_list(cik):
    return remember(("SEC filings", cik), lambda: fetch_sec(cik), FILINGS_SECONDS)


def number_of(symbol):
    """(the SEC's number for the company or None, Yahoo's list of its filings, when that was downloaded).

    A company's list can hold filings under another one's number, as for a subsidiary, so the SEC has to know the ticker under that number.
    """
    yahoo, checked = remember(("Yahoo filings", symbol), lambda: fetch_yahoo(symbol), FILINGS_SECONDS)
    for cik, _ in Counter(f["cik"] for f in yahoo or []).most_common(3):
        official, _ = official_list(cik)
        if official and symbol.replace(".", "-") in official["tickers"]:
            return cik, yahoo, checked
    return None, yahoo, checked


def trades_by_day(symbol):
    """{day: what insiders did on it}, from Yahoo. The SEC's list has the forms but not what they say."""
    rows, _ = remember(("insider trades", symbol), lambda: records(yf.Ticker(symbol).insider_transactions))
    found = {}
    for e in insider_events(rows or []):
        found.setdefault(e["time"], []).append(e["title"])
    return found


def merge(first, second):
    """Both lists once each, newest first. The first one's details win."""
    kept = {f["id"]: f for f in [*second, *first]}
    return sorted(kept.values(), key=lambda f: (f["filed"], f["id"]), reverse=True)


def with_trades(found, trades):
    """Adds what insiders did on the day an insider form is about. One day can have several forms, so they share the day's trades."""
    return [{**f, "trades": trades.get(f["period"], [])} if f["group"] == "insider" else f for f in found]


def report(symbol: str):
    symbol, info = open_company(symbol)
    cik, yahoo, yahoo_checked = number_of(symbol)
    official, checked = official_list(cik) if cik else (None, None)
    canadian = info.get("country") == "Canada"
    if official is None and not yahoo:
        raise HTTPException(502, f"No SEC filings found for {symbol}. " + ("Canadian companies often file only on SEDAR+, at sedarplus.ca." if canadian
                                                                             else "Yahoo, which gives the company's number at the SEC, may not have it or not be answering."))
    listed = official["filings"] if official else []
    found = merge(listed, yahoo or [])
    sheets = {f["id"] for f in [f for f in found if f["form"].startswith(("424B", "FWP"))][MAX_PRICE_SHEETS:]}
    shown = [f for f in found if f["id"] not in sheets][:MAX_LISTED]
    if any(f["group"] == "insider" for f in shown):
        shown = with_trades(shown, trades_by_day(symbol))
    return {**head(symbol, info, "SEC EDGAR" if official else "Yahoo Finance", checked if official else yahoo_checked),
            "complete": official is not None, "canadian": canadian, "cik": cik or found[0]["cik"], "groups": GROUPS, "filings": shown,
            "left_out": len(found) - len(shown), "price_sheets": len(sheets), "complete_since": listed[-1]["filed"] if listed else None}
