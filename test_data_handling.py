"""Checks of the shared handling of prices, tickers, numbers and errors. Run with: python -m unittest test_data_handling"""
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app
import orders
import risk
import shared
import upcoming
import yahoo
from performance import MARKET_TIME


def table(closes, days):
    return pd.DataFrame({name: closes for name in yahoo.PRICES}, index=pd.DatetimeIndex(days, tz="America/New_York"), dtype=float)


class Sound(unittest.TestCase):
    def test_impossible_prices_are_left_out_and_reported(self):
        days = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17"]
        with self.assertLogs("uvicorn.error", "WARNING") as told:
            found = yahoo.sound(table([10, 0, float("inf"), 11], days), symbol="AAA")
        self.assertEqual(found.Close.tolist(), [10, 11])
        self.assertIn("2 impossible", told.output[0])
        self.assertIn("AAA", told.output[0])

    def test_days_without_a_price_are_dropped_quietly(self):
        with self.assertNoLogs("uvicorn.error"):
            found = yahoo.sound(table([10, np.nan, 11], ["2026-12-14", "2026-12-15", "2026-12-16"]))
        self.assertEqual(found.Close.tolist(), [10, 11])

    def test_each_day_once_and_in_order(self):
        found = yahoo.sound(table([12, 10, 11], ["2026-12-16", "2026-12-14", "2026-12-14 15:59"]))
        self.assertEqual(found.Close.tolist(), [11, 12])

    def test_good_prices_stay_exactly_the_same(self):
        data = table([10.123456789, 11, 12], ["2026-12-14", "2026-12-15", "2026-12-16"])
        pd.testing.assert_frame_equal(yahoo.sound(data), data)


class Spikes(unittest.TestCase):
    def left(self, *prices):
        return [p for _, p in yahoo.without_spikes([(60 * i, float(p)) for i, p in enumerate(prices)])]

    def test_one_wrong_price_is_ignored(self):
        self.assertEqual(self.left(100, 100, 1), [100, 100])          # just arrived
        self.assertEqual(self.left(100, 1, 100), [100, 100])          # a minute later
        self.assertEqual(self.left(100, 1, 101, 100), [100, 101, 100])
        self.assertEqual(self.left(1, 100, 100), [100, 100])
        self.assertEqual(self.left(100, 1), [])                       # either could be right

    def test_a_real_crash_counts_after_a_minute(self):
        self.assertEqual(self.left(100, 100, 70), [100, 100])
        self.assertEqual(self.left(100, 100, 70, 69), [100, 100, 70, 69])

    def test_a_crash_that_goes_on_counts(self):
        self.assertEqual(self.left(100, 85, 70), [100, 85, 70])

    def test_ordinary_moves_and_a_gap_at_the_open_count(self):
        self.assertEqual(self.left(100, 95, 91), [100, 95, 91])
        self.assertEqual(self.left(70), [70])
        self.assertEqual(self.left(), [])

    def test_minute_prices_are_checked(self):
        start = pd.Timestamp("2026-12-22 10:00", tz="America/New_York")
        data = pd.DataFrame({name: [100.0, 100.0, 2.0, 0.0, 100.0] for name in ("Open", "High", "Low")}, index=pd.date_range(start, periods=5, freq="min"))
        with patch.object(orders.yf, "Ticker") as ticker:
            ticker.return_value.history.return_value = data
            self.assertEqual([b[1] for b in orders.minute_prices("AAA")], [100, 100, 100])


class PastCloses(unittest.TestCase):
    def setUp(self):
        self.today = pd.Timestamp(datetime.now(MARKET_TIME).date())
        self.days = pd.bdate_range(self.today - pd.Timedelta(days=400), self.today)
        for name in ("kept", "failed", "locks"):
            change = patch.object(yahoo, name, {})
            change.start()
            self.addCleanup(change.stop)
        change = patch.object(yahoo.yf, "Ticker")
        self.ticker = change.start()
        self.addCleanup(change.stop)
        self.ticker.return_value.history.side_effect = lambda start, auto_adjust: self.prices()[start:]
        self.ticker.return_value.history_metadata = {"currency": "GBp"}

    def prices(self):
        return table(np.arange(100, 100 + len(self.days)), self.days)

    def test_a_shorter_history_comes_from_the_longer_one(self):
        long = yahoo.finished_closes("AAA.L", self.today - pd.Timedelta(days=300))
        short = yahoo.finished_closes("AAA.L", self.today - pd.Timedelta(days=100))
        self.assertEqual(self.ticker.call_count, 1)
        self.assertGreaterEqual(short.index[0], self.today - pd.Timedelta(days=100))
        pd.testing.assert_series_equal(short, long[long.index >= short.index[0]], check_freq=False)
        yahoo.finished_closes("AAA.L", self.today - pd.Timedelta(days=350))
        self.assertEqual(self.ticker.call_count, 2)

    def test_today_is_left_out_and_pence_become_pounds(self):
        found = yahoo.finished_closes("AAA.L", self.today - pd.Timedelta(days=400))
        self.assertLess(found.index[-1], self.today)
        self.assertAlmostEqual(found.iloc[0], 1.0)

    def test_changing_the_answer_does_not_change_the_memory(self):
        found = yahoo.finished_closes("AAA.L", self.today - pd.Timedelta(days=50))
        found.iloc[:] = 0
        self.assertGreater(yahoo.finished_closes("AAA.L", self.today - pd.Timedelta(days=50)).min(), 0)

    def test_an_outage_gives_nothing_and_is_not_hammered(self):
        self.ticker.return_value.history.side_effect = OSError("down")
        with self.assertLogs("uvicorn.error", "WARNING"):
            self.assertIsNone(yahoo.finished_closes("AAA", self.today - pd.Timedelta(days=50)))
        self.assertIsNone(yahoo.finished_closes("AAA", self.today - pd.Timedelta(days=50)))
        self.assertEqual(self.ticker.call_count, 1)


class AtOnce(unittest.TestCase):
    def test_requests_at_the_same_moment_share_one_download(self):
        shared_, asked, gate = yahoo.Together(60), [], threading.Event()

        def fetch():
            asked.append(1)
            gate.wait(5)
            return "prices"

        found = []
        threads = [threading.Thread(target=lambda: found.append(shared_.get("AAA", fetch))) for _ in range(6)]
        for t in threads:
            t.start()
        time.sleep(0.05)
        gate.set()
        for t in threads:
            t.join()
        self.assertEqual((len(asked), found), (1, ["prices"] * 6))

    def test_an_error_is_not_kept(self):
        shared_ = yahoo.Together(60)
        with self.assertRaises(ZeroDivisionError):
            shared_.get("AAA", lambda: 1 / 0)
        self.assertEqual(shared_.get("AAA", lambda: 5), 5)

    def test_an_old_answer_is_asked_again(self):
        shared_ = yahoo.Together(0)
        self.assertEqual([shared_.get("AAA", lambda n=n: n) for n in (1, 2)], [1, 2])


class Remember(unittest.TestCase):
    def test_a_failed_download_uses_the_last_answer_but_not_forever(self):
        def down():
            raise OSError

        with patch.object(upcoming, "cache", {}), patch.object(upcoming.time, "time") as clock:
            clock.return_value = 1_000_000
            self.assertEqual(upcoming.remember("x", lambda: "old", 60), ("old", 1_000_000))
            clock.return_value += 3600
            self.assertEqual(upcoming.remember("x", down, 60), ("old", 1_000_000))
            clock.return_value += upcoming.OLDEST_SECONDS
            self.assertEqual(upcoming.remember("x", down, 60), (None, None))


class Sectors(unittest.TestCase):
    def test_an_incomplete_answer_is_not_remembered_as_unknown(self):
        answers = [{"quoteType": "EQUITY"}, {"quoteType": "EQUITY", "sector": "Energy"}]
        with patch.object(risk, "company", side_effect=answers), patch.object(risk, "sectors", {}), patch.object(risk, "failed", {}), patch.object(risk, "facts_cache", {}):
            self.assertIsNone(risk.sector_of("AAA"))
            risk.failed.clear()
            self.assertEqual(risk.sector_of("AAA"), "Energy")


class Small(unittest.TestCase):
    def test_numbers(self):
        for bad in (None, "", "abc", float("nan"), float("inf"), "Infinity", [], 10 ** 400):
            self.assertIsNone(shared.num(bad))
        self.assertEqual([shared.num(x) for x in (0, "1.5", np.int64(3))], [0, 1.5, 3])

    def test_tickers(self):
        self.assertEqual(shared.clean(" brk-b "), "BRK-B")
        for bad in ("", "A B", "é", "A" * 11, "<b>"):
            with self.assertRaises(HTTPException) as caught:
                shared.clean(bad)
            self.assertEqual(caught.exception.status_code, 400)


class Errors(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.today = datetime.now(MARKET_TIME).date()
        self.last = self.today
        self.downloads = 0

        def download(symbol, period=None, adjust=True, start=None):
            self.downloads += 1
            return table([10.0, 10.0], [self.last - timedelta(days=1), self.last]), [], []

        for change in (patch.object(app, "DB", Path(folder.name) / "trades.db"), patch.object(app, "download", download)):
            change.start()
            self.addCleanup(change.stop)
        self.web = TestClient(app.app, raise_server_exceptions=False)

    def detail(self, reply, status):
        self.assertEqual(reply.status_code, status, reply.text)
        self.assertIsInstance(reply.json()["detail"], str)
        return reply.json()["detail"]

    def test_numbers_that_json_cannot_write(self):
        for text in ("NaN", "Infinity", "1e999"):
            told = self.detail(self.web.post("/api/cash", content=f'{{"kind": "add", "amount": {text}}}', headers={"Content-Type": "application/json"}), 422)
            self.assertIn("amount", told)
        self.assertEqual(self.web.get("/api/portfolio").json()["cash"], 100000)

    def test_a_number_too_large_for_the_file(self):
        self.detail(self.web.delete("/api/orders/99999999999999999999999"), 400)

    def test_a_busy_file(self):
        with patch.object(app, "connect", side_effect=sqlite3.OperationalError("database is locked")), self.assertLogs("uvicorn.error"):
            self.assertIn("busy", self.detail(self.web.get("/api/watchlist"), 503))

    def test_anything_unexpected_is_a_sentence_too(self):
        with patch.object(app, "watch_row_or_error", side_effect=KeyError("secret")), patch.object(app, "connect", side_effect=KeyError("secret")):
            self.assertNotIn("secret", self.detail(self.web.get("/api/watchlist"), 500))

    def test_a_stock_that_stopped_trading_can_be_sold_but_not_bought(self):
        order = {"symbol": "AAA", "side": "buy", "qty": 5}
        self.assertEqual(self.web.post("/api/trade", json=order).status_code, 200)
        self.assertFalse(self.web.get("/api/portfolio").json()["holdings"][0]["old_price"])
        with patch.object(app, "is_old", lambda day: True):
            self.assertIn("too old", self.detail(self.web.post("/api/trade", json=order), 400))
            self.assertTrue(self.web.get("/api/portfolio").json()["holdings"][0]["old_price"])
            self.assertEqual(self.web.post("/api/trade", json={**order, "side": "sell"}).status_code, 200)

    def test_how_old_is_too_old(self):
        today = date(2026, 12, 23)
        self.assertEqual([yahoo.is_old(day, today) for day in ("2026-12-23", "2026-12-16", "2026-12-15")], [False, False, True])


class LatestDay(unittest.TestCase):
    """Yahoo's daily table can have the day that just ended without prices."""
    def table(self, last):
        days = pd.DatetimeIndex(["2026-12-22", "2026-12-23"], tz="America/New_York")
        return pd.DataFrame([[10.0, 12.0, 9.0, 11.0], last], index=days, columns=yahoo.PRICES)

    def ticker(self, when="2026-12-23 16:00"):
        class Ticker:
            history_metadata = {"regularMarketPrice": 13.0, "regularMarketTime": pd.Timestamp(when, tz="America/New_York"), "regularMarketDayHigh": 14.0, "regularMarketDayLow": 11.5}

            def history(self, **asked):
                return pd.DataFrame({"Open": [12.0, 12.5]})
        return Ticker()

    def test_empty_day_gets_the_latest_price(self):
        with patch.dict(yahoo.first_prices, clear=True):
            filled = yahoo.fill_latest(self.table([float("nan")] * 4), self.ticker(), "KO")
        self.assertEqual(list(filled.iloc[-1]), [12.0, 14.0, 11.5, 13.0])

    def test_a_price_from_another_day_isnt_used(self):
        filled = yahoo.fill_latest(self.table([float("nan")] * 4), self.ticker("2026-12-22 16:00"), "KO")
        self.assertTrue(filled.iloc[-1].isna().all())

    def test_a_full_table_stays(self):
        table = self.table([12.0, 14.0, 11.5, 12.9])
        self.assertIs(yahoo.fill_latest(table, self.ticker(), "KO"), table)


if __name__ == "__main__":
    unittest.main()
