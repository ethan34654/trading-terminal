"""Checks of the credit risk part of Company research on made-up numbers. Run with: python -m unittest tests.test_credit"""
import math
import unittest
from datetime import date
from unittest.mock import patch

from backend.bonds import bond_lists
from backend.research.company_research import company_bonds, credit, sec

DAY = "2026-12-22"
CURVE = [(1, 0.04), (5, 0.05), (10, 0.06)]


def bond(id, issuer, maturity, rate, group, kind="company", likely=False):
    return {"id": id, "issuer": issuer, "name": issuer.title(), "price": 99.0, "coupon": 5.0, "maturity": maturity, "yield": rate, "group": group, "kind": kind, "likely": likely, "date": DAY}


class Names(unittest.TestCase):
    def kind(self, company, issuer):
        return company_bonds.borrower(company_bonds.name_words(company), company_bonds.name_words(issuer), issuer)

    def test_same_company(self):
        for company, issuer in (("AT&T Inc.", "AT&T INC"), ("The Coca-Cola Company", "COCA-COLA CO"), ("ExxonMobil Holdings Corporation", "EXXON MOBIL CORP"), ("Macy's, Inc.", "MACYS RETAIL HOLDINGS LLC"),
                                ("NextEra Energy, Inc.", "NEXTERA ENERGY CAPITAL HOLDINGS IN"), ("Charter Communications, Inc.", "CHARTER COMMUNICATIONS OPERATING L"),
                                ("Public Service Enterprise Group Incorporated", "PUBLIC SERVICE ENTERPRISE GROUP IN"), ("Cintas Corporation", "CINTAS CORPORATION NO 2")):
            self.assertEqual(self.kind(company, issuer), "own", issuer)

    def test_other_companies_with_a_similar_name(self):
        for company, issuer in (("The Coca-Cola Company", "COCA-COLA CONSOLIDATED INC"), ("The Southern Company", "SOUTHERN COPPER CORP"), ("Duke Energy Corporation", "DUKE ENERGY FLORIDA LLC"),
                                ("Service Corporation International", "SERVICE PROPERTIES TRUST"), ("APA Corporation", "APA INFRASTRUCTURE LTD"), ("Apple Inc.", "APPLIED MATERIALS INC"), ("", "APPLE INC")):
            self.assertIsNone(self.kind(company, issuer), issuer)

    def test_its_bank_only_without_own_bonds(self):
        self.assertEqual(self.kind("Ford Motor Company", "FORD MOTOR CREDIT COMPANY LLC"), "lender")
        rows = [bond("1", "FORD MOTOR COMPANY", "2030-12-22", 6.0, "BBB"), bond("2", "FORD MOTOR CREDIT COMPANY LLC", "2030-12-22", 6.0, "BBB")]
        find = lambda bonds: [b["issuer"] for b in company_bonds.bonds_of(company_bonds.assemble(bonds, CURVE, DAY), "F", "Ford Motor Company")]
        self.assertEqual(find(rows), ["FORD MOTOR COMPANY"])
        self.assertEqual(find(rows[1:]), ["FORD MOTOR CREDIT COMPANY LLC"])


class Spreads(unittest.TestCase):
    def test_government_yield_between_two_maturities(self):
        self.assertAlmostEqual(company_bonds.on_curve(CURVE, 3), 0.045)
        self.assertEqual((company_bonds.on_curve(CURVE, 0.1), company_bonds.on_curve(CURVE, 40)), (0.04, 0.06))

    def test_curve_of_the_last_day_before(self):
        text = 'Date,"1 Yr","5 Yr"\n12/23/2026,4.75,4.87\n12/21/2026,4.70,\n'
        self.assertEqual(company_bonds.read_curve(text, DAY), ("2026-12-21", [(1, 0.047)]))
        self.assertIsNone(company_bonds.read_curve(text, "2026-12-01"))

    def test_company_against_its_group(self):
        good = [bond(f"g{i}", f"GOOD {i}", "2030-12-22", 5.35, bond_lists.GOOD) for i in range(25)]
        risky = [bond(f"r{i}", f"RISKY {i}", "2030-12-22", 7.35, bond_lists.BB, "high yield") for i in range(25)]
        few = [bond("b", "WORSE", "2030-12-22", 12, bond_lists.LOW, "high yield")]
        own = [bond("x", "X CORP", "2030-12-22", 7.0, bond_lists.GOOD), bond("y", "X CORP", "2027-01-22", 30, bond_lists.GOOD), bond("z", "X CORP", "2026-12-01", 5, bond_lists.GOOD)]
        market = company_bonds.assemble([*good, *risky, *few, *own, bond("t", "TREASURY", "2030-12-22", 4.8, None, "treasury")], CURVE, DAY)
        bonds = company_bonds.bonds_of(market, "X", "X Corp")
        self.assertEqual(len(bonds), 2)    # one is already paid back
        found = company_bonds.compared(market, bonds)
        self.assertEqual((found["count"], found["like"], company_bonds.group_of(bonds)), (1, bond_lists.BB, bond_lists.GOOD))    # the one due in a month doesn't count
        self.assertAlmostEqual(found["spread"], 0.07 - 0.0475, places=4)
        self.assertNotIn(bond_lists.LOW, found["usual"])           # a single bond is no median

    def test_group(self):
        self.assertIsNone(company_bonds.group_of([]))
        self.assertEqual(company_bonds.group_of([{"group": bond_lists.UNSURE}]), bond_lists.UNSURE)
        self.assertEqual(company_bonds.group_of([{"group": g} for g in (bond_lists.UNSURE, bond_lists.UNSURE, "BBB")]), "BBB")

    def test_a_missing_list_gives_nothing(self):
        with patch.object(bond_lists, "every", return_value=({}, ["HYBB"])), self.assertRaises(ValueError):
            company_bonds.fetch_all()


class Default(unittest.TestCase):
    def test_implied_by_the_spread(self):
        self.assertAlmostEqual(credit.implied(0.006, 5), 1 - math.exp(-0.05))
        self.assertEqual(credit.implied(-0.001, 5), 0)

    def test_model_by_hand(self):
        # Worth 100, of which 50 is debt. Swings 0.5 × 0.4 + 0.5 × (0.05 + 0.25 × 0.4) = 0.275. Distance (ln 2 + 0.03 − 0.275² ÷ 2) ÷ 0.275 = 2.4921
        self.assertAlmostEqual(credit.merton(50, 50, 0.4, 0.03, 1), 0.00635, places=5)
        self.assertEqual(credit.merton(50, 0, 0.4, 0.03, 1), 0)

    def test_past_rates_grow_with_risk_and_time(self):
        rows = [credit.PAST[g] for g in company_bonds.GROUPS] + [credit.PAST_WORST]
        self.assertTrue(all(a < b for row in rows for a, b in zip(row, row[1:])))
        self.assertTrue(all(a < b for one, two in zip(rows, rows[1:]) for a, b in zip(one, two)))
        self.assertEqual({*credit.PAST}, {*bond_lists.GROUPS})


class Scenario(unittest.TestCase):
    BASE = {"equity": 1000, "short": 50, "long": 450, "swings": 0.3, "rate": {1: 0.04, 5: 0.05}, "profit": 100, "interest": 20, "soon": 200, "paid_rate": 0.04, "new_rate": 0.06, "large": True}

    def test_debt_due_soon_gets_the_new_rate(self):
        self.assertEqual(credit.scenario(self.BASE, replace=False)["cover"], 5)
        found = credit.scenario(self.BASE, profit=-50, rate=3)      # 20 + 200 × (6% + 3% − 4%) = 30
        self.assertAlmostEqual(found["interest"], 30)
        self.assertAlmostEqual(found["cover"], 50 / 30)
        self.assertEqual(found["rating"], "B")

    def test_a_loss_gets_worse_and_not_better(self):
        self.assertEqual(credit.scenario({**self.BASE, "profit": -100}, profit=-50)["profit"], -150)

    def test_every_case_is_worse_than_today(self):
        today = credit.scenario(self.BASE, replace=False)
        for name, assumed in credit.SCENARIOS:
            found = credit.scenario(self.BASE, *assumed)
            self.assertLess(found["cover"], today["cover"], name)
            self.assertGreaterEqual(found["chances"][5], today["chances"][5], name)

    def test_without_figures(self):
        found = credit.scenario({**self.BASE, "profit": None, "swings": None}, -20)
        self.assertEqual((found["cover"], found["chances"]), (None, None))


class Due(unittest.TestCase):
    NAMES = credit.sec.DUE[0][1]

    def facts(self, values, end="2025-12-31", form="10-K", names=NAMES):
        row = lambda v: {"units": {"USD": [{"end": end, "val": v, "filed": "2026-02-01", "form": form}]}}
        return {f"LongTermDebtMaturitiesRepaymentsOfPrincipal{name}": row(v) for name, v in zip(names, values) if v is not None}

    def test_reading_the_annual_report(self):
        self.assertEqual(sec.debt_due(self.facts([1, 2, 3, 4, 5, 60])), {"end": "2025-12-31", "years": [1, 2, 3, 4, 5], "later": 60})
        self.assertEqual(sec.debt_due(self.facts([1, None, 3, 4, None, None]))["years"], [1, None, 3, 4, None])
        self.assertEqual(sec.debt_due(self.facts([1, 2, 3, 4, 5, 6], names=sec.DUE[1][1]))["later"], 6)

    def test_what_is_not_used(self):
        self.assertIsNone(sec.debt_due({}))
        self.assertIsNone(sec.debt_due(self.facts([1, 2, None, None, None, 6])))       # too little of it
        self.assertIsNone(sec.debt_due(self.facts([0, 0, 0, 0, 0, 0])))
        self.assertIsNone(sec.debt_due(self.facts([1, 2, 3, 4, 5, 6], form="10-Q")))   # its years mean something else

    def schedule(self, end, debts):
        due = {"end": end.isoformat(), "years": [10, 20, 30, 40, 50], "later": 50}
        with patch.object(sec, "download", return_value={"due": due}), patch.object(credit.filings, "number_of", return_value=(1, None, None)):
            return credit.schedule("X", "USD", debts)

    def test_checked_against_the_balance_sheet(self):
        end = date(date.today().year - 1, 12, 31)
        end = end if end < date.today() else end.replace(year=end.year - 1)
        found = self.schedule(end, {end: 210})
        self.assertEqual((found["listed"], found["differs"], found["years"][0]["end"]), (200, False, end.replace(year=end.year + 1).isoformat()))
        self.assertTrue(self.schedule(end, {end: 1000})["differs"])

    def test_old_and_foreign_reports(self):
        self.assertIsNone(self.schedule(date(2013, 12, 31), {}))
        self.assertIsNone(credit.schedule("X", "EUR", {}))


if __name__ == "__main__":
    unittest.main()
