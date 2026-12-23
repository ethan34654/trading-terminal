"""Stock Intelligence: scores from 0 to 100 for a company's results, price trend, valuation and risk, and what each is based on.

The rules are the app's own. Each measure earns nothing at one value and everything at another, with a straight line between them.
A category's score is the average of its measures by their points. Nobody has tested whether high scores lead to high returns.

A figure Yahoo doesn't have is left out and never counts as zero, but a category needs figures for half of its points. A result
that is bad in itself, such as the P/E of a company with a loss, does count as zero. The page works out the total, because the
person decides how much each category counts.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

import metrics
import stock
from competitors import YEARS, yearly_growth
from figures import NEVER, Figures
from metrics import FUND, YEAR
from suggest import num
from technical import RSI_DAYS, macd, rsi
from valuation import MIN_PEERS, MULTIPLES, clean, industry_peers, multiples, peer_row

ENOUGH = 0.5            # of a category's points must have figures
HALF_YEAR = 126         # trading days
WORST_PART = 0.05       # of the days, for the average bad day
STALE_DAYS = 7
NO_YEAR = "It has less than a year of prices"

CATEGORIES = [
    ("fundamental", "Fundamental", "How profitable the company is, how fast it grows and how it carries its debt"),
    ("technical", "Technical", "How strong the price trend is"),
    ("valuation", "Valuation", "How cheap the stock is. A higher score is cheaper"),
    ("risk", "Risk", "How steady the price has been. A higher score is steadier"),
]


# ------------------------------------------------------------------ scoring
def measure(name, value, kind, period, points, zero_at, full_at, missing=None, fails=None):
    """One line of a category. missing: why there is no value. fails: why it earns nothing although there is no value."""
    if value is not None:
        score = float(np.clip((value - zero_at) / (full_at - zero_at), 0, 1)) * 100
    else:
        score = 0.0 if fails else None
    return {"name": name, "value": value, "kind": kind, "period": period, "points": points, "score": score,
            "zero_at": zero_at, "full_at": full_at, "rule": None, "missing": None if value is not None else fails or missing or stock.NO_FIGURE}


def total(measures):
    """(score or None, part of the points that has figures)"""
    counted = [m for m in measures if m["score"] is not None]
    points = sum(m["points"] for m in counted)
    covered = points / sum(m["points"] for m in measures)
    return sum(m["score"] * m["points"] for m in counted) / points if covered >= ENOUGH else None, covered


def fundamental(info, facts, figures):
    """figures: from figures.py, or None if Yahoo didn't answer."""
    financial = info.get("sector") == "Financial Services"
    ebitda, debt = num(info.get("ebitda")), num(info.get("totalDebt"))

    def line(name, points, zero_at, full_at, fails=None):
        f = facts[name]
        return measure(name, f["value"], f["kind"], f["period"], points, zero_at, full_at, f["missing"], fails)

    def yearly(name, key, points, zero_at, full_at, fails):
        found = figures[key] if figures else []
        f = yearly_growth(name, found)
        now_negative = len(found) > YEARS and found[-1][1] <= 0
        return measure(name, f["value"], f["kind"], f["period"], points, zero_at, full_at, f["missing"], fails if now_negative else None)

    lines = [
        line("Profit margin", 20, 0, 0.30),
        line("Return on equity", 15, 0, 0.30),
        yearly("Sales growth a year", "sales_years", 15, 0, 0.25, "It had no sales in the latest fiscal year"),
        yearly("Profit growth a year", "profit_years", 15, 0, 0.25, "It made a loss in the latest fiscal year"),
        line("Sales growth", 10, 0, 0.25),
    ]
    if not financial:    # customers' money flows through a bank's cash and debt, so these say little there
        cash = figures and figures["cash_margin"]
        lines += [
            measure("Free cash flow margin", None if cash in (None, NEVER) else cash / 100, "percent", "Free cash flow as part of sales, latest 12 months in the cash flow statement",
                    10, 0, 0.30, fails="It has no sales and spent more cash than it brought in" if cash == NEVER else None),
            line("Debt to EBITDA", 10, 4, 1, "It has debt, and its earnings before interest, tax and depreciation were negative" if debt and ebitda is not None and ebitda <= 0 else None),
            line("Current ratio", 5, 0.75, 1.5),
        ]
    return lines


def technical(closes, market):
    """closes and market: about two years of finished days, adjusted for splits and dividends."""
    price, days = float(closes.iloc[-1]), len(closes)
    average = lambda n: float(closes.tail(n).mean()) if days >= n else None
    long, short = average(200), average(50)
    new = f"It has only {days} days of prices"

    def ahead(n):
        """The return over n trading days next to the market's over the same days."""
        if days <= n:
            return None
        start = closes.index[-n - 1]
        then = market[market.index <= start]
        now = market[market.index <= closes.index[-1]]
        return (price / float(closes.iloc[-n - 1]) - 1) - float(now.iloc[-1] / then.iloc[-1] - 1) if len(then) else None

    line, signal = macd(closes)
    gap = float(line.iloc[-1] - signal.iloc[-1]) / price
    strength = measure(f"RSI, {RSI_DAYS} days", float(rsi(closes).iloc[-1]) if days > RSI_DAYS else None, "number", "Speed of recent moves, from 0 to 100", 10, 0, 1, new)
    if strength["value"] is not None:
        strength["score"] = float(np.interp(strength["value"], [20, 50, 65, 85], [0, 100, 100, 0]))
    strength["rule"] = "100 between 50 and 65, 0 below 20 or above 85"
    return [
        measure("Price against its 200-day average", price / long - 1 if long else None, "change", "At the latest close", 25, -0.10, 0.10, new),
        measure("50-day against 200-day average", short / long - 1 if long else None, "change", "At the latest close", 20, -0.05, 0.05, new),
        measure("Half a year against the S&P 500", ahead(HALF_YEAR), "points", f"Return over {HALF_YEAR} trading days minus that of {FUND}", 20, -0.15, 0.15, new),
        measure("A year against the S&P 500", ahead(YEAR), "points", f"Return over {YEAR} trading days minus that of {FUND}", 15, -0.25, 0.25, new),
        strength,
        measure("MACD against its signal line", gap if np.isfinite(gap) else None, "small change", "The gap as part of the price", 10, -0.005, 0.005, new),
    ]


def against_industry(own, peers):
    """How far the company's multiples are above (+) or below (-) the middle of similar companies: (middle gap or None, how many)."""
    gaps = []
    for name in MULTIPLES:
        theirs = [p["multiples"][name] for p in peers if p["multiples"][name] is not None]
        if own[name][0] is not None and len(theirs) >= MIN_PEERS:
            gaps.append(own[name][0] / median(theirs) - 1)
    return (median(gaps) if gaps else None), len(gaps)


def valuation(info, facts, price, figures, peers):
    """peers: valuation.py's rows of the similar companies that have figures."""
    def line(name, points, zero_at, full_at, figure, fails):
        f, raw = facts[name], num(info.get(figure))
        foreign = (info.get("financialCurrency") or "USD") != "USD"
        return measure(name, f["value"], f["kind"], f["period"], points, zero_at, full_at, f["missing"],
                       fails if raw is not None and raw <= 0 and not foreign else None)

    lines = [
        line("P/E", 25, 40, 12, "trailingEps", "It made a loss"),
        line("Forward P/E", 20, 35, 10, "forwardEps", "Analysts expect a loss"),
    ]
    if info.get("sector") != "Financial Services":
        lines.append(line("EV/EBITDA", 15, 25, 8, "ebitda", "Earnings before interest, tax and depreciation were negative"))
        value, sales = facts["Market value"]["value"], num(info.get("totalRevenue"))
        cash = figures and figures["cash_margin"]
        # The reason a foreign company has no multiples goes for this one too
        blocked = facts["Free cash flow yield"]["missing"] if (info.get("financialCurrency") or "USD") != "USD" else None
        known = cash not in (None, NEVER) and value and sales and not blocked
        lines.append(measure("Free cash flow yield", cash / 100 * sales / value if known else None, "percent",
                             "Free cash flow in the cash flow statement as part of market value, latest 12 months", 15, 0, 0.06, blocked,
                             "It has no sales and spent more cash than it brought in" if cash == NEVER else None))
    gap, used = against_industry(multiples(info, price), peers)
    lines.append(measure("Against similar companies", gap, "change", f"Middle of {used} multiple{'s' * (used != 1)}, next to {', '.join(p['symbol'] for p in peers)}" if gap is not None else "",
                         25, 0.50, -0.40, "There are too few similar companies with the same figures"))
    return lines


def risk(closes, market):
    returns = closes.pct_change().dropna().tail(YEAR)
    both = pd.concat([returns, market.pct_change()], axis=1, join="inner").dropna()
    full = len(returns) == YEAR
    worst = returns.nsmallest(max(1, int(len(returns) * WORST_PART)))
    past = "Past year of daily prices"
    return [
        measure("Volatility", metrics.volatility(returns) if full else None, "percent", f"How much a year's return typically varies. {past}", 35, 0.60, 0.15, NO_YEAR),
        measure("Biggest drop", float((closes / closes.cummax() - 1).min()) if full else None, "change", f"From a high to a later low, since {stock.written(closes.index[0])}", 30, -0.60, -0.10, NO_YEAR),
        measure("Beta", metrics.beta(both.iloc[:, 0], both.iloc[:, 1]) if full else None, "number", f"How much it moves with the S&P 500, where 1 is the same. {past}", 15, 2, 0.6, NO_YEAR),
        measure("Average bad day", float(worst.mean()) if full else None, "change", f"Average of its worst {WORST_PART:.0%} of days. {past}", 20, -0.07, -0.015, NO_YEAR),
    ]


# ------------------------------------------------------------------ data
def load(symbol, figures):
    """Everything a score needs. figures: from figures.py, or None."""
    for wait in (0, 1, 3):    # Yahoo sometimes refuses the first requests after the app starts
        time.sleep(wait)
        info = stock.company(symbol)
        if info and not stock.incomplete(info):
            break
    else:
        raise HTTPException(502, f"Yahoo has no company figures for {symbol} right now. Check the ticker, or try again shortly.")
    if info["quoteType"] != "EQUITY":
        raise HTTPException(400, f"{symbol} isn't a single company, so these scores don't fit")
    if info.get("currency") != "USD":
        raise HTTPException(400, "Only USD stocks are supported for now")
    closes, market = metrics.load(symbol), metrics.load(FUND)
    if closes is None or market is None:
        raise HTTPException(502, f"Yahoo didn't send past prices for {symbol if closes is None else FUND}. Try again in 15 minutes.")
    if market.index[-1] - closes.index[-1] > pd.Timedelta(days=STALE_DAYS):
        raise HTTPException(400, f"{symbol} has no recent prices")
    return info, closes, market, figures


def score(symbol, figures):
    info, closes, market, figures = load(symbol, figures)
    with ThreadPoolExecutor(6) as pool:
        peers = [p for p in pool.map(peer_row, industry_peers(info)) if "multiples" in p]
    price = float(closes.iloc[-1])
    facts = {f["name"]: f for group in stock.company_groups(info, price) for f in group["facts"]}
    lines = {"fundamental": fundamental(info, facts, figures), "technical": technical(closes, market),
             "valuation": valuation(info, facts, price, figures, peers), "risk": risk(closes, market)}
    categories = []
    for key, name, about in CATEGORIES:
        value, covered = total(lines[key])
        categories.append({"key": key, "name": name, "about": about, "score": value, "covered": covered, "measures": lines[key]})
    read = stock.cache.get(symbol)
    return {"symbol": symbol, "name": info.get("longName") or info.get("shortName") or symbol, "sector": info.get("sector") or "",
            "industry": info.get("industry") or "", "price": price, "price_day": closes.index[-1].strftime("%Y-%m-%d"),
            "read": datetime.fromtimestamp(read[0], timezone.utc).isoformat() if read else None, "categories": categories}


def fits(returns, weights):
    """How a stock's daily returns moved with the holdings, together and one by one. returns: the stock first, then holdings."""
    alone = returns.iloc[:, 0]
    each = {s: float(alone.corr(returns[s])) for s in weights.index}
    together = returns[weights.index] @ (weights / weights.sum())
    return float(alone.corr(together)), each


# ------------------------------------------------------------------ routes
def intelligence_router(connect, portfolio):
    """connect and portfolio: app.py's, passed in because app.py imports this file."""
    router = APIRouter()
    figures = Figures(connect)

    @router.get("/intelligence.js")
    def script():
        return FileResponse(Path(__file__).parent / "intelligence.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/intelligence/{symbol}")
    def scores(symbol: str):
        symbol = clean(symbol)
        return score(symbol, figures.get([symbol])[0].get(symbol))

    @router.get("/api/intelligence/{symbol}/peers")
    def similar(symbol: str):
        """The scores of the largest companies in the same industry, by the same rules."""
        info = stock.company(clean(symbol))
        if info is None:
            raise HTTPException(502, "Company data unavailable, try again shortly")
        symbols = industry_peers(info)
        found = figures.get(symbols)[0]

        def one(peer):
            try:
                made = score(peer, found.get(peer))
            except HTTPException as e:
                return {"symbol": peer, "problem": e.detail}
            return {"symbol": peer, "name": made["name"], "categories": [{"key": c["key"], "score": c["score"]} for c in made["categories"]]}

        with ThreadPoolExecutor(3) as pool:
            return {"industry": info.get("industry") or "", "companies": list(pool.map(one, symbols))}

    @router.get("/api/intelligence/{symbol}/portfolio")
    def with_portfolio(symbol: str):
        """How the stock moved with today's other holdings over the past year."""
        symbol = clean(symbol)
        account = portfolio()
        values = {h["symbol"]: h["value"] for h in account["holdings"] if h["symbol"] != symbol}
        owned = next((h["value"] for h in account["holdings"] if h["symbol"] == symbol), 0)
        result = {"owned": owned / account["total"] if account["total"] else 0, "together": None, "stocks": [], "left_out": {}}
        if not values:
            return result
        returns, left_out = metrics.daily_returns([symbol, *values])
        if symbol in left_out:
            raise HTTPException(400, f"{symbol} can't be compared, because {left_out[symbol]}")
        weights = pd.Series({s: v for s, v in values.items() if s not in left_out}, dtype=float)
        if weights.empty:
            return {**result, "left_out": left_out}
        past = returns.tail(YEAR)
        columns = pd.concat([past[symbol].rename("this stock"), past[weights.index]], axis=1)
        together, each = fits(columns, weights)
        return {**result, "together": together if np.isfinite(together) else None, "left_out": left_out,
                "from": past.index[0].strftime("%Y-%m-%d"), "to": past.index[-1].strftime("%Y-%m-%d"),
                "stocks": [{"symbol": s, "with": c, "part": float(weights[s] / account["total"])}
                           for s, c in sorted(each.items(), key=lambda x: -x[1]) if np.isfinite(c)]}

    return router
