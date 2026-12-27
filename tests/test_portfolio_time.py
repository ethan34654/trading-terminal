"""Checks of the account by minute, hour and day, on made-up prices.

Run with: python -m unittest tests.test_portfolio_time
"""
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import app
from backend.common import currencies
from backend.portfolio import benchmarks
from backend.portfolio import performance
from backend.portfolio import portfolio_time
from backend.trade import candles

DAYS = ["2026-03-09", "2026-03-10", "2026-03-11"]    # in New York's summer time, 4 hours behind UTC
CLOSES = {"AAA": [10.0, 12.0, 13.0], "CAN.TO": [20.0, 20.0, 22.0], "^SP500TR": [100.0, 110.0, 121.0]}


def minutes(prices, currency="USD"):
    """Four 1-minute candles a day from 9:30. prices: their closes, day after day."""
    times = [pd.Timestamp(f"{day} 09:3{n}", tz="America/New_York") for day in DAYS for n in range(4)]
    return pd.DataFrame({c: prices for c in ("Open", "High", "Low", "Close")}, index=pd.DatetimeIndex(times), dtype=float), prices[-1]


class OverTime(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.hours = [(pd.Timestamp(f"{day} 09:30", tz="America/New_York"), pd.Timestamp(f"{day} 09:34", tz="America/New_York")) for day in DAYS]
        self.candles = {"AAA": minutes([9, 9, 9, 9.9, 11, 11, 11, 11.9, 12, 14, 13, 12.9]), "CAN.TO": minutes([20] * 8 + [21, 21, 21, 22])}

        def download(symbol, period=None, adjust=True, start=None):
            if symbol not in CLOSES:
                raise HTTPException(404, f"No data for {symbol}")
            currencies.learn(symbol, "CAD" if symbol == "CAN.TO" else "USD")
            days = [d for d in DAYS if not start or d >= start]
            prices = CLOSES[symbol][-len(days):]
            return pd.DataFrame({c: prices for c in ("Open", "High", "Low", "Close")}, index=pd.to_datetime(days)), [], []

        def short_candles(symbol, interval, outside=False):
            if symbol not in self.candles:
                raise HTTPException(502, "Price data unavailable")
            return self.candles[symbol]

        currencies.kept.clear()
        self.addCleanup(currencies.kept.clear)
        self.addCleanup(currencies.listed.clear)
        for change in (patch.object(app, "DB", Path(folder.name) / "trades.db"), patch.object(app, "download", download), patch.object(candles, "short_candles", short_candles), patch.object(candles, "market_hours", lambda interval: self.hours),
                       patch.object(currencies, "download", lambda currency, start: (DAYS, [1.25, 1.25, 1.0]))):
            change.start()
            self.addCleanup(change.stop)
        self.web = TestClient(app.app)

    def write(self, *rows, table="trades"):
        with closing(app.connect()) as con:
            for row in rows:
                if table == "trades":
                    con.execute("INSERT INTO main.trades (portfolio, ts, symbol, side, qty, price, currency, local_price) VALUES (1, ?, ?, ?, ?, ?, 'USD', ?)", (*row, row[-1]))
                else:
                    con.execute("INSERT INTO main.cash_changes (portfolio, ts, amount) VALUES (1, ?, ?)", row)

    def get(self, size, period):
        reply = self.web.get(f"/api/portfolio-time?size={size}&period={period}")
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def test_nothing_before_the_first_trade(self):
        for size, period in (("1m", "1d"), ("1d", "all")):
            found = self.get(size, period)
            self.assertEqual((found["first_trade"], found["points"]), (None, []))
        self.assertEqual(self.web.get("/api/portfolio-time?size=1m&period=1y").status_code, 400)

    def test_a_trade_counts_from_its_minute(self):
        self.write(("2026-03-10 13:31:30", "AAA", "buy", 1000, 11.0))    # 9:31:30 in New York
        found = self.get("1m", "5d")
        self.assertEqual(found["base"], 100000)
        self.assertEqual([candles.seconds(pd.Timestamp("2026-03-10 09:32", tz="America/New_York")), 100000], [found["points"][0][k] for k in ("time", "value")])
        # Each day ends at its official close and not at the last candle
        self.assertEqual([p["value"] for p in found["points"]], [100000, 100000, 101000, 101000, 103000, 102000, 102000])

    def test_a_day_starts_from_the_close_before_it_and_ends_at_the_total(self):
        self.write(("2026-03-09 15:00:00", "AAA", "buy", 1000, 10.0))
        found, total = self.get("1m", "1d"), self.web.get("/api/portfolio").json()
        self.assertEqual(found["base"], 102000)
        self.assertEqual([p["gain"] for p in found["points"]], [0, 2000, 1000, 1000])
        self.assertAlmostEqual(found["points"][-1]["growth"], 103 / 102)
        self.assertEqual((found["points"][-1]["value"], found["points"][-1]["gain"]), (total["total"], total["today"]["amount"]))

    def test_a_stock_that_trades_a_little_longer_still_ends_at_its_close(self):
        data, price = self.candles["AAA"]
        late = data.tail(1).set_axis(data.index[-1:] + pd.Timedelta(minutes=5))
        self.candles["AAA"] = pd.concat([data, late * 2]), price
        self.write(("2026-03-09 15:00:00", "AAA", "buy", 1000, 10.0))
        self.assertEqual(self.get("1m", "1d")["points"][-1]["value"], 103000)

    def test_minutes_that_yahoo_lacks_before_the_close(self):
        self.hours = [(opened, closed + pd.Timedelta(minutes=6)) for opened, closed in self.hours]
        self.write(("2026-03-09 15:00:00", "AAA", "buy", 1000, 10.0))
        found = self.get("1m", "1d")
        self.assertEqual([p["value"] for p in found["points"]], [102000, 104000, 103000, *[102900] * 6, 103000])    # the last price it knows, then the close
        clock = lambda text: candles.seconds(pd.Timestamp(f"2026-03-11 {text}", tz="America/New_York"))
        self.assertEqual(found["gap"], {"symbols": ["AAA"], "since": clock("09:34"), "until": clock("09:40")})
        self.assertEqual(found["points"][-1]["time"], clock("09:40"))

    def test_hours_end_with_the_day_and_with_now(self):
        day = [(pd.Timestamp("2026-12-24 09:30", tz="America/New_York"), pd.Timestamp("2026-12-24 13:00", tz="America/New_York"))]
        times = lambda now: [pd.Timestamp(t, unit="s").strftime("%H:%M") for t, *_ in portfolio_time.ticks(day, 3600, pd.Timestamp(f"2026-12-24 {now}", tz="America/New_York").timestamp())]
        self.assertEqual(times("20:00"), ["10:30", "11:30", "12:30", "13:00"])
        self.assertEqual(times("11:42:30"), ["10:30", "11:30", "11:42"])
        self.assertEqual(times("09:30:20"), [])

    def test_compared_with_the_minute_the_hour_and_the_day_before(self):
        self.write(("2026-03-09 15:00:00", "AAA", "buy", 1000, 10.0))
        self.write(("2026-03-11 13:33:10", 5000), table="cash")
        for size, period in (("1m", "1d"), ("1m", "5d"), ("1d", "all")):    # the same, whatever the graph shows
            found = self.get(size, period)["compared"]
            self.assertEqual({k: round(v["gain"], 6) for k, v in found.items()}, {"minute": 0, "hour": 1000, "day": 1000, "all": 3000})
            self.assertAlmostEqual(found["minute"]["part"], 0)

    def test_added_and_withdrawn_cash_is_no_gain(self):
        self.write(("2026-03-09 15:00:00", "AAA", "buy", 1000, 10.0))
        self.write(("2026-03-11 13:31:10", 5000), ("2026-03-11 13:32:10", -2000), table="cash")
        points = self.get("1m", "1d")["points"]
        self.assertEqual([p["value"] for p in points], [102000, 109000, 106000, 106000])
        self.assertEqual([p["gain"] for p in points], [0, 2000, 1000, 1000])
        self.assertAlmostEqual(points[1]["growth"], 109 / 107)

    def test_by_day_it_has_the_numbers_of_the_daily_graph(self):
        self.write(("2026-03-10 13:31:30", "AAA", "buy", 1000, 11.0))
        self.write(("2026-03-11 14:00:00", 500), table="cash")
        points, daily = self.get("1d", "all")["points"], self.web.get("/api/performance").json()["points"]
        self.assertEqual([(p["time"], p["value"], p["growth"]) for p in points], [(p["time"], p["account"], p["growth"]) for p in daily])
        self.assertEqual([p["gain"] for p in points], [0, 1000, 2000])

    def test_another_currency_and_a_stock_without_short_prices(self):
        self.write(("2026-03-09 15:00:00", "CAN.TO", "buy", 100, 16.0), ("2026-03-09 15:00:00", "AAA", "buy", 100, 10.0))
        del self.candles["AAA"]
        found = self.get("1m", "1d")
        self.assertEqual((found["daily_only"], found["abroad"]), (["AAA"], True))
        # 100 × 21 Canadian dollars at the day's rate of 1, and AAA at the close before until the day ends
        self.assertEqual([p["value"] for p in found["points"]], [97400 + 2100 + 1200] * 3 + [97400 + 2200 + 1300])

    def test_a_short_position_moves_the_other_way(self):
        with closing(app.connect()) as con:
            con.execute("INSERT INTO main.short_trades (portfolio, ts, symbol, side, qty, price, currency, local_price, note) VALUES (1, '2026-03-09 15:00:00', 'AAA', 'short', 100, 10, 'USD', 10, '')")
        found = self.get("1m", "1d")
        self.assertEqual([found["base"], *(p["value"] for p in found["points"])], [99800, 99800, 99600, 99700, 99700])


class SameMoney(unittest.TestCase):
    def test_cash_goes_in_and_out_of_the_fund_too(self):
        points = [{"account": 1000, "changed": 0, "early": 0}, {"changed": 500, "early": 500}, {"changed": -300, "early": 0}]
        self.assertEqual(performance.same_money(points, [10, 20, 10]), [1000, 3000, 1200])

    def test_a_benchmark_has_its_worth_and_what_it_earned(self):
        points = performance.compare([("2026-03-10", "A", "buy", 10, 10.0)], {"A": [("2026-03-10", 11.0), ("2026-03-11", 12.0)]},
                                     list(zip(DAYS, [100.0, 110.0, 121.0])), 1000, changes=[("2026-03-11", 500)])
        prices = {"SPY": pd.Series([100.0, 110.0, 121.0], pd.DatetimeIndex(DAYS))}
        with patch.object(benchmarks, "fund_prices", lambda *a: prices), patch.object(benchmarks.short_rate, "over", lambda *a: {"risk_free": 0.0}):
            found = benchmarks.against_funds(points, ["SPY"])
        self.assertEqual(found["worth"]["SPY"], [p["sp500"] for p in points])    # the same index, so the same numbers as the other graph
        self.assertAlmostEqual(found["rows"]["SPY"]["earned"], 100 + 1600 * 0.1)
        self.assertAlmostEqual(found["rows"]["account"]["earned"], 20)


if __name__ == "__main__":
    unittest.main()
