"""Prices of about 15,000 single bonds, free and without a key.

Bonds don't trade on an exchange, and services that sell their prices are expensive. But iShares publishes every day what each
of its bond funds holds, with the price of every bond. Together these funds hold nearly all large bonds in US dollars and
many in Canadian dollars. The prices are the funds' own estimates of the last evening, and not offers to buy or sell.

Letter grades such as AA− belong to the rating agencies and aren't free. Three of the funds hold only bonds of one group of
grades, which gives the group of a bond, and nearly always that of the issuer's other bonds.
"""
import csv
import hashlib
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Lock

from backend.bonds import bond_math
from backend.news.upcoming import remember
from backend.research.fund_companies import date_in, ishares_file, number

KEEP_SECONDS = 6 * 3600     # iShares publishes them once a day
# Fund -> the kind of its bonds
FUNDS = {"GOVT": "treasury", "TIP": "tips", "USIG": "company", "USHY": "high yield", "XGB.TO": "canada government", "XCB.TO": "canada company"}
GOOD, BBB, BB, LOW, UNSURE = "A or better", "BBB", "BB", "B or lower", "Investment grade"
GROUP_FUNDS = {"QLTA": GOOD, "LQDB": BBB, "HYBB": BB}
GROUPS = (GOOD, BBB, BB, LOW, UNSURE)
ENDINGS = re.compile(r"\b(144A|REGS|MTN|FXD|FRN|\d*NC\d+)\b", re.IGNORECASE)    # kinds of bonds, after the issuer's name
PLACE = re.compile(r"^(.+?)\s*\(?\b(GOVERNMENT|PROVINCE?|CITY)\b(?: OF\b.*|)$")    # the lists cut long names off
LEFTOVERS = re.compile(r"(/THE|\s*\((THE|OLD|FX-|-FLT| ?TO FLOAT|[^A-Z]*)\)|\s*\([^)]*)$")
SECTORS = {"Owned No Guarantee": "State-owned companies", "Reits": "Real estate funds (REITs)", "Real Estate": "Real estate", "Brokerage/Asset Managers/Exchanges": "Brokers, asset managers, exchanges", "Communication": "Communications",
           "Financial Other": "Other finance", "Industrial Other": "Other industry", "Utility Other": "Other utilities", "Electric": "Electricity", "Banking": "Banks", "Basic Industry": "Materials", "Consumer Cyclical": "Cars, shops, travel",
           "Consumer Non-Cyclical": "Food and daily goods", "Finance Companies": "Lenders and lessors", "Healthcare": "Health care", "Natural Gas": "Gas utilities", "Capital Goods": "Machines and aircraft",
           "Local Government No Guarantee": "Local governments", "Government Sponsored": "Government agencies", "Government Related": "Government agencies", "Corporates": "Company"}
SMALL = {"Of": "of", "And": "and", "The": "the", "For": "for"}
KEEP_CAPITALS = re.compile(r"^(LLC|PLC|USA|US|LP|NV|SA|AG|BV|AB|ASA|SE|II|III|IV|HSBC|IBM|BP|UBS|ING|AT&T|CVS|GE|HCA|NTT|AES|AIA|BBVA|HP|DTE|CSC|BMW|RTX|CNH|EQT|TD|MPLX|BAE|BHP|ANZ|BNP|PNC|SMBC|TC|UPMC|QTS|DC\S*|[A-Z&]\.?|\S*\d\S*)$")

loading = Lock()


# ------------------------------------------------------------------ reading
def day_of(text):
    return date_in(text or "", "%b %d, %Y")


def issuer(name):
    """The name that all bonds of one issuer share."""
    return " ".join(ENDINGS.sub("", name).split()).upper()


def readable(name):
    """APPLE INC -> Apple Inc, and ONTARIO (PROVINCE OF) -> Province of Ontario"""
    plain = issuer(name)
    if "(CPI)" in plain:
        return "Treasury inflation-protected note" if "NOTE" in plain else "Treasury inflation-protected bond"
    if place := PLACE.match(plain):
        plain = f"{'PROVINCE' if place[2].startswith('PROV') else place[2]} OF {place[1]}"
    plain = LEFTOVERS.sub("", plain).replace(".COM", ".com") or plain
    words = [w if KEEP_CAPITALS.match(w.strip("()")) or ".com" in w and len(w) < 5 else "".join(p if p == "com" else p.capitalize() for p in re.split(r"([-/(.])", w)) for w in plain.split()]
    return " ".join([words[0], *(SMALL.get(w, w) for w in words[1:])])


def rate_in(r, name):
    """The lists stop at -5% and 50%. At -5 the bond costs more than it is about to be repaid for, which says nothing. At 50 it is close to default."""
    found = number(r.get(name))
    return found if found is not None and found > -5 else None


def read_bonds(text):
    """(the bonds in an iShares list, the list's day). Values without a number are None.

    price: clean, for each 100 of face value. worth: the same with accrued interest, and for inflation-protected bonds with the
    inflation so far. ytm, ytw: yield to maturity and to worst, in percent. duration: how far the price moves, counting early
    repayment. The Canadian lists have no yields and no CUSIP numbers.
    """
    lines = text.lstrip("\ufeff").splitlines()
    head = next(i for i, line in enumerate(lines) if line.startswith(("Ticker,", "Name,")))
    day = next((day_of(next(csv.reader([line]))[1]) for line in lines[:head] if line.startswith("Fund Holdings as of,")), None)
    rows = []
    for r in csv.DictReader(lines[head:]):
        maturity, coupon, value, face = day_of(r.get("Maturity")), number(r.get("Coupon (%)")), number(r.get("Market Value")), number(r.get("Par Value"))
        if r.get("Asset Class") != "Fixed Income" or not maturity or coupon is None or not value or not face or value < 0 or face < 0:
            continue
        cusip = (r.get("CUSIP") or "").strip("- ")
        ours = "CA" + hashlib.sha1(f"{r['Name']}|{coupon}|{maturity}|{r.get('Effective Date')}".encode()).hexdigest()[:10]
        rows.append({"id": cusip or ours, "cusip": cusip or None, "name": readable(r["Name"]), "issuer": issuer(r["Name"]), "sector": SECTORS.get(r["Sector"], r["Sector"]), "currency": r["Market Currency"],
                     "price": number(r.get("Price")), "worth": value / face * 100, "value": value, "coupon": coupon, "maturity": maturity, "issued": day_of(r.get("Effective Date")),
                     "ytm": rate_in(r, "YTM (%)"), "ytw": rate_in(r, "Yield to Worst (%)"), "real": rate_in(r, "Real YTM (%)"),
                     "duration": number(r.get("Duration")), "date": day})
    if not rows:
        raise ValueError("no bonds in the list")
    return rows, day


def fund(symbol):
    """All bonds that an iShares fund holds, as in read_bonds, kept for half a day. None if it isn't such a fund or its site doesn't answer."""
    def load():
        text = ishares_file(symbol)
        return read_bonds(text)[0] if text else []
    return remember(("bond list", symbol), load, KEEP_SECONDS)[0] or None


# ------------------------------------------------------------------ all of them together
def rating_groups(lists):
    """A function that gives (group, whether it is only the group of the issuer's other bonds). lists: {fund of GROUP_FUNDS: its bonds}"""
    own, issuers = {}, defaultdict(set)
    for symbol, group in GROUP_FUNDS.items():
        for b in lists.get(symbol) or ():
            own[b["id"]] = group
            issuers[b["issuer"]].add(group)

    def group_of(bond):
        if bond["id"] in own:
            return own[bond["id"]], False
        others = issuers.get(bond["issuer"], set())
        if bond["kind"] == "high yield":
            if not lists.get("HYBB"):
                return None, False
            return LOW, BB in others    # the BB fund holds nearly all of those, so the rest is lower
        found = others & {GOOD, BBB}
        return (found.pop(), True) if len(found) == 1 else (UNSURE, False)
    return group_of


def complete(bond, kind, group_of):
    """The bond with its kind, rating group and a yield, which the Canadian lists lack."""
    b = {**bond, "kind": kind, "group": None, "likely": False}
    if kind in ("company", "high yield"):
        b["group"], b["likely"] = group_of(b)
    if b["ytm"] is None and b["price"] and kind.startswith("canada"):
        try:
            b["ytm"] = b["ytw"] = bond_math.yield_at(bond_math.flows(b["coupon"], date.fromisoformat(b["maturity"]), date.fromisoformat(b["date"])), b["price"])
        except ValueError:
            pass
    if kind == "tips":
        b["yield"] = b["real"]    # above inflation, because nobody knows the inflation to come
    else:
        b["yield"] = b["ytw"] if b["ytw"] is not None else b["ytm"]
    return b


def combine(lists):
    """{id: bond} of all funds. lists: {fund: its bonds}. A bond that is in two of them counts for the first."""
    group_of, found = rating_groups(lists), {}
    for symbol, kind in FUNDS.items():
        for bond in lists.get(symbol) or ():
            if bond["id"] not in found and bond["price"]:
                found[bond["id"]] = complete(bond, kind, group_of)
    return found


def every():
    """({id: bond}, the funds that didn't answer). The first time takes some seconds."""
    with loading:
        names = [*FUNDS, *GROUP_FUNDS]
        with ThreadPoolExecutor(5) as pool:
            lists = dict(zip(names, pool.map(fund, names)))
        key = tuple(id(rows) for rows in lists.values())
        if every.kept[0] != key:
            every.kept = key, combine(lists), lists    # the lists stay too, so that no other one gets the same id
        return every.kept[1], [name for name, rows in lists.items() if not rows]


every.kept = None, {}, {}
