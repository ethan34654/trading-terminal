"""Checks of the world indexes and the sector rotation on made-up prices. Run with: python -m unittest tests.test_world_rotation"""
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.common.yahoo import Together
from backend.market import market
from backend.market import rotation
from backend.market import world

TOKYO = 9 * 3600


def at(day, hour, ahead=TOKYO):
    """A moment on the clock of an exchange, in seconds."""
    return (datetime.fromisoformat(day).replace(tzinfo=timezone.utc) + timedelta(hours=hour)).timestamp() - ahead


def quoted(price=110, move=1.0, when=None, **more):
    return {"regularMarketPrice": price, "regularMarketChangePercent": move, "regularMarketTime": when or at("2026-12-24", 10),
            "gmtOffSetMilliseconds": TOKYO * 1000, "marketState": "REGULAR", **more}


def past(first="2025-12-01", last="2026-12-24", price=100):
    return [(at(f"{d:%Y-%m-%d}", 9), price) for d in pd.bdate_range(first, last)]


class Indexes(unittest.TestCase):
    def row(self, q, closes):
        return world.index_row("^N225", "Nikkei 225", "Japan", q, closes)

    def test_the_day_is_that_of_the_exchange(self):
        row = self.row(quoted(), past())    # 10:00 in Tokyo is still the evening before in New York
        self.assertEqual((row["date"], row["open"]), ("2026-12-24", True))
        self.assertAlmostEqual(row["year"], 0.10)
        self.assertAlmostEqual(row["ytd"], 0.10)

    def test_a_missing_close_doesnt_make_the_day_two_days_long(self):
        closes = [(t, None if t >= at("2026-12-23", 0) else c) for t, c in past()]
        row = self.row(quoted(move=0.7), closes)
        self.assertAlmostEqual(row["day"], 0.007)
        self.assertAlmostEqual(row["week"], 0.10)

    def test_the_line_ends_at_the_latest_price(self):
        row = self.row(quoted(), past())
        self.assertEqual(len(row["line"]), world.POINTS)
        self.assertEqual((row["line"][0], row["line"][-1]), (100, 110))

    def test_without_past_prices_only_the_day_is_left(self):
        row = self.row(quoted(), [])
        self.assertAlmostEqual(row["day"], 0.01)
        self.assertEqual((row["month"], row["year"], row["line"]), (None, None, []))
        self.assertIsNone(self.row({}, past()))

    def test_the_answer(self):
        app = FastAPI()
        app.include_router(world.router)
        quotes = {s: quoted() for s in world.SYMBOLS if s != "^STI"}
        with mock.patch.object(world, "answers", Together(60)), mock.patch.object(world, "fetch_quotes", return_value=quotes), \
                mock.patch.object(world, "fetch_past", side_effect=[{s: past() for s in world.SYMBOLS[:20]}, OSError("refused")]):
            r = TestClient(app).get("/api/world").json()
        self.assertEqual([len(g["indexes"]) for g in r["regions"]], [7, 8, 7])
        self.assertEqual((r["missing"], r["failed"]), (["Straits Times"], True))

    def test_no_prices_at_all_is_an_error(self):
        app = FastAPI()
        app.include_router(world.router)
        with mock.patch.object(world, "answers", Together(60)), mock.patch.object(world, "fetch_quotes", return_value={}), mock.patch.object(world, "fetch_past", return_value={}):
            self.assertEqual(TestClient(app).get("/api/world").status_code, 502)


class EveningGap(unittest.TestCase):
    """After trading outside market hours ends, Yahoo empties the close of the day that just ended."""
    def test_sector_funds_end_on_the_day_that_just_ended(self):
        days = pd.DatetimeIndex(["2026-12-22", "2026-12-23"], tz="America/New_York")
        prices = pd.DataFrame({c: [100.0, float("nan")] for c in ("Open", "High", "Low", "Close", "Adj Close")}, index=days)
        ticker = mock.Mock(history_metadata={"regularMarketPrice": 104.0, "regularMarketTime": pd.Timestamp("2026-12-23 16:00", tz="America/New_York")})
        ticker.history.return_value = prices
        with mock.patch.object(market.yf, "Ticker", return_value=ticker):
            found = market.fetch_prices("XLK")
        self.assertEqual(found["close"], {"2026-12-22": 100.0, "2026-12-23": 104.0})
        self.assertEqual(found["total"]["2026-12-23"], 104.0)

    def test_companies_end_at_the_price_of_the_list(self):
        stock = {"date": "2026-12-23", "price": 104.0}
        wanted = {"2026-12-22": 100.0, "2026-12-23": 104.0}
        self.assertEqual(market.with_latest({"2026-12-22": 100.0}, stock), wanted)
        self.assertEqual(market.with_latest({"2026-12-22": 100.0, "2026-12-23": 103.9}, stock), wanted)


def closes(change, days=520):
    """Prices that are 100, and move by change(days before the last one)."""
    dates = pd.bdate_range(end="2026-12-23", periods=days)
    return {f"{d:%Y-%m-%d}": 100 * change(days - 1 - i) for i, d in enumerate(dates)}


class Rotation(unittest.TestCase):
    def test_the_four_groups(self):
        flat = closes(lambda back: 1)
        early, late = lambda back: back < 40, lambda back: back < 10    # moves inside the 3 months, and inside the last month too
        made = {"up": lambda b: 1 + 0.1 * late(b), "fading": lambda b: 1 + 0.2 * early(b) - 0.05 * late(b),
                "down": lambda b: 1 - 0.1 * late(b), "turning": lambda b: 1 - 0.2 * early(b) + 0.05 * late(b)}
        rows = rotation.rotation({name: ("X", closes(change)) for name, change in made.items()}, flat)["quarter"]
        self.assertEqual({r["name"]: r["trail"][-1]["group"] for r in rows}, {"up": "leading", "fading": "weakening", "down": "lagging", "turning": "improving"})
        self.assertEqual([r["name"] for r in rows], ["fading", "up", "down", "turning"])

    def test_it_agrees_with_the_table_of_sectors(self):
        sector, index = closes(lambda b: 1 + b % 7 / 50), closes(lambda b: 1 + b % 11 / 90)
        found = rotation.rotation({"Energy": ("XLE", sector)}, index)
        a, b = market.changes(sector), market.changes(index)
        for view, ahead, lately in (("quarter", "quarter", "month"), ("year", "year", "quarter")):
            last = found[view][0]["trail"][-1]
            self.assertAlmostEqual(last["ahead"], a[ahead] - b[ahead])
            self.assertAlmostEqual(last["lately"], a[lately] - b[lately])

    def test_the_trail_has_one_place_a_week(self):
        found = rotation.rotation({"Energy": ("XLE", closes(lambda b: 1))}, closes(lambda b: 1))["quarter"][0]["trail"]
        self.assertEqual([p["date"] for p in found][-2:], ["2026-12-16", "2026-12-23"])
        self.assertEqual(len(found), rotation.TRAIL_WEEKS + 1)

    def test_too_little_history(self):
        short = closes(lambda b: 1, 80)
        self.assertEqual(rotation.rotation({"Energy": ("XLE", short)}, short)["year"], [])
        self.assertIsNone(market.sector_rotation({}))


if __name__ == "__main__":
    unittest.main()
