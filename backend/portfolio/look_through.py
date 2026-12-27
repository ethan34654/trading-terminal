"""Look-through: what an account really owns, counting what sits inside its funds.

Every fund is opened as far as free lists go (fund_holdings.py), and the same company counts once, whether you hold it
directly, in one fund or in five. What no list names stays visible as its own part and is never spread over the rest.
xray.py puts the answers on the page. METHODS says how each number is worked out, and look() returns what it used.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations

import pandas as pd

from backend.common import currencies
from backend.common.yahoo import finished_closes
from backend.portfolio.risk.risk import UNKNOWN
from backend.research import fund_holdings
from backend.research import funds
from backend.research.fund_holdings import Companies, Holding

SHOWN = 100               # companies sent to the page. A world fund has thousands
MOST_FUNDS = 8            # in the overlap table, largest first
PRICED = 50               # companies whose past prices are loaded to explain what moved the funds
HIGH_OVERLAP = 0.5        # two funds with this much in common are pointed out
REFERENCE = ("ITOT", "IXUS")    # their lists name the sector and country of nearly 7,000 companies around the world, which other lists leave out
PERIODS = {"month": pd.DateOffset(months=1), "quarter": pd.DateOffset(months=3), "half": pd.DateOffset(months=6), "year": pd.DateOffset(years=1)}

UNLISTED = "In funds, not named by free lists"
BONDS = "Bonds in your funds"
FUND_CASH = "Cash inside your funds"
CONTRACTS = "Funds that multiply or reverse a market"
OTHER = "Gold, contracts and other things in your funds"
NO_COUNTRY = "Unknown country"
NOT_COMPANIES = (UNLISTED, BONDS, FUND_CASH, CONTRACTS, OTHER)
NOT_SECTORS = (UNKNOWN, *NOT_COMPANIES)

METHODS = {
    "companies": {"name": "Exposure to a company", "how": "What you hold of it directly, plus for each fund the value of your fund times the part of the fund that is in the company. Funds inside funds are opened too. Two share classes and two listings of a company count as one.",
                  "inputs": ["Your holdings at the latest prices", "Each fund's list of holdings, with its source and day in the table of your funds"]},
    "sectors": {"name": "Exposure to a sector", "how": "A stock counts in Yahoo's sector for it. A fund is split by the sector weights that Yahoo gives for its stocks, times the part of the fund that is in stocks. If Yahoo gives none, the fund's own list is used.",
                "inputs": ["Yahoo's sectors of stocks and funds", "Fund lists, where Yahoo has none"]},
    "countries": {"name": "Exposure to a country", "how": "The country of each company's head office, from Yahoo for your stocks and from the lists of iShares for companies in funds. If neither names it, the country in the security's number or on whose exchange it is priced decides.",
                  "inputs": ["Yahoo's country of each stock", "Fund lists", "The lists of the iShares funds ITOT and IXUS, for the country of companies in other funds"]},
    "spread": {"name": "Spreads like this many equal companies", "how": "1 divided by the sum of the squared parts of every company, measured in the money that is in stocks. 10 equal companies give 10. Companies that no list names count as endlessly many, so with incomplete lists it is the most it can be.",
               "inputs": ["The exposure to each company"]},
    "overlap": {"name": "Overlap of two funds", "how": "For each company the smaller of its two parts, added up. Where a list is incomplete, it is the least the overlap can be.",
                "inputs": ["Both funds' lists of holdings"]},
    "fees": {"name": "Fees of your funds", "how": "Each fund's yearly fee times what you hold of it, added up. The percentage divides that by the value of the funds whose fee is known.",
             "inputs": ["Yahoo's yearly fee of each fund"]},
    "moves": {"name": "What moved your funds", "how": "What today's amount of a company gained: its value now, minus that value divided by 1 plus its return, with dividends and exchange rates. It assumes that you and the fund held the same shares the whole time. The rest is what the companies shown don't explain: smaller holdings, trades inside the fund, fees and hedging.",
              "inputs": ["The exposure to each company", "Yahoo's past prices of the funds and of the largest companies in them"]},
}


# ------------------------------------------------------------------ loading
def open_all(symbols):
    """{fund: its pieces, see fund_holdings.pieces, or None if nobody lists what it holds}"""
    def load(symbol):
        try:
            return fund_holdings.pieces(symbol)
        except Exception:
            return None
    with ThreadPoolExecutor(4) as pool:
        return dict(zip(symbols, pool.map(load, symbols)))


def reference(founds):
    """Lists that know the sector and country of companies, if any list in founds leaves them out."""
    rows = (h for found in founds if found for piece in found.values() for h in piece.listing.rows if h.kind == "stock")
    if all(h.sector and h.country for h in rows):
        return []
    return [found for found in open_all(REFERENCE).values() if found]


def country_of(about, h):
    """A company's country. Dollars and euros can be from anywhere, but nobody else prices a stock in yen."""
    if about["country"]:
        return about["country"]
    code = h.currency or (currencies.currency_of(h.symbol) if "." in h.symbol else "")
    return HOME.get(code, NO_COUNTRY)


HOME = {"CAD": "Canada", "JPY": "Japan", "GBP": "United Kingdom", "CHF": "Switzerland", "AUD": "Australia", "TWD": "Taiwan", "KRW": "South Korea", "INR": "India",
        "CNY": "China", "SEK": "Sweden", "DKK": "Denmark", "NOK": "Norway", "SGD": "Singapore", "NZD": "New Zealand", "ILS": "Israel", "BRL": "Brazil", "MXN": "Mexico",
        "ZAR": "South Africa", "SAR": "Saudi Arabia", "THB": "Thailand", "MYR": "Malaysia", "IDR": "Indonesia", "PLN": "Poland", "TRY": "Turkey"}


# ------------------------------------------------------------------ one fund
def split_fund(found, companies):
    """Where one unit of a fund sits: ({company's number: part}, {country: part}, {NOT_COMPANIES name: part})."""
    inside, countries, rest, known, complete = Counter(), Counter(), Counter(), 0, True
    for piece in (found or {}).values():
        complete = complete and piece.listing.complete
        for h in piece.listing.rows:
            part = piece.share * h.part
            known += part
            if h.kind == "stock":
                n = companies.number(h)
                inside[n] += part
                countries[country_of(companies.about[n], h)] += part
            elif h.kind == "bond":
                rest[BONDS] += part
                countries[h.country or NO_COUNTRY] += part
            else:
                name = {"cash": FUND_CASH, "fund": UNLISTED}.get(h.kind, OTHER)
                rest[name] += part
                countries[name if h.kind == "cash" else NO_COUNTRY] += part
    if known > 0.9995:    # rounding, or a list that counts what the fund borrowed
        for parts in (inside, countries, rest):
            for key in parts:
                parts[key] /= known
    else:
        rest[FUND_CASH if found and complete else UNLISTED] += 1 - known
        countries[FUND_CASH if found and complete else NO_COUNTRY] += 1 - known
    return inside, countries, rest


def split_sectors(facts, inside, companies):
    """{sector: part} of one fund. inside: split_fund's. Yahoo's weights come first, because they cover the whole fund."""
    parts, assets = Counter(facts["sectors"]), facts.get("assets") or {}
    if not parts:
        for n, part in inside.items():
            parts[companies.about[n]["sector"] or UNKNOWN] += part
    for asset, name in (("Bonds", BONDS), ("Cash", FUND_CASH), ("Other", OTHER)):
        if assets.get(asset, 0) > 0.0005:
            parts[name] += assets[asset]
    known = sum(parts.values())
    if known > 0.9995:
        return {name: part / known for name, part in parts.items()}
    parts[UNKNOWN] += 1 - known
    return dict(parts)


def sector_inside(symbol, sector):
    """How much of one fund is in a sector, such as "Real Estate", and in which companies. None if nothing is known about it.

    part: of the whole fund. known: how much of the fund has a known sector or isn't in stocks. companies: those that free
    lists name, largest first, so they can add up to less than part.
    """
    from backend.portfolio.xray import facts_for    # xray.py imports this file
    facts = facts_for(symbol)
    if facts is None or not facts["fund"] or facts["bets"]:
        return None
    found = open_all([symbol])[symbol]
    companies = Companies(*reference([found]), found or {})
    inside, _, _ = split_fund(found, companies)
    parts = split_sectors(facts, inside, companies)
    if parts.get(UNKNOWN, 0) > 0.9995:
        return None
    rows = [{"symbol": a["symbol"], "name": a["name"], "part": part} for a, part in ((companies.about[n], part) for n, part in inside.items()) if a["sector"] == sector]
    dates = sorted(p.listing.date for p in (found or {}).values() if p.listing.date)
    return {"part": parts.get(sector, 0.0), "known": 1 - parts.get(UNKNOWN, 0), "companies": sorted(rows, key=lambda r: -r["part"]),
            "source": "Yahoo's sector weights" if facts["sectors"] else "the fund's list of holdings", "date": dates[0] if dates else None}


# ------------------------------------------------------------------ the whole account
def look(holdings, facts, founds, references=()):
    """The money behind each company, sector and country. Each of the three lists adds up to the value of the holdings.

    holdings: [{symbol, value}]. facts: {symbol: xray.facts_for's answer}. founds: {fund: its pieces or None}
    A row's "from" says how much comes from each holding, and "direct" how much of it is not through a fund.
    """
    is_fund = lambda s: facts[s] is not None and facts[s]["fund"]
    own = {}
    for h in holdings:
        f = facts[h["symbol"]] or {}
        if not is_fund(h["symbol"]):
            own[h["symbol"]] = Holding(f.get("name") or h["symbol"], 1.0, h["symbol"], sector=f.get("sector") or "", country=f.get("country") or "")
    companies = Companies()
    for h in own.values():    # first, so that what Yahoo says about your own stocks counts
        companies.learn(h)
    for found in (*references, *(f for f in founds.values() if f)):
        for piece in found.values():
            for h in piece.listing.rows:
                companies.learn(h)

    tables = {"companies": {}, "sectors": {}, "countries": {}}

    def add(table, key, value, source, direct=False, **about):
        row = tables[table].setdefault(key, {"name": key, **about, "value": 0, "direct": 0, "from": {}})
        row["value"] += value
        row["direct"] += value if direct else 0
        row["from"][source] = row["from"].get(source, 0) + value

    def add_company(n, value, source, direct=False):
        a = companies.about[n]
        add("companies", n, value, source, direct, symbol=a["symbol"], title=a["name"], sector=a["sector"], country=a["country"])

    for h in holdings:
        symbol, value, f = h["symbol"], h["value"], facts[h["symbol"]]
        if symbol in own:
            add_company(companies.number(own[symbol]), value, symbol, True)
            add("sectors", (f and f["sector"]) or UNKNOWN, value, symbol, True)
            add("countries", (f and f["country"]) or NO_COUNTRY, value, symbol, True)
            continue
        if f["bets"]:    # its list has contracts, which say little about what it depends on
            for table in tables:
                add(table, CONTRACTS, value, symbol)
            continue
        inside, countries, rest = split_fund(founds.get(symbol), companies)
        for n, part in inside.items():
            add_company(n, value * part, symbol)
        for name, part in rest.items():
            add("companies", name, value * part, symbol)
        for table, parts in (("sectors", split_sectors(f, inside, companies)), ("countries", countries)):
            for name, part in parts.items():
                add(table, name, value * part, symbol)

    for key, row in tables["companies"].items():
        if key not in NOT_COMPANIES:
            row["name"] = row["symbol"] or row["title"]
    return {name: sorted(rows.values(), key=lambda r: -r["value"]) for name, rows in tables.items()}


def summary(found, holdings, facts):
    """Key figures of look()'s answer: how many companies, how concentrated, and how much of the money is known by name."""
    named = [r for r in found["companies"] if r["name"] not in NOT_COMPANIES]
    amount = lambda name: sum(r["value"] for r in found["companies"] if r["name"] == name)
    in_stocks = sum(r["value"] for r in named)
    unlisted = amount(UNLISTED)
    squares = sum((r["value"] / (in_stocks + unlisted)) ** 2 for r in named) if named else 0
    return {"companies": len(named), "ten": sum(r["value"] for r in named[:10]), "equal": 1 / squares if squares else None,
            "direct": sum(r["direct"] for r in named), "listed": sum(r["value"] - r["direct"] for r in named), "unlisted": unlisted + amount(CONTRACTS),
            "other": amount(BONDS) + amount(FUND_CASH) + amount(OTHER),
            "in_funds": sum(h["value"] for h in holdings if facts[h["symbol"]] and facts[h["symbol"]]["fund"])}


def hidden(found, facts):
    """Companies that you own in more than one way through at least one fund, by how much the funds add: what the list of holdings doesn't show."""
    rows = [r for r in found["companies"] if r["name"] not in NOT_COMPANIES and len(r["from"]) > 1 and r["value"] > r["direct"]]
    return sorted(rows, key=lambda r: r["direct"] - r["value"])[:3]


def fund_rows(holdings, facts, founds):
    """What each of your funds costs, and how much of it free lists name."""
    rows = []
    for h in holdings:
        f = facts[h["symbol"]]
        if not f or not f["fund"]:
            continue
        found = founds.get(h["symbol"])
        about = funds.about_list(h["symbol"], found) if found else {"lists": [], "known": 0, "complete": False}
        rows.append({"symbol": h["symbol"], "name": f["name"], "value": h["value"], "fee": f["fee"], "cost": None if f["fee"] is None else f["fee"] * h["value"], "bets": f["bets"], "answered": f["opened"], **about})
    return sorted(rows, key=lambda r: -r["value"])


def fees(rows):
    """What the funds cost together. rows: fund_rows' answer"""
    priced = [r for r in rows if r["cost"] is not None]
    value = sum(r["value"] for r in priced)
    return {"cost": sum(r["cost"] for r in priced) if priced else None, "part": sum(r["cost"] for r in priced) / value if value else None,
            "missing": [r["symbol"] for r in rows if r["cost"] is None]}


def overlaps(rows, founds, facts):
    """How much each pair of your largest funds has in common: {symbols, pairs: [{a, b, low, high, exact}], left_out}"""
    can = [r["symbol"] for r in rows if not r["bets"] and any(p.listing.rows for p in (founds.get(r["symbol"]) or {}).values())]
    symbols, pairs = can[:MOST_FUNDS], []
    listed = lambda s: [{"name": name, "part": part} for name, part in facts[s]["assets"].items()]
    for a, b in combinations(symbols, 2):
        r = funds.common(founds[a], founds[b], listed(a), listed(b))
        pairs.append({"a": a, "b": b, "low": r["low"], "high": r["high"], "exact": r["exact"] or r["high"] - r["low"] < 0.005})
    return {"symbols": symbols, "pairs": pairs, "left_out": [r["symbol"] for r in rows if r["symbol"] not in symbols]}


# ------------------------------------------------------------------ what moved the funds
def gain_on(value, change):
    """What an amount that is worth value now gained, if it returned change on the way."""
    return value - value / (1 + change)


def moves(found, rows, returns):
    """How much each company inside the funds added to them.

    returns: {symbol: return over the period, in the account's currency}, of the funds and of the companies in them
    A gain is in money, on what you hold today. points divides it by what the funds were worth at the start.
    """
    measured = [r for r in rows if returns.get(r["symbol"]) is not None]
    if not measured:
        return None
    symbols = {r["symbol"] for r in measured if not r["bets"]}
    start = sum(r["value"] - gain_on(r["value"], returns[r["symbol"]]) for r in measured)
    companies, by_fund, covered = [], {r["symbol"]: [] for r in measured}, Counter()
    for c in found["companies"]:
        change = returns.get(c["symbol"]) if c.get("symbol") else None
        inside = {s: v for s, v in c["from"].items() if s in symbols}
        if change is None or not inside:
            continue
        value = sum(inside.values())
        companies.append({"symbol": c["symbol"], "name": c["title"], "sector": c["sector"], "value": value, "return": change, "gain": gain_on(value, change)})
        for fund, part in inside.items():
            by_fund[fund].append({"symbol": c["symbol"], "gain": gain_on(part, change)})
            covered[fund] += part
    each = []
    for r in measured:
        inside, gain = sorted(by_fund[r["symbol"]], key=lambda c: -c["gain"]), gain_on(r["value"], returns[r["symbol"]])
        each.append({"symbol": r["symbol"], "return": returns[r["symbol"]], "gain": gain, "explained": sum(c["gain"] for c in inside), "covered": covered[r["symbol"]] / r["value"] if r["value"] else 0,
                     "helped": [c for c in inside[:2] if c["gain"] > 0], "hurt": [c for c in inside[::-1][:2] if c["gain"] < 0]})
    gain, explained = sum(e["gain"] for e in each), sum(c["gain"] for c in companies)
    for row in companies + each:
        row["points"] = row["gain"] / start
    return {"gain": gain, "return": gain / start, "rest": gain - explained, "rest_points": (gain - explained) / start, "count": len(companies),
            "covered": sum(covered.values()) / sum(r["value"] for r in measured), "companies": sorted(companies, key=lambda c: -c["gain"]), "funds": each,
            "missing": [r["symbol"] for r in rows if returns.get(r["symbol"]) is None]}


def returns_since(symbols, start, own):
    """({symbol: return since start with dividends, in the currency own}, the first day, the last day). Without those that lack prices from the whole period."""
    earlier = start - pd.Timedelta(days=10)    # so there is a price on or before the first day
    with ThreadPoolExecutor(6) as pool:
        closes = {s: c for s, c in zip(symbols, pool.map(lambda s: finished_closes(s, earlier), symbols)) if c is not None and not c.empty}
    closes = currencies.convert_closes(closes, own)
    if not closes:
        return {}, None, None
    last = max(c.index[-1] for c in closes.values())
    found = {}
    for symbol, c in closes.items():
        before = c[c.index <= start]
        if len(before) and (last - c.index[-1]).days <= 7:
            found[symbol] = float(c.iloc[-1] / before.iloc[-1] - 1)
    return found, f"{start:%Y-%m-%d}", f"{last:%Y-%m-%d}"


def to_price(found, rows):
    """The symbols to load for moves: the funds, and the largest companies in them that Yahoo has a ticker for."""
    plain = {r["symbol"] for r in rows if not r["bets"]}
    inside = [(sum(v for s, v in c["from"].items() if s in plain), c["symbol"]) for c in found["companies"] if c.get("symbol")]
    return [r["symbol"] for r in rows] + [s for value, s in sorted(inside, reverse=True)[:PRICED] if value > 0]
