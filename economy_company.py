"""How a company might react when interest rates, oil, the Canadian dollar or the stock market move.

Two separate looks:
- the stock: how it moved in past weeks when these moved, each with the others held still (a regression)
- the value: the DCF of dcf.py with a higher or lower interest rate, and what that would do to the interest bill

Neither is a forecast. The first assumes that the past repeats, the second that nothing but the interest rate changes.
"""
import numpy as np
import pandas as pd
from fastapi import HTTPException

import dcf
from forecast import Problem, load, load_stock

WEEK, WEEKS_PER_YEAR = 5, 52
MIN_WEEKS = 80
LIKELY = 1.96                # standard errors on each side, for a 95% range
PRICES = {"market": "SPY", "rates": "^TNX", "oil": "BZ=F", "cad": "CAD=X"}    # Brent, because US oil closed below zero in 2020
MM = 1_000_000


def weekly_moves(closes):
    """closes: one column per driver and one for the stock. Yields move in points, prices in log percent."""
    rows = closes.dropna().iloc[::-WEEK][::-1]
    moves = np.log(rows).diff() * 100
    moves["rates"] = rows["rates"].diff()
    return moves.dropna()


def links(moves):
    """What one unit of each driver did to the stock, with the others held still, and how sure that is."""
    import statsmodels.api as sm
    drivers = list(PRICES)
    fitted = sm.OLS(moves["stock"], sm.add_constant(moves[drivers])).fit(cov_type="HC1")
    return fitted.params[drivers], fitted.cov_params().loc[drivers, drivers], float(fitted.rsquared)


def percent(log_percent):
    return float(np.expm1(log_percent / 100) * 100)


def reaction(moves, shocks):
    """shocks: rates in points, the others in percent."""
    size = pd.Series({name: value if name == "rates" else np.log1p(value / 100) * 100 for name, value in shocks.items()})[list(PRICES)]
    slope, spread, explained = links(moves)
    middle, error = float(slope @ size), float(np.sqrt(size @ spread @ size))
    parts = []
    for name in PRICES:
        one = 1 if name != "rates" else 0.25
        wide = LIKELY * np.sqrt(spread.loc[name, name])
        parts.append({"driver": name, "size": shocks[name], "effect": percent(slope[name] * size[name]),
                      "step": one, "per_step": float(slope[name] * one), "low": float((slope[name] - wide) * one), "high": float((slope[name] + wide) * one),
                      "clear": bool(abs(slope[name]) > wide), "largest": float(moves[name].abs().max())})
    return {"effect": percent(middle), "low": percent(middle - LIKELY * error), "high": percent(middle + LIKELY * error),
            "explained": explained, "weeks": len(moves), "from": moves.index[0].date().isoformat(), "to": moves.index[-1].date().isoformat(), "parts": parts}


def value_change(data, risk_free, points):
    """The base case value per share now and with interest rates `points` percentage points higher, and the interest bill."""
    before = dcf.assumptions(data, risk_free)
    after = dcf.assumptions(data, risk_free + points / 100)
    last = data["years"][-1]
    debt, profit = last["total_debt"] or 0, last["operating_income"]
    equity = data["price"] * last["shares"]
    after["discount"] += debt / (equity + debt) * points / 100 * (1 - before["tax"])    # new loans cost more too, not only shareholders' money
    values = [dcf.value(data, a, "base")["value"] for a in (before, after)]
    usable = all(v is not None and v > 0 for v in values)
    cash = last["cash_and_investments"] or last["cash"] or 0
    return {"values": values if usable else None, "change": values[1] / values[0] - 1 if usable else None, "discounts": [before["discount"], after["discount"]],
            "debt": debt * MM, "cash": cash * MM, "extra_interest": debt * MM * points / 100,
            "of_profit": debt * points / 100 / profit if profit and profit > 0 else None, "fiscal_year_end": last["period_end"]}


def company_reaction(symbol, shocks, years):
    try:
        closes = pd.DataFrame({"stock": load_stock(symbol).Close, **{name: load(ticker).Close for name, ticker in PRICES.items()}})
    except Problem as e:
        raise HTTPException(502 if "didn't send" in str(e) else 400, str(e))
    moves = weekly_moves(closes).iloc[-years * WEEKS_PER_YEAR:]
    if len(moves) < MIN_WEEKS:
        raise HTTPException(400, f"{symbol} has {len(moves)} weeks of prices, and this needs at least {MIN_WEEKS}")
    result = {"symbol": symbol, "years": years, "stock": reaction(moves, shocks), "value": None, "why_no_value": None}
    if shocks["rates"]:
        try:
            data = dcf.load(symbol)
            result["value"] = value_change({**data, "price": dcf.latest_price(symbol)}, dcf.treasury_yield()[0], shocks["rates"])
        except HTTPException as e:
            result["why_no_value"] = e.detail
    return result
