"""Checks of the sources and calculations behind the numbers, on made-up answers. Run with: python -m unittest tests.test_sources

What the box shows has to give the number that was clicked, so these work each figure out again from its own inputs.
"""
import logging
import re
import unittest
from unittest.mock import patch

from backend.common import sources
from backend.common.shared import FRONTEND
from backend.research import dcf
from backend.trails import DELAYED, ESTIMATED, MISSING, account, company as companies, detail, explained, figure, markets, risk
from tests.test_valuation import company

HELD = {"symbol": "MADE", "qty": 10, "avg": 100.0, "price": 110.0, "value": 1100.0, "pnl": 100.0, "price_date": "2026-12-23", "old_price": False, "currency": "USD", "rate": 1, "local_price": 110.0, "rate_pnl": 0}
PORTFOLIO = {"currency": "USD", "holdings": [HELD], "cash": 4000.0, "free": 4000.0, "others": 0, "other_cash": {}, "total": 5100.0, "start": 4900.0, "bought": 1000.0, "sold": 0, "today": None,
             "cash_changes": [{"date": "2026-12-01", "amount": 90.0}], "dividends": [{"symbol": "MADE", "date": "2026-12-02", "amount": 10.0}], "trades": []}


def find(trail, name):
    return next(f for f in trail if name in (f["name"], *f.get("also", ())))


def inputs(found):
    return {i["name"]: i["value"] for i in found["inputs"]}


class Account(unittest.TestCase):
    def test_the_inputs_give_the_number(self):
        trail = account.portfolio(PORTFOLIO)
        self.assertEqual(sum(inputs(find(trail, "Account value")).values()), PORTFOLIO["total"])
        x = inputs(find(trail, "Total return"))
        self.assertEqual(x["Account value"] - x["Starting cash"] - x["Cash added or removed"], 110)
        x = inputs(find(trail, "Cash"))
        self.assertEqual(x["Starting cash"] + x["Cash added or removed"] - x["Bought"] + x["Sold"] + x["Dividends"], PORTFOLIO["cash"])
        x = inputs(find(trail, "Unrealized")["rows"]["MADE"])
        self.assertEqual(x["Shares"] * (x["Price"] - x["Avg cost"]), HELD["pnl"])

    def test_an_old_price_is_marked(self):
        trail = account.portfolio({**PORTFOLIO, "holdings": [{**HELD, "old_price": True}]})
        self.assertEqual([find(trail, "Account value")["mark"], find(trail, "Price")["rows"]["MADE"]["mark"]], [DELAYED, DELAYED])
        self.assertNotIn("mark", find(account.portfolio(PORTFOLIO), "Account value"))

    def test_sharpe_and_beta(self):
        row = {"volatility": 0.2, "beta": 0.8, "average": 0.13, "sharpe": 0.45, "sortino": 0.6}
        answer = {"from": "2025-12-23", "to": "2026-12-23", "risk_free": 0.04, "risk_free_day": "2026-12-23", "risk_free_name": "yield of 3-month US Treasury bills", "risk_free_source": "Yahoo Finance", "total": 5100.0, "left_out": {"NEW": "it has too few prices"},
                  "market": {**row, "volatility": 0.16}, "stocks": [{"symbol": "MADE", **row}], "together": row, "account": {"volatility": 0.05, "beta": 0.2}}
        trail = risk.metrics(answer)
        x = inputs(find(trail, "Sharpe ratio of your stocks"))
        self.assertAlmostEqual((x["Average return a year"] - x["Safe rate"]) / x["Volatility"], row["sharpe"])
        x = inputs(find(trail, "Beta")["rows"]["MADE"])
        self.assertAlmostEqual(x["Correlation with the S&P 500"] * x["Volatility"] / x["Volatility of the S&P 500"], row["beta"])
        x = inputs(find(trail, "Volatility of your account"))
        self.assertAlmostEqual(x["Volatility of your stocks"] * x["Part of your account in stocks"], 0.05)
        self.assertEqual(find(trail, "Sharpe ratio of your stocks")["mark"], MISSING)
        self.assertIn("NEW", find(trail, "Sharpe ratio of your stocks")["why"])


class Dcf(unittest.TestCase):
    def answer(self, beta=1.2, **typed):
        data = company(beta=beta)
        with patch.object(dcf, "load", lambda s: data), patch.object(dcf, "latest_price", lambda s: 20.0), patch.object(dcf, "treasury_yield", lambda: (0.04, "2026-12-23")):
            return dcf.dcf("MADE", **{"growth": None, "discount": None, "terminal": None, **typed})

    def test_wacc_from_its_inputs(self):
        r = self.answer()
        found = find(r["trail"], "Discount rate (WACC)")
        x = inputs(found)
        equity, debt = x["Market value of its shares"], x["Debt"]
        self.assertAlmostEqual((equity * x["Cost of equity"] + debt * x["Cost of debt"] * (1 - x["Tax rate"])) / (equity + debt), r["inputs"]["discount"])
        x = inputs(find(r["trail"], "Cost of equity"))
        self.assertAlmostEqual(x["Risk-free rate"] + x["Beta"] * x["Equity risk premium"], r["assumptions"]["equity_cost"])

    def test_each_case_adds_up(self):
        r = self.answer()
        for case in r["cases"]:
            x = inputs(find(r["trail"], f"{case['case'].capitalize()} case"))
            self.assertAlmostEqual((sum(v for n, v in x.items() if "in today's money" in n) + x["Cash"] - x["Debt"] - x["Part of other owners"]) / x["Shares"], case["value"])
            # The years after year 5 are what is left over, so they are worked out once more by themselves
            self.assertAlmostEqual(x["All years after year 5, in today's money"] / sum(v for n, v in x.items() if "in today's money" in n), case["terminal_share"])

    def test_says_where_a_rate_is_from(self):
        typed = find(self.answer(discount=9.0)["trail"], "Discount rate (WACC)")
        self.assertEqual(typed["kind"], "your choice")
        self.assertIn("You typed", typed["notes"][0])
        self.assertIn("never goes below", find(self.answer(beta=0.1)["trail"], "Discount rate (WACC)")["notes"][0])

    def test_no_value_is_explained(self):
        found = find(self.answer(discount=2.0)["trail"], "Base case")
        self.assertEqual(found["mark"], MISSING)


class Marks(unittest.TestCase):
    NOW = 1_800_000_000
    QUOTE = {"at": NOW - 60, "exchange": "Nasdaq", "delay": 0, "real_time": True, "open": True}

    def test_late_prices(self):
        self.assertNotIn("mark", sources.price_row(self.QUOTE, self.NOW))
        late = sources.price_row({**self.QUOTE, "at": self.NOW - 900}, self.NOW)
        self.assertEqual((late["mark"], late["why"]), (DELAYED, "This price is 15 minutes old."))
        closed = sources.price_row({**self.QUOTE, "at": self.NOW - 90000, "open": False}, self.NOW)    # the last price there is isn't late
        self.assertNotIn("mark", closed)
        self.assertIn("closed", closed["notes"][0])
        self.assertEqual(sources.price_row(None, self.NOW)["mark"], MISSING)

    def test_how_late(self):
        self.assertIn("15 minutes late", sources.how_late({**self.QUOTE, "real_time": False, "delay": 15}))
        self.assertIn("without saying", sources.how_late({**self.QUOTE, "real_time": False}))

    def test_open_markets_and_monthly_averages(self):
        index = {"symbol": "^X", "name": "Index", "at": self.NOW, "date": "2027-01-15", "open": True}
        trail = markets.world({"regions": [{"indexes": [index, {**index, "name": "Closed", "open": False}]}], "missing": []})
        rows = find(trail, "Level")["rows"]
        self.assertEqual([rows["Index"].get("mark"), rows["Closed"].get("mark")], [DELAYED, None])

    def test_estimates(self):
        fact = {"name": "Forward P/E", "value": 12.0, "period": "", "missing": None}
        trail = companies.stock({"price": 20.0, "currency": "USD", "price_date": "Dec 23, 2026", "groups": [{"facts": [fact, {**fact, "name": "P/E", "value": None, "missing": "It made a loss"}]}]})
        self.assertEqual([find(trail, "Forward P/E")["mark"], find(trail, "P/E")["mark"], find(trail, "P/E")["why"]], [ESTIMATED, MISSING, "It made a loss"])


class Trail(unittest.TestCase):
    def test_a_mistake_never_costs_the_numbers(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.assertEqual(explained({"total": 5}, lambda r: r["not there"]), {"total": 5})
        self.assertEqual(explained([1], lambda r: []), [1])
        answer = {"total": 5}
        self.assertEqual(explained(answer, lambda r: [figure("Total")])["total"], 5)
        self.assertNotIn("trail", answer)    # what a file keeps in memory stays as it was

    def test_only_what_is_known(self):
        self.assertEqual(detail(source="Yahoo Finance"), {"source": "Yahoo Finance"})
        self.assertNotIn("as_of", figure("Total"))

    def test_every_place_on_the_page_gets_a_trail(self):
        """Each address in sources.js is one that the app answers with a trail."""
        from backend.app import app
        found = re.search(r"const PLACES = \[(.*?)\]\.map", (FRONTEND / "common/sources.js").read_text(encoding="utf-8"), re.S)[1]
        places = set(re.findall(r'\["(/api/[^"]+)"', found))
        self.assertGreater(len(places), 40)
        traced = set()

        def collect(routes):
            for route in routes:
                path = getattr(route, "path", "")
                if hasattr(getattr(route, "endpoint", None), "__wrapped__"):
                    traced.add(re.sub(r"\{[^}]+\}", "*", path))
                for inner in (getattr(route, "routes", None), getattr(getattr(route, "original_router", None), "routes", None)):
                    if inner and route is not app:
                        collect(inner)
        collect(app.routes)
        self.assertEqual({p for p in places if (p + "*" if p.endswith("/") else p) not in traced} - {"/api/sources/prices"}, set())


if __name__ == "__main__":
    unittest.main()
