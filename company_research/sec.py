"""Requests to the SEC's data site, data.sec.gov. Free and without a key.

The SEC allows 10 requests a second and wants each client to name itself. This one gives a general name, never the user's.
Its main site, www.sec.gov, also wants a contact address and refuses this app without one. So the app only links to pages there.
"""
import json
import time
from datetime import date
from threading import Lock
from urllib.request import Request, urlopen

from upcoming import remember

from .common import growth

AGENT = "trading-terminal research client"
GAP_SECONDS = 0.15       # between requests, which stays under the SEC's limit
TIMEOUT = 20
QUARTERS = 20            # shown of the long history

# Companies have used different names for the same figure over the years. The first one that has a year wins.
LONG = {
    "Revenue": ("RevenuesNetOfInterestExpense", "RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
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


def reported(rows, forms):
    """{(start or None, end): value}, where later reports correct earlier ones."""
    newest = {}
    for row in rows:
        key = row.get("start"), row["end"]
        if row.get("form", "").startswith(forms) and (key not in newest or row["filed"] >= newest[key][0]):
            newest[key] = row["filed"], row["val"]
    return {key: value for key, (_, value) in newest.items()}


def length(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def years(rows):
    """{end of the fiscal year: value}, from annual reports only, which also list single quarters."""
    return {end: value for (start, end), value in reported(rows, "10-K").items() if start is None or 350 <= length(start, end) <= 380}


def quarters(rows):
    """{end of the quarter: value}. Many figures only come as a total since the start of the year, so the part before is taken off."""
    values = {key: value for key, value in reported(rows, ("10-Q", "10-K")).items() if key[0]}
    found = {}
    for (start, end), value in values.items():
        if length(start, end) <= 100:
            found[end] = value if length(start, end) >= 80 else found.get(end)
            continue
        before = [v for (s, e), v in values.items() if s == start and 80 <= length(e, end) <= 100 and e < end]
        if before and found.get(end) is None:
            found[end] = value - before[0]
    return {end: value for end, value in found.items() if value is not None}


def points(facts, names, read):
    """[(end of the period, value), ...], oldest first."""
    found = {}
    for name in reversed(names):
        found.update(read(facts.get(name, {}).get("units", {}).get("USD", [])))
    return sorted(found.items())


def with_growth(found):
    """Adds the change on a year earlier to each point."""
    return [(end, value, next((growth(value, old) for before, old in found if 350 <= length(before, end) <= 380), None)) for end, value in found]


def long_history(symbol, cik):
    """Main figures by year and quarter as far back as the SEC has them, about 2009. None if it has none or doesn't answer."""
    if not cik:
        return None

    def fetch():
        facts = get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")["facts"].get("us-gaap", {})
        flows = {name: names for name, names in LONG.items() if name != "Total assets"}
        by_year = {name: points(facts, names, years) for name, names in LONG.items()}
        # Balance sheets in the reports also give dates that aren't the end of a fiscal year
        ends = {end for name in flows for end, _ in by_year[name]}
        return {"years": {name: [p for p in found if p[0] in ends] for name, found in by_year.items()},
                "quarters": {name: points(facts, names, quarters) for name, names in flows.items()}}

    found, _ = remember(("SEC history", symbol), fetch)
    if not found or max(len(p) for p in found["years"].values()) < 4:
        return None
    result = {}
    for span, figures in found.items():
        last = max((p[-1][0] for p in figures.values() if p), default=None)
        # A figure that stopped years ago went on under a name that isn't in LONG
        result[span] = [{"name": name, "points": with_growth(p)[-QUARTERS if span == "quarters" else 0:]} for name, p in figures.items()
                        if p and length(p[-1][0], last) < 400]
    return result
