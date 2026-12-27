"""Checks of the portfolio forecast on made-up prices. Run with: python -m unittest tests.test_forecast_portfolio"""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi import HTTPException
from fastapi.routing import APIRoute

from backend.forecast import forecast
from backend.forecast.forecast_portfolio import as_one_stock, pick

DAYS = pd.bdate_range("2024-01-01", periods=6)


def table(closes, days=DAYS, opens=None, volume=1000.0):
    closes = np.asarray(closes, float)
    opens = closes if opens is None else np.asarray(opens, float)
    return pd.DataFrame({"Open": opens, "High": np.maximum(opens, closes), "Low": np.minimum(opens, closes), "Close": closes,
                         "Volume": volume}, index=days)


def random_table(seed, count=900):
    dice = np.random.default_rng(seed)
    closes = 50 * np.exp(np.cumsum(dice.normal(0.0003, 0.015, count)))
    return table(closes, pd.bdate_range("2021-01-01", periods=count), closes * np.exp(dice.normal(0, 0.003, count)),
                 dice.integers(1e5, 1e6, count).astype(float))


class Mix(unittest.TestCase):
    def test_one_stock_stays_itself(self):
        stock = random_table(1)
        mix = as_one_stock({"A": stock}, {"A": 3000.0}, stock.index)
        scale = 3000 / stock.Close.iloc[-1]
        np.testing.assert_allclose(mix.Close, stock.Close * scale)
        np.testing.assert_allclose(mix.Open.iloc[1:], stock.Open.iloc[1:] * scale)
        np.testing.assert_allclose(np.log(mix.Volume).diff().iloc[1:], np.log(stock.Volume).diff().iloc[1:])

    def test_by_hand(self):
        a, b = table([10, 11, 11, 11, 11, 11]), table([20, 20, 10, 10, 10, 10], opens=[20, 20, 16, 10, 10, 10])
        mix = as_one_stock({"A": a, "B": b}, {"A": 750.0, "B": 250.0}, DAYS)
        moves = mix.Close.pct_change().iloc[1:]
        np.testing.assert_allclose(moves, [0.075, -0.125, 0, 0, 0], atol=1e-12)
        self.assertAlmostEqual(mix.Close.iloc[-1], 1000)
        self.assertAlmostEqual(mix.Open.iloc[2] / mix.Close.iloc[1] - 1, 0.25 * -0.2)
        self.assertTrue((mix.High >= mix.Low).all())

    def test_a_new_stock_is_spread_over_the_others_until_it_has_prices(self):
        a, new = table([10, 11, 12.1, 12.1, 12.1, 12.1]), table([5, 5, 10], DAYS[3:])
        mix = as_one_stock({"A": a, "NEW": new}, {"A": 800.0, "NEW": 200.0}, DAYS)
        np.testing.assert_allclose(mix.Close.pct_change().iloc[1:], [0.1, 0.1, 0, 0, 0.2], atol=1e-12)

    def test_it_starts_later_when_too_much_is_missing(self):
        a, new = table([10] * 6), table([5, 5, 10], DAYS[3:])
        self.assertEqual(as_one_stock({"A": a, "NEW": new}, {"A": 700.0, "NEW": 300.0}, DAYS).index[0], DAYS[3])
        self.assertIsNone(as_one_stock({"A": a}, {"A": 700.0, "GONE": 300.0}, DAYS))

    def test_a_day_without_trading_changes_nothing(self):
        a = table([10, 10, 12, 12, 12], DAYS.delete(2))
        mix = as_one_stock({"A": a}, {"A": 1.0}, DAYS)
        self.assertAlmostEqual(mix.Open.iloc[2], mix.Close.iloc[1])
        self.assertAlmostEqual(mix.Close.iloc[2], mix.Close.iloc[1])
        self.assertTrue(np.isfinite(mix.to_numpy()).all())

    def test_a_fund_without_volume(self):
        self.assertTrue(np.isfinite(as_one_stock({"A": table([1, 2, 3, 4, 5, 6], volume=0.0)}, {"A": 1.0}, DAYS).to_numpy()).all())

    def test_later_prices_do_not_change_earlier_moves(self):
        a, b = random_table(1), random_table(2)
        crash = b.copy()
        crash.iloc[600:] *= 0.1
        one, two = (as_one_stock({"A": a, "B": x}, {"A": 6.0, "B": 4.0}, a.index).iloc[:600] for x in (b, crash))
        for column in one:
            np.testing.assert_allclose(one[column].pct_change().iloc[1:], two[column].pct_change().iloc[1:], atol=1e-9)

    def test_old_prices_are_left_out(self):
        used, left_out = pick({"A": table([1] * 6), "OLD": table([1] * 6, DAYS - pd.Timedelta(days=30)), "NONE": None},
                              {"A": 1, "OLD": 1, "NONE": 1}, DAYS[-1])
        self.assertEqual((list(used), list(left_out)), (["A"], ["OLD", "NONE"]))


class Run(unittest.TestCase):
    def start(self, account):
        return next(r.endpoint for r in forecast.forecast_router(str, lambda: account).routes
                    if isinstance(r, APIRoute) and r.path == "/api/forecast/runs")

    def ask(self, kind="price"):
        models = [m.key for m in forecast.MODELS.values() if m.kind == kind and m.checked][:1]
        return forecast.Ask(portfolio=True, kind=kind, horizon=30, years=2, models=models)

    def test_nothing_owned(self):
        with self.assertRaises(HTTPException) as caught:
            self.start({"holdings": [], "cash": 5})(self.ask())
        self.assertEqual(caught.exception.status_code, 400)

    def run_with(self, tables, holdings, kind="volatility"):
        def load(symbol):
            if symbol not in tables:
                raise forecast.Problem("no prices")
            return tables[symbol].copy()

        run = {"progress": {}, "result": None, "error": None, "cancelled": False, "asked": forecast.time.time()}
        account = {"currency": "USD", "holdings": [{"symbol": s, "value": v} for s, v in holdings.items()], "cash": 50.0}
        with patch.object(forecast, "load", load):
            forecast.work(run, self.ask(kind), account)
        return run

    def test_the_whole_run(self):
        run = self.run_with({"SPY": random_table(1), "A": random_table(2), "^TNX": random_table(3)}, {"A": 900.0, "GONE": 100.0})
        self.assertIsNone(run["error"])
        found = run["result"]
        self.assertAlmostEqual(found["history"]["closes"][-1], 1000)
        self.assertEqual(found["portfolio"]["mix"], [["A", 0.9], ["GONE", 0.1]])
        self.assertEqual((list(found["portfolio"]["left_out"]), found["portfolio"]["cash"]), (["GONE"], 50))

    def test_too_much_without_prices(self):
        run = self.run_with({"SPY": random_table(1)}, {"GONE": 100.0})
        self.assertIn("GONE", run["error"])


if __name__ == "__main__":
    unittest.main()
