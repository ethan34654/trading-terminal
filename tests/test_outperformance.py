"""Checks of why the account beat or trailed an index, on made-up numbers.

Run with: python -m unittest tests.test_outperformance
"""
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import app
from backend.common import currencies
from backend.portfolio import index_sectors
from backend.portfolio import outperformance
from backend.portfolio import portfolios
from backend.portfolio.performance import MARKET_TIME, compare

DAYS = [d.date().isoformat() for d in pd.bdate_range(end=pd.Timestamp.now(MARKET_TIME).tz_localize(None).normalize() - pd.offsets.BDay(1), periods=70)]
DATES = pd.DatetimeIndex(DAYS)
GROUPS = {"TEC": "Technology", "OIL": "Energy", "MAD": "Technology", "FND": outperformance.FUNDS}


def index(total, parts, returns):
    """An index of made-up sectors. parts and returns: {sector: one number for every day}"""
    after = DATES[1:]
    full = lambda values: pd.DataFrame({name: np.broadcast_to(v, len(after)) for name, v in values.items()}, after)
    return {"total": pd.Series(np.broadcast_to(total, len(after)), after), "parts": full(parts), "returns": full(returns), "currency": "USD", "sector_of": {}}


def past(trades, closes, start=1000.0, changes=(), dividends=(), short_dividends=()):
    return {"trades": trades, "closes": {k: list(zip(DAYS, v)) for k, v in closes.items()}, "start": start, "changes": list(changes),
            "dividends": list(dividends), "short_dividends": list(short_dividends), "first_trade": trades[0][0]}


def attribute(account, found, rate=lambda key, day: 1.0, shift=0.0, currency_of=lambda key: "USD"):
    walked = outperformance.follow(account, DAYS, rate)
    group_of = lambda key: GROUPS.get(key, outperformance.OTHER)
    effects, facts = outperformance.split(walked, found, np.broadcast_to(shift, len(DAYS) - 1), group_of, currency_of)
    return effects, facts, outperformance.report(DATES[1:], effects, facts, found, np.arange(len(DAYS) - 1))


class Effects(unittest.TestCase):
    def test_one_day_by_hand(self):
        flat = np.full(70, 10.0)
        tec, oil = flat.copy(), flat.copy()
        tec[5:], oil[5:] = 11.0, 9.5      # +10% and −5% on day 5
        total = np.zeros(69)
        total[4] = 0.02
        returns = {"Technology": np.where(np.arange(69) == 4, 0.06, 0), "Energy": np.where(np.arange(69) == 4, -0.02, 0)}
        account = past([(DAYS[1], "TEC", "buy", 60, 10.0), (DAYS[1], "OIL", "buy", 20, 10.0)], {"TEC": tec, "OIL": oil})
        found = attribute(account, index(total, {"Technology": 0.5, "Energy": 0.5}, returns))[2]
        e = found["effects"]
        # 60% technology, 20% energy, 20% cash. The account made 6% − 1% = 5%, and the index 2%
        self.assertAlmostEqual(found["yours"], 0.05)
        self.assertAlmostEqual(found["index"], 0.02)
        self.assertAlmostEqual(e["sectors"], (0.6 - 0.5) * (0.06 - 0.02) + (0.2 - 0.5) * (-0.02 - 0.02))
        self.assertAlmostEqual(e["picks"], 0.6 * (0.10 - 0.06) + 0.2 * (-0.05 + 0.02))
        self.assertAlmostEqual(e["cash"], -0.2 * 0.02)
        self.assertAlmostEqual(e["rest"], 0)
        self.assertAlmostEqual(sum(e.values()), 0.03)
        self.assertEqual([s["symbol"] for s in found["stocks"]], ["TEC", "OIL"])
        tech = next(s for s in found["sectors"] if s["name"] == "Technology")
        self.assertAlmostEqual(tech["return"], 0.10)
        self.assertAlmostEqual(tech["index_return"], 0.06)
        self.assertAlmostEqual(tech["added"], 0.06)

    def test_everything_adds_up_and_the_return_is_the_accounts(self):
        random = np.random.default_rng(1)
        walk = lambda size: 10 * np.cumprod(1 + random.normal(0, size, 70))
        trades = [(DAYS[1], "TEC", "buy", 30, 10.2), (DAYS[1], "MAD", "buy", 20, 9.9), (DAYS[9], "OIL", "buy", 10, 10.0), (DAYS[12], "short:OIL", "sell", 8, 10.1),
                  (DAYS[20], "TEC", "sell", 12, 10.4), (DAYS[33], "FND", "buy", 15, 9.0), (DAYS[40], "MAD", "sell", 20, 11.0), (DAYS[50], "short:OIL", "buy", 8, 9.7)]
        prices = {k: walk(0.02) for k in ("TEC", "OIL", "MAD", "FND", "short:OIL")}
        changes = [(DAYS[15], 400.0), (DAYS[30], -250.0), (DAYS[41], 90.0)]
        dividends = [{"date": DAYS[22], "symbol": "TEC", "amount": 6.0}]
        owed = [{"date": DAYS[25], "symbol": "OIL", "amount": -2.0}]
        account = past(trades, prices, changes=changes, dividends=dividends, short_dividends=owed)
        dollar = dict(zip(DAYS, np.cumprod(1 + random.normal(0, 0.01, 70))))
        rate = lambda key, day: dollar[day] if key == "MAD" else 1.0
        found = index(random.normal(0, 0.01, 69), {"Technology": 0.7, "Energy": 0.3}, {"Technology": random.normal(0, 0.012, 69), "Energy": random.normal(0, 0.012, 69)})
        effects, facts, answer = attribute(account, found, rate, random.normal(0, 0.005, 69), lambda key: "CAD" if key == "MAD" else "USD")
        points = compare(trades, account["closes"], [(d, 100.0) for d in DAYS], 1000.0, [(DAYS[22], 6.0), (DAYS[25], -2.0)], changes)
        self.assertAlmostEqual(answer["yours"], points[-1]["growth"] - 1)
        np.testing.assert_allclose(sum(effects.values()), facts["mine"] - facts["market"], atol=1e-12)    # each day
        self.assertAlmostEqual(sum(answer["effects"].values()), answer["yours"] - answer["index"])
        for period in answer["periods"]:
            self.assertAlmostEqual(sum(period["effects"].values()), period["yours"] - period["index"])
        self.assertAlmostEqual(sum(s["added"] for s in answer["sectors"]), answer["yours"])
        self.assertAlmostEqual(sum(s["from_sector"] or 0 for s in answer["sectors"]), answer["effects"]["sectors"])
        self.assertAlmostEqual(sum(s["effect"] for s in answer["stocks"]), answer["effects"]["picks"] + answer["effects"]["funds"])
        self.assertAlmostEqual(sum(c["effect"] for c in answer["currencies"]), answer["effects"]["currency"])

    def test_only_the_exchange_rate_moved(self):
        dollar = dict(zip(DAYS, np.linspace(1, 1.1, 70)))
        values = np.array(list(dollar.values()))
        account = past([(DAYS[1], "TEC", "buy", 50, 10 * dollar[DAYS[1]])], {"TEC": 10 * values})
        found = index(0.0, {"Technology": 1.0}, {"Technology": 0.0})
        e = attribute(account, found, lambda key, day: dollar[day], values[1:] / values[:-1] - 1)[2]
        self.assertLess(e["yours"], e["index"])    # half of it stayed in cash
        self.assertAlmostEqual(e["effects"]["currency"], e["yours"] - e["index"])
        self.assertAlmostEqual(e["index"], 0.1)

    def test_buying_well_during_the_day_is_timing(self):
        account = past([(DAYS[1], "TEC", "buy", 50, 8.0)], {"TEC": np.full(70, 10.0)})
        e = attribute(account, index(0.0, {"Technology": 1.0}, {"Technology": 0.0}))[2]["effects"]
        self.assertAlmostEqual(e["timing"], 0.1)
        self.assertAlmostEqual(sum(abs(v) for v in e.values()), 0.1)

    def test_an_account_without_money(self):
        account = past([(DAYS[1], "TEC", "buy", 1, 10.0), (DAYS[3], "TEC", "sell", 1, 10.0)], {"TEC": np.full(70, 10.0)}, changes=[(DAYS[5], -1000.0), (DAYS[30], 500.0)])
        found = attribute(account, index(0.001, {"Technology": 1.0}, {"Technology": 0.001}))[2]
        self.assertAlmostEqual(found["yours"], 0)
        self.assertAlmostEqual(sum(found["effects"].values()), -found["index"])

    def test_where_a_holding_belongs(self):
        fund = lambda sectors: {"fund": True, "sector": None, "sectors": sectors}
        yahoo = {"XLK": fund({"Technology": 0.99}), "VT": fund({"Technology": 0.3, "Energy": 0.1}), "AGG": fund({}), "NEW": {"fund": False, "sector": "Energy", "sectors": {}}, "GONE": None}
        with patch.object(outperformance, "facts_for", yahoo.get):
            group = outperformance.group_finder({"AAPL": "Technology"})
            self.assertEqual([group(k) for k in ("AAPL", "XLK", "VT", "AGG", "NEW", "GONE", "short:AAPL")],
                             ["Technology", "Technology", "Funds", "Funds", "Energy", "Unknown sector", "Short positions and options"])

    def test_periods(self):
        for n, first in ((30, "Week of"), (300, "2"), (900, "Q")):
            names = [name for name, _ in outperformance.pieces(pd.bdate_range("2024-01-02", periods=n))]
            self.assertIn(first, names[0])
            self.assertLess(len(names), 27)


class Lists(unittest.TestCase):
    TEXT = """\ufeffFund Holdings as of,"Dec 31, 2025"

Ticker,Name,Sector,Asset Class,Market Value,Exchange
"IVV","ISHARES CORE S&P 500 ETF","Financials","Equity","9,000","NYSE Arca"
"AAA","A CORP","Information Technology","Equity","1,000","NASDAQ"
"AAA","A CORP","Information Technology","Equity","500","NASDAQ"
"BRKB","BERKSHIRE HATHAWAY INC CLASS B","Financials","Equity","700","New York Stock Exchange Inc."
"RY","ROYAL BANK OF CANADA","Financials","Equity","300","Toronto Stock Exchange"
"USD","USD CASH","Cash and/or Derivatives","Cash","50","-"
"""

    def test_reading(self):
        self.assertEqual(index_sectors.read_list(self.TEXT), {("AAA", "Technology"): 1500, ("BRK-B", "Financial Services"): 700, ("RY.TO", "Financial Services"): 300})
        self.assertEqual(index_sectors.read_list('Fund Holdings as of,"-"\n'), {})

    def test_parts_follow_prices_until_the_next_list(self):
        days = pd.bdate_range("2025-01-01", periods=5)
        closes = pd.DataFrame({"A": [10, 20, 20, 20, 20.0], "B": [10, 10, 10, 5, 5.0], "GONE": [np.nan] * 5}, days)
        lists = [(days[0], {("A", "X"): 100, ("B", "Y"): 50, ("GONE", "Y"): 50}), (days[2], {("A", "X"): 10, ("B", "Y"): 30})]
        parts, returns, priced = index_sectors.daily_sectors(lists, closes)
        np.testing.assert_allclose(parts["X"].iloc[1:], [0.5, 2 / 3, 0.25, 0.4])
        np.testing.assert_allclose(returns["X"].iloc[1:], [1, 0, 0, 0])
        np.testing.assert_allclose(returns["Y"].iloc[1:], [0, 0, -0.5, 0])
        np.testing.assert_allclose(priced.iloc[1:3], [0.75, 250 / 300])


class Page(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(currencies.listed.clear)

        def download(symbol, period=None, adjust=True, start=None):
            currencies.learn(symbol, "USD")
            rise = {"TEC": 0.01, "^SP500TR": 0.001}[symbol]
            return pd.DataFrame({c: 10 * (1 + rise) ** np.arange(70) for c in ("Open", "High", "Low", "Close")}, DATES), [], []

        def sectors(name, days):
            after = days[1:]
            return {"total": pd.Series(0.001, after), "parts": pd.DataFrame({"Technology": 1.0}, after), "returns": pd.DataFrame({"Technology": 0.001}, after),
                    "sector_of": {"TEC": "Technology"}, "list_day": DAYS[0]}
        for change in (patch.object(app, "DB", Path(folder.name) / "trades.db"), patch.object(app, "download", download), patch.object(index_sectors, "sectors", sectors)):
            change.start()
            self.addCleanup(change.stop)
        self.web = TestClient(app.app)

    def test_the_answer(self):
        self.assertEqual(self.web.get("/api/outperformance").json()["days"], 0)
        with closing(app.connect()) as con:
            con.execute("INSERT INTO main.trades (portfolio, ts, symbol, side, qty, price, currency, local_price) VALUES (1, ?, 'TEC', 'buy', 5000, ?, 'USD', ?)", (f"{DAYS[10]} 16:00:00", 10 * 1.01 ** 10, 10 * 1.01 ** 10))
        found = self.web.get("/api/outperformance").json()
        self.assertEqual((found["days"], found["from"], found["to"]), (60, DAYS[9], DAYS[-1]))
        own = {p["time"]: p["growth"] for p in self.web.get("/api/performance").json()["points"]}
        self.assertAlmostEqual(found["yours"], own[DAYS[-1]] - 1)
        self.assertGreater(found["effects"]["picks"], 0)
        self.assertLess(found["effects"]["cash"], 0)
        self.assertLess(self.web.get("/api/outperformance?period=month").json()["days"], 24)
        self.assertEqual(self.web.get("/api/outperformance?benchmark=XXX").status_code, 400)
        self.assertEqual(self.web.get("/portfolio/outperformance.js").status_code, 200)


if __name__ == "__main__":
    unittest.main()
