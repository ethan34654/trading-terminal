"""Checks of the economy dashboard's reading and arithmetic on made-up answers. Run with: python -m unittest test_economy"""
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

import dcf
import economy
import economy_company


def months(first, values, step=1):
    year, month = map(int, first.split("-"))
    return [[f"{year + (month - 1 + i * step) // 12}-{(month - 1 + i * step) % 12 + 1:02d}-01", v] for i, v in enumerate(values)]


class Reading(unittest.TestCase):
    def test_fed(self):
        text = '"Series Description","A","B"\n"Unit:","Percent","Percent"\n"Time Period","X","Y"\n2026-01-02,4.1,\n2026-01-05,ND,5\n'
        self.assertEqual(economy.read_fed(text), {"X": [["2026-01-02", 4.1]], "Y": [["2026-01-05", 5.0]]})

    def test_fred_skips_missing_days(self):
        self.assertEqual(economy.read_fred("observation_date,UNRATE\n2025-09-01,4.4\n2025-10-01,.\n2025-11-01,\n2025-12-01,4.5\n"),
                         {"UNRATE": [["2025-09-01", 4.4], ["2025-12-01", 4.5]]})

    def test_bank_of_canada(self):
        found = {"observations": [{"d": "2026-01-02", "A": {"v": "2.25"}}, {"d": "2026-01-05", "A": {"v": "2.5"}, "B": {"v": "3"}}]}
        self.assertEqual(economy.read_boc(found), {"A": [["2026-01-02", 2.25], ["2026-01-05", 2.5]], "B": [["2026-01-05", 3.0]]})

    def test_statistics_canada_leaves_out_failed_series(self):
        found = [{"status": "SUCCESS", "object": {"vectorId": economy.STATCAN["cpi"], "vectorDataPoint": [{"refPer": "2026-01-01", "value": 160.1}, {"refPer": "2026-02-01", "value": None}]}},
                 {"status": "FAILED", "object": "Vector is invalid"}]
        self.assertEqual(economy.read_statcan(found), {"cpi": [["2026-01-01", 160.1]]})

    def test_calendar_keeps_a_zero(self):
        columns = [{"label": x} for x in ("Event", "Country Code", "Event Time", "For", "Actual", "Market Expectation", "Prior to This", "Revised from")]
        answer = {"columns": columns, "rows": [["Retail Sales MM", "US", "2026-12-16T13:30:00.000Z", "Nov", "0", None, "0.2", None], ["NOPA-Soy Crush*", "US", "2026-12-15T17:00:00.000Z", "Nov", "1", None, "1", None]]}
        found = economy.read_events(answer, "US")
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0]["actual"], found[0]["expected"], found[0]["previous"]), (0.0, None, 0.2))


class Figures(unittest.TestCase):
    def test_yearly_change_leaves_a_gap_where_a_month_is_missing(self):
        rows = months("2025-01", [100 + i for i in range(24)])
        del rows[9]    # October 2025
        found = dict(map(tuple, economy.yearly(rows)))
        self.assertAlmostEqual(found["2026-01-01"], 12)
        self.assertNotIn("2026-10-01", found)
        self.assertEqual(len(found), 11)

    def test_quarter_at_a_yearly_rate(self):
        (day, value), = economy.annualized(months("2026-01", [100, 101], 3))
        self.assertEqual(day, "2026-04-01")
        self.assertAlmostEqual(value, (1.01 ** 4 - 1) * 100)

    def test_new_jobs_need_the_month_before(self):
        rows = months("2026-01", [10, 12, 11, 15])
        del rows[1]
        self.assertEqual(economy.monthly_change(rows), [["2026-04-01", 4]])

    def test_weekly_keeps_the_last_day(self):
        rows = [["2026-12-28", 1], ["2026-12-31", 2], ["2027-01-01", 3], ["2027-01-04", 4]]    # one week that spans two years
        self.assertEqual(economy.weekly(rows), [["2027-01-01", 3], ["2027-01-04", 4]])

    def test_curve_leaves_out_a_stopped_maturity(self):
        days = [d.date().isoformat() for d in pd.bdate_range("2025-11-03", "2026-12-21")]
        found = economy.curve({"A": [[d, 4.0] for d in days], "B": [[d, 5.0] for d in days[:-60]]}, {2: "A", 10: "B"})
        self.assertEqual(found["now"], {"day": "2026-12-21", "points": [[2, 4.0]]})
        self.assertEqual(found["year_ago"]["points"], [[2, 4.0], [10, 5.0]])

    def test_a_missing_source_only_loses_its_own_figures(self):
        series, curves = economy.figures({"statcan": {"cpi": months("2024-01", [100 + i for i in range(30)])}})
        self.assertEqual(list(series), ["ca_cpi"])
        self.assertEqual(curves, {"us": None, "ca": None})

    def test_next_decisions_are_added_once(self):
        found = economy.add_decisions([], date(2027, 1, 28))
        self.assertEqual([(e["country"], e["time"]) for e in found], [("CA", "2027-03-03T14:45:00+00:00"), ("US", "2027-03-17T18:00:00+00:00")])
        self.assertEqual(len(economy.add_decisions(found, date(2027, 1, 28))), 2)
        self.assertEqual(economy.add_decisions([], date(2028, 1, 1)), [])


class Downloads(unittest.TestCase):
    def test_a_failure_keeps_the_older_value_and_waits(self):
        with tempfile.TemporaryDirectory() as folder:
            page = economy.Economy(lambda: sqlite3.connect(Path(folder) / "t.db", isolation_level=None), str.upper)
            good, bad = mock.Mock(return_value={"X": [["2026-01-01", 1.0]]}), mock.Mock(side_effect=OSError("offline"))
            with mock.patch.object(economy.time, "time", return_value=1000):
                self.assertEqual(page.refresh({"a": good}, 60)[1], [])
            with mock.patch.object(economy.time, "time", return_value=5000), self.assertLogs("uvicorn.error", "WARNING"):
                found, failed = page.refresh({"a": bad}, 60)
                page.refresh({"a": bad}, 60)
            self.assertEqual((found["a"], failed, bad.call_count), ((1000, good.return_value), ["a"], 1))


class Company(unittest.TestCase):
    def moves(self):
        random = np.random.default_rng(3)
        table = pd.DataFrame({name: random.normal(0, 0.1 if name == "rates" else 2, 260) for name in economy_company.PRICES}, index=pd.date_range("2021-01-04", periods=260, freq="W"))
        table["stock"] = table["market"] + 8 * table["rates"] - 0.5 * table["oil"] + random.normal(0, 0.5, 260)
        return table

    def test_finds_the_links_that_were_put_in(self):
        found = economy_company.reaction(self.moves(), {"market": 0, "rates": 1, "oil": 0, "cad": 0})
        self.assertLess(found["low"], 8.33)
        self.assertGreater(found["high"], 8.33)    # e^0.08 - 1
        clear = {p["driver"]: p["clear"] for p in found["parts"]}
        self.assertTrue(clear["market"] and clear["rates"] and clear["oil"])

    def test_two_changes_add_up(self):
        one, two, both = (economy_company.reaction(self.moves(), {"market": 0, "rates": r, "oil": o, "cad": 0})["effect"] for r, o in ((1, 0), (0, 20), (1, 20)))
        self.assertAlmostEqual((1 + one / 100) * (1 + two / 100), 1 + both / 100, 9)

    def test_higher_rates_lower_the_dcf_value(self):
        year = {"revenue": 1000, "operating_income": 200, "pretax_income": 190, "net_income": 150, "interest_expense": 10, "cash": 50, "cash_and_investments": 80,
                "total_debt": 300, "shares": 100, "capex": -40, "da": 40}
        data = {"price": 20, "beta": 1, "years": [{**year, "revenue": r, "period_end": f"{y}-12-31"} for y, r in ((2023, 900), (2024, 950), (2025, 1000))]}
        up, down = economy_company.value_change(data, 0.045, 1), economy_company.value_change(data, 0.045, -1)
        self.assertLess(up["change"], 0)
        self.assertGreater(down["change"], 0)
        self.assertAlmostEqual(up["of_profit"], 3 / 200)
        self.assertAlmostEqual(up["values"][0], dcf.value(data, dcf.assumptions(data, 0.045), "base")["value"])


if __name__ == "__main__":
    unittest.main()
