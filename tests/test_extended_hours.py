"""Checks of prices before and after market hours, with made-up prices. Run with: python -m unittest tests.test_extended_hours"""
import unittest
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from backend import app as whole_app
from backend.common import yahoo
from backend.trade import candles
from backend.trade import extended_hours
from backend.trade import technical

client = TestClient(whole_app.app)
ZONE = "America/New_York"


def periods(days, close="16:00"):
    """As yfinance gives them. close: 13:00 on a half day."""
    at = lambda clock: pd.DatetimeIndex([f"{d} {clock}" for d in days], tz=ZONE)
    return pd.DataFrame({"pre_start": at("04:00"), "pre_end": at("09:30"), "start": at("09:30"), "end": at(close), "post_start": at(close), "post_end": at("20:00")},
                        index=pd.DatetimeIndex(days, tz=ZONE))


def prices(*parts):
    """parts: (first minute, how many, price), one after the other."""
    index = pd.DatetimeIndex([t for start, n, _ in parts for t in pd.date_range(start, periods=n, freq="1min", tz=ZONE)])
    close = np.array([p for _, n, p in parts for _ in range(n)], float)
    return pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close}, index=index)


DAY = "2026-12-22", "2026-12-23"
TWO_DAYS = [("2026-12-22 09:30", 390, 100), ("2026-12-22 16:00", 240, 110), ("2026-12-23 04:00", 330, 105), ("2026-12-23 09:30", 390, 108)]


class Marks(unittest.TestCase):
    def test_market_hours_and_the_rest(self):
        data = extended_hours.marked(prices(*TWO_DAYS), periods(DAY))
        inside = data[~data.outside]
        self.assertEqual((len(data), len(inside)), (1350, 780))
        self.assertEqual((f"{inside.index[0]:%H:%M}", f"{inside.index[-1]:%H:%M}"), ("09:30", "15:59"))

    def test_a_half_day_ends_earlier(self):
        data = extended_hours.marked(prices(("2026-12-24 09:30", 210, 100), ("2026-12-24 13:00", 60, 101)), periods(["2026-12-24"], "13:00"))
        self.assertEqual(int(data.outside.sum()), 60)

    def test_a_market_without_these_prices(self):
        hours = periods(DAY)[["start", "end"]]
        self.assertFalse(extended_hours.marked(prices(*TWO_DAYS), hours).outside.any())
        self.assertFalse(extended_hours.marked(prices(*TWO_DAYS), None).outside.any())


class LateTrades(unittest.TestCase):
    def after(self, *parts):
        return extended_hours.marked(prices(("2026-12-23 15:00", 60, 100), *parts), periods(["2026-12-23"]))

    def test_a_jump_and_straight_back_is_left_out(self):
        data = self.after(("2026-12-23 16:00", 60, 100), ("2026-12-23 17:00", 8, 94), ("2026-12-23 17:08", 60, 100.2))
        self.assertEqual((len(data), data.Close.min()), (180, 100))

    def test_a_reaction_to_earnings_stays(self):
        self.assertEqual(len(self.after(("2026-12-23 16:00", 5, 100), ("2026-12-23 16:05", 100, 112))), 165)

    def test_one_that_turns_around_over_a_few_minutes_stays(self):
        steps = [(f"2026-12-23 16:0{i}", 1, p) for i, p in enumerate([106, 105, 104, 103, 102, 101])]
        self.assertEqual(len(self.after(*steps, ("2026-12-23 16:06", 30, 100))), 96)

    def test_market_hours_are_left_alone(self):
        data = extended_hours.marked(prices(("2026-12-23 10:00", 30, 100), ("2026-12-23 10:30", 5, 90), ("2026-12-23 10:35", 30, 100)), periods(["2026-12-23"]))
        self.assertEqual(len(data), 65)

    def test_wicks(self):
        data = prices(("2026-12-23 10:00", 30, 100), ("2026-12-23 17:00", 30, 100))
        data.iloc[[10, 40], data.columns.get_loc("Low")] = 95
        data.iloc[45, data.columns.get_loc("High")] = 101
        data = extended_hours.marked(data, periods(["2026-12-23"]))
        self.assertEqual((data.Low.iloc[10], data.Low.iloc[40], data.High.iloc[45]), (95, 100, 101))


class Line(unittest.TestCase):
    def sessions(self, parts, closes=None, days=DAY):
        return extended_hours.sessions(extended_hours.marked(prices(*parts), periods(days)), closes or {})

    def test_each_is_compared_with_the_close_before_it(self):
        newest, older = self.sessions(TWO_DAYS, {"2026-12-22": 100, "2026-12-23": 108})
        self.assertEqual((newest["kind"], newest["day"], newest["price"], older["kind"]), ("before", "2026-12-23", 105, "after"))
        self.assertAlmostEqual(newest["change"], 0.05)
        self.assertAlmostEqual(older["change"], 0.10)
        self.assertEqual(older["time"], int(pd.Timestamp("2026-12-22 19:59", tz="UTC").timestamp()))

    def test_the_official_close_wins_over_the_last_candle(self):
        self.assertAlmostEqual(self.sessions(TWO_DAYS, {"2026-12-22": 100.5})[0]["change"], 105 / 100.5 - 1)

    def test_early_in_the_morning(self):
        found = self.sessions(TWO_DAYS[:2] + [("2026-12-23 04:00", 10, 104)])
        self.assertEqual([(s["kind"], s["day"]) for s in found], [("before", "2026-12-23"), ("after", "2026-12-22")])
        self.assertAlmostEqual(found[0]["change"], 0.04)


class Requests(unittest.TestCase):
    def setUp(self):
        candles.downloads.found.clear()
        patcher = patch.object(candles.yf, "Ticker")
        self.ticker = patcher.start().return_value
        self.addCleanup(patcher.stop)
        self.ticker.history_metadata = {"currency": "USD", "regularMarketPrice": 108.0, "tradingPeriods": periods(DAY)}
        self.ticker.history.return_value = prices(*TWO_DAYS)

    def test_the_chart_has_them_only_when_asked(self):
        found = client.get("/api/quote/MSFT?interval=1m&period=1d&outside=true").json()
        self.assertEqual((len(found["candles"]), sum("outside" in c for c in found["candles"]), found["price"]), (720, 330, 108))
        self.assertTrue(self.ticker.history.call_args.kwargs["prepost"])
        client.get("/api/quote/MSFT?interval=1m&period=1d")
        self.assertFalse(self.ticker.history.call_args.kwargs["prepost"])
        client.get("/api/quote/MSFT?interval=1h&period=5d&outside=true")
        self.assertFalse(self.ticker.history.call_args.kwargs["prepost"])

    def test_before_the_market_opens_the_evening_before_is_still_there(self):
        self.ticker.history.return_value = prices(*TWO_DAYS[:2], ("2026-12-23 04:00", 10, 104))
        found = client.get("/api/quote/MSFT?interval=1m&period=1d&outside=true").json()
        self.assertEqual(len(found["candles"]), 640)

    def test_the_analysis_uses_the_same_candles(self):
        with patch.object(technical, "remember", return_value=(None, None)):
            chart = client.get("/api/quote/MSFT?interval=1m&period=1d&outside=true").json()["candles"]
            days = client.get("/api/technical/MSFT?interval=1m&period=1d&outside=true").json()["days"]
        self.assertEqual([d["time"] for d in days], [c["time"] for c in chart])


class Watchlist(unittest.TestCase):
    def quote(self, state, **more):
        return extended_hours.outside_price({"symbol": "MSFT", "currency": "USD", "marketState": state, **more})

    def test_which_price_is_the_newest(self):
        after, before = {"postMarketPrice": 110, "postMarketChangePercent": 10}, {"preMarketPrice": 105, "preMarketChangePercent": 5}
        self.assertEqual(self.quote("POST", **after), {"kind": "after", "price": 110, "change": 0.1})
        self.assertEqual(self.quote("PRE", **after, **before)["kind"], "before")
        self.assertEqual(self.quote("PRE", **after)["kind"], "after")
        self.assertEqual(self.quote("CLOSED", **after)["kind"], "after")
        self.assertIsNone(self.quote("REGULAR", **after, **before))
        self.assertIsNone(self.quote("POST"))


class EmptiedClose(unittest.TestCase):
    """In the evening Yahoo empties today's close in the daily prices."""
    def ticker(self, at, plain=None):
        ticker = Mock(history_metadata={"regularMarketPrice": 108.0, "regularMarketTime": at})
        ticker.history.return_value = plain
        return ticker

    def table(self, *last):
        return pd.DataFrame([[99, 101, 98, 100], last], columns=["Open", "High", "Low", "Close"], index=pd.DatetimeIndex(DAY, tz=ZONE), dtype=float)

    def test_todays_price_fills_it(self):
        for at in (pd.Timestamp("2026-12-23 16:00", tz=ZONE), int(pd.Timestamp("2026-12-23 16:00", tz=ZONE).timestamp())):
            data = yahoo.with_todays_close(self.ticker(at), self.table(103, 109, 102, np.nan))
            self.assertEqual(data.iloc[-1].tolist(), [103, 109, 102, 108])

    def test_the_rest_of_the_day_comes_from_the_plain_prices(self):
        ticker = self.ticker(pd.Timestamp("2026-12-23 16:00", tz=ZONE), self.table(103, 109, 102, np.nan))
        self.assertEqual(yahoo.with_todays_close(ticker, self.table(*[np.nan] * 4)).iloc[-1].tolist(), [103, 109, 102, 108])

    def test_a_price_of_another_day_isnt_used(self):
        data = yahoo.with_todays_close(self.ticker(pd.Timestamp("2026-12-22 16:00", tz=ZONE)), self.table(103, 109, 102, np.nan))
        self.assertTrue(np.isnan(data.Close.iloc[-1]))

    def test_a_close_that_is_there_stays(self):
        self.assertEqual(yahoo.with_todays_close(self.ticker(None), self.table(103, 109, 102, 107)).Close.iloc[-1], 107)


if __name__ == "__main__":
    unittest.main()
