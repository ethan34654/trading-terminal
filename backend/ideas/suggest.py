"""Stock ideas for the available paper cash: fixed rules pick the stocks, then whole-share amounts are worked out.

The rules are plain checks of price, profit and trend. They are not a forecast and haven't been shown to beat the market.
Nothing here places a trade.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Lock

import pandas as pd
import yfinance as yf

from backend.common.shared import num
from backend.common.yahoo import RETRY_SECONDS, sound, with_todays_close

# Large US companies from different industries, checked along with the user's watchlist.
# Utilities and real estate are left out, because these profit and cash flow rules don't suit them.
COMPANIES = {
    "AAPL": "Apple", "MSFT": "Microsoft", "NVDA": "NVIDIA", "AVGO": "Broadcom", "CRM": "Salesforce",
    "GOOGL": "Alphabet", "META": "Meta Platforms", "NFLX": "Netflix", "VZ": "Verizon",
    "AMZN": "Amazon", "HD": "Home Depot", "MCD": "McDonald's", "TJX": "TJX",
    "COST": "Costco", "WMT": "Walmart", "PG": "Procter & Gamble", "KO": "Coca-Cola", "PEP": "PepsiCo",
    "JNJ": "Johnson & Johnson", "UNH": "UnitedHealth", "LLY": "Eli Lilly", "ABBV": "AbbVie", "MRK": "Merck",
    "JPM": "JPMorgan Chase", "V": "Visa", "MA": "Mastercard",
    "CAT": "Caterpillar", "DE": "Deere", "UNP": "Union Pacific", "XOM": "Exxon Mobil", "CVX": "Chevron", "LIN": "Linde",
}
MAX_IDEAS = 5
MAX_PER_SECTOR = 2
MAX_WEIGHT = 0.10        # of the whole account in one stock, counting shares already owned
MIN_TOP_UP = 0.01        # of the whole account, so a stock near its limit isn't suggested for one more share
MIN_SCORE = 60           # out of 100
STRONG, WEAK = 0.65, 0.35    # share of a check's points that counts as a reason for or against

FACTS_SECONDS = 6 * 3600     # the full check, about 2 to 4 Yahoo requests per company
PRICE_SECONDS = 60           # latest prices, only for the stocks being suggested

facts_cache = {}     # symbol -> (time, facts)
loading = Lock()     # two open tabs share one round of downloads


class Unavailable(Exception):
    """No company could be checked."""


# ------------------------------------------------------------------ data
def skipped(symbol, reason, **known):
    return {"symbol": symbol, "name": COMPANIES.get(symbol, symbol), **known, "skip": reason}


def fetch(symbol):
    """Facts about one stock. Stocks the rules can't use come back with the reason under "skip"."""
    ticker = yf.Ticker(symbol)
    data = with_todays_close(ticker, ticker.history(period="1y", auto_adjust=True))
    close = sound(data, ["Close"], symbol).Close if "Close" in data else pd.Series(dtype=float)
    if close.empty:
        raise ValueError("no prices")    # an outage looks the same as a delisted stock, so try again soon
    if len(close) < 200:
        return skipped(symbol, f"Yahoo has {len(close)} days of prices, and the rules need 200")
    if datetime.now(timezone.utc) - close.index[-1].to_pydatetime() > timedelta(days=10):
        return skipped(symbol, "No recent prices")
    prices = {
        "price": float(close.iloc[-1]), "year_ago": float(close.iloc[0]),
        "average_50": float(close.tail(50).mean()), "average_200": float(close.tail(200).mean()),
        "worst_drop": float((close / close.cummax() - 1).min()),
        "year": [float(c) for c in close.iloc[::-5][::-1]],    # about one a week, for the small chart
        "year_days": [f"{d:%Y-%m-%d}" for d in close.index[::-5][::-1]],
    }
    if prices["price"] <= prices["average_200"]:
        return skipped(symbol, "Price is below its 200-day average", **prices)    # saves the requests below

    info = ticker.info or {}
    if not info.get("quoteType"):
        raise ValueError("no company data")
    if info["quoteType"] != "EQUITY":
        return skipped(symbol, "Not a single company, so the profit rules don't fit")
    if info.get("currency") != "USD" or info.get("financialCurrency", "USD") != "USD":
        return skipped(symbol, "Doesn't both trade and report in US dollars")
    if info.get("sector") in ("Real Estate", "Utilities"):
        return skipped(symbol, "The profit and cash flow rules don't suit real estate or utilities")
    return {"symbol": symbol, "name": info.get("longName") or COMPANIES.get(symbol, symbol), **prices, **company_figures(info, prices["price"])}


def company_figures(info, price, units=1):
    """What the checks need from Yahoo's company data. units: how many of Yahoo's price units are one of price's, such as 100 pence."""
    quoted, value = (num(info.get("currentPrice")) or 0) / units or price, num(info.get("marketCap"))
    return {
        "sector": info.get("sector") or "Unknown sector", "industry": info.get("industry"),
        "about": info.get("longBusinessSummary") or "",
        "eps": num(info.get("trailingEps")), "shares": value / quoted if value else None,
        "profit": num(info.get("netIncomeToCommon")), "cash_flow": num(info.get("freeCashflow")),
        "margin": num(info.get("profitMargins")), "sales_growth": num(info.get("revenueGrowth")),
        "debt": num(info.get("totalDebt")), "ebitda": num(info.get("ebitda")),
        "dividend": num(info.get("dividendRate")) or 0,
    }


def facts_for(symbol):
    hit = facts_cache.get(symbol)
    if hit and time.time() - hit[0] < (RETRY_SECONDS if hit[1].get("failed") else FACTS_SECONDS):
        return hit[1]
    try:
        facts = fetch(symbol)
    except Exception:
        facts = {**skipped(symbol, "Yahoo's data was unavailable"), "failed": True}
    facts["priced_at"] = time.time()
    facts_cache[symbol] = (time.time(), facts)
    return facts


def update_price(facts):
    """Keeps the older price if Yahoo doesn't answer. The page shows when each price is from."""
    try:
        ticker = yf.Ticker(facts["symbol"])
        close = with_todays_close(ticker, ticker.history(period="5d", auto_adjust=True))["Close"].dropna()
        facts["price"], facts["priced_at"] = float(close.iloc[-1]), time.time()
    except Exception:
        pass


# ------------------------------------------------------------------ rules
def ratios(f):
    """The numbers the checks use, at the latest price. None where Yahoo has no figure."""
    value = f["shares"] * f["price"] if f["shares"] else None
    return {
        "pe": f["price"] / f["eps"] if f["eps"] and f["eps"] > 0 else None,
        "cash_yield": f["cash_flow"] / value if f["cash_flow"] is not None and value else None,
        "margin": f["margin"], "sales_growth": f["sales_growth"],
        "debt_years": f["debt"] / f["ebitda"] if f["debt"] is not None and f["ebitda"] and f["ebitda"] > 0 else None,
        "year_change": f["price"] / f["year_ago"] - 1,
        "average_gap": f["average_50"] / f["average_200"] - 1,
        "dividend_yield": f["dividend"] / f["price"],
        "worst_drop": f["worst_drop"],
    }


# key, points, value that earns none, value that earns all, sentence, name when Yahoo has no figure
CHECKS = [
    ("pe", 20, 35, 15, lambda x: f"The price is {x:.0f} times the past year's profit per share (P/E)", "P/E"),
    ("cash_yield", 20, 0.01, 0.06, lambda x: f"Free cash flow is {x:.1%} of the company's market value", "free cash flow"),
    ("margin", 10, 0.05, 0.20, lambda x: f"It keeps {x:.0%} of sales as profit" if x >= 0 else f"Its loss is {-x:.0%} of sales", "profit margin"),
    ("sales_growth", 10, 0, 0.10, lambda x: f"Latest quarter's sales were {'up' if x >= 0 else 'down'} {abs(x):.0%} on a year earlier", "sales growth"),
    ("debt_years", 10, 4, 1.5, lambda x: f"Debt is {x:.1f} times yearly earnings before interest, tax and depreciation", "debt"),
    ("year_change", 15, 0, 0.25, lambda x: f"The price is {'up' if x >= 0 else 'down'} {abs(x):.0%} over a year, with dividends", "yearly change"),
    ("average_gap", 15, 0, 0.05, lambda x: f"The 50-day average is {abs(x):.0%} {'above' if x >= 0 else 'below'} the 200-day average", "price trend"),
]
NOT_FOR_FINANCIALS = ("cash_yield", "debt_years")    # borrowing and lending is their business


def pe_fits(f, pe):
    """Right after a stock split, profit per share can still be in old shares and make the P/E look far too low."""
    if not f["profit"] or f["profit"] <= 0 or not f["shares"]:
        return True
    return 1 / 1.4 < pe / (f["shares"] * f["price"] / f["profit"]) < 1.4


def judge(f):
    """The score and its reasons, or why the stock fails a rule that every suggestion must pass."""
    if f.get("skip"):
        return {"reason": f["skip"]}
    if f["price"] <= f["average_200"]:
        return {"reason": "Price is below its 200-day average"}
    r = ratios(f)
    if f["eps"] is None:
        return {"reason": "Yahoo has no profit per share for it"}
    if r["pe"] is None:
        return {"reason": "Made a loss over the past year"}
    if not pe_fits(f, r["pe"]):
        return {"reason": "Yahoo's profit per share and total profit don't match, so its P/E can't be trusted"}
    financial = f["sector"] == "Financial Services"
    if not financial and f["cash_flow"] is None:
        return {"reason": "Yahoo has no free cash flow figure for it"}
    if not financial and f["cash_flow"] <= 0:
        return {"reason": "Spent more cash than it brought in over the past year"}

    result = {**grade(r, financial), "ratios": r}
    if result["score"] < MIN_SCORE:
        result["reason"] = f"Scored below {MIN_SCORE}"
    return result


def grade(r, financial, failed=None, skip_missing=False):
    """The score out of 100 and what is for and against the stock. sell_ideas.py uses it too.

    failed: {check: sentence} for checks that earn nothing whatever the number is. skip_missing: a missing figure is left
    out instead of earning nothing. The score is then about the other checks, or None if those are under half of the points.
    """
    failed = failed or {}
    earned = possible = known = 0
    strengths, weaknesses = [], []
    for key, points, worst, best, sentence, name in CHECKS:
        if financial and key in NOT_FOR_FINANCIALS:
            continue
        possible += points
        if key in failed:
            known += points
            weaknesses.append(failed[key])
            continue
        if r[key] is None:
            if not skip_missing:
                weaknesses.append(f"Yahoo has no {name} figure, which counts as zero points")
            continue
        known += points
        part = max(0, min(1, (r[key] - worst) / (best - worst)))
        earned += points * part
        if part >= STRONG:
            strengths.append(sentence(r[key]))
        elif part <= WEAK:
            weaknesses.append(sentence(r[key]))
    if skip_missing:
        score = round(100 * earned / known) if known >= possible / 2 else None
    else:
        score = round(100 * earned / possible)
    return {"score": score, "strengths": strengths, "weaknesses": weaknesses}


# ------------------------------------------------------------------ amounts
def choose(ranked, slots, cash, total, held):
    """The best stocks that fit when cash is split into equal slots, and why each of the others was left out."""
    ideas, left_out, sectors = [], {}, {}
    for f in ranked:
        symbol, price = f["symbol"], f["price"]
        room = total * MAX_WEIGHT - held.get(symbol, 0)
        budget = min(room, cash / slots)
        if len(ideas) == slots:
            left_out[symbol] = "Passed, but others ranked higher"
        elif price > room or room < total * MIN_TOP_UP:
            left_out[symbol] = (f"Passed, but you already own close to {MAX_WEIGHT:.0%} of your account in it" if held.get(symbol)
                                else f"Passed, but one share is more than {MAX_WEIGHT:.0%} of your account")
        elif sectors.get(f["sector"], 0) == MAX_PER_SECTOR:
            left_out[symbol] = f"Passed, but {MAX_PER_SECTOR} higher-ranked ideas are in the same sector"
        elif price > budget:
            left_out[symbol] = "Passed, but one share costs more than its part of your cash"
        else:
            sectors[f["sector"]] = sectors.get(f["sector"], 0) + 1
            shares = int(budget // price)
            ideas.append({"symbol": symbol, "shares": shares, "cost": shares * price})
    return ideas, left_out


def allocate(ranked, cash, total, held):
    """Splits cash over as many stocks as possible, up to MAX_IDEAS. Little cash means fewer stocks."""
    best = [], {}
    for slots in range(MAX_IDEAS, 0, -1):
        found = choose(ranked, slots, cash, total, held)
        if len(found[0]) >= len(best[0]):
            best = found
        if len(found[0]) == slots:
            break
    return best


def suggest(watchlist, cash, total, held):
    """held: {symbol: value of the shares owned}"""
    symbols = list(dict.fromkeys([*COMPANIES, *watchlist]))
    with loading, ThreadPoolExecutor(4) as pool:
        facts = {f["symbol"]: f for f in pool.map(facts_for, symbols)}
        failed = [s for s, f in facts.items() if f.get("failed")]
        if len(failed) == len(symbols):
            raise Unavailable
        # A new price can change a stock's score or drop it, so repeat until every idea has a recent price
        tried = set()
        while True:
            judged = {s: judge(f) for s, f in facts.items()}
            passed = [facts[s] for s, j in judged.items() if "reason" not in j]
            passed.sort(key=lambda f: (-judged[f["symbol"]]["score"], f["symbol"]))
            ideas, left_out = allocate(passed, cash, total, held)
            old = [i["symbol"] for i in ideas if i["symbol"] not in tried
                   and time.time() - facts[i["symbol"]]["priced_at"] > PRICE_SECONDS]
            if not old:
                break
            tried.update(old)
            list(pool.map(update_price, [facts[s] for s in old]))

    for idea in ideas:
        f, j = facts[idea["symbol"]], judged[idea["symbol"]]
        idea.update({k: f[k] for k in ("name", "sector", "industry", "about", "price", "priced_at", "year", "year_days")})
        idea.update({k: j[k] for k in ("score", "strengths", "weaknesses", "ratios")})
        idea["owned"] = held.get(idea["symbol"], 0)
        idea["weight"] = (idea["owned"] + idea["cost"]) / total
    chosen = {i["symbol"] for i in ideas}
    others = [{"symbol": s, "name": facts[s]["name"], "score": j.get("score"), "reason": j.get("reason") or left_out[s]}
              for s, j in judged.items() if s not in chosen]
    others.sort(key=lambda o: (-(o["score"] if o["score"] is not None else -1), o["symbol"]))
    return {
        "cash": cash, "cash_left": cash - sum(i["cost"] for i in ideas), "ideas": ideas, "others": others,
        "passed": len(passed), "checked": len(symbols) - len(failed), "failed": failed,
        "checked_at": min(facts_cache[s][0] for s in symbols if s not in failed),
        "rules": {"max_ideas": MAX_IDEAS, "max_per_sector": MAX_PER_SECTOR, "max_weight": MAX_WEIGHT, "min_score": MIN_SCORE},
    }
