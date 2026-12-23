"""One company's filings with the SEC: annual and quarterly reports, announcements, proxy statements and insider trades.

The SEC's own list is complete. Yahoo's list adds older reports, and stands in when the SEC doesn't answer.
"""
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta

import yfinance as yf
from fastapi import HTTPException

from suggest import num
from upcoming import remember

from . import sec
from .common import head, open_company, words

ARCHIVE = "https://www.sec.gov/Archives/edgar/data"
MAX_OLDER = 4            # extra pages of older filings to read. Banks file thousands a year.
WANTED_DAYS = 5 * 365
FILINGS_SECONDS = 3600
MAX_LISTED = 1500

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
CODES = {"P": "Bought on the market", "S": "Sold on the market", "A": "Award from the company", "M": "Used options or units", "F": "Shares kept back for tax",
         "G": "Gift", "D": "Returned to the company", "C": "Converted", "X": "Used options"}


# ------------------------------------------------------------------ list
def kind_of(form):
    base = form.removesuffix("/A")
    group, name = next(((g, n) for pattern, g, n in FORMS if re.fullmatch(pattern, base)), ("other", f"Form {base}"))
    return group, name + (", corrected" if form.endswith("/A") else "")


def filing(cik, accession, form, filed, period="", document="", about=""):
    group, name = kind_of(form)
    folder = f"{ARCHIVE}/{cik}/{accession.replace('-', '')}"
    return {"id": accession, "form": form, "group": group, "name": name, "filed": filed, "period": period or None, "about": about,
            "url": f"{folder}/{document}" if document else f"{folder}/{accession}-index.htm", "document": document}


def from_sec(cik, columns):
    """Filings from the SEC's lists, which hold one column for each detail."""
    found = []
    for accession, form, filed, period, items, document in zip(*(columns[c] for c in ("accessionNumber", "form", "filingDate", "reportDate", "items", "primaryDocument"))):
        about = ", ".join(ITEMS[i] for i in items.split(",") if i in ITEMS) if form.startswith("8-K") else ""
        found.append(filing(cik, accession, form, filed, period, document, about))
    return found


def fetch_sec(cik):
    data = sec.get_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")["filings"]
    found = from_sec(cik, data["recent"])
    enough = (date.today() - timedelta(days=WANTED_DAYS)).isoformat()
    for page in data.get("files", [])[:MAX_OLDER]:
        if found and found[-1]["filed"] < enough:
            break
        found += from_sec(cik, sec.get_json(f"https://data.sec.gov/submissions/{page['name']}"))
    return found


def from_yahoo(rows):
    found = []
    for row in rows:
        # The end of Yahoo's link holds the SEC's numbers for the filing and the company
        match = re.search(r"/(\d{10}-\d{2}-\d{6})_(\d+)$", row.get("edgarUrl") or "")
        if match and row.get("type") and isinstance(row.get("date"), date):
            about = words(row.get("title")) if row["type"].startswith(("8-K", "6-K")) else ""
            found.append(filing(int(match[2]), match[1], row["type"], row["date"].isoformat(), about=about))
    return found


def fetch_yahoo(symbol):
    return from_yahoo(yf.Ticker(symbol).sec_filings or [])


def merge(first, second):
    """Both lists once each, newest first. The first one's details win."""
    kept = {f["id"]: f for f in [*second, *first]}
    return sorted(kept.values(), key=lambda f: (f["filed"], f["id"]), reverse=True)


def report(symbol: str):
    symbol, info = open_company(symbol)
    cik, answered = sec.number_of(symbol)
    yahoo, yahoo_checked = remember(("Yahoo filings", symbol), lambda: fetch_yahoo(symbol), FILINGS_SECONDS)
    official = checked = None
    if cik:
        official, checked = remember(("SEC filings", cik), lambda: fetch_sec(cik), FILINGS_SECONDS)
    canadian = info.get("country") == "Canada"
    if official is None and not yahoo:
        if answered and not cik:
            raise HTTPException(404, f"{symbol} doesn't file with the SEC" + (". Canadian companies file on SEDAR+, at sedarplus.ca." if canadian else "."))
        raise HTTPException(502, f"Filings of {symbol} are unavailable right now. Try again in 15 minutes.")
    found = merge(official or [], yahoo or [])
    return {**head(symbol, info, "SEC EDGAR" if official is not None else "Yahoo Finance", checked if official is not None else yahoo_checked),
            "complete": official is not None, "canadian": canadian, "cik": cik or int(re.search(r"/data/(\d+)/", found[0]["url"])[1]),
            "groups": GROUPS, "filings": found[:MAX_LISTED], "left_out": max(0, len(found) - MAX_LISTED),
            "complete_since": official[-1]["filed"] if official else None}


# ------------------------------------------------------------------ insider trades
def read_form(xml):
    """Who filed a form 3, 4 or 5 and what they traded."""
    root = ET.fromstring(xml)
    text = lambda node, path: words(node.findtext(path))
    number = lambda node, path: num(float(value)) if re.fullmatch(r"-?\d*\.?\d+", value := text(node, path)) else None
    people = []
    for owner in root.iter("reportingOwner"):
        relation = "reportingOwnerRelationship/"
        true = lambda name: text(owner, relation + name).lower() in ("1", "true")
        roles = [text(owner, relation + "officerTitle") or "Officer"] if true("isOfficer") else []
        roles += ["Director"] if true("isDirector") else []
        roles += ["Owner of over 10%"] if true("isTenPercentOwner") else []
        people.append({"name": text(owner, "reportingOwnerId/rptOwnerName").title(), "role": ", ".join(roles)})
    trades = []
    for t in root.iter("nonDerivativeTransaction"):
        amounts = "transactionAmounts/"
        code = text(t, "transactionCoding/transactionCode")
        trades.append({"date": text(t, "transactionDate/value")[:10], "what": CODES.get(code, f"Other (code {code})"),
                       "got": text(t, amounts + "transactionAcquiredDisposedCode/value") == "A", "shares": number(t, amounts + "transactionShares/value"),
                       "price": number(t, amounts + "transactionPricePerShare/value"),
                       "after": number(t, "postTransactionAmounts/sharesOwnedFollowingTransaction/value")})
    return {"people": people, "trades": trades, "options": sum(1 for _ in root.iter("derivativeTransaction")),
            "planned": text(root, "aff10b5One").lower() in ("1", "true")}


def insider_form(cik: int, accession: str, document: str):
    """The contents of one insider form. document: its file name, without the folder that only styles it."""
    if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession) or not re.fullmatch(r"[\w-][\w.-]*\.xml", document):
        raise HTTPException(400, "Not an insider form")
    url = f"{ARCHIVE}/{cik}/{accession.replace('-', '')}/{document}"
    found, _ = remember(("insider form", accession), lambda: read_form(sec.get(url)), 30 * 24 * 3600)    # a filed form never changes
    if found is None:
        raise HTTPException(502, "The SEC didn't send this form. Open it on the SEC's website instead.")
    return found
