"""Requests to the SEC's data site, data.sec.gov. Free and without a key.

The SEC allows 10 requests a second and wants each client to name itself. This one gives a general name, never the user's.
Its main site, www.sec.gov, also wants a contact address and refuses this app without one. So the app only links to pages there.
"""
import json
import time
from datetime import date
from threading import Lock
from urllib.request import Request, urlopen

from backend.news.upcoming import remember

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
# More of them, under the keys of statements.py, for charts over many years and past bankruptcy scores
FLOWS = {
    "sales": ("RevenuesNetOfInterestExpense", "Revenues", *(n for n in LONG["Revenue"] if n not in ("RevenuesNetOfInterestExpense", "Revenues"))), "profit": LONG["Net income"], "operating_cash": LONG["Cash from operations"],
    "cost": ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"),
    "gross": ("GrossProfit",),
    "research": ("ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"),
    "selling": ("SellingGeneralAndAdministrativeExpense",),
    "operating": ("OperatingIncomeLoss",),
    "interest": ("InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt", "InterestAndDebtExpense"),
    "pretax": ("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"),
    "tax": ("IncomeTaxExpenseBenefit",),
    "depreciation": ("DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "DepreciationAmortizationAndAccretionNet"),
    "stock_pay": ("ShareBasedCompensation",),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"),
    "buybacks": ("PaymentsForRepurchaseOfCommonStock",),
    "dividends": ("PaymentsOfDividends", "PaymentsOfDividendsCommonStock"),
    "investing": ("NetCashProvidedByUsedInInvestingActivities",),
    "financing": ("NetCashProvidedByUsedInFinancingActivities",),
}
LEVELS = {    # on one day, and not over a period
    "assets": LONG["Total assets"], "current_assets": ("AssetsCurrent",), "current_liabilities": ("LiabilitiesCurrent",), "liabilities": ("Liabilities",),
    "retained": ("RetainedEarningsAccumulatedDeficit",), "equity": ("StockholdersEquity",),
    "all_equity": ("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "StockholdersEquity"),    # with what others own of its subsidiaries
    "inventory": ("InventoryNet",),
    "receivables": ("AccountsReceivableNetCurrent",), "payable": ("AccountsPayableCurrent",),
}
# What debt has to be paid back in each of the next five fiscal years, and later. Some companies count from the day of the report instead
DUE = (("LongTermDebtMaturitiesRepaymentsOfPrincipal", ("InNextTwelveMonths", "InYearTwo", "InYearThree", "InYearFour", "InYearFive", "AfterYearFive")),
       ("LongTermDebtMaturitiesRepaymentsOfPrincipal", ("InNextRollingTwelveMonths", "InRollingYearTwo", "InRollingYearThree", "InRollingYearFour", "InRollingYearFive", "InRollingAfterYearFive")))
FEWEST_DUE = 3           # of the five years, or the list says too little
PAID = ("capex", "buybacks", "dividends")    # the SEC writes these as positive amounts, and Yahoo as negative ones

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


def days(rows):
    """{day: value} of a figure on a balance sheet, from annual and quarterly reports."""
    return {end: value for (start, end), value in reported(rows, ("10-Q", "10-K")).items() if start is None}


def points(facts, names, read):
    """[(end of the period, value), ...], oldest first."""
    found = {}
    for name in reversed(names):
        found.update(read(facts.get(name, {}).get("units", {}).get("USD", [])))
    return sorted(found.items())


def with_growth(found):
    """Adds the change on a year earlier to each point."""
    return [(end, value, next((growth(value, old) for before, old in found if 350 <= length(before, end) <= 380), None)) for end, value in found]


def all_lines(facts):
    """{"years" or "quarters": {end of the period: {key: value}}} of everything in FLOWS and LEVELS."""
    result = {}
    for span, flow, level in (("years", years, years), ("quarters", quarters, days)):
        found = {}
        for key, names in FLOWS.items():
            for end, value in points(facts, names, flow):
                found.setdefault(end, {})[key] = -value if key in PAID else value
        for key, names in LEVELS.items():
            for end, value in points(facts, names, level):
                if end in found:    # reports also show balance sheets of other days
                    found[end][key] = value
        result[span] = found
    return result


def debt_due(facts):
    """{"end": day of the annual report, "years": [five amounts or None], "later": amount or None}, from the latest one that has them, or None.

    Quarterly reports are left out. Their first amount is for the rest of the year, so the others mean another year than in an annual report.
    """
    best = None
    for start, names in DUE:
        found = [days([r for r in facts.get(start + name, {}).get("units", {}).get("USD", []) if r.get("form", "").startswith("10-K")]) for name in names]
        for end in {end for values in found[:5] for end in values}:
            years = [values.get(end) for values in found[:5]]
            if sum(v is not None for v in years) >= FEWEST_DUE and any(years) and (best is None or end > best["end"]):
                best = {"end": end, "years": years, "later": found[5].get(end)}
    return best


def download(symbol, cik):
    """Everything the app uses of a company's reports, or None. One file of some megabytes, so it is only read once."""
    if not cik:
        return None

    def fetch():
        facts = get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")["facts"].get("us-gaap", {})
        flows = {name: names for name, names in LONG.items() if name != "Total assets"}
        by_year = {name: points(facts, names, years) for name, names in LONG.items()}
        # Balance sheets in the reports also give dates that aren't the end of a fiscal year
        ends = {end for name in flows for end, _ in by_year[name]}
        return {"years": {name: [p for p in found if p[0] in ends] for name, found in by_year.items()},
                "quarters": {name: points(facts, names, quarters) for name, names in flows.items()}, "lines": all_lines(facts), "due": debt_due(facts)}

    return remember(("SEC history", symbol), fetch)[0]


def long_lines(symbol, cik):
    """all_lines of the company, or None if the SEC has none or doesn't answer."""
    found = download(symbol, cik)
    return found and found["lines"]


def long_history(symbol, cik):
    """Main figures by year and quarter as far back as the SEC has them, about 2009. None if it has none or doesn't answer."""
    found = download(symbol, cik)
    if not found or max(len(p) for p in found["years"].values()) < 4:
        return None
    result = {}
    for span in ("years", "quarters"):
        figures = found[span]
        last = max((p[-1][0] for p in figures.values() if p), default=None)
        # A figure that stopped years ago went on under a name that isn't in LONG
        result[span] = [{"name": name, "points": with_growth(p)[-QUARTERS if span == "quarters" else 0:]} for name, p in figures.items()
                        if p and length(p[-1][0], last) < 400]
    return result
