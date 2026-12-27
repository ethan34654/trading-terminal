"""What a fund holds, where the list comes from, and how much of the fund it covers.

The fund company's own list has everything (fund_companies.py). For other funds Yahoo has the largest holdings, usually
ten. A fund of funds, such as XEQT.TO, is followed into the funds it holds, so the companies inside count.
"""
import re
from dataclasses import dataclass
from functools import lru_cache

import yfinance as yf

from backend.common.shared import num, words
from backend.news.upcoming import remember
from backend.research import fund_companies
from backend.trade.stock import FUNDS, company

KEEP_SECONDS = 12 * 3600
SAME_COMPANY = {"GOOG": "GOOGL", "BRK-A": "BRK-B", "FOX": "FOXA", "NWS": "NWSA", "UA": "UAA"}    # two share classes
DEEPEST = 3             # funds inside funds inside funds
OPEN_ABOVE = 0.005      # smaller funds inside a fund stay closed
ALL = 0.985             # a list that adds up to this much of the fund has everything. The rest is cash and rounding
YAHOO_LIST = 10         # how many Yahoo lists when a fund has more
FUND_NAME = re.compile(r"\b(ETF|ETFs|fund|funds|index|portfolio)\b", re.IGNORECASE)
# What two sources write differently for one company
FILLER = set("""the inc incorporated corp corporation co company cos ltd limited plc sa ag nv se spa ab asa oyj as kgaa lp llc group grp
holding holdings hldg hldgs class cl series registered regd shs shares share common stock ord ordinary subord subordinate vtg voting limitedvtg non nonvoting
sponsored adr ads gdr new reit npv and of reg br bearer n ps part par pref preference prf cva dr cdi cedi pjsc jsc pcl tbk bhd berhad""".split())
STRIP_LETTER = re.compile(r"-\s*[a-c]\s*-|\b(?:class|cl|series|ser)\.?\s*-?\s*[a-c]\b|[\s-][a-c]\s*$")


COMMON = set("bank financial international global national american canadian canada united energy resources power capital industries technologies trust".split())


@dataclass(frozen=True)
class Holding:
    name: str
    part: float             # of the whole fund, 0.05 is 5%
    symbol: str = ""        # as Yahoo writes it, or nothing if that isn't known
    kind: str = "stock"     # stock, bond, fund, cash or other
    id: str = ""            # tells one bond from another of the same company
    local: str = ""         # the ticker on its own exchange, which can be known when that exchange isn't
    currency: str = ""      # what it is priced in, such as EUR, or nothing if the source doesn't say
    sector: str = ""        # Yahoo's name for it, or nothing if the source doesn't say
    country: str = ""       # the same


@dataclass(frozen=True)
class Listing:
    rows: tuple
    complete: bool
    source: str
    date: str | None = None      # the day it describes, such as 2026-12-22

    @property
    def known(self):
        return min(1, sum(h.part for h in self.rows))

    @property
    def largest_missing(self):
        """The most that a holding outside the list can be, or None if that isn't known. A list of the ten largest ends with the tenth."""
        if self.complete:
            return 0
        # A shorter list isn't the largest ones: for a bond fund Yahoo can name only the place where it keeps its cash
        return min(h.part for h in self.rows) if len(self.rows) >= YAHOO_LIST else None


@dataclass
class Piece:
    """The part of a fund that sits in one list: its own, or that of a fund inside it."""
    share: float            # how much of the outer fund is in the fund with this list
    listing: Listing        # without the funds that were opened
    size: float             # how much of the inner fund this list stands for, which is less than 1 if funds inside it were opened


# ------------------------------------------------------------------ lists
def from_yahoo(symbol):
    data = yf.Ticker(symbol).funds_data
    rows = []
    for ticker, row in data.top_holdings.iterrows():
        part, name = num(row["Holding Percent"]), words(row["Name"])
        if part and part > 0:
            ticker = str(ticker or "").upper()
            rows.append(Holding(name or ticker, part, ticker, "fund" if FUND_NAME.search(name) else "stock"))
    rows = tuple(sorted(rows, key=lambda h: -h.part))
    return Listing(rows, sum(h.part for h in rows) >= ALL, "Yahoo")


def fetch(symbol):
    try:
        found = fund_companies.full_list(symbol, company(symbol) or {})
    except Exception:
        found = None    # the fund company's site is down or changed
    if found:
        rows, source, date = found
        rows = tuple(sorted((Holding(**r) for r in rows), key=lambda h: -h.part))
        if sum(h.part for h in rows) >= 0.9:    # less means the file wasn't understood
            return Listing(rows, True, source, date)
    return from_yahoo(symbol)


def listing(symbol):
    """The holdings of one fund, or None if nobody answers."""
    return remember(("fund list", symbol), lambda: fetch(symbol), KEEP_SECONDS)[0]


# ------------------------------------------------------------------ funds inside funds
def is_fund(h):
    if h.part < OPEN_ABOVE or not h.symbol or h.kind not in ("fund", "stock") or not (h.kind == "fund" or FUND_NAME.search(h.name)):
        return False
    return (company(h.symbol) or {}).get("quoteType") in FUNDS


def pieces(symbol, share=1.0, depth=0, above=()):
    """{fund: Piece} for a fund and the funds inside it. None if there is no list for the fund itself."""
    own = listing(symbol)
    if own is None:
        return None
    found, closed, opened = {}, [], 0
    for h in own.rows:
        inside = None
        if depth < DEEPEST and h.symbol not in (*above, symbol) and is_fund(h):
            inside = pieces(h.symbol, share * h.part, depth + 1, (*above, symbol))
        if not inside:
            closed.append(h)
            continue
        opened += h.part
        for name, piece in inside.items():
            if name in found:
                found[name].share += piece.share
            else:
                found[name] = piece
    size = max(0, 1 - opened)
    if closed or (size > 1 - ALL and not own.complete):
        found[symbol] = Piece(share, Listing(tuple(closed), own.complete, own.source, own.date), size)
    return found


# ------------------------------------------------------------------ companies
@lru_cache(maxsize=60_000)    # a world fund has 10,000 names, and the same ones come back in every other fund
def name_key(name):
    """The words of a company's name that every source writes, in the order of the alphabet: Eli Lilly and Co, or LILLY(ELI) & CO."""
    text = STRIP_LETTER.sub(" ", name.lower().replace("'", "").replace(".", ""))
    return " ".join(sorted(w for w in re.findall(r"\w+", text) if w not in FILLER))


class Companies:
    """Gives every holding a number, and the same one to two share classes or two listings of a company.

    founds: the pieces of every fund that is asked about. All are read first, because a later name can show that two earlier ones are the same.
    """
    def __init__(self, *founds):
        self.numbers, self.about, self.same_as = {}, [], []
        for found in founds:
            for piece in found.values():
                for h in piece.listing.rows:
                    self.learn(h)

    def keys(self, h):
        if h.kind == "bond":
            return [("bond", h.id or f"{h.name} {h.part}")]
        symbol, name = SAME_COMPANY.get(h.symbol, h.symbol), name_key(h.name)
        keys = [k for k in (("symbol", symbol), ("name", name)) if k[1]] or [("row", h.name)]
        # TD.TO is TD in New York. T.TO isn't T, but then their names have no word in common
        local = re.sub(r"\W", "", h.local or h.symbol.split(".")[0])
        if local:
            keys += [("listing", local, word) for word in name.split() if len(word) > 1 and word not in COMMON]
        return keys

    def first(self, n):
        while self.same_as[n] != n:
            n = self.same_as[n]
        return n

    def learn(self, h):
        keys, symbol = self.keys(h), SAME_COMPANY.get(h.symbol, h.symbol)
        # Compass is a caterer in London and an estate agent in New York
        taken = {k for k in keys if k in self.numbers and k[0] in ("name", "listing") and self.another(self.about[self.first(self.numbers[k])], h)}
        known = sorted({self.first(self.numbers[k]) for k in keys if k in self.numbers and k not in taken})
        if known:
            at = known[0]
            for other in known[1:]:
                self.same_as[other] = at
                self.fill(at, **self.about[other])
        else:
            at = len(self.about)
            self.about.append({"symbol": "", "name": h.name, "sector": "", "country": ""})
            self.same_as.append(at)
        self.fill(at, symbol, h.sector, h.country, h.name)
        for k in keys:
            if k not in taken:
                self.numbers[k] = at

    def another(self, about, h):
        """Whether two companies only share a name: both their country and their sector are known and differ."""
        return bool(about["sector"] and h.sector and about["country"] and h.country and about["sector"] != h.sector and about["country"] != h.country)

    def fill(self, at, symbol="", sector="", country="", name=""):
        """The first list that says something about a company decides."""
        about = self.about[at]
        about["symbol"], about["sector"], about["country"] = about["symbol"] or symbol, about["sector"] or sector, about["country"] or country
        if about["name"].isupper() and name and not name.isupper():
            about["name"] = name    # iShares writes APPLE, others Apple Inc.

    def number(self, h):
        return self.first(self.numbers[self.keys(h)[0]])


def weights(found, companies, less=None):
    """{company's number: part of the fund} over all pieces. less: {fund: share to leave out}. Cash isn't a company."""
    parts = {}
    for name, piece in found.items():
        share = piece.share - (less or {}).get(name, 0)
        if share <= 1e-9:
            continue
        for h in piece.listing.rows:
            if h.kind != "cash":
                n = companies.number(h)
                parts[n] = parts.get(n, 0) + h.part * share
    return parts


def inside(found):
    """Every company in a fund and in the funds it holds, largest first."""
    companies = Companies(found)
    parts = weights(found, companies)
    return [{**companies.about[n], "part": part} for n, part in sorted(parts.items(), key=lambda p: -p[1])]


# ------------------------------------------------------------------ overlap
def unknown(found, less):
    """(how much of the fund isn't on any list, whether it is all in one list, the most that one company in there can be or None)."""
    active = [(p, p.share - less.get(name, 0)) for name, p in found.items() if p.share - less.get(name, 0) > 1e-9]
    hiding = [(p, share) for p, share in active if not p.listing.complete]
    left = sum(share * max(0, p.size - sum(h.part for h in p.listing.rows)) for p, share in hiding)
    if len(active) != 1 or not hiding:
        return left, not hiding, None
    piece, share = hiding[0]
    most = piece.listing.largest_missing
    return left, True, None if most is None else share * most


def overlap(a, b):
    """How much of two funds is the same: for each company the smaller of its two parts, added up.

    a and b: pieces of each. low is certain. high is the most it can be, and the same as low when both lists have everything.
    """
    companies = Companies(a, b)
    whole_a, whole_b = weights(a, companies), weights(b, companies)
    # A fund that is in both counts in full, even if nobody lists everything in it
    same = {name: min(a[name].share, b[name].share) for name in a if name in b}
    common = sum(share * a[name].size for name, share in same.items())
    rest_a, rest_b = weights(a, companies, same), weights(b, companies, same)
    low = common + sum(min(part, rest_b[n]) for n, part in rest_a.items() if n in rest_b)

    (left_a, one_a, most_a), (left_b, one_b, most_b) = unknown(a, same), unknown(b, same)
    # What is on one list only can be hidden in the other fund, but there it can't be larger than that fund's smallest listed one
    def hidden(ours, theirs, left, most):
        return min(left, sum(part if most is None else min(part, most) for n, part in ours.items() if n not in theirs))
    if one_a and one_b:
        from_a, from_b = hidden(rest_a, rest_b, left_b, most_b), hidden(rest_b, rest_a, left_a, most_a)
        high = low + from_a + from_b + min(left_a - from_b, left_b - from_a)
    else:    # a company on one of a fund's lists can be hidden in another one too, so any hidden part can add to the overlap
        high = low + left_a + left_b

    shared = [{**companies.about[n], "a": part, "b": whole_b[n], "both": min(part, whole_b[n])} for n, part in whole_a.items() if n in whole_b]
    only = lambda ours, theirs: [{**companies.about[n], "part": part} for n, part in sorted(ours.items(), key=lambda p: -p[1]) if n not in theirs]
    low = min(low, 1)
    return {"low": low, "high": max(low, min(high, 1)), "exact": left_a + left_b < 1 - ALL,
            "shared": sorted(shared, key=lambda s: -s["both"]), "only_a": only(whole_a, whole_b), "only_b": only(whole_b, whole_a),
            "same_funds": [{"symbol": name, "part": share} for name, share in sorted(same.items(), key=lambda s: -s[1])]}
