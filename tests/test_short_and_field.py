"""Checks of short interest and the football field's own ranges on made-up numbers. Run with: python -m unittest tests.test_short_and_field"""
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from fastapi.testclient import TestClient

from backend import app
from backend.news import upcoming
from backend.research import football_field as field
from backend.research import short_interest as short

INFO = {"quoteType": "EQUITY", "symbol": "MADE", "longName": "Made Up Inc", "currency": "USD", "marketCap": 1000.0, "currentPrice": 10.0, "enterpriseValue": 1200.0,
        "ebitda": 100.0, "totalRevenue": 500.0, "netIncomeToCommon": 50.0, "floatShares": 1000,
        "sharesShort": 300, "sharesShortPriorMonth": 200, "dateShortInterest": 1764288000, "sharesShortPreviousMonthDate": 1761868800, "shortRatio": 6.0}


class Reports(unittest.TestCase):
    def test_reads_sorts_and_adjusts(self):
        rows = short.read_finra([
            {"settlementDate": "2026-02-13", "currentShortPositionQuantity": 300, "averageDailyVolumeQuantity": 60},
            {"settlementDate": "2026-01-30", "currentShortPositionQuantity": 100, "averageDailyVolumeQuantity": 0}])
        rows = short.in_todays_shares(rows, [("2026-02-03", 2.0)])
        found = short.history(rows, 1000, [("2026-01-29", 9.0), ("2026-02-13", 12.0)])
        self.assertEqual([r["short"] for r in found], [200, 300])    # the split came after the first one only
        self.assertEqual([r["price"] for r in found], [9.0, 12.0])
        self.assertIsNone(found[0]["days"])
        self.assertEqual((found[1]["days"], found[1]["percent"]), (5, 0.3))
        self.assertAlmostEqual(found[1]["change"], 0.5)

    def test_symbols(self):
        self.assertEqual([short.finra_symbol(s) for s in ("BRK-B", "NVDA", "ABC.V")], ["BRKB", "NVDA", "ABC.V"])

    def test_yahoo_stands_in(self):
        rows = short.from_yahoo(INFO)
        self.assertEqual([r["short"] for r in rows], [200, 300])
        self.assertAlmostEqual(rows[1]["volume"], 50)
        self.assertEqual(short.from_yahoo({}), [])

    def test_signs(self):
        row = {"percent": 0.25, "days": 2, "change": None}
        found = {s["key"]: s for s in short.signs(row, [10.0] * 60 + [12.0] * 10, [100] * 65 + [200] * 5)}
        self.assertEqual({k: s["met"] for k, s in found.items()}, {"crowded": True, "slow": False, "fee": None, "rising": None, "climbing": True, "busy": True})

    def test_rank_needs_a_year(self):
        self.assertIsNone(short.rank([{"short": 1}] * 10))
        self.assertEqual(short.rank([{"short": n} for n in range(30)]), 1)


class Fees(unittest.TestCase):
    TEXT = ("#BOF|2026.12.22|15:30:03\n#SYM|CUR|NAME|CON|ISIN|REBATERATE|FEERATE|AVAILABLE|\nGME|USD|GAMESTOP \"A|1|X|3.1|0.75|>10000000|\n"
            "BRK B|USD|BERKSHIRE|2|X|3.4|0.25|900|\nABC|CAD|OTHER|3|X|1|9|5|\nBAD|USD|NO FEE|4|X||NA|5|\n#EOF|4\n")

    def test_reads_by_column_name(self):
        found = short.read_fees(self.TEXT)
        self.assertEqual(found["made"], "2026.12.22 15:30:03")
        self.assertEqual(found["fees"], {"GME": {"fee": 0.0075, "available": 10000000, "more": True}, "BRK B": {"fee": 0.0025, "available": 900, "more": False}})

    def test_a_changed_file_is_an_error(self):
        for text in ("<html>", self.TEXT.replace("FEERATE", "RATE"), ""):
            with self.assertRaises(ValueError):
                short.read_fees(text)

    def test_missing_is_never_a_number(self):
        with patch.object(short, "fetch_fees", side_effect=OSError):
            upcoming.cache.pop(("borrow fees",), None)
            self.assertIsNone(short.borrow_fee("GME")["fee"])
        upcoming.cache.pop(("borrow fees",), None)
        with patch.object(short, "fetch_fees", return_value=short.read_fees(self.TEXT)):
            self.assertEqual(short.borrow_fee("BRK-B")["fee"], 0.0025)
            self.assertIn("isn't on", short.borrow_fee("ZZZ")["missing"])
        upcoming.cache.pop(("borrow fees",), None)


class PastMultiples(unittest.TestCase):
    def test_four_quarters_in_a_row(self):
        points = [("2025-03-31", 1, None), ("2025-06-30", 2, None), ("2025-09-30", 3, None), ("2025-12-31", 4, None), ("2026-06-30", 9, None)]
        self.assertEqual(field.last_year(points), {"2025-12-31": 10})    # a quarter is missing before the last one

    def test_uses_only_figures_that_were_out(self):
        totals = {"2025-12-31": 100, "2026-03-31": -5, "2026-06-30": 200}
        weeks = [(date(2026, 1, 5), 10.0), (date(2026, 3, 2), 10.0), (date(2026, 6, 1), 10.0), (date(2026, 9, 7), 10.0)]
        self.assertEqual(field.past_multiples(weeks, totals, [(date(2025, 1, 1), 100.0)]), [10, 5])

    def test_shares_between_counts(self):
        known = [(date(2026, 1, 1), 100.0), (date(2026, 1, 11), 200.0)]
        self.assertEqual([field.shares_on(date(2026, 1, d), known) for d in (1, 6, 20)], [100, 150, 200])

    def test_whole_range(self):
        today = date.today()
        ends = [(today - timedelta(days=30 + 91 * n)).isoformat() for n in range(19, -1, -1)]
        reports = {"quarters": [{"name": "Net income", "points": [(e, 25.0, None) for e in ends]}]}
        closes = [(today - timedelta(weeks=n), 10.0 if n % 2 else 20.0) for n in range(200, -1, -1)]
        data = {"symbol": "MADE", "info": INFO, "price": 10.0}
        with patch.object(field, "remember", return_value=((closes, [(today - timedelta(days=700), 100.0)]), 0)), \
             patch.object(field, "number_of", return_value=(1, [], 0)), patch.object(field.sec, "long_history", return_value=reports):
            found = field.historical_range(data)
        self.assertEqual([p["name"] for p in found["parts"]], ["P/E"])
        self.assertEqual((found["low"], found["high"]), (10, 20))
        jump = (closes, [(today - timedelta(days=700), 10.0)])    # a split Yahoo hasn't applied to past share counts
        with patch.object(field, "remember", return_value=(jump, 0)), self.assertRaises(field.NoValue):
            field.historical_range(data)


class Takeovers(unittest.TestCase):
    def test_value_per_share(self):
        self.assertEqual(field.deal_value(INFO, "EV/EBITDA", 15), 13)    # 1500 for everyone, minus 200 of debt, over 100 shares
        self.assertEqual(field.deal_value(INFO, "P/E", 30), 15)
        self.assertIsNone(field.deal_value({**INFO, "ebitda": -1}, "EV/EBITDA", 15))
        self.assertIsNone(field.deal_value({**INFO, "sector": "Financial Services"}, "EV/Sales", 2))

    def test_add_and_remove(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, patch.object(app, "DB", Path(folder) / "trades.db"), \
             patch.object(field, "load", return_value={"symbol": "MADE", "info": INFO, "price": 10.0, "name": "Made Up Inc"}):
            client = TestClient(app.app)
            url = "/api/football-field/MADE/deals"
            client.post(url, json={"name": "One", "measure": "EV/EBITDA", "multiple": 15})
            two = client.post(url, json={"name": "Two", "measure": "P/E", "multiple": 30}).json()
            self.assertEqual((two["low"], two["mid"], two["high"]), (13, 14, 15))
            left = client.delete(f"{url}/{two['deals'][0]['id']}").json()
            self.assertEqual([d["name"] for d in left["deals"]], ["Two"])
            self.assertEqual(client.post(url, json={"name": "X", "measure": "P/E", "multiple": 0}).status_code, 422)


class Page(unittest.TestCase):
    def test_works_without_finra(self):
        days = pd.bdate_range(end="2026-01-05", periods=90)
        data = pd.DataFrame({"Close": 10.0, "Volume": 50}, index=days)
        with patch.object(short, "fetch_finra", side_effect=OSError), patch.object(short, "company", return_value=INFO):
            router = short.short_interest_router(lambda s: s, lambda *a: (data, [], []))
            report = next(r.endpoint for r in router.routes if r.path == "/api/short-interest/{symbol}")
            found = report("MADE")
        self.assertFalse(found["full"])
        self.assertEqual((found["latest"]["short"], found["latest"]["percent"]), (300, 0.3))


if __name__ == "__main__":
    unittest.main()
