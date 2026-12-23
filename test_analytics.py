"""Checks of the portfolio analytics on made-up prices. Run with: python -m unittest test_analytics"""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi import HTTPException

import drawdown
import frontier
import harvest
import portfolio_risk
import stress
from tax import who
from tax_countries import COUNTRIES


def random_market(seed, n):
    dice = np.random.default_rng(seed)
    spread = dice.normal(0, 0.2, (n + 3, n))
    return dice.uniform(0.02, 0.25, n), spread.T @ spread / 3 + np.eye(n) * 0.005


class Frontier(unittest.TestCase):
    def test_two_stocks_by_hand(self):
        means, cov = np.array([0.05, 0.15]), np.diag([0.01, 0.04])
        path = frontier.frontier(means, cov, 1.0)
        np.testing.assert_allclose(path[0], [0.8, 0.2], atol=1e-4)
        np.testing.assert_allclose(path[-1], [0, 1])
        # Without a limit on one stock the best ratio is proportional to (mean - safe) / variance: 3 and 3
        np.testing.assert_allclose(frontier.best_ratio(path, means, cov, 1.0, 0.02), [3 / 6.25, 3.25 / 6.25], atol=1e-3)

    def test_no_random_mix_beats_it(self):
        for seed in range(6):
            for n, most in ((3, 1.0), (6, 0.4), (12, 0.25)):
                means, cov = random_market(seed, n)
                path = np.array(frontier.frontier(means, cov, most))
                np.testing.assert_allclose(path.sum(axis=1), 1)
                self.assertTrue((path >= 0).all() and (path <= most + 1e-6).all())
                gain, risk = path @ means, np.sqrt(np.einsum("ij,jk,ik->i", path, cov, path))
                self.assertTrue((np.diff(gain) > 0).all() and (np.diff(risk) > -1e-7).all())
                cloud = frontier.random_mixes(n, most)
                self.assertEqual(len(cloud), frontier.CLOUD)
                self.assertLess(cloud.max(), most + 1e-6)
                np.testing.assert_allclose(cloud.sum(axis=1), 1)
                mine, theirs = cloud @ means, np.sqrt(np.einsum("ij,jk,ik->i", cloud, cov, cloud))
                self.assertTrue((theirs >= np.interp(mine, gain, risk) - 1e-3).all())
                best = frontier.best_ratio(list(path), means, cov, most, 0.04)
                self.assertGreaterEqual((best @ means - 0.04) / np.sqrt(best @ cov @ best), ((mine - 0.04) / theirs).max() - 1e-6)

    def test_equal_returns_leave_one_mix(self):
        self.assertEqual(len(frontier.frontier(np.array([0.1, 0.1]), np.diag([0.01, 0.01]), 1.0)), 1)

    def test_whole_answer_and_a_check_that_has_not_seen_the_last_year(self):
        dice = np.random.default_rng(1)
        days = pd.bdate_range("2022-01-03", periods=756)
        market = dice.normal(0.0004, 0.01, 756)
        returns = pd.DataFrame({"SPY": market, **{s: market * b + dice.normal(0.0002, 0.01, 756) for s, b in (("A", 0.5), ("B", 1), ("C", 1.5))}}, index=days)
        ask = frontier.Ask(symbols=["A", "B", "C"], years=3)
        holdings = [{"symbol": "A", "value": 300.0}, {"symbol": "Z", "value": 200.0}]

        def run(table, ask=ask, holdings=holdings):
            with patch.object(frontier, "past_returns", lambda s: (table, {}, None)), patch.object(frontier, "treasury_yield", lambda: (0.04, "2026-01-02")):
                return frontier.explore(ask, holdings, 1000.0, str)
        found = run(returns)
        self.assertEqual(found["current"]["weights"], [1, 0, 0])
        self.assertAlmostEqual(found["share"], 0.3)
        self.assertAlmostEqual(run(returns, holdings=holdings[1:])["share"], 0.8)
        changed = returns.copy()
        changed.iloc[-252:] *= -1
        self.assertEqual([r["promised"] for r in found["check"]["rows"]], [r["promised"] for r in run(changed)["check"]["rows"]])
        self.assertIsNone(run(returns.tail(300))["check"])
        with self.assertRaises(HTTPException):
            run(returns, frontier.Ask(symbols=["A", "B", "C"], limit=33))


class Risk(unittest.TestCase):
    def test_parts_add_up(self):
        dice = np.random.default_rng(2)
        x = dice.normal(0, [0.01, 0.02, 0.03], (252, 3))
        x[:, 2] = -x[:, 1] * 0.5
        w = np.array([0.5, 0.4, 0.1])
        found = portfolio_risk.contributions(pd.DataFrame(x), w)
        self.assertAlmostEqual(found["parts"].sum(), 1)
        self.assertLess(found["parts"][2], 0)    # it moves against the others
        self.assertAlmostEqual(found["volatility"], np.std(x @ w, ddof=1) * 252 ** 0.5)

    def test_factors_are_found_and_add_up(self):
        dice = np.random.default_rng(3)
        days = pd.bdate_range("2023-01-02", periods=700)
        factors = pd.DataFrame(dice.normal(0, 0.01, (700, 6)), days, ["Market", "Size", "Value", "Profitability", "Investment", "Momentum"]).assign(Safe=0.0001)
        real = {"A": [1.2, 0.5, 0, 0, 0, -0.3], "B": [0.8, 0, 0.4, 0, 0, 0.6]}
        returns = pd.DataFrame({s: factors.iloc[:, :6] @ b + 0.0001 + dice.normal(0, 0.002, 700) for s, b in real.items()})
        found = portfolio_risk.exposure(returns, pd.Series({"A": 0.75, "B": 0.25}), factors)
        for stock in found["stocks"]:
            np.testing.assert_allclose([f["value"] for f in stock["factors"]], real[stock["symbol"]], atol=0.04)
        for i, f in enumerate(found["mix"]["factors"]):
            self.assertAlmostEqual(f["value"], 0.75 * found["stocks"][0]["factors"][i]["value"] + 0.25 * found["stocks"][1]["factors"][i]["value"])


class Stress(unittest.TestCase):
    def test_real_and_estimated_changes(self):
        days = pd.DatetimeIndex(["2020-02-18", "2020-02-19", "2020-03-23", "2020-08-18"])
        market, old = pd.Series([99, 100, 70, 101.0], days), pd.Series([49, 50, 40, 60.0], days)
        holdings = [{"symbol": "OLD", "value": 500.0}, {"symbol": "NEW", "value": 300.0}]
        found = stress.replay(holdings, 1000, {"OLD": old, "NEW": old[3:]}, market, {"OLD": (1, True), "NEW": (1.5, True)})
        self.assertEqual([c["name"] for c in found], ["Covid crash"])
        crash = found[0]
        self.assertAlmostEqual(crash["market"], -0.3)
        self.assertAlmostEqual(crash["amount"], -0.2 * 500 - 0.45 * 300)
        self.assertAlmostEqual(crash["account"], -0.235)
        self.assertAlmostEqual(crash["estimated"], 0.375)
        self.assertEqual(crash["back"], "2020-08-18")

    def test_beta(self):
        market = pd.Series(np.cumprod(1 + np.random.default_rng(4).normal(0, 0.01, 300)), pd.bdate_range("2024-01-01", periods=300))
        double = (1 + 2 * market.pct_change().fillna(0)).cumprod()
        self.assertAlmostEqual(stress.beta_of(double, market)[0], 2)
        self.assertEqual(stress.beta_of(double[:20], market), (1.0, False))


class Drawdown(unittest.TestCase):
    def test_falls_by_hand(self):
        growth = pd.Series([1, 1.1, 0.99, 0.88, 1.0, 1.1, 1.2, 0.9], pd.bdate_range("2024-01-01", periods=8))
        deep, open_ = drawdown.falls(growth)[1], drawdown.falls(growth)[0]
        self.assertAlmostEqual(open_["depth"], -0.25)
        self.assertIsNone(open_["back"])
        self.assertAlmostEqual(deep["depth"], -0.2)
        self.assertEqual((deep["from"], deep["low"], deep["back"], deep["days_down"], deep["days_up"]), ("2024-01-02", "2024-01-04", "2024-01-08", 2, 2))

    def test_rolling(self):
        growth = pd.Series(1.001 ** np.arange(100), pd.bdate_range("2024-01-01", periods=100))
        found = drawdown.analyze(growth, growth)["rolling"]
        self.assertAlmostEqual(found[0]["stats"]["yours"]["middle"], 1.001 ** 21 - 1)
        self.assertEqual(len(found[0]["times"]), 79)
        self.assertEqual(found[2]["missing"], 153)

    def test_a_mix_of_one_stock_is_that_stock(self):
        days = pd.bdate_range("2024-01-02", periods=300)
        returns = pd.DataFrame({"A": 0.001, "SPY": 0.0005}, days)
        returns.attrs["first_close"] = pd.Timestamp("2023-12-29")
        with patch.object(drawdown, "todays_mix", lambda h: (returns, pd.Series({"A": 1.0}), {}, "A")):
            found = drawdown.of_mix([], 1)
        self.assertEqual(len(found["times"]), 253)
        self.assertAlmostEqual(found["rolling"][2]["stats"]["yours"]["latest"], 1.001 ** 252 - 1)
        self.assertIsNone(found["limited_by"])

    def test_it_starts_on_a_day_with_a_close(self):
        """The weekday before the first return can be a holiday, such as New Year's Day."""
        days = pd.bdate_range("2023-01-03", periods=600).drop("2024-01-01")
        returns = pd.DataFrame({"A": 0.001, "SPY": 0.0005}, days)
        returns.attrs["first_close"] = pd.Timestamp("2022-12-30")    # January 2 was a holiday
        with patch.object(drawdown, "todays_mix", lambda h: (returns, pd.Series({"A": 1.0}), {}, None)):
            self.assertEqual(drawdown.of_mix([], 3)["times"][0], "2022-12-30")
        after_holiday = returns.iloc[:list(days).index(pd.Timestamp("2024-01-02")) + 252]
        with patch.object(drawdown, "todays_mix", lambda h: (after_holiday, pd.Series({"A": 1.0}), {}, None)):
            self.assertEqual(drawdown.of_mix([], 1)["times"][0], "2023-12-29")


class Harvest(unittest.TestCase):
    TRADES = [("2026-01-05", "UP", "buy", 10, 100.0), ("2026-01-05", "DOWN", "buy", 100, 50.0), ("2026-01-05", "WIN", "buy", 100, 10.0),
              ("2026-06-01", "WIN", "sell", 100, 40.0)]
    TYPED = {"state": 0, "gains_rate": 0, "dividends_rate": 0, "us_rate": 30}

    def run_for(self, code, choice, trades=TRADES, picked=None, held=None):
        country, person = who(code, 100_000, choice, self.TYPED)
        now = {"trades": trades, "positions": held or {"UP": (10, 100), "DOWN": (100, 50)}}
        return harvest.losers(country, person, now, {"UP": 120.0, "DOWN": 30.0}, [], [("2026-01-01", 1.0)], "2026-07-01", picked)

    def test_a_loss_lowers_the_tax_on_a_gain(self):
        found = self.run_for("US", "single")
        self.assertEqual([s["symbol"] for s in found["stocks"]], ["DOWN"])
        self.assertAlmostEqual(found["stocks"][0]["loss"], 2000)
        self.assertAlmostEqual(found["before"]["net"], 3000)
        self.assertAlmostEqual(found["after"]["net"], 1000)
        self.assertAlmostEqual(found["saved"], 2000 * 0.22)
        self.assertEqual(found["winners"][0]["symbol"], "UP")

    def test_nothing_picked_saves_nothing(self):
        found = self.run_for("CA", "ON", picked=[])
        self.assertEqual((found["saved"], found["picked"], len(found["stocks"])), (0, [], 1))
        self.assertGreater(self.run_for("CA", "ON")["saved"], 0)

    def test_every_country_works(self):
        for code, c in COUNTRIES.items():
            self.assertGreaterEqual(self.run_for(code, c.choice[2] if c.choice else "")["saved"], -1e-6)


if __name__ == "__main__":
    unittest.main()
