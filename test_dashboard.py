"""Checks of the saved dashboard layout on an empty database. Run with: python -m unittest test_dashboard"""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from dashboard import dashboard_router


def widget(id="w1", type="chart", stock="MSFT", wide=(0, 0, 6, 7), narrow=None):
    return {"id": id, "type": type, "stock": stock, "wide": dict(zip("xywh", wide)), "narrow": narrow}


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
        layout = [widget(), widget("w2", "news", None, (6, 0, 6, 8), {"y": 7, "h": 9})]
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


if __name__ == "__main__":
    unittest.main()
