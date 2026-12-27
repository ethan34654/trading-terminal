"""Checks of the core financial math against hand-worked answers, textbook values and other libraries.
Run with: python -m unittest tests.test_financial_math"""
import random
import unittest
from datetime import date, timedelta
from unittest.mock import patch

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import linregress

from backend.common import short_rate
from backend.portfolio import benchmarks
from backend.portfolio import montecarlo
from backend.portfolio import optimize
from backend.portfolio import performance
from backend.portfolio import splits
from backend.portfolio.risk import frontier
from backend.portfolio.risk import metrics
from backend.portfolio.risk import risk
from backend.portfolio.tax import tax_lots
from backend.portfolio.tax.tax_countries import COUNTRIES
from backend.portfolio.tax.tax_rates import income_tax
from backend.research import backtest
from backend.research import dcf
from backend.research import valuation
from backend.trade import alerts
from backend.trade import technical

SAME_MONEY = lambda day: 1


def returns(seed, days=252, mean=0.0004, size=0.012):
    return np.random.default_rng(seed).normal(mean, size, days)


class ShortRate(unittest.TestCase):
    DAYS = pd.bdate_range("2026-01-05", periods=10)

    def setUp(self):
        for memory in (short_rate.kept, short_rate.failed):
            patcher = patch.dict(memory, clear=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    def answers(self, **found):
        def read(value):
            if value is None:
                raise ValueError("no answer")
            return value
        return patch.dict(short_rate.SOURCES, {code: (code, "a source", lambda value=value: read(value)) for code, value in found.items()})

    def test_a_bill_by_hand(self):
        # $100 in 91 days at a quoted 4.34% costs 100 - 4.34 x 91/360, and earns the rest on what it cost
        cost = 100 - 4.34 * 91 / 360
        self.assertAlmostEqual(short_rate.bill_yield(0.0434), (100 / cost - 1) * 365 / 91)

    def test_the_average_of_the_days_that_count(self):
        rates = pd.Series([0.01, 0.02, 0.04], pd.DatetimeIndex(["2025-01-01", "2026-01-01", "2026-01-12"]))    # the last one from the second week on
        with self.answers(CAD=rates, USD=None):
            found = short_rate.over(self.DAYS, "CAD")
        self.assertAlmostEqual(found["risk_free"], 0.03)
        self.assertEqual((found["risk_free_name"], found["risk_free_day"]), ("CAD", "2026-01-12"))

    def test_a_currency_without_a_rate_gets_the_us_one(self):
        with self.answers(USD=pd.Series([0.04], self.DAYS[:1]), CAD=None):
            for currency in ("SGD", "CAD"):
                self.assertEqual(short_rate.over(self.DAYS, currency)["risk_free_name"], "USD")

    def test_without_any_source_it_says_so(self):
        with self.answers(USD=None):
            found = short_rate.over(self.DAYS, "USD")
        self.assertAlmostEqual(found["risk_free"], short_rate.STAND_IN)
        self.assertIsNone(found["risk_free_day"])


class Risk(unittest.TestCase):
    def test_ratios(self):
        market = returns(1)
        mine = 0.8 * market + returns(2, size=0.005)
        self.assertAlmostEqual(metrics.volatility(mine), pd.Series(mine).std() * 252 ** 0.5)
        self.assertAlmostEqual(metrics.beta(mine, market), linregress(market, mine).slope)
        self.assertAlmostEqual(metrics.sharpe(mine, 0.04), (mine.mean() * 252 - 0.04) / (mine.std(ddof=1) * 252 ** 0.5))

    def test_sortino_by_hand(self):
        # Two days in four fall 1% below a safe rate of zero: the root of their mean square is 0.01 / sqrt(2)
        self.assertAlmostEqual(metrics.sortino([0.02, -0.01, 0.02, -0.01], 0), 0.005 * 252 / (0.01 / 2 ** 0.5 * 252 ** 0.5))
        self.assertIsNone(metrics.sortino([0.01, 0.02], 0))
        self.assertIsNone(metrics.sharpe([0.0, 0.0, 0.0], 0.04))

    def test_biggest_drop_ignores_withdrawn_cash(self):
        point = lambda day, account, growth, changed=0: {"time": day, "account": account, "growth": growth, "changed": changed}
        found = risk.biggest_drop([point("1", 100, 1), point("2", 120, 1.2), point("3", 40, 1.2, -80), point("4", 30, 0.9), point("5", 36, 1.08)])
        self.assertAlmostEqual(found["worst"]["part"], 0.25)
        self.assertAlmostEqual(found["below_high"], 0.1)

    def test_yearly_returns(self):
        days = pd.bdate_range("2015-01-01", "2026-06-30")
        closes = pd.Series(100 * 1.08 ** ((days - days[0]).days / 365.25), days)
        found = benchmarks.past_returns(closes, date(2026, 6, 30))
        for key in ("year", "five", "ten"):
            self.assertAlmostEqual(found[key], 0.08, places=3)


class Performance(unittest.TestCase):
    def test_added_cash_is_not_growth(self):
        index = [("2026-01-02", 100.0), ("2026-01-05", 100.0), ("2026-01-06", 110.0), ("2026-01-07", 110.0)]
        closes = {"A": [("2026-01-05", 10.0), ("2026-01-06", 11.0), ("2026-01-07", 11.0)]}
        trades = [("2026-01-05", "A", "buy", 100, 10.0)]
        points = performance.compare(trades, closes, index, 1000, changes=[("2026-01-07", 500)])
        self.assertAlmostEqual(points[-1]["account"], 1600)
        self.assertAlmostEqual(points[-1]["sp500"], 1600)
        self.assertAlmostEqual(points[-1]["growth"], 1.1)

    def test_a_split_changes_no_money(self):
        trades = [("2026-01-05", "A", "buy", 5, 90.0), ("2026-03-02", "A", "sell", 4, 60.0)]
        closes = {"A": [("2026-01-05", 60.0), ("2026-01-30", 60.0), ("2026-02-02", 60.0)]}    # in the shares after a 3-for-2 split
        found, applied = splits.in_todays_shares(trades, {"A": [("2026-02-02", 1.5)]}, closes)
        self.assertEqual([(t[2], float(t[3]), float(t[4])) for t in found], [("buy", 7.5, 60.0), ("sell", 0.5, 60.0), ("sell", 4.0, 60.0)])
        self.assertAlmostEqual(applied[0]["cash"], 30)


class Mixes(unittest.TestCase):
    def setUp(self):
        dice = np.random.default_rng(3)
        self.moves = dice.multivariate_normal(np.zeros(6), np.eye(6) * 1e-4 + 5e-5, 300) * dice.uniform(0.5, 2, 6)
        self.cov = optimize.covariance(self.moves)

    def best(self, work, most):
        return minimize(work, np.full(6, 1 / 6), bounds=[(0, most)] * 6, constraints={"type": "eq", "fun": lambda w: w.sum() - 1}, options={"ftol": 1e-14}).x

    def test_shrinkage_matches_scikit_learn(self):
        from sklearn.covariance import ledoit_wolf
        np.testing.assert_allclose(self.cov, ledoit_wolf(self.moves)[0], rtol=1e-9)

    def test_lowest_risk(self):
        np.testing.assert_allclose(optimize.steadiest(self.cov, 0.25), self.best(lambda w: w @ self.cov @ w * 1e4, 0.25), atol=1e-3)

    def test_best_sharpe_ratio(self):
        means, cov = np.array([0.05, 0.07, 0.09, 0.12, 0.10, 0.06]), self.cov * 252
        ratio = lambda w: (w @ means - 0.03) / np.sqrt(w @ cov @ w)
        found = frontier.best_ratio(frontier.frontier(means, cov, 1.0), means, cov, 1.0, 0.03)
        self.assertAlmostEqual(ratio(found), ratio(self.best(lambda w: -ratio(w), 1)), places=5)


class MonteCarlo(unittest.TestCase):
    def test_steady_growth_with_added_money(self):
        values, drops = montecarlo.simulate(np.full(300, 0.001), 1000, 100, 24, runs=10)
        month = 1.001 ** 21
        np.testing.assert_allclose(values[-1], 1000 * month ** 24 + 100 * (month ** 24 - 1) / (month - 1))
        self.assertEqual(drops.max(), 0)

    def test_the_middle_run(self):
        daily = returns(5, 2500, size=0.01)
        values, _ = montecarlo.simulate(daily, 1.0, 0, 120)
        expected = np.exp(np.log1p(daily).mean() * 2520)
        self.assertAlmostEqual(np.median(values[-1]) / expected, 1, delta=0.03)    # with 10,000 runs, luck moves it by about 0.6%

    def test_drops_match_the_daily_paths(self):
        daily, runs, months = returns(6, 60, 0, 0.02), 200, 6
        values, drops = montecarlo.simulate(daily, 1.0, 0, months, runs)
        dice, around = np.random.default_rng(montecarlo.SEED), np.concatenate([daily, daily[:20]])
        picks = np.array([dice.integers(60, size=runs) for _ in range(months)])
        for run in range(runs):
            path = np.cumprod([1, *(1 + np.concatenate([around[p:p + 21] for p in picks[:, run]]))])
            self.assertAlmostEqual(values[-1, run], path[-1])
            self.assertAlmostEqual(drops[run], (1 - path / np.maximum.accumulate(path)).max())


class Indicators(unittest.TestCase):
    # The example of StockCharts' ChartSchool page about the RSI
    PRICES = [44.3389, 44.0902, 44.1497, 43.6124, 44.3278, 44.8264, 45.0955, 45.4245, 45.8433, 46.0826, 45.8931, 46.0328, 45.6140, 46.2820,
              46.2820, 46.0028, 46.0328, 46.4116, 46.2222, 45.6439, 46.2122]

    def test_rsi_matches_a_published_example(self):
        self.assertEqual(technical.rsi(pd.Series(self.PRICES)).round(2).tolist()[14:], [70.53, 66.32, 66.55, 69.41, 66.36, 57.97, 62.93])

    def test_alerts_use_the_same_rsi(self):
        closes = pd.Series(100 * np.cumprod(1 + returns(7, 300)))
        self.assertAlmostEqual(alerts.rsi(closes.tolist()), technical.rsi(closes).iloc[-1])

    def test_bollinger_and_macd(self):
        closes = pd.Series(range(1, 101), dtype=float)
        upper, lower = technical.bollinger(closes)
        self.assertAlmostEqual(upper.iloc[-1], 90.5 + 2 * np.std(range(81, 101)))
        self.assertAlmostEqual((upper.iloc[-1] + lower.iloc[-1]) / 2, 90.5)
        slow = fast = 1.0
        for x in closes[1:]:
            fast, slow = fast + (x - fast) * 2 / 13, slow + (x - slow) * 2 / 27
        self.assertAlmostEqual(technical.macd(closes)[0].iloc[-1], fast - slow)

    def test_backtest_trades_at_the_next_open(self):
        closes = [10.0] * 30 + [12.0] * 10 + [8.0] * 10
        opens = [c + 0.5 for c in closes]
        days = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(50)]
        found = backtest.backtest(days, opens, closes, 1, 5)
        self.assertEqual([(t["buy_price"], t["sell_price"]) for t in found["trades"]], [(12.5, 8.5)])
        self.assertAlmostEqual(found["strategy"]["final"], 10_000 * 8.5 / 12.5)


class Valuation(unittest.TestCase):
    @staticmethod
    def company():
        def year(end, revenue):
            return {"period_end": end, "revenue": revenue, "operating_income": 0.2 * revenue, "pretax_income": 0.2 * revenue, "net_income": 0.16 * revenue,
                    "interest_expense": None, "cash": 50, "cash_and_investments": None, "total_debt": 100, "capex": -0.05 * revenue, "da": 0.04 * revenue}
        return {"years": [year("2023-12-31", 810), year("2024-12-31", 900), year("2025-12-31", 1000)], "price": 100, "shares": 10, "beta": 1,
                "sheet": {"day": "2025-12-31", "cash": 50, "cash_and_investments": None, "total_debt": 100, "minority": None, "preferred": None}}

    def test_dcf_by_hand(self):
        data = self.company()
        a = dcf.assumptions(data, 0.04)
        self.assertAlmostEqual(a["discount"], (1000 * 0.09 + 100 * 0.05 * 0.8) / 1100)
        self.assertEqual(a["growth"]["base"], [0.11, 0.095, 0.08, 0.065, 0.05])
        revenue, total, rate = 1000, 0, a["discount"]
        for n, growth in enumerate(a["growth"]["base"], 1):
            before, revenue = revenue, revenue * (1 + growth)
            capex = 0.05 - 0.006 * n / 5
            total += (revenue * (0.2 * 0.8 + 0.04 - capex) - 0.02 * (revenue - before)) / (1 + rate) ** n
        following = revenue * 1.025
        total += (following * (0.2 * 0.8 + 0.04 - 0.044) - 0.02 * (following - revenue)) / (rate - 0.025) / (1 + rate) ** 5
        with patch.object(dcf, "today", lambda: "2025-12-31"):
            self.assertAlmostEqual(dcf.value(data, a, "base")["value"], (total - 100 + 50) / 10)

    def test_dividends_that_grow_at_one_rate(self):
        # Gordon's formula. Growing by the same rate forever, a dividend of 2 over the next year is worth 2 / (8% − 3%)
        self.assertAlmostEqual(valuation.dividend_value(2, 0.03, 0.03, 0.08)[0], 2 / 0.05)

    def test_a_return_that_is_only_enough_is_worth_book_value(self):
        self.assertAlmostEqual(valuation.residual_value(20, 0.09, 0.04, 10, 0.09)[0], 20)

    def test_residual_income_by_hand(self):
        # Returns 15% and then 12% against 9%, on a book value of 100 and then 105
        self.assertAlmostEqual(valuation.residual_value(100, 0.15, 0.05, 2, 0.09)[0], 100 + 6 / 1.09 + 0.03 * 105 / 1.09 ** 2)


class Taxes(unittest.TestCase):
    def test_canada_by_hand(self):
        federal = 58523 * 0.14 + (100000 - 58523) * 0.205 - 16452 * 0.14
        ontario = 53891 * 0.0505 + (100000 - 53891) * 0.0915 - 12989 * 0.0505
        self.assertAlmostEqual(income_tax(100000, "ON"), federal + ontario + (ontario - 5818) * 0.2)

    def test_united_states_by_hand(self):
        us, person = COUNTRIES["US"], {"income": 100000, "choice": "single", "state": 0}
        self.assertAlmostEqual(us.tax(person, 0, 0), 1240 + 4560 + (83900 - 50400) * 0.22)
        self.assertAlmostEqual(us.year(person, [{"short": 0, "long": 10000}], 0, {})[0], 1500)
        saved, _, _, left = us.year(person, [{"short": -5000, "long": 0}], 0, {})
        self.assertAlmostEqual(saved, -3000 * 0.22)
        self.assertEqual(left["short"], 2000)

    def test_united_kingdom_by_hand(self):
        # Of the 10,000 above the free amount, 270 still fit in the basic rate band
        self.assertAlmostEqual(COUNTRIES["GB"].year({"income": 50000}, [{"gain": 13000}], 0, {})[0], 270 * 0.18 + 9730 * 0.24)

    def test_buying_back_soon(self):
        trades = [("2026-01-05", "A", "buy", 100, 10), ("2026-03-15", "A", "sell", 100, 8), ("2026-03-25", "A", "buy", 100, 9), ("2026-06-25", "A", "sell", 100, 12)]
        us, canada = tax_lots.first_in_first_out(trades, SAME_MONEY, wash_sales=True), tax_lots.average_cost(trades, SAME_MONEY)
        for found in (us, canada):
            self.assertEqual([(s["gain"], s["denied"]) for s in found], [(0, 200), (100, 0)])
        self.assertEqual([s["gain"] for s in tax_lots.uk_matching(trades, SAME_MONEY)], [-100, 200])

    def test_the_rest_of_one_purchase_replaces_nothing(self):
        # Revenue Ruling 56-602: with no other purchase, the loss counts
        once = [("2026-01-05", "A", "buy", 100, 10), ("2026-01-15", "A", "sell", 50, 8)]
        found = tax_lots.first_in_first_out(once, SAME_MONEY, wash_sales=True)[0]
        self.assertEqual((found["gain"], found["denied"]), (-100, 0))
        # Another purchase does replace them, for as many shares as it had
        again = [once[0], ("2026-01-10", "A", "buy", 20, 9), once[1]]
        found = tax_lots.first_in_first_out(again, SAME_MONEY, wash_sales=True)[0]
        self.assertEqual((found["gain"], found["denied"]), (-60, 40))

    def test_no_gain_is_lost_or_counted_twice(self):
        """Once everything is sold, all rules must add up to the money that came out minus the money that went in."""
        for seed in range(300):
            dice, held, day, trades = random.Random(seed), 0, date(2025, 1, 1), []
            for _ in range(dice.randint(2, 12)):
                day += timedelta(days=dice.randint(0, 25))
                selling = held and dice.random() < 0.5
                qty = dice.randint(1, held if selling else 50)
                held += -qty if selling else qty
                trades.append((day.isoformat(), "A", "sell" if selling else "buy", qty, dice.uniform(5, 20)))
            if held:
                trades.append(((day + timedelta(days=90)).isoformat(), "A", "sell", held, 10))
            total = sum(qty * price * (1 if side == "sell" else -1) for _, _, side, qty, price in trades)
            for name, found in (("first in, first out", tax_lots.first_in_first_out(trades, SAME_MONEY)), ("US", tax_lots.first_in_first_out(trades, SAME_MONEY, wash_sales=True)),
                                ("Canada", tax_lots.average_cost(trades, SAME_MONEY)), ("UK", tax_lots.uk_matching(trades, SAME_MONEY))):
                self.assertAlmostEqual(sum(s["gain"] for s in found), total, places=4, msg=f"{name}, seed {seed}")


if __name__ == "__main__":
    unittest.main()
