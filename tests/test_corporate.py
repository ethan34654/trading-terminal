"""Checks of mergers, spin-offs, dividends and earnings reactions on made-up numbers. Run with: python -m unittest tests.test_corporate"""
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import app
from backend.portfolio.corporate_actions import filing_actions, flow_actions, split_actions
from backend.portfolio.holding_changes import looks_odd
from backend.portfolio.performance import MARKET_TIME
from backend.portfolio.splits import in_todays_shares, restate
from backend.research.dividend_center import growth_rate, payout_rows, project, record, sustainability
from backend.research.reactions import measure

DAYS = [d.date().isoformat() for d in pd.bdate_range("2026-01-05", "2026-03-31")]
DEAL = "2026-02-02"


def prices(before, after=None, end=None):
    """One price before the deal day and one from it on, or none from it on if after is 0."""
    return [(d, float(before if d < DEAL or after is None else after)) for d in DAYS if not (after == 0 and d >= DEAL)]


class Account(unittest.TestCase):
    """The whole app with made-up prices and an empty trades.db."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.market = {}    # symbol -> (closes, splits, dividends)

        def download(symbol, period=None, adjust=True, start=None):
            closes, splits, dividends = self.market.get(symbol, ([], [], []))
            if not closes:
                raise HTTPException(404, f"No data for {symbol}")
            return pd.DataFrame({"Close": [c for _, c in closes]}, index=pd.to_datetime([d for d, _ in closes])), splits, dividends

        for change in (patch.object(app, "DB", Path(folder.name) / "trades.db"), patch.object(app, "download", download)):
            change.start()
            self.addCleanup(change.stop)
        self.web = TestClient(app.app)

    def trade(self, day, symbol, side, qty, price):
        con = app.connect()
        con.execute("INSERT INTO main.trades (ts, symbol, side, qty, price) VALUES (?, ?, ?, ?, ?)", (f"{day} 16:00:00", symbol, side, qty, price))
        con.close()

    def saved(self):
        con = app.connect()
        rows = con.execute("SELECT * FROM trades").fetchall()
        con.close()
        return rows

    def record(self, **change):
        return self.web.post("/api/holding-changes", json={"date": DEAL, **change})

    def portfolio(self):
        reply = self.web.get("/api/portfolio")
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def holding(self, symbol):
        return next((h for h in self.portfolio()["holdings"] if h["symbol"] == symbol), None)


class Mergers(Account):
    def test_cash_deal_repairs_an_account_without_prices(self):
        self.market["OLD"] = prices(50, 0), [], []
        self.trade("2026-01-12", "OLD", "buy", 100, 40)
        before = self.saved()
        self.market["OLD"] = [], [], []    # what Yahoo gives for a stock that was bought
        self.assertEqual(self.web.get("/api/portfolio").status_code, 404)
        self.assertEqual(self.web.get("/api/holding-changes").json()["hints"], [{"kind": "merger", "symbol": "OLD", "date": None}])
        reply = self.record(kind="merger", symbol="old", cash=55)
        self.assertEqual(reply.status_code, 200, reply.text)
        p = self.portfolio()
        self.assertEqual(p["holdings"], [])
        self.assertAlmostEqual(p["cash"], 100000 + 1500)
        self.assertAlmostEqual(p["realized"], 1500)
        self.assertEqual(self.saved(), before)
        self.web.delete(f"/api/holding-changes/{reply.json()['id']}")
        self.assertEqual(self.web.get("/api/portfolio").status_code, 404)

    def test_prices_loaded_before_the_record_are_not_used(self):
        self.market.update(OLD=(prices(50, 0), [], []), NEW=(prices(100, 100), [], []))
        self.trade("2026-01-12", "OLD", "buy", 100, 40)
        early = app.load_traded()[1]
        self.record(kind="merger", symbol="OLD", new_symbol="NEW", new_shares=1, per_shares=2)
        con = app.connect()
        with self.assertRaises(HTTPException):
            app.account(con, *early)
        con.close()

    def test_share_deal_keeps_the_cost_and_pays_the_leftover_part(self):
        self.market.update(OLD=(prices(50, 0), [], []), NEW=(prices(100, 100), [], [("2026-03-02", 1.0)]))
        self.trade("2026-01-12", "OLD", "buy", 101, 40)
        self.assertEqual(self.record(kind="merger", symbol="OLD", new_symbol="NEW", new_shares=1, per_shares=2).status_code, 200)
        p, held = self.portfolio(), self.holding("NEW")
        self.assertEqual(held["qty"], 50)
        self.assertAlmostEqual(held["avg"], 80)                        # 40 for half a new share
        self.assertAlmostEqual(p["realized"], 0.5 * (100 - 80))
        self.assertAlmostEqual(p["cash"], 100000 - 4040 + 50 + 50)     # the half share, and the dividend on 50 new shares
        self.assertAlmostEqual(p["total"], p["cash"] + 5000)
        self.assertAlmostEqual(p["bought"], 4040)                      # the swap isn't money spent
        self.assertAlmostEqual(p["sold"], 50)
        rows = {r["symbol"]: r["profit"] for r in self.web.get("/api/attribution").json()["stocks"]}
        self.assertAlmostEqual(sum(rows.values()), p["return"])
        self.assertAlmostEqual(rows["OLD"], 0)

    def test_cash_and_shares(self):
        self.market.update(OLD=(prices(50, 0), [], []), NEW=(prices(100, 100), [], []))
        self.trade("2026-01-12", "OLD", "buy", 100, 40)
        self.assertEqual(self.record(kind="merger", symbol="OLD", new_symbol="NEW", new_shares=0.25, cash=25).status_code, 200)
        p, held = self.portfolio(), self.holding("NEW")
        self.assertEqual(held["qty"], 25)
        self.assertAlmostEqual(p["cash"], 100000 - 4000 + 2500)
        self.assertAlmostEqual(p["realized"], 500, places=3)           # half was sold, at 50 against 40
        self.assertAlmostEqual(held["avg"] * 25, 2000, places=3)

    def test_later_split_of_the_new_stock(self):
        self.market.update(OLD=(prices(50, 0), [], []), NEW=(prices(25, 25), [("2026-03-02", 4.0)], []))    # 100 on the day of the deal
        self.trade("2026-01-12", "OLD", "buy", 101, 40)
        self.assertEqual(self.record(kind="merger", symbol="OLD", new_symbol="NEW", new_shares=1, per_shares=2).status_code, 200)
        self.assertEqual(self.holding("NEW")["qty"], 200)
        self.assertAlmostEqual(self.portfolio()["cash"], 100000 - 4040 + 50)
        self.trade("2026-03-05", "NEW", "sell", 200, 25)
        self.assertIsNone(self.holding("NEW"))

    def test_refuses_what_does_not_fit(self):
        self.market.update(OLD=(prices(50, 0), [], []), NEW=(prices(100, 100), [], []), ALIVE=(prices(50, 50), [], []))
        self.trade("2026-01-12", "OLD", "buy", 100, 40)
        self.trade("2026-01-12", "ALIVE", "buy", 100, 40)
        for change in (dict(kind="merger", symbol="OLD", cash=500), dict(kind="merger", symbol="OLD"), dict(kind="merger", symbol="ALIVE", cash=50),
                       dict(kind="merger", symbol="OLD", new_symbol="NEW", new_shares=20), dict(kind="merger", symbol="OLD", new_symbol="OLD", new_shares=1),
                       dict(kind="merger", symbol="OTHER", cash=50), dict(kind="merger", symbol="OLD", new_symbol="GONE", new_shares=1),
                       dict(kind="merger", symbol="OLD", cash=50, date="2099-01-01"), dict(kind="spin-off", symbol="ALIVE", cash=5)):
            self.assertEqual(self.record(**change).status_code, 400, change)
        self.assertEqual(self.web.get("/api/holding-changes").json()["changes"], [])

    def test_removing_it_is_refused_after_selling_the_new_shares(self):
        self.market.update(OLD=(prices(50, 0), [], []), NEW=(prices(100, 100), [], [("2026-03-02", 1.0)]))
        self.trade("2026-01-12", "OLD", "buy", 100, 40)
        made = self.record(kind="merger", symbol="OLD", new_symbol="NEW", new_shares=1, per_shares=2).json()["id"]
        self.portfolio()
        self.trade("2026-03-10", "NEW", "sell", 10, 100)
        self.assertEqual(self.web.delete(f"/api/holding-changes/{made}").status_code, 400)
        self.assertEqual(self.holding("NEW")["qty"], 40)
        self.assertEqual(self.portfolio()["dividends"][0]["amount"], 50)


class SpinOffs(Account):
    def test_listed_as_a_split(self):
        """Like GE in 2024: the price fell from 125 to 100, and Yahoo calls it a 1.25-for-1 split with older prices lowered to 100."""
        self.market.update(OLD=(prices(100, 100), [(DEAL, 1.251)], [("2026-01-20", 0.8)]), CHILD=([p for p in prices(100, 100) if p[0] >= DEAL], [], []))
        self.trade("2026-01-12", "OLD", "buy", 10, 125.1)
        self.assertEqual(self.holding("OLD")["qty"], 12)               # the value stays, as extra shares
        total = self.portfolio()["total"]
        self.assertEqual([h["kind"] for h in self.web.get("/api/holding-changes").json()["hints"]], ["spin-off"])
        near = (date.fromisoformat(DEAL) - timedelta(days=2)).isoformat()    # a day or two off still finds it
        self.assertEqual(self.record(kind="spin-off", symbol="OLD", new_symbol="CHILD", new_shares=1, per_shares=4, date=near).status_code, 200)
        p = self.portfolio()
        self.assertEqual((self.holding("OLD")["qty"], self.holding("CHILD")["qty"]), (10, 2))
        self.assertAlmostEqual(p["total"], total, delta=1.01)    # 25 of the new stock against the 25.10 that Yahoo took off
        self.assertAlmostEqual(self.holding("OLD")["avg"], 100)
        self.assertAlmostEqual(p["dividends"][0]["amount"], 10.01)     # still 10 shares at 1.0008
        self.assertEqual(self.web.get("/api/holding-changes").json()["hints"], [])
        self.assertAlmostEqual(self.web.get("/api/performance").json()["points"][-1]["account"], p["total"], places=2)

    def test_not_listed(self):
        self.market.update(OLD=(prices(125, 100), [], []), CHILD=([p for p in prices(100, 100) if p[0] >= DEAL], [], []))
        self.trade("2026-01-12", "OLD", "buy", 8, 125)
        self.assertEqual(self.record(kind="spin-off", symbol="OLD", new_symbol="CHILD", new_shares=1, per_shares=4).status_code, 200)
        p = self.portfolio()
        self.assertEqual((self.holding("OLD")["qty"], self.holding("CHILD")["qty"]), (8, 2))
        self.assertAlmostEqual(self.holding("OLD")["avg"], 100)
        self.assertAlmostEqual(self.holding("CHILD")["avg"], 100)
        self.assertAlmostEqual(p["total"], 100000)
        self.assertAlmostEqual(p["realized"], 0)
        self.assertAlmostEqual(p["bought"], 1000)
        self.assertAlmostEqual(p["sold"], 0)
        points = self.web.get("/api/performance").json()["points"]
        self.assertTrue(all(abs(x["account"] - 100000) < 0.01 for x in points))    # no dip on the day itself

    def setUp(self):
        super().setUp()
        self.market["^SP500TR"] = prices(1000, 1000), [], []

    def test_wrong_ratio(self):
        self.market.update(OLD=(prices(100, 100), [(DEAL, 1.251)], []), CHILD=([p for p in prices(100, 100) if p[0] >= DEAL], [], []))
        self.trade("2026-01-12", "OLD", "buy", 10, 125.1)
        self.assertEqual(self.record(kind="spin-off", symbol="OLD", new_symbol="CHILD", new_shares=4, per_shares=1).status_code, 400)

    def test_refused_when_extra_shares_were_sold(self):
        self.market.update(OLD=(prices(100, 100), [(DEAL, 1.251)], []), CHILD=([p for p in prices(100, 100) if p[0] >= DEAL], [], []))
        self.trade("2026-01-12", "OLD", "buy", 10, 125.1)
        self.trade("2026-03-10", "OLD", "sell", 12, 100)
        self.assertEqual(self.record(kind="spin-off", symbol="OLD", new_symbol="CHILD", new_shares=1, per_shares=4).status_code, 400)


class Unchanged(unittest.TestCase):
    def test_without_records_nothing_differs(self):
        trades = [("2026-01-12", "A", "buy", 7, 125.0), ("2026-01-13", "B", "buy", 3, 10.0), ("2026-03-10", "A", "sell", 2, 50.0)]
        splits, closes = {"A": [(DEAL, 2.5)]}, {"A": prices(50, 50), "B": prices(10, 10)}
        self.assertEqual(restate(trades, splits, closes)[:2], in_todays_shares(trades, splits, closes))
        self.assertEqual(restate(trades, splits, closes)[2], [])

    def test_odd_ratios(self):
        self.assertTrue(all(looks_odd(r) for r in (1.253, 1.281, 1.196)))
        self.assertFalse(any(looks_odd(r) for r in (2, 1.5, 0.125, 0.1, 4, 1.05, 1.1, 1 / 30)))


def quarterly(amounts, first=date(2016, 2, 10)):
    return [((pd.Timestamp(first) + pd.DateOffset(months=3 * i)).date(), a) for i, a in enumerate(amounts)]


class Dividends(unittest.TestCase):
    raised = quarterly([1.1 ** (i // 4) for i in range(44)])    # 10% more every year, 2016 to 2026

    def test_growth(self):
        for years in (1, 3, 5, 10):
            self.assertAlmostEqual(growth_rate(self.raised, years, date(2026, 12, 23)), 0.1)
        self.assertIsNone(growth_rate(self.raised[-8:], 3, date(2026, 12, 23)))
        self.assertIsNone(growth_rate(self.raised, 1, date(2028, 1, 1)))    # it stopped
        monthly_since = [*self.raised[:36], *[(date(2025, m, 5), 1.0) for m in range(1, 13)], *[(date(2026, m, 5), 1.0) for m in range(1, 13)]]
        self.assertIsNone(growth_rate(monthly_since, 5, date(2026, 12, 23)))

    def test_record(self):
        found = record(self.raised, date(2026, 12, 23))
        self.assertEqual((found["raises"], found["no_cut"], found["last_cut"]), (10, 10, None))
        cut = quarterly([1] * 8 + [0.5] * 12)    # 2016 to 2020
        found = record(cut, date(2020, 12, 23))
        self.assertEqual((found["raises"], found["no_cut"], found["last_cut"]), (0, 2, 2018))
        self.assertEqual(record(self.raised, date(2027, 1, 5))["raises"], 10)     # the first payment of a new year is still to come
        self.assertEqual(record(self.raised, date(2029, 1, 5))["last_cut"], 2027)

    def test_payout_and_score(self):
        end = date(2025, 12, 31)
        flows = {"years": [{"end": end, "dividends": 50, "free": 100, "operating": 120}], "quarters": []}
        rows = payout_rows(flows, {"years": [{"end": end, "profit": 100}]})
        self.assertEqual((rows[0]["of_profit"], rows[0]["of_free"]), (0.5, 0.5))
        info = {"sector": "Technology", "totalDebt": 100, "totalCash": 100, "ebitda": 200}
        past = record(self.raised, date(2026, 12, 23))
        self.assertEqual(sustainability(rows, past, info, [1, 2, 3])["score"], 100)
        lost = payout_rows(flows, {"years": [{"end": end, "profit": -5}]})
        self.assertIsNone(lost[0]["of_profit"])
        self.assertEqual(sustainability(lost, past, info, [1, 2, -5])["score"], round(25 + 20 + 20 + 10 * 2 / 3))
        self.assertIsNone(sustainability([], past, info, [1, 2, 3])["score"])      # nothing to compare the dividend with

    def test_projection(self):
        rows = project(100, 4, 4, 100, 2, 0, 0)
        self.assertAlmostEqual(rows[1]["shares"], 100 * 1.01 ** 8)
        self.assertAlmostEqual(rows[1]["cash_value"], 10000 + 800)
        self.assertAlmostEqual(project(100, 1, 4, 100, 3, 0.1, 0)[2]["cash_income"], 400 * 1.21)


class Tracker(unittest.TestCase):
    def test_kinds(self):
        found = split_actions([(date(2024, 4, 2), 1.253), (date(2024, 6, 10), 10.0), (date(2021, 8, 2), 0.125)])
        self.assertEqual([a["kind"] for a in found], ["spin-off", "split", "reverse"])
        self.assertIn("1-for-8", found[2]["title"])

    def test_deal_papers_become_one_line(self):
        filings = [{"date": date(2023, 10, d), "type": "425", "url": "https://x/"} for d in (11, 12, 20)] + [
            {"date": date(2023, 12, 1), "type": "S-4", "url": "https://y/"}, {"date": date(2026, 1, 1), "type": "425", "url": ""}, {"date": date(2026, 1, 1), "type": "8-K", "url": ""}]
        found = filing_actions(filings)
        self.assertEqual([(a["kind"], a["date"]) for a in found], [("merger", "2023-12-01"), ("merger", "2026-01-01")])
        self.assertIn("4 papers", found[0]["detail"])

    def test_buybacks_and_new_shares(self):
        q = lambda end, shares, bought=None: {"end": end, "shares": shares, "bought_back": bought}
        quarters = [q(date(2026, 3, 31), 100e6), q(date(2026, 6, 30), 150e6, 2e9), q(date(2026, 9, 30), 300e6)]
        self.assertEqual([a["kind"] for a in flow_actions(quarters, [(date(2026, 8, 1), 2.0)], "USD")], ["buyback", "new shares"])


class Reactions(unittest.TestCase):
    def test_moves_by_hand(self):
        days = [d.date() for d in pd.bdate_range("2026-01-05", periods=120)]
        at = 60
        stock = [(d, 100.0 if i < at else 105.0, 100.0 if i < at else 110.0) for i, d in enumerate(days)]
        market = [(d, 50.0, 50.0 if i < at else 51.0) for i, d in enumerate(days)]
        before = datetime.combine(days[at], datetime.min.time(), MARKET_TIME).replace(hour=8)
        after = datetime.combine(days[at - 1], datetime.min.time(), MARKET_TIME).replace(hour=17)
        for when in (before, after):
            row = measure([(when, 1.0, 1.2)], stock, market)[0]
            self.assertEqual(row["result"], "beat")
            self.assertAlmostEqual(row["reaction"], 0.10)
            self.assertAlmostEqual(row["gap"], 0.05)
            self.assertAlmostEqual(row["rest"], 110 / 105 - 1)
            self.assertAlmostEqual(row["beyond"][1], 0.08)
            self.assertAlmostEqual(row["moves"][60], 0.10)
            self.assertEqual((len(row["path"]), row["path"][10], round(row["path"][11], 6)), (31, 0, 0.08))
        self.assertEqual(measure([(before, 1.0, None)], stock, market), [])


if __name__ == "__main__":
    unittest.main()
