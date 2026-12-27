"""Checks of the time ranges of the line graphs, on made-up numbers: which ranges there are, and that the numbers next to a graph and the Excel report follow them.
Run with: python -m unittest tests.test_time_ranges"""
import json
import shutil
import subprocess
import unittest
from unittest.mock import patch

import pandas as pd

from backend.common import ranges
from backend.common.shared import FRONTEND
from backend.portfolio.cash import cash_days, cash_parts
from backend.portfolio.performance import compare, ranged, within
from backend.portfolio.reports import report
from backend.portfolio.reports.report_excel import economy_pages, portfolio_pages
from backend.portfolio.risk import drawdown
from backend.portfolio.risk import value_at_risk
from tests.test_report import full

DAYS = [f"{d:%Y-%m-%d}" for d in pd.bdate_range("2024-06-03", "2026-03-31")]
# 10 shares for 1000 out of 2000. The stock rises 1 a day and the index 2
PRICES = {"AAA": [(d, 100.0 + i) for i, d in enumerate(DAYS)]}
INDEX = [(d, 5000.0 + 2 * i) for i, d in enumerate(DAYS)]
CHANGES = [("2025-02-03", 500.0), ("2026-02-02", -300.0)]


def account():
    points = compare([(DAYS[1], "AAA", "buy", 10, 100.0)], PRICES, INDEX, 2000.0, changes=CHANGES)
    return {"points": points, "put_in": 2200.0, "most_put_in": 2500.0, "changes": 2, "missing": []}


class Ranges(unittest.TestCase):
    def test_a_range_starts_on_the_last_day_that_is_old_enough(self):
        self.assertEqual(DAYS[ranges.start_of(DAYS, "1mo")], "2026-02-27")    # a month before March 31 is a Saturday
        self.assertEqual(DAYS[ranges.start_of(DAYS, "ytd")], "2025-12-31")
        self.assertEqual(ranges.start_of(DAYS, "all"), 0)

    def test_only_ranges_that_the_days_can_fill(self):
        self.assertEqual(ranges.possible(DAYS), ["1w", "1mo", "3mo", "6mo", "ytd", "1y"])
        self.assertEqual(ranges.possible(DAYS[:2]), [])
        self.assertEqual(ranges.usable(DAYS, "5y"), "all")
        self.assertEqual(ranges.usable(DAYS, "nonsense"), "all")

    def test_in_words(self):
        self.assertEqual([ranges.past(p, " over the ") for p in ("1y", "ytd", "all")], [" over the past year", " this year", ""])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_the_page_has_the_same_ranges(self):
        lists = [DAYS, DAYS[:40], DAYS[::7], [f"{d:%Y-%m-%d}" for d in pd.date_range("2005-01-01", "2026-03-31", freq="QS")]]
        script = """const fs = require("fs"); global.document = {createElement: () => ({}), head: {append() {}}};
            const made = eval(fs.readFileSync("time_ranges.js", "utf8").replace("return {make,", "return {possible, make,") + ";timeRanges");
            console.log(JSON.stringify(JSON.parse(fs.readFileSync(0)).map(l => made.possible([l]).map(p => [p, made.startOf(l, made.since(l.at(-1), p))]))))"""
        found = subprocess.run(["node", "-e", script], input=json.dumps(lists), capture_output=True, text=True, check=True, cwd=FRONTEND / "common").stdout
        self.assertEqual(json.loads(found), [[[p, ranges.start_of(l, p)] for p in ranges.possible(l)] for l in lists])


class Account(unittest.TestCase):
    def test_both_lines_start_at_what_the_account_was_worth(self):
        all_days = account()["points"]
        points = within(all_days, "3mo")
        first = next(p for p in all_days if p["time"] == points[0]["time"])
        self.assertEqual((points[0]["account"], points[0]["sp500"], points[0]["growth"]), (first["account"], first["account"], 1))
        self.assertAlmostEqual(points[-1]["growth"], all_days[-1]["growth"] / first["growth"])
        self.assertEqual(points[-1]["account"], all_days[-1]["account"])

    def test_the_numbers_count_from_the_start_of_the_range(self):
        r = ranged(account(), "3mo")
        start = r["points"][0]["account"]
        self.assertEqual((r["range"], r["changes"]), ("3mo", 1))
        self.assertAlmostEqual(r["put_in"], start - 300)    # only the withdrawal is in these months
        self.assertAlmostEqual(r["most_put_in"], start)

    def test_all_days_stay_as_they_were(self):
        r = ranged(account(), "20y")
        self.assertEqual((r["range"], r["put_in"], r["most_put_in"], len(r["points"])), ("all", 2200.0, 2500.0, len(DAYS)))

    def test_falls_are_those_of_the_range(self):
        points = account()["points"]
        for p, growth in zip(points, [1.0, 2.0, 1.0] + [3.0 + i / 1000 for i in range(len(points))]):    # it halved in the first days only
            p["growth"] = growth
        with patch.object(drawdown, "fund_prices", return_value={}):
            whole, year = drawdown.of_account(points), drawdown.of_account(points, "1y")
        self.assertAlmostEqual(whole["worst"]["yours"], -0.5)
        self.assertEqual((year["worst"]["yours"], year["falls"], year["range"]), (0, [], "1y"))

    def test_the_moves_of_the_cash_add_up_on_every_day(self):
        trades = [("2026-01-05", "AAA", "buy", 10, 50.0), ("2026-02-05", "AAA", "sell", 4, 60.0), ("2026-02-05", "AAA", "buy", 1, 60.0)]
        shorts, dividends = [("2026-02-10", "short:BBB", "sell", 2, 30.0)], [{"date": "2026-02-05", "amount": 3.0}]
        changes = [{"date": "2026-03-02", "amount": -20.0}, {"date": "2026-03-02", "amount": 50.0}]
        parts = cash_parts(trades, {"shorts": shorts}, {"dividends": dividends}, changes)
        self.assertIn(("2026-02-05", "sold", 240.0), parts)
        self.assertIn(("2026-03-02", "withdrawn", -20.0), parts)
        for day, cash in cash_days(1000.0, [*trades, *shorts], dividends, changes):
            self.assertAlmostEqual(1000 + sum(amount for d, _, amount in parts if d <= day), cash)


class LossLimits(unittest.TestCase):
    def test_the_check_counts_only_the_range(self):
        days = pd.bdate_range("2021-01-04", periods=1200)
        daily = pd.Series([0.01 if i % 2 else -0.01 for i in range(1200)], index=days)
        daily.iloc[800] = -0.2    # passed long before the last year
        whole, year = value_at_risk.check(daily, 0.95), value_at_risk.check(daily, 0.95, "1y")
        self.assertEqual([r["passed"] for r in whole["rows"]][0] - [r["passed"] for r in year["rows"]][0], 1)
        self.assertEqual(len(year["times"]), year["days"])
        self.assertEqual(whole["limits"]["past"][-year["days"]:], year["limits"]["past"])


class Report(unittest.TestCase):
    def test_it_asks_for_the_picked_ranges(self):
        asked = []

        def ask(path, body=None, **options):
            asked.append((path, options))
            if path == "/api/portfolio":
                return {"holdings": [], "trades": [[1]], "total": 100.0}
            return {}
        report.collect(ask, {"benchmarks": {"period": "1y"}, "falls": {"period": "6mo"}, "rolling": {"period": "ytd"}, "days": {"period": "1mo"}, "hours": {"period": "6mo"}, "ranges": {"vix": "1mo", "jobs": "2y"}})
        for expected in (("/api/benchmarks", {"period": "1y"}), ("/api/benchmarks", {"period": "1mo"}), ("/api/drawdown", {"of": "account", "period": "6mo"}), ("/api/drawdown", {"of": "account", "period": "ytd"}),
                         ("/api/portfolio-time", {"size": "1d", "period": "1mo"}), ("/api/portfolio-time", {"size": "1h", "period": "6mo"})):
            self.assertIn(expected, asked)

    def test_titles_and_sentences_say_the_range(self):
        found = full()
        found.found["benchmarks"]["range"] = "ytd"
        found.found["hours"]["period"] = "1mo"
        self.assertTrue(report.headline(found).endswith(" this year"))
        self.assertEqual(report.graph_name(found, "hours"), "Past month, by hour")
        self.assertEqual(report.graph_name(found, "minutes"), "Latest trading day, by minute")

    def test_the_vix_is_cut(self):
        found = full()
        found.found["market"]["volatility"]["history"] = [{"time": d, "value": 15.0} for d in DAYS]
        self.assertEqual(str(report.vix_table(found).rows[0][0]), "2025-03-31")    # a year, as the page starts
        found.ranges = {"vix": "1mo"}
        self.assertEqual(str(report.vix_table(found).rows[0][0]), "2026-02-27")

    def test_each_economy_graph_has_its_own_range(self):
        found = full()
        months = [f"{d:%Y-%m-%d}" for d in pd.date_range("2016-01-01", "2026-03-01", freq="MS")]
        for key, days in {"us_cpi": months, "ca_cpi": months[:-1], "us_unemployment": months, "us_gdp_year": months[::3], "us_policy": months}.items():
            found.found["economy"]["series"][key] = {"points": [[d, 2.0] for d in days], "source": "FRED"}
        found.places = {"us": "US", "ca": "Canada"}
        found.ranges = {"policy": "3y", "inflation": "1y", "jobs": "2y", "growth": "5y", "slope": "all"}
        table = report.history_table(found)
        begins = lambda name: str(next(row[0] for row in table.rows if row[[label for label, _ in table.columns].index(name)] is not None))
        self.assertEqual([begins(n) for n in ("US inflation", "Canada inflation", "US unemployment", "US central bank rate")], ["2025-03-01", "2025-03-01", "2024-03-01", "2023-03-01"])
        self.assertEqual(report.month_figures(found).rows[0][0], "Mar 2024")
        self.assertEqual(report.growth_table(found).rows[0][0], "Q1 2021")
        charts = {}
        economy_pages(found, lambda part, name, about, tables, drawn=(), **more: charts.update({c.title: c for c in drawn}))
        for title, start in (("Inflation, past year", "2025-03-01"), ("Unemployment", "2024-03-01"), ("Central bank rate", "2023-03-01")):
            self.assertEqual(str(charts[title].table.rows[charts[title].skip][0]), start)

    def test_figures_start_inside_their_range(self):
        months = [f"{d:%Y-%m-%d}" for d in pd.date_range("2022-01-01", "2026-03-01", freq="MS")]
        years = ["2023-10-01", "2024-10-01", "2025-10-01"]
        self.assertEqual(ranges.first_day([months, years], "2y"), "2024-03-01")
        self.assertEqual(ranges.first_day([years], "1y"), "")    # one point is no line, so all of them show
        self.assertEqual([ranges.first_day(lines, p) for lines, p in (([], "1y"), ([[]], "1y"), ([months], "all"), ([months], ["1y"]), ([months], "10y"))], [""] * 5)

    def test_graphs_with_other_ranges_each_show_their_own_days(self):
        found = full()
        b = found.found["benchmarks"]
        b["times"], b["lines"] = b["times"][2:], {n: line[2:] for n, line in b["lines"].items()}
        charts = {}
        portfolio_pages(None, found, lambda part, name, about, tables, drawn=(), **more: (charts.setdefault(name, drawn), (None, {}))[1], {})
        growth, below = charts["Performance"]
        self.assertEqual((growth.skip, below.skip, len(growth.table.rows)), (2, 0, 4))


if __name__ == "__main__":
    unittest.main()
