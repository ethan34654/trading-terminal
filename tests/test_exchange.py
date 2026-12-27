"""Checks of buying and selling bonds and other currencies with paper money, on made-up prices. Run with: python -m unittest tests.test_exchange"""
import io
import sqlite3
import unittest
from contextlib import closing
from datetime import date, timedelta
from unittest.mock import patch

import pandas as pd
from fastapi import HTTPException

from backend import app
from backend.bonds import bond_lists
from backend.bonds import bond_math
from backend.bonds import bond_positions
from backend.bonds import bonds
from backend.common import currencies
from backend.currencies import currency_market
from backend.currencies import exchange
from backend.portfolio import positions
from tests import test_positions
from tests.test_positions import DAYS, ny

D = date.fromisoformat


def bond(number="AAA1", **more):
    """A 6% bond of 100 that pays on May 15 and November 15."""
    b = {"id": number, "cusip": number, "name": "Acme Inc", "issuer": "ACME INC", "kind": "company", "sector": "Banks", "group": "BBB", "likely": False, "currency": "USD", "price": 100.0, "value": 1e6,
         "coupon": 6.0, "maturity": "2030-11-15", "issued": "2020-11-15", "ytm": 6.0, "ytw": 6.0, "yield": 6.0, "real": None, "duration": 3.5, "date": DAYS[-2], **more}
    b["worth"] = b["price"] + bond_math.built_up(b["coupon"], D(b["maturity"]), D(b["date"]), D(b["issued"]))
    return b


class World(test_positions.World):
    """That of test_positions.py, with a list of bonds and exchange rates that can change."""
    def setUp(self):
        super().setUp()
        self.prices["^GSPC"] = {d: 5000.0 for d in DAYS}
        self.rates = {"CAD": {d: 1.25 for d in DAYS}, "EUR": {d: 0.8 for d in DAYS}, "JPY": {d: 150.0 for d in DAYS}}
        self.bonds = {}
        self.list(bond(), bond("CAN1", name="Canada", kind="canada government", currency="CAD", coupon=4.0))
        bond_positions.done.update(lists=None, index=0)
        months = [f"{y}-{m:02d}" for y in range(2015, 2032) for m in range(1, 13)]
        self.inflation = [(month, 200.0 + i) for i, month in enumerate(months)]
        for change in (patch.object(bond_lists, "every", lambda: (self.bonds, [])), patch.object(exchange, "is_old", lambda day: False), patch.object(bond_positions, "fetch_index", lambda: self.inflation),
                       patch.object(currencies, "download", lambda c, s: (list(self.rates[c]), list(self.rates[c].values())))):
            change.start()
            self.addCleanup(change.stop)

    def list(self, *found):
        self.bonds = {b["id"]: b for b in found}    # a new list, as after a download

    def go(self, day, hour=11, minute=0, **prices):
        super().go(day, hour, minute, **prices)
        for rows in self.rates.values():
            for d in self.prices["AAA"]:
                rows.setdefault(d, rows[max(rows)])
        currencies.kept.clear()

    def rate(self, currency, value):
        self.rates[currency][self.today()] = value
        currencies.kept.clear()

    def bond(self, face=10000, side="buy", name="AAA1", status=200, **more):
        return self.send("POST", "bonds/trade", {"id": name, "side": side, "face": face, **more}, status=status)

    def change(self, sell, buy, amount, status=200, **more):
        return self.send("POST", "currencies/exchange", {"sell": sell, "buy": buy, "amount": amount, **more}, status=status)

    def check(self, portfolio=1):
        p = self.send("GET", "portfolio", None, portfolio)
        self.assertAlmostEqual(p["total"], p["cash"] + sum(h["value"] for h in p["holdings"] + p["shorts"] + p["options"] + p["bonds"] + p["currencies"]), 6)
        paid = sum(d["amount"] for d in p["dividends"] + p["owed"] + p["interest"])
        self.assertAlmostEqual(p["return"], p["realized"] + paid + sum(h["pnl"] for h in p["holdings"] + p["shorts"] + p["options"] + p["bonds"] + p["currencies"]), 4)
        self.assertAlmostEqual(p["cash_days"][-1][1], p["cash"], 2)
        self.assertEqual(p["missing"], [])
        log = self.send("GET", "transactions", None, portfolio)
        self.assertTrue(log["matches"], log["entries"][:2])
        profit = self.send("GET", "attribution", None, portfolio)
        self.assertAlmostEqual(profit["total"], p["return"], 4)
        self.assertEqual(profit["other"], 0)
        points = self.send("GET", "performance", None, portfolio)["points"]
        self.assertAlmostEqual(points[-1]["account"], p["total"], 4)
        if len(points) > 2 and not p["cash_changes"]:
            self.assertAlmostEqual(points[-1]["account"] - points[-2]["account"], p["today"]["amount"], 2)
        risk = self.send("GET", "risk", None, portfolio)
        self.assertAlmostEqual(risk["cash"]["value"] + sum(s["value"] for s in risk["stocks"]), p["total"], 4)
        return p


class Bonds(World):
    def test_buying_costs_the_price_and_the_interest_so_far(self):
        made = self.bond()
        accrued = 3 * (D(DAYS[-1]) - D("2026-05-15")).days / 184
        self.assertAlmostEqual(made["accrued"], accrued)
        self.assertAlmostEqual(-made["cash"], 100 * (made["price"] + accrued), 6)
        self.assertAlmostEqual(made["price"], 100, 2)    # carried on by one day at the same yield
        p = self.check()
        self.assertAlmostEqual(p["total"], 100000)
        self.assertAlmostEqual(p["cash"], 100000 + made["cash"])
        self.assertEqual((p["bonds"][0]["face"], p["bonds"][0]["next"], p["bonds"][0]["next_amount"]), (10000, "2026-11-15", 300))
        self.assertEqual(p["today"]["stocks"][0]["name"], "Acme Inc 6% 2030")

    def test_a_preview_saves_nothing(self):
        made = self.bond(preview=True)
        self.assertAlmostEqual(made["free"], 100000 + made["cash"])
        self.assertEqual(self.send("GET", "portfolio")["bonds"], [])

    def test_what_is_refused(self):
        self.assertIn("steps of $1,000", self.bond(1500, status=400)["detail"])
        self.assertIn("Not enough", self.bond(100000, status=400)["detail"])
        self.bond(name="NONE", status=404)
        self.assertIn("don't own", self.bond(side="sell", status=400)["detail"])
        self.bond()
        self.assertIn("You own 10,000", self.bond(11000, "sell", status=400)["detail"])
        self.list({**bond(), "worth": 100.0})    # nothing builds up, so it has stopped paying
        self.assertIn("stopped paying", self.bond(status=400)["detail"])
        self.assertIn("stopped paying", self.send("GET", "bonds/tradable/AAA1")["problem"])
        self.list(bond(maturity=self.today(), issued="2026-05-15"))
        self.assertIn("about to be paid back", self.bond(status=400)["detail"])

    def test_a_new_price_reaches_the_account(self):
        self.bond()
        self.go("2026-10-15")
        self.list(bond(price=102.0, date="2026-10-14"))
        p = self.check()
        self.assertAlmostEqual(p["bonds"][0]["price"], 102, 1)
        self.assertGreater(p["today"]["amount"], 0)
        self.assertAlmostEqual(p["return"], 200, delta=3)
        self.go("2026-10-16")
        self.list(bond(price=95.0, date="2026-10-15"))
        p = self.check()
        self.assertAlmostEqual(p["return"], -500, delta=6)
        points = {x["time"]: x["account"] for x in self.send("GET", "performance")["points"]}
        self.assertGreater(points["2026-10-14"], 100150)    # that evening's price counts for that day

    def test_coupons_are_paid_once(self):
        self.bond()
        self.go("2026-11-13")
        self.assertEqual(self.check()["interest"], [])
        self.go("2026-11-16")    # the 15th is a Sunday
        p = self.check()
        self.assertEqual([(x["date"], x["amount"]) for x in p["interest"]], [("2026-11-15", 300)])
        self.assertAlmostEqual(p["bonds"][0]["accrued"], 3 / 181, 6)
        self.assertEqual([x["amount"] for x in self.check()["interest"]], [300])
        self.bond(side="sell")
        self.go("2027-06-01")
        p = self.check()
        self.assertEqual(([x["amount"] for x in p["interest"]], p["bonds"]), ([300], []))

    def test_a_coupon_goes_to_who_had_it_the_day_before(self):
        self.list(bond(maturity="2030-11-16", issued="2020-11-16"))
        self.bond()
        self.go("2026-11-16")
        self.list(bond(maturity="2030-11-16", issued="2020-11-16", date="2026-11-13"))
        self.assertEqual(self.bond(5000)["accrued"], 0)
        self.bond(10000, "sell")
        self.assertEqual([x["amount"] for x in self.check()["interest"]], [300])

    def test_the_first_coupon_of_a_new_bond(self):
        self.list(bond(issued="2026-10-01"))
        made = self.bond()
        self.assertAlmostEqual(made["accrued"], 3 * 13 / 184)
        self.assertAlmostEqual(made["next_amount"], 300 * 45 / 184)

    def test_the_money_comes_back_at_maturity(self):
        self.list(bond(maturity="2027-02-15", issued="2020-02-15", price=98.0))
        self.bond()
        self.list()    # funds drop a bond in its last year
        self.go("2027-02-12")
        p = self.check()
        self.assertAlmostEqual(p["bonds"][0]["price"], 100, 0)
        self.assertTrue(p["bonds"][0]["old"])
        self.go("2027-02-15")
        p = self.check()
        self.assertEqual((p["bonds"], p["repaid"][0]["amount"], p["interest"][-1]["amount"]), ([], 10000, 300))
        self.assertGreater(p["realized"], 0)
        self.go("2027-03-15")
        self.assertEqual(self.check()["total"], p["total"])
        self.assertIn("paid back", self.send("GET", "transactions")["entries"][0]["text"])

    def test_a_bond_that_is_no_longer_listed_can_be_sold(self):
        self.bond()
        self.list()
        self.go("2026-10-20")
        self.assertIn("no longer lists", self.bond(status=404)["detail"])
        self.bond(4000, "sell")
        p = self.check()
        self.assertEqual(p["bonds"][0]["face"], 6000)
        with patch.object(bonds.bond_rates.Rates, "curves", lambda self, wanted=None: ({}, [])):
            mine = self.send("GET", "bonds/mine")
        self.assertEqual((mine["bonds"][0]["bought"], mine["bonds"][0]["face"]), (True, 6000))
        self.assertAlmostEqual(mine["bonds"][0]["yield"], 6, 2)

    def test_a_bond_in_another_currency(self):
        self.bond(name="CAN1")
        self.go("2026-10-16")
        self.rate("CAD", 1.0)
        p = self.check()
        b = p["bonds"][0]
        self.assertAlmostEqual(b["rate"], 1.0)
        self.assertAlmostEqual(b["rate_pnl"], b["value"] - b["value"] / 1.25, delta=5)
        self.go("2026-11-16")
        self.assertEqual(self.check()["interest"][0]["amount"], 200)
        with patch.object(currency_market, "worth_in", lambda own, codes: {}):
            exposed = {r["code"]: r["value"] for r in self.send("GET", "currency-market/exposure")["rows"]}
        p = self.check()
        self.assertAlmostEqual(exposed["CAD"], p["bond_value"])
        self.assertAlmostEqual(exposed["USD"], p["cash"])

    def stock(self, qty, side="buy", status=200, held=True, symbol="CAN.TO"):
        made = self.send("POST", "trade", {"symbol": symbol, "side": side, "qty": qty, "held": held}, status=status)
        self.date_trades()
        return made

    def test_a_stock_paid_with_held_money(self):
        start = self.send("GET", "portfolio")["cash"]
        self.assertIn("you hold", self.stock(10, status=400)["detail"])
        self.change("USD", "CAD", 2000, of="buy")
        cash = self.check()["cash"]
        price = self.send("POST", "trade", {"symbol": "CAN.TO", "side": "buy", "qty": 10**6, "held": True}, status=400)["detail"]
        self.assertIn("CA$2,000.00", price)
        made = self.stock(10)
        cost = made["local_price"] * 10
        p = self.check()
        self.assertAlmostEqual(p["cash"], cash)    # the main cash stays
        self.assertAlmostEqual(p["currencies"][0]["amount"], 2000 - cost, 2)
        self.assertEqual(p["holdings"][0]["qty"], 10)
        self.go("2026-10-16")
        self.rate("CAD", 1.0)
        self.check()
        sold = self.stock(10, "sell")
        p = self.check()
        self.assertAlmostEqual(p["cash"], cash)
        self.assertAlmostEqual(p["currencies"][0]["amount"], 2000 - cost + sold["local_price"] * 10, 2)
        self.assertEqual(p["holdings"], [])
        self.assertLess(p["cash"], start)

    def test_held_money_works_without_free_main_cash(self):
        self.change("USD", "CAD", self.send("GET", "portfolio")["free"] - 1)
        self.assertEqual(self.stock(10)["held"], True)
        self.stock(10, held=False, status=400)
        self.check()

    def test_held_money_is_for_the_stocks_own_currency(self):
        self.change("USD", "CAD", 1000)
        self.assertIn("main cash", self.stock(1, symbol="AAA", status=400)["detail"])
        self.stock(1, symbol="AAA", held=False)
        self.assertIn("main cash", self.stock(1, "sell", symbol="AAA", status=400)["detail"])
        self.assertEqual(self.check()["holdings"][0]["qty"], 1)    # nothing of a refused trade stays

    def test_a_sale_can_bring_in_a_first_other_currency(self):
        self.stock(10, held=False)
        cash = self.check()["cash"]
        sold = self.stock(4, "sell")
        p = self.check()
        self.assertAlmostEqual(p["cash"], cash)
        self.assertAlmostEqual(p["currencies"][0]["amount"], sold["local_price"] * 4, 2)

    def test_inflation_protected(self):
        tips = bond("TIP1", kind="tips", name="Treasury", coupon=2.0, issued="2020-11-30", real=2.0)
        self.list(tips)
        made = self.bond(100, name="TIP1")
        # The index is 200 in January 2015 and rises by 1 a month. It counts from the coupon day before the issue
        def index(day):
            return 200 + (day.year - 2015) * 12 + day.month - 1 - 3 + (day.day - 1) / pd.Period(day, "M").days_in_month
        self.assertAlmostEqual(made["factor"], index(D(DAYS[-1])) / index(D("2020-11-15")))
        self.go("2030-11-15")
        self.check()
        self.inflation = [(m, 100.0) for m, _ in self.inflation]    # what was known when it was paid stays
        bond_positions.done["index"] = 0
        p = self.check()
        self.assertAlmostEqual(p["repaid"][0]["amount"], round(100 * index(D("2030-11-15")) / index(D("2020-11-15")), 2))

    def test_inflation_protected_never_pays_back_less(self):
        about = {**bond(), "kind": "tips"}
        falling = {m: 500.0 - i for i, (m, _) in enumerate(self.inflation)}
        priced = bond_positions.Priced(about, [("2026-10-13", 100.0, 6.0)], falling)
        self.assertLess(priced.factor(D("2029-01-01")), 1)
        self.assertEqual(priced.factor(D("2030-11-15")), 1)

    def test_a_missing_month_of_inflation(self):
        self.assertAlmostEqual(bond_positions.index_on({"2025-09": 100.0, "2025-11": 104.0}, D("2026-01-01")), 102)

    def test_the_built_up_interest_is_the_calculators(self):
        for maturity in ("2030-11-15", "2031-02-28", "2029-08-31", "2027-01-30"):
            for day in pd.date_range("2026-01-01", "2026-12-31", freq="13D"):
                self.assertAlmostEqual(bond_math.built_up(5, D(maturity), day.date()), bond_math.flows(5, D(maturity), day.date()).accrued)
        self.assertEqual(bond_math.coupon_on(5, D("2030-11-15"), D("2027-05-15")), 2.5)
        self.assertEqual(bond_math.coupon_dates(D("2028-02-29"), D("2026-08-31"), D("2027-08-31")), [D("2027-02-28"), D("2027-08-31")])


class Currencies(World):
    def test_money_in_another_currency_follows_its_rate(self):
        made = self.change("USD", "EUR", 1000)
        self.assertEqual((made["bought_amount"], made["cash"]), (800, -1000))
        self.assertEqual(self.check()["total"], 100000)
        self.go("2026-10-15")
        self.rate("EUR", 0.5)
        p = self.check()
        self.assertEqual((p["total"], p["currencies"][0]["pnl"], p["today"]["amount"], p["today"]["stocks"][0]["name"]), (100600, 600, 600, "Euro cash"))
        self.change("EUR", "USD", 400)
        p = self.check()
        self.assertAlmostEqual(p["realized"], 300)
        self.assertEqual((p["currencies"][0]["amount"], p["cash"]), (400, 99800))
        self.change("EUR", "USD", 400)
        self.assertEqual(self.check()["currencies"], [])

    def test_between_two_other_currencies(self):
        self.change("USD", "EUR", 1000)
        made = self.change("EUR", "JPY", 400)
        self.assertEqual((made["bought_amount"], made["cash"], made["value"]), (75000, 0, 500))
        self.go("2026-10-15")
        self.rate("JPY", 75.0)
        p = self.check()
        self.assertEqual({m["currency"]: (m["amount"], round(m["pnl"], 6)) for m in p["currencies"]}, {"EUR": (400, 0), "JPY": (75000, 500)})

    def test_an_amount_to_buy(self):
        made = self.change("USD", "EUR", 1000, of="buy")
        self.assertEqual((made["sold_amount"], made["bought_amount"]), (1250, 1000))

    def test_what_is_refused(self):
        self.change("USD", "USD", 5, status=400)
        self.change("USD", "XXX", 5, status=400)
        self.assertIn("Not enough", self.change("USD", "EUR", 100001, status=400)["detail"])
        self.assertIn("You have 0.00 EUR", self.change("EUR", "USD", 1, status=400)["detail"])
        self.change("USD", "JPY", 100)
        self.assertIn("You have 15,000 JPY", self.change("JPY", "USD", 16000, status=400)["detail"])
        self.assertIn("too small", self.change("JPY", "USD", 0.4, status=400)["detail"])
        self.change("USD", "EUR", 50, preview=True)
        self.assertEqual(len(self.check()["currencies"]), 1)

    def test_a_portfolio_in_another_currency(self):
        second = self.send("POST", "portfolios", {"name": "Two", "currency": "CAD", "start": 5000})["id"]
        self.send("POST", "currencies/exchange", {"sell": "CAD", "buy": "USD", "amount": 1250}, second)
        p = self.check(second)
        self.assertEqual((p["cash"], p["currencies"][0]["amount"], p["total"]), (3750, 1000, 5000))
        self.assertEqual(self.send("GET", "portfolio")["currencies"], [])


class Everywhere(World):
    def mixed(self):
        self.buy(10)
        self.short("BBB", 10)
        self.bond()
        self.bond(name="CAN1")
        self.change("USD", "EUR", 1000)
        self.go("2026-11-17", AAA=110)

    def test_everything_together(self):
        self.mixed()
        p = self.check()
        self.assertEqual((len(p["bonds"]), len(p["currencies"]), len(p["shorts"]), len(p["interest"])), (2, 1, 1, 2))
        self.send("POST", "cash", {"kind": "add", "amount": 50})
        self.check()
        self.send("GET", "tax?country=US&income=50000&choice=single")
        self.send("POST", "rebalance", {"targets": {"AAA": 1}})

    def test_before_the_market_opens(self):
        self.go("2026-10-15", 8)
        for rows in self.prices.values():
            rows.pop("2026-10-15")
        self.bond()
        self.change("USD", "EUR", 1000)
        self.assertIsNotNone(self.check()["today"])

    def test_without_the_trading_days(self):
        self.bond()
        self.change("USD", "EUR", 1000)
        del self.prices["^GSPC"]
        self.go("2026-10-20")
        self.check()

    def test_the_export(self):
        self.mixed()
        with patch("backend.portfolio.reports.export.collect", side_effect=HTTPException(502, "No report in this test")):
            book = self.web.get("/api/export/portfolio.xlsx")
        import openpyxl
        found = openpyxl.load_workbook(io.BytesIO(book.content))
        self.assertEqual([found[s].max_row for s in ("Bonds and currencies", "Bond and currency trades", "Bond payments")], [4, 4, 3])
        self.assertNotIn("Not included", str([c.value for s in found for c in s[1]]))

    def test_why_the_account_beat_the_index(self):
        """What each part added has to come to the whole difference with bonds and currencies too."""
        import numpy as np
        from backend.portfolio import outperformance
        self.mixed()
        with app.portfolios.use(app.portfolios.FIRST):
            past = app.account_history()
        days = [d for d, _ in past["sp500"] if d >= DAYS[-2]]
        rate = lambda key, day: currencies.converter(outperformance.currency_of(key), "USD", days[0])(day)
        walked = outperformance.follow(past, days, rate)
        index = pd.DatetimeIndex(days[1:])
        none = pd.DataFrame({"Banks": np.zeros(len(index))}, index=index)
        group = outperformance.group_finder({"AAA": "Banks"})
        effects, facts = outperformance.split(walked, {"total": pd.Series(0.0, index), "parts": none, "returns": none, "currency": "USD"}, np.zeros(len(index)), group, outperformance.currency_of)
        self.assertAlmostEqual(float(np.prod(1 + facts["mine"])), self.check()["total"] / 100000, 6)
        np.testing.assert_allclose(sum(effects.values()), facts["mine"], atol=1e-12)
        self.assertEqual({outperformance.BONDS, outperformance.MONEY, outperformance.OTHER, "Banks"}, set(facts["group"].values()))

    def test_removing_a_portfolio_removes_these_too(self):
        second = self.send("POST", "portfolios", {"name": "Two", "currency": "USD", "start": 50000})["id"]
        self.send("POST", "bonds/trade", {"id": "AAA1", "side": "buy", "face": 1000}, second)
        self.send("POST", "currencies/exchange", {"sell": "USD", "buy": "EUR", "amount": 10}, second)
        self.go("2026-11-17")
        self.check(second)
        self.send("DELETE", f"portfolios/{second}")
        with closing(sqlite3.connect(self.folder / "trades.db")) as con:
            self.assertEqual([con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("bond_trades", "bond_payments", "currency_trades")], [0, 0, 0])


if __name__ == "__main__":
    unittest.main()
