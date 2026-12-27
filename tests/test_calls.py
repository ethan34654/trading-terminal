"""Checks of the earnings call transcripts, with made-up answers from Alpha Vantage. Run with: python -m unittest tests.test_calls"""
import io
import json
import tempfile
import unittest
import urllib.error
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import app
from backend.research.company_research import calls, common

SECRET = "MADEUPKEY1234567"
GOOD = {"symbol": "AAA", "quarter": "2026Q3", "transcript": [
    {"speaker": "Ann Lee", "title": "CEO", "content": "Sales grew.", "sentiment": "0.4"}, {"speaker": "Operator", "title": None, "content": "Thank you."}, {"speaker": "x", "content": " "}]}
LIMIT = {"Information": f"We have detected your API key as {SECRET} and our standard API rate limit is 25 requests per day. Please subscribe to any of the premium plans to remove it."}
stamp = lambda *d: datetime(*d, tzinfo=timezone.utc).timestamp()


class Quarters(unittest.TestCase):
    def test_fiscal_year_that_ends_in_september(self):
        info = {"mostRecentQuarter": stamp(2026, 9, 26), "lastFiscalYearEnd": stamp(2026, 9, 26)}
        found, newest = calls.quarters(info, date(2026, 12, 23))
        self.assertEqual((found[0], newest), ({"quarter": "2026Q4", "ends": "2026-09"}, "2026Q4"))
        self.assertEqual(found[-1]["quarter"], "2010Q1")
        found, newest = calls.quarters(info, date(2027, 1, 5))    # the next one has ended, but isn't reported yet
        self.assertEqual((found[0], newest), ({"quarter": "2027Q1", "ends": "2026-12"}, "2026Q4"))

    def test_quarters_after_the_last_year_end(self):
        info = {"mostRecentQuarter": stamp(2026, 10, 3), "lastFiscalYearEnd": stamp(2026, 1, 3)}    # ends some days into the next month
        found, newest = calls.quarters(info, date(2026, 12, 23))
        self.assertEqual((newest, found[0]["ends"]), ("2026Q3", "2026-09"))
        self.assertEqual(found[3], {"quarter": "2025Q4", "ends": "2025-12"})

    def test_without_dates_from_yahoo(self):
        self.assertEqual(calls.quarters({}, date(2026, 12, 23))[0][0], {"quarter": "2026Q3", "ends": "2026-09"})
        self.assertEqual(calls.quarters({}, date(2027, 1, 5))[0][0], {"quarter": "2026Q4", "ends": "2026-12"})


class Refusals(unittest.TestCase):
    def test_each_says_what_is_wrong(self):
        for said, status, expected in (
                (LIMIT, 429, "used up today's"),
                ({"Information": "Please consider spreading out your free API requests more sparingly (1 request per second), or lift the limit (25 requests per day)."}, 429, "too soon"),
                ({"Information": "Thank you for using Alpha Vantage! This is a premium endpoint."}, 402, "paid plan"),
                ({"Error Message": "the parameter apikey is invalid or missing."}, 401, "doesn't accept"),
                ({"Information": f"Something new about {SECRET}"}, 502, "can't read"), ([SECRET], 502, "can't read")):
            with self.assertRaises(HTTPException) as caught:
                calls.read(said)
            self.assertEqual(caught.exception.status_code, status)
            self.assertIn(expected, caught.exception.detail)
            self.assertNotIn(SECRET, caught.exception.detail)

    def test_no_transcript(self):
        for said in ({}, {"transcript": []}, {"Error Message": "Invalid API call. Please retry."}):
            self.assertEqual(calls.read(said), [])


class Page(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.asked, self.reply = Path(folder.name), [], GOOD

        def urlopen(address, timeout=None):
            self.asked.append(address)
            if isinstance(self.reply, Exception):
                raise self.reply
            return io.BytesIO(json.dumps(self.reply).encode())

        info = {"quoteType": "EQUITY", "longName": "Triple A", "mostRecentQuarter": stamp(2026, 9, 30), "lastFiscalYearEnd": stamp(2025, 12, 31)}
        for change in (patch.object(app, "DB", self.folder / "trades.db"), patch.object(calls, "KEY_FILE", self.folder / "home" / "key.txt"),
                       patch.object(calls.urllib.request, "urlopen", urlopen), patch.object(common, "company", lambda symbol: info)):
            change.start()
            self.addCleanup(change.stop)
        self.web = TestClient(app.app, raise_server_exceptions=False)

    def add_key(self):
        return self.web.put("/api/transcript-key", json={"key": f" {SECRET}\n"})

    def get(self, quarter="2026Q3"):
        return self.web.post(f"/api/company/AAA/calls/{quarter}")

    def test_fetches_once_and_only_when_asked(self):
        self.assertFalse(self.web.get("/api/company/AAA/calls").json()["key"])
        self.assertIn("key first", self.get().json()["detail"])
        self.add_key()
        listed = self.web.get("/api/company/AAA/calls").json()
        self.assertTrue(listed["key"])
        self.assertEqual(listed["newest"], "2026Q3")
        self.assertEqual(self.web.get("/api/company/AAA/calls/2026Q3").status_code, 404)
        self.assertEqual(self.asked, [])
        self.assertEqual(self.get().json()["parts"], [{"speaker": "Ann Lee", "title": "CEO", "text": "Sales grew."}, {"speaker": "Operator", "title": "", "text": "Thank you."}])
        self.assertEqual(self.get().json(), self.web.get("/api/company/AAA/calls/2026Q3").json())
        self.assertEqual(len(self.asked), 1)
        self.assertTrue(next(q for q in self.web.get("/api/company/AAA/calls").json()["quarters"] if q["quarter"] == "2026Q3")["saved"])
        self.web.delete("/api/transcript-key")
        self.assertEqual(self.get().status_code, 200)    # saved ones need no key

    def test_a_missing_one_is_asked_for_again_after_a_day(self):
        self.add_key()
        self.reply = {"transcript": []}
        for _ in range(2):
            self.assertIn("no transcript", self.get().json()["detail"])
        self.assertEqual(len(self.asked), 1)
        with closing(app.connect()) as con:
            con.execute("UPDATE call_transcripts SET fetched = fetched - 90000")
        self.reply = GOOD
        self.assertEqual(self.get().status_code, 200)

    def test_a_refusal_is_not_kept(self):
        self.add_key()
        self.reply = LIMIT
        self.assertEqual(self.get().status_code, 429)
        self.reply = GOOD
        self.assertEqual(self.get().status_code, 200)

    def test_the_key_never_comes_back(self):
        said = [self.add_key().text, self.web.put("/api/transcript-key", json={"key": f"{SECRET}!"}).text, self.web.put("/api/transcript-key", json={"key": [SECRET]}).text]
        with self.assertLogs("uvicorn.error") as logged:
            for self.reply in (LIMIT, {"Information": SECRET}, ValueError(SECRET), urllib.error.HTTPError(f"https://x/?apikey={SECRET}", 500, SECRET, {}, None)):
                said.append(self.get().text)
        self.reply = GOOD
        said += [self.get().text, self.web.get("/api/company/AAA/calls").text, *logged.output]
        for text in said:
            self.assertNotIn(SECRET, text)
        self.assertNotIn(SECRET.encode(), (self.folder / "trades.db").read_bytes())
        self.assertEqual(self.web.get("/api/export/saved.xlsx").content.count(SECRET.encode()), 0)

    def test_the_key_is_outside_the_app(self):
        with patch.object(calls, "KEY_FILE", calls.Path.home() / ".trading-terminal" / "alpha-vantage-key.txt"):
            self.assertNotIn(app.ROOT, calls.KEY_FILE.parents)
        self.add_key()
        self.assertEqual(calls.KEY_FILE.read_text(), SECRET)
        self.assertEqual(self.web.delete("/api/transcript-key").json(), {"key": False})
        self.assertFalse(calls.KEY_FILE.exists())

    def test_wrong_quarter(self):
        self.assertEqual(self.get("2009Q4").status_code, 400)
        self.assertEqual(self.get("2026Q5").status_code, 400)


if __name__ == "__main__":
    unittest.main()
