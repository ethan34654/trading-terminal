"""Pairs trading: two stocks whose prices keep a steady relation, so that a gap between them tends to close.

The relation is log(first) = start + hedge × log(second) + spread. If the spread keeps returning to zero, the two are
cointegrated (Engle and Granger's test). The spread is then an Ornstein-Uhlenbeck process, as in reversion.py.
"""
from itertools import combinations

import numpy as np
import pandas as pd

from .base import YEAR, Report
from .reversion import AHEAD, FAR, fit_pull, stamp

LEARN, TRADE = YEAR, YEAR // 2    # the past test measures the relation over a year, then trades it for half a year
MOST_STOCKS = 12                  # 66 pairs
MOST_LAGS = 5
CLEAR = 0.05
YEARS = {"name": "years", "label": "Past prices", "type": "select", "value": "5", "options": [["2", "2 years"], ["5", "5 years"], ["10", "10 years"]]}


def relation(first, second):
    """Start and hedge of the line through log prices, by least squares."""
    hedge, start = np.polyfit(second, first, 1)
    return float(start), float(hedge)


def cointegration(first, second):
    """The p-value of the Engle-Granger test. It depends on which stock comes first, so this is the weaker of the two."""
    from statsmodels.tsa.stattools import coint
    return max(float(coint(a, b, maxlag=MOST_LAGS, autolag="aic")[1]) for a, b in ((first, second), (second, first)))


def shared_prices(load, symbols, years):
    """Closing prices on the days that all of them traded."""
    found = {}
    for symbol in symbols:
        closes = load(symbol).Close
        if len(closes) < 2 * YEAR:
            raise ValueError(f"{symbol} has less than two years of prices")
        found[symbol] = closes
    newest = max(c.index[-1] for c in found.values())
    for symbol, closes in found.items():
        if newest - closes.index[-1] > pd.Timedelta(days=10):
            raise ValueError(f"{symbol} has no recent prices")
    closes = pd.DataFrame(found).dropna().iloc[-years * YEAR:]
    if len(closes) < 2 * YEAR - 10:
        raise ValueError("These stocks share less than two years of prices")
    return closes


def trade_past(closes):
    """Trades the gap on days after those the relation was measured on. Returns each day's return and the trades.

    Beyond FAR it buys the cheap stock and shorts the dear one, until the gap has closed or the half year is over. A
    signal at one close is traded at the next. Returns are on the total of both sides.
    """
    logs, moves = np.log(closes.to_numpy()), closes.pct_change().to_numpy()
    daily, trades = np.zeros(len(closes)), []
    for begin in range(LEARN, len(closes) - 1, TRADE):
        first, second = logs[begin - LEARN:begin].T
        start, hedge = relation(first, second)
        if hedge <= 0:
            continue
        spread = first - start - hedge * second
        z = (logs[:, 0] - start - hedge * logs[:, 1]) / spread.std(ddof=2)
        end = min(begin + TRADE, len(closes)) - 1    # everything is sold at this close
        day = begin
        while day < end - 1:
            if abs(z[day]) < FAR:
                day += 1
                continue
            side = -np.sign(z[day])    # +1 buys the first stock
            bought = day + 1
            closed = next((d for d in range(bought, end) if z[d] * side >= 0), None)
            sold = end if closed is None else closed + 1
            held = slice(bought + 1, sold + 1)
            daily[held] = side * (moves[held, 0] - hedge * moves[held, 1]) / (1 + hedge)
            trades.append({"bought": bought, "sold": sold, "side": side, "closed": closed is not None, "running": closed is None and begin + TRADE > len(closes), "profit": float(daily[held].sum())})
            day = sold
    return daily, trades


class PairReport(Report):
    key, name, category = "pair", "Pairs trading: compare two stocks", "Relative pricing"
    about = "Whether two stocks keep a steady price relation, how far apart they are now, and whether trading such gaps worked in the past."
    inputs = [
        {"name": "first", "label": "First stock", "type": "ticker", "value": "KO"},
        {"name": "second", "label": "Second stock", "type": "ticker", "value": "PEP"},
        YEARS,
    ]

    def run(self, load, values):
        a, b, years = values["first"], values["second"], int(values["years"])
        if a == b:
            raise ValueError("Pick two different stocks")
        closes = shared_prices(load, [a, b], years)
        first, second = np.log(closes.to_numpy()).T
        start, hedge = relation(first, second)
        spread = first - start - hedge * second
        size = spread.std(ddof=2)
        z, p, pull = spread / size, cointegration(first, second), fit_pull(spread)
        related = p < CLEAR and hedge > 0 and pull.half_life is not None
        now, later = z[-1], pull.expect(spread[-1], AHEAD)[0][-1] / size
        dear, cheap = (a, b) if now > 0 else (b, a)

        if not related:
            headline = f"{a} and {b} have no clear steady price relation over this period, so a gap between them may never close."
        elif abs(now) >= FAR:
            headline = f"{a} and {b} have kept a steady relation, and {dear} is now unusually expensive next to {cheap}. In the past, such gaps tended to close."
        else:
            headline = f"{a} and {b} have kept a steady relation, and the gap between them is normal now. There is nothing to trade."
        daily, trades = trade_past(closes)
        profits, tested = np.array([t["profit"] for t in trades]), len(closes) - LEARN
        shut = sum(t["closed"] for t in trades)
        days = stamp(closes.index)
        no_link = f"{a} and {b} moved in opposite directions over the long run, so there is no gap to measure."
        result = {
            "headline": headline,
            "facts": [
                ["Steady relation?", "Yes" if related else "Not clearly", f"Engle-Granger cointegration test, p = {p:.2f}. Below {CLEAR} counts as clear."],
                ["Gap now", f"{now:+.1f} SD", f"The spread's z-score. {dear} is the expensive one. Beyond {FAR:.0f} either way is unusual."] if hedge > 0 else ["Gap now", "Can't be measured", no_link],
                *([["Half of a gap closes in", pull.speed,
                 f"At that speed the gap would be {later:+.1f} SD in {AHEAD} trading days." + ("" if related else " Not reliable here, because the relation isn't clear.")]] if hedge > 0 else []),
                ["Hedge ratio", f"{hedge:.2f}", f"When {b} moved 1%, {a} moved about {hedge:.2f}% over the long run. A trade puts ${hedge:.2f} in {b} against $1 in {a}." if hedge > 0
                 else "They moved in opposite directions over the long run, so one can't balance the other."],
                ["Trades in the past test", f"{(profits > 0).sum()} of {len(trades)} won" if trades else "None",
                 f"Return in total: {profits.sum():+.1%} over {tested / YEAR:.1f} years." + (" Too few trades to mean much." if len(trades) < 20 else "") if trades else "The gap never got wide enough, or the relation couldn't be traded."],
            ],
            "charts": [
                *([{"title": "Gap between the two, in standard deviations", "dates": days, "format": "number", "series": [{"name": f"{a} against {b}", "values": z.tolist()}]}] if hedge > 0 else []),
                {"title": "Total return of each stock", "dates": days, "format": "percent",
                 "series": [{"name": s, "values": (closes[s] / closes[s].iloc[0] - 1).tolist()} for s in (a, b)]},
            ],
            "notes": [
                (f"Above zero, {a} is expensive next to {b}. Below zero, it is cheap. " if hedge > 0 else "") + "A pairs trade buys the cheap one and shorts the expensive one, so it earns from the gap closing, not from the market rising.",
                "Shorting means selling borrowed shares, and its losses have no limit. You can try it with paper money: short one stock on the Trade tab and buy the other.",
                "Relations break. A takeover, a scandal or a new product can widen a gap for good.",
                "The gap and the hedge ratio are measured over the whole period, so the gap looks tidier than it did at the time. The past test doesn't: it measures over one year and trades the next half year.",
                f"The test opens a trade when the gap passes {FAR:.0f} SD and closes it when the gap is gone or the half year ends, each at the next day's close. Its return is on the money in both sides, added up without reinvesting. Trading costs, borrowing fees and taxes are left out.",
            ],
        }
        if trades:
            result["charts"].append({"title": "Past test: total return of trading the gap", "dates": days[LEARN:], "format": "percent",
                                     "series": [{"name": "Pairs trade", "values": np.cumsum(daily[LEARN:]).tolist()}]})
            result["tables"] = [{"title": f"Last {min(len(trades), 10)} trades of the past test", "head": ["Opened", "Closed", "Bought", "Shorted", "Return", "Gap closed?"],
                                 "rows": [[days[t["bought"]], days[t["sold"]], *((a, b) if t["side"] > 0 else (b, a)), f"{t['profit']:+.1%}", "Yes" if t["closed"] else "Still open" if t["running"] else "No, time ran out"] for t in trades[:-11:-1]]}]
            result["notes"].append(f"The gap closed in {shut} of {len(trades)} trades. A trade can still lose when it does, because the relation shifts while it is open.")
        return result


class PairFinder(Report):
    key, name, category = "pair_finder", "Pairs trading: find pairs", "Relative pricing"
    about = "Tests every pair on your list for a steady price relation, and shows which of them are far apart now. Similar companies work best."
    inputs = [
        {"name": "symbols", "label": f"Stocks, 2 to {MOST_STOCKS}", "type": "tickers", "value": "KO, PEP, PG, CL, V, MA, XOM, CVX"},
        YEARS,
    ]

    def run(self, load, values):
        symbols = values["symbols"]
        if not 2 <= len(symbols) <= MOST_STOCKS:
            raise ValueError(f"Fill in 2 to {MOST_STOCKS} stocks")
        logs = np.log(shared_prices(load, symbols, int(values["years"])))
        moves, found = logs.diff().corr(), []
        for a, b in combinations(symbols, 2):
            first, second = logs[a].to_numpy(), logs[b].to_numpy()
            start, hedge = relation(first, second)
            spread = first - start - hedge * second
            pull, p = fit_pull(spread), cointegration(first, second)
            found.append({"pair": (a, b), "p": p, "related": p < CLEAR and hedge > 0 and pull.half_life is not None, "z": spread[-1] / spread.std(ddof=2),
                          "half": pull.speed, "hedge": hedge, "moves": moves.loc[a, b]})
        found.sort(key=lambda f: (not f["related"], f["p"]))
        related = [f for f in found if f["related"]]
        wide = [f for f in related if abs(f["z"]) >= FAR]
        lucky = len(found) * CLEAR

        def now(f):
            a, b = f["pair"]
            return f"{a if f['z'] > 0 else b} is expensive" if abs(f["z"]) >= FAR else "Normal"

        count = lambda n: f"{n} pair{'' if n == 1 else 's'}"
        if not related:
            headline = f"None of the {count(len(found))} has a clear steady price relation over this period." if len(found) > 1 else "This pair has no clear steady price relation over this period."
        else:
            headline = f"{len(related)} of {count(len(found))} kept a steady relation, and {len(wide) or 'none'} of those {'is' if len(wide) == 1 else 'are'} unusually far apart now."
        return {
            "headline": headline,
            "tables": [{"title": "Pairs, steadiest relation first", "head": ["Pair", "Steady relation?", "P-value", "Gap now, in SD", "Right now", "Half of a gap closes in", "Daily moves alike"],
                        "rows": [[" and ".join(f["pair"]), "Yes" if f["related"] else "Not clearly", f"{f['p']:.3f}", f"{f['z']:+.1f}" if f["hedge"] > 0 else None, now(f) if f["related"] else None,
                                  f["half"] if f["related"] else None, f"{f['moves']:.0%}"] for f in found]}],
            "notes": [
                f"With {count(len(found))} tested at once, up to about {lucky:.1f} could pass by luck alone. Trust a pair more if the two companies do the same business.",
                "To see a pair's chart and whether trading its gaps worked in the past, pick “Pairs trading: compare two stocks” above.",
                "Two stocks can move alike each day and still drift apart over the years. The steady relation is what a pairs trade needs.",
                "No gap is shown for two stocks that moved in opposite directions over the long run.",
                "Daily moves alike is their correlation: 100% is always together, 0% is no link.",
            ],
        }


REPORTS = [PairReport(), PairFinder()]
