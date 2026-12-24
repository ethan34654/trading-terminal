"""Checks of the Excel and PowerPoint reports on made-up numbers.
Run with: python -m unittest test_report"""
import io
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException

import portfolios
import report
from look_through import UNLISTED
from report_excel import write_report
from report_slides import write_slides

DAYS = ["2026-01-30", "2026-02-02", "2026-02-27", "2026-03-31"]


def holding(symbol, qty, avg, price):
    return {"symbol": symbol, "qty": qty, "avg": avg, "price": price, "value": qty * price, "pnl": qty * (price - avg), "price_date": DAYS[-1], "currency": "USD", "local_price": price}


def account(*holdings, cash=500.0):
    total = cash + sum(h["value"] for h in holdings)
    return {"currency": "USD", "cash": cash, "total": total, "return": total - 1000, "start": 1000.0, "cash_changes": [], "realized": 0.0, "dividends": [], "others": 0, "holdings": list(holdings), "trades": [[1]], "other_trades": []}


def row(gain, **more):
    return {"return": gain, "worst_drop": -0.1, "volatility": None, "sharpe": None, "sortino": None, "beta": None, **more}


def full():
    """A report with every part. The numbers only have to fit together where a check looks at them."""
    found = {
        "benchmarks": {"rows": {"account": row(0.2), "SPY": row(0.1)}, "about": {"SPY": "500 companies"}, "times": DAYS, "lines": {"account": [1, 1.1, 1.0, 1.2], "SPY": [1, 1.02, 1.05, 1.1]}, "days": 3, "min_days": 60,
                       "risk_free": 0.04, "risk_free_day": DAYS[-1], "missing": ["XYZ"]},
        "risk": {"drop": {"worst": {"part": 0.1, "from": {"time": DAYS[1]}, "to": {"time": DAYS[2]}}}},
        "metrics": {"account": {"volatility": 0.2, "beta": 1.1}, "together": {"sharpe": 0.5, "sortino": 0.7}, "stocks": [{"symbol": "AAA", "beta": 1.2, "sharpe": 0.4, "sortino": None}], "left_out": {"NEW": "it is too new"}, "to": DAYS[-1]},
        "loss": {"var": 0.02, "shortfall": 0.03, "var_money": 24.0, "shortfall_money": 36.0, "market": {"var": 0.015}, "confidence": 0.95, "period": "day", "from": DAYS[0], "to": DAYS[-1],
                 "method": {"name": "Value at risk", "formula": "=the worst days", "notes": ["A note."], "inputs": [{"name": "Account value", "value": 1200.0, "unit": "money", "kind": "market price", "source": "Yahoo", "as_of": DAYS[-1]}]}},
        "by_holding": {"stocks": [{"symbol": "AAA", "money": 0.7, "risk": 0.9, "volatility": 0.3}, {"symbol": "BBB", "money": 0.3, "risk": 0.1, "volatility": 0.1}], "volatility": 0.2, "separately": 0.25, "from": DAYS[0], "to": DAYS[-1]},
        "factors": {"mix": {"factors": [{"name": "Market", "value": 1.0, "low": 0.9, "high": 1.1, "clear": True}]}, "from": DAYS[0], "to": DAYS[-1]},
        "selling": {"sizes": [{"markets": [{"key": "crisis", "days": 0.01, "cost": 0.0001}]}], "to": DAYS[-1]},
        "stress": {"crashes": [{"name": "Covid crash", "from": "2020-02-19", "to": "2020-03-23", "market": -0.34, "account": -0.3, "amount": -360.0, "estimated": 0.0}], "to": DAYS[-1]},
        "why": {"name": "S&P 500", "yours": 0.2, "index": 0.1, "effects": {"sectors": 0.03, "picks": 0.09, "cash": -0.02, "rest": 0.0}, "from": DAYS[0], "to": DAYS[-1],
                "sectors": [{"name": "Technology", "weight": 0.7, "index_weight": 0.3, "return": 0.2, "index_return": 0.1, "from_sector": 0.01, "from_picks": 0.02}], "periods": [{"name": "Feb 2026", "yours": 0.1, "index": 0.05}]},
        "profit": {"stocks": [{"symbol": "AAA", "bought": 500.0, "sold": 0, "value": 700.0, "dividends": 0, "profit": 200.0, "held": True}, {"symbol": "BBB", "bought": 310.0, "sold": 0, "value": 300.0, "dividends": 0, "profit": -10.0, "held": True}]},
        "inside": {"companies": [{"name": "AAA", "title": "Aaa & Co", "value": 800.0, "from": {"AAA": 700.0, "BBB": 100.0}}], "smaller": {"count": 2, "value": 50.0, "direct": 0},
                   "not_companies": [{"name": UNLISTED, "value": 150.0, "from": {"BBB": 150.0}}], "gray": [UNLISTED],
                   **{k: [{"name": "Technology", "value": 1000.0, "from": {"AAA": 700.0, "BBB": 300.0}}] for k in ("sectors", "countries")}, "warnings": [], "funds": ["BBB"]},
        "journal": {"trades": [{"id": 1, "ts": f"{DAYS[1]} 16:00:00", "symbol": "AAA", "side": "buy", "reason": "Looks cheap", "note": "=1+1 " + "long " * 500}, {"id": 2, "ts": f"{DAYS[1]} 16:00:00", "symbol": "SOLD", "side": "buy", "reason": "Other", "note": ""}]},
        "outcomes": {"1": {"profit": 200.0, "cost": 500.0}},
        "tape": {"items": [{"name": "S&P 500", "digits": 2, "price": 7000.0, "date": DAYS[-1], "yield": False, "change": 0.01}, {"name": "US 10Y", "digits": 2, "price": 4.0, "date": DAYS[-1], "yield": True, "change": -0.02}], "open": False},
        "market": {"stocks": {"rising": 5, "count": 10, "over_200": 0.5}, "sectors": [{"name": n, "fund": "X", "month": m} for n, m in (("Energy", 0.02), ("S&P 500", 0.03), ("Utilities", -0.01))], "volatility": {"vix": 15.0, "rank": 0.2}},
        "economy": {"series": {f"us_{k}": {"points": [["2026-02-01", 3.0]], "source": "FRED"} for k, _ in report.ECONOMY}, "failed": []},
        "news": {"articles": [{"time": f"{DAYS[-1]}T10:00:00+00:00", "title": "A headline", "about": ["AAA"], "source": "Somewhere", "url": "https://example.com/a"}]},
    }
    models = [{"model": "dcf", "value": 150.0, "low": 120.0, "high": 180.0, "missing": None}, {"model": "dividends", "value": None, "missing": "It pays no dividend."}, {"model": "residual", "value": 80.0, "missing": None},
              {"model": "comparable", "value": None, "missing": None, "warnings": ["Too different"]}, {"model": "reverse", "value": None, "missing": None, "implied": 0.1, "past": 0.05}]
    valued = {"AAA": {"name": "Aaa & Co", "price": 140.0, "models": models, "market": {"targetLowPrice": 130, "targetHighPrice": None}}, "BBB": "BBB isn't a single company"}
    return report.Report("Mine & yours", "USD", datetime(2026, 4, 1, tzinfo=timezone.utc), account(holding("AAA", 5, 100.0, 140.0), holding("BBB", 3, 110.0, 100.0), cash=200.0), found, {"Headlines": "No answer"}, valued)


def bare():
    """Only the account loaded."""
    return report.Report("Mine", "JPY", datetime(2026, 4, 1, tzinfo=timezone.utc), account(holding("AAA", 5, 100.0, 90.0)), {}, {name: "No answer" for _, _, name in report.ASKED.values()}, {"AAA": "No answer"})


HOLDINGS = ([("Stock", "text"), ("Shares", "number"), ("Average cost", "price"), ("Latest price", "price"), ("Total cost", "money"), ("Value", "money"), ("Unrealized profit", "gain"), ("Unrealized profit %", "change"), ("Part of account", "bar")],
            [["AAA", 5, 100.0, 140.0, 500.0, 700.0, 200.0, 0.4, 700 / 1200], ["BBB", 3, 110.0, 100.0, 330.0, 300.0, -30.0, -1 / 11, 300 / 1200], ["Cash", None, None, None, None, 200.0, None, None, 200 / 1200]])


class Excel(unittest.TestCase):
    def book(self, found, values=True):
        import openpyxl
        return openpyxl.load_workbook(io.BytesIO(write_report(found, [("Portfolio", "Mine")], {"Holdings": HOLDINGS})), data_only=values)

    def test_every_part_has_a_sheet(self):
        book = self.book(full())
        self.assertEqual(book.sheetnames, ["Summary", "Performance", "Allocation", "Risk", "Attribution", "Theses", "Valuation", "Market", "News", "Method", "Daily values", "Holdings"])
        self.assertTrue(all(len(book[name]._charts) for name in ("Summary", "Performance", "Allocation", "Risk", "Attribution", "Market")))
        self.assertEqual([c.value for c in book["Daily values"][5]][1:], [120, 110])

    def test_formulas_give_the_values_that_were_written(self):
        now, formulas = self.book(full())["Holdings"], self.book(full(), False)["Holdings"]
        self.assertEqual([formulas[c].value for c in ("E2", "F2", "G2", "H2", "F5")], ["=B2*C2", "=B2*D2", "=F2-E2", "=D2/C2-1", "=SUM(F2:F4)"])
        self.assertEqual([now[c].value for c in ("E2", "F2", "G2", "F5")], [500, 700, 200, 1200])
        cell = formulas["I2"].value.split("!")[1].replace("$", "")
        self.assertEqual(self.book(full())["Summary"][cell].value, 1200)    # the account value

    def test_text_is_never_a_formula(self):
        note = next(c for r in self.book(full(), False)["Theses"].iter_rows() for c in r if str(c.value).startswith("=1+1"))
        self.assertEqual(note.data_type, "s")

    def test_what_is_missing_is_named(self):
        book = self.book(bare())
        self.assertEqual(book.sheetnames, ["Summary", "Valuation", "Method", "Holdings"])
        told = [r[0].value for r in book["Summary"].iter_rows()]
        self.assertTrue({name for _, _, name in report.ASKED.values()} <= set(told))

    def test_without_a_report_the_lists_remain(self):
        self.assertEqual(self.book(None).sheetnames, ["Summary", "Holdings"])


class Slides(unittest.TestCase):
    def deck(self, found):
        from pptx import Presentation
        return Presentation(io.BytesIO(write_slides(found)))

    def titles(self, deck):
        return [s.shapes.title.text for s in deck.slides]

    def test_every_part_has_a_slide(self):
        deck = self.deck(full())
        titles = self.titles(deck)
        self.assertEqual(titles[:4], ["Mine & yours", "Up 20.0%, 10.0 percentage points ahead of SPY", "The account beat SPY", "AAA is the largest of 2 holdings"])
        self.assertIn("Stock picks did the most to put the account ahead of the S&P 500", titles)
        self.assertIn("1 of 2 US sectors rose over the past month", titles)    # the S&P 500's own row isn't a sector
        self.assertEqual(titles[-1], "What is left out")
        self.assertGreaterEqual(sum(shape.has_chart for s in deck.slides for shape in s.shapes), 8)

    def test_everything_stays_on_the_slide(self):
        many = full()
        many.account["holdings"] = [holding(f"S{i}", 1, 10.0, 11.0) for i in range(40)]
        many.found["journal"]["trades"] = [{"id": i, "ts": f"{DAYS[1]} 16:00:00", "symbol": f"S{i}", "side": "buy", "reason": "Other", "note": "word " * 80} for i in range(40)]
        deck = self.deck(many)
        for slide in deck.slides:
            for shape in slide.shapes:
                self.assertLessEqual(shape.left + shape.width, deck.slide_width, slide.shapes.title.text)
                self.assertLessEqual(shape.top + shape.height, deck.slide_height, slide.shapes.title.text)
        told = [row.cells[0].text for s in deck.slides if s.shapes.title.text.startswith("Why each stock") for shape in s.shapes if shape.has_table for row in list(shape.table.rows)[1:]]
        self.assertEqual(told, [f"S{i}" for i in range(40)])

    def test_only_the_account(self):
        titles = self.titles(self.deck(bare()))
        self.assertEqual((titles[1], titles[-1]), ("The account is worth ¥950", "What is left out"))


class Collecting(unittest.TestCase):
    def test_asks_about_the_open_portfolio_and_keeps_the_reasons(self):
        app = FastAPI()

        @app.get("/api/one")
        def one(add: int = 0):
            return {"answer": 1 + add}

        @app.get("/api/two")
        def two():
            raise HTTPException(502, "No answer today")
        seen = []

        async def watched(scope, receive, send):
            seen.append(dict(scope["headers"])[b"x-portfolio"])
            await app(scope, receive, send)
        ask = report.finder(watched)
        with portfolios.use(SimpleNamespace(id=7)):
            self.assertEqual(ask("/api/one", add=2), {"answer": 3})
            with self.assertRaises(HTTPException) as problem:
                ask("/api/two")
        self.assertEqual((problem.exception.status_code, problem.exception.detail, seen), (502, "No answer today", [b"7", b"7"]))

    def test_one_failure_doesnt_stop_the_report(self):
        def ask(path, **options):
            if path == "/api/portfolio":
                return account(holding("AAA", 5, 100.0, 90.0))
            if path == "/api/news":
                return {"articles": []}
            raise HTTPException(502, "Down")
        found = report.collect(ask)
        self.assertEqual((list(found.found), found.missing["Attribution"], found.valued), (["news"], "Down", {"AAA": "Down"}))

    def test_nothing_to_report(self):
        with self.assertRaises(HTTPException) as problem:
            report.collect(lambda path, **_: {**account(), "trades": []})
        self.assertEqual(problem.exception.status_code, 400)

    def test_every_address_exists(self):
        import app
        known = app.app.openapi()["paths"]
        self.assertEqual([path for path, _, _ in report.ASKED.values() if path not in known], [])
        self.assertIn("/api/valuation/{symbol}", known)


if __name__ == "__main__":
    unittest.main()
