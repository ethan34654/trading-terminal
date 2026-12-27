"""Checks of the saved dashboard layout on an empty database, and of the prices behind its charts. Run with: python -m unittest tests.test_dashboard"""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import app as whole_app
from backend.dashboard.dashboard import dashboard_router


def widget(id="w1", type="chart", stock="MSFT", wide=(0, 0, 6, 7), narrow=None, pinned=False):
    return {"id": id, "type": type, "stock": stock, "pinned": pinned, "wide": dict(zip("xywh", wide)), "narrow": narrow}


class Dashboard(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        app = FastAPI()
        app.include_router(dashboard_router(lambda: sqlite3.connect(Path(folder.name) / "test.db", isolation_level=None)))
        self.client = TestClient(app)

    def save(self, widgets):
        return self.client.put("/api/dashboard", json={"widgets": widgets}).status_code

    def saved(self):
        return self.client.get("/api/dashboard").json()["widgets"]

    def test_nothing_saved_yet(self):
        self.assertIsNone(self.saved())

    def test_comes_back_as_saved(self):
        layout = [widget(pinned=True), widget("w2", "news", None, (6, 0, 6, 8), {"y": 7, "h": 9})]
        self.assertEqual(self.save(layout), 200)
        self.assertEqual(self.saved(), layout)

    def test_an_empty_dashboard_is_not_the_standard_one(self):
        self.save([])
        self.assertEqual(self.saved(), [])

    def test_widgets_that_are_gone_are_left_out(self):
        self.save([widget(type="intelligence"), widget("w2"), widget("w3", "research", None)])
        self.assertEqual(self.saved(), [widget("w2")])

    def test_start_over(self):
        self.save([widget()])
        self.save(None)
        self.assertIsNone(self.saved())

    def test_a_bad_layout_changes_nothing(self):
        self.save([widget()])
        for bad in ([widget(wide=(8, 0, 6, 7))], [widget(wide=(-1, 0, 6, 7))], [widget(), widget()], [widget(stock="<b>")], [widget(type="a b")]):
            self.assertEqual(self.save(bad), 422)
        self.assertEqual(self.saved(), [widget()])


class Prices(unittest.TestCase):
    def test_a_day_that_yahoo_lists_twice_is_there_once(self):
        days = pd.DatetimeIndex(["2026-12-21 00:00", "2026-12-22 00:00", "2026-12-22 15:59"], tz="America/New_York")
        prices = pd.DataFrame({name: [10.0, 11.0, 12.0] for name in ("Open", "High", "Low", "Close")}, index=days)
        with patch.object(whole_app.yf, "Ticker") as ticker:
            ticker.return_value.history.return_value = prices
            ticker.return_value.history_metadata = {"currency": "USD"}
            data = whole_app.download("MSFT")[0]
        self.assertEqual(data.Close.tolist(), [10.0, 12.0])


if __name__ == "__main__":
    unittest.main()
