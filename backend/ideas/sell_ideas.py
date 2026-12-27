"""Which of your own stocks to consider selling: the other side of the stock ideas in suggest.py.

Two rules. Sell all of a stock that is falling and scores poorly on the same checks that the buying ideas use, or sell part
of a company that has become too large a part of the account. Between "good enough to buy" and "weak enough to sell" lies a
wide middle where nothing is suggested, so a stock doesn't go back and forth. The rules are not a forecast and haven't been
tested on past prices. Nothing here places a trade.

A figure that Yahoo doesn't have is left out here, while it counts against a stock in suggest.py. Missing data should
neither make you buy nor sell.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from math import ceil

import pandas as pd

from backend.common.currencies import SMALL_UNITS
from backend.common.yahoo import finished_closes
from backend.ideas.suggest import MAX_WEIGHT, company_figures, grade, pe_fits, ratios
from backend.portfolio.performance import MARKET_TIME
from backend.trade.stock import company

MAX_SCORE = 40         # out of 100. Below this, a falling stock is one to sell. Buying takes 60
TRIM_ABOVE = 0.15      # of the whole account in one company. Selling goes back to MAX_WEIGHT, where buying stops too
MIN_CLOSES = 200       # as in suggest.py
NO_SCORE_FOR = ("Real Estate", "Utilities")


# ------------------------------------------------------------------ data
def price_facts(symbol, price, day):
    """The past year with dividends counted, ending in the latest price, or None without enough prices.

    price: the latest one in the stock's own currency, from this day. The earlier closes come from the day's memory in yahoo.py.
    """
    closes = finished_closes(symbol, datetime.now(MARKET_TIME).date() - timedelta(days=365))
    if closes is None:
        return None
    closes = closes[closes.index < pd.Timestamp(day)]
    year, days = [*map(float, closes), price], [*(f"{d:%Y-%m-%d}" for d in closes.index), day]
    if len(year) < MIN_CLOSES:
        return {"days": len(year)}
    line = pd.Series(year)
    return {"price": price, "year_ago": year[0], "average_50": float(line.tail(50).mean()), "average_200": float(line.tail(200).mean()),
            "worst_drop": float((line / line.cummax() - 1).min()),
            "year": year[::-5][::-1], "year_days": days[::-5][::-1]}    # about one a week, for the small chart


# ------------------------------------------------------------------ rules
def score(info, prices):
    """grade()'s answer for a stock you own, with its ratios. info: Yahoo's company data."""
    currency, units = SMALL_UNITS.get(info.get("currency"), (info.get("currency"), 1))
    f = {**prices, **company_figures(info, prices["price"], units)}
    # Profit and cash flow in another currency than the price can't be put next to it
    if info.get("financialCurrency", currency) != currency:
        f.update(eps=None, cash_flow=None)
    r, failed = ratios(f), {}
    if f["eps"] is not None and f["eps"] <= 0:
        failed["pe"] = "It made a loss over the past year"
    elif r["pe"] and not pe_fits(f, r["pe"]):
        r["pe"] = None
    if f["cash_flow"] is not None and f["cash_flow"] <= 0:
        failed["cash_yield"] = "It spent more cash than it brought in over the past year"
    return {**grade(r, f["sector"] == "Financial Services", failed, skip_missing=True), "ratios": r}


def check(holding, total, calls=False):
    """One holding with what to do: "sell" with a number of shares, or "keep" with the reason.

    holding: a row of the portfolio. total: the whole account. calls: whether you sold calls on it, which
    these shares may back.
    """
    symbol, qty, value = holding["symbol"], holding["qty"], holding["value"]
    weight = value / total if total > 0 else 0
    row = {"symbol": symbol, "name": symbol, "owned": qty, "value": value, "weight": weight, "score": None}

    def keep(reason, **more):
        return {**row, "action": "keep", "reason": reason, **more}

    if holding["old_price"]:
        return keep("Its newest price is too old to judge it. It may no longer trade")
    info = company(symbol)
    if not info:
        return keep("Yahoo's data was unavailable", failed=True)
    row["name"] = info.get("longName") or info.get("shortName") or symbol
    if info.get("quoteType") != "EQUITY":
        return keep("A fund or something else that isn't a single company, so these rules don't fit")

    prices = price_facts(symbol, holding["local_price"], holding["price_date"])
    known = bool(prices) and "price" in prices
    judged = {"score": None, "strengths": [], "weaknesses": []}
    falling = False
    if not known:
        reason = f"Yahoo has {prices['days']} days of prices, and the rules need {MIN_CLOSES}" if prices else "Yahoo's past prices were unavailable"
    elif info.get("sector") in NO_SCORE_FOR:
        reason = "The profit and cash flow rules don't suit real estate or utilities"
    else:
        judged = score(info, prices)
        falling = prices["price"] < prices["average_200"]
        if judged["score"] is None:
            reason = "Yahoo has too few figures to score it"
        elif not falling:
            reason = "Its price isn't below its 200-day average"
        else:
            reason = f"Its price is below its 200-day average, but it scores {judged['score']}, and only below {MAX_SCORE} counts"
    row["score"] = judged["score"]

    why = []
    if falling and judged["score"] is not None and judged["score"] < MAX_SCORE:
        shares, kind = qty, "all"
        why = f"The price is {1 - prices['price'] / prices['average_200']:.1%} below its 200-day average"
    elif weight > TRIM_ABOVE:
        if qty == 1:
            return keep(f"It is {weight:.0%} of your account, but you own one share, so there is no part to sell")
        # Rounded up, so that what is left is at or below the limit where one share isn't already more than that
        shares, kind = min(qty - 1, ceil((value - total * MAX_WEIGHT) / holding["price"])), "part"
        why = f"It is {weight:.0%} of your account, so bad news about this one company would hit you hard"
    else:
        return keep(reason, failed=prices is None)

    return {
        **row, "action": "sell", "kind": kind, "shares": shares, "calls": calls, "proceeds": shares * holding["price"],
        "gain": shares * (holding["price"] - holding["avg"]), "weight_after": (value - shares * holding["price"]) / total if total > 0 else 0,
        "price": holding["local_price"], "currency": holding["currency"], "price_date": holding["price_date"],
        "sector": info.get("sector") or "Unknown sector", "industry": info.get("industry"),
        "why": [why, *judged["weaknesses"]], "against": judged["strengths"], "ratios": judged.get("ratios"), "year": prices["year"] if known else [], "year_days": prices["year_days"] if known else [],
    }


def sell_ideas(account):
    """account: the answer of /api/portfolio. Amounts are in the portfolio's currency, and prices in the stock's own."""
    called = {o["symbol"] for o in account["options"] if o["kind"] == "call" and o["contracts"] < 0}
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(lambda h: check(h, account["total"], h["symbol"] in called), account["holdings"]))
    ideas = sorted((r for r in rows if r["action"] == "sell"), key=lambda r: (r["kind"] != "all", -r["value"], r["symbol"]))
    keep = sorted((r for r in rows if r["action"] == "keep"), key=lambda r: (-r["value"], r["symbol"]))
    return {"ideas": ideas, "keep": keep, "owned": len(rows), "proceeds": sum(i["proceeds"] for i in ideas), "currency": account["currency"],
            "failed": [r["symbol"] for r in keep if r.get("failed")],
            "rules": {"max_score": MAX_SCORE, "trim_above": TRIM_ABOVE, "max_weight": MAX_WEIGHT}}
