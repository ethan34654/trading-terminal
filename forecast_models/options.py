"""Black-Scholes: what an option should cost, and the volatility that its real price implies."""
from datetime import datetime

import numpy as np

from .base import YEAR, Report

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


def past_volatility(closes):
    returns = np.diff(np.log(closes.to_numpy()[-YEAR - 1:]))
    if len(returns) < 60:
        raise ValueError("This needs at least 60 days of past prices")
    return float(returns.std(ddof=1) * np.sqrt(YEAR))


class OptionPrice(Report):
    key, name, category = "blackscholes", "Price of an option (Black-Scholes)", "Options"
    about = ("What a call (the right to buy) or a put (the right to sell) should cost, and how that changes with the stock and with time. "
             "Leave a box at 0 to have it filled in for you. If you enter the option's real price, you also get the volatility it implies.")
    inputs = [
        {"name": "symbol", "label": "Stock", "type": "ticker", "value": ""},
        {"name": "kind", "label": "Option", "type": "select", "value": "call", "options": [["call", "Call"], ["put", "Put"]]},
        {"name": "strike", "label": "Strike, $ (0 = today's price)", "type": "number", "value": "0", "min": 0},
        {"name": "days", "label": "Days until it expires", "type": "number", "value": "30", "min": 1, "max": 1500},
        {"name": "volatility", "label": "Volatility, % a year (0 = past year's)", "type": "number", "value": "0", "min": 0, "max": 500},
        {"name": "dividend", "label": "Dividend yield, %", "type": "number", "value": "0", "min": 0, "max": 50},
        {"name": "price", "label": "Its real price, $ (0 = unknown)", "type": "number", "value": "0", "min": 0},
    ]

    def run(self, load, values):
        import pandas as pd
        closes, kind, days = load(values["symbol"]).Close, values["kind"], round(values["days"])
        stock = float(closes.iloc[-1])
        strike = values["strike"] or round(stock, 2)
        years, dividend = days / 365, np.log1p(values["dividend"] / 100)
        measured = values["volatility"] == 0
        volatility = past_volatility(closes) if measured else values["volatility"] / 100
        rate = safe_rate(load, years)
        cost = option_price(kind, stock, strike, years, rate, volatility, dividend)
        more = greeks(kind, stock, strike, years, rate, volatility, dividend)
        even = strike + cost if kind == "call" else strike - cost
        facts = [
            ["Theoretical price", f"${cost:,.2f}", f"Per share. One contract is usually 100 shares, so ${cost * 100:,.0f}."],
            ["Breaks even at", f"${even:,.2f}", f"Where the stock has to be on the last day to earn back that price, {even / stock - 1:+.1%} from now."],
            ["Chance it ends with value", f"{more['chance']:.0%}", "In the model's world, where the stock grows only at the safe rate. Not a forecast."],
            ["Moves with the stock (delta)", f"{more['delta']:+.2f}", "Dollars the option gains when the stock rises $1."],
            ["Delta's own change (gamma)", f"{more['gamma']:.4f}", "How much delta changes when the stock rises $1."],
            ["Loses with time (theta)", f"{more['theta']:+.3f}", "Dollars per day if nothing else changes."],
            ["Moves with volatility (vega)", f"{more['vega']:+.3f}", "Dollars when volatility rises by 1 percentage point."],
        ]
        headline = f"A {days}-day {kind} on {values['symbol']} with a strike of ${strike:,.2f} is worth ${cost:,.2f} in theory, at {volatility:.0%} volatility."
        if values["price"]:
            implied = implied_volatility(kind, values["price"], stock, strike, years, rate, dividend)
            facts.insert(1, ["Implied volatility", "None fits" if implied is None else f"{implied:.1%}",
                             "No volatility gives this price. It is too low or too high for this stock price, or out of date." if implied is None else
                             f"The volatility at which the theory gives your ${values['price']:,.2f}. The past year's was {past_volatility(closes):.1%}."])
            if implied is not None:
                headline += f" Its real price expects {implied:.0%}."
        ahead = pd.date_range(closes.index[-1], periods=days + 1)
        moves, swings = (-0.2, -0.1, 0, 0.1, 0.2), (0.75, 1, 1.25)
        return {
            "headline": headline, "facts": facts,
            "charts": [{"title": "Its value as time passes, if the stock and its volatility stay the same", "dates": [d.strftime("%Y-%m-%d") for d in ahead], "format": "money",
                        "series": [{"name": f"{kind.capitalize()} at ${strike:,.2f}", "values": [option_price(kind, stock, strike, (days - i) / 365, rate, volatility, dividend) for i in range(days + 1)]}]}],
            "tables": [{"title": "What it would be worth today at other stock prices and volatilities",
                        "head": ["Stock price", *(f"Volatility {volatility * s:.0%}" for s in swings)],
                        "rows": [[f"${stock * (1 + m):,.2f} ({m:+.0%})" if m else f"${stock:,.2f} (now)",
                                  *(f"${option_price(kind, stock * (1 + m), strike, years, rate, volatility * s, dividend):,.2f}" for s in swings)] for m in moves]}],
            "notes": [f"It uses the closing price of {closes.index[-1]:%b %d, %Y}" + (", the past year's volatility" if measured else "") + f" and a safe rate of {np.expm1(rate):.1%} from US Treasury yields.",
                      "Black-Scholes assumes that volatility never changes, prices never jump and the option can only be used on its last day. Most options on US stocks can be used earlier, which can make them worth a little more, puts above all.",
                      "This tool only calculates. To trade options with paper money, use the Options tab."],
        }


def quote(row):
    """An option's price: the middle of bid and ask, or the last trade while the market gives no quotes. And whether it was quoted."""
    if row.bid > 0 and row.ask >= row.bid:
        return (row.bid + row.ask) / 2, True
    return (row.lastPrice, False) if row.lastPrice > 0 else (None, False)


class ImpliedVolatility(Report):
    key, name, category = "impliedvol", "Implied volatility from real options", "Options"
    about = "Reads real option prices from Yahoo and works out how much movement they expect, next to how much the stock moved over the past year."
    inputs = [
        {"name": "symbol", "label": "Stock", "type": "ticker", "value": ""},
        {"name": "days", "label": "Expires in about", "type": "select", "value": "30", "options": [["7", "1 week"], ["30", "1 month"], ["90", "3 months"], ["180", "6 months"], ["365", "1 year"]]},
    ]

    def chain(self, symbol, days):
        """The options that expire closest to this many days from now."""
        import yfinance as yf
        from performance import MARKET_TIME
        now = datetime.now(MARKET_TIME)

        def until(day):
            return (datetime.fromisoformat(day).replace(hour=CLOSE, tzinfo=MARKET_TIME) - now).total_seconds() / 86400
        try:
            ticker = yf.Ticker(symbol)
            expiries = [d for d in ticker.options if until(d) > 1]
            found = ticker.option_chain(min(expiries, key=lambda d: abs(until(d) - days))) if expiries else None
        except Exception:
            raise ValueError(f"Yahoo didn't send options for {symbol}. Try again in 15 minutes")
        if found is None:
            raise ValueError(f"Yahoo has no options for {symbol}")
        expiry = min(expiries, key=lambda d: abs(until(d) - days))
        return expiry, until(expiry), found.calls, found.puts, found.underlying or {}

    def run(self, load, values):
        symbol = values["symbol"]
        expiry, days, calls, puts, about = self.chain(symbol, int(values["days"]))
        closes = load(symbol).Close
        stock = float(about.get("regularMarketPrice") or closes.iloc[-1])
        years, measured = days / 365, past_volatility(closes)
        rate, dividend = safe_rate(load, years), float(np.log1p((about.get("trailingAnnualDividendRate") or 0) / stock))
        # The strikes around today's price, spread over the moves that could well happen by then
        reach = stock * np.exp(np.linspace(-1.5, 1.5, 11) * measured * np.sqrt(years))
        both = sorted(set(calls.strike) & set(puts.strike))
        if not both:
            raise ValueError(f"Yahoo sent too few options for {symbol}")
        strikes = sorted({min(both, key=lambda k: abs(k - r)) for r in reach})
        rows, found, unquoted = [], {}, False
        money = lambda v: "n/a" if v is None else f"${v:,.2f}"
        percent = lambda v: "n/a" if v is None else f"{v:.1%}"
        for strike in strikes:
            cells = {}
            for kind, table in (("call", calls), ("put", puts)):
                price, quoted = quote(table[table.strike == strike].iloc[0])
                unquoted |= price is not None and not quoted
                implied = None if price is None else implied_volatility(kind, price, stock, strike, years, rate, dividend)
                cells[kind] = price, implied, option_price(kind, stock, strike, years, rate, measured, dividend)
            # The side without value of its own yet trades more, and using it early doesn't matter for its price
            found[strike] = cells["call" if strike >= stock else "put"][1]
            rows.append([f"${strike:,.2f} ({round((strike / stock - 1) * 100) + 0:+d}%)", money(cells["call"][0]), money(cells["call"][2]), money(cells["put"][0]), money(cells["put"][2]), percent(found[strike])])
        known = {k: v for k, v in found.items() if v is not None}
        if not known:
            raise ValueError(f"The option prices Yahoo has for {symbol} are too old or too few to use. Try again while the market is open")
        middle = known[min(known, key=lambda k: abs(k - stock))]
        level = "about the same as" if 0.9 < middle / measured < 1.1 else "more than" if middle > measured else "less than"
        facts = [
            ["Implied volatility", f"{middle:.1%}", "A year, from the options closest to today's price."],
            ["Past year's volatility", f"{measured:.1%}", "From daily closing prices."],
            [f"Expected move by {datetime.fromisoformat(expiry):%b %d, %Y}", f"±{middle * np.sqrt(years):.1%}", f"${stock * np.exp(-middle * np.sqrt(years)):,.2f} to ${stock * np.exp(middle * np.sqrt(years)):,.2f}. The options expect it to stay in there about 2 times out of 3."],
        ]
        below, above = [known[k] for k in known if k < stock * 0.99], [known[k] for k in known if k > stock * 1.01]
        if below and above:
            skew = below[0] - above[-1]
            facts.append(["Fear of a fall", f"{skew * 100:+.1f} points", "Implied volatility at the lowest strike below, minus the highest. Above zero, protection against a fall costs more than a bet on a rise."])
        return {
            "headline": f"Options expect {symbol} to move {level} it did over the past year: {middle:.0%} against {measured:.0%} volatility a year.",
            "facts": facts,
            "tables": [{"title": f"Options that expire on {datetime.fromisoformat(expiry):%b %d, %Y}, with the stock at ${stock:,.2f}",
                        "head": ["Strike", "Call, real price", "Call, theory", "Put, real price", "Put, theory", "Implied volatility"], "rows": rows}],
            "notes": ["“Theory” is Black-Scholes with the past year's volatility. A real price above it doesn't make an option too expensive: often something is coming up, such as an earnings report.",
                      "Black-Scholes would expect one volatility for every strike. That it differs shows where the theory is too simple.",
                      *(["Some of these options had no bid and ask, so their last trade is used. It can be old, so those numbers are rough. This is usual while the market is closed."] if unquoted else []),
                      "Implied volatility comes from calls above today's price and puts below it."],
        }


REPORTS = [OptionPrice(), ImpliedVolatility()]
