"""Checks of short candles, lines from the same start and seasonality, with made-up prices. Run with: python -m unittest tests.test_price_charts"""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from backend import app as whole_app
from backend.common import yahoo
from backend.trade import candles
from backend.trade import compare_chart
from backend.trade import seasonality
from backend.trade import technical

client = TestClient(whole_app.app)


def bars(closes, index):
    closes = np.asarray(closes, float)
    return pd.DataFrame({"Open": closes, "High": closes + 1, "Low": closes - 1, "Close": closes}, index=index)


def trading_minutes(days, size="1min", zone="America/New_York"):
    return pd.DatetimeIndex([t for d in days for t in pd.date_range(f"{d} 09:30", f"{d} 15:59", freq=size, tz=zone)])


class Short(unittest.TestCase):
    def setUp(self):
        candles.downloads.found.clear()
        patcher = patch.object(candles.yf, "Ticker")
        self.ticker = patcher.start().return_value
        self.addCleanup(patcher.stop)
        self.ticker.history_metadata = {"currency": "USD", "regularMarketPrice": 123.0}

    def send(self, days, size="1min"):
        index = trading_minutes(days, size)
        self.ticker.history.return_value = bars(100 + np.sin(np.arange(len(index)) / 7), index)

    def test_every_minute_of_a_day_is_kept(self):
        self.send(["2026-12-22", "2026-12-23"])
        found = client.get("/api/quote/MSFT?interval=1m&period=1d").json()
        self.assertEqual(len(found["candles"]), 390)
        self.assertEqual((found["price"], found["zone"]), (123, "New York"))
        # 9:30 in New York, written as if it were UTC
        self.assertEqual(found["candles"][0]["time"], int(pd.Timestamp("2026-12-23 09:30", tz="UTC").timestamp()))

    def test_days_are_trading_days(self):
        self.send(["2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"], "30min")
        data, _ = candles.short_candles("MSFT", "1m")
        self.assertEqual(f"{candles.within(data, '5d').index[0]:%Y-%m-%d}", "2026-12-18")
        self.assertEqual(len(candles.within(data, "7d")), len(data))    # fewer days than that

    def test_months_go_back_from_the_newest_candle(self):
        self.send([f"{d:%Y-%m-%d}" for d in pd.bdate_range("2026-01-05", "2026-12-23")], "60min")
        data, _ = candles.short_candles("MSFT", "1h")
        self.assertEqual(f"{candles.within(data, '1mo').index[0]:%Y-%m-%d}", "2026-11-23")

    def test_the_chart_and_its_analysis_share_one_download(self):
        self.send(["2026-12-22", "2026-12-23"])
        with patch.object(technical, "remember", return_value=(None, None)):
            client.get("/api/quote/MSFT?interval=1m&period=1d")
            found = client.get("/api/technical/MSFT?interval=1m&period=1d").json()
        self.assertEqual(self.ticker.history.call_count, 1)
        self.assertEqual(len(found["days"]), 390)
        self.assertIsNotNone(found["days"][0]["signal"])    # the day before is what the averages started with
        self.assertIsNone(found["levels"])

    def test_pence_become_pounds(self):
        self.send(["2026-12-23"])
        self.ticker.history_metadata = {"currency": "GBp", "regularMarketPrice": 127.0}
        found = client.get("/api/quote/VOD.L?interval=1m&period=1d").json()
        self.assertEqual((found["price"], found["currency"], found["candles"][0]["close"]), (1.27, "GBP", 1))

    def test_a_range_that_yahoo_doesnt_have_is_refused(self):
        for query in ("interval=1m&period=1y", "interval=1h&period=5y", "interval=1d&period=1d", "interval=5m&period=1d"):
            self.assertEqual(client.get(f"/api/quote/MSFT?{query}").status_code, 400)
            self.assertEqual(client.get(f"/api/technical/MSFT?{query}").status_code, 400)

    def test_no_prices(self):
        self.ticker.history.return_value = pd.DataFrame()
        self.assertEqual(client.get("/api/quote/MSFT?interval=1h&period=1mo").status_code, 404)
        self.ticker.history.side_effect = OSError
        self.assertEqual(client.get("/api/quote/MSFT?interval=1h&period=6mo").status_code, 502)

    def test_daily_prices_still_have_each_day_once(self):
        index = pd.DatetimeIndex(["2026-12-23 00:00", "2026-12-23 15:59"], tz="America/New_York")
        self.assertEqual(len(yahoo.sound(bars([10, 12], index))), 1)
        self.assertEqual(len(yahoo.sound(bars([10, 12], index), daily=False)), 2)

    def test_levels_are_sorted_by_the_newest_price(self):
        days = pd.bdate_range("2026-01-05", periods=200)
        data = bars(100 + 10 * np.sin(np.arange(200) / 8), days)
        kinds = {l["kind"] for l in technical.daily_levels(data, "2026-01-05", now=150)}
        self.assertEqual(kinds, {"support"})


class Compare(unittest.TestCase):
    def ask(self, found, query, now="2026-12-23"):
        with patch.object(compare_chart, "finished_closes", side_effect=lambda s, start: found.get(s)), \
                patch.object(compare_chart, "today", return_value=pd.Timestamp(now)):
            return client.get(f"/api/compare-chart?{query}")

    def closes(self, start, values):
        return pd.Series(np.asarray(values, float), index=pd.bdate_range(start, periods=len(values)))

    def test_all_start_at_zero_on_the_last_day_before_the_range(self):
        found = {"AAA": self.closes("2026-11-16", range(100, 126)), "^GSPC": self.closes("2026-11-16", range(200, 252, 2))}
        r = self.ask(found, "symbols=aaa,^GSPC&period=1mo").json()
        self.assertEqual(r["times"][0], "2026-11-23")
        self.assertEqual((r["lines"]["AAA"][0], r["lines"]["^GSPC"][0]), (0, 0))
        self.assertAlmostEqual(r["rows"]["AAA"]["return"], 125 / 105 - 1)
        self.assertEqual((r["without_dividends"], r["since"]), (["^GSPC"], {}))

    def test_a_newer_stock_moves_the_start_for_all(self):
        found = {"OLD": self.closes("2025-12-01", range(100, 370)), "NEW": self.closes("2026-10-01", [50] * 30 + [75] * 28)}
        r = self.ask(found, "symbols=OLD,NEW&period=1y").json()
        self.assertEqual((r["times"][0], r["since"]), ("2026-10-01", {"NEW": "Oct 1, 2026"}))
        self.assertAlmostEqual(r["rows"]["NEW"]["return"], 0.5)

    def test_a_closed_market_keeps_its_last_price(self):
        a, b = self.closes("2026-12-14", [10, 11, 12]), self.closes("2026-12-14", [10, 20, 30]).drop(pd.Timestamp("2026-12-15"))
        self.assertEqual(compare_chart.together({"A": a, "B": b}, pd.Timestamp("2026-12-14")).B.tolist(), [0, 0, 2])

    def test_drop_and_yearly_return(self):
        line = pd.Series([0, 1, 0, 3], index=pd.to_datetime(["2022-12-23", "2023-12-23", "2024-12-23", "2026-12-23"]))
        x = compare_chart.numbers(line)
        self.assertAlmostEqual(x["drop"], -0.5)
        self.assertAlmostEqual(x["per_year"], 4 ** 0.25 - 1, 3)

    def test_what_cant_be_compared(self):
        good = {"AAA": self.closes("2026-11-16", range(100, 126))}
        self.assertEqual(self.ask(good, "symbols=AAA,BAD&period=1mo").json()["missing"], ["BAD"])
        self.assertEqual(self.ask({}, "symbols=BAD").status_code, 502)
        self.assertEqual(self.ask(good, "symbols=^NOPE").status_code, 400)
        self.assertEqual(self.ask(good, "symbols=A,B,C,D,E,F,G").status_code, 400)


class Months(unittest.TestCase):
    def ask(self, closes, years=20, now="2026-12-23"):
        with patch.object(seasonality, "finished_closes", return_value=closes), patch.object(seasonality, "today", return_value=pd.Timestamp(now)):
            return client.get(f"/api/seasonality/AAA?years={years}")

    def closes(self, moves, start, last):
        """Prices that change once a month. moves: {month number: its return}, and 0 for the others."""
        days = pd.bdate_range(start, last)
        first = days.to_series().dt.month.diff().fillna(0) != 0
        return pd.Series(np.cumprod([1 + moves.get(d.month, 0) if new else 1 for d, new in zip(days, first)]), index=days)

    def test_each_month_gets_its_own_return(self):
        r = self.ask(self.closes({4: 0.1, 9: -0.05}, "2006-11-01", "2026-12-22")).json()
        april, september = r["months"][3], r["months"][8]
        self.assertAlmostEqual(april["median"], 0.1)
        self.assertAlmostEqual(september["average"], -0.05)
        self.assertEqual((april["years"], april["up"], september["up"]), (20, 20, 0))
        self.assertEqual({m["years"] for m in r["months"]}, {20})
        self.assertLess(r["luck"], 0.001)

    def test_the_month_that_isnt_over_stays_out(self):
        r = self.ask(self.closes({12: 0.5}, "2020-01-01", "2026-12-22")).json()
        self.assertEqual((r["to"], r["running"]["month"], r["months"][11]["years"]), ("2026-11-30", 12, 6))
        self.assertAlmostEqual(r["running"]["move"], 0.5)

    def test_a_month_that_ends_in_a_weekend_is_over_on_friday(self):
        moves, running = seasonality.by_month(self.closes({}, "2025-01-01", "2026-05-29"))
        self.assertEqual((f"{moves.index[-1]:%Y-%m}", running), ("2026-05", None))

    def test_a_shorter_choice_uses_fewer_years(self):
        r = self.ask(self.closes({}, "2000-01-03", "2026-12-22"), 5).json()
        self.assertEqual({m["years"] for m in r["months"]}, {5})
        self.assertIsNone(r["luck"])    # only 4 whole calendar years

    def test_random_months_look_like_luck(self):
        rng = np.random.default_rng(1)
        chances = [seasonality.luck(pd.DataFrame(rng.normal(0.01, 0.06, (20, 12)))) for _ in range(300)]
        self.assertAlmostEqual(np.mean(np.array(chances) < 0.05), 0.05, delta=0.03)

    def test_too_few_months(self):
        self.assertEqual(self.ask(self.closes({}, "2026-03-02", "2026-12-22")).status_code, 400)
        self.assertEqual(self.ask(None).status_code, 502)
        self.assertEqual(self.ask(None, 7).status_code, 400)


if __name__ == "__main__":
    unittest.main()
