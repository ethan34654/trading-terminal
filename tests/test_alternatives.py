"""Checks of REIT figures, real estate exposure and private investments on made-up numbers. Run with: python -m unittest tests.test_alternatives"""
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.alternatives import private_investments as pi
from backend.alternatives import real_estate as re
from backend.portfolio import portfolios

TODAY = date(2026, 12, 23)


def answer(**types):
    """Yahoo's form of {type: {day: value}}."""
    return [{"meta": {"type": [kind]}, kind: [{"asOfDate": d, "reportedValue": {"raw": v}} for d, v in points.items()]} for kind, points in types.items()]


def statements(profit=100.0, one_off=20.0, joint=0.0):
    years = {"2024-12-31": 1, "2025-12-31": 1.1}
    at = lambda v: {d: v * k for d, k in years.items()}
    now = lambda v: {"2026-09-30": v}
    return answer(annualNetIncomeCommonStockholders=at(profit), annualReconciledDepreciation=at(150.0), annualTotalUnusualItems=at(one_off), annualOrdinarySharesNumber={"2024-12-31": 100.0, "2025-12-31": 100.0},
                  trailingNetIncomeCommonStockholders=now(profit * 1.2), trailingReconciledDepreciation=now(180.0), trailingTotalUnusualItems=now(one_off), trailingNormalizedEBITDA=now(400.0),
                  trailingInterestExpense=now(100.0), trailingEarningsLossesFromEquityInvestments=now(joint),
                  quarterlyTotalDebt={"2026-06-30": 900.0, "2026-09-30": 1100.0}, quarterlyCashAndCashEquivalents={"2026-09-30": 100.0})


def reit(**other):
    return {"symbol": "AAA", "name": "A", "kind": "Offices", "price": 40.0, "cap": 4000.0, "shares": 100.0, "dividend": 2.1, "currency": "USD", "comparable": True, "at": 0, "book": 1.0, **other}


class Reits(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(re.kind_of("REIT—Retail"), "Shops and malls")
        self.assertEqual(re.kind_of("REIT - Hotel & Motel"), "Hotels")
        self.assertEqual(re.kind_of("REIT—Moon"), "Other")
        self.assertIsNone(re.kind_of("Real Estate Services"))
        self.assertIsNone(re.kind_of(None))

    def test_the_figures_of_one(self):
        row = re.value_of(reit(), re.work_out(statements(), TODAY))
        self.assertAlmostEqual(row["ffo"], (120 + 180 - 20) / 100)
        self.assertAlmostEqual(row["p_ffo"], 40 / 2.8)
        self.assertAlmostEqual(row["payout"], 2.1 / 2.8)
        self.assertAlmostEqual(row["property_yield"], 400 / 5000)    # 4000 of shares and 1000 of debt after cash
        self.assertAlmostEqual(row["debt_part"], 1000 / 5000)
        self.assertAlmostEqual(row["cover"], 4)
        self.assertAlmostEqual(row["growth"], 0.1)
        self.assertEqual((row["until"], row["balance_day"], row["doubt"]), ("2026-09-30", "2026-09-30", None))

    def test_a_loss_has_no_multiple(self):
        row = re.value_of(reit(), re.work_out(statements(profit=-300), TODAY))
        self.assertLess(row["ffo"] or -1, 0)
        self.assertIsNone(row["p_ffo"])
        self.assertIsNone(row["payout"])

    def test_doubts(self):
        self.assertEqual(re.value_of(reit(), re.work_out(statements(joint=-60.0), TODAY))["doubt"], "joint")
        self.assertEqual(re.value_of(reit(), re.work_out(statements(one_off=200.0), TODAY))["doubt"], "apart")

    def test_lenders_and_foreign_ones_have_no_ffo(self):
        figures = re.work_out(statements(), TODAY)
        for other in ({"kind": re.LENDERS}, {"comparable": False}):
            row = re.value_of(reit(**other), figures)
            self.assertEqual([row[k] for k in ("ffo", "p_ffo", "property_yield", "debt_part", "cover")], [None] * 5)
            self.assertAlmostEqual(row["yield"], 2.1 / 40)

    def test_old_or_missing_statements_give_nothing(self):
        self.assertIsNone(re.work_out(statements(), date(2029, 1, 1))["year"])
        self.assertEqual(re.work_out([], TODAY), {"year": None, "years": [], "balance": None})
        self.assertIsNone(re.value_of(reit(), None)["ffo"])

    def test_kinds_are_weighted_by_size_and_use_the_middle(self):
        rows = [{**reit(cap=c), "month": 0, "ytd": 0, "year": y, "yield": 0.05, "p_ffo": p, "property_yield": None, "debt_part": 0.3, "payout": 0.5, "growth": None} for c, y, p in ((300, 0.1, 10), (100, -0.1, 12), (100, None, 50))]
        found = re.by_kind(rows)[0]
        self.assertAlmostEqual(found["year"], 0.05)
        self.assertEqual((found["p_ffo"], found["property_yield"], found["count"]), (12, None, 3))

    def test_mortgage_payment(self):
        self.assertAlmostEqual(re.payment(500_000, 6), 2398.20, places=2)    # the textbook payment on 400,000 at 6% over 30 years
        self.assertAlmostEqual(re.payment(450_000, 0), 1000)


class YourRealEstate(unittest.TestCase):
    def look(self, holdings, own=()):
        facts = {"O": {"name": "Realty", "fund": False, "sector": "Real Estate"}, "AAPL": {"name": "Apple", "fund": False, "sector": "Technology"},
                 "SPY": {"name": "SPDR", "fund": True, "sector": None}, "HIDDEN": None}
        inside = {"part": 0.1, "known": 1, "companies": [{"symbol": "PLD", "name": "Prologis", "part": 0.04}], "source": "a list", "date": "2026-12-22"}
        with mock.patch.object(re.xray, "facts_for", facts.get), mock.patch.object(re, "sector_inside", return_value=inside), \
                mock.patch.object(re, "company", return_value={"industry": "REIT - Retail"}), mock.patch.object(re, "reit_list", return_value={"PLD": {"name": "Prologis", "kind": "Warehouses and storage"}}):
            return re.mine({"currency": "USD", "total": 10_000, "holdings": [{"symbol": s, "value": v} for s, v in holdings.items()]}, list(own))

    def test_direct_inside_funds_and_own(self):
        house = {"kind": "property", "name": "Flat", "worth": 3000, "value": 9000, "owed": 6000, "rate": 1, "day": "2026-12-01"}
        r = self.look({"O": 1000, "AAPL": 5000, "SPY": 2000, "HIDDEN": 100}, [house, {**house, "kind": "equity", "worth": 500}])
        self.assertEqual(r["totals"], {"stock": 1000, "fund": 200, "own": 3000})
        self.assertEqual(r["everything"], 13_500)
        self.assertEqual({k: round(v, 6) for k, v in r["kinds"]}, {re.OWN: 3000, "Shops and malls": 1000, "Warehouses and storage": 80, re.UNSORTED: 120})
        self.assertAlmostEqual(sum(v for _, v in r["kinds"]), r["total"])
        self.assertEqual(r["unknown"], ["HIDDEN"])

    def test_a_reit_counts_even_without_company_data(self):
        self.assertEqual(self.look({"PLD": 700})["totals"]["stock"], 700)

    def test_none(self):
        self.assertEqual(self.look({"AAPL": 5000})["rows"], [])


class Arithmetic(unittest.TestCase):
    def test_yearly_return(self):
        flows = [(date(2020, 1, 1), 100.0), (date(2021, 1, 1), -10.0)]
        end = date(2022, 1, 1)
        rate = pi.yearly_return(flows, 105.0, end)
        self.assertAlmostEqual(pi.balance_at(rate, flows, end), 105, places=6)
        self.assertAlmostEqual(pi.yearly_return([(date(2020, 1, 1), 100.0)], 121.0, date(2021, 12, 31)), 0.1, places=3)

    def test_no_yearly_return_in_the_first_year_or_without_payments(self):
        self.assertIsNone(pi.yearly_return([(date(2021, 6, 1), 100.0)], 150.0, date(2022, 1, 1)))
        self.assertIsNone(pi.yearly_return([], 150.0, date(2022, 1, 1)))

    def test_everything_lost(self):
        self.assertIsNone(pi.yearly_return([(date(2020, 1, 1), 100.0)], 0.0, date(2022, 1, 1)))

    def test_against_the_market(self):
        price = {date(2020, 1, 1): 100.0, date(2021, 1, 1): 150.0, date(2022, 1, 1): 200.0}.get
        flows = [(date(2020, 1, 1), 100.0), (date(2021, 1, 1), -30.0)]
        self.assertAlmostEqual(pi.against_market(flows, 160.0, date(2022, 1, 1), price), (30 * 200 / 150 + 160) / 200)    # the same as the market
        self.assertIsNone(pi.against_market([(date(2019, 1, 1), 100.0)], 160.0, date(2022, 1, 1), price))

    def test_a_payment_after_the_value(self):
        item = {"day": "2026-06-30", "value": 100.0, "owed": 40.0, "income": 5.0}
        found = pi.measure(item, [(date(2024, 1, 1), 50.0), (date(2026, 9, 1), 10.0)], lambda day: 1.0)
        self.assertEqual((found["irr"], found["market"], found["late"], found["paid"], found["net"]), (None, None, True, 60, 60))
        self.assertEqual(found["multiple"], 1)
        self.assertEqual(found["owed_part"], 0.4)

    def test_a_wrong_day_goes_and_a_real_fall_stays(self):
        days = pd.bdate_range(end="2026-12-22", periods=8)
        self.assertEqual(len(pi.without_spikes(pd.Series([100, 101, 100, 145, 101, 100, 80, 81.0], days))), 7)

    def test_groups_start_together(self):
        days = pd.bdate_range("2024-01-01", periods=30)
        market = pd.Series(np.linspace(100, 200, 30), days)
        lines = pi.group_lines({"BX": market * 2, "KKR": market * 0 + 5.0, "TPG": market.iloc[20:]}, market)
        self.assertEqual(lines["firms"]["members"], ["BX", "KKR"])    # TPG is too new
        self.assertEqual((lines["firms"]["rows"][0][1], lines["firms"]["rows"][-1][1], lines["SPY"]["rows"][-1][1]), (100, 150, 200))


class YourList(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.connect = lambda: portfolios.connect(Path(folder.name) / "trades.db")
        app = FastAPI()

        def broken():
            raise HTTPException(502, "No prices")
        app.include_router(pi.private_investments_router(self.connect, broken))
        self.web = TestClient(app)
        for patch in (mock.patch.object(pi, "finished_closes", return_value=None), mock.patch.object(pi.currencies, "rate", lambda a, b, day=None: 1 if a == b else 0.5)):
            patch.start()
            self.addCleanup(patch.stop)
        self.item = {"kind": "property", "name": " A  flat ", "currency": "CAD", "value": 1000, "day": "2026-01-01", "owed": 400, "income": 50}

    def test_add_change_and_remove(self):
        number = self.web.post("/api/private/mine", json={**self.item, "flows": [{"day": "2020-01-01", "amount": 300}]}).json()["id"]
        r = self.web.get("/api/private/mine").json()
        row = r["rows"][0]
        self.assertEqual((row["name"], row["net"], row["worth"], r["worth"], row["market"]), ("A flat", 600, 300, 300, None))
        self.assertEqual((r["account"], r["problem"]), (None, "No prices"))    # your own list doesn't need the account
        self.web.put(f"/api/private/mine/{number}", json={**self.item, "value": 2000})
        self.web.post(f"/api/private/mine/{number}/flows", json={"day": "2025-01-01", "amount": -100})
        row = self.web.get("/api/private/mine").json()["rows"][0]
        self.assertEqual((row["net"], row["received"], len(row["flows"])), (1600, 100, 2))
        self.web.delete(f"/api/private/mine/{number}/flows/{row['flows'][0]['id']}")
        self.assertEqual(len(self.web.get("/api/private/mine").json()["rows"][0]["flows"]), 1)
        self.web.delete(f"/api/private/mine/{number}")
        self.assertEqual(self.web.get("/api/private/mine").json()["rows"], [])
        with closing(self.connect()) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM main.private_flows").fetchone()[0], 0)

    def test_wrong_input(self):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        for wrong in ({"kind": "boat"}, {"name": " "}, {"currency": "XXX"}, {"day": tomorrow}, {"value": -1}, {"flows": [{"day": "2020-01-01", "amount": 0}]}):
            self.assertEqual(self.web.post("/api/private/mine", json={**self.item, **wrong}).status_code, 422, wrong)
        self.assertEqual(self.web.delete("/api/private/mine/9").status_code, 404)

    def test_each_portfolio_has_its_own(self):
        number = self.web.post("/api/private/mine", json=self.item).json()["id"]
        with portfolios.use(portfolios.Portfolio(2, "Other", "USD", 100)):
            self.assertEqual(pi.everything(self.connect, "USD"), [])
        self.assertEqual(pi.everything(self.connect, "USD")[0]["id"], number)


if __name__ == "__main__":
    unittest.main()
