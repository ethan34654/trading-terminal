"""Momentum: whether a trend carries on, and which stocks on a list have the strongest one."""
import numpy as np
import pandas as pd

from .base import YEAR, Forecast, Model, Report
from .reversion import stamp

SPANS = {"1 month": 21, "3 months": 63, "6 months": 126, "12 months": 252}    # in trading days
LONGEST = max(SPANS.values())
MONTH = 21
TEST_YEARS = 5
MOST_STOCKS = 30
CLEAR_T = 2.0       # as on the leaderboard


def daily_pace(logs):
    """The average daily log return over the past 1, 3, 6 and 12 months, for each row from LONGEST on."""
    return np.mean([(logs[LONGEST:] - logs[LONGEST - n:len(logs) - n]) / n for n in SPANS.values()], axis=0)


class Momentum(Model):
    key, name, category = "momentum", "Momentum", "Relative pricing"
    about = "Averages the price trend of the past 1, 3, 6 and 12 months, and expects as much of it to carry on as did in the years before."
    assumes = "Trends keep going. When they mostly reversed in the training years, it expects no change."
    min_days = 750

    def fit(self, past, horizon):
        """The share of a trend that carried on, from 0 to 1. Only counts days whose outcome is already known."""
        logs = past.log_prices
        trend = daily_pace(logs)[:-horizon] * horizon
        moved = logs[LONGEST + horizon:] - logs[LONGEST:-horizon]
        return float(np.clip(trend @ moved / (trend @ trend), 0, 1))

    def forecast(self, share, past, horizon):
        days = np.arange(1, horizon + 1)
        pace = daily_pace(past.log_prices)[-1]
        note = (f"The trend is {np.expm1(pace * MONTH):+.1%} a month, and {share:.0%} of a trend used to carry on" if share > 0.005
                else "Trends mostly reversed in the training years, so it expects no change")
        return Forecast.normal(share * pace * days, past.returns.std(ddof=1) * np.sqrt(days), note)


def scores(closes):
    """Each stock's place among the others, from 0 for the weakest to 100, averaged over the four periods."""
    places = [(closes / closes.shift(n) - 1).rank(axis=1) for n in SPANS.values()]
    return (sum(places) / len(places) - 1) / (closes.shape[1] - 1) * 100


def monthly_test(closes, benchmark):
    """Every month, ranks the stocks and holds the top third. Ranked at one close, bought at the next one."""
    ranks, count = scores(closes).to_numpy(), max(1, closes.shape[1] // 3)
    values, market = closes.to_numpy(), benchmark.to_numpy()
    days = list(range(len(closes) - 2 - MONTH, LONGEST - 1, -MONTH))[::-1]
    rows = []
    for day in days:
        moved = values[day + 1 + MONTH] / values[day + 1] - 1
        top = np.argsort(-ranks[day], kind="stable")[:count]
        rows.append([moved[top].mean(), moved.mean(), market[day + 1 + MONTH] / market[day + 1] - 1])
    return pd.DataFrame(rows, columns=["top", "all", "market"], index=closes.index[[d + 1 + MONTH for d in days]]), count


class MomentumReport(Report):
    key, name, category = "momentum", "Momentum ranking", "Relative pricing"
    about = "Ranks stocks by how strongly they rose over the past 1, 3, 6 and 12 months, and tests whether the top of the ranking kept winning."
    inputs = [
        {"name": "symbols", "label": f"Stocks, 3 to {MOST_STOCKS}", "type": "tickers", "value": "AAPL, MSFT, NVDA, AMZN, GOOGL, JPM, XOM, JNJ, PG, CAT"},
        {"name": "benchmark", "label": "Compare with", "type": "ticker", "value": "SPY"},
    ]

    def run(self, load, values):
        symbols, benchmark = values["symbols"], values["benchmark"]
        if not 3 <= len(symbols) <= MOST_STOCKS:
            raise ValueError(f"Fill in 3 to {MOST_STOCKS} stocks")
        market = load(benchmark).Close
        found = {}
        for symbol in symbols:
            closes = load(symbol).Close
            if len(closes) <= LONGEST:
                raise ValueError(f"{symbol} has less than a year of prices. Take it off the list")
            if market.index[-1] - closes.index[-1] > pd.Timedelta(days=10):
                raise ValueError(f"{symbol} has no recent prices. Take it off the list")
            found[symbol] = closes.reindex(market.index, method="ffill")
        closes = pd.DataFrame(found).dropna().iloc[-TEST_YEARS * YEAR - LONGEST:]
        market = market.loc[closes.index]
        if len(closes) <= LONGEST:
            raise ValueError(f"{benchmark} and these stocks share less than a year of prices")

        moves = pd.DataFrame({name: closes.iloc[-1] / closes.iloc[-1 - n] - 1 for name, n in SPANS.items()})
        market_moves = {name: float(market.iloc[-1] / market.iloc[-1 - n] - 1) for name, n in SPANS.items()}
        score = scores(closes).iloc[-1].sort_values(ascending=False, kind="stable")
        trend = lambda row: "Up in all four" if (row > 0).all() else "Down in all four" if (row < 0).all() else "Mixed"
        rows = [[f"{i}. {s}", f"{score[s]:.0f}", *(f"{m:+.1%}" for m in moves.loc[s]), f"{(moves.loc[s, '12 months'] - market_moves['12 months']) * 100:+.1f} points", trend(moves.loc[s])]
                for i, s in enumerate(score.index, 1)]
        rows.append([f"{benchmark}, to compare", None, *(f"{m:+.1%}" for m in market_moves.values()), None, trend(pd.Series(market_moves))])
        first, last = score.index[0], score.index[-1]
        ahead = int((moves["12 months"] > market_moves["12 months"]).sum())
        result = {
            "facts": [
                ["Strongest", first, f"{moves.loc[first, '12 months']:+.1%} over 12 months, {moves.loc[first, '1 month']:+.1%} over the last one."],
                ["Weakest", last, f"{moves.loc[last, '12 months']:+.1%} over 12 months, {moves.loc[last, '1 month']:+.1%} over the last one."],
                [f"Ahead of {benchmark}", f"{ahead} of {len(symbols)}", "Stocks that returned more over 12 months."],
            ],
            "tables": [{"title": "Ranking by momentum", "head": ["Stock", "Score, 0 to 100", *SPANS, f"12 months against {benchmark}", "Trend"], "rows": rows}],
            "notes": [
                "The score is a stock's average place on this list over the four periods. 100 means first in all of them. It says nothing about stocks that aren't on the list.",
                "Strong momentum can turn quickly, most of all when a falling market recovers.",
            ],
        }

        tested, count = monthly_test(closes, market)
        if len(tested) < 12:
            result["headline"] = f"{first} has the strongest momentum of these stocks and {last} the weakest."
            result["notes"].append("One of the stocks is too new to test the ranking on the past. That takes about two years of prices.")
            return result
        gap = tested.top - tested["all"]
        spread = gap.std(ddof=1) / np.sqrt(len(gap))
        t = gap.mean() / spread if spread > 1e-12 else 0
        verdict = ("clearly beat holding all of them" if t > CLEAR_T else "clearly did worse than holding all of them" if t < -CLEAR_T
                   else "did not clearly beat holding all of them")
        grown = (1 + tested).cumprod() - 1
        top = f"Top {count} of the ranking" if count > 1 else "First of the ranking"
        result["headline"] = f"{first} has the strongest momentum of these stocks and {last} the weakest. Buying the strongest every month {verdict} in the past."
        result["facts"].append(["Strongest beat the whole list in", f"{(gap > 0).mean():.0%} of months", f"{(gap > 0).sum()} of {len(gap)} months. The average gap was {gap.mean() * 100:+.2f} percentage points a month."])
        result["charts"] = [{"title": "Total return if you had followed the ranking", "dates": stamp(grown.index), "format": "percent", "grows": True,
                             "series": [{"name": top, "values": grown.top.tolist()}, {"name": "The whole list, equal amounts", "values": grown["all"].tolist()}, {"name": benchmark, "values": grown.market.tolist()}]}]
        result["notes"] += [
            f"The test ranks the stocks every {MONTH} trading days with only the prices known then, buys the strongest third at the next day's close, and holds them until the next ranking. Trading costs and taxes are left out.",
            f"Compare the first line with the whole list, not with {benchmark}. A list made today mostly has companies that did well, so it would beat the market in any test of the past.",
            "“Clearly” means the difference would rarely come from luck alone, about 1 time in 20.",
        ]
        return result


MODELS = [Momentum()]
REPORTS = [MomentumReport()]
