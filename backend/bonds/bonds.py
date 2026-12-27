"""The Bonds tab: yield curves, credit spreads, a finder for single bonds, a calculator, and what your bonds and bond funds do
when interest rates move.

bond_lists.py has the prices of single bonds, bond_rates.py the curves and spreads, and bond_math.py the arithmetic. exchange.py buys
and sells bonds with paper money. You can also list bonds that you have elsewhere, to look at their risks. Those are no trades, so
they don't use the account's cash.
"""
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from statistics import median
from typing import Literal
from urllib.parse import quote

import yfinance as yf
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.bonds import bond_lists
from backend.bonds import bond_math
from backend.bonds import bond_rates
from backend.common import currencies
from backend.common.shared import add_script, num
from backend.currencies.exchange import why_not_bond
from backend.news.upcoming import remember
from backend.portfolio import portfolios
from backend.research import fund_companies
from backend.trade.stock import FUNDS, company
from backend.trails import markets as how, traced

SHOWN = 50
SUGGESTED = 8            # under the search box
DOTS = 1200              # in the chart of the finder
MOST = 100               # bonds in one portfolio's list
FEWEST = 15              # bonds for the middle spread of an industry
NO_LISTS = "iShares didn't send its lists of bonds. Try again in 15 minutes"
KINDS = {"usd": ("treasury", "company", "high yield"), "treasury": ("treasury",), "tips": ("tips",), "company": ("company",), "high yield": ("high yield",),
         "canada government": ("canada government",), "canada company": ("canada company",)}
SORTS = {"size": lambda b: -b["value"], "yield": lambda b: -b["yield"], "maturity": lambda b: b["maturity"], "price": lambda b: b["price"],
         "spread": lambda b: -(b["spread"] if b["spread"] is not None else -99), "name": lambda b: (b["name"], b["maturity"])}
STEPS = [x / 4 for x in range(-12, 13)]    # points that yields move in the charts
RISKY = 2.5              # points over government bonds. A bond or a part of a fund above it counts as high yield when its rating isn't known


RATERS = ("DBRS", "MOODY", "FITCH", "MORNINGSTAR", "S&P", "STANDARD & POOR", "STANDARD AND POOR", "KROLL")


class Asked(BaseModel):
    coupon: float = Field(ge=0, le=100)
    maturity: date
    often: Literal[1, 2, 4] = 2
    price: float | None = Field(None, gt=0, le=1000)
    rate: float | None = Field(None, ge=-5, le=100)


class Mine(BaseModel):
    id: str = Field(min_length=1, max_length=20)
    face: float = Field(gt=0, le=1e9)


def years_to(maturity, day):
    return (date.fromisoformat(maturity) - date.fromisoformat(day)).days / 365.25


def curve_for(kind, currency):
    """The curve of the government that a bond is compared with. None for an inflation-protected bond, which has another kind of yield."""
    return None if kind == "tips" else "ca" if currency == "CAD" else "us"


def spreads_of(bonds, curves):
    """{id: points that the bond pays over a government bond of the same length}"""
    points, found = {}, {}
    for b in bonds:
        country = curve_for(b["kind"], b["currency"])
        if b["yield"] is None or country not in curves:
            continue
        key = country, b["date"]
        if key not in points:
            points[key] = bond_rates.curve_on(curves[country], b["date"])
        base = bond_rates.on_curve(points[key], years_to(b["maturity"], b["date"]))
        if base is not None:
            found[b["id"]] = b["yield"] - base
    return found


def by_industry(bonds):
    """The middle spread of each industry's bonds, widest first."""
    groups = defaultdict(list)
    for b in bonds:
        if b["spread"] is not None and b["sector"]:
            groups[b["sector"]].append(b["spread"])
    return sorted(({"name": name, "spread": median(found), "count": len(found)} for name, found in groups.items() if len(found) >= FEWEST), key=lambda r: -r["spread"])


def fits_words(b, words):
    """Whether each word, in capitals, is in the name of who issued the bond, or is its CUSIP. The name on the page can differ from the one in the list."""
    return all(w in b["issuer"] or w in b["name"].upper() or w == b["cusip"] for w in words)


def search(bonds, day, kind="usd", text="", group="", low=0, high=200, least=None, sort="size"):
    """The bonds that fit, in this order. low, high: years to maturity."""
    words = text.upper().split()
    fits = [b for b in bonds if b["kind"] in KINDS[kind] and b["yield"] is not None and (not group or b["group"] == group)
            and low <= years_to(b["maturity"], day) < high and (least is None or b["yield"] >= least)
            and fits_words(b, words)]
    return sorted(fits, key=SORTS[sort])


def suggestions(bonds, text):
    """Up to SUGGESTED issuers to search for while someone types, as {text, about, count}. bonds: those that fit the other choices.

    count is how many of them a search for the suggestion finds, so none comes up empty.
    """
    typed = text.upper().split()
    names = Counter(b["name"] for b in bonds if fits_words(b, typed)) if typed else {}

    def order(name):
        return not all(f" {w}" in f" {name.upper()}" for w in typed), -names[name], name    # Apple before Snapple
    return [{"text": name, "about": "", "count": sum(fits_words(b, name.upper().split()) for b in bonds)} for name in sorted(names, key=order)[:SUGGESTED]]


def cusips(bonds, text):
    """The bonds whose CUSIP number starts with the text, in the same form."""
    start = text.strip().upper()
    if len(start) < 3 or not any(c.isdigit() for c in start):
        return []
    fits = sorted((b for b in bonds if (b["cusip"] or "").startswith(start)), key=lambda b: b["cusip"])
    return [{"text": b["cusip"], "about": f"{b['name']}, {b['coupon']:g}%, matures {b['maturity'][:4]}", "count": 1} for b in fits[:SUGGESTED]]


def nothing_found(bonds, day, kind, text):
    """Why a search came up empty: {"rater": whether the text is a company that rates bonds, "same": how many bonds of this kind
    fit the text alone, "others": [[kind, how many], ...]}"""
    if not text.strip():
        return {"rater": False, "same": 0, "others": []}
    parts = [k for k in KINDS if k not in (kind, "usd") and k not in KINDS[kind]]    # usd is several of the others together
    found = [[k, len(search(bonds, day, k, text))] for k in parts]
    return {"rater": any(name in text.upper() for name in RATERS), "same": len(search(bonds, day, kind, text)), "others": [f for f in found if f[1]]}


def dots(bonds, day):
    """[id, name, years, yield, rating group], evenly chosen if there are too many to draw."""
    step = max(1, len(bonds) / DOTS)
    chosen = [bonds[int(i * step)] for i in range(min(len(bonds), DOTS))]
    return [[b["id"], b["name"], round(years_to(b["maturity"], day), 2), round(b["yield"], 3), b["group"]] for b in chosen]


def shown(b):
    return {k: b.get(k) for k in ("id", "name", "cusip", "kind", "sector", "currency", "price", "coupon", "maturity", "issued", "ytm", "ytw", "yield", "real", "duration", "group", "likely", "spread", "date")} | {
        "current": b["coupon"] / b["price"] * 100 if b["price"] else None}


# ------------------------------------------------------------------ calculator
def calculate(asked, today):
    if (asked.price is None) == (asked.rate is None):
        raise HTTPException(400, "Type a price or a yield")
    try:
        paid = bond_math.flows(asked.coupon, asked.maturity, today, asked.often)
    except ValueError as e:
        raise HTTPException(400, str(e))
    rate = asked.rate if asked.price is None else bond_math.yield_at(paid, asked.price)
    if rate is None:
        raise HTTPException(400, "No yield fits this price. Check the price, the coupon and the maturity")
    now = bond_math.measure(paid, rate, asked.coupon)
    if now["price"] <= 0:
        raise HTTPException(400, "This yield is too high for a bond that long")
    moves = []
    for step in STEPS:
        guess = lambda bend: now["paid"] * (1 + bond_math.moved(now["modified"], bend, step)) - paid.accrued
        moves.append({"points": step, "yield": rate + step, "price": bond_math.price_at(paid, rate + step), "line": guess(0), "curve": guess(now["convexity"])})
    income, back = defaultdict(float), {}
    for day, amount in zip(paid.days, paid.amounts):
        income[day.year] += amount
    income[paid.days[-1].year] -= 100
    back[paid.days[-1].year] = 100
    return {**now, "moves": moves, "years": [{"year": y, "coupons": c, "face": back.get(y, 0)} for y, c in income.items()], "next": paid.days[0].isoformat(), "payments": len(paid.days)}


# ------------------------------------------------------------------ your bonds and bond funds
def risk_kind(kind, group, spread):
    """What moves a bond besides government yields: nothing, the spreads of safe companies, or those of risky ones."""
    if kind in ("treasury", "tips"):
        return None
    if group in (bond_lists.BB, bond_lists.LOW) or (group in (None, bond_lists.UNSURE) and spread is not None and spread > RISKY):
        return "risky"
    return "safe"


def own_convexity(b, day):
    """From the bond's fixed payments. One that can be repaid early bends less, so its duration decides: a shorter one means that investors expect that."""
    try:
        paid = bond_math.flows(b["coupon"], date.fromisoformat(b["maturity"]), date.fromisoformat(day))
        plain = bond_math.measure(paid, b["yield"], b["coupon"])
    except (ValueError, OverflowError, ZeroDivisionError):
        return b["duration"] ** 2
    return plain["convexity"] if plain["modified"] - b["duration"] < 0.5 else b["duration"] ** 2


def bought_row(mine, listed, today):
    """A bond you bought, as a row of your list. mine: from Book.bond_list in positions.py. listed: the bond in today's lists, or None"""
    b = listed
    if not b:    # iShares no longer has it, so its yield and duration come from the price that is carried on
        b = {**mine, "worth": None, "ytm": None, "ytw": None, "real": None, "yield": None, "duration": None, "spread": None, "date": mine["price_date"]}
        try:
            paid = bond_math.flows(mine["coupon"], date.fromisoformat(mine["maturity"]), today)
            rate = bond_math.yield_at(paid, mine["price"])
            if rate is not None:
                b.update(ytm=rate, ytw=rate, real=rate, duration=bond_math.measure(paid, rate, mine["coupon"])["modified"], **{"yield": rate})
        except ValueError:
            pass
    length, kind = b["duration"] or 0, risk_kind(b["kind"], b["group"], b["spread"])
    return {**shown(b), "bought": True, "face": mine["face"], "price": mine["price"], "rate": mine["rate"], "factor": mine["factor"], "value": mine["value"], "pnl": mine["pnl"], "interest": mine["interest"], "old": not listed,
            "yield": b["ytm"] if b["kind"] == "tips" else b["yield"], "convexity": own_convexity({**b, "duration": length}, b["date"]) if b["yield"] is not None else length ** 2,
            "duration": length, "years": years_to(b["maturity"], today.isoformat()), "safe": length if kind == "safe" else 0, "risky": length if kind == "risky" else 0}


def fund_from_list(rows, curves):
    """Yield, duration and so on of an iShares fund, from every bond in it."""
    rows = [bond_lists.complete(b, "canada" if b["currency"] == "CAD" else "", None) for b in rows]
    spread = spreads_of(rows, curves)
    total = sum(b["value"] for b in rows)
    found = {"yield": 0.0, "duration": 0.0, "convexity": 0.0, "safe": 0.0, "risky": 0.0, "maturity": 0.0}
    for b in rows:
        part, length, rate = b["value"] / total, b["duration"] or 0, b["yield"]
        found["yield"] += part * (rate or 0)
        found["duration"] += part * length
        found["convexity"] += part * length ** 2
        found["maturity"] += part * years_to(b["maturity"], b["date"])
        if b["sector"] not in ("Treasuries", "Federal"):
            found["risky" if (spread.get(b["id"]) or 0) > RISKY else "safe"] += part * length
    return {**found, "source": "iShares", "date": rows[0]["date"], "bonds": len(rows)}


def fund_from_vanguard(symbol, curves):
    """The same for a Vanguard fund. Its list has no prices, but the value of each bond next to its face value. Its mortgage pools have no single
    maturity, so they get the average yield and duration of the ones in iShares' fund of the whole US bond market."""
    found = json.loads(fund_companies.get(f"https://investor.vanguard.com/vmf/api/{quote(symbol)}/portfolio-holding/bond?start=1&count={fund_companies.VANGUARD_ROWS}"))
    listed = found.get("fund", {}).get("entity", [])
    listed = listed if isinstance(listed, list) else [listed]
    numbered = [r for r in listed if r.get("isin")]
    if not numbered or sum(r["isin"].startswith("US") for r in numbered) < 0.6 * len(numbered):
        return None    # a fund of foreign bonds, whose face values are in other currencies
    day = found["asOfDate"][:10]
    rows, pools = [], 0.0
    for r in listed:
        value, face, coupon = (fund_companies.number(r.get(k)) for k in ("marketValue", "faceAmount", "couponRate"))
        maturity = fund_companies.date_in(r.get("maturityDate") or "", "%m/%d/%Y")
        if not value or not face or value < 0 or face < 0 or coupon is None:
            continue
        if maturity is None:
            pools += value
            continue
        try:
            paid = bond_math.flows(coupon, date.fromisoformat(maturity), date.fromisoformat(day))
            rate = bond_math.yield_at(paid, value / face * 100)
            if rate is None:
                continue
            length = bond_math.measure(paid, rate, coupon)["modified"]
        except ValueError:
            continue
        rows.append({"id": f"{len(rows)}", "issuer": "", "sector": "Treasuries" if "TREASURY" in (r.get("longName") or "").upper() else "", "currency": "USD", "price": value / face * 100, "value": value,
                     "coupon": coupon, "maturity": maturity, "ytm": rate, "ytw": rate, "duration": length, "date": day})
    if pools:
        like = [b for b in bond_lists.fund("AGG") or () if b["sector"] in ("MBS Pass-Through", "Securitized") and b["ytw"] is not None and b["duration"]]
        total = sum(b["value"] for b in like)
        if total:
            average = lambda key: sum(b["value"] * b[key] for b in like) / total
            rows.append({"id": "pools", "issuer": "", "sector": "", "currency": "USD", "price": 100, "value": pools, "coupon": 0, "maturity": f"{int(day[:4]) + 8}{day[4:7]}-01", "ytm": average("ytw"), "ytw": average("ytw"),
                         "duration": average("duration"), "date": day})
    return {**fund_from_list(rows, curves), "source": "Vanguard", "bonds": len(listed)} if rows else None


def fund_figures(symbol, curves):
    """The figures of a bond fund, {} for anything that isn't one, or None if nobody answered. A bond fund whose company doesn't publish
    enough about each bond has duration None: Yahoo has a duration for those, but it is often far off, such as 4 years for a fund of 20-year bonds."""
    def load():
        rows = bond_lists.fund(symbol)
        if rows:
            return fund_from_list(rows, curves)
        info = company(symbol)
        if info is None:
            raise ValueError("no answer")
        if info.get("quoteType") not in FUNDS:
            return {}
        if "vanguard" in f"{info.get('fundFamily')} {info.get('longName')}".lower() and "." not in symbol and (found := fund_from_vanguard(symbol, curves)):
            return found
        classes = yf.Ticker(symbol).funds_data.asset_classes or {}
        return {"duration": None} if (num(classes.get("bondPosition")) or 0) >= 0.5 else {}
    return remember(("bond fund", symbol), load, bond_lists.KEEP_SECONDS)[0]


def scenarios(parts):
    """What each change in the market would do. parts: positions with value, duration, convexity, maturity, and the durations to spreads."""
    def total(points_of, safe=0, risky=0):
        change = 0
        for p in parts:
            change += p["value"] * bond_math.moved(p["duration"], p["convexity"], points_of(p))
            change -= p["value"] * (p["safe"] * safe + p["risky"] * risky) / 100
        return change
    middle = lambda p: min(1, max(0, ((p["maturity"] or p["duration"]) - 2) / 8))    # 0 for 2 years or less, 1 for 10 years or more
    return [
        {"name": "All yields rise by 1 point", "change": total(lambda p: 1)},
        {"name": "All yields fall by 1 point", "change": total(lambda p: -1)},
        {"name": "Steeper curve: 10-year yields rise by 1 point, 2-year ones stay", "change": total(middle)},
        {"name": "Flatter curve: 2-year yields rise by 1 point, 10-year ones stay", "change": total(lambda p: 1 - middle(p))},
        {"name": "Company worries: spreads widen by 1 point for safe companies and 4 for risky ones", "change": total(lambda p: 0, 1, 4)},
        {"name": "Recession: that, and all government yields fall by 1.5 points", "change": total(lambda p: -1.5, 1, 4)},
    ]


def payments(bonds, today):
    """What the single bonds pay in each coming year: {year: [coupons, face value]}, in the portfolio's currency."""
    found = defaultdict(lambda: [0.0, 0.0])
    for b in bonds:
        try:
            paid = bond_math.flows(b["coupon"], date.fromisoformat(b["maturity"]), today)
        except ValueError:
            continue
        units = b["face"] / 100 * b["rate"]
        for day, amount in zip(paid.days, paid.amounts):
            found[day.year][0] += amount * units
        found[paid.days[-1].year][0] -= 100 * units
        found[paid.days[-1].year][1] += 100 * units
    return [{"year": y, "coupons": c, "face": f} for y, (c, f) in sorted(found.items())]


def summary(parts):
    """The whole of several positions. Durations and yields are averages by value."""
    value = sum(p["value"] for p in parts)
    if not value:
        return None
    average = lambda key, of=parts: sum(p["value"] * p[key] for p in of) / sum(p["value"] for p in of) if of else None
    duration, convexity = average("duration"), average("convexity")
    return {"value": value, "yield": average("yield", [p for p in parts if p["yield"] is not None]), "duration": duration, "convexity": convexity, "dv01": value * duration / 10000,
            "moves": [{"points": s, "part": bond_math.moved(duration, convexity, s)} for s in STEPS if s == int(s)], "scenarios": scenarios(parts)}


# ------------------------------------------------------------------ web
def bonds_router(connect, portfolio):
    """portfolio: gives the account with its holdings"""
    router = APIRouter()
    add_script(router, "bonds/bonds.js")
    add_script(router, "bonds/my_bonds.js")
    rates = bond_rates.Rates(connect)

    def open_list():
        con = connect()
        con.execute("CREATE TABLE IF NOT EXISTS main.bond_list (portfolio INTEGER NOT NULL, bond TEXT NOT NULL, face REAL NOT NULL, details TEXT NOT NULL, PRIMARY KEY (portfolio, bond))")
        return con

    def everything():
        """All bonds with their spreads, and the newest day of the lists."""
        bonds, failed = bond_lists.every()
        if not bonds:
            raise HTTPException(502, NO_LISTS)
        curves, _ = rates.curves(("us", "ca"))
        key = id(bonds), *(curves[c]["days"][-1] for c in sorted(curves))
        if everything.kept[0] != key:
            spread = spreads_of(bonds.values(), curves)
            everything.kept = key, {name: {**b, "spread": spread.get(name)} for name, b in bonds.items()}, bonds
        return everything.kept[1], max(b["date"] for b in bonds.values()), failed
    everything.kept = None, {}, None

    @router.get("/api/bonds/curves")
    @traced(how.curves)
    def curves(day: date | None = None):
        """The newest yield curve of each country, and its curve on an earlier day."""
        found, failed = rates.curves()
        if not found:
            raise HTTPException(502, "None of the statistics sites answered. Check your internet connection and try again in 15 minutes")
        rows = []
        for code, (name, source) in bond_rates.COUNTRIES.items():
            if code in found:
                last = found[code]["days"][-1]
                row = {"code": code, "name": name, "source": source, "day": last, "first": found[code]["days"][0], "now": list(bond_rates.curve_on(found[code], last).items())}
                for key, back in (("month", 30), ("year", 365)):
                    row[key] = list(bond_rates.curve_on(found[code], bond_rates.ago(last, back)).items())
                row["then"] = list(bond_rates.curve_on(found[code], day.isoformat()).items()) if day else None
                rows.append(row)
        return {"countries": rows, "failed": [bond_rates.COUNTRIES[c][0] for c in failed]}

    @router.get("/api/bonds/history")
    def history(country: str = "us", years: int = 10):
        """Yields of a few lengths over time. years: 0 for all there is."""
        if country not in bond_rates.COUNTRIES or years not in (0, 1, 5, 10, 20):
            raise HTTPException(400, "Pick a country and a period from the lists")
        found, _ = rates.curves()
        if country not in found:
            raise HTTPException(502, "These yields aren't available right now. Try again in 15 minutes")
        since = bond_rates.ago(found[country]["days"][-1], round(years * 365.25)) if years else "1900-01-01"
        return bond_rates.history(found[country], bond_rates.HISTORY[country], since)

    @router.get("/api/bonds/spreads")
    @traced(how.spreads)
    def spreads():
        """What companies pay over the government, by rating."""
        found, failed = rates.spreads()
        rows = bond_rates.spread_rows(found)
        if not rows:
            raise HTTPException(502, "FRED didn't send the credit spreads. Try again in 15 minutes")
        lines = {name: found[pair[0]] for name, pair in {**bond_rates.ALL, **bond_rates.RATINGS}.items() if pair[0] in found}
        lines.update({name: found[code][::5] + found[code][-1:] for name, code in bond_rates.LONG.items() if code in found})    # one day a week
        return {"rows": rows, "lines": {name: [row for i, row in enumerate(line) if not i or row[0] > line[i - 1][0]] for name, line in lines.items()},
                "expected": [{"years": years, "rate": found[code][-1][1], "day": found[code][-1][0]} for code, years in bond_rates.EXPECTED.items() if code in found], "failed": bool(failed)}

    @router.get("/api/bonds/industries")
    def industries():
        """The spreads of single bonds, by industry."""
        bonds, day, _ = everything()
        return {"day": day, "us": by_industry(b for b in bonds.values() if b["kind"] == "company"), "canada": by_industry(b for b in bonds.values() if b["kind"] == "canada company")}

    @router.get("/api/bonds/find")
    @traced(how.bonds_found)
    def find(kind: str = "usd", text: str = "", group: str = "", low: float = 0, high: float = 200, least: float | None = None, sort: str = "size", more: int = 0):
        if kind not in KINDS or sort not in SORTS or group and group not in bond_lists.GROUPS:
            raise HTTPException(400, "Pick from the lists")
        bonds, day, failed = everything()
        fits = search(bonds.values(), day, kind, text[:60], group, low, high, least, sort)
        points = {}
        if (country := "ca" if kind.startswith("canada") else "real" if kind == "tips" else "us") in (found := rates.curves()[0]):
            points = bond_rates.curve_on(found[country], day)
        first, today = max(0, more), date.today()
        return {"count": len(fits), "all": len(bonds), "rows": [{**shown(b), "problem": why_not_bond(b, today)} for b in fits[first:first + SHOWN]], "dots": dots(fits, day) if not first else [],
                "curve": list(points.items()), "day": day, "failed": failed, "nothing": None if fits else nothing_found(bonds.values(), day, kind, text[:60])}

    @router.get("/api/bonds/suggest")
    def suggest(text: str, kind: str = "usd", group: str = "", low: float = 0, high: float = 200, least: float | None = None):
        """What the box of the search lists while someone types. The other choices are the same as in find."""
        if kind not in KINDS or group and group not in bond_lists.GROUPS:
            raise HTTPException(400, "Pick from the lists")
        bonds, day, _ = everything()
        fits = search(bonds.values(), day, kind, "", group, low, high, least)
        return cusips(fits, text[:60]) or suggestions(fits, text[:60])

    @router.get("/api/bonds/one/{name}")
    def one(name: str):
        bonds, day, _ = everything()
        if name not in bonds:
            raise HTTPException(404, "This bond is no longer in the lists")
        return shown(bonds[name])

    @router.post("/api/bonds/calculate")
    def work_out(asked: Asked):
        return calculate(asked, date.today())

    # ---- your list
    @router.get("/api/bonds/mine")
    def mine():
        """Your bonds and the bond funds you hold, with their risks."""
        home, today = portfolios.current().currency, date.today()
        with closing(open_list()) as con:
            saved = con.execute("SELECT bond, face, details FROM main.bond_list WHERE portfolio = this_portfolio() ORDER BY rowid").fetchall()
        bonds, day = {}, None
        if saved:
            try:
                bonds, day, _ = everything()
            except HTTPException:
                pass    # the details from the last time stand in
        funds, unknown, silent, problem = [], [], [], ""
        try:
            account = portfolio()
            held, bought = account["holdings"], account["bonds"]
        except HTTPException as e:
            held, bought, problem = [], [], e.detail
        if bought and not bonds:
            try:
                bonds, day, _ = everything()
            except HTTPException:
                pass
        rows, over = [bought_row(b, bonds.get(b["id"]), today) for b in bought], []
        for name, face, details in saved:
            b = bonds.get(name) or json.loads(details)
            if b["maturity"] <= today.isoformat():
                over.append({"id": name, "name": b["name"], "maturity": b["maturity"], "face": face, "currency": b["currency"]})
                continue
            rate = currencies.rate(b["currency"], home)
            length, kind = b["duration"] or 0, risk_kind(b["kind"], b["group"], b["spread"])
            rows.append({**shown(b), "face": face, "rate": rate, "value": face * b["worth"] / 100 * rate, "old": name not in bonds,
                         "yield": b["ytm"] if b["kind"] == "tips" else b["yield"], "convexity": own_convexity({**b, "duration": length}, b["date"]) if b["yield"] is not None else length ** 2,
                         "duration": length, "years": years_to(b["maturity"], today.isoformat()), "safe": length if kind == "safe" else 0, "risky": length if kind == "risky" else 0})
        found, _ = rates.curves(("us", "ca")) if held else ({}, [])
        with ThreadPoolExecutor(4) as pool:
            figures = list(pool.map(lambda h: fund_figures(h["symbol"], found), held))
        for h, f in zip(held, figures):
            if f is None:
                silent.append(h["symbol"])
            elif f and not f["duration"]:
                unknown.append(h["symbol"])
            elif f:
                funds.append({**f, "symbol": h["symbol"], "value": h["value"]})
        parts = [*({**r, "maturity": r["years"]} for r in rows), *funds]
        return {"currency": home, "day": day, "bonds": rows, "funds": funds, "over": over, "unknown": unknown, "silent": silent, "problem": problem, "all": summary(parts), "payments": payments([{**r, "rate": r["rate"] * r.get("factor", 1)} for r in rows], today)}

    @router.post("/api/bonds/mine")
    def add(new: Mine):
        """Adds a bond, or changes how much of it you have."""
        with closing(open_list()) as con:
            old = con.execute("SELECT details FROM main.bond_list WHERE portfolio = this_portfolio() AND bond = ?", (new.id,)).fetchone()
            bonds = everything()[0] if not old else {}
            if not old and new.id not in bonds:
                raise HTTPException(404, "This bond is no longer in the lists")
            details = old[0] if old else json.dumps(bonds[new.id])
            con.execute("BEGIN IMMEDIATE")
            if not old and con.execute("SELECT COUNT(*) FROM main.bond_list WHERE portfolio = this_portfolio()").fetchone()[0] >= MOST:
                raise HTTPException(400, f"The list can have up to {MOST} bonds. Remove one first")
            con.execute("INSERT INTO main.bond_list VALUES (this_portfolio(), ?, ?, ?) ON CONFLICT (portfolio, bond) DO UPDATE SET face = excluded.face", (new.id, new.face, details))
            con.execute("COMMIT")
        return {"id": new.id, "name": json.loads(details)["name"], "face": new.face}

    @router.delete("/api/bonds/mine/{name}")
    def remove(name: str):
        with closing(open_list()) as con:
            con.execute("DELETE FROM main.bond_list WHERE portfolio = this_portfolio() AND bond = ?", (name,))
        return {"id": name}

    return router
