"""CAPM and the Fama-French factor models: how much of a stock's return comes from risks that many stocks share."""
import io
import re
import time
import zipfile
from threading import Lock

import numpy as np
import pandas as pd

from backend.common.yahoo import bill_yield
from .base import YEAR, Report

MARKET, BILL, SAFE = "SPY", "^IRX", "^TNX"    # S&P 500 fund, 3-month and 10-year US Treasury yields
MOST = 5                    # as many as a chart has colors for
CLEAR_T = 2.0               # about 95% certain
SITE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
FILES = {"3": "F-F_Research_Data_Factors_daily_CSV.zip", "5": "F-F_Research_Data_5_Factors_2x3_daily_CSV.zip"}
COLUMNS = {"3": ["Market", "Size", "Value"], "5": ["Market", "Size", "Value", "Profitability", "Investment"]}
WORTH_SAYING = 0.1          # a weaker link can be certain and still too small to describe a stock by
KEEP_SECONDS = 86400        # new months are added about once a month
LIKE = {"Size": ("small companies", "large companies"), "Value": ("cheap value stocks", "expensive growth stocks"),
        "Profitability": ("very profitable companies", "less profitable companies"), "Investment": ("companies that invest cautiously", "companies that invest heavily")}

kept = {}                   # "3" or "5" -> (time, factors)
loading = Lock()
YEARS = {"name": "years", "label": "Past prices", "type": "select", "value": "5", "options": [["2", "2 years"], ["5", "5 years"], ["10", "10 years"]]}


def read_factors(text, columns):
    """Kenneth French's file: words, a heading, one line per day in percent, and more words."""
    rows = [line.split(",") for line in text.splitlines() if re.match(r"\s*\d{8}\s*,", line)]
    table = pd.DataFrame([[float(v) for v in row[1:]] for row in rows], columns=[*columns, "Safe"],
                         index=pd.to_datetime([row[0].strip() for row in rows], format="%Y%m%d"))
    return table[(table > -99).all(axis=1)] / 100    # -99.99 stands for a missing value


def load_factors(count):
    import requests
    with loading:
        if count in kept and time.time() - kept[count][0] < KEEP_SECONDS:
            return kept[count][1]
        try:
            reply = requests.get(SITE + FILES[count], timeout=30)
            reply.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(reply.content)) as packed:
                table = read_factors(packed.read(packed.namelist()[0]).decode("latin-1"), COLUMNS[count])
            if len(table) < YEAR:
                raise ValueError("too few days")
        except Exception:
            if count in kept:
                return kept[count][1]
            raise ValueError("The factor data from Kenneth French's website at Dartmouth College isn't available right now. Try again later")
        kept[count] = time.time(), table
        return table


def regress(y, x):
    """Least squares with a constant first: coefficients, their standard errors and R².

    The errors allow for wild days that come in clusters and for returns that spill into the next days (Newey-West).
    """
    import statsmodels.api as sm
    fitted = sm.OLS(np.asarray(y), sm.add_constant(np.asarray(x), has_constant="add")).fit(cov_type="HAC", cov_kwds={"maxlags": 5})
    return fitted.params, fitted.bse, float(fitted.rsquared)


def returns_of(load, symbols, years, days):
    """Daily returns on the last years of days, one column per stock."""
    if len(symbols) > MOST:
        raise ValueError(f"Compare up to {MOST} stocks at a time")
    days = days[-years * YEAR - 1:]
    table = {}
    for symbol in symbols:
        closes = load(symbol).Close
        if len(closes) == 0 or closes.index[0] > days[0]:
            raise ValueError(f"{symbol} doesn't have {years} years of prices. Pick a shorter period or leave it out")
        table[symbol] = closes.reindex(days, method="ffill").pct_change()
    return pd.DataFrame(table).iloc[1:]


def stamp(index):
    return [d.strftime("%Y-%m-%d") for d in index]


class Capm(Report):
    key, name, category = "capm", "Expected return for the risk (CAPM)", "Factor models"
    about = "The return that would be fair for a stock's market risk, and whether the stock earned more than that in the past."
    inputs = [
        {"name": "symbols", "label": f"Stocks, up to {MOST}", "type": "tickers", "value": "NVDA, KO"},
        YEARS,
        {"name": "premium", "label": "Extra return of stocks, % a year", "type": "number", "value": "5", "min": 0, "max": 20},
    ]

    def run(self, load, values):
        symbols, years, premium = values["symbols"], int(values["years"]), values["premium"] / 100
        market = load(MARKET).Close
        returns = returns_of(load, symbols, years, market.index)
        bill = bill_yield(load(BILL).Close.reindex(returns.index, method="ffill").bfill() / 100) / YEAR
        above = returns.sub(bill, axis=0)
        market_above = market.pct_change().reindex(returns.index) - bill
        safe = float(load(SAFE).Close.iloc[-1]) / 100
        rows, rolling, first = [], [], None
        for symbol in symbols:
            (alpha, beta), (alpha_error, beta_error), explained = regress(above[symbol], market_above)
            fair, extra = safe + beta * premium, alpha * YEAR
            clear = abs(alpha) > CLEAR_T * alpha_error
            first = first or (symbol, beta, fair)
            rows.append([symbol, f"{beta:.2f}", f"{beta - 2 * beta_error:.2f} to {beta + 2 * beta_error:.2f}", f"{fair:.1%}", f"{extra:+.1%} a year", ("Yes" if clear else "Could be luck"), f"{explained:.0%}"])
            moving = above[symbol].rolling(YEAR).cov(market_above) / market_above.rolling(YEAR).var()
            rolling.append({"name": symbol, "values": moving.iloc[YEAR - 1:].tolist()})
        symbol, beta, fair = first
        return {
            "headline": f"{symbol} moves {beta:.2f}% for each 1% of the S&P 500, so {fair:.1%} a year would be a fair return for its market risk.",
            "tables": [{"title": "Risk and return", "head": ["Stock", "Beta", "Beta's likely range", "Fair return a year", "Earned beyond that (alpha)", "Is alpha clear?", "Explained by the market"], "rows": rows}],
            "charts": [{"title": "Beta over the year before each day", "dates": stamp(returns.index[YEAR - 1:]), "format": "number", "series": rolling}],
            "notes": [f"Fair return = {safe:.1%} from the 10-year US Treasury yield + beta × {premium:.1%}. Nobody knows the real extra return of stocks. Estimates run from about 3% to 7% a year.",
                      "A fair return isn't a forecast. It is what investors could ask for the risk, and real returns land far from it.",
                      "Alpha is what the stock earned beyond its beta in the past. It says little about the future, and most are too uncertain to tell from luck.",
                      f"Beta comes from daily returns of {years} years against {MARKET}, an S&P 500 fund. It fits stocks that trade in the US best."],
        }


class FamaFrench(Report):
    key, name, category = "famafrench", "What drives returns (Fama-French)", "Factor models"
    about = "Splits stocks' returns into parts they share with others: the market, company size, value, profitability and investment. Useful for comparing companies."
    inputs = [
        {"name": "symbols", "label": f"Stocks, up to {MOST}", "type": "tickers", "value": "NVDA, KO"},
        YEARS,
        {"name": "count", "label": "Model", "type": "select", "value": "5", "options": [["3", "3 factors"], ["5", "5 factors"]]},
    ]

    def run(self, load, values):
        symbols, years, count = values["symbols"], int(values["years"]), values["count"]
        every, names = load_factors(count), COLUMNS[count]
        returns = returns_of(load, symbols, years, every.index)
        factors = every.loc[returns.index]
        premiums, lately = every[names].mean() * YEAR, factors[names].mean() * YEAR
        safe = float(load(SAFE).Close.iloc[-1]) / 100
        exposure, drivers, headline, chart = [], [], None, None
        for symbol in symbols:
            found, errors, explained = regress(returns[symbol] - factors.Safe, factors[names])
            alpha, loads = found[0], pd.Series(found[1:], names)
            clear = np.abs(found) > CLEAR_T * errors
            exposure.append([symbol, *(f"{v:+.2f}" + ("" if c else " (unclear)") for v, c in zip(loads, clear[1:])), f"{explained:.0%}", f"{safe + loads @ premiums:.1%}"])
            drivers.append([symbol, f"{returns[symbol].mean() * YEAR:+.1%}", f"{factors.Safe.mean() * YEAR:+.1%}", *(f"{v:+.1%}" for v in loads * lately), f"{alpha * YEAR:+.1%}" + ("" if clear[0] else " (could be luck)")])
            if headline is None:
                like = [LIKE[n][0 if loads[n] > 0 else 1] for n, c in zip(names[1:], clear[2:]) if c and abs(loads[n]) >= WORTH_SAYING]
                headline = f"{symbol} moves like " + (", ".join(like[:-1]) + (" and " if len(like) > 1 else "") + like[-1] if like else "the market as a whole") + f". The {count} factors explain {explained:.0%} of its daily moves."
                expected = factors.Safe + factors[names] @ loads
                chart = {"title": f"$100 in {symbol}, and what the factors alone would have made of it", "dates": stamp(returns.index), "format": "money", "grows": True,
                         "series": [{"name": symbol, "values": (100 * (1 + returns[symbol]).cumprod()).tolist()}, {"name": "Explained by the factors", "values": (100 * (1 + expected).cumprod()).tolist()}]}
        return {
            "headline": headline,
            "tables": [{"title": "How strongly each stock moves with each factor", "head": ["Stock", *names, "Moves explained", "Expected return a year"], "rows": exposure},
                       {"title": f"Where the average return a year came from, {returns.index[0]:%b %Y} to {returns.index[-1]:%b %Y}", "head": ["Stock", "Average return", "Safe rate", *names, "Unexplained (alpha)"], "rows": drivers}],
            "charts": [chart],
            "notes": ["Market: moves with all stocks. Size: above 0 moves like small companies, below like large ones. Value: above 0 like cheap stocks, below like expensive growth stocks." +
                      (" Profitability: above 0 like very profitable companies. Investment: above 0 like companies that invest cautiously, below like ones that invest heavily." if count == "5" else ""),
                      "These describe how a stock's price moves, not what the company is. A very profitable company can move like less profitable ones.",
                      f"The expected return assumes each factor pays what it did on average since {every.index[0]:%Y}, on top of a safe {safe:.1%}. Factors have gone years without paying, so read it as a rough guide.",
                      "Average returns are simple averages of daily returns times 252, so they are higher than the growth you would have seen. That is what makes the parts add up.",
                      f"“Unclear” means it can't be told from 0. The factors come from Kenneth French's website at Dartmouth College, which is updated about once a month and now ends on {every.index[-1]:%b %d, %Y}. They cover US stocks."],
        }


REPORTS = [Capm(), FamaFrench()]
