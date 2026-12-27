"""Checks of mean reversion, momentum and pairs on made-up prices. Run with: python -m unittest tests.test_relative"""
import unittest

import numpy as np
import pandas as pd

from backend.forecast.forecast_models import momentum, pairs, reversion
from backend.forecast.forecast_models.base import Past


def table(logs):
    closes = np.exp(np.asarray(logs))
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": 1e6}, index=pd.bdate_range("2016-01-01", periods=len(closes)))


def pulled(count, kept, noise, seed=1):
    dice, values = np.random.default_rng(seed).normal(0, noise, count), np.zeros(count)
    for i in range(1, count):
        values[i] = kept * values[i - 1] + dice[i]
    return values


def walk(count, seed=1, noise=0.01):
    return np.cumsum(np.random.default_rng(seed).normal(0, noise, count))


def related(count=1500):
    """Two stocks with a hedge ratio of 0.8 whose gap closes by half in about 9 days."""
    second = 4 + walk(count, 5)
    return table(1 + 0.8 * second + pulled(count, 0.93, 0.01, 6)), table(second)


class Reversion(unittest.TestCase):
    def test_finds_the_speed_and_level(self):
        pull = reversion.fit_pull(4 + pulled(5000, 0.95, 0.01))
        self.assertAlmostEqual(pull.kept, 0.95, delta=0.01)
        self.assertAlmostEqual(pull.level, 4, delta=0.02)
        self.assertAlmostEqual(pull.half_life, np.log(0.5) / np.log(0.95), delta=3)

    def test_expected_path_by_hand(self):
        center, sd = reversion.Pull(1.0, 0.5, 0.1).expect(3.0, 3)
        np.testing.assert_allclose(center, [2, 1.5, 1.25])
        np.testing.assert_allclose(sd, 0.1 * np.sqrt([1, 1.25, 1.3125]))

    def test_no_pull_means_no_change(self):
        past = Past(table(4 + np.arange(504) * 0.001))
        model = reversion.MeanReversion()
        found = model.forecast(model.fit(past, 5), past, 5)
        np.testing.assert_allclose(found.center, 0, atol=1e-12)

    def test_clear_pull_is_rarely_seen_in_a_random_walk(self):
        false_alarms = sum(reversion.returns_to_average(walk(1000, seed)) < 0.05 for seed in range(60))
        self.assertLessEqual(false_alarms, 8)
        self.assertLess(reversion.returns_to_average(pulled(1000, 0.9, 0.01)), 0.01)

    def test_gaps_count_once_and_leave_room(self):
        z = np.zeros(100)
        z[[10, 12, 60, 95]] = 3
        self.assertEqual(reversion.gap_days(z, 30), [10, 60])

    def test_report(self):
        prices = table(4 + pulled(1500, 0.95, 0.01))
        found = reversion.REPORTS[0].run(lambda s: prices, {"symbol": "X", "window": "50", "years": "5"})
        self.assertEqual(found["facts"][1][1], "Yes")
        with self.assertRaises(ValueError):
            reversion.REPORTS[0].run(lambda s: prices.iloc[:300], {"symbol": "X", "window": "50", "years": "5"})


class Trends(unittest.TestCase):
    def test_a_steady_trend_carries_on(self):
        past = Past(table(np.arange(1000) * 0.001 + pulled(1000, 0, 1e-5)))
        model = momentum.Momentum()
        share = model.fit(past, 30)
        self.assertAlmostEqual(share, 1, delta=0.01)
        self.assertAlmostEqual(model.forecast(share, past, 30).center[-1], 0.03, delta=0.001)

    def test_order_and_score(self):
        closes = pd.DataFrame({s: np.exp(np.arange(300) * pace) for s, pace in (("low", -0.001), ("high", 0.002), ("mid", 0.001))})
        self.assertEqual(momentum.scores(closes).iloc[-1].to_dict(), {"low": 0, "high": 100, "mid": 50})

    def test_the_monthly_test_does_not_look_ahead(self):
        closes = pd.DataFrame({s: table(walk(600, i)).Close for i, s in enumerate("ABCDEF")})
        market = closes.mean(axis=1)
        before, count = momentum.monthly_test(closes, market)
        day = closes.index.get_loc(before.index[5]) - momentum.MONTH - 1
        best = momentum.scores(closes.iloc[:day + 1]).iloc[-1].nlargest(count).index    # ranked with nothing after that day
        moved = closes.iloc[day + 1 + momentum.MONTH] / closes.iloc[day + 1] - 1
        self.assertAlmostEqual(before.top.iloc[5], moved[best].mean())

    def test_report(self):
        stocks = {s: table(walk(1500, i)) for i, s in enumerate(["SPY", "A", "B", "C", "D"])}
        found = momentum.REPORTS[0].run(stocks.get, {"symbols": ["A", "B", "C", "D"], "benchmark": "SPY"})
        self.assertEqual(len(found["tables"][0]["rows"]), 5)
        self.assertEqual(len(found["charts"][0]["dates"]), len(found["charts"][0]["series"][0]["values"]))
        stocks["D"] = stocks["D"].iloc[-300:]
        self.assertNotIn("charts", momentum.REPORTS[0].run(stocks.get, {"symbols": ["A", "B", "C", "D"], "benchmark": "SPY"}))


class Pairs(unittest.TestCase):
    def test_finds_a_real_pair_and_not_a_false_one(self):
        a, b = (np.log(t.Close.to_numpy()) for t in related())
        self.assertLess(pairs.cointegration(a, b), 0.01)
        self.assertAlmostEqual(pairs.relation(a, b)[1], 0.8, delta=0.05)
        false_alarms = sum(pairs.cointegration(walk(600, seed), walk(600, seed + 500)) < 0.05 for seed in range(40))
        self.assertLessEqual(false_alarms, 6)

    def test_trading_a_real_pair_earns_and_never_looks_ahead(self):
        a, b = related()
        closes = pd.DataFrame({"A": a.Close, "B": b.Close})
        daily, trades = pairs.trade_past(closes)
        self.assertGreater(sum(t["profit"] for t in trades), 0.1)
        self.assertTrue(all(x["sold"] <= y["bought"] for x, y in zip(trades, trades[1:])))
        cut = 900
        changed = closes.copy()
        changed.iloc[cut:, 0] *= 1.5
        np.testing.assert_allclose(pairs.trade_past(changed)[0][:cut], daily[:cut])
        # One trade by hand: bought at a close, so it earns from the next day on
        t = trades[0]
        begin = pairs.LEARN + (t["bought"] - 1 - pairs.LEARN) // pairs.TRADE * pairs.TRADE
        hedge = pairs.relation(*np.log(closes.to_numpy())[begin - pairs.LEARN:begin].T)[1]
        moves = closes.pct_change().iloc[t["bought"] + 1:t["sold"] + 1]
        self.assertAlmostEqual(t["profit"], t["side"] * (moves.A - hedge * moves.B).sum() / (1 + hedge))

    def test_reports(self):
        a, b = related()
        stocks = {"A": a, "B": b, "C": table(-np.log(b.Close.to_numpy()) + 9 + walk(1500, 9, 0.001))}
        found = pairs.REPORTS[0].run(stocks.get, {"first": "A", "second": "B", "years": "5"})
        self.assertEqual(found["facts"][0][1], "Yes")
        opposite = pairs.REPORTS[0].run(stocks.get, {"first": "B", "second": "C", "years": "5"})
        self.assertEqual((opposite["facts"][0][1], opposite["facts"][1][1]), ("Not clearly", "Can't be measured"))
        rows = pairs.REPORTS[1].run(stocks.get, {"symbols": ["C", "A", "B"], "years": "5"})["tables"][0]["rows"]
        self.assertEqual(rows[0][:2], ["A and B", "Yes"])
        with self.assertRaises(ValueError):
            pairs.REPORTS[0].run(stocks.get, {"first": "A", "second": "A", "years": "5"})


if __name__ == "__main__":
    unittest.main()
