"""Checks of the forecasting lab on made-up prices. Run with: python -m unittest tests.test_forecast

Every model in forecast_models is checked by itself, so a new one needs nothing here.
"""
import unittest

import numpy as np
import pandas as pd

from backend.forecast import forecast
from backend.forecast.forecast_models.base import RANGE_Z, Forecast, Model

HORIZON = 5


def made_up_prices(count=1200, seed=1):
    dice = np.random.default_rng(seed)
    closes = 100 * np.exp(np.cumsum(dice.standard_t(5, count) * 0.01))
    opens = closes * np.exp(dice.normal(0, 0.003, count))
    return pd.DataFrame({"Open": opens, "High": np.maximum(opens, closes) * 1.005, "Low": np.minimum(opens, closes) * 0.995,
                         "Close": closes, "Volume": dice.integers(1e6, 5e6, count).astype(float)},
                        index=pd.bdate_range("2020-01-01", periods=count))


class Peeker(Model):
    """Remembers what it was shown."""
    key = name = "peeker"
    extra, min_days, train_days, refit_days = ("SPY",), 100, 300, 12

    def __init__(self):
        self.fits, self.seen = [], []

    def fit(self, past, horizon):
        self.fits.append(past.prices.index[-1])

    def forecast(self, fitted, past, horizon):
        self.seen.append(past)
        return Forecast.normal(np.zeros(horizon), np.ones(horizon))


class WalkForward(unittest.TestCase):
    def test_days_do_not_overlap_and_leave_room_to_check(self):
        days = forecast.test_days(1000, 700, 30)
        self.assertEqual(days[-1] + 30, 999)
        self.assertEqual(set(np.diff(days)), {30})
        self.assertGreaterEqual(days[0], 700)

    def test_a_model_only_gets_the_past(self):
        prices, model = made_up_prices(), Peeker()
        days = forecast.test_days(len(prices), 900, HORIZON)
        forecast.walk_forward(model, prices, {"SPY": made_up_prices(seed=2)}, days, HORIZON)
        for day, past in zip(days, model.seen):
            for table in (past.prices, past.extra["SPY"]):
                self.assertEqual(table.index[-1], prices.index[day])
                self.assertEqual(len(table), 300)
        self.assertEqual(model.fits, [prices.index[d] for d in days[::3]])    # every 12 days or more, in steps of 5

    def test_other_tickers_never_borrow_a_later_price(self):
        days = pd.bdate_range("2024-01-01", periods=6)
        frame = pd.DataFrame({"Close": [1.0, 4.0]}, index=days[[1, 4]])
        same = forecast.on_same_days({"X": frame}, days)["X"].Close
        self.assertTrue(np.isnan(same.iloc[0]))
        self.assertEqual(same.iloc[1:].tolist(), [1, 1, 1, 4, 4])


class EveryModel(unittest.TestCase):
    def test_the_future_does_not_change_a_forecast(self):
        prices = made_up_prices()
        crash = prices.copy()
        crash.iloc[1101:] *= 0.2
        for model in forecast.MODELS.values():
            with self.subTest(model.key):
                extra = {s: made_up_prices(seed=3) for s in model.extra}
                later = {s: t.mul(np.where(t.index <= prices.index[1100], 1, 5), axis=0) for s, t in extra.items()}
                a, b = (forecast.walk_forward(model, p, e, [1100], HORIZON)[0] for p, e in ((prices, extra), (crash, later)))
                for part in ("center", "low", "high"):
                    np.testing.assert_allclose(getattr(a, part), getattr(b, part), rtol=1e-6, atol=1e-9)
                self.assertTrue((a.low < a.high).all())
                self.assertEqual(model.kind == "volatility", a.daily_sd is not None)

    def test_it_says_what_it_is(self):
        for item in [*forecast.MODELS.values(), *forecast.REPORTS.values()]:
            with self.subTest(item.key):
                self.assertTrue(item.key and item.name and item.category and item.about)
        for model in forecast.MODELS.values():
            self.assertTrue(model.assumes)


class Scores(unittest.TestCase):
    def setUp(self):
        self.prices = made_up_prices(200)
        self.days = forecast.test_days(200, 50, HORIZON)
        self.safe = np.zeros(200)

    def score(self, forecasts, kind="price"):
        return forecast.score(kind, forecasts, self.days, HORIZON, self.prices, self.safe)

    def test_a_perfect_price_forecast(self):
        logs = np.log(self.prices.Close.to_numpy())
        found = self.score([Forecast.normal(logs[d + 1:d + 1 + HORIZON] - logs[d], np.ones(HORIZON) * 0.01) for d in self.days])
        self.assertAlmostEqual(found["mae"], 0)
        self.assertEqual((found["direction"], found["in_range"]), (1, 1))

    def test_errors_by_hand(self):
        closes = self.prices.Close.to_numpy()
        moves = np.array([closes[d + HORIZON] / closes[d] - 1 for d in self.days])
        found = self.score([Forecast.normal(np.zeros(HORIZON), np.ones(HORIZON) * 1e-9) for _ in self.days])
        self.assertAlmostEqual(found["mae"], np.abs(moves).mean())
        self.assertAlmostEqual(found["rmse"], np.sqrt((moves ** 2).mean()))
        self.assertIsNone(found["direction"])
        self.assertIsNone(found["sharpe"])
        self.assertEqual(found["in_range"], 0)

    def test_volatility_by_hand(self):
        found = self.score([Forecast.volatility(np.full(HORIZON, 0.01)) for _ in self.days], "volatility")
        self.assertAlmostEqual(found["predicted"][0], 0.01 * np.sqrt(252))
        moves = np.log(self.prices.Close).diff().iloc[self.days[0] + 1:self.days[0] + 1 + HORIZON]
        self.assertAlmostEqual(found["actual"][0], np.sqrt((moves ** 2).mean() * 252))

    def test_following_trades_at_the_next_open(self):
        opens, first = self.prices.Open.to_numpy(), self.days[0]
        up = [True, True, False, True] + [False] * (len(self.days) - 4)
        daily = forecast.follow(up, self.days, HORIZON, self.prices, self.safe)
        self.assertEqual(len(daily), len(self.days) * HORIZON)
        last = self.days[3] + HORIZON + 1
        by_hand = opens[self.days[2] + 1] / opens[first + 1] * opens[last] / opens[self.days[3] + 1]
        self.assertAlmostEqual(np.prod(1 + daily), by_hand)

    def test_a_clear_difference_needs_enough_tests(self):
        dice = np.random.default_rng(1)
        base = dice.uniform(1, 2, 40)
        self.assertEqual(forecast.against(base - 0.5 + dice.normal(0, 0.1, 40), base), "better")
        self.assertEqual(forecast.against(base + 0.5 + dice.normal(0, 0.1, 40), base), "worse")
        self.assertEqual(forecast.against(base + dice.normal(0, 0.1, 40), base), "close")
        self.assertEqual(forecast.against(base[:10] - 0.5, base[:10]), "few")

    def test_ranges(self):
        found = Forecast.paths(np.random.default_rng(1).normal(0, 0.01, (40000, 3)))
        np.testing.assert_allclose(found.high, RANGE_Z * 0.01 * np.sqrt([1, 2, 3]), rtol=0.03)


class Comparison(unittest.TestCase):
    def test_one_broken_model_does_not_stop_the_others(self):
        class Broken(Model):
            key = name = "broken"

            def forecast(self, fitted, past, horizon):
                raise ImportError("no such package")

        prices = made_up_prices()
        forecast.MODELS["broken"] = Broken()
        self.addCleanup(forecast.MODELS.pop, "broken")
        seen = []
        found = forecast.compare("X", "price", 30, 2, {"broken"}, prices, {}, np.zeros(len(prices)), lambda done, total, name: seen.append(done / total))
        self.assertEqual(list(found["errors"]), ["broken"])
        self.assertEqual({m["key"] for m in found["models"]}, {"same", "growth"})
        self.assertEqual(seen, sorted(seen))    # the progress bar never moves back

    def test_volatility_tool(self):
        prices = made_up_prices()
        found = forecast.REPORTS["volatility"].run(lambda symbol: prices, {"symbol": "X", "years": "5"})
        self.assertEqual(len(found["charts"][0]["dates"]), len(found["charts"][0]["series"][0]["values"]))
        with self.assertRaises(ValueError):
            forecast.REPORTS["volatility"].run(lambda symbol: prices.iloc[:100], {"symbol": "X", "years": "5"})


if __name__ == "__main__":
    unittest.main()
