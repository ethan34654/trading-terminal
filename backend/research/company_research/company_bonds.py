"""The bonds of one company, and what they pay above US government bonds.

The prices and rating groups are the ones of the Bonds tab (bond_lists.py), which come from the daily lists of iShares' bond
funds. This file finds the bonds that belong to a company, and compares them with bonds of each rating group.
"""
import csv
import io
import re
from bisect import bisect_right
from datetime import date, datetime
from statistics import mean, median

from backend.bonds import bond_lists
from backend.common.shared import num
from backend.news.upcoming import remember
from backend.research import fund_companies
from backend.research.fund_holdings import FILLER

GROUPS = (bond_lists.GOOD, bond_lists.BBB, bond_lists.BB, bond_lists.LOW)      # from safest to riskiest
KINDS = ("company", "high yield")           # bonds of companies in US dollars
TREASURY = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{year}/all"
            "?type=daily_treasury_yield_curve&field_tdr_date_value={year}&_format=csv")
MATURITIES = {"3 Mo": 0.25, "6 Mo": 0.5, "1 Yr": 1, "2 Yr": 2, "3 Yr": 3, "5 Yr": 5, "7 Yr": 7, "10 Yr": 10, "20 Yr": 20, "30 Yr": 30}
SHORTEST = 1                                # year. Yields of bonds that are nearly due jump around and say little
SPANS = (3, 5, 8, 12)                       # years to maturity, where one group of similar bonds ends and the next begins
FEWEST = 20                                 # bonds that a median needs
KEEP_SECONDS = 6 * 3600     # iShares publishes the lists once a day
CUT_AT = 32                                 # signs. Longer names are cut off in the lists

# How names differ between a company and the part of it that borrows. Such a part has the company's name and only these words after it
BORROWERS = set("""finance financing finco funding capital investment investments enterprises operating operations operation op opco holdco intermediate
issuer borrower services foods retail realty reserve ina us usa usd america americas north american global unlimited dac bv sarl designated activity ireland irish
nederland luxembourg singapore delaware de no i ii iii iv v vi vii viii x xii subsidiary supply partner partnership companies flexibles""".split())
OTHER_NAMES = {"DOW": "Dow Chemical Co", "RIG": "Transocean International Ltd", "WBD": "WarnerMedia Holdings Inc"}    # companies whose bonds have another name
LENDERS = {"financial", "credit"}           # the company's own bank, used only if the company itself has no bonds
WORDS = FILLER | {"companies", "and"}
NOISE = re.compile(r"\(.*|\bFX-.*")


# ------------------------------------------------------------------ government yields
def read_curve(text, day):
    """(the last day up to this one, [(years to maturity, yield), ...]), or None if the file starts later."""
    rows = [(datetime.strptime(r["Date"], "%m/%d/%Y").date().isoformat(), r) for r in csv.DictReader(io.StringIO(text))]
    known = [(when, r) for when, r in rows if when <= day]
    if not known:
        return None
    when, last = max(known, key=lambda x: x[0])
    return when, [(years, value / 100) for name, years in MATURITIES.items() if (value := num(last.get(name))) is not None]


def fetch_curve(day):
    year = int(day[:4])
    for y in (year, year - 1):    # in the first days of January the new file can still be empty
        if found := read_curve(fund_companies.get(TREASURY.format(year=y)).decode(), day):
            return found
    raise ValueError("no yields")


def newest_day(today):
    return date.fromisoformat(fetch_curve(today.isoformat())[0])


def on_curve(curve, years):
    """The government's yield for this many years, on a straight line between the two nearest ones."""
    at = bisect_right([y for y, _ in curve], years)
    if at in (0, len(curve)):
        return curve[min(at, len(curve) - 1)][1]
    (a, low), (b, high) = curve[at - 1], curve[at]
    return low + (high - low) * (years - a) / (b - a)


# ------------------------------------------------------------------ names
def name_words(name):
    return [w for w in re.findall(r"\w+", name.lower().replace("&", "").replace("'", "").replace(".", "")) if w not in WORDS]


def borrower(company, issuer, name=""):
    """Whether bonds under this name are the company's: "own", "lender" for its bank, or None. Both as words. name: as the list writes it."""
    whole, theirs = "".join(company), "".join(issuer)
    if not whole or not theirs:
        return None
    if whole == theirs:    # also Exxon Mobil and ExxonMobil
        return "own"
    if len(name) >= CUT_AT and len(whole) > 12 and whole.startswith(theirs):
        return "own"
    if issuer[:len(company)] != company:
        return None
    extra = issuer[len(company):]
    cut = extra[-1] if len(name) >= CUT_AT else None    # the last word of a long name can miss its end
    fits = lambda word, words: word in words or word.isdigit() or word == cut and any(w.startswith(word) for w in words)
    if all(fits(w, BORROWERS) for w in extra):
        return "own"
    return "lender" if all(fits(w, BORROWERS | LENDERS | WORDS) for w in extra) else None


# ------------------------------------------------------------------ everything
def span_of(years):
    return bisect_right(SPANS, years)


def assemble(bonds, curve, day):
    """Every bond with its years to maturity and its spread, and what similar bonds of each group pay. bonds: from bond_lists.every."""
    found, usual = [], {}
    for b in bonds:
        years = (date.fromisoformat(b["maturity"]) - date.fromisoformat(day)).days / 365.25
        if b["kind"] not in KINDS or b["yield"] is None or years <= 0:
            continue
        rate = b["yield"] / 100
        bond = {"issuer": b["issuer"], "name": b["name"], "price": b["price"], "coupon": b["coupon"], "maturity": b["maturity"], "years": years,
                "yield": rate, "spread": rate - on_curve(curve, years), "group": b["group"]}
        found.append(bond)
        if b["group"] in GROUPS and not b["likely"] and years >= SHORTEST:
            usual.setdefault((b["group"], span_of(years)), []).append(bond["spread"])
    return {"day": day, "curve": curve, "bonds": found, "usual": {key: median(spreads) for key, spreads in usual.items() if len(spreads) >= FEWEST}}


def usual_spread(usual, group, years):
    """What bonds of a group pay at this maturity. Few risky bonds run for long, so then the longest maturity with enough of them stands in."""
    return next((usual[group, span] for span in range(span_of(years), -1, -1) if (group, span) in usual), None)


def fetch_all():
    bonds, failed = bond_lists.every()
    if {"USIG", "USHY", *bond_lists.GROUP_FUNDS} & set(failed):
        raise ValueError("a list is missing")    # a company's bonds or their group could be in it
    day = max(b["date"] for b in bonds.values() if b["kind"] in KINDS and b["date"])
    return assemble(bonds.values(), fetch_curve(day)[1], day)


def market():
    """(everything in assemble or None, when it was downloaded)"""
    return remember(("company bonds",), fetch_all, KEEP_SECONDS)


def bonds_of(found, symbol, name):
    """The company's bonds, soonest first. Those of its own bank only if there are no others."""
    company, kinds = name_words(OTHER_NAMES.get(symbol, name)), {}
    for issuer in {b["issuer"] for b in found["bonds"]}:
        if kind := borrower(company, name_words(NOISE.sub("", issuer)), issuer):
            kinds.setdefault(kind, set()).add(issuer)
    chosen = kinds.get("own") or kinds.get("lender") or set()
    return sorted((b for b in found["bonds"] if b["issuer"] in chosen), key=lambda b: b["maturity"])


def group_of(bonds):
    """The rating group that most of the bonds are in, or None without bonds. "Investment grade" if that is all that is known."""
    known = [b["group"] for b in bonds if b["group"] in GROUPS]
    return max(GROUPS, key=known.count) if known else bond_lists.UNSURE if any(b["group"] for b in bonds) else None


def compared(found, bonds):
    """The average spread of the bonds, and what bonds of each rating group pay at the same maturities. None if all are nearly due."""
    long = [b for b in bonds if b["years"] >= SHORTEST]
    if not long:
        return None
    usual = {}
    for group in GROUPS:
        rates = [usual_spread(found["usual"], group, b["years"]) for b in long]
        if None not in rates:
            usual[group] = mean(rates)
    spread = mean(b["spread"] for b in long)
    like = min(usual, key=lambda g: abs(usual[g] - spread)) if usual else None
    return {"spread": spread, "yield": mean(b["yield"] for b in long), "usual": usual, "like": like, "count": len(long)}
