"""Fund pages: what an ETF or mutual fund costs, what it holds, and how much two of them have in common."""
from datetime import datetime, timezone

import yfinance as yf
from fastapi import APIRouter, HTTPException

from backend.common.shared import add_script, clean, num, words
from backend.news.upcoming import remember
from backend.research import fund_holdings
from backend.research.fund_companies import SECTORS
from backend.trade.stock import FUNDS, company
from backend.trails import company as how, traced

SHOWN = 600            # holdings sent to the page. A world fund has thousands
SHARED_SHOWN = 100
ONLY_SHOWN = 10
KEEP_SECONDS = 12 * 3600
ASSETS = {"stockPosition": "Stocks", "bondPosition": "Bonds", "cashPosition": "Cash", "preferredPosition": "Preferred shares",
          "convertiblePosition": "Convertible bonds", "otherPosition": "Other"}
RATINGS = {"us_government": "US government (also in the grades below)", "aaa": "AAA", "aa": "AA", "a": "A", "bbb": "BBB", "bb": "BB", "b": "B", "below_b": "Below B", "other": "Not rated"}
YAHOO_DOWN = "Yahoo didn't answer. Try again in a few minutes"


def parts(found, names):
    """[{name, part}], largest first, without those that would read 0.0%."""
    rows = [{"name": names.get(key, key.replace("_", " ").capitalize()), "part": num(part)} for key, part in (found or {}).items()]
    return sorted((r for r in rows if r["part"] and r["part"] >= 0.0005), key=lambda r: -r["part"])


def fetch_profile(symbol):
    data = yf.Ticker(symbol).funds_data
    figures = data.fund_operations[symbol]
    return {"fee": num(figures.get("Annual Report Expense Ratio")), "turnover": num(figures.get("Annual Holdings Turnover")),
            "assets": parts(data.asset_classes, ASSETS), "sectors": parts(data.sector_weightings, SECTORS),
            "ratings": sorted(parts(data.bond_ratings, RATINGS), key=lambda r: list(RATINGS.values()).index(r["name"]) if r["name"] in RATINGS.values() else 99),
            "about": words(data.description)}


def yearly_fee(info, profile):
    """As a fraction. Yahoo has the fee after discounts in percent for US funds, and the one from the yearly report for the others."""
    net = num(info.get("netExpenseRatio"))
    return net / 100 if net is not None else profile.get("fee")


def bets(info):
    """Whether the fund multiplies or reverses the moves of its market, which its list of stocks doesn't show."""
    text = f"{info.get('category') or ''} {info.get('longName') or ''}".lower()
    return any(word in text for word in ("leveraged", "inverse", "ultrapro", "ultrashort", "betapro", "2x", "3x", "-1x"))


def open_fund(symbol):
    symbol = clean(symbol)
    info = company(symbol)
    if info is None:
        raise HTTPException(502, YAHOO_DOWN)
    if info["quoteType"] not in FUNDS:
        raise HTTPException(400, f"{symbol} is not a fund. Type an ETF or mutual fund, such as SPY or XIU.TO")
    return symbol, info


def about_list(symbol, found):
    """Where the lists come from and what they leave out. found: the pieces of the fund."""
    lists = [{"symbol": name, "source": p.listing.source, "date": p.listing.date, "complete": p.listing.complete, "listed": len(p.listing.rows)} for name, p in found.items()]
    known = sum(p.share * (p.size if p.listing.complete else min(p.size, sum(h.part for h in p.listing.rows))) for p in found.values())
    return {"lists": lists, "known": min(known, 1), "complete": all(x["complete"] for x in lists)}


def profile_of(symbol):
    return remember(("fund profile", symbol), lambda: fetch_profile(symbol), KEEP_SECONDS)[0] or {}


def most_alike(assets_a, assets_b):
    """The most that two funds can have in common by what they invest in: a bond fund and a stock fund share almost nothing."""
    if not assets_a or not assets_b:
        return 1
    theirs = {r["name"]: r["part"] for r in assets_b}
    return min(1, sum(min(r["part"], theirs.get(r["name"], 0)) for r in assets_a))


def side_by_side(rows_a, rows_b):
    """The parts of two funds by name, largest first. Nothing if one fund has none, since that would look like a 0."""
    if not rows_a or not rows_b:
        return []
    a, b = ({r["name"]: r["part"] for r in rows} for rows in (rows_a, rows_b))
    both = [{"name": name, "a": a.get(name, 0), "b": b.get(name, 0)} for name in {**a, **b}]
    return sorted(both, key=lambda r: -max(r["a"], r["b"]))


def fund_page(symbol):
    symbol, info = open_fund(symbol)
    profile = profile_of(symbol)
    in_bonds = next((r["part"] for r in profile.get("assets", []) if r["name"] == "Bonds"), 0)
    own, found = fund_holdings.listing(symbol), fund_holdings.pieces(symbol)
    rows = [] if own is None else [h for h in own.rows if h.kind != "cash"]
    companies = fund_holdings.inside(found) if found and set(found) != {symbol} else []    # only if it holds other funds
    started = num(info.get("fundInceptionDate"))
    return {
        "symbol": symbol, "name": info.get("longName") or info.get("shortName") or symbol, "currency": info.get("currency") or "USD",
        "kind": ", ".join(k for k in (info.get("category"), info.get("fundFamily")) if k), "bets": bets(info),
        "fee": yearly_fee(info, profile), "size": num(info.get("totalAssets")), "yield": num(info.get("yield")),
        "started": datetime.fromtimestamp(started, timezone.utc).date().isoformat() if started else None,
        "turnover": profile.get("turnover"), "assets": profile.get("assets", []), "sectors": profile.get("sectors", []),
        "ratings": profile.get("ratings", []) if in_bonds >= 0.05 else [], "about": profile.get("about", ""),
        "holdings": [{"symbol": h.symbol, "name": h.name, "part": h.part, "fund": h.kind == "fund"} for h in rows[:SHOWN]],
        "count": len(rows), "top_ten": sum(h.part for h in rows[:10]) if rows else None,
        "listed": None if own is None else {"source": own.source, "date": own.date, "complete": own.complete, "known": own.known},
        "companies": companies[:SHOWN], "company_count": len(companies), "through": about_list(symbol, found) if companies else None}


def common(found_a, found_b, assets_a, assets_b):
    """fund_holdings.overlap of two funds, where the most it can be also fits what each of them invests in."""
    result = fund_holdings.overlap(found_a, found_b)
    result["high"] = max(result["low"], min(result["high"], most_alike(assets_a, assets_b)))
    return result


def compare(a, b):
    (a, info_a), (b, info_b) = open_fund(a), open_fund(b)
    if a == b:
        raise HTTPException(400, f"Both are {a}. Pick another fund to compare it with")
    found = [fund_holdings.pieces(s) for s in (a, b)]
    for symbol, pieces in zip((a, b), found):
        if not pieces or not any(p.listing.rows for p in pieces.values()):
            raise HTTPException(404, f"No free source says what {symbol} holds, so the overlap can't be worked out")
    profiles = [profile_of(s) for s in (a, b)]
    result = common(*found, *(p.get("assets") for p in profiles))
    about = [{"symbol": s, "name": info.get("longName") or s, "currency": info.get("currency") or "USD", "bets": bets(info), **about_list(s, pieces)}
             for s, info, pieces in zip((a, b), (info_a, info_b), found)]
    return {**result, "a": about[0], "b": about[1],
            "sectors": side_by_side(*(p.get("sectors") for p in profiles)), "assets": side_by_side(*(p.get("assets") for p in profiles)),
            "shared": result["shared"][:SHARED_SHOWN], "shared_count": len(result["shared"]),
            "only_a": result["only_a"][:ONLY_SHOWN], "only_b": result["only_b"][:ONLY_SHOWN]}


def funds_router():
    router = APIRouter()
    add_script(router, "research/funds.js")

    @router.get("/api/fund/{symbol}")
    @traced(how.fund)
    def fund(symbol: str):
        return fund_page(symbol)

    @router.get("/api/fund-overlap")
    def fund_overlap(a: str, b: str):
        return compare(a, b)

    return router
