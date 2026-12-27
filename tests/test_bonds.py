"""Checks of the Bonds tab's arithmetic and reading on made-up bonds. Run with: python -m unittest tests.test_bonds"""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest import mock

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.bonds import bond_lists
from backend.bonds import bond_math
from backend.bonds import bond_rates
from backend.bonds import bonds
from backend.common.shared import answer_errors
from backend.portfolio import portfolios

HEAD = "Name,Sector,Asset Class,Market Value,Par Value,CUSIP,Price,Duration,YTM (%),Maturity,Coupon (%),Yield to Worst (%),Real YTM (%),Market Currency,Effective Date"


def listing(*lines):
    return "\n".join(["A fund", 'Fund Holdings as of,"Dec 22, 2026"', "", HEAD, *lines, "", "small print"])


def line(name="APPLE INC", cusip="A1", price="95.00", ytm="5.00", worst="5.00", maturity='"Dec 22, 2036"', coupon="4.40", kind="Fixed Income", sector="Technology", currency="USD"):
    return f'{name},{sector},{kind},"9,600.00","10,000.00",{cusip},{price},7.50,{ytm},{maturity},{coupon},{worst},{ytm},{currency},"Dec 22, 2025"'


class Arithmetic(unittest.TestCase):
    def test_a_bond_at_its_coupon_costs_100(self):
        paid = bond_math.flows(5, date(2036, 12, 24), date(2026, 12, 24))
        self.assertEqual((len(paid.days), paid.accrued), (20, 0))
        self.assertAlmostEqual(bond_math.price_at(paid, 5), 100)

    def test_known_duration_and_convexity(self):
        # A 10-year 5% bond at 5%, as in textbooks: modified duration 7.79, Macaulay 7.99, convexity 73.6
        found = bond_math.measure(bond_math.flows(5, date(2036, 12, 24), date(2026, 12, 24)), 5, 5)
        self.assertAlmostEqual(found["modified"], 7.7946, 3)
        self.assertAlmostEqual(found["macaulay"], 7.9894, 3)
        self.assertAlmostEqual(found["convexity"], 73.63, 1)

    def test_a_bond_without_coupons_lasts_as_long_as_its_maturity(self):
        paid = bond_math.flows(0, date(2031, 12, 24), date(2026, 12, 24))
        found = bond_math.measure(paid, bond_math.yield_at(paid, 80), 0)
        self.assertAlmostEqual(found["macaulay"], 5)
        self.assertAlmostEqual((1 + found["yield"] / 200) ** 10, 1.25)

    def test_yield_and_price_agree_even_near_default(self):
        for coupon, price, often in ((1.375, 84.92, 2), (11, 0.5, 2), (4, 180, 1), (0, 99.9, 4)):
            paid = bond_math.flows(coupon, date(2031, 11, 15), date(2026, 12, 22), often)
            self.assertAlmostEqual(bond_math.price_at(paid, bond_math.yield_at(paid, price)), price, 5)

    def test_the_treasury_note_that_ishares_lists_at_4_87(self):
        paid = bond_math.flows(1.375, date(2031, 11, 15), date(2026, 12, 22))
        rate = bond_math.yield_at(paid, 84.92)
        self.assertAlmostEqual(rate, 4.87, 1)
        self.assertAlmostEqual(bond_math.measure(paid, rate, 1.375)["modified"], 4.62, 1)

    def test_accrued_interest_and_last_days_of_months(self):
        paid = bond_math.flows(6, date(2027, 8, 31), date(2026, 12, 1))
        self.assertEqual(paid.days, (date(2027, 2, 28), date(2027, 8, 31)))
        self.assertAlmostEqual(paid.accrued, 3 * 92 / 181)

    def test_impossible_bonds(self):
        with self.assertRaises(ValueError):
            bond_math.flows(5, date(2026, 12, 24), date(2026, 12, 24))
        self.assertIsNone(bond_math.yield_at(bond_math.flows(5, date(2030, 1, 1), date(2026, 1, 1)), 0))

    def test_convexity_brings_the_estimate_closer(self):
        paid = bond_math.flows(5, date(2046, 1, 1), date(2026, 1, 1))
        now, then = bond_math.measure(paid, 5, 5), bond_math.price_at(paid, 7)
        plain, bent = (100 * (1 + bond_math.moved(now["modified"], bend, 2)) for bend in (0, now["convexity"]))
        self.assertLess(abs(bent - then), abs(plain - then) / 3)


class Lists(unittest.TestCase):
    def test_reading(self):
        rows, day = bond_lists.read_bonds(listing(line(kind="Money Market", cusip="CASH"), line("AMAZON.COM INC 144A"), line(maturity="-"), line(cusip="A2", ytm="-", worst="-5.00")))
        self.assertEqual((day, [b["name"] for b in rows]), ("2026-12-22", ["Amazon.com Inc", "Apple Inc"]))
        self.assertEqual((rows[0]["worth"], rows[0]["maturity"], rows[0]["ytw"]), (96, "2036-12-22", 5))
        self.assertEqual((rows[1]["ytm"], rows[1]["ytw"]), (None, None))

    def test_names(self):
        for given, wanted in {"ONTARIO (PROVINCE OF) MTN": "Province of Ontario", "CANADA (GOVERNMENT OF)": "Government of Canada", "MANITOBA PROVINCE OF": "Province of Manitoba", "TREASURY (CPI) NOTE": "Treasury inflation-protected note",
                              "GOLDMAN SACHS GROUP INC (FXD-FRN)": "Goldman Sachs Group Inc", "KROGER CO/THE": "Kroger Co", "HSBC HOLDINGS PLC": "HSBC Holdings PLC", "": ""}.items():
            if given:
                self.assertEqual(bond_lists.readable(given), wanted)

    def lists(self):
        read = lambda *lines: bond_lists.read_bonds(listing(*lines))[0]
        return {"USIG": read(line(cusip="A1"), line(cusip="A2"), line("OTHER CO", "X1")), "USHY": read(line("RISKY CO", "R1", ytm="9", worst="8"), line("WEAK CO", "W1")),
                "QLTA": read(line(cusip="A1", price="-")), "HYBB": read(line("RISKY CO", "R1")), "XCB.TO": read(line("BANK", "-", ytm="-", worst="-", currency="CAD"))}

    def test_rating_groups(self):
        found = bond_lists.combine(self.lists())
        group = lambda name: (found[name]["group"], found[name]["likely"])
        self.assertEqual([group(n) for n in ("A1", "A2", "X1", "R1", "W1")],
                         [(bond_lists.GOOD, False), (bond_lists.GOOD, True), (bond_lists.UNSURE, False), (bond_lists.BB, False), (bond_lists.LOW, False)])
        self.assertEqual(found["R1"]["yield"], 8)    # the worse of the two for the buyer

    def test_without_the_bb_list_no_bond_is_called_low(self):
        lists = self.lists()
        del lists["HYBB"]
        self.assertIsNone(bond_lists.combine(lists)["W1"]["group"])

    def test_a_canadian_bond_gets_its_yield_from_the_price(self):
        bond, = [b for b in bond_lists.combine(self.lists()).values() if b["currency"] == "CAD"]
        self.assertAlmostEqual(bond["yield"], 5.05, 1)
        self.assertTrue(bond["id"].startswith("CA"))


class Rates(unittest.TestCase):
    found = bond_rates.columns({2: [["2026-12-01", 4.0], ["2026-12-21", 4.2]], 10: [["2026-12-01", 5.0], ["2026-12-22", 5.2]], 30: [["2026-10-01", 6.0]]})

    def test_curve_uses_each_ones_last_day_and_drops_old_ones(self):
        self.assertEqual(bond_rates.curve_on(self.found, "2026-12-23"), {2: 4.2, 10: 5.2})
        self.assertEqual(bond_rates.curve_on(self.found, "2026-10-05"), {30: 6.0})
        self.assertEqual(bond_rates.curve_on(self.found, "1990-01-01"), {})

    def test_between_two_lengths(self):
        self.assertEqual([bond_rates.on_curve({2: 4, 10: 5}, y) for y in (1, 6, 40)], [4, 4.5, 5])
        self.assertIsNone(bond_rates.on_curve({}, 5))

    def test_history_keeps_one_day_a_week(self):
        self.assertEqual(bond_rates.history(self.found, (2, 10), "2026-11-01"), {"days": ["2026-12-01", "2026-12-22"], "values": {"2": [4.0, None], "10": [5.0, 5.2]}})

    def test_euro_file(self):
        answer = {"dimension": {"maturity": {"category": {"index": {"M3": 0, "Y10": 1}}}, "time": {"category": {"index": {"2026-12-21": 0, "2026-12-22": 1}}}}, "value": {"0": 2, "1": 2.1, "3": 3}}
        self.assertEqual(bond_rates.read_euro(answer), {"days": ["2026-12-21", "2026-12-22"], "values": {"0.25": [2, 2.1], "10": [None, 3]}})

    def test_spread_row(self):
        found = {"BAMLC0A1CAAA": [["2025-12-22", 0.4], ["2026-11-20", 0.6], ["2026-12-22", 0.5]], "BAMLC0A1CAAAEY": [["2026-12-22", 5.5]]}
        row, = bond_rates.spread_rows(found)
        self.assertEqual((row["now"], row["month"], row["year"], row["low"], row["high"], row["yield"]), (0.5, 0.6, 0.4, 0.4, 0.6, 5.5))


class Portfolio(unittest.TestCase):
    def part(self, **given):
        return {"value": 1000, "yield": 5, "duration": 5, "convexity": 0, "maturity": 10, "safe": 0, "risky": 0, **given}

    def test_the_whole_is_the_average_by_value(self):
        whole = bonds.summary([self.part(duration=10, value=3000), self.part(duration=2, **{"yield": None})])
        self.assertEqual((whole["value"], whole["duration"], whole["yield"], whole["dv01"]), (4000, 8, 5, 3.2))
        self.assertIsNone(bonds.summary([]))

    def test_scenarios(self):
        found = {s["name"].split(":")[0]: round(s["change"], 6) for s in bonds.scenarios([self.part(safe=5), self.part(maturity=2, duration=2, risky=1)])}
        self.assertEqual(list(found.values()), [-70, 70, -50, -20, -90, 15])

    def test_what_moves_a_bond(self):
        self.assertEqual([bonds.risk_kind(*a) for a in (("tips", None, None), ("company", bond_lists.BBB, 5), ("high yield", bond_lists.BB, 1), ("canada company", None, 3))], [None, "safe", "risky", "risky"])

    def test_calculator_input(self):
        with self.assertRaises(HTTPException):
            bonds.calculate(bonds.Asked(coupon=5, maturity="2036-01-01"), date(2026, 1, 1))
        found = bonds.calculate(bonds.Asked(coupon=5, maturity="2028-01-01", rate=5), date(2026, 1, 1))
        self.assertAlmostEqual(found["price"], 100)
        self.assertEqual([(y["year"], y["coupons"], y["face"]) for y in found["years"]], [(2026, 2.5, 0), (2027, 5, 0), (2028, 2.5, 100)])


class Web(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "trades.db"
        connect = lambda: portfolios.connect(self.path)
        read = lambda *lines: bond_lists.read_bonds(listing(*lines))[0]
        self.found = bond_lists.combine({"USIG": read(line(), line("OLD CO", "OLD", maturity='"Jan 05, 2027"')), "GOVT": read(line("TREASURY NOTE", "T1", sector="Treasuries"))})
        curve = {"days": ["2026-12-22"], "values": {"2": [4.0], "10": [4.5]}}
        for target, name, value in ((bond_lists, "every", lambda: (self.found, [])), (bond_rates.Rates, "curves", lambda self, countries=None: ({"us": curve}, ["ca"]))):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        app = FastAPI()
        answer_errors(app)
        app.add_middleware(portfolios.ChoosePortfolio, connect=connect)
        app.include_router(portfolios.portfolios_router(connect, lambda: self.path, lambda: {}))
        app.include_router(bonds.bonds_router(connect, lambda: {"holdings": [], "bonds": []}))
        self.web = TestClient(app)

    def test_find(self):
        found = self.web.get("/api/bonds/find", params={"kind": "company", "text": "apple"}).json()
        self.assertEqual([(b["name"], round(b["spread"], 2)) for b in found["rows"]], [("Apple Inc", 0.5)])
        self.assertEqual(self.web.get("/api/bonds/find", params={"kind": "shares"}).status_code, 400)
        self.assertIsNone(found["nothing"])
        look = lambda **more: self.web.get("/api/bonds/find", params={"kind": "company", **more}).json()["nothing"]
        self.assertEqual(look(text="DBRS"), {"rater": True, "same": 0, "others": []})
        self.assertEqual(look(text="apple", least=90)["same"], 1)
        self.assertEqual(look(text="apple", kind="treasury")["others"], [["company", 1]])

    def test_suggestions_only_name_what_finds_bonds(self):
        look = lambda text, **more: [(s["text"], s["count"]) for s in self.web.get("/api/bonds/suggest", params={"kind": "company", "text": text, **more}).json()]
        self.assertEqual(look("app"), [("Apple Inc", 1)])
        for nothing in (look("app", kind="treasury"), look("app", least=90), look("dbrs"), look(" ")):
            self.assertEqual(nothing, [])
        self.assertEqual(self.web.get("/api/bonds/suggest", params={"text": "a", "kind": "shares"}).status_code, 400)

    def test_suggestions_by_the_start_of_a_word_first_and_with_what_they_find(self):
        bond = lambda name, cusip=None: {"issuer": name.upper(), "name": name, "cusip": cusip, "coupon": 4.5, "maturity": "2030-01-01"}
        some = [bond("Snapple Co"), bond("Snapple Co"), bond("Big Apple Co"), bond("Apple Inc", "037833AA1"), bond("Apple Inc Two", "037833AB2"), {**bond("Province of Ontario"), "issuer": "ONTARIO (PROVINCE OF)"}]
        self.assertEqual([(s["text"], s["count"]) for s in bonds.suggestions(some, "apple")], [("Apple Inc", 2), ("Apple Inc Two", 1), ("Big Apple Co", 1), ("Snapple Co", 2)])
        self.assertEqual([s["count"] for s in bonds.suggestions(some, "ontario")], [1])
        self.assertEqual([s["text"] for s in bonds.cusips(some, "0378")], ["037833AA1", "037833AB2"])
        self.assertEqual(bonds.cusips(some, "apple"), [])

    def test_my_bonds(self):
        self.assertEqual(self.web.post("/api/bonds/mine", json={"id": "NONE", "face": 5}).status_code, 404)
        self.assertEqual(self.web.post("/api/bonds/mine", json={"id": "A1", "face": 0}).status_code, 422)
        self.web.post("/api/bonds/mine", json={"id": "A1", "face": 1000})
        self.web.post("/api/bonds/mine", json={"id": "A1", "face": 2000})
        mine = self.web.get("/api/bonds/mine").json()
        self.assertEqual([(b["face"], b["value"], b["old"]) for b in mine["bonds"]], [(2000, 1920, False)])
        del self.found["A1"]    # no longer in the lists, so what was saved with it stands in
        self.found = {**self.found}
        self.assertEqual(self.web.get("/api/bonds/mine").json()["bonds"][0]["old"], True)
        self.web.delete("/api/bonds/mine/A1")
        self.assertIsNone(self.web.get("/api/bonds/mine").json()["all"])

    def test_bonds_belong_to_one_portfolio_and_go_with_it(self):
        self.web.post("/api/bonds/mine", json={"id": "T1", "face": 1000})
        other = {"X-Portfolio": str(self.web.post("/api/portfolios", json={"name": "Two", "currency": "USD", "start": 100}).json()["id"])}
        self.assertEqual(self.web.get("/api/bonds/mine", headers=other).json()["bonds"], [])
        self.web.post("/api/bonds/mine", json={"id": "A1", "face": 1000}, headers=other)
        self.assertEqual(self.web.delete(f"/api/portfolios/{other['X-Portfolio']}").status_code, 200)
        with closing(sqlite3.connect(self.path)) as con:
            self.assertEqual(con.execute("SELECT bond FROM bond_list").fetchall(), [("T1",)])


if __name__ == "__main__":
    unittest.main()
