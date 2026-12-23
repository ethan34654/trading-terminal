"""Requests to the SEC, the US market regulator. Free and without a key.

The SEC allows 10 requests a second and wants each client to name itself. This one gives a general name, never the user's.
"""
import json
import time
from datetime import date
from threading import Lock
from urllib.request import Request, urlopen

from upcoming import remember

AGENT = "trading-terminal research client"
GAP_SECONDS = 0.15       # between requests, which stays under the SEC's limit
TICKER_SECONDS = 7 * 24 * 3600
TIMEOUT = 20

# Companies have used different names for the same figure over the years. The first one that has a year wins.
LONG = {
    "Revenue": ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueGoodsNet"),
    "Net income": ("NetIncomeLoss", "ProfitLoss"),
    "Cash from operations": ("NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"),
    "Total assets": ("Assets",),
}

turn = Lock()
last = 0.0


def get(url):
    global last
    with turn:
        time.sleep(max(0, last + GAP_SECONDS - time.time()))
        last = time.time()
    with urlopen(Request(url, headers={"User-Agent": AGENT}), timeout=TIMEOUT) as reply:
        return reply.read()


def get_json(url):
    return json.loads(get(url))


def tickers():
    """{ticker: the SEC's number for the company}. Yahoo and the SEC both write BRK-B."""
    return {row["ticker"].upper(): int(row["cik_str"]) for row in get_json("https://www.sec.gov/files/company_tickers.json").values()}


def number_of(symbol):
    """(the SEC's number for the company or None, whether the SEC answered)."""
    known, _ = remember(("SEC", "tickers"), tickers, TICKER_SECONDS)
    return (known or {}).get(symbol.replace(".", "-")), known is not None


def yearly_values(facts, names, unit="USD"):
    """[(end of the fiscal year, value), ...], oldest first, from annual reports only."""
    found = {}
    for name in reversed(names):
        newest = {}
        for row in facts.get(name, {}).get("units", {}).get(unit, []):
            if not row.get("form", "").startswith("10-K"):
                continue
            if "start" in row and not 350 <= (date.fromisoformat(row["end"]) - date.fromisoformat(row["start"])).days <= 380:
                continue    # annual reports also list single quarters
            if row["end"] not in newest or row["filed"] >= newest[row["end"]][0]:
                newest[row["end"]] = row["filed"], row["val"]    # later reports correct earlier ones
        found.update({end: value for end, (_, value) in newest.items()})
    return sorted(found.items())


def long_history(symbol):
    """Main yearly figures as far back as the SEC has them, about 2009. None if it has none or doesn't answer."""
    cik, _ = number_of(symbol)
    if not cik:
        return None

    def fetch():
        facts = get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")["facts"].get("us-gaap", {})
        return {name: yearly_values(facts, names) for name, names in LONG.items()}

    found, _ = remember(("SEC history", symbol), fetch)
    if not found or len(found["Revenue"]) + len(found["Net income"]) < 6:
        return None
    # Balance sheets in the reports also give dates that aren't the end of a fiscal year
    ends = {end for name in ("Revenue", "Net income", "Cash from operations") for end, _ in found[name]}
    return [{"name": name, "points": [p for p in points if p[0] in ends]} for name, points in found.items() if points]
