"""Checks of the economy dashboard's reading and arithmetic on made-up answers. Run with: python -m unittest tests.test_economy"""
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import pandas as pd
import requests

from backend.commodities import commodities
from backend.currencies import currency_market
from backend.economy import economy
from backend.economy import economy_countries as others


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

    def test_a_missing_source_only_loses_its_own_figures(self):
        series = economy.figures({"statcan": {"cpi": months("2024-01", [100 + i for i in range(30)])}})
        self.assertEqual(list(series), ["ca_cpi"])

    def test_a_price_comes_with_the_points_of_its_past_year(self):
        closes = {d.date().isoformat(): 1.0 for d in pd.bdate_range("2025-01-01", "2026-12-21")}
        points = economy.price_row("CAD=X", "USD/CAD", "", closes)["points"]
        self.assertEqual((points[0][0], points[-1][0]), ("2025-12-26", "2026-12-21"))

    def test_every_price_in_the_overview_can_be_opened_in_its_own_tab(self):
        for name in (name for name, _ in economy.CURRENCIES.values() if "/" in name):
            self.assertLessEqual(set(name.split("/")), set(currency_market.NAMES))
        self.assertLessEqual({symbol.removesuffix("=F") for symbol in economy.COMMODITIES}, set(commodities.ORDER))

    def test_next_decisions_are_added_once(self):
        found = economy.add_decisions([], date(2027, 1, 28))
        self.assertEqual([(e["country"], e["time"]) for e in found], [("CA", "2027-03-03T14:45:00+00:00"), ("US", "2027-03-17T18:00:00+00:00")])
        self.assertEqual(len(economy.add_decisions(found, date(2027, 1, 28))), 2)
        self.assertEqual(economy.add_decisions([], date(2028, 1, 1)), [])


class Countries(unittest.TestCase):
    def ask(self, dropped=()):
        """Answers like FRED: nothing at all when it lacks one of the series, and at most 12 at a time."""
        self.asked = []

        def ask(url, **options):
            names = url.split("id=")[1].split("&")[0].split(",")
            self.asked.append(names)
            self.assertLessEqual(len(names), 12)
            if set(names) & set(dropped):
                raise requests.HTTPError(response=mock.Mock(status_code=404))
            return mock.Mock(text=f"observation_date,{','.join(names)}\n2010-01-01{',9' * len(names)}\n2026-01-01{',1.5' * len(names)}\n")
        return ask

    def fetch(self, code, dropped=()):
        return others.fetch_fred(code, self.ask(dropped), economy.read_fred, economy.FRED_URL, date(2015, 1, 1))

    def test_fred_reads_several_series_from_one_table(self):
        self.assertEqual(economy.read_fred("observation_date,A,B\n2026-01-01,1,\n2026-02-01,.,2\n"), {"A": [["2026-01-01", 1.0]], "B": [["2026-02-01", 2.0]]})

    def test_series_are_asked_for_together_when_they_come_out_equally_often(self):
        found = self.fetch("de")
        self.assertEqual(sorted(map(len, self.asked)), [3, 3])
        self.assertEqual(found, {figure: [["2026-01-01", 1.5]] for figure in (*others.ALL, "price_level")})

    def test_a_dropped_series_only_loses_itself(self):
        self.assertEqual(set(self.fetch("de", ["LRHUTTTTDEM156S"])), {*others.ALL, "price_level"} - {"unemployment"})

    def test_bis(self):
        text = "FREQ,REF_AREA,TIME_PERIOD,OBS_VALUE\nM,GB,2026-10,3.6\nM,GB,2026-11,3.5\nD,XM,2026-11-02,2.25\nD,XM,2026-11-01,NaN\nM,CN,2026-11,\n"
        self.assertEqual(others.read_bis(text, economy.rows_of), {"GB": [["2026-10-01", 3.6], ["2026-11-01", 3.5]], "XM": [["2026-11-02", 2.25]]})

    def test_euro_countries_share_a_rate_and_not_their_inflation(self):
        found = others.figures("fr", {"XM": [["2026-11-02", 2.25]]}, {"FR": [["2026-11-01", 1.1]], "XM": [["2026-11-01", 9]]}, {}, economy.yearly, economy.annualized)
        self.assertEqual({k: v["points"][0][1] for k, v in found.items()}, {"fr_policy": 2.25, "fr_cpi": 1.1})

    def test_fred_stands_in_when_the_bis_does_not_answer(self):
        fred = {"overnight": [["2026-11-01", 3.9]], "year_inflation": [["2025-01-01", 3.4]]}
        found = others.figures("gb", {}, {}, fred, economy.yearly, economy.annualized)
        self.assertEqual([(v["points"], v["every"]) for v in found.values()], [([["2026-11-01", 3.9]], "month"), ([["2025-10-01", 3.4]], "year")])
        found = others.figures("gb", {"GB": [["2026-12-18", 4.0]]}, {"GB": [["2026-11-01", 3.6]]}, fred, economy.yearly, economy.annualized)
        self.assertEqual([(v["points"], v["every"]) for v in found.values()], [([["2026-12-18", 4.0]], "day"), ([["2026-11-01", 3.6]], "month")])

    def test_eurostat(self):
        found = {"value": {"0": 6.1, "2": 6}, "dimension": {"time": {"category": {"index": {"2026-09": 0, "2026-10": 1, "2026-11": 2}}}}}
        self.assertEqual(others.read_eurostat(found, economy.rows_of), [["2026-09-01", 6.1], ["2026-11-01", 6.0]])
        found = {"value": {"0": 5}, "dimension": {"time": {"category": {"index": {"2026-Q3": 0}}}}}
        self.assertEqual(others.read_eurostat(found, economy.rows_of), [["2026-07-01", 5.0]])

    def test_the_european_union(self):
        self.assertEqual(self.fetch("eu").keys(), {"price_level", "core_level", "gdp_level"})
        fred = {"price_level": months("2025-01", [100] * 12 + [103]), "gdp_level": months("2025-01", [100, 100, 100, 100, 102], 3), "unemployment": [["2026-11-01", 6]]}
        found = others.figures("eu", {"XM": [["2026-12-23", 2.75]]}, {}, fred, economy.yearly, economy.annualized)
        self.assertEqual({k: v["points"][-1][1] for k, v in found.items()},
                         {"eu_policy": 2.75, "eu_cpi": 3.0, "eu_unemployment": 6, "eu_gdp_year": 2.0, "eu_gdp": round((1.02 ** 4 - 1) * 100, 4)})
        self.assertEqual({k: v.get("area") for k, v in found.items() if v.get("area")}, {"eu_policy": "euro area"})

    def test_growth_is_worked_out(self):
        fred = {"gdp": [["2026-04-01", 1.0]], "jobs": months("2025-01", [100, 100, 100, 100, 102], 3)}
        found = others.figures("gb", {}, {}, fred, economy.yearly, economy.annualized)
        self.assertEqual(found["gb_gdp"]["points"], [["2026-04-01", round((1.01 ** 4 - 1) * 100, 4)]])
        self.assertEqual(found["gb_jobs"]["points"], [["2026-01-01", 2.0]])

    def test_growth_of_a_whole_year_counts_people_too(self):
        fred = {"per_person": [["2024-01-01", 10], ["2025-01-01", 11]], "people": [["2024-01-01", 100], ["2025-01-01", 110]]}
        self.assertEqual(others.figures("cn", {}, {}, fred, economy.yearly, economy.annualized)["cn_gdp_year"], {"points": [["2025-10-01", 21.0]], "source": "World Bank, through FRED", "every": "year"})

    def test_every_figure_has_a_source_or_is_said_to_lack_one(self):
        for code, (_, _, has) in others.COUNTRIES.items():
            have = {"policy", "cpi", *has} | ({"gdp_year"} if code in others.YEARLY_ONLY else set())
            self.assertEqual(have | set(others.LACKING[code]), set(others.FIGURES))
            self.assertFalse(have & set(others.LACKING[code]))

    def test_only_the_countries_asked_for_are_downloaded(self):
        with tempfile.TemporaryDirectory() as folder:
            page = economy.Economy(lambda: sqlite3.connect(Path(folder) / "t.db", isolation_level=None))
            with mock.patch.object(page, "refresh", return_value=({}, ["country de"])) as refresh:
                self.assertEqual(page.countries()["series"], {})
                refresh.assert_not_called()
                self.assertEqual(page.countries("de,de")["failed"], ["FRED"])
                self.assertEqual(set(refresh.call_args.args[0]), {"ecb", "bis cpi", "country de"})
                page.countries("eu")
                self.assertEqual(set(refresh.call_args.args[0]), {"ecb", "eurostat", "country eu"})
                page.countries("jp")
                self.assertEqual(set(refresh.call_args.args[0]), {"bis policy", "bis cpi", "country jp"})
            with self.assertRaises(economy.HTTPException):
                page.countries("de,xx")


class Downloads(unittest.TestCase):
    def test_a_single_day_of_prices_is_asked_for_again(self):
        table = lambda n: pd.DataFrame({"Close": range(1, n + 1)}, index=pd.date_range("2026-01-05", periods=n), dtype=float)
        for answers, count in (([table(1), table(3)], 3), ([table(1), table(1)], None)):
            with mock.patch.object(economy.yf, "Ticker") as ticker:
                ticker.return_value.history.side_effect = answers
                if count:
                    self.assertEqual(len(economy.fetch_price("CC=F")), count)
                else:
                    self.assertRaises(ValueError, economy.fetch_price, "CC=F")

    def test_coal_is_a_monthly_average_among_the_commodities(self):
        daily = {f"2026-{m:02d}-{d:02d}": 100.0 + m for m in range(1, 13) for d in (1, 15)}
        coal = {day: value for day, value in months("2025-11", [100.0, 110.0, *[120.0] * 9, 125.0, 150.0])}
        for answer, names in ((mock.Mock(return_value={"PCOALAUUSDM": list(coal.items())}), ["Natural gas", "Coal", "Gold"]), (mock.Mock(side_effect=OSError("offline")), ["Natural gas", "Gold"])):
            with tempfile.TemporaryDirectory() as folder, mock.patch.object(economy, "fetch_price", return_value=daily) as yahoo, mock.patch.object(economy, "fetch_fred", answer):
                page = economy.Economy(lambda: sqlite3.connect(Path(folder) / "t.db"))
                if len(names) == 2:
                    with self.assertLogs("uvicorn.error", "WARNING"):
                        found = page.prices()
                else:
                    found = page.prices()
            rows = found["commodities"]
            self.assertEqual([r["name"] for r in rows][2:2 + len(names)], names)
            self.assertNotIn(mock.call("COAL"), yahoo.call_args_list)
            self.assertEqual(found["failed"], [] if len(names) == 3 else ["Coal"])
            if len(names) == 3:
                row = rows[3]
                self.assertEqual((row["monthly"], row["day"], row["week"], row["price"], row["date"]), (True, None, None, 150.0, "2026-11-01"))
                self.assertAlmostEqual(row["month"], 150 / 125 - 1)
                self.assertAlmostEqual(row["ytd"], 150 / 110 - 1)
                self.assertAlmostEqual(row["year"], 0.5)
                self.assertFalse(rows[0]["monthly"])

    def test_a_failure_keeps_the_older_value_and_waits(self):
        with tempfile.TemporaryDirectory() as folder:
            page = economy.Economy(lambda: sqlite3.connect(Path(folder) / "t.db", isolation_level=None))
            good, bad = mock.Mock(return_value={"X": [["2026-01-01", 1.0]]}), mock.Mock(side_effect=OSError("offline"))
            with mock.patch.object(economy.time, "time", return_value=1000):
                self.assertEqual(page.refresh({"a": good}, 60)[1], [])
            with mock.patch.object(economy.time, "time", return_value=5000), self.assertLogs("uvicorn.error", "WARNING"):
                found, failed = page.refresh({"a": bad}, 60)
                page.refresh({"a": bad}, 60)
            self.assertEqual((found["a"], failed, bad.call_count), ((1000, good.return_value), ["a"], 1))


if __name__ == "__main__":
    unittest.main()
