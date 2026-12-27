"""Checks of the correlation network's arithmetic on made-up prices. Run with: python -m unittest tests.test_market_network"""
import unittest
from unittest import mock

import numpy as np
import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.forecast import forecast
from backend.market import market_network as net
from backend.market.market_network import MARKET, VIX

DAYS = pd.bdate_range("2017-01-02", periods=2500)


def closes(values, days=DAYS):
    return pd.Series(np.asarray(values, float), days[:len(values)])


def made_up():
    """Prices where each sector shares its own moves, and bonds go against the market."""
    chance = np.random.default_rng(1)
    noise = lambda: chance.normal(0, 0.01, len(DAYS))
    path = lambda moves: closes(100 * np.exp(np.cumsum(moves)))
    market, shared = noise(), {sector: noise() for sector in net.SECTORS}
    found = {MARKET: path(market), VIX: closes(np.where(np.arange(len(DAYS)) % 100 < 25, 30, 12))}
    found.update({s: path(market + shared[sector] + noise()) for s, sector in net.STOCKS.items()})
    found.update({s: path(noise() - market) for s in net.BONDS})
    found.update({s: path(noise()) for s in net.COMMODITIES})
    return found


class Periods(unittest.TestCase):
    def test_big_falls(self):
        falls = net.big_falls(closes([100, 90, 95, 84, 101, 90, 102, 80]))
        self.assertEqual([(DAYS.get_loc(a), DAYS.get_loc(b)) for a, b, _ in falls], [(0, 3), (6, 7)])    # the last one hasn't recovered
        self.assertAlmostEqual(falls[0][2], -0.16)

    def test_stress_goes_by_the_day_before(self):
        market = closes(np.linspace(100, 200, 100))
        vix = closes([10.0] * 100)
        vix.iloc[50] = 40
        found = net.periods(market, vix)
        self.assertIn(DAYS[51], found["stress"]["days"])
        self.assertEqual(found["1y"]["days"][-1], DAYS[99])
        self.assertNotIn("calm", net.periods(market, None))


class Correlations(unittest.TestCase):
    def test_leaves_out_what_is_too_new(self):
        moves = pd.DataFrame({s: p for s, p in made_up().items()}).pct_change(fill_method=None)
        moves.loc[DAYS[:1500], "AAPL"] = np.nan
        corr, left_out = net.correlate(moves, DAYS[1:], ["AAPL", "MSFT", "NVDA"])
        self.assertEqual(left_out, ["AAPL"])
        self.assertAlmostEqual(corr.loc["MSFT", "NVDA"], np.corrcoef(moves["MSFT"][1:], moves["NVDA"][1:])[0, 1])

    def test_without_the_market_equals_correlating_what_is_left(self):
        moves = pd.DataFrame(made_up()).pct_change(fill_method=None).iloc[1:]
        corr, _ = net.correlate(moves, moves.index, ["AAPL", "MSFT", "TLT"])
        rest = {s: moves[s] - np.polyval(np.polyfit(moves[MARKET], moves[s], 1), moves[MARKET]) for s in ("AAPL", "TLT")}
        self.assertAlmostEqual(net.without_market(corr).loc["AAPL", "TLT"], np.corrcoef(rest["AAPL"], rest["TLT"])[0, 1])

    def test_average_counts_each_pair_once(self):
        self.assertAlmostEqual(net.average([[1, 0.2, 0.4], [0.2, 1, 0.6], [0.4, 0.6, 1]], True), 0.4)
        self.assertIsNone(net.average([[1]], True))


class Page(unittest.TestCase):
    def setUp(self):
        self.prices = made_up()
        app = FastAPI()
        app.include_router(net.network_router(lambda s: s.strip().upper()))
        self.client = TestClient(app)
        fetch = mock.patch.object(net.Prices, "fetch", lambda _: dict(self.prices))
        day = mock.patch.object(forecast, "finished_day", lambda: DAYS[-1])
        for patch in (fetch, day):
            patch.start()
            self.addCleanup(patch.stop)

    def test_sectors_stick_together(self):
        r = self.client.get("/api/network?market=false").json()
        self.assertEqual(len(r["nodes"]), len(net.NODES))
        self.assertEqual(len(r["matrix"]), len(r["nodes"]))
        for s in r["sectors"]:
            self.assertGreater(s["inside"], 0.35)
            self.assertLess(abs(s["outside"]), 0.1)

    def test_stress_table(self):
        self.prices.pop("DOW")
        r = self.client.get("/api/network/stress").json()
        self.assertEqual(r["companies"], len(net.STOCKS) - 1)
        self.assertEqual(r["columns"][:3], ["10y", "calm", "stress"])
        self.assertTrue(all(len(row["values"]) == len(r["columns"]) for row in r["rows"]))
        bonds = next(row for row in r["rows"] if row["group"] == "Bonds")
        self.assertLess(bonds["values"][0], -0.5)
        self.assertEqual(self.client.get("/api/network").json()["missing"], ["DOW"])

    def test_added_stocks(self):
        data = pd.DataFrame({"Close": self.prices["AAPL"]})
        with mock.patch.object(forecast, "load_with_currency", lambda s: (data, "JPY" if s == "7203.T" else "USD")), \
                mock.patch.object(net.xray, "facts_for", lambda s: {"name": "A <b> company", "fund": False, "sector": None}):
            r = self.client.get("/api/network?added=new,7203.T,aapl").json()
        self.assertEqual([n["symbol"] for n in r["nodes"] if n.get("added")], ["NEW"])
        self.assertEqual(list(r["refused"]), ["7203.T"])

    def test_refuses(self):
        self.assertEqual(self.client.get("/api/network?period=x").status_code, 400)
        self.assertEqual(self.client.get("/api/network?added=" + ",".join(f"A{i}" for i in range(16))).status_code, 400)
        self.prices.pop(MARKET)
        app = FastAPI()
        app.include_router(net.network_router(str.upper))
        self.assertEqual(TestClient(app).get("/api/network").status_code, 502)

    def test_works_without_the_vix(self):
        self.prices.pop(VIX)
        r = self.client.get("/api/network/stress").json()
        self.assertNotIn("stress", r["columns"])
        self.assertEqual(r["changed"], {"up": [], "down": []})


if __name__ == "__main__":
    unittest.main()
