"""The risk of one stock: its equity beta, its asset beta without the effect of debt, an estimate of its debt beta, and its price swings.

Equity beta, debt and tax are the ones the DCF uses, so the two agree. Asset beta takes out the debt with Hamada's formula,
which counts the debt as free of risk, as most financial software does. Debt beta can't be measured with free data, because a
company's bonds have no free prices. It is estimated from how easily the company pays its interest, or left out.
"""
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException

from backend.common.shared import add_script, clean, num
from backend.common.yahoo import OLD_PRICE_DAYS, finished_closes
from backend.portfolio.risk.metrics import FUND, YEAR, beta, today, volatility
from backend.research import dcf
from backend.trade.stock import FUNDS, company
from backend.trails import company as how, traced

HISTORY = pd.DateOffset(years=5, days=40)    # 60 whole months need the end of the month before them
MONTHS, FEWEST_MONTHS = 60, 24
WEEKS = 104
MARKET_WEIGHT = 1 / 3        # of the market's beta of 1 in an adjusted beta

# How often operating profit pays the interest -> the rating that usually goes with it, and what such a company pays above
# US Treasury bonds. Aswath Damodaran's table for large companies, January 2026: https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/ratings.html
RATINGS = [(8.5, "AAA", 0.0040), (6.5, "AA", 0.0055), (5.5, "A+", 0.0070), (4.25, "A", 0.0078), (3, "A-", 0.0089), (2.5, "BBB", 0.0111),
           (2.25, "BB+", 0.0138), (2, "BB", 0.0184), (1.75, "B+", 0.0275), (1.5, "B", 0.0321)]
LARGE = 5000                 # $ millions of market value, from where that table fits

# Why debt can't be taken out for some of the kinds in dcf.special
NO_ASSET_BETA = {
    "bank": "A bank borrows to lend, so its debt is part of the business and can't be taken out",
    "insurer": "An insurer's largest debts are claims it will pay, which this debt figure leaves out",
    "lender": "Much of its debt pays for loans to its customers, so it is part of the business and can't be taken out",
    "no operating income": "It seems to be a lender or investment firm, whose debt is part of the business and can't be taken out",
    "broker": "Brokers and investment banks borrow to trade and lend, so their debt is part of the business and can't be taken out",
}

router = APIRouter()


def yahoos_beta(symbol, info):
    """Yahoo's beta against the S&P 500, or None. A fund's or a foreign stock's is against its own market, so that isn't used."""
    if not info or info["quoteType"] != "EQUITY" or info.get("currency") != "USD":
        return None
    found = num(info.get("beta"))
    if found is None:    # Yahoo leaves it out at times, and the DCF may have it from another request
        try:
            found = dcf.statements(symbol)["beta"]
        except HTTPException:
            pass
    return found


# ------------------------------------------------------------------ prices
def returns_of(stock, market, rule):
    """Returns of both over whole weeks or months. rule: pandas' name for them. The one that isn't over yet is left out."""
    both = pd.DataFrame({name: closes.resample(rule).last() for name, closes in (("stock", stock), ("market", market))})
    both = both[both.index <= market.index[-1] + pd.offsets.BDay(1) - pd.Timedelta(days=1)]
    return both.pct_change(fill_method=None).dropna()


def by_month(stock, market):
    """Beta over the past 5 years of months with its likely range, how much of the moves it explains, and every month."""
    both = returns_of(stock, market, "ME").tail(MONTHS)
    if len(both) < FEWEST_MONTHS:
        return None
    slope = beta(both.stock, both.market)
    level = float(both.stock.mean() - slope * both.market.mean())
    left = both.stock - level - slope * both.market
    spread = float(np.sqrt(left @ left / (len(both) - 2) / ((both.market - both.market.mean()) ** 2).sum()))
    return {"beta": slope, "low": slope - 2 * spread, "high": slope + 2 * spread, "level": level,
            "explained": float(np.corrcoef(both.stock, both.market)[0, 1] ** 2) if both.stock.std() else 0.0,
            "points": [{"month": day.strftime("%Y-%m-%d"), "stock": float(s), "market": float(m)} for day, s, m in both.itertuples()]}


def by_week(stock, market):
    """Beta over the 2 years before each week, from weekly returns, or None without 2 years of prices."""
    both = returns_of(stock, market, "W-FRI")
    moving = (both.stock.rolling(WEEKS).cov(both.market) / both.market.rolling(WEEKS).var()).dropna()
    if moving.empty:
        return None
    return {"beta": float(moving.iloc[-1]), "dates": list(moving.index.strftime("%Y-%m-%d")), "values": moving.tolist()}


def swings(closes):
    """Volatility over the past year, and the biggest fall from a high in the prices there are."""
    falls = closes / closes.cummax() - 1
    return {"volatility": volatility(closes.pct_change().iloc[-YEAR:]) if len(closes) > YEAR else None, "fall": float(-falls.min())}


def from_prices(symbol):
    """What past prices say, or why they say nothing."""
    start = today() - HISTORY
    with ThreadPoolExecutor(2) as pool:
        stock, market = pool.map(lambda s: finished_closes(s, start), (symbol, FUND))
    if stock is None or market is None or stock.empty or market.empty:
        return {"problem": "Yahoo didn't send past prices, so only its own beta is shown. Try again in 15 minutes."}
    if (market.index[-1] - stock.index[-1]).days > OLD_PRICE_DAYS:
        return {"problem": "The stock has no recent prices, so nothing is measured from them."}
    return {"problem": None, "month": by_month(stock, market), "week": by_week(stock, market), "since": stock.index[0].strftime("%Y-%m-%d"),
            "swings": swings(stock), "market_swings": swings(market[market.index >= stock.index[0]])}


# ------------------------------------------------------------------ debt
def asset_beta(equity_beta, debt, equity, tax, debt_beta=0.0):
    """Equity beta without the extra risk that debt adds. With a debt beta of 0 this is Hamada's formula."""
    owed = debt * (1 - tax)
    return (equity_beta * equity + debt_beta * owed) / (equity + owed)


def usual_rating(times):
    """(rating, extra interest) that usually goes with an interest coverage, or None below the table."""
    return next(((rating, extra) for least, rating, extra in RATINGS if times > least), None)


def kind_of(data):
    """What makes the company's debt unlike an ordinary company's: a key of NO_ASSET_BETA, "property", or None. data: dcf.reported's, with years."""
    return "broker" if "capital markets" in (data["industry"] or "").lower() else dcf.special(data)


def debt_beta(last, equity):
    """A rough estimate: the extra interest of companies that pay their interest as easily, over the extra return of stocks."""
    def none(why):
        return {"value": None, "missing": why}

    profit, interest = last["operating_income"], abs(last["interest_expense"] or 0)
    if not last["total_debt"]:
        return none("It has no debt")
    if not interest or profit is None:
        return none("Yahoo has no yearly interest cost for it, so it can't be estimated")
    if equity < LARGE:
        return none("The figures it is estimated from only fit companies worth $5 billion or more")
    times = profit / interest
    if found := usual_rating(times):
        rating, extra = found
        return {"value": extra / dcf.EQUITY_PREMIUM, "missing": None, "times": times, "rating": rating, "extra": extra}
    return none("It has no operating profit to pay its interest from, so its debt is too risky to estimate" if times <= 0 else
                f"Its operating profit is only {times:.1f} times its interest, so its debt is too risky to estimate")


def without_debt(symbol, info, equity_beta):
    """The company's debt, tax and asset beta. missing says why there is no asset beta, and again whether asking later could help."""
    result = {"missing": None, "asset": None, "debt_beta": {"value": None, "missing": "It needs the same figures as asset beta"}, "again": False}
    if info is None:
        return {**result, "missing": "Yahoo's company figures are unavailable right now. This tries again by itself", "again": True}
    if info["quoteType"] in FUNDS:
        return {**result, "missing": "A fund has no company debt to take out", "debt_beta": {"value": None, "missing": "A fund has no company debt"}}
    if info["quoteType"] != "EQUITY":
        return {**result, "missing": "It isn't a company", "debt_beta": {"value": None, "missing": "It isn't a company"}}
    try:
        data = dcf.statements(symbol)
        price = dcf.latest_price(symbol)
    except HTTPException as e:
        return {**result, "missing": e.detail, "again": e.status_code == 502}
    if not data["years"] or not data["shares"]:
        return {**result, "missing": "Yahoo has no yearly figures or share count for it"}
    kind = kind_of(data)
    if kind in NO_ASSET_BETA:
        return {**result, "missing": NO_ASSET_BETA[kind], "debt_beta": {"value": None, "missing": "Left out, because its debt is part of the business"}}
    last = data["years"][-1]
    debt, equity, tax = data["sheet"]["total_debt"], price * data["shares"], dcf.tax_rate(last)
    if debt is None:
        return {**result, "missing": "Yahoo has no debt figure for it"}
    found = debt_beta(last, equity)
    if equity_beta is not None and found["value"] is not None and found["value"] >= equity_beta:
        found = {"value": None, "missing": "The estimate came out above the beta of the shares, which can't be right, so it isn't shown"}
    result.update(debt=debt * dcf.MM, equity=equity * dcf.MM, tax=tax, debt_day=data["sheet"]["day"], year_end=last["period_end"], debt_beta=found)
    if equity_beta is None:
        return {**result, "missing": "It needs an equity beta"}
    result["asset"] = asset_beta(equity_beta, debt, equity, tax)
    if found["value"] is not None:
        result["asset_with_debt_risk"] = asset_beta(equity_beta, debt, equity, tax, found["value"])
    return result


# ------------------------------------------------------------------ routes
add_script(router, "trade/stock_risk.js")


@router.get("/api/stock-risk/{symbol}")
@traced(how.stock_risk)
def stock_risk(symbol: str):
    symbol = clean(symbol)
    with ThreadPoolExecutor(2) as pool:
        about, prices = pool.submit(company, symbol), pool.submit(from_prices, symbol)
        info, prices = about.result(), prices.result()
    yahoos = yahoos_beta(symbol, info)
    month = prices.get("month")
    equity_beta = yahoos if yahoos is not None else month and month["beta"]
    if equity_beta is None and not prices.get("swings"):
        raise HTTPException(502, f"Yahoo has neither a beta nor recent prices for {symbol} right now")
    return {"symbol": symbol, "name": (info or {}).get("longName") or symbol,
            "equity_beta": equity_beta, "from_yahoo": yahoos is not None, "months_needed": FEWEST_MONTHS,
            "adjusted": None if equity_beta is None else equity_beta * (1 - MARKET_WEIGHT) + MARKET_WEIGHT,
            "prices": prices, "capital": without_debt(symbol, info, equity_beta)}
