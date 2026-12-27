"""Checks of the company number chart and debt health on made-up numbers. Run with: python -m unittest tests.test_company_numbers"""
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from fastapi import HTTPException

from backend.research import company_numbers
from backend.research.company_research import debt, long, sec
from backend.trade import stock_risk

Y25, Y24, Y23 = date(2025, 9, 30), date(2024, 9, 30), date(2023, 9, 30)
BOOKS = {"current_assets": 60, "current_liabilities": 40, "retained": 50, "equity": 80, "assets": 200, "liabilities": 120,
         "sales": 300, "operating": 30, "interest": 5, "pretax": 25}


class LongHistory(unittest.TestCase):
    def test_older_years_are_added_where_both_agree(self):
        yahoo = {Y25: {"sales": 120, "interest": 10}, Y24: {"sales": 110, "interest": 9}}
        reports = {"2025-09-27": {"sales": 120, "interest": 8}, "2024-09-28": {"sales": 110.5, "interest": 7}, "2023-09-30": {"sales": 100, "interest": 6}}
        found = long.merge(yahoo, reports)
        self.assertEqual(sorted(found), [Y23, Y24, Y25])        # a year that ended three days earlier is the same year
        self.assertEqual(found[Y23], {"sales": 100})            # the two mean different things by interest, so it has no older years
        self.assertEqual(found[Y24]["sales"], 110)              # Yahoo's own number stays

    def test_one_differing_year_of_four_is_allowed(self):
        self.assertTrue(long.agrees([(1, 1), (2, 2), (3, 3), (4, 3)]))
        self.assertFalse(long.agrees([(1, 1), (4, 3)]))
        self.assertFalse(long.agrees([]))

    def test_totals_that_follow_from_others(self):
        line = long.filled({"assets": 100, "equity": 30, "all_equity": 40, "sales": 50, "cost": 20, "operating_cash": 9, "capex": -4})
        self.assertEqual((line["liabilities"], line["gross"], line["free_cash"]), (60, 30, 5))

    def test_shares_from_before_a_split_are_left_out(self):
        found = long.without_splits({Y25: {"shares": 1000, "eps": 1}, Y24: {"shares": 100, "eps": 8, "sales": 5}, Y23: {"shares": 101, "eps": 7}})
        self.assertEqual([found[y]["eps"] for y in (Y25, Y24, Y23)], [1, None, None])
        self.assertEqual(found[Y24]["sales"], 5)

    def test_reports_as_lines(self):
        row = lambda end, value, start=None: {"end": end, "val": value, "filed": "2026-01-01", "form": "10-K", **({"start": start} if start else {})}
        facts = {"Revenues": {"units": {"USD": [row("2025-12-31", 10, "2025-01-01")]}}, "Assets": {"units": {"USD": [row("2025-12-31", 7), row("2025-06-30", 6)]}},
                 "PaymentsOfDividends": {"units": {"USD": [row("2025-12-31", 2, "2025-01-01")]}}}
        self.assertEqual(sec.all_lines(facts)["years"], {"2025-12-31": {"sales": 10, "dividends": -2, "assets": 7}})


class Score(unittest.TestCase):
    def test_by_hand(self):
        # 6.56 × 0.1 + 3.26 × 0.25 + 6.72 × 0.15 + 1.05 × 2/3
        self.assertAlmostEqual(debt.score(BOOKS, debt.before_interest(BOOKS)), 0.656 + 0.815 + 1.008 + 0.7)
        # 1.2 × 0.1 + 1.4 × 0.25 + 3.3 × 0.15 + 0.6 × 240/120 + 300/200
        self.assertAlmostEqual(debt.first_score(BOOKS, 30, 240), 0.12 + 0.35 + 0.495 + 1.2 + 1.5)

    def test_a_missing_figure_gives_no_score(self):
        self.assertIsNone(debt.score({**BOOKS, "retained": None}, 30))
        self.assertIsNone(debt.score(BOOKS, None))
        self.assertIsNone(debt.first_score(BOOKS, 30, None))

    def test_zones(self):
        self.assertEqual([debt.zone(v) for v in (2.7, 2.6, 1.1, 1.0, None)], ["safe", "between", "between", "distress", None])

    def test_quarters_use_four_quarters_of_profit(self):
        ends = [date(2024, 12, 31), date(2025, 3, 31), date(2025, 6, 30), date(2025, 9, 30)]
        quarters = {e: {**BOOKS, "pretax": 5, "interest": 2.5} for e in ends}
        found = debt.scores(quarters, True)
        self.assertAlmostEqual(found[ends[3]], debt.score(BOOKS, 30))
        self.assertIsNone(found[ends[2]])
        del quarters[ends[1]]
        self.assertIsNone(debt.last_year(quarters, ends[3]))

    def test_cover_is_the_one_of_risk_and_beta(self):
        last = {"operating_income": 30, "interest_expense": 5, "total_debt": 50}
        self.assertEqual(debt.cover(BOOKS), stock_risk.debt_beta(last, 10_000)["times"])
        self.assertEqual(debt.cover({"operating": -10, "interest": -5}), -2)
        self.assertIsNone(debt.cover({"operating": 10, "interest": None}))


class Unsuitable(unittest.TestCase):
    def kinds(self, sector, industry, lends=False):
        data = {"industry": industry, "lends": lends, "years": [{"operating_income": 1}]}
        with patch.object(debt.dcf, "reported", return_value=data):
            return [bool(why) for why in debt.kinds("X", {"sector": sector, "industry": industry})]

    def test_who_gets_no_cover_and_no_score(self):
        self.assertEqual(self.kinds("Technology", "Semiconductors"), [False, False])
        self.assertEqual(self.kinds("Financial Services", "Banks - Diversified"), [True, True])
        self.assertEqual(self.kinds("Financial Services", "Credit Services"), [False, True])
        self.assertEqual(self.kinds("Consumer Cyclical", "Auto Manufacturers", True), [True, True])
        self.assertEqual(self.kinds("Real Estate", "REIT - Retail"), [False, True])

    def test_no_guess_without_its_industry(self):
        with patch.object(debt, "open_company", return_value=("X", {})), patch.object(debt.time, "sleep"), self.assertRaises(HTTPException) as e:
            debt.open_patiently("X")
        self.assertEqual(e.exception.status_code, 502)


class Chart(unittest.TestCase):
    def test_every_number_is_in_the_menu(self):
        keys = {m["key"] for g in company_numbers.catalogue() for m in g["measures"]}
        books = {**BOOKS, "gross": 90, "profit": 20, "free_cash": 9, "short_debt": 5, "long_debt": 20}
        found = company_numbers.by_period({Y24: books, Y25: {**books, "sales": 330}}, "years", None, None, False)
        self.assertEqual(set(found["values"]) - keys, set())
        self.assertAlmostEqual(found["growth"]["sales"][1], 0.1)
        self.assertEqual(found["values"]["Interest cover"], [6, 6])
        hidden = company_numbers.by_period({Y25: books}, "years", "a bank", "a bank", True)["values"]
        self.assertFalse({"Interest cover", "Debt to equity", company_numbers.SCORE, "Free cash flow margin"} & set(hidden))

    def test_exchange_rates(self):
        days = [(date(2025, 1, 1) + timedelta(days=i)).isoformat() for i in range(300)]
        with patch.object(company_numbers.currencies, "per_dollar", return_value=(days, [1.0] * 150 + [2.0] * 150)):
            found = company_numbers.to_dollars("CAD", ["2025-09-30"], 200)
        self.assertEqual(found["at"], [2.0])
        self.assertTrue(1 < found["over"][0] < 2)
        self.assertIsNone(company_numbers.to_dollars("USD", ["2025-09-30"], 365))


if __name__ == "__main__":
    unittest.main()
