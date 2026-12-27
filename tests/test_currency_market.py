"""Checks of the currency market's arithmetic on made-up rates. Run with: python -m unittest tests.test_currency_market"""
import unittest
from datetime import date
from unittest.mock import patch

import numpy as np
import pandas as pd

from backend.currencies import currency_market as cm
from backend.research.fund_holdings import Holding, Listing, Piece

DAYS = pd.bdate_range("2025-01-01", periods=400)


def rates(seed, start=1.0, daily=0.005):
    return pd.Series(start * np.exp(np.random.default_rng(seed).normal(0, daily, len(DAYS)).cumsum()), DAYS)


class Rates(unittest.TestCase):
    def test_a_wrong_day_goes_and_a_real_jump_stays(self):
        days = pd.bdate_range("2026-03-02", periods=12)
        jump = pd.Series([1.0] * 5 + [1.2] * 7, days)
        self.assertEqual(len(cm.without_mistakes(jump)), 12)
        wrong = pd.Series([1.0] * 12, days)
        wrong.iloc[4], wrong.iloc[7], wrong.iloc[-1] = 0.8, 1.1, 1.1
        self.assertEqual([d for d in days if d not in cm.without_mistakes(wrong).index], [days[4], days[7]])

    def test_measured_in_another_currency(self):
        table = cm.dollar_values({"EUR": rates(1, 0.9), "JPY": rates(2, 150)})
        inside = cm.measured_in(table, "EUR")
        self.assertTrue(np.allclose(inside.EUR, 1))
        self.assertTrue(np.allclose(inside.USD * table.EUR, 1))
        self.assertTrue(np.allclose(np.log(cm.measured_in(table, cm.AVERAGE)).sum(axis=1), 0))

    def test_ranking_and_correlations(self):
        euro = rates(1)
        table = cm.dollar_values({"EUR": euro, "SEK": euro * 10, "JPY": rates(2, 150), "GBP": rates(3)})
        rows = {r["code"]: r for r in cm.ranking(table, "USD")}
        self.assertNotIn("USD", rows)
        self.assertAlmostEqual(rows["EUR"]["day"], euro.iloc[-2] / euro.iloc[-1] - 1)
        self.assertAlmostEqual(rows["EUR"]["volatility_year"], np.log(euro).diff().tail(260).std() * 260 ** 0.5)
        found = cm.correlations(table, "USD")
        self.assertEqual({found["closest"][0]["a"], found["closest"][0]["b"]}, {"EUR", "SEK"})
        self.assertEqual(abs(found["codes"].index("EUR") - found["codes"].index("SEK")), 1)

    def test_pair(self):
        found = cm.pair_facts(rates(4))
        self.assertTrue(found["low"] <= found["rate"] <= found["high"])
        self.assertEqual(len(found["points"]), 400)


class Forwards(unittest.TestCase):
    def test_delivery_is_the_third_wednesday(self):
        self.assertEqual([cm.delivery(2027, m).day for m in (3, 6, 9, 12)], [17, 16, 15, 15])

    def test_next_contracts(self):
        self.assertEqual([s for s, _ in cm.contracts("EUR", date(2026, 12, 24))][:4], ["6EH27.CME", "6EM27.CME", "6EU27.CME", "6EZ27.CME"])
        self.assertEqual(cm.contracts("JPY", date(2026, 12, 14))[0][0], "6JH27.CME")    # two days before the last one ends
        self.assertEqual(cm.contracts("JPY", date(2026, 12, 1))[0][0], "6JZ26.CME")

    def test_prices_are_all_from_one_finished_day(self):
        a, b, c = date(2027, 3, 17), date(2027, 6, 16), date(2027, 9, 15)
        first = {"2026-12-21": 1.0, "2026-12-22": 1.1, "2026-12-23": 1.2}
        self.assertEqual(cm.settled([(a, first), (b, {"2026-12-22": 1.11, "2026-12-23": 5}), (c, {"2026-12-23": 5})]), ("2026-12-22", [(a, 1.1), (b, 1.11)]))
        self.assertIsNone(cm.settled([(a, first), (b, {"2026-12-23": 5})]))

    def test_a_steady_pace_gives_the_same_yearly_rate_everywhere(self):
        today, pace = date(2026, 12, 24), 0.02 / 365
        found = [(day, 1.5 * np.exp(pace * (day - today).days)) for _, day in cm.contracts("EUR", today)]
        with patch.object(cm, "remember", lambda *a: (("2026-12-22", found), 0)):
            r = cm.forwards("EUR", "USD", 1.0, {}, today)
            back = cm.forwards("USD", "EUR", 1.0, {}, today)
        self.assertEqual(len(r["rows"]), 4)
        for row, other in zip(r["rows"], back["rows"]):
            self.assertAlmostEqual(row["yearly"], np.exp(0.02) - 1)
            self.assertAlmostEqual(row["rate"] * other["rate"], 1)

    def test_dates_past_the_last_contract_are_left_out(self):
        line = [(0, 0.0), (80, 0.8), (170, 1.7)]
        self.assertAlmostEqual(cm.along(line, 182), 1.82)
        self.assertIsNone(cm.along(line, 365))

    def test_an_estimate_follows_interest_rates_and_stops_at_three_months(self):
        rates = {"USD": {"now": 4.0, "day": "2026-11-01"}, "SEK": {"now": 2.0, "day": "2026-11-01"}}
        r = cm.forwards("USD", "SEK", 10.0, rates, date(2026, 12, 24))
        self.assertEqual([x["name"] for x in r["rows"]], ["1 month", "3 months"])
        self.assertAlmostEqual(r["rows"][1]["rate"], 10 * (1 + 0.02 * 91 / 365) / (1 + 0.04 * 91 / 365))
        self.assertEqual(r["estimated"], ["SEK"])
        self.assertEqual(cm.forwards("USD", "CNY", 7.0, rates, date(2026, 12, 24))["missing"], ["CNY"])


class Portfolio(unittest.TestCase):
    def spread(self, rows, name="World Fund", kind="USD"):
        found = {"F": Piece(1.0, Listing(tuple(rows), True, "Made up"), 1.0)}
        with patch.object(cm, "company", lambda s: {"longName": name, "currency": kind}), patch.object(cm.fund_holdings, "pieces", lambda s: found):
            return cm.spread_fund("F", kind)

    def test_a_fund_counts_by_what_its_holdings_are_priced_in(self):
        rows = [Holding("A", 0.5, "A"), Holding("B", 0.2, "B.T"), Holding("C", 0.1, currency="GBp"), Holding("D", 0.1, currency="CNH"), Holding("E", 0.05, "E", "fund"), Holding("Cash", 0.05, kind="cash")]
        found = self.spread(rows[:2] + rows[3:])
        self.assertEqual({k: round(v, 4) for k, v in found.items()}, {"USD": 0.55, "JPY": 0.2, "CNY": 0.1, cm.UNKNOWN: 0.15})
        self.assertEqual(self.spread([rows[2]])["GBP"], 0.1)

    def test_a_hedged_fund_counts_in_its_own_currency(self):
        self.assertEqual(self.spread([Holding("A", 1.0, "A")], "S&P 500 Index ETF (CAD-Hedged)", "CAD"), {"CAD": 1.0})
        self.assertNotEqual(self.spread([Holding("A", 1.0, "A")], "S&P 500 Unhedged", "CAD"), {"CAD": 1.0})

    def test_exposure(self):
        holding = lambda s, value, currency, gain=0: {"symbol": s, "value": value, "currency": currency, "rate_pnl": gain}
        account = {"currency": "USD", "total": 1000, "cash": 100, "holdings": [holding("A", 500, "USD"), holding("B", 300, "EUR", 12), holding("C", 100, "USD")]}
        worth = {"EUR": pd.Series(np.linspace(1.0, 1.25, 262), DAYS[:262])}
        r = cm.exposure(account, {"A": {"USD": 0.8, "EUR": 0.2}, "B": {"EUR": 1.0}, "C": None}, worth)
        rows = {x["code"]: x for x in r["rows"]}
        self.assertEqual((rows["USD"]["value"], rows["EUR"]["value"], rows[cm.UNKNOWN]["value"]), (500, 400, 100))
        self.assertEqual((r["foreign"], r["so_far"], r["unread"], r["rows"][-1]["code"]), (400, 12, ["C"], cm.UNKNOWN))
        self.assertAlmostEqual(r["gain"], 400 - 400 / (1 + rows["EUR"]["year"]))
        self.assertAlmostEqual(r["swing"], 400 * np.log(worth["EUR"]).diff().tail(260).std() * 260 ** 0.5)

    def test_an_empty_account(self):
        r = cm.exposure({"currency": "USD", "total": 100, "cash": 100, "holdings": []}, {}, {})
        self.assertEqual((r["foreign"], r["swing"], r["gain"], len(r["rows"])), (0, None, None, 1))


if __name__ == "__main__":
    unittest.main()
