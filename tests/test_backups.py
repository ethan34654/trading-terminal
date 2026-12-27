"""Checks of the daily backups and of putting one back, with made-up files.

Run with: python -m unittest tests.test_backups
"""
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.data_models.backups import DAYS, MONTHS, MOST, Backups
from backend.portfolio import portfolios

PAGE = {"X-Portfolio": "1"}    # what only the app's own page sends


class Copies(unittest.TestCase):
    """A folder with a trades.db that has one trade."""
    def setUp(self):
        place = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(place.cleanup)
        self.root = Path(place.name).resolve() / "app"
        self.root.mkdir()
        self.db = self.root / "trades.db"
        self.backups = Backups(lambda: self.db)
        made = FastAPI()
        made.include_router(self.backups.router)
        self.page = TestClient(made)    # without "with", so that no daily copy is made by itself
        with closing(portfolios.connect(self.db)) as con, con:
            con.execute("INSERT INTO main.trades (ts, symbol, side, qty, price, portfolio) VALUES ('2026-01-05 15:00:00', 'AAA', 'buy', 10, 100.25, 1)")

    def trade(self, symbol="BBB"):
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("INSERT INTO trades (ts, symbol, side, qty, price, portfolio) VALUES ('2026-01-06 15:00:00', ?, 'buy', 1, 5, 1)", (symbol,))

    def symbols(self, path=None):
        with closing(sqlite3.connect(path or self.db)) as con:
            return [s for s, in con.execute("SELECT symbol FROM trades ORDER BY id")]

    def copies(self, kind):
        return sorted(name for name, (*_, of) in self.backups.paths().items() if of == kind)

    def test_one_copy_a_day(self):
        self.backups.daily()
        self.trade()
        self.backups.daily()
        name, = self.copies("daily")
        self.assertEqual(name, f"trades-{datetime.now():%Y-%m-%d}-daily.db")
        self.assertEqual(self.symbols(self.backups.folder / name), ["AAA"])

    def test_old_daily_copies_make_room_but_yours_stay(self):
        day = datetime(2025, 1, 1, 9)
        self.backups.make("yours", day)
        for n in range(500):
            (self.backups.folder / f"trades-{day + timedelta(n):%Y-%m-%d}-daily.db").touch()
        for n in range(MOST + 5):
            self.backups.make("before-restore", day + timedelta(n))
        daily, last = self.copies("daily"), day + timedelta(499)
        self.assertEqual(daily[-DAYS:], [f"trades-{last - timedelta(n):%Y-%m-%d}-daily.db" for n in reversed(range(DAYS))])
        self.assertEqual(len([n for n in daily if n.endswith("-01-daily.db")]), MONTHS)
        self.assertLessEqual(len(daily), DAYS + MONTHS)
        self.assertEqual(len(self.copies("before-restore")), MOST)
        self.assertEqual(len(self.copies("yours")), 1)

    def test_a_failed_copy_is_told_and_tried_again(self):
        with patch("backend.data_models.backups.copy_checked", side_effect=OSError("disk full")), self.assertLogs("uvicorn.error", "ERROR"):
            self.backups.daily()
        self.assertIn("disk full", self.page.get("/api/backups").json()["problem"])
        self.backups.daily()
        self.assertEqual(self.page.get("/api/backups").json()["problem"], "")
        self.assertEqual(len(self.copies("daily")), 1)

    def test_without_trades_there_is_nothing_to_copy(self):
        self.db.unlink()
        self.backups.daily()
        self.assertFalse(self.backups.folder.exists())
        self.assertEqual(self.page.post("/api/backups", headers=PAGE).status_code, 400)
        self.assertFalse(self.db.exists())

    def test_the_list_says_what_is_in_a_copy(self):
        self.page.post("/api/backups", headers=PAGE)
        self.page.post("/api/backups", headers=PAGE)    # in the same second
        (self.root / "trades-backup-2026-01-01.db").write_bytes(b"not a database, but long enough to be looked at" * 9)
        rows = self.page.get("/api/backups").json()["copies"]
        self.assertEqual(sorted(r["kind"] for r in rows), ["older", "yours", "yours"])
        self.assertEqual([r["inside"] for r in rows if r["kind"] == "yours"], [{"trades": 1, "last": "2026-01-05 15:00:00"}] * 2)
        self.assertEqual([r["inside"] for r in rows if r["kind"] == "older"], [None])

    def test_putting_back_a_copy_and_changing_your_mind(self):
        self.page.put("/api/settings", json={"values": {"theme": "light"}}, headers=PAGE)
        name = self.page.post("/api/backups", headers=PAGE).json()["name"]
        self.trade()
        self.page.put("/api/settings", json={"values": {"theme": "dark"}}, headers=PAGE)
        r = self.page.post("/api/backups/restore", json={"name": name}, headers=PAGE).json()
        self.assertEqual(self.symbols(), ["AAA"])
        self.assertEqual(r["settings"], {"theme": "light"})
        r = self.page.post("/api/backups/restore", json={"name": r["before"]}, headers=PAGE).json()
        self.assertEqual(self.symbols(), ["AAA", "BBB"])
        self.assertEqual(r["settings"], {"theme": "dark"})

    def test_a_copy_from_before_portfolios_works_after_putting_it_back(self):
        with closing(sqlite3.connect(self.root / "trades-backup-2026-01-01.db")) as con, con:
            con.executescript(portfolios.FIRST_TABLES + ";INSERT INTO trades VALUES (1, '2025-01-05 15:00:00', 'OLD', 'buy', 1, 2)")
        self.assertEqual(self.page.post("/api/backups/restore", json={"name": "trades-backup-2026-01-01.db"}, headers=PAGE).status_code, 200)
        with closing(portfolios.connect(self.db)) as con:
            self.assertEqual(con.execute("SELECT symbol, portfolio FROM main.trades").fetchall(), [("OLD", 1)])

    def test_what_cant_be_put_back(self):
        self.page.post("/api/backups", headers=PAGE)
        name, = self.copies("yours")
        path = self.backups.folder / name
        with closing(sqlite3.connect(path)) as con:
            con.execute(f"PRAGMA user_version = {portfolios.VERSION + 1}")
        self.trade()
        ask = lambda name, headers=PAGE: self.page.post("/api/backups/restore", json={"name": name}, headers=headers)
        self.assertIn("newer version", ask(name).json()["detail"])
        path.write_bytes(path.read_bytes()[:5000])
        self.assertIn("damaged", ask(name).json()["detail"])
        for other in ("../trades.db", "trades.db", "trades-2020-01-01-daily.db"):
            self.assertEqual(ask(other).status_code, 404)
        self.assertEqual(ask(name, {}).status_code, 422)    # another website
        self.assertEqual(self.symbols(), ["AAA", "BBB"])

    def test_nothing_is_put_back_when_the_present_cant_be_saved(self):
        name = self.page.post("/api/backups", headers=PAGE).json()["name"]
        self.trade()
        with patch("backend.data_models.backups.copy_checked", side_effect=OSError("disk full")), self.assertLogs("uvicorn.error", "ERROR"):
            self.assertEqual(self.page.post("/api/backups/restore", json={"name": name}, headers=PAGE).status_code, 500)
        self.assertEqual(self.symbols(), ["AAA", "BBB"])

    def test_the_app_makes_the_copy_by_itself(self):
        made = FastAPI()
        made.include_router(self.backups.router)
        with TestClient(made):
            end = time.time() + 10
            while not self.copies("daily") and time.time() < end:
                time.sleep(0.05)
        self.assertEqual(len(self.copies("daily")), 1)


if __name__ == "__main__":
    unittest.main()
