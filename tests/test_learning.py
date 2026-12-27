"""Checks of the models that learn from examples, on made-up prices. Run with: python -m unittest tests.test_learning"""
import unittest

import numpy as np
import pandas as pd

from backend.forecast import forecast
from backend.forecast.forecast_models.base import Past
from backend.forecast.forecast_models.learning import Learner
from backend.forecast.forecast_models.lstm import Network
from tests.test_forecast import made_up_prices

LEARNERS = {key: m for key, m in forecast.MODELS.items() if isinstance(m, Learner)}


def prices_from(moves):
    closes = 100 * np.exp(np.cumsum(moves))
    return pd.DataFrame({"Open": closes, "High": closes * 1.001, "Low": closes * 0.999, "Close": closes, "Volume": 1e6},
                        index=pd.bdate_range("2015-01-01", periods=len(moves)))


class Examples(unittest.TestCase):
    def test_no_example_holds_an_outcome_that_was_unknown(self):
        """An outcome that uses later prices, or a held back day that shares prices with the first training, would flatter a model."""
        class Watcher(Learner):
            def columns(self, past, choice):
                return pd.DataFrame({"row": np.arange(len(past.prices), dtype=float)}, index=past.prices.index)

            def scales(self, x, y):
                from backend.forecast.forecast_models.learning import Scale
                return Scale(np.zeros(1), np.ones(1)), Scale(np.float64(0), np.float64(1))

            def train(self, x, y, held=None, setting=None):
                calls.append((x[:, 0], y, held))
                return None, None

            def predict(self, trained, x):
                return np.zeros(len(x))

        for horizon in forecast.HORIZONS:
            calls, prices = [], made_up_prices(800)
            Watcher().fit(Past(prices), horizon)
            (early, _, held), (rows, outcomes, _) = calls
            self.assertLessEqual(early.max() + horizon, held[0].min())
            self.assertEqual(rows.max() + horizon, 799)
            logs = np.log(prices.Close.to_numpy())
            np.testing.assert_allclose(outcomes, logs[rows.astype(int) + horizon] - logs[rows.astype(int)])

    def test_a_real_pattern_is_found(self):
        """Prices that swing in a slow wave can be forecast, so each model should beat a guess of no change by far."""
        days = np.arange(1700)
        moves = 0.01 * np.sin(days / 12) + np.random.default_rng(1).normal(0, 0.004, len(days))
        prices = prices_from(moves)
        extra = {s: prices_from(np.random.default_rng(i).normal(0, 0.01, len(days))) for i, s in enumerate(LEARNERS["linear"].extra)}
        test_days = forecast.test_days(len(prices), 1450, 5)
        logs = np.log(prices.Close.to_numpy())
        moved = np.array([logs[d + 5] - logs[d] for d in test_days])
        for key, model in LEARNERS.items():
            with self.subTest(key):
                told = np.array([f.center[-1] for f in forecast.walk_forward(model, prices, extra, test_days, 5)])
                self.assertLess(np.abs(told - moved).mean(), 0.7 * np.abs(moved).mean())


class NeuralNetwork(unittest.TestCase):
    def test_slopes_match_small_steps(self):
        dice = np.random.default_rng(1)
        network, x, y = Network(3, 4, dice), dice.normal(size=(6, 5, 3)), dice.normal(size=6)
        for weight, slope in zip(network.weights, network.slopes(x, y)):
            for spot in np.ndindex(weight.shape):
                kept, errors = weight[spot], []
                for nudge in (1e-5, -1e-5):
                    weight[spot] = kept + nudge
                    errors.append(np.mean((network.forward(x) - y) ** 2))
                weight[spot] = kept
                self.assertAlmostEqual((errors[0] - errors[1]) / 2e-5, slope[spot], places=7)


class MovesWith(unittest.TestCase):
    def test_known_links_come_back(self):
        dice = np.random.default_rng(1)
        market, bonds = dice.normal(0, 0.01, 1500), dice.normal(0, 0.005, 1500)
        tables = {"SPY": prices_from(market), "IEF": prices_from(bonds), "X": prices_from(1.5 * market - bonds + dice.normal(0, 0.002, 1500))}
        found = forecast.REPORTS["moves_with"].run(tables.get, {"symbol": "X", "others": ["SPY", "IEF"], "years": "5"})
        (_, spy, _, clear), (_, ief, _, _) = found["tables"][0]["rows"]
        self.assertAlmostEqual(float(spy.rstrip("%")), 1.5, delta=0.1)
        self.assertAlmostEqual(float(ief.rstrip("%")), -1, delta=0.1)
        self.assertEqual(clear, "Yes")
        with self.assertRaises(ValueError):
            forecast.REPORTS["moves_with"].run(tables.get, {"symbol": "X", "others": ["X"], "years": "5"})


if __name__ == "__main__":
    unittest.main()
