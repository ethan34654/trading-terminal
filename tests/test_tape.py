"""Checks of the market bar at the top of the page. Run with: python -m unittest tests.test_tape"""
import unittest
from unittest.mock import patch

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.common import tape
from backend.news import upcoming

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

    def test_other_groups_leave_out_what_has_no_price(self):
        quote = lambda s, price: {"symbol": s, "regularMarketPrice": price, "regularMarketPreviousClose": 100.0, "regularMarketTime": START}
        reply = {"quoteResponse": {"result": [quote("XLK", 101.0), quote("XLE", 103.0), quote("^TYX", 100.5), {"symbol": "^FTSE"}]}}
        with patch.object(tape.YfData, "get_raw_json", return_value=reply), patch.object(tape, "fetch_movers", side_effect=ValueError):
            groups = {g["name"]: g["items"] for g in self.client.get("/api/tape/more").json()["groups"]}
        self.assertEqual([i["name"] for i in groups["US sectors"]], ["Energy", "Technology"])    # the biggest move first
        self.assertAlmostEqual(groups["Also"][0]["change"], 0.5)    # percentage points
        self.assertNotIn("World", groups)

    def test_big_moves_are_really_up_or_down(self):
        rows = {False: [("AAA", 5.0), ("BBB", 1.0)], True: [("BBB", 1.0), ("CCC-PA", -3.0), ("CCC", -2.0)]}    # by sortAsc. On a good day few fall
        screen = lambda query, sortField, sortAsc, size: {"quotes": [
            {"symbol": s, "regularMarketChangePercent": c, "regularMarketPrice": 10.0, "regularMarketTime": START} for s, c in rows[sortAsc]]}
        with patch.object(tape.yf, "screen", screen):
            found = tape.fetch_movers()["items"]
        self.assertEqual([(i["name"], i["change"]) for i in found], [("AAA", 0.05), ("CCC", -0.02), ("BBB", 0.01)])    # in turn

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
