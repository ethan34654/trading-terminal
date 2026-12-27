"""What an option should cost, and the volatility that its real price implies.

Options on US stocks and funds can be used on any day until they expire, so they are priced on a binomial tree: the price goes
up or down in small steps, and at each point the option is worth the larger of using it now and keeping it. Broadie and
Detemple's (1996) BBSR makes the tree exact enough with few steps: Black-Scholes for the last step, and two trees whose
difference shows how much error is left. A call without dividends gets Black-Scholes itself, because using it early never pays.

Every number can be an array, so that a whole option chain takes one calculation.
"""
import numpy as np
from scipy.special import ndtr

from backend.common.yahoo import bill_yield

YIELDS = (("^IRX", 0.25), ("^FVX", 5), ("^TNX", 10))    # US Treasury yields and their years to maturity
CLOSE = 16    # New York hour at which options expire
STEPS = 100   # of the larger tree. The other has half as many
LOWEST, HIGHEST = 1e-3, 10    # volatilities that are looked at


def sign_of(kind):
    return np.where(np.asarray(kind) == "call", 1.0, -1.0)


def parts(stock, strike, years, rate, volatility, dividend):
    spread = volatility * np.sqrt(years)
    d1 = (np.log(stock / strike) + (rate - dividend + volatility ** 2 / 2) * years) / spread
    return d1, d1 - spread, stock * np.exp(-dividend * years), strike * np.exp(-rate * years)


def black_scholes(sign, stock, strike, years, rate, volatility, dividend):
    """The price of an option that can only be used on its last day."""
    d1, d2, stock_now, strike_now = parts(stock, strike, years, rate, volatility, dividend)
    return sign * (stock_now * ndtr(sign * d1) - strike_now * ndtr(sign * d2))


def tree(steps, sign, stock, strike, years, rate, volatility, dividend):
    """The price of options that can be used early. All arguments but steps: arrays of one length."""
    sign, stock, strike, years, rate, volatility, dividend = (np.asarray(x, dtype=float)[:, None] for x in (sign, stock, strike, years, rate, volatility, dividend))
    dt = years / steps
    jump = volatility * np.sqrt(dt)
    drift = (rate - dividend) * dt - np.log(np.cosh(jump))    # up and down are equally likely, and the stock earns the safe rate on average
    ups = np.arange(steps)
    prices = stock * np.exp((steps - 1) * drift + (2 * ups - (steps - 1)) * jump)    # one step before the end
    keep = black_scholes(sign, prices, strike, dt, rate, volatility, dividend)
    worth = np.maximum(keep, sign * (prices - strike))
    half, back = np.exp(-rate * dt) / 2, np.exp(-drift - jump)
    for _ in range(steps - 1):
        prices = prices[:, 1:] * back
        worth = np.maximum((worth[:, 1:] + worth[:, :-1]) * half, sign * (prices - strike))
    return worth[:, 0]


def extra_for_early(sign, stock, strike, years, rate, volatility, dividend):
    """How much more an option costs because it can be used early."""
    both = np.broadcast_arrays(sign, stock, strike, years, rate, volatility, dividend)
    sign, stock, strike, years, rate, volatility, dividend = both = [np.asarray(x, dtype=float).ravel() for x in both]
    extra = np.zeros(len(sign))
    # A call is used early for its dividends, and a put for the interest on the strike
    pays = np.where(sign > 0, (dividend > 0) | (rate < 0), (rate > 0) | (dividend < 0))
    if pays.any():
        some = [x[pays] for x in both]
        found = 2 * tree(STEPS, *some) - tree(STEPS // 2, *some)
        plain = black_scholes(*some)
        extra[pays] = np.maximum(np.maximum(found, some[0] * (some[1] - some[2])) - plain, 0)
    return extra


def option_price(kind, stock, strike, years, rate, volatility, dividend=0.0, early=True):
    """rate and dividend: a year, compounded continuously. kind: "call" or "put". early: whether it can be used before its last day."""
    sign = sign_of(kind)
    if np.ndim(years) == 0 and years <= 0:
        found = np.maximum(sign * (np.asarray(stock) - strike), 0.0)
    else:
        found = black_scholes(sign, stock, strike, years, rate, volatility, dividend)
        if early:
            found = found + extra_for_early(sign, stock, strike, years, rate, volatility, dividend).reshape(np.shape(found))
    return found if np.ndim(found) else float(found)


def greeks(kind, stock, strike, years, rate, volatility, dividend=0.0, early=True):
    """delta per dollar of the stock, theta per calendar day, vega per percentage point of volatility, rho per percentage point of the
    interest rate, and the chance to end in the money."""
    sign = sign_of(kind)
    d1, d2, stock_now, strike_now = parts(stock, strike, years, rate, volatility, dividend)
    bell = np.exp(-d1 ** 2 / 2) / np.sqrt(2 * np.pi)
    theta = -stock_now * bell * volatility / (2 * np.sqrt(years)) - sign * (rate * strike_now * ndtr(sign * d2) - dividend * stock_now * ndtr(sign * d1))
    found = {"delta": sign * np.exp(-dividend * years) * ndtr(sign * d1), "gamma": stock_now * bell / (stock ** 2 * volatility * np.sqrt(years)),
             "theta": theta / 365, "vega": stock_now * bell * np.sqrt(years) / 100, "rho": sign * strike_now * years * ndtr(sign * d2) / 100, "chance": ndtr(sign * d2)}
    if early:
        # Black-Scholes has formulas for these. What using it early adds is worked out from small changes
        known = np.broadcast_arrays(sign, stock, strike, years, rate, volatility, dividend)
        shape = known[0].shape
        known = [np.asarray(x, dtype=float).ravel() for x in known]
        size = [None, known[1] * np.minimum(0.01, 0.2 * known[5] * np.sqrt(known[3])), None, known[3] * 0.02, 0.0005, known[5] * 0.02]
        rows = [known]
        for at in (1, 3, 4, 5):
            for way in (1, -1):
                rows.append([x + way * size[at] if i == at else x for i, x in enumerate(known)])
        now, stock_up, stock_down, later, sooner, rate_up, rate_down, wild, calm = extra_for_early(*(np.concatenate(x) for x in zip(*rows))).reshape(len(rows), -1)
        added = {"delta": (stock_up - stock_down) / (2 * size[1]), "gamma": (stock_up - 2 * now + stock_down) / size[1] ** 2, "theta": -(later - sooner) / (2 * size[3]) / 365,
                 "vega": (wild - calm) / (2 * size[5]) / 100, "rho": (rate_up - rate_down) / (2 * size[4]) / 100}
        found = {name: value + added[name].reshape(shape) if name in added else value for name, value in found.items()}
        found["gamma"] = np.maximum(found["gamma"], 0)
    return {name: value if np.ndim(value) else float(value) for name, value in found.items()}


def implied_volatilities(kind, price, stock, strike, years, rate, dividend=0.0, early=True):
    """The volatility at which each option costs its price, or NaN where none does."""
    sign, price, stock, strike, years, rate, dividend = (np.array(x, dtype=float) for x in np.broadcast_arrays(sign_of(kind), price, stock, strike, years, rate, dividend))
    fixed = [sign, stock, strike, years, rate]

    def cost(volatility, at, early):
        some = [x[at] for x in fixed]
        plain = black_scholes(*some, volatility, dividend[at])
        return plain + extra_for_early(*some, volatility, dividend[at]) if early else plain

    def solve(start, at, early):
        """Newton's method, kept between a volatility that is too low and one that is too high."""
        now, low, high = start.copy(), np.full(len(at), LOWEST), np.full(len(at), float(HIGHEST))
        left = np.arange(len(at))
        for _ in range(100):
            if not len(left):
                break
            where = at[left]
            gap = cost(now[left], where, early) - price[where]
            low[left], high[left] = np.where(gap < 0, now[left], low[left]), np.where(gap < 0, high[left], now[left])
            d1, _, stock_now, _ = parts(stock[where], strike[where], years[where], rate[where], now[left], dividend[where])
            slope = stock_now * np.exp(-d1 ** 2 / 2) / np.sqrt(2 * np.pi) * np.sqrt(years[where])
            step = now[left] - gap / np.maximum(slope, 1e-12)
            step = np.where((step > low[left]) & (step < high[left]), step, (low[left] + high[left]) / 2)
            done = np.abs(step - now[left]) < 1e-9
            now[left] = step
            left = left[~done]
        return now

    found, every = np.full(price.shape, np.nan), np.arange(price.size)
    # At very low volatility the price barely moves, so a price there says nothing about it
    at = every[(cost(np.full(price.size, LOWEST), every, early) - price < -1e-4) & (cost(np.full(price.size, float(HIGHEST)), every, early) > price)]
    if len(at):
        rough = solve(np.full(len(at), 0.4), at, False)    # close enough to start from, and quick
        found[at] = solve(np.clip(rough, 0.01, 5), at, True) if early else rough
    return found


def implied_volatility(kind, price, stock, strike, years, rate, dividend=0.0, early=True):
    """The same for one option, or None."""
    found = implied_volatilities([kind], [price], stock, strike, years, rate, dividend, early)[0]
    return None if np.isnan(found) else float(found)


def safe_rate(load, years):
    """The Treasury yield for this many years, between the maturities Yahoo has, compounded continuously."""
    bill, *bonds = (load(s).Close.iloc[-1] / 100 for s, _ in YIELDS)
    rates = [np.log1p(bill_yield(bill) * 91 / 365) * 365 / 91, *(2 * np.log1p(y / 2) for y in bonds)]    # bonds pay twice a year
    return float(np.interp(years, [m for _, m in YIELDS], rates))


def quote(row):
    """An option's price: the middle of bid and ask, or the last trade while the market gives no quotes. And whether it was quoted."""
    if row.bid > 0 and row.ask >= row.bid:
        return (row.bid + row.ask) / 2, True
    return (row.lastPrice, False) if row.lastPrice > 0 else (None, False)
