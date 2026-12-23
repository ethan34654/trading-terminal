"""Checks of the research workspace on made-up prices and an empty database. Run with: python -m unittest test_workspace"""
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from journal import Journal
from workspace import ITEMS, TEMPLATES, judge_target, split_factor, workspace_router


def at(day, hour=17):
    return datetime.fromisoformat(f"{day}T{hour:02}:00").replace(tzinfo=timezone.utc).timestamp()


def saved_target(target, price, day="2026-03-02", due=None):
    return {"target": target, "price": price, "created": at(day), "due": due}


class Targets(unittest.TestCase):
    ROWS = [("2026-03-02", 130, 70, 100), ("2026-03-03", 104, 98, 102), ("2026-03-04", 112, 101, 105)]

    def judge(self, target, today="2026-03-05", factor=1, rows=ROWS):
        return judge_target(target, factor, rows, today)

    def test_reached_by_a_high(self):
        found = self.judge(saved_target(110, 100))
        self.assertEqual((found["up"], found["reached"]), (True, "2026-03-04"))

    def test_the_day_it_was_set_does_not_count(self):
        self.assertIsNone(self.judge(saved_target(120, 100))["reached"])
        self.assertIsNone(self.judge(saved_target(80, 100))["reached"])

    def test_latest_price_counts_on_the_first_day(self):
        self.assertEqual(self.judge(saved_target(99, 95), rows=self.ROWS[:1])["reached"], "2026-03-02")

    def test_a_target_below_the_price(self):
        found = self.judge(saved_target(98.5, 100))
        self.assertEqual((found["up"], found["reached"]), (False, "2026-03-03"))

    def test_dates(self):
        self.assertFalse(self.judge(saved_target(110, 100, due="2026-03-04"))["late"])
        self.assertTrue(self.judge(saved_target(110, 100, due="2026-03-03"))["late"])
        self.assertTrue(self.judge(saved_target(150, 100, due="2026-03-03"))["late"])
        self.assertFalse(self.judge(saved_target(150, 100, due="2026-03-05"))["late"])

    def test_split(self):
        closes = [("2026-03-02", 25.0), ("2026-03-03", 25.5), ("2026-03-04", 26.0)]
        splits = [("2026-03-03", 4.0)]
        self.assertEqual(split_factor("A", saved_target(120, 100), closes, splits), 4)
        self.assertEqual(split_factor("A", saved_target(30, 25.5, "2026-03-03"), closes, splits), 1)
        self.assertEqual(split_factor("A", saved_target(120, 101, "2026-03-03", None), closes, splits), 4)    # before the market opened
        rows = [("2026-03-02", 26, 24, 25), ("2026-03-03", 31, 25, 25.5)]
        found = self.judge(saved_target(120, 100), factor=4, rows=rows)
        self.assertEqual((found["target"], found["start"], found["reached"]), (30, 25, "2026-03-03"))


class Routes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "trades.db"
        self.price = 100.0
        self.client = self.app()

    def connect(self):
        con = sqlite3.connect(self.db, isolation_level=None)
        con.execute("CREATE TABLE IF NOT EXISTS trades (id INTEGER PRIMARY KEY, ts TEXT DEFAULT CURRENT_TIMESTAMP, symbol TEXT, side TEXT, qty INTEGER, price REAL,"
                    "local_price REAL AS (price), currency TEXT DEFAULT 'USD')")
        con.execute("CREATE TABLE IF NOT EXISTS watchlist (id INTEGER PRIMARY KEY, symbol TEXT UNIQUE)")
        return con

    def download(self, symbol, period=None, adjust=True, start=None):
        if symbol == "GONE":
            raise HTTPException(404, "No data for GONE")
        if symbol == "DOWN":
            raise HTTPException(502, "Price data unavailable, try again shortly")
        days = pd.bdate_range(end=pd.Timestamp.now().normalize(), periods=5)
        return pd.DataFrame({c: self.price for c in ("Open", "High", "Low", "Close")}, index=days), [], []

    def app(self):
        app = FastAPI()
        app.include_router(workspace_router(Journal(self.connect, None).connect, lambda s: s.strip().upper(), self.download))
        return TestClient(app)

    def send(self, method, path, body=None, status=200):
        reply = self.client.request(method, f"/api/workspace{path}", json=body)
        self.assertEqual(reply.status_code, status, reply.text)
        return reply.json()

    def test_templates_are_added_once(self):
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda _: self.app().get("/api/workspace"), range(8)))
        found = self.send("GET", "")["templates"]
        self.assertEqual(sorted(t["name"] for t in found), sorted(TEMPLATES))
        for t in found:
            self.send("DELETE", f"/templates/{t['id']}")
        self.assertEqual(self.send("GET", "")["templates"], [])

    def test_everything_about_a_company_and_its_removal(self):
        with closing(self.connect()) as con:
            con.execute("INSERT INTO trades (symbol, side, qty, price) VALUES ('AAA', 'buy', 3, 90)")
            con.execute("INSERT INTO watchlist (symbol) VALUES ('AAA'), ('BBB')")
        folder = self.send("POST", "/folders", {"name": "  AI   chips "})[0]
        self.assertEqual(folder["name"], "AI chips")
        self.send("POST", "/folders", {"name": "ai CHIPS"}, 400)
        self.send("PUT", "/company/aaa", {"category": "Growth", "folders": [folder["id"], 999]})
        self.send("PUT", "/company/AAA", {"thesis": "Sells more every year"})
        self.send("PUT", "/company/AAA", {"category": "Gambling"}, 422)
        self.send("POST", "/company/AAA/arguments", {"side": "for", "text": "Cheap"})
        self.send("POST", "/company/AAA/targets", {"target": 120, "due": "2030-01-01"})
        self.send("POST", "/company/AAA/valuations", {"method": "DCF", "value": 110.5, "assumptions": [["Discount rate", "9%"]], "price": 100})
        self.send("POST", "/company/AAA/valuations", {"method": "DCF", "assumptions": [], "price": 100}, 400)
        self.send("POST", "/company/AAA/memos", {"title": "Plan", "body": "Text"})
        found = self.send("POST", "/company/AAA/decisions", {"decision": "Wait", "text": "Too expensive", "price": 100})
        self.assertEqual((found["category"], found["thesis"], found["folders"]), ("Growth", "Sells more every year", [folder["id"]]))
        self.assertEqual({t: len(found[t]) for t in ("arguments", "targets", "valuations", "memos", "log")},
                         {"arguments": 1, "targets": 1, "valuations": 1, "memos": 1, "log": 2})
        self.assertEqual(found["valuations"][0]["assumptions"], [["Discount rate", "9%"]])
        prices = self.send("GET", "/company/AAA/prices")
        self.assertAlmostEqual(prices["targets"][str(found["targets"][0]["id"])]["gap"], 0.2)
        listed = {c["symbol"]: c for c in self.send("GET", "")["companies"]}
        self.assertEqual({t: listed["AAA"][t] for t in ITEMS}, dict.fromkeys(ITEMS, 1))
        self.assertTrue(listed["BBB"]["watched"])
        found = self.send("PUT", f"/arguments/{found['arguments'][0]['id']}", {"state": "held up"})
        self.assertEqual(found["arguments"][0]["state"], "held up")

        self.send("DELETE", f"/folders/{folder['id']}")
        self.assertEqual(self.send("GET", "/company/AAA")["folders"], [])
        self.send("DELETE", "/company/AAA")
        found = self.send("GET", "/company/AAA")
        self.assertFalse(found["saved"])
        self.assertEqual([x["side"] for x in found["log"]], ["buy"])    # the trade stays
        with closing(self.connect()) as con:
            self.assertEqual(con.execute("SELECT symbol, side, qty, price FROM trades").fetchall(), [("AAA", "buy", 3, 90)])
            self.assertEqual(con.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0], 2)

    def test_a_memo_changed_elsewhere_is_not_overwritten(self):
        memo = self.send("POST", "/company/AAA/memos", {"title": "Plan", "body": "One"})["memos"][0]
        now = self.send("PUT", f"/memos/{memo['id']}", {"title": "Plan", "body": "Two", "seen": memo["updated"]})
        self.send("PUT", f"/memos/{memo['id']}", {"title": "Plan", "body": "Old window", "seen": memo["updated"]}, 409)
        self.send("PUT", f"/memos/{memo['id']}", {"title": "Plan", "body": "Three", "seen": now["updated"]})
        self.assertEqual(self.send("GET", "/company/AAA")["memos"][0]["body"], "Three")
        self.send("DELETE", f"/memos/{memo['id']}")
        self.send("PUT", f"/memos/{memo['id']}", {"title": "", "body": "", "seen": 1}, 404)

    def test_research_opens_without_prices(self):
        for symbol in ("DOWN", "GONE", "AAA"):
            self.send("PUT", f"/company/{symbol}", {"thesis": "Mine"})
        found = self.send("GET", "/prices")
        self.assertEqual((found["DOWN"]["unknown"], found["GONE"]["unknown"], found["AAA"]["price"]), (False, True, 100))
        self.send("POST", "/company/DOWN/targets", {"target": 5}, 502)
        self.assertEqual(self.send("GET", "/company/DOWN")["targets"], [])


if __name__ == "__main__":
    unittest.main()
