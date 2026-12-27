"""Checks of the Data & models tab on made-up prices and answers. Run with: python -m unittest tests.test_quality"""
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.data_models import data_quality
from backend.data_models import model_record
from backend.data_models.data_quality import DataQuality, Reading, Source
from backend.data_models.model_record import ModelRecord
from backend.forecast import forecast
from tests.test_forecast import made_up_prices

NOW = date(2026, 12, 23)


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.connect = lambda: sqlite3.connect(Path(folder.name) / "trades.db", isolation_level=None)

    def query(self, sql):
        with closing(self.connect()) as con:
            return con.execute(sql).fetchall()


class Sources(Folder):
    def check(self, answer, late=5):
        def work():
            if isinstance(answer, Exception):
                raise answer
            return answer
        with self.assertNoLogs() if not isinstance(answer, Exception) else self.assertLogs():
            return data_quality.run_check(Source("x", "X", "", "", work, late), NOW)

    def test_states(self):
        self.assertEqual(self.check(Reading(date(2026, 12, 22)))[0], "ok")
        self.assertEqual(self.check(Reading(date(2026, 12, 1)))[0], "late")
        self.assertEqual(self.check(ValueError("no"))[0], "down")
        self.assertEqual(self.check(Reading(), late=None)[0], "ok")
        self.assertEqual(self.check(Reading(date(2026, 12, 22), problem="No close yet"))[::3], ("partial", "No close yet"))

    def test_a_series_may_lag_as_long_as_it_normally_does(self):
        monthly = [[f"2026-{m:02d}-01", 1.0] for m in range(1, 12)]
        daily = [[f"2026-12-{d:02d}", 1.0] for d in range(1, 23)]
        quarterly = [["2026-01-01", 1.0], ["2026-04-01", 1.0], ["2026-07-01", 1.0]]
        found = data_quality.read_series({"m": monthly, "d": daily, "q": quarterly}, ["m", "d", "q"], {}, NOW)
        self.assertEqual((found.newest, found.behind), (date(2026, 12, 22), ()))
        found = data_quality.read_series({"m": monthly[:8], "d": daily, "gone": []}, ["m", "d", "gone"], {"m": "Prices"}, NOW)
        self.assertEqual(found.behind, ("Prices", "gone"))

    def test_checks_are_kept_and_not_repeated_too_soon(self):
        calls = []
        sources = [Source("a", "A", "", "", lambda: calls.append(1) or Reading()), Source("b", "B", "", "", lambda: 1 / 0)]
        web = DataQuality(self.connect, None, None)
        with mock.patch.object(data_quality, "SOURCES", sources), self.assertLogs():
            web.sources()
            found = web.sources(fresh=True)
            self.assertEqual(len(calls), 1)
            self.assertEqual([(s["status"], s["answered"], s["count"]) for s in found["sources"]], [("ok", 1, 1), ("down", 0, 1)])
            with mock.patch.object(data_quality.time, "time", return_value=time.time() + 3600):
                self.assertEqual([s["count"] for s in web.sources()["sources"]], [2, 2])

    def test_no_connection_is_not_blamed_on_the_sources(self):
        web = DataQuality(self.connect, None, None)
        with mock.patch.object(data_quality, "SOURCES", [Source("b", "B", "", "", lambda: 1 / 0)]), self.assertLogs():
            with self.assertRaises(HTTPException):
                web.sources()
        self.assertEqual(self.query("SELECT COUNT(*) FROM source_checks"), [(0,)])

    def test_a_day_without_its_closing_price(self):
        table = pd.DataFrame({"Close": [1.0, np.nan]}, index=pd.DatetimeIndex(["2026-12-21", "2026-12-22"], tz="America/New_York"))
        with mock.patch.object(data_quality.yf, "Ticker") as ticker, mock.patch.object(data_quality, "finished_day", return_value=pd.Timestamp("2026-12-22")):
            ticker.return_value.history.return_value = table
            found = data_quality.check_prices()
        self.assertEqual((found.newest, found.problem), (date(2026, 12, 21), "The closing price of 2026-12-22 isn't in yet"))


class Stocks(unittest.TestCase):
    def setUp(self):
        self.days = pd.bdate_range("2026-01-05", "2026-03-31")
        self.expected = [d.strftime("%Y-%m-%d") for d in self.days]
        self.data = pd.DataFrame({"Open": 10.0, "High": 10.5, "Low": 9.5, "Close": 10.0}, index=self.days)

    def judge(self, data, **more):
        history = data_quality.check_history(data, self.expected, date(2026, 4, 1))
        return data_quality.judge({"symbol": "X", "history": history, "figures": 18, "gaps": [], "company_missing": False, "sales": None, **more})

    def test_clean_prices(self):
        self.assertEqual(self.judge(self.data)["status"], "ok")

    def test_missing_and_late_days(self):
        found = self.judge(self.data.drop(self.days[[5, 6]]))
        self.assertEqual((found["status"], found["history"]["missing"]), ("look", self.expected[5:7]))
        self.assertEqual(self.judge(self.data.iloc[:-1])["status"], "look")
        self.assertEqual(self.judge(self.data.iloc[:-3])["status"], "problem")
        self.assertEqual(self.judge(self.data.iloc[5:])["history"]["missing"], [])    # it wasn't listed yet

    def test_jumps(self):
        for factor, status in ((0.5, "problem"), (10, "problem"), (1.31, "ok")):
            data = self.data.copy()
            data.iloc[20:] *= factor
            found = self.judge(data)
            self.assertEqual((found["status"], len(found["history"]["moves"])), (status, 1), factor)

    def test_a_close_outside_the_day(self):
        self.data.iloc[3, 3] = 12
        self.assertEqual(self.judge(self.data)["history"]["broken"], [self.expected[3]])

    def test_company_figures(self):
        fact = lambda value, missing=None: {"name": "x", "value": value, "missing": missing}
        groups = [{"name": "Price", "facts": [fact(None, data_quality.NO_FIGURE)]}, {"name": "Value", "facts": [fact(1), fact(None, data_quality.NO_FIGURE), fact(None, "It made a loss")]}]
        self.assertEqual(data_quality.figure_gaps(groups), (3, ["x"]))
        self.assertEqual(self.judge(self.data, gaps=["x"] * 9)["status"], "look")

    def test_sales(self):
        found = data_quality.compare_sales([("2024-09-30", 110.0), ("2025-09-30", 50.0)], [("2024-09-28", 100.0)])
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0]["gap"], 0.1)
        self.assertEqual(self.judge(self.data, sales=found)["status"], "look")

    def test_two_sources(self):
        found = data_quality.compare_series({"a": 101, "b": 100, "c": 5}, {"a": 100, "b": 100, "d": 1}, True)
        self.assertEqual((found["days"], found["day"], found["widest_day"]), (2, "b", "a"))
        self.assertAlmostEqual(found["typical"], 0.5)
        self.assertIsNone(data_quality.compare_series({"a": 1}, {"b": 1}, True))


def made_row(symbol, days, errors, base_errors, model="arima"):
    actual = [0.05] * len(days)
    return {"symbol": symbol, "kind": "price", "model": model, "name": model, "baseline": 0, "days": days, "actual": actual, "in_range": 0.8,
            "predicted": [0.05 + e for e in errors], "base": [0.05 + e for e in base_errors]}


class Scores(unittest.TestCase):
    DAYS = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2024-01-01", periods=30, freq="5B")]

    def test_every_stock_counts_equally(self):
        calm, wild = made_row("A", self.DAYS, [0.005] * 30, [0.01] * 30), made_row("B", self.DAYS, [0.2] * 30, [0.1] * 30)
        found = model_record.score_model([calm, wild], 5)
        self.assertAlmostEqual(found["skill"], (0.5 - 1) / 2)
        self.assertEqual([s["symbol"] for s in found["stocks"]], ["A", "B"])

    def test_stocks_on_the_same_days_are_one_period(self):
        rows = [made_row(s, self.DAYS[:10], [0.005] * 10, [0.01, 0.02] * 5) for s in "ABC"]
        found = model_record.score_model(rows, 5)
        self.assertEqual((found["tests"], found["periods"], found["verdict"]), (30, 10, "few"))
        self.assertEqual(model_record.score_model([made_row("A", self.DAYS, [0.005] * 30, [0.01, 0.02] * 15)], 5)["verdict"], "better")

    def test_days_close_together_are_one_period(self):
        self.assertEqual(model_record.periods(["2026-01-12", "2026-01-05", "2026-01-07", "2026-01-13"], 5), [1, 0, 0, 1])

    def test_a_year_needs_some_tests(self):
        days = ["2024-12-30", *self.DAYS[:0], *[f"2025-0{m}-03" for m in range(1, 7)]]
        found = model_record.score_model([made_row("A", days, [0.01] * 7, [0.02] * 7)], 5)
        self.assertEqual(list(found["years"]), ["2025"])


class Saving(Folder):
    def setUp(self):
        super().setUp()
        self.prices = made_up_prices(700)
        self.addCleanup(forecast.finished.__setitem__, slice(None), list(forecast.finished))
        self.record = ModelRecord(self.connect)

    def run_lab(self, count, kind="price", models=("momentum",)):
        prices = self.prices.iloc[:count]
        with mock.patch.dict(forecast.MODELS, {m.key: m for m in forecast.MODELS.values()}):
            found = forecast.compare("X", kind, 5, 2, set(models), prices, {}, np.zeros(count))
        for tell in forecast.finished:
            tell(forecast.clean_numbers(found))
        return found

    def look(self, count, kind="price"):
        with mock.patch.object(forecast, "load", return_value=self.prices.iloc[:count] * 3):    # a later dividend scales all prices
            return self.record.record(kind, 5)

    def test_a_forecast_is_checked_once_its_days_have_passed(self):
        self.run_lab(600, models=("reversion",))
        self.assertEqual(self.look(600)["live"]["groups"][0]["models"][0]["passed"], 0)
        found = self.look(603)["live"]
        self.assertEqual((found["done"], found["groups"][0]["models"][0]["passed"], found["models"]), (0, 3, []))
        found = self.look(620)["live"]
        closes, one = self.prices.Close, found["groups"][0]["models"][0]
        self.assertAlmostEqual(one["actual"], closes.iloc[604] / closes.iloc[599] - 1)
        self.assertEqual(one["end"], closes.index[604].strftime("%Y-%m-%d"))
        self.assertEqual((found["done"], {m["key"] for m in found["models"]}), (1, {"reversion", "growth"}))
        with mock.patch.object(forecast, "load", side_effect=AssertionError("asked for prices again")):
            self.assertEqual(self.record.record("price", 5)["live"]["done"], 1)

    def test_volatility(self):
        self.run_lab(600, "volatility", ("ewma",))
        one = self.look(605, "volatility")["live"]["groups"][0]["models"][0]
        moves = np.log(self.prices.Close).diff().iloc[600:605]
        self.assertAlmostEqual(one["actual"], np.sqrt((moves ** 2).mean() * 252))

    def test_the_first_forecast_of_a_day_stays(self):
        self.run_lab(600, models=("reversion",))
        before = self.query("SELECT made FROM saved_forecasts")
        self.run_lab(600, models=("reversion",))
        self.assertEqual(self.query("SELECT made FROM saved_forecasts"), before)

    def test_the_score_matches_the_lab(self):
        found = self.run_lab(650, models=("reversion",))
        mae = {m["key"]: m["test"]["mae"] for m in found["models"]}
        board = {m["key"]: m["skill"] for m in self.look(650)["tested"]["models"]}
        self.assertEqual(set(board), {"reversion", "growth"})
        self.assertAlmostEqual(board["reversion"], 1 - mae["reversion"] / mae["same"], 4)

    def test_no_prices_and_removing(self):
        self.run_lab(600, models=("reversion",))
        with mock.patch.object(forecast, "load", side_effect=forecast.Problem("down")):
            group = self.record.record("price", 5)["live"]["groups"][0]
        self.assertIsNone(group["models"][0]["passed"])
        self.record.remove(model_record.Group(symbol="X", kind="price", horizon=5, start=group["start"]))
        self.assertEqual(self.look(600)["live"]["groups"], [])

    def test_a_problem_while_saving_does_not_reach_the_lab(self):
        with self.assertLogs():
            self.record.keep({"symbol": "X"})


if __name__ == "__main__":
    unittest.main()
