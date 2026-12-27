"""Checks of the patterns in the trading journal on made-up trades. Run with: python -m unittest tests.test_journal"""
import random
import unittest
from datetime import date, timedelta

from backend.portfolio import journal_patterns as jp
from backend.portfolio.journal import results
from tests.test_platform_tools import Whole


def days(first, count, price):
    """A close for each calendar day. price: a number, or a function of how many days have passed."""
    start = date.fromisoformat(first)
    return [((start + timedelta(n)).isoformat(), float(price(n) if callable(price) else price)) for n in range(count)]


class Matching(unittest.TestCase):
    def test_a_sale_uses_the_oldest_shares(self):
        trades = [("2026-01-05", "A", "buy", 10, 10, 1), ("2026-01-15", "A", "buy", 10, 20, 2), ("2026-02-04", "A", "sell", 15, 30, 3)]
        closes = {"A": days("2026-01-01", 60, 40)}
        buys, (sale,) = jp.matched(trades, {}, closes)
        self.assertEqual((sale["proceeds"], sale["cost"], sale["lacking"]), (450, 200, 0))
        self.assertAlmostEqual(sale["days"], (10 * 30 + 5 * 20) / 15)
        self.assertEqual(sale["held"], {"A": 15})
        self.assertEqual([b["average"] for b in buys], [None, 10])
        self.assertEqual(results(trades, {}, closes), {1: {"profit": 200, "cost": 100, "state": "sold"}, 2: {"profit": 150, "cost": 200, "state": "partly sold"}})

    def test_splits_and_shares_without_a_buy(self):
        trades = [("2026-01-05", "A", "buy", 5, 90, 1), ("2026-02-10", "A", "sell", 7, 40, 2), ("2026-02-11", "B", "sell", 3, 5, 3)]
        buys, sales = jp.matched(trades, {"A": [("2026-02-02", 1.5)]}, {"A": days("2026-01-01", 60, 60), "B": days("2026-01-01", 60, 5)})
        self.assertEqual([s["id"] for s in sales], [None, 2, 3])    # the half share left over after the split
        self.assertEqual((float(sales[1]["cost"]), sales[1]["lacking"], sales[2]["lacking"], sales[2]["days"]), (420, 0, 3, None))
        self.assertEqual(buys[0]["left"], 0)


class Results(unittest.TestCase):
    def test_against_the_index_over_the_same_days(self):
        """Half is sold after the index rose 10%, and the rest is held while it rose 20%."""
        index = days("2026-01-01", 120, lambda n: 100 if n < 10 else 110 if n < 60 else 120)
        closes = {"A": days("2026-01-01", 120, 15), jp.INDEX: index}
        buys, _ = jp.matched([("2026-01-05", "A", "buy", 10, 10, 1), ("2026-01-20", "A", "sell", 5, 12, 2)], {}, closes)
        (found,), missing = jp.buys_with_results(buys, jp.Prices(closes), "2026-04-30", ())
        self.assertEqual((found["profit"], missing), (35, 0))
        self.assertAlmostEqual(found["result"], .35 - .15)

    def test_new_and_automatic_buys_and_ones_without_a_price(self):
        closes = {"A": days("2026-01-01", 60, 10), "B": [], jp.INDEX: days("2026-01-01", 60, 100)}
        buys, _ = jp.matched([("2026-01-05", "A", "buy", 1, 10, 1), ("2026-01-05", "A", "buy", 1, 10, 2), ("2026-01-06", "B", "buy", 1, 10, 3), ("2026-02-20", "A", "buy", 1, 10, 4)], {}, closes)
        found, missing = jp.buys_with_results(buys, jp.Prices(closes), "2026-03-01", {2})
        self.assertEqual(([b["id"] for b in found], missing), ([1], 1))

    def test_facts(self):
        f = jp.sales_facts([{"profit": 300, "days": 5}, {"profit": 100, "days": 15}, {"profit": -100, "days": 40}, {"profit": -100, "days": 60}])
        self.assertEqual((f["win_rate"], f["average_win"], f["average_loss"], f["profit_factor"], f["average"], f["days_won"], f["days_lost"]), (.5, 200, 100, 2, 50, 10, 50))
        self.assertAlmostEqual(f["needed"], 1 / 3)
        self.assertAlmostEqual(f["win_low"], .15, 2)    # Wilson's range for 2 of 4
        only = jp.sales_facts([{"profit": 5, "days": 1}])
        self.assertEqual((only["profit_factor"], only["needed"], only["average_loss"]), (None, None, None))


class Luck(unittest.TestCase):
    def test_one_stock_doesnt_count_as_many(self):
        """Twenty buys whose result only depends on the stock are worth no more than one buy per stock."""
        values = {"A": .1, "B": .3, "C": -.1, "D": .2, "E": 0}
        once, often = jp.estimate(list(values.items())), jp.estimate(list(values.items()) * 20)
        self.assertAlmostEqual(once["p"], often["p"])
        self.assertAlmostEqual(once["low"], often["low"])
        # The same as an ordinary t-test when every trade is of another stock
        from scipy.stats import ttest_1samp
        self.assertAlmostEqual(once["p"], ttest_1samp(list(values.values()), 0).pvalue)

    def test_luck_is_rarely_called_a_pattern(self):
        rng, called = random.Random(1), 0
        for _ in range(400):
            stock = {n: rng.gauss(0, .08) for n in range(12)}
            side = lambda count: [(str(n), stock[n] + rng.gauss(0, .1)) for n in [*range(5), *(rng.randrange(12) for _ in range(count - 5))]]
            called += jp.estimate(side(15), side(40))["p"] < .05
        self.assertLess(called / 400, .08)

    def test_verdicts(self):
        row = lambda p, enough=True: {"estimate": p and {"p": p}, "enough": enough}
        rows = jp.judge([row(.001), row(.03), row(.04), row(.5), row(None, False), row(None)])
        self.assertEqual([r["verdict"] for r in rows], ["clear", "maybe", "maybe", "none", "early", "none"])


class Habits(unittest.TestCase):
    """Eight stocks. Half go up by 1% a day and half go down, and the index stays where it is."""
    def setUp(self):
        self.closes = {f"U{n}": days("2025-10-01", 400, lambda d: 50 * 1.004 ** d) for n in range(6)}
        self.closes |= {f"D{n}": days("2025-10-01", 400, lambda d: 50 * .997 ** d) for n in range(6)} | {jp.INDEX: days("2025-10-01", 400, 100)}
        self.trades = []

    def trade(self, day, symbol, side, qty):
        self.trades.append((day, symbol, side, qty, dict(self.closes[symbol])[day], len(self.trades) + 1))

    def find(self, **options):
        return jp.patterns(self.trades, {}, self.closes, "2026-10-30", **options)

    def test_selling_only_winners(self):
        for s in self.closes:
            if s != jp.INDEX:
                self.trade("2026-01-05", s, "buy", 100)
        for month in range(2, 8):
            for n in range(6):
                self.trade(f"2026-{month:02}-10", f"U{n}", "sell", 10)
        r = self.find()
        habit = {h["key"]: h for h in r["habits"]}
        self.assertEqual([(s["count"], s["average"]) for s in habit["winners"]["sides"]], [(36, 1), (36, 0)])
        self.assertEqual((habit["winners"]["verdict"], habit["winners"]["costly"]), ("clear", True))
        self.assertAlmostEqual(habit["early"]["sides"][0]["average"], 1.004 ** 30 - 1)
        self.assertEqual((r["facts"]["wins"], r["facts"]["losses"], r["facts"]["needed"]), (36, 0, None))
        self.assertEqual(habit["loser"]["verdict"], "early")

    def test_which_buys_have_a_habit(self):
        self.trade("2026-01-05", "D0", "buy", 100)
        self.trade("2026-01-20", "D0", "buy", 100)    # below its average cost
        self.trade("2026-02-10", "U0", "buy", 50)    # up 12.7% in 30 days
        self.trade("2026-02-20", "D0", "sell", 50)    # a loss
        self.trade("2026-02-20", "D1", "buy", 1000)    # right after it, and large
        self.trade("2026-02-23", "D2", "buy", 100)
        self.trade("2026-02-24", "D3", "buy", 100)
        for n in range(3):
            self.trade("2026-03-10", f"D{n + 3}", "buy", 100)
        have = {h["key"]: sorted(t["id"] for t in h["trades"]) for h in self.find()["habits"]}
        self.assertEqual({k: have[k] for k in ("jump", "loser", "revenge", "big", "busy")}, {"jump": [3], "loser": [2, 8], "revenge": [5, 6], "big": [5], "busy": [8, 9, 10]})

    def test_a_loss_later_that_day_comes_after(self):
        self.trade("2026-01-05", "D0", "buy", 100)
        self.trade("2026-02-20", "D1", "buy", 100)
        self.trade("2026-02-20", "D0", "sell", 100)
        self.assertEqual(next(h for h in self.find()["habits"] if h["key"] == "revenge")["trades"], [])

    def test_reasons(self):
        for month in range(1, 4):
            for n in range(6):
                self.trade(f"2026-{month:02}-05", f"U{n}", "buy", 10)
                self.trade(f"2026-{month:02}-06", f"D{n}", "buy", 10)
        reasons = {i: "Price is rising" if i % 2 else "Looks cheap" for i in range(1, 37)}
        r = self.find(reasons=reasons, order=["Looks cheap", "Price is rising"], automatic={36})
        rows = r["groups"][0]["rows"]
        self.assertEqual([(g["name"], g["buys"], g["made_money"], g["verdict"]) for g in rows], [("Looks cheap", 17, 0, "clear"), ("Price is rising", 18, 18, "clear")])
        self.assertGreater(rows[1]["estimate"]["value"], 0)
        self.assertEqual((r["automatic"], r["buys"]), (1, 35))
        self.assertEqual([g["name"] for g in r["groups"][1]["rows"]], ["Not fully sold yet"])


class Page(Whole):
    def test_answer(self):
        self.assertEqual(self.web.get("/api/journal/patterns").json(), {})
        self.market.update({"AAA": (50, [], []), jp.INDEX: (6000, [], [])})
        self.trade("2026-02-20", "AAA", "buy", 10, 40)
        self.trade("2026-03-02", "AAA", "sell", 10, 50)
        self.web.put("/api/journal/1", json={"reason": "Looks cheap"})
        r = self.web.get("/api/journal/patterns").json()
        self.assertEqual((r["sales"][0]["profit"], r["facts"]["wins"], r["groups"][0]["rows"][0]["name"]), (100, 1, "Looks cheap"))
        self.assertEqual({h["verdict"] for h in r["habits"]}, {"early"})

    def test_without_the_index(self):
        self.market["AAA"] = 50, [], []
        self.trade("2026-02-20", "AAA", "buy", 10, 40)
        self.assertEqual(self.web.get("/api/journal/patterns").status_code, 503)


if __name__ == "__main__":
    unittest.main()
