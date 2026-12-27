"""Checks of the alerts about estimated value, account risk and economic announcements on made-up numbers.
Run with: python -m unittest tests.test_watch_alerts"""
import time
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi import HTTPException

from backend import app
from backend.common.shared import FRONTEND
from backend.economy import economy
from backend.trade import alerts
from backend.trade import watch_alerts
from backend.trade.more_alerts import Account, Unclear
from backend.trade.watch_alerts import figure, judge_watch, topic, wanted
from tests.test_platform_tools import Whole


class Priced:
    def __init__(self, price):
        self.price, self.splits = price, []


def event(name="Inflation (CPI), past year", hours=24, country="US", actual=None, unit="%"):
    when = datetime.now(timezone.utc) + timedelta(hours=hours)
    return {"time": when.isoformat(), "country": country, "name": name, "unit": unit, "period": None, "actual": actual, "expected": 3.0, "previous": 2.9}


class Kept(unittest.TestCase):
    def setUp(self):
        watch_alerts.kept.clear()


class Value(Kept):
    def judge(self, kind, target, price, value, start=None, known=None):
        alert = {"symbol": "AAA", "kind": kind, "target": target, "option": "analysts", "currency": "USD", "start": {} if start is None else start}
        with patch.object(watch_alerts, "company", lambda s: {"quoteType": "EQUITY", "targetMeanPrice": value, "currentPrice": known or price}):
            return (*judge_watch(alert, Priced(price), time.time()), alert)

    def test_below_and_above_the_estimate(self):
        met, reading, text, alert = self.judge("value_discount", 20, 75, 100)
        self.assertTrue(met)
        self.assertAlmostEqual(alert["level"], 25)
        self.assertIn("AAA is 25.0% below its analysts' average target of $100.00", text)
        self.assertFalse(self.judge("value_discount", 30, 75, 100)[0])
        self.assertFalse(self.judge("value_discount", 20, 125, 100)[0])
        self.assertTrue(self.judge("value_premium", 20, 125, 100)[0])
        self.assertFalse(self.judge("value_premium", 20, 75, 100)[0])

    def test_a_change_starts_again_from_what_was_told(self):
        start = {}
        self.assertFalse(self.judge("value_change", 10, 100, 100, start)[0])
        self.assertFalse(self.judge("value_change", 10, 100, 109, start)[0])
        met, _, text, _ = self.judge("value_change", 10, 100, 111, start)
        self.assertTrue(met)
        self.assertIn("rose 11.0%, from $100.00 to $111.00", text)
        self.assertFalse(self.judge("value_change", 10, 100, 111, start)[0])
        self.assertIn("fell", self.judge("value_change", 10, 100, 99, start)[2])

    def test_what_cannot_be_judged(self):
        for value, known in ((None, None), (-5, None), (100, 200)):    # the last one is a split that only one source counts
            with self.assertRaises(Unclear):
                self.judge("value_discount", 20, 100, value, known=known)
        with patch.object(watch_alerts, "company", lambda s: {"quoteType": "ETF"}), self.assertRaises(Unclear):
            watch_alerts.estimate("SPY", "analysts", [])

    def test_dcf_is_the_base_case_and_is_kept(self):
        asked = []

        def dcf(symbol, *none):
            asked.append(symbol)
            return {"price": 100, "cases": [{"case": "bear", "value": 50}, {"case": "base", "value": 80}]}
        with patch.object(watch_alerts.dcf, "dcf", dcf):
            self.assertEqual([watch_alerts.estimate("AAA", "dcf", []) for _ in range(2)], [(80, 100)] * 2)
        self.assertEqual(asked, ["AAA"])

    def test_a_new_way_of_valuing_is_not_news(self):
        alert = {"symbol": "AAA", "kind": "value_change", "target": 10, "option": "dcf", "currency": "USD", "start": {"value": 50}}
        with patch.object(watch_alerts, "estimate", lambda *x: (100, 100)):
            self.assertFalse(watch_alerts.judge_value(alert, Priced(100))[0])
        self.assertEqual(alert["start"]["value"], 100)
        with patch.object(watch_alerts, "estimate", lambda *x: (120, 100)):
            self.assertTrue(watch_alerts.judge_value(alert, Priced(100))[0])

    def test_a_split_changes_the_estimate_to_compare_with(self):
        alert = {"kind": "value_change", "target": 10, "basis": 0, "start": {"high": 100, "low": 100, "value": 200}}
        stock = Priced(50)
        stock.splits = [("2026-01-05", 2.0)]
        alerts.adjust_for_splits(alert, stock, time.time())
        self.assertEqual((alert["target"], alert["start"]["value"], alert["start"]["high"]), (10, 100, 50))


class Risk(Kept):
    def judge(self, kind, target, option=None, holdings=({"symbol": "AAA", "qty": 1, "value": 900},)):
        account = Account(lambda: {"total": 1000.0, "cash": 100.0, "holdings": list(holdings)}, None, None)
        with patch.object(watch_alerts.value_at_risk, "risk_limits", lambda h, t: {"var": {"95": .02, "99": .04}, "shortfall": {"95": .03, "99": .05}}), \
                patch.object(watch_alerts.metrics, "measure", lambda h, t: {"account": {"volatility": .2, "beta": 1.1}}), \
                patch.object(watch_alerts.portfolio_risk, "by_holding", lambda h, t: {"stocks": [{"symbol": "BBB", "risk": .3, "money": .6}, {"symbol": "AAA", "risk": .7, "money": .4}]}):
            return judge_watch({"symbol": "", "kind": kind, "target": target, "option": option, "currency": "USD", "start": {}}, account, time.time())

    def test_every_measure(self):
        for option, level in (("var95", 2), ("var99", 4), ("shortfall95", 3), ("volatility", 20), ("beta", 1.1)):
            self.assertTrue(self.judge("risk_above", level * .95, option)[0], option)
            self.assertFalse(self.judge("risk_above", level * 1.05, option)[0], option)
        self.assertEqual(self.judge("risk_above", 1, "var95")[1], "2.00%, $20.00")

    def test_risk_of_one_stock(self):
        met, reading, _ = self.judge("risk_share", 60)
        self.assertEqual((met, reading), (True, "AAA 70.0%"))
        self.assertFalse(self.judge("risk_share", 75)[0])

    def test_nothing_owned(self):
        with self.assertRaises(Unclear):
            self.judge("risk_above", 1, "var95", ())

    def test_a_failure_is_not_asked_again_at_once(self):
        asked = []

        def fail():
            asked.append(1)
            raise HTTPException(502, "Yahoo is away")
        for _ in range(2):
            with self.assertRaisesRegex(Unclear, "Yahoo is away"):
                watch_alerts.keep("x", fail)
        self.assertEqual(len(asked), 1)


class Announced(Kept):
    def judge(self, kind, events, start, target=1, option="ANY:key"):
        calendar = watch_alerts.Announcements(lambda: {"events": events})
        return judge_watch({"symbol": "", "kind": kind, "target": target, "option": option, "currency": "USD", "start": start}, calendar, time.time())

    def test_topics(self):
        found = {name: topic({"name": name}) for listed in economy.EVENTS.values() for name, _ in listed.values()}
        self.assertEqual({t for t in found.values() if t}, {"rates", "inflation", "jobs", "growth"})
        self.assertEqual(found["Fed interest rate decision"], "rates")
        self.assertEqual(found["PCE inflation, past year"], "inflation")
        self.assertIsNone(found["New unemployment claims, past week"])
        self.assertTrue(wanted(event(), "US:key"))
        self.assertFalse(wanted(event(), "CA:key"))
        self.assertFalse(wanted(event("Retail sales, past month"), "ANY:key"))

    def test_each_announcement_is_told_once(self):
        start, first, second = {}, event(hours=2), event("New jobs", hours=3, unit="K")
        self.assertFalse(self.judge("economy_soon", [first], start)[0])    # near already when the alert is turned on
        met, _, text = self.judge("economy_soon", [first, second], start)
        self.assertTrue(met)
        self.assertIn("New York time: New jobs (US): expected 3,000, last time 2,900.", text)
        self.assertNotIn("Inflation", text)
        self.assertFalse(self.judge("economy_soon", [first, second], start)[0])

    def test_far_ones_wait(self):
        start = {}
        self.judge("economy_soon", [], start)
        self.assertFalse(self.judge("economy_soon", [event(hours=24 * 10)], start)[0])

    def test_results(self):
        start, waiting = {}, event(hours=-1)
        self.assertFalse(self.judge("economy_result", [waiting], start)[0])
        met, _, text = self.judge("economy_result", [{**waiting, "actual": 0.0}], start)    # a zero is a result
        self.assertEqual((met, text), (True, "Inflation (CPI), past year (US): 0%, expected 3%, last time 2.9%."))
        self.assertEqual(figure(-12.5, "K"), "-12,500")

    def test_a_result_is_asked_for_soon_after_it_is_due(self):
        self.assertTrue(economy.awaits_result([event(hours=-1)]))
        for other in (event(hours=1), event(hours=-5), event(hours=-1, actual=3)):
            self.assertFalse(economy.awaits_result([other]))


class InTheApp(Whole):
    def setUp(self):
        super().setUp()
        watch_alerts.kept.clear()
        self.events = []
        self.book = alerts.AlertBook(app.connect, app.clean, app.download, app.portfolio, app.performance, app.risk, lambda: {"events": self.events})
        change = patch.object(app.economy, "calendar", lambda: {"events": self.events})
        change.start()
        self.addCleanup(change.stop)

    def create(self, **what):
        """Past the web address, because the app's own book was made with the real downloads."""
        return self.book.create(alerts.NewAlert(**what))

    def check(self, later=0):
        self.book.tried.clear()
        self.book.check(time.time() + later)
        return self.web.get("/api/alerts").json()

    def test_a_repeating_alert_stays_on_and_tells_each_time(self):
        self.web.post("/api/alerts", json={"kind": "economy_result", "option": "ANY:key", "repeat": True}).raise_for_status()
        self.events.append(event(hours=-1, actual=3.1))
        r = self.check()
        self.assertEqual((len(r["on"]), len(r["done"]), r["unseen"]), (1, 1, 1))
        self.events.append(event("New jobs", hours=-1, actual=50, unit="K"))
        r = self.check()
        self.assertEqual((len(r["on"]), len(r["done"])), (1, 2))
        self.assertIn("50,000", " ".join(a["message"] for a in r["done"]))
        self.assertEqual(len(self.check()["done"]), 2)

    def test_without_repeat_it_turns_off(self):
        self.web.post("/api/alerts", json={"kind": "economy_result", "option": "ANY:key"}).raise_for_status()
        self.events.append(event(hours=-1, actual=3.1))
        r = self.check()
        self.assertEqual((len(r["on"]), len(r["done"])), (0, 1))

    def test_a_repeating_price_alert_tells_once_a_day(self):
        self.market["AAA"] = 50, [], []
        self.create(symbol="AAA", kind="price_above", target=60, repeat=True)
        told = []
        for price, later in ((61, 0), (50, 0), (61, 0), (50, 0), (61, 86400)):
            self.market["AAA"] = price, [], []
            told.append(len(self.check(later)["done"]))
        self.assertEqual(told, [1, 1, 1, 1, 2])

    def test_a_set_skips_what_is_on_and_says_what_it_left_out(self):
        self.assertEqual(self.web.post("/api/alerts/set", json={"name": "economy"}).json(), {"made": 2, "skipped": []})
        self.assertEqual(self.web.post("/api/alerts/set", json={"name": "economy"}).json(), {"made": 0, "skipped": []})
        self.assertEqual(self.web.get("/api/alerts").json()["sets"], {"valuation": 0, "risk": 0, "economy": 2})
        self.assertEqual(self.web.post("/api/alerts/set", json={"name": "valuation"}).status_code, 400)    # owns nothing
        self.market.update(AAA=(50, [], []), FUND=(20, [], []))
        for symbol in ("AAA", "FUND"):
            self.trade("2026-01-12", symbol, "buy", 5, 50)
        with patch.object(watch_alerts, "company", lambda s: {"quoteType": "EQUITY" if s == "AAA" else "ETF", "targetMeanPrice": 60, "currentPrice": 50}):
            r = self.book.create_set(alerts.NewSet(name="valuation"))
        self.assertEqual((r["made"], len(r["skipped"])), (1, 1), r)
        self.assertIn("FUND is a fund", r["skipped"][0])

    def test_a_source_that_did_not_answer_is_asked_again_soon(self):
        self.market["AAA"] = 50, [], []
        answers = {"quoteType": "EQUITY", "targetMeanPrice": 60, "currentPrice": 50}
        with patch.object(watch_alerts, "company", lambda s: answers):
            self.create(symbol="AAA", kind="value_change", target=10, option="analysts")
        with patch.object(watch_alerts, "company", lambda s: None):
            self.assertIn("unavailable", self.check()["on"][0]["note"])
        source, now = ("AAA", 0), time.time()
        self.assertFalse(self.book.due(source, now + 60))
        self.assertTrue(self.book.due(source, now + alerts.RETRY_SECONDS + 5))

    def test_alerts_from_before_still_work(self):
        self.run_sql("INSERT INTO main.smart_alerts (portfolio, symbol, kind, target, basis, met, start, currency) VALUES (1, '', 'cash_below', 200000, ?, 0, ?, 'USD')",
                     time.time(), '{"day": "2026-01-05", "high": 1, "low": 1}')
        r = self.check()
        self.assertEqual((len(r["on"]), len(r["done"])), (0, 1))

    def test_different_stocks_are_limited(self):
        with patch.object(alerts, "STOCK_LIMIT", 1):
            self.market.update(AAA=(50, [], []), BBB=(50, [], []))
            for _ in range(2):
                self.create(symbol="AAA", kind="price_above", target=60)
            with self.assertRaisesRegex(HTTPException, "different stocks"):
                self.create(symbol="BBB", kind="price_above", target=60)

    def test_every_kind_has_its_name_on_the_page(self):
        page = (FRONTEND / "trade/alerts.js").read_text(encoding="utf-8")
        for kind in alerts.KINDS:
            self.assertIn(f'<option value="{kind}">', page)
            self.assertIn(f"\n    {kind}: {{", page)


if __name__ == "__main__":
    unittest.main()
