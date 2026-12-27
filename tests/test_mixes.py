"""Checks of the five methods and the limits of Suggested mix. Run with: python -m unittest tests.test_mixes"""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.portfolio import mixes
from backend.portfolio import optimize
from backend.portfolio.mixes import Group, Impossible, Rules
from backend.portfolio.risk import frontier


def free(n, most=1.0):
    return Rules(np.zeros(n), np.full(n, most))


def market(seed, n):
    dice = np.random.default_rng(seed)
    x = dice.normal(0, 0.01, (252, n)) * dice.uniform(0.5, 2, n) + dice.normal(0, 0.01, (252, 1))
    return dice.uniform(0.02, 0.2, n), mixes.covariance(x) * 252


class Methods(unittest.TestCase):
    def test_lowest_risk_matches_the_other_solver(self):
        for seed in range(5):
            _, cov = market(seed, 10)
            np.testing.assert_allclose(mixes.lowest_risk(cov, free(10, 0.25)), mixes.steadiest(cov, 0.25), atol=1e-4)

    def test_unrelated_stocks_by_hand(self):
        # Without correlation, risk parity and maximum diversification both give weights of one over the volatility
        cov = np.diag([0.1, 0.2, 0.4]) ** 2
        by_hand = np.array([4, 2, 1]) / 7
        np.testing.assert_allclose(mixes.risk_parity(cov, free(3)), by_hand, atol=1e-6)
        np.testing.assert_allclose(mixes.most_diversified(cov, free(3)), by_hand, atol=1e-4)
        self.assertAlmostEqual(mixes.diversification(by_hand, cov), 3 ** 0.5)

    def test_risk_parity_gives_every_stock_the_same_risk(self):
        for seed in range(5):
            _, cov = market(seed, 12)
            np.testing.assert_allclose(mixes.risk_parts(mixes.risk_parity(cov, free(12)), cov), 1 / 12, atol=1e-6)

    def test_risk_parity_under_a_limit_stays_as_equal_as_it_can(self):
        cov = np.diag([0.05, 0.2, 0.3, 0.4]) ** 2
        w = mixes.risk_parity(cov, free(4, 0.4))
        self.assertAlmostEqual(w[0], 0.4, places=4)
        off = lambda w: ((mixes.risk_parts(w, cov) - 0.25) ** 2).sum()
        cloud = frontier.random_mixes(4, 0.4)
        self.assertLessEqual(off(w), min(off(c) for c in cloud) + 1e-6)

    def test_no_random_mix_is_more_diversified_or_returns_more(self):
        for seed in range(4):
            means, cov = market(seed, 8)
            cloud = frontier.random_mixes(8, 0.3)
            best = mixes.diversification(mixes.most_diversified(cov, free(8, 0.3)), cov)
            self.assertGreaterEqual(best, max(mixes.diversification(c, cov) for c in cloud) - 1e-6)
            risk = mixes.risk_of(mixes.lowest_risk(cov, free(8, 0.3)), cov) * 1.1
            w = mixes.highest_return(means, cov, free(8, 0.3), risk)
            self.assertLessEqual(mixes.risk_of(w, cov), risk + 1e-5)
            self.assertGreaterEqual(w @ means, max(c @ means for c in cloud if mixes.risk_of(c, cov) <= risk) - 1e-6)

    def test_mean_variance_lies_on_the_efficient_frontier(self):
        means, cov = market(1, 8)
        point = frontier.frontier(means, cov, 0.4)[15]
        np.testing.assert_allclose(mixes.highest_return(means, cov, free(8, 0.4), mixes.risk_of(point, cov)), point, atol=2e-3)

    def test_too_little_risk_gives_the_calmest_mix(self):
        means, cov = market(2, 6)
        np.testing.assert_allclose(mixes.highest_return(means, cov, free(6), 0.001), mixes.lowest_risk(cov, free(6)))


class BlackLitterman(unittest.TestCase):
    def setUp(self):
        _, self.cov = market(3, 5)
        self.owned = np.array([0.4, 0.25, 0.2, 0.1, 0.05])
        self.implied = mixes.market_returns(self.cov, self.owned, 2.5)

    def test_without_views_it_is_the_market(self):
        same = mixes.blend(self.implied, self.cov, [])
        np.testing.assert_allclose(mixes.best_tradeoff(same, self.cov, free(5), 2.5), self.owned, atol=1e-4)

    def test_a_view_moves_the_return_by_its_confidence(self):
        for sure in mixes.CONFIDENCE.values():
            found = mixes.blend(self.implied, self.cov, [(np.eye(5)[1], 0.3, sure)])
            self.assertAlmostEqual(found[1], self.implied[1] + sure * (0.3 - self.implied[1]))
        beats = np.array([1.0, -1, 0, 0, 0])
        found = mixes.blend(self.implied, self.cov, [(beats, 0.1, 0.5)])
        self.assertAlmostEqual(beats @ found, (beats @ self.implied + 0.1) / 2)

    def test_a_good_view_buys_more_of_the_stock(self):
        higher = mixes.blend(self.implied, self.cov, [(np.eye(5)[4], self.implied[4] + 0.05, 0.5)])
        self.assertGreater(mixes.best_tradeoff(higher, self.cov, free(5), 2.5)[4], self.owned[4] + 0.01)


class Limits(unittest.TestCase):
    def test_every_method_keeps_to_them(self):
        for seed in range(4):
            means, cov = market(seed, 9)
            rules = Rules(np.array([0.05] + [0] * 8), np.full(9, 0.3), [Group("a", np.array([1, 1, 1, 0, 0, 0, 0, 0, 0.4]), 0, 0.2), Group("b", np.array([0, 0, 0, 0, 0, 0, 1, 1, 0.0]), 0.35, 1)])
            for method, w in optimize.pick_all(cov, rules, means, 0.18, np.full(9, 1 / 9), 2.5, []).items():
                with self.subTest(method=method, seed=seed):
                    self.assertAlmostEqual(w.sum(), 1)
                    self.assertTrue(rules.met_by(w, 1e-4))

    def test_small_parts_become_zero(self):
        for seed in range(4):
            _, cov = market(seed, 20)
            w = mixes.without_crumbs(lambda keep, r: mixes.lowest_risk(cov[np.ix_(keep, keep)], r), free(20, 0.25))
            self.assertTrue(((w == 0) | (w >= mixes.LEAST)).all())

    def test_impossible_limits_are_named(self):
        rules = Rules(np.zeros(3), np.ones(3), [Group("Technology", np.ones(3), 0, 0.4)])
        with self.assertRaises(Impossible):
            mixes.lowest_risk(np.eye(3), rules)
        self.assertIn("Technology", optimize.explain(rules, 3))
        self.assertIn("at most 90%", optimize.explain(free(3, 0.3), 3))
        self.assertIn("120%", optimize.explain(Rules(np.full(3, 0.4), np.ones(3)), 3))


class WholeAnswer(unittest.TestCase):
    def setUp(self):
        dice = np.random.default_rng(5)
        days = pd.bdate_range("2024-01-02", periods=504)
        spy = dice.normal(0.0004, 0.01, 504)
        self.returns = pd.DataFrame({"SPY": spy, **{s: spy * b + dice.normal(0.0002, 0.008, 504) for s, b in (("A", 0.5), ("B", 0.8), ("C", 1.2), ("D", 1.5))}}, index=days)
        self.facts = {"A": ("Energy", "Stocks", 100.0), "B": ("Technology", "Stocks", 300.0), "C": ("Technology", "Stocks", 600.0), "D": (None, "Bonds", None)}
        self.account = {"total": 1000.0, "free": 400.0, "cash": 400.0, "holdings": [{"symbol": "A", "qty": 40, "price": 10.0, "value": 400.0}, {"symbol": "B", "qty": 20, "price": 10.0, "value": 200.0}]}

    def run_it(self, table=None, account=None, **ask):
        def facts(symbol, currency):
            sector, kind, worth = self.facts[symbol]
            return {"name": symbol, "sectors": {sector: 1.0} if sector else {}, "kinds": {kind: 1.0}, "worth": worth, "fund": False}
        with patch.object(optimize, "daily_returns", lambda s: (self.returns if table is None else table, {})), patch.object(optimize, "look_up", facts), \
                patch.object(optimize, "treasury_yield", lambda: (0.04, "2026-01-02")), patch.object(optimize, "latest_price", lambda s: 10.0):
            return optimize.optimize(optimize.Ask(**ask), self.account if account is None else account, ["C", "D"])

    def test_all_methods_answer(self):
        found = self.run_it()
        self.assertEqual([m["key"] for m in found["mixes"]], list(mixes.METHODS))
        for m in found["mixes"]:
            self.assertAlmostEqual(sum(m["weights"]), 1)
            self.assertAlmostEqual(sum(m["risk"]), 1)
            self.assertLessEqual(max(m["weights"]), 0.4 + 1e-6)
            self.assertIsNotNone(m["check"])
        self.assertAlmostEqual(found["invested"], 600)
        self.assertEqual([m["weight"] for m in found["market"]], [0.1, 0.3, 0.6, 0])

    def test_the_check_has_not_seen_the_past_year(self):
        changed = self.returns.copy()
        changed.iloc[-252:, 1:] = np.random.default_rng(9).normal(0, 0.02, (252, 4))
        seen = []
        real = optimize.pick_all

        def spy(cov, *rest):
            seen.append(real(cov, *rest))
            return seen[-1]
        with patch.object(optimize, "pick_all", spy):
            self.run_it()
            self.run_it(changed)
        for method in ("steady", "parity", "spread", "return"):    # Black-Litterman also uses company values, moved back with the price
            np.testing.assert_allclose(seen[1][method], seen[3][method])

    def test_a_cash_target_changes_the_money_to_split(self):
        found = self.run_it(cash=10)
        self.assertAlmostEqual(found["invested"], 900)
        self.assertAlmostEqual(found["cash"]["after"], 0.1)
        self.assertAlmostEqual(self.run_it(cash=70)["invested"], 300)

    def test_limits_on_sectors_types_and_stocks(self):
        found = self.run_it(sector=40, limits=[{"kind": "type", "name": "Bonds", "least": 20, "most": 25}, {"kind": "stock", "name": "A", "least": 0, "most": 60}])
        for m in found["mixes"]:
            self.assertLessEqual(m["sectors"].get("Technology", 0), 0.4 + 1e-4)
            self.assertTrue(0.2 - 1e-4 <= m["kinds"]["Bonds"] <= 0.25 + 1e-4)
        for wrong in ({"sector": 10}, {"limits": [{"kind": "type", "name": "Crypto", "least": 5}]}, {"least": 30, "most": 20, "sector": 5}, {"views": [{"symbol": "A", "beats": "A", "percent": 3}]}):
            with self.assertRaises(HTTPException):
                self.run_it(**wrong)

    def test_a_view_about_a_stock_that_is_not_here_is_reported(self):
        self.assertEqual(self.run_it(views=[{"symbol": "ZZZ", "percent": 5}])["unused"], ["ZZZ"])

    def test_without_holdings_or_two_years(self):
        nothing = {"total": 1000.0, "free": 1000.0, "cash": 1000.0, "holdings": []}
        with patch.dict(self.facts):
            with patch.object(optimize, "MIN_STOCKS", 2):
                found = self.run_it(self.returns[["SPY", "C", "D"]], nothing, most=80)
        self.assertIsNone(found["current"])
        self.assertIsNone(found["mixes"][0]["shares"])
        short = self.returns.copy()
        short.iloc[:100, 1] = np.nan
        found = self.run_it(short)
        self.assertEqual((found["too_new"], found["mixes"][0]["check"]), (["A"], None))


if __name__ == "__main__":
    unittest.main()
