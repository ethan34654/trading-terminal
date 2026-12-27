"""Checks of the commodity figures on made-up prices. Run with: python -m unittest tests.test_commodities"""
import math
import unittest
from unittest import mock

import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.commodities import commodities as com

NOW = pd.Timestamp(2026, 12, 23)


def days(values, end="2026-12-22"):
    return pd.Series(values, index=pd.bdate_range(end=end, periods=len(values)), dtype=float)


def months(values, end="2026-11-01"):
    return pd.Series(values, index=pd.date_range(end=end, periods=len(values), freq="MS"), dtype=float)


def noise(seed, count=700, size=0.01):
    return 100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, size, count)))


class Figures(unittest.TestCase):
    def test_moves_of_monthly_averages_compare_the_same_months(self):
        prices = months(range(100, 100 + 24))    # one more each month, up to 123 in November 2026
        found = com.moves(prices)
        self.assertAlmostEqual(found["month"], 123 / 122 - 1)
        self.assertAlmostEqual(found["year"], 123 / 111 - 1)
        self.assertAlmostEqual(found["ytd"], 123 / 112 - 1)    # against December
        self.assertIsNone(found["five"])

    def test_long_moves_are_per_year(self):
        prices = pd.Series([100.0, 200.0], index=pd.to_datetime(["2021-12-22", "2026-12-22"]))
        self.assertAlmostEqual(com.moves(prices)["five"], 2 ** (1 / 5) - 1)

    def test_a_gap_gives_no_move(self):
        prices = pd.Series([100.0, 200.0], index=pd.to_datetime(["2025-06-01", "2026-12-22"]))
        self.assertIsNone(com.moves(prices)["year"])

    def test_years_need_the_year_before(self):
        prices = pd.Series([50.0, 100.0, 80.0, 120.0], index=pd.to_datetime(["2023-12-29", "2024-12-31", "2026-06-01", "2026-12-22"]))
        self.assertEqual(com.by_year(prices, 2016), {2024: 1.0})    # nothing in 2025, so neither 2025 nor 2026 can be measured

    def test_an_unfinished_month_has_no_average(self):
        found = com.month_averages(days([10.0] * 30 + [20.0] * 40), NOW)
        self.assertEqual(found.index[-1], pd.Timestamp(2026, 11, 1))

    def test_volatility(self):
        prices = days([100 * math.exp(0.01 * (i % 2)) for i in range(400)])    # 1% up and down in turn
        self.assertAlmostEqual(com.swing(prices), 0.01 * 252 ** 0.5, places=3)
        self.assertIsNone(com.swing(prices.iloc[-50:]))

    def test_usual_month_ignores_direction_and_one_shock(self):
        values = [100.0]
        for i in range(48):
            values.append(values[-1] * (3 if i == 20 else 1.1 if i % 2 else 0.9))
        self.assertAlmostEqual(com.month_swing(months(values)), 0.1)

    def test_correlations(self):
        a = days(noise(1))
        found = com.correlations({"A": a, "B": a * 5, "C": 1 / a}, 252, 120)
        self.assertEqual(found["matrix"][0], [1.0, 1.0, -1.0])
        self.assertEqual(found["count"], 252)
        self.assertIsNone(com.correlations({"A": a.iloc[-20:], "B": a}, 252, 120))


class Overview(unittest.TestCase):
    def setUp(self):
        self.prices = {"CL": days(noise(1)), "GC": days(noise(2)), "COAL": months(noise(3, 60, 0.05)), "^GSPC": days(noise(4))}

    def test_coal_is_monthly_and_only_in_the_monthly_table(self):
        found = com.overview_of(self.prices, NOW)
        coal = next(r for r in found["rows"] if r["id"] == "COAL")
        self.assertTrue(coal["monthly"])
        self.assertIsNone(coal["swing"])
        self.assertIsNotNone(coal["month_swing"])
        self.assertFalse(coal["old"])    # November's average is the newest there can be
        self.assertNotIn("COAL", found["days"]["ids"])
        self.assertEqual(found["days"]["ids"], ["CL", "GC", "^GSPC"])
        self.assertIsNone(found["months"])    # too few months of the daily ones

    def test_one_that_ended_is_marked_and_does_not_empty_the_table(self):
        self.prices["GC"] = days(noise(2), end="2025-12-26")
        found = com.overview_of(self.prices, NOW)
        self.assertTrue(next(r for r in found["rows"] if r["id"] == "GC")["old"])
        self.assertEqual(found["days"]["ids"], ["CL", "^GSPC"])

    def test_the_latest_price_counts_for_the_price_and_not_for_volatility(self):
        before = com.overview_of(self.prices, NOW)
        last, noon = self.prices["CL"].index[-1], lambda days: (self.prices["CL"].index[-1] + pd.Timedelta(days=days, hours=17)).timestamp()
        close = float(self.prices["CL"].iloc[-1])
        found = com.overview_of(self.prices, NOW, {"CL": (close * 1.02, noon(1)), "GC": (1.0, noon(0))})
        row, old, gold, gold_before = (next(r for r in x["rows"] if r["id"] == i) for i, x in (("CL", found), ("CL", before), ("GC", found), ("GC", before)))
        self.assertAlmostEqual(row["price"], close * 1.02)
        self.assertEqual(row["date"], f"{last + pd.Timedelta(days=1):%Y-%m-%d}")
        self.assertEqual((row["swing"], found["days"]), (old["swing"], before["days"]))
        self.assertEqual(gold["price"], gold_before["price"])    # that day already has its close
        self.assertEqual(found["at"], noon(1))
        self.assertIsNone(before["at"])

    def test_an_impossible_latest_price_is_left_out(self):
        later = (self.prices["CL"].index[-1] + pd.Timedelta(days=1, hours=17)).timestamp()
        self.assertEqual(com.overview_of(self.prices, NOW, {"CL": (1e6, later)})["rows"][0]["price"], float(self.prices["CL"].iloc[-1]))

    def test_nothing_at_all_is_an_error(self):
        with mock.patch.object(com, "load_all", lambda: {}), self.assertRaises(HTTPException):
            com.commodities()

    def test_every_commodity_is_in_the_order_once(self):
        self.assertEqual(sorted(com.ORDER), sorted([*com.FUTURES, *com.MONTHLY]))


class Contracts(unittest.TestCase):
    def contract(self, month, price, old=None, traded=10, end="2026-12-22"):
        table = pd.DataFrame({"Close": days([old or price] * 30 + [price] * 10, end), "Volume": 0})
        table.iloc[-1, 1] = traded
        return pd.Timestamp(month), table

    def test_names_only_the_months_that_exist(self):
        names = [name for _, name in com.contracts_of("ZC", NOW)]
        self.assertEqual(names[:4], ["ZCZ26.CBT", "ZCH27.CBT", "ZCK27.CBT", "ZCN27.CBT"])

    def test_curve(self):
        found = com.curve_of([self.contract("2026-12-01", 90, end="2026-12-10"), self.contract("2027-02-01", 100, 80), self.contract("2027-05-01", 95, traded=0), self.contract("2028-02-01", 110)])
        self.assertEqual([r["month"] for r in found["rows"]], ["2027-02-01", "2028-02-01"])    # one ran out and one never traded
        self.assertEqual(found["rows"][0]["before"], 80)
        self.assertAlmostEqual(found["slope"]["change"], 0.1)

    def test_no_slope_without_the_same_season_a_year_later(self):
        self.assertIsNone(com.curve_of([self.contract("2027-01-01", 70), self.contract("2027-05-01", 60)])["slope"])
        self.assertIsNone(com.curve_of([]))


class Downloads(unittest.TestCase):
    def test_a_failure_waits_and_keeps_the_older_answer(self):
        kept, asked = com.Daily(), []

        def fail():
            asked.append(1)
            raise ValueError("no answer")
        with mock.patch.object(com, "today", lambda: NOW):
            self.assertEqual(kept.get("x", lambda: [1]), [1])
        with mock.patch.object(com, "today", lambda: NOW + pd.Timedelta(days=1)):
            self.assertEqual([kept.get("x", fail), kept.get("x", fail)], [[1], [1]])
        self.assertEqual(len(asked), 1)


if __name__ == "__main__":
    unittest.main()
