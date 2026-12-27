"""Checks of the market regimes on made-up prices. Run with: python -m unittest tests.test_regimes"""
import unittest

import numpy as np
import pandas as pd

from backend.forecast import forecast
from backend.forecast.forecast_models import regimes

CALM, WILD = (0.001, 0.006), (-0.002, 0.03)    # average and standard deviation of a day's return


def switching_returns(count=2000, seed=1, stay=0.98):
    """Returns from a calm and a wild regime, and which one each day was in."""
    dice = np.random.default_rng(seed)
    wild = np.cumsum(dice.random(count) > stay) % 2
    return np.where(wild, dice.normal(*WILD, count), dice.normal(*CALM, count)), wild


def prices_of(returns):
    closes = 100 * np.exp(np.cumsum(np.r_[0, returns]))
    return pd.DataFrame({name: closes for name in ("Open", "High", "Low", "Close", "Volume")}, index=pd.bdate_range("2015-01-01", periods=len(closes)))


class HiddenMarkov(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.returns, cls.wild = switching_returns()
        cls.params = regimes.fit_markov(cls.returns, 2)

    def test_it_finds_the_regimes_that_made_the_prices(self):
        chances, moves, mean, sd = regimes.read_markov(self.returns, self.params, 2)
        self.assertGreater(np.mean(chances.argmax(axis=1) == self.wild), 0.95)
        np.testing.assert_allclose(sd, [CALM[1], WILD[1]], rtol=0.1)
        np.testing.assert_allclose(np.diag(moves), 0.98, atol=0.01)
        np.testing.assert_allclose(moves.sum(axis=1), 1)
        self.assertGreater(mean[0], mean[1])

    def test_a_day_is_judged_without_later_days(self):
        whole = regimes.read_markov(self.returns, self.params, 2)[0]
        half = regimes.read_markov(self.returns[:1000], self.params, 2)[0]
        np.testing.assert_allclose(whole[:1000], half, atol=1e-9)

    def test_chances_ahead_by_hand(self):
        moves = np.array([[0.9, 0.1], [0.3, 0.7]])
        np.testing.assert_allclose(regimes.ahead(np.array([1.0, 0.0]), moves, 2), [[0.9, 0.1], [0.84, 0.16]])

    def test_simulated_and_computed_swings_agree(self):
        past = forecast.Past(prices_of(self.returns[-1000:]))
        fitted = regimes.MODELS[1].fit(past, 30)
        now, moves, mean, sd, _ = regimes.MODELS[1].read(fitted, past)
        simulated = regimes.simulate(now, moves, mean, sd, 30).std(axis=0)
        np.testing.assert_allclose(simulated, regimes.MODELS[1].forecast(fitted, past, 30).daily_sd, rtol=0.1)


class Clustering(unittest.TestCase):
    def test_measures_by_hand(self):
        returns, _ = switching_returns()
        found, names, trend, swings = regimes.cluster(returns)
        self.assertEqual(len(found), len(returns) - regimes.QUARTER + 1)
        self.assertAlmostEqual(trend[0], np.expm1(returns[:63].sum()))
        self.assertAlmostEqual(trend[-1], np.expm1(returns[-63:].sum()))
        self.assertAlmostEqual(swings[0], returns[42:63].std() * np.sqrt(252))
        self.assertAlmostEqual(swings[-1], returns[-21:].std() * np.sqrt(252))
        self.assertEqual(set(found), set(range(len(names))))
        self.assertEqual(len(set(names)), len(names))

    def test_a_rise_and_a_crash_get_their_names(self):
        dice = np.random.default_rng(1)
        returns = np.r_[dice.normal(0, 0.008, 500), dice.normal(0.004, 0.006, 250), dice.normal(-0.008, 0.03, 120), dice.normal(0, 0.008, 300)]
        found, names, *_ = regimes.cluster(returns)
        name_on = lambda day: names[found[day - regimes.QUARTER + 1]]
        self.assertTrue(name_on(700).startswith("Bullish"))
        self.assertEqual(name_on(850), "Bearish, high volatility")

    def test_counted_moves_by_hand(self):
        found = regimes.counted_moves(np.array([0, 0, 1, 1, 0]), 3, 1)
        np.testing.assert_allclose(found[:2], [[0.5, 0.5, 0], [0.5, 0.5, 0]])
        self.assertTrue(np.isnan(found[2]).all())


class Report(unittest.TestCase):
    def run_it(self, prices, method):
        return forecast.REPORTS["regimes"].run(lambda symbol: prices, {"symbol": "X", "method": method, "years": "10"})

    def test_the_answer_adds_up(self):
        for method in ("hmm", "clusters"):
            with self.subTest(method):
                found = self.run_it(prices_of(switching_returns()[0]), method)
                forecast.clean_numbers(found)
                for chart in found["charts"]:
                    self.assertLessEqual(len(chart["series"]), 5)
                    for line in chart["series"]:
                        self.assertEqual(len(line["values"]), len(chart["dates"]))
                for table in found["tables"]:
                    self.assertEqual({len(row) for row in table["rows"]}, {len(table["head"])})
                every_day = zip(*(line["values"] for line in found["charts"][0]["series"]))
                self.assertTrue(all(any(v is not None for v in day) for day in every_day))

    def test_prices_it_cannot_answer_for(self):
        for prices in (prices_of(switching_returns(300)[0]), prices_of(np.zeros(1000))):
            with self.assertRaises(ValueError):
                self.run_it(prices, "hmm")


if __name__ == "__main__":
    unittest.main()
