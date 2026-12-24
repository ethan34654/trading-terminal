"""Checks of the market bar at the top of the page. Run with: python -m unittest test_tape"""
import unittest
from unittest.mock import patch

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

import tape
import upcoming

START, END = 1_000_000, 1_020_000


def quote(price=110.0, before=100.0):
    return {"price": price, "before": before, "date": "2026-12-23", "hours": [START, END]}


class Tape(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(tape.tape_router())
        self.client = TestClient(app)
        cache = patch.dict(upcoming.cache, clear=True)
        cache.start()
        self.addCleanup(cache.stop)

    def ask(self, fetch):
        with patch.object(tape, "fetch", fetch):
            return self.client.get("/api/tape").json()

    def test_changes_since_the_close_before(self):
        items = {i["name"]: i for i in self.ask(lambda s: quote())["items"]}
        self.assertAlmostEqual(items["S&P 500"]["change"], 0.1)
        self.assertAlmostEqual(items["US 10Y"]["change"], 10)    # percentage points

    def test_one_that_fails_is_left_out(self):
        def fetch(symbol):
            if symbol == "GC=F":
                raise ValueError("no prices")
            return quote()
        names = [i["name"] for i in self.ask(fetch)["items"]]
        self.assertEqual(len(names), len(tape.ITEMS) - 1)
        self.assertNotIn("Gold", names)

    def test_nothing_answers(self):
        def fetch(symbol):
            raise ValueError("no prices")
        self.assertEqual(self.ask(fetch), {"items": [], "open": None, "until": None})

    def test_open_and_closed(self):
        hours = [START, END]
        self.assertEqual(tape.session(hours, START - 1), {"open": False, "until": START})
        self.assertEqual(tape.session(hours, START), {"open": True, "until": END})
        self.assertEqual(tape.session(hours, END), {"open": False, "until": None})

    def test_trading_hours_come_as_dates_or_numbers(self):
        self.assertEqual(tape.seconds(pd.Timestamp("2026-12-24 13:00", tz="America/New_York")), 1798135200)
        self.assertEqual(tape.seconds(1798135200), 1798135200)


if __name__ == "__main__":
    unittest.main()
