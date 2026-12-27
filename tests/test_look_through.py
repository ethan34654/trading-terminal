"""Checks of what an account owns through its funds, on made-up funds. Run with: python -m unittest tests.test_look_through"""
import unittest
from unittest.mock import patch

from backend.portfolio import look_through as lt
from backend.portfolio import xray
from backend.research.fund_holdings import Companies, Holding, Listing, Piece


def stock(symbol, name, part, sector="", country="", **more):
    return Holding(name, part, symbol, sector=sector, country=country, **more)


def fund(*rows, complete=True, name="F"):
    return {name: Piece(1.0, Listing(rows, complete, "Made up", "2026-12-22"), 1.0)}


def facts(is_fund=False, **more):
    return {"name": "A fund" if is_fund else None, "fund": is_fund, "sector": None, "country": None, "sectors": {}, "assets": {}, "fee": None, "bets": False, "opened": True, **more}


APPLE = dict(name="Apple Inc.", sector="Technology", country="United States")
FACTS = {"AAPL": facts(**APPLE), "ONE": facts(True, fee=0.001, assets={"Stocks": 1.0}), "TWO": facts(True, fee=0.002, assets={"Stocks": 0.6, "Bonds": 0.4}), "TEN": facts(True), "BET": facts(True, bets=True)}
FOUNDS = {"ONE": fund(stock("AAPL", "APPLE", 0.5), stock("", "TENCENT HOLDINGS LTD", 0.5, "Communication Services", "China"), name="ONE"),
          "TWO": fund(stock("AAPL", "Apple Inc", 0.2), stock("XOM", "Exxon Mobil Corp", 0.4, "Energy", "United States"), Holding("Treasury", 0.3, kind="bond", country="United States"), Holding("Dollars", 0.1, kind="cash"), name="TWO"),
          "TEN": fund(stock("AAPL", "Apple Inc", 0.3), complete=False)}


def account(**values):
    return [{"symbol": s, "value": v} for s, v in values.items()]


class Exposure(unittest.TestCase):
    def look(self, **values):
        return lt.look(account(**values), FACTS, FOUNDS)

    def by_name(self, rows):
        return {r["name"]: r for r in rows}

    def test_one_company_in_many_places(self):
        apple = self.by_name(self.look(AAPL=100, ONE=1000, TWO=500)["companies"])["AAPL"]
        self.assertAlmostEqual(apple["value"], 100 + 500 + 100)
        self.assertAlmostEqual(apple["direct"], 100)
        self.assertEqual({s: round(v) for s, v in apple["from"].items()}, {"AAPL": 100, "ONE": 500, "TWO": 100})

    def test_every_table_adds_up_to_the_holdings(self):
        values = dict(AAPL=100, ONE=1000, TWO=500, TEN=300, BET=70)
        for name, rows in self.look(**values).items():
            self.assertAlmostEqual(sum(r["value"] for r in rows), sum(values.values()), msg=name)
            for r in rows:
                self.assertAlmostEqual(sum(r["from"].values()), r["value"])

    def test_what_no_list_names_stays_apart(self):
        found = self.look(TEN=1000)
        self.assertAlmostEqual(self.by_name(found["companies"])[lt.UNLISTED]["value"], 700)
        self.assertAlmostEqual(self.by_name(found["countries"])[lt.NO_COUNTRY]["value"], 1000)    # nobody says where Apple is from here
        row = lt.fund_rows(account(TEN=1000), FACTS, FOUNDS)[0]
        self.assertAlmostEqual(row["known"], 0.3)
        self.assertFalse(row["complete"])

    def test_bonds_cash_and_contracts_are_not_companies(self):
        found = self.by_name(self.look(TWO=1000, BET=50)["companies"])
        self.assertAlmostEqual(found[lt.BONDS]["value"], 300)
        self.assertAlmostEqual(found[lt.FUND_CASH]["value"], 100)
        self.assertAlmostEqual(found[lt.CONTRACTS]["value"], 50)

    def test_a_reference_list_gives_sector_and_country(self):
        found = lt.look(account(TEN=1000), FACTS, FOUNDS, [fund(stock("AAPL", "APPLE", 1.0, "Technology", "United States"))])
        self.assertAlmostEqual(self.by_name(found["countries"])["United States"]["value"], 300)
        self.assertAlmostEqual(self.by_name(found["sectors"])["Technology"]["value"], 300)
        self.assertEqual(self.by_name(found["companies"])["AAPL"]["title"], "Apple Inc")    # not in capitals

    def test_yahoos_sector_weights_come_first(self):
        parts = lt.split_sectors(facts(True, sectors={"Energy": 0.6}, assets={"Stocks": 0.6, "Bonds": 0.4}), {}, None)
        self.assertEqual(parts, {"Energy": 0.6, lt.BONDS: 0.4})

    def test_companies_that_only_share_a_name(self):
        caterer, agent = stock("", "Compass Group PLC", 0.5, "Consumer Cyclical", "United Kingdom"), stock("COMP", "Compass Inc", 0.5, "Real Estate", "United States")
        companies = Companies(fund(agent, stock("CPG.L", "Compass Group PLC", 0.5, "Consumer Cyclical", "United Kingdom")))
        self.assertEqual(len({companies.number(agent), companies.number(stock("CPG.L", "Compass Group PLC", 0.5))}), 2)
        self.assertTrue(companies.another(companies.about[companies.number(agent)], caterer))

    def test_an_empty_account(self):
        found = self.look()
        self.assertEqual(found, {"companies": [], "sectors": [], "countries": []})
        self.assertIsNone(lt.summary(found, [], {})["equal"])


class Figures(unittest.TestCase):
    def test_summary(self):
        holdings = account(AAPL=500, ONE=1000)
        s = lt.summary(lt.look(holdings, FACTS, FOUNDS), holdings, FACTS)
        self.assertEqual((s["companies"], s["direct"], s["listed"], s["in_funds"]), (2, 500, 1000, 1000))
        self.assertAlmostEqual(s["equal"], 1 / ((2 / 3) ** 2 + (1 / 3) ** 2))

    def test_hidden(self):
        rows = lt.hidden(lt.look(account(AAPL=100, ONE=1000, TWO=500), FACTS, FOUNDS), FACTS)
        self.assertEqual([r["name"] for r in rows], ["AAPL"])    # the others are in one fund only

    def test_fees(self):
        found = lt.fees(lt.fund_rows(account(ONE=1000, TWO=3000, TEN=500), FACTS, FOUNDS))
        self.assertAlmostEqual(found["cost"], 7)
        self.assertAlmostEqual(found["part"], 7 / 4000)
        self.assertEqual(found["missing"], ["TEN"])

    def test_overlaps(self):
        found = lt.overlaps(lt.fund_rows(account(ONE=1000, TWO=3000, BET=50), FACTS, FOUNDS), FOUNDS, FACTS)
        self.assertEqual((found["symbols"], found["left_out"]), (["TWO", "ONE"], ["BET"]))
        self.assertAlmostEqual(found["pairs"][0]["low"], 0.2)

    def test_warnings_count_what_is_inside_funds(self):
        found = lt.look(account(AAPL=100, ONE=1000, TEN=900), FACTS, FOUNDS)
        over = xray.warnings(found, 2000, {"company": 20, "sector": 40})
        self.assertEqual([w["name"] for w in over if w["kind"] == "company"], ["AAPL", "TENCENT HOLDINGS LTD"])    # not the unnamed 630

    def test_one_sector_of_a_fund(self):
        with patch.object(xray, "facts_for", FACTS.get), patch.object(lt, "open_all", lambda symbols: {s: FOUNDS.get(s) for s in symbols}):
            energy = lt.sector_inside("TWO", "Energy")
            self.assertAlmostEqual(energy["part"], 0.4)
            self.assertAlmostEqual(energy["known"], 0.8)    # nobody says what sector Apple is in here
            self.assertEqual([c["symbol"] for c in energy["companies"]], ["XOM"])
            self.assertIsNone(lt.sector_inside("AAPL", "Energy"))
            self.assertIsNone(lt.sector_inside("BET", "Energy"))


class Moves(unittest.TestCase):
    def test_gains_add_up(self):
        holdings = account(AAPL=100, ONE=1000, TWO=500)
        found, rows = lt.look(holdings, FACTS, FOUNDS), lt.fund_rows(holdings, FACTS, FOUNDS)
        m = lt.moves(found, rows, {"AAPL": 0.25, "ONE": 0.1, "TWO": 0.0})
        self.assertAlmostEqual(m["gain"], 1000 - 1000 / 1.1)
        self.assertAlmostEqual(m["companies"][0]["gain"], 600 - 600 / 1.25)    # without the 100 owned directly
        self.assertAlmostEqual(m["rest"] + sum(c["gain"] for c in m["companies"]), m["gain"])
        self.assertAlmostEqual(m["return"], m["gain"] / (1500 - m["gain"]))

    def test_a_steady_fund_is_explained_in_full(self):
        # 100 of each at the start. One doubles, so today the fund is 200 and 100
        founds = {"ONE": fund(stock("AAPL", "Apple Inc", 2 / 3), stock("XOM", "Exxon Mobil Corp", 1 / 3))}
        holdings = account(ONE=300)
        m = lt.moves(lt.look(holdings, FACTS, founds), lt.fund_rows(holdings, FACTS, founds), {"ONE": 0.5, "AAPL": 1.0, "XOM": 0.0})
        self.assertAlmostEqual(m["rest"], 0)
        self.assertAlmostEqual(m["companies"][0]["points"], 0.5)

    def test_no_prices(self):
        self.assertIsNone(lt.moves({"companies": []}, lt.fund_rows(account(ONE=100), FACTS, FOUNDS), {}))


if __name__ == "__main__":
    unittest.main()
