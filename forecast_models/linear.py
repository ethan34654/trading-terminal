"""Linear regression on what the market, interest rates, the sector, the dollar and trading volume just did, and a tool that
shows how a stock moves together with other prices.

It is a ridge regression: plain linear regression that keeps its weights small. Without that, inputs that move together,
such as the market and a sector, get large weights that cancel out in the past and not in the future.
"""
import numpy as np
import pandas as pd

from .base import Report
from .learning import Learner

MARKET, RATE, DOLLAR = "SPY", "^TNX", "DX-Y.NYB"
SECTORS = {"XLB": "materials", "XLE": "energy", "XLF": "financials", "XLI": "industrials", "XLK": "technology", "XLP": "consumer staples",
           "XLU": "utilities", "XLV": "health care", "XLY": "consumer discretionary"}    # the sector funds that are old enough
STRENGTHS = 10.0 ** np.arange(0, 6)    # how hard weights are held small
WEEK, WEEKS_PER_YEAR = 5, 52


class Linear(Learner):
    key, name = "linear", "Linear regression"
    about = "Weighs the latest moves of the stock, the market, its sector, interest rates and the dollar, and its trading volume."
    assumes = "Each of these pushes the price by a fixed amount, today as much as in the past eight years."
    extra = (MARKET, RATE, DOLLAR, *SECTORS)

    def choose(self, past):
        """The sector whose fund moved most like the stock."""
        moves = np.log(past.prices.Close).diff()
        alike = {s: moves.corr(np.log(past.extra[s].Close).diff()) for s in SECTORS}
        return max(alike, key=lambda s: alike[s] if np.isfinite(alike[s]) else -2)

    def columns(self, past, choice):
        logs = np.log(past.prices.Close)
        market, sector, dollar = (np.log(past.extra[s].Close) for s in (MARKET, choice, DOLLAR))
        volume = np.log1p(past.prices.Volume)
        return pd.DataFrame({
            "the stock's month": logs.diff(21),
            "the stock's 6 months": logs.diff(126),
            "the market's week": market.diff(5),
            "the market's month": market.diff(21),
            f"the {SECTORS[choice]} sector's month against the market": sector.diff(21) - market.diff(21),
            "the change in interest rates": past.extra[RATE].Close.diff(21),
            "the dollar's month": dollar.diff(21),
            "trading volume": volume.rolling(5).mean() - volume.rolling(63).mean(),
        })

    def train(self, x, y, held=None, setting=None):
        def weights(strength):
            return np.linalg.solve(x.T @ x + strength * np.eye(x.shape[1]), x.T @ y)

        if held:
            setting = min(STRENGTHS, key=lambda s: np.mean((held[0] @ weights(s) - held[1]) ** 2))
        return weights(setting), setting

    def predict(self, trained, x):
        return x @ trained

    def importance(self, trained):
        return trained


class MovesWith(Report):
    key, name, category = "moves_with", "What a stock moves with", "Relationships"
    about = "How much of a stock's weekly moves other prices explain, such as the market, its sector, bonds and the dollar."
    inputs = [
        {"name": "symbol", "label": "Stock", "type": "ticker", "value": ""},
        {"name": "others", "label": "Compare with", "type": "tickers", "value": "SPY, XLK, IEF, UUP"},
        {"name": "years", "label": "Past prices", "type": "select", "value": "5", "options": [["2", "2 years"], ["5", "5 years"], ["10", "10 years"]]},
    ]

    def run(self, load, values):
        import statsmodels.api as sm
        symbol, others = values["symbol"], [s for s in values["others"] if s != values["symbol"]]
        if not 1 <= len(others) <= 8:
            raise ValueError("Compare with 1 to 8 other tickers")
        closes = pd.DataFrame({s: load(s).Close for s in [symbol, *others]}).dropna()
        rows = closes.iloc[::-WEEK][::-1].iloc[-int(values["years"]) * WEEKS_PER_YEAR - 1:]
        moves = np.log(rows).diff().dropna()
        if len(moves) < 80:
            raise ValueError("These tickers have less than about a year and a half of prices in common")
        fitted = sm.OLS(moves[symbol], sm.add_constant(moves[others])).fit(cov_type="HC1")
        clear = [s for s in others if fitted.pvalues[s] < 0.05]
        strongest = max(others, key=lambda s: abs(fitted.params[s]) * moves[s].std())
        explained = np.cumsum(fitted.fittedvalues)
        own = float(fitted.params["const"]) * WEEKS_PER_YEAR
        low, high = (float(v) * WEEKS_PER_YEAR for v in fitted.conf_int().loc["const"])
        return {
            "headline": f"Together they explain {max(0, fitted.rsquared_adj):.0%} of {symbol}'s weekly moves. {strongest} counts most.",
            "facts": [
                ["Not explained", f"{fitted.resid.std() * np.sqrt(WEEKS_PER_YEAR):.0%} a year", f"The volatility that is {symbol}'s own, such as from its earnings and news."],
                ["Growth of its own", f"{own:+.0%} a year", f"What {symbol} gained beyond what the others explain. Likely between {low:+.0%} and {high:+.0%}, so "
                 + ("it is clearly not zero." if low > 0 or high < 0 else "it could be zero.")],
            ],
            "tables": [{"title": "When only this one rises 1% in a week", "head": ["", f"{symbol} moved", "Likely between", "Clear?"],
                        "rows": [[s, f"{fitted.params[s]:+.2f}%", f"{fitted.conf_int().loc[s, 0]:+.2f}% and {fitted.conf_int().loc[s, 1]:+.2f}%",
                                  "Yes" if s in clear else "No, could be zero"] for s in others]}],
            "charts": [{"title": f"{symbol}'s growth, and the part the others explain", "dates": [d.strftime("%Y-%m-%d") for d in moves.index], "format": "percent",
                        "series": [{"name": symbol, "values": np.expm1(moves[symbol].cumsum()).tolist()},
                                   {"name": "Explained", "values": np.expm1(explained).tolist()}]}],
            "notes": ["SPY is the US stock market, XLK technology stocks, IEF US government bonds and UUP the dollar. Bonds fall when interest rates rise. Use the fund of the stock's own sector, such as XLE for energy or XLF for banks.",
                      "These are moves in the same week, so they explain the past and don't forecast. Two that move alike, such as SPY and XLK, share their effect in a way that can shift."],
        }


MODELS = [Linear()]
REPORTS = [MovesWith()]
