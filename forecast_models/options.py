"""Black-Scholes: what an option should cost, and the volatility that its real price implies."""
import numpy as np

YIELDS = (("^IRX", 0.25), ("^FVX", 5), ("^TNX", 10))    # US Treasury yields and their years to maturity
CLOSE = 16    # New York hour at which options expire


def parts(stock, strike, years, rate, volatility, dividend):
    spread = volatility * np.sqrt(years)
    d1 = (np.log(stock / strike) + (rate - dividend + volatility ** 2 / 2) * years) / spread
    return d1, d1 - spread, stock * np.exp(-dividend * years), strike * np.exp(-rate * years)


def option_price(kind, stock, strike, years, rate, volatility, dividend=0.0):
    """rate and dividend: a year, compounded continuously. kind: "call" or "put"."""
    from scipy.special import ndtr
    sign = 1 if kind == "call" else -1
    if years <= 0:
        return max(sign * (stock - strike), 0.0)
    d1, d2, stock_now, strike_now = parts(stock, strike, years, rate, volatility, dividend)
    return float(sign * (stock_now * ndtr(sign * d1) - strike_now * ndtr(sign * d2)))


def greeks(kind, stock, strike, years, rate, volatility, dividend=0.0):
    """delta per dollar of the stock, theta per calendar day, vega per percentage point of volatility, and the chance to end in the money."""
    from scipy.special import ndtr
    sign = 1 if kind == "call" else -1
    d1, d2, stock_now, strike_now = parts(stock, strike, years, rate, volatility, dividend)
    bell = np.exp(-d1 ** 2 / 2) / np.sqrt(2 * np.pi)
    theta = -stock_now * bell * volatility / (2 * np.sqrt(years)) - sign * (rate * strike_now * ndtr(sign * d2) - dividend * stock_now * ndtr(sign * d1))
    return {"delta": float(sign * np.exp(-dividend * years) * ndtr(sign * d1)), "gamma": float(stock_now * bell / (stock ** 2 * volatility * np.sqrt(years))),
            "theta": float(theta / 365), "vega": float(stock_now * bell * np.sqrt(years) / 100), "chance": float(ndtr(sign * d2))}


def implied_volatility(kind, price, stock, strike, years, rate, dividend=0.0):
    """The volatility at which Black-Scholes gives this price, or None if none does."""
    from scipy.optimize import brentq
    low, high = 1e-3, 10

    def gap(volatility):
        return option_price(kind, stock, strike, years, rate, volatility, dividend) - price

    # At very low volatility the price barely moves, so a price there says nothing about it
    return float(brentq(gap, low, high)) if gap(low) < -1e-4 and gap(high) > 0 else None


def safe_rate(load, years):
    """The Treasury yield for this many years, between the maturities Yahoo has."""
    return float(np.log1p(np.interp(years, [m for _, m in YIELDS], [load(s).Close.iloc[-1] / 100 for s, _ in YIELDS])))


def quote(row):
    """An option's price: the middle of bid and ask, or the last trade while the market gives no quotes. And whether it was quoted."""
    if row.bid > 0 and row.ask >= row.bid:
        return (row.bid + row.ask) / 2, True
    return (row.lastPrice, False) if row.lastPrice > 0 else (None, False)
