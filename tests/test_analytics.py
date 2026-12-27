"""Checks of the portfolio analytics on made-up prices. Run with: python -m unittest tests.test_analytics"""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.portfolio.risk import drawdown
from backend.portfolio.risk import frontier
from backend.portfolio.risk import harvest
from backend.portfolio.risk import liquidity
from backend.portfolio.risk import portfolio_risk
from backend.portfolio.risk import stress
from backend.portfolio.risk import value_at_risk
from backend.portfolio.tax.tax import who
from backend.portfolio.tax.tax_countries import COUNTRIES


def random_market(seed, n):
    dice = np.random.default_rng(seed)
    spread = dice.normal(0, 0.2, (n + 3, n))
    return dice.uniform(0.02, 0.25, n), spread.T @ spread / 3 + np.eye(n) * 0.005


SAFE = {"risk_free": 0.04, "risk_free_day": "2026-01-02", "risk_free_name": "yield of 3-month US Treasury bills", "risk_free_source": "Yahoo Finance"}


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
            with patch.object(frontier, "past_returns", lambda s: (table, {}, None)), patch.object(frontier.short_rate, "over", lambda days, currency: SAFE):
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


    def test_worst_days_add_up_and_selling_lowers_it(self):
        dice = np.random.default_rng(5)
        x = pd.DataFrame(dice.normal(0, [0.01, 0.03], (500, 2)))
        found = portfolio_risk.worst_days(x, [0.5, 0.5])
        mix = np.sort(x.to_numpy() @ [0.5, 0.5])
        self.assertEqual(found["days"], 25)
        self.assertAlmostEqual(found["loss"], -mix[:25].mean())
        self.assertAlmostEqual(found["parts"].sum(), 1)
        self.assertGreater(found["parts"][1], 0.7)
        np.testing.assert_allclose(portfolio_risk.sold(x, [0.5, 0.5]), x[[1, 0]].std().to_numpy() * 0.5 * 252 ** 0.5)
        self.assertIsNone(portfolio_risk.worst_days(x.abs() + 0.01, [0.5, 0.5]))

    def test_factor_risk_adds_up_to_what_is_explained(self):
        dice = np.random.default_rng(6)
        days = pd.bdate_range("2023-01-02", periods=700)
        factors = pd.DataFrame(dice.normal(0, 0.01, (700, 2)), days, ["Market", "Size"]).assign(Safe=0.0)
        returns = pd.DataFrame({"A": factors.Market + 0.5 * factors.Size + dice.normal(0, 0.01, 700)})
        found = portfolio_risk.exposure(returns, pd.Series({"A": 1.0}), factors)["mix"]
        self.assertAlmostEqual(sum(f["risk"] for f in found["factors"]), found["explained"])

    def test_reaction_to_the_economy(self):
        dice = np.random.default_rng(7)
        days = pd.bdate_range("2021-01-04", periods=1000)
        market, oil = (pd.Series(dice.normal(0, 0.01, 1000), days) for _ in range(2))
        mix = market + 0.3 * oil + dice.normal(0, 0.001, 1000)
        found = portfolio_risk.reactions(mix, market, {"oil": [(1 + oil).cumprod()], "rates": [None]})
        self.assertEqual([f["key"] for f in found], ["oil"])
        self.assertAlmostEqual(found[0]["effect"], 0.03, delta=0.002)
        self.assertTrue(found[0]["clear"])


class ValueAtRisk(unittest.TestCase):
    def daily(self, n=2000, seed=8):
        return pd.Series(np.random.default_rng(seed).normal(0.0005, 0.01, n), pd.bdate_range("2015-01-01", periods=n))

    def test_by_hand(self):
        # 100 results, so the worst 5% are five of them
        var, shortfall = value_at_risk.beyond(np.arange(1, 101) / 1000 - 0.05, 0.95)
        self.assertAlmostEqual(var, 0.045)
        self.assertAlmostEqual(shortfall, 0.047)
        self.assertAlmostEqual(value_at_risk.normal(0, 1, 0.99)[0], 2.3263, 4)
        self.assertAlmostEqual(value_at_risk.normal(0, 1, 0.99)[1], 2.6652, 4)

    def test_the_methods_agree_on_ordinary_days(self):
        ways, _ = value_at_risk.three_ways(self.daily(20000), 1, 0.95)
        for way in ways[::2]:
            self.assertAlmostEqual(way["var"], 0.01 * 1.6449 - 0.0005, delta=0.0006)
            self.assertAlmostEqual(way["shortfall"], 0.01 * 2.0627 - 0.0005, delta=0.0008)

    def test_todays_volatility_raises_it_after_wild_days(self):
        daily = self.daily()
        daily.iloc[-30:] *= 4
        ways = {w["key"]: w["var"] for w in value_at_risk.three_ways(daily, 1, 0.95)[0]}
        self.assertGreater(ways["now"], 2 * ways["past"])

    def test_longer_periods_compound(self):
        daily = pd.Series([0.1, -0.1, 0.1], pd.bdate_range("2024-01-01", periods=3))
        np.testing.assert_allclose(value_at_risk.over(daily, 2), [-0.01, -0.01])

    def test_the_check_uses_only_earlier_days(self):
        daily = self.daily()
        found = value_at_risk.check(daily, 0.95)
        self.assertEqual(found["days"], 1260)
        self.assertEqual({r["verdict"] for r in found["rows"]}, {"fits"})
        changed = daily.copy()
        changed.iloc[-1] = -0.5
        later = value_at_risk.check(changed, 0.95)
        self.assertEqual({k: v for k, v in found["limits"].items()}, {k: v for k, v in later["limits"].items()})
        # The limit of the first tested day is the 25th worst of the 500 days before it
        first = len(daily) - 1260
        self.assertAlmostEqual(found["limits"]["past"][0], -np.sort(daily.iloc[first - 500:first])[24], 5)
        self.assertIsNone(value_at_risk.check(daily.tail(700), 0.95))

    def test_kupiec(self):
        self.assertAlmostEqual(value_at_risk.chance_of(50, 1000, 0.05), 1)
        self.assertLess(value_at_risk.chance_of(80, 1000, 0.05), 0.001)
        self.assertGreater(value_at_risk.chance_of(0, 250, 0.01), 0.01)

    def test_worst_periods_do_not_overlap(self):
        daily = self.daily(300)
        stocks = pd.DataFrame({"A": daily * 0.4, "B": daily * 0.6})
        results = value_at_risk.over(daily, 21)
        found = value_at_risk.worst_periods(results, 21, stocks, results)
        self.assertEqual(found[0]["change"], results.min())
        spans = sorted((f["from"], f["to"]) for f in found)
        self.assertTrue(all(a[1] < b[0] for a, b in zip(spans, spans[1:])))

    def test_account_with_cash(self):
        daily = self.daily()
        returns = pd.DataFrame({"A": daily, "SPY": daily})
        holdings = [{"symbol": "A", "value": 250.0}]
        with patch.object(value_at_risk, "todays_mix", lambda h, total: (returns, pd.Series({"A": 1.0}), {}, None)):
            found = value_at_risk.measure(holdings, 1000.0)
            limits = value_at_risk.risk_limits(holdings, 1000.0)
            with self.assertRaises(HTTPException):
                value_at_risk.measure(holdings, 0)
        self.assertAlmostEqual(found["var"], found["market"]["var"] / 4)
        self.assertEqual(found["var"], limits["var"]["95"])
        self.assertEqual(found["shortfall"], limits["shortfall"]["95"])
        self.assertGreater(limits["var"]["99"], limits["var"]["95"])
        self.assertAlmostEqual(sum(found["bars"]["parts"]), 1)
        # The bars left of the limit hold the worst 5% of days
        left = round((-found["var"] - found["bars"]["from"]) / found["bars"]["width"])
        self.assertAlmostEqual(sum(found["bars"]["parts"][:left]), 0.05, delta=0.001)


class Liquidity(unittest.TestCase):
    def test_days_and_cost_by_hand(self):
        days, cost = liquidity.selling(500, (1000, 0.02, 1), 0.1)
        self.assertAlmostEqual(days, 5)
        self.assertAlmostEqual(cost, 0.02 * 0.1 ** 0.5)    # 5 days at 10% of the volume
        days, cost = liquidity.selling(40, (1000, 0.02, 0.5), 0.1)
        self.assertAlmostEqual(days, 0.8)
        self.assertAlmostEqual(cost, 0.02 * 0.04 ** 0.5)

    def test_the_account_and_a_larger_one(self):
        rows = [{"symbol": s, "value": v, "fund": False, "conditions": {"ordinary": (1000, 0.01, 1), "quiet": (500, 0.01, 1), "crisis": (500, 0.04, 0.5)}}
                for s, v in (("BIG", 300.0), ("SMALL", 100.0))]
        found = liquidity.together(rows, 0.1, 1)
        ordinary, _, crisis = found["markets"]
        self.assertEqual((ordinary["slowest"], round(ordinary["days"], 9), round(crisis["days"], 9)), ("BIG", 3, 12))
        self.assertAlmostEqual(ordinary["in_a_day"], 0.5)
        self.assertAlmostEqual(ordinary["most_days"], 2.8)    # 280 of BIG and all of SMALL are 95% of 400
        self.assertAlmostEqual(liquidity.together(rows, 0.1, 10)["markets"][0]["days"], 30)

    def test_conditions(self):
        days = pd.bdate_range("2022-01-03", periods=800)
        dice = np.random.default_rng(9)
        moves = dice.normal(0, 0.01, 800)
        moves[100:140] *= 5
        found = liquidity.conditions(pd.Series(np.arange(1, 253), days[-252:], dtype=float), pd.Series(np.exp(np.cumsum(moves)), days))
        self.assertEqual(found["ordinary"][0], 221)
        self.assertAlmostEqual(found["quiet"][0], 13.55)
        self.assertGreater(found["crisis"][1], 3 * found["ordinary"][1])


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


    def test_everything_is_counted_in_the_portfolios_currency(self):
        """A US stock that fell with the S&P 500 while the US dollar rose by a quarter: a Canadian lost less, and an American with a Canadian stock lost more."""
        days = pd.DatetimeIndex(["2008-01-02", "2009-03-09"])
        rates = {"USD": pd.Series([1.0, 1.0], days), "CAD": pd.Series([1.0, 1.25], days)}
        falls = pd.Series([100, 50.0], days)
        with patch.object(stress, "dollar_rates", rates.get), patch.dict(stress.currencies.listed, {"US": "USD", "CA.TO": "CAD"}):
            self.assertAlmostEqual(stress.in_currency("US", falls, "CAD").iloc[-1], 62.5)
            self.assertAlmostEqual(stress.in_currency("CA.TO", falls, "USD").iloc[-1], 40)
            self.assertIs(stress.in_currency("CA.TO", falls, "CAD"), falls)
            self.assertEqual(len(stress.in_currency("US", pd.Series([90, 100.0], pd.DatetimeIndex(["2000-01-03", "2008-01-02"])), "CAD")), 1)    # no rate that early

    def test_the_market_is_back_when_the_index_is(self):
        days = pd.DatetimeIndex(["2020-02-19", "2020-03-23", "2020-08-18"])
        index, own = pd.Series([100, 70, 101.0], days), pd.Series([100, 77, 95.0], days)
        crash = stress.replay([{"symbol": "A", "value": 1.0}], 1, {"A": own}, own, {"A": (1, True)}, index)[0]
        self.assertAlmostEqual(crash["market"], -0.23)
        self.assertEqual(crash["back"], "2020-08-18")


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
        with patch.object(drawdown, "todays_mix", lambda h, total: (returns, pd.Series({"A": 1.0}), {}, "A")):
            found = drawdown.of_mix([], 1)
        self.assertEqual(len(found["times"]), 253)
        self.assertAlmostEqual(found["rolling"][2]["stats"]["yours"]["latest"], 1.001 ** 252 - 1)
        self.assertIsNone(found["limited_by"])

    def test_it_starts_on_a_day_with_a_close(self):
        """The weekday before the first return can be a holiday, such as New Year's Day."""
        days = pd.bdate_range("2023-01-03", periods=600).drop("2024-01-01")
        returns = pd.DataFrame({"A": 0.001, "SPY": 0.0005}, days)
        returns.attrs["first_close"] = pd.Timestamp("2022-12-30")    # January 2 was a holiday
        with patch.object(drawdown, "todays_mix", lambda h, total: (returns, pd.Series({"A": 1.0}), {}, None)):
            self.assertEqual(drawdown.of_mix([], 3)["times"][0], "2022-12-30")
        after_holiday = returns.iloc[:list(days).index(pd.Timestamp("2024-01-02")) + 252]
        with patch.object(drawdown, "todays_mix", lambda h, total: (after_holiday, pd.Series({"A": 1.0}), {}, None)):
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
