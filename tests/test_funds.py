"""Checks of fund pages and overlap on made-up funds. Run with: python -m unittest tests.test_funds"""
import io
import unittest
import zipfile
from unittest.mock import patch

from fastapi import HTTPException

from backend.research import fund_companies as fc
from backend.research import fund_holdings as fh
from backend.research import funds
from backend.research.fund_holdings import Holding, Listing

STOCKS = [("AAPL", "Apple Inc", 0.2), ("MSFT", "Microsoft Corp", 0.15), ("GOOGL", "Alphabet Inc Class A", 0.1), ("GOOG", "Alphabet Inc Class C", 0.08)]


def full(*rows, complete=True):
    return Listing(tuple(Holding(name, part, symbol) for symbol, name, part in rows), complete, "Made up")


def ten(first, part=0.05):
    """An unfinished list of the ten largest holdings, equally large."""
    return Listing(tuple(Holding(f"Company number {first + i}", part, f"S{first + i}") for i in range(10)), False, "Made up")


class Funds(unittest.TestCase):
    def setUp(self):
        self.lists, self.infos = {}, {}
        for p in (patch.object(fh, "listing", self.lists.get), patch.object(fh, "company", lambda s: {"quoteType": "ETF"} if s in self.lists else {"quoteType": "EQUITY"})):
            p.start()
            self.addCleanup(p.stop)

    def overlap(self, a, b):
        return fh.overlap(fh.pieces(a), fh.pieces(b))

    def test_full_lists_give_an_exact_overlap(self):
        self.lists.update(A=full(("X", "X-ray Machines", 0.6), ("Y", "Yellow Paint", 0.4)), B=full(("X", "X-ray Machines", 0.25), ("Z", "Zebra Farms", 0.75)))
        found = self.overlap("A", "B")
        self.assertAlmostEqual(found["low"], 0.25)
        self.assertAlmostEqual(found["high"], 0.25)
        self.assertTrue(found["exact"])
        self.assertEqual([h["symbol"] for h in found["only_b"]], ["Z"])

    def test_share_classes_and_listings_are_one_company(self):
        self.lists.update(A=full(*STOCKS[2:], ("RY", "Royal Bank of Canada", 0.82)), B=full(("", "ALPHABET INC CLASS C", 0.18), ("RY.TO", "ROYAL BANK OF CANADA", 0.82)))
        found = self.overlap("A", "B")
        self.assertAlmostEqual(found["low"], 1)
        self.assertEqual(len(found["shared"]), 2)

    def test_two_exchanges(self):
        self.lists.update(A=full(("TD", "The Toronto-Dominion Bank", 0.5), ("T", "AT&T Inc", 0.5)), B=full(("TD.TO", "TORONTO DOMINION", 0.5), ("T.TO", "TELUS CORP", 0.5)))
        self.assertAlmostEqual(self.overlap("A", "B")["low"], 0.5)

    def test_a_name_that_was_cut_off(self):
        cut = Listing((Holding("BANCO BILBAO VIZCAYA ARGENTA", 1.0, local="BBVA"),), True, "Made up")
        self.lists.update(A=cut, B=full(("BBVA.MC", "Banco Bilbao Vizcaya Argentaria SA", 1.0)))
        self.assertAlmostEqual(self.overlap("A", "B")["low"], 1)

    def test_names_from_different_sources(self):
        for a, b in (("Eli Lilly and Co", "LILLY(ELI) & CO"), ("Shopify Inc Registered Shs -A- Subord Vtg", "SHOPIFY SUBORDINATE VOTING INC CLASS A"),
                     ("Meta Platforms Inc Class A", "META PLATFORMS INC-CLASS A"), ("Amazon.com Inc", "AMAZON COM INC")):
            self.assertEqual(fh.name_key(a).replace(" ", ""), fh.name_key(b).replace(" ", "") if "Amazon" not in a else "amazoncom", (a, b))
        self.assertNotEqual(fh.name_key("Bank of Montreal"), fh.name_key("Bank of Nova Scotia"))

    def test_unfinished_lists_give_a_range(self):
        self.lists.update(A=ten(0), B=ten(5))
        found = self.overlap("A", "B")
        self.assertAlmostEqual(found["low"], 0.25)
        # Five of A's could be in B's hidden half and the other way around, which leaves 25% each to match between them
        self.assertAlmostEqual(found["high"], 1)
        self.assertFalse(found["exact"])

    def test_a_hidden_holding_is_no_larger_than_the_tenth(self):
        self.lists.update(A=full(("BIG", "Big One", 1.0)), B=ten(0))
        found = self.overlap("A", "B")
        self.assertEqual(found["low"], 0)
        self.assertAlmostEqual(found["high"], 0.05)

    def test_a_short_unfinished_list_says_nothing_about_the_rest(self):
        self.lists.update(A=full(("BIG", "Big One", 1.0)), B=full(("CASH", "Some Cash Place", 0.03), complete=False))
        self.assertAlmostEqual(self.overlap("A", "B")["high"], 0.97)

    def test_the_same_fund_inside_counts_in_full(self):
        self.lists.update(OUT=full(("IN", "Inside ETF", 1.0)), IN=ten(0))
        found = self.overlap("OUT", "IN")
        self.assertAlmostEqual(found["low"], 1)
        self.assertTrue(found["exact"])
        self.assertEqual(found["same_funds"], [{"symbol": "IN", "part": 1.0}])

    def test_a_part_that_is_the_same_fund(self):
        # MIX is 40% IN and 60% OTHER, which has half of its money in one company of IN
        self.lists.update(MIX=full(("IN", "Inside ETF", 0.4), ("OTHER", "Other ETF", 0.6)), IN=ten(0, 0.1), OTHER=full(("S0", "Company number 0", 0.5), ("T", "Tea", 0.5)))
        self.lists["IN"] = Listing(self.lists["IN"].rows, True, "Made up")
        found = self.overlap("MIX", "IN")
        # Company 0 is 34% of MIX and 10% of IN, the others 4% and 10%
        self.assertAlmostEqual(found["low"], 0.10 + 9 * 0.04)
        self.assertTrue(found["exact"])

    def test_funds_that_hold_each_other_end(self):
        self.lists.update(A=full(("B", "B ETF", 1.0)), B=full(("A", "A ETF", 1.0)))
        self.assertTrue(fh.pieces("A"))

    def test_bonds_are_the_same_only_if_they_are_the_same_bond(self):
        bond = lambda id: Listing((Holding("US TREASURY N/B", 1.0, "", "bond", id),), True, "Made up")
        self.lists.update(A=bond("1"), B=bond("2"), C=bond("1"))
        self.assertEqual(self.overlap("A", "B")["low"], 0)
        self.assertEqual(self.overlap("A", "C")["low"], 1)

    def test_cash_is_left_out(self):
        cash = Listing((Holding("US DOLLAR", 1.0, "", "cash"),), True, "Made up")
        self.lists.update(A=cash, B=cash)
        self.assertEqual(self.overlap("A", "B")["low"], 0)

    def test_the_real_overlap_is_always_in_the_range(self):
        import random
        chance = random.Random(4)
        for _ in range(300):
            truth = []
            for name in "AB":
                raw = {f"S{i}": chance.random() ** 3 + 0.001 for i in chance.sample(range(40), 25)}
                parts = {s: x / sum(raw.values()) for s, x in raw.items()}
                rows = sorted(((s, f"Company number {s}", p) for s, p in parts.items()), key=lambda r: -r[2])
                done = chance.random() < 0.3
                self.lists[name] = full(*(rows if done else rows[:10]), complete=done)
                truth.append(parts)
            real = sum(min(p, truth[1].get(s, 0)) for s, p in truth[0].items())
            found = self.overlap("A", "B")
            self.assertLessEqual(found["low"], real + 1e-9)
            self.assertGreaterEqual(found["high"], real - 1e-9)


class Readers(unittest.TestCase):
    """Small files in the form that each fund company uses."""
    def parts(self, rows):
        return {r["symbol"] or r["name"]: (r["kind"], round(r["part"], 4)) for r in rows}

    def test_ishares(self):
        text = '\ufeffFund Holdings as of,"Dec 22, 2026"\n\xa0\nTicker,Name,Sector,Asset Class,Market Value,Weight (%),Exchange\n' \
            '"RCI.B","ROGERS CLASS B","Communication","Equity","600.00","60.0","Toronto Stock Exchange"\n"IEFA","ISHARES CORE MSCI EAFE ETF","Financials","Equity","300.00","30.0","Cboe BZX"\n' \
            '"BRKB","BERKSHIRE HATHAWAY INC CLASS B","Financials","Equity","50.00","5","New York Stock Exchange Inc."\n"CAD","CAD CASH","Cash and/or Derivatives","Cash","50.00","5.0","-"\n' \
            '"PTH7","INDEX MAR 27","Cash and/or Derivatives","Futures","0.00","0.00","-"\n\xa0\n"Small print, with a comma"\n'
        rows, date = fc.read_ishares(text)
        self.assertEqual(date, "2026-12-22")
        self.assertEqual(self.parts(rows), {"RCI-B.TO": ("stock", 0.6), "IEFA": ("fund", 0.3), "BRK-B": ("stock", 0.05), "CAD CASH": ("cash", 0.05)})

    def test_sector_and_country(self):
        text = 'Fund Holdings as of,"Dec 22, 2026"\n\nTicker,Name,Sector,Asset Class,Market Value,Location,Exchange\n"005930","SAMSUNG","Information Technology","Equity","10","Korea (South)","Korea Exchange"\n'
        row = fc.read_ishares(text)[0][0]
        self.assertEqual((row["sector"], row["country"]), ("Technology", "South Korea"))
        self.assertEqual([fc.country_of(*x) for x in (("KYG875721634", "Tencent"), ("US8740391003", "Taiwan Semiconductor ADR"), ("US0378331005", "Apple"))], ["", "", "United States"])

    def test_ishares_bonds(self):
        text = 'Fund Holdings as of,"Dec 22, 2026"\n\nName,Sector,Asset Class,Market Value,Weight (%),CUSIP,ISIN,Maturity,Coupon (%),Exchange\n"TREASURY NOTE","Treasury","Fixed Income","10","100","91282CMM0","US91282CMM00","Feb 15, 2035","4.63","-"\n'
        self.assertEqual(fc.read_ishares(text)[0][0] | {"part": 1}, {"name": "TREASURY NOTE 4.63% Feb 15, 2035", "part": 1, "symbol": "", "kind": "bond", "id": "91282CMM0", "local": "", "currency": "", "sector": "", "country": ""})
        self.assertEqual(fc.bond_id("", "US91282CMM00"), "91282CMM0")    # as State Street writes it

    def test_vanguard(self):
        stock = lambda ticker, isin, value: {"longName": f"{ticker} Works", "ticker": ticker, "isin": isin, "marketValue": value}
        home = fc.read_vanguard([stock(f"US{i}", "US1", 8) for i in range(10)] + [stock("ACN", "IE1", 20)], [])
        self.assertEqual(self.parts(home)["ACN"], ("stock", 0.2))
        # A world fund is mostly American too, but there BA from London isn't Boeing
        mixed = fc.read_vanguard([stock("AAPL", "US1", 50), stock("MSFT", "US2", 30), stock("BA", "GB1", 20)], [])
        self.assertEqual([(r["symbol"], r["country"]) for r in mixed], [("AAPL", "United States"), ("MSFT", "United States"), ("BA.L", "United Kingdom")])
        # AI is another company in New York, and the exchange of an Irish number isn't known
        world = fc.read_vanguard([stock("AI", "FR1", 50), stock("RY", "CA1", 30), stock("RYA", "IE1", 20)], [])
        self.assertEqual([r["symbol"] for r in world], ["AI.PA", "RY.TO", ""])
        self.assertEqual([r["local"] for r in world], ["AI", "RY", "RYA"])

    def test_state_street(self):
        words = ["Holdings:", "As of 22-Dec-2026", "Name", "Ticker", "Weight", "Local Currency", "APPLE INC", "AAPL", "USD", "US DOLLAR", "-", "Small print"]
        cell = lambda at, x: f'<c r="{at}" t="s"><v>{words.index(x)}</v></c>' if isinstance(x, str) else f'<c r="{at}"><v>{x}</v></c>'
        lines = [["Holdings:", "As of 22-Dec-2026"], [], ["Name", "Ticker", "Weight", "Local Currency"], ["APPLE INC", "AAPL", 99.5, "USD"], ["US DOLLAR", "-", 0.5, "USD"], [], ["Small print"]]
        space = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        file = io.BytesIO()
        with zipfile.ZipFile(file, "w") as book:
            book.writestr("xl/sharedStrings.xml", f"<sst {space}>{''.join(f'<si><t>{w}</t></si>' for w in words)}</sst>")
            book.writestr("xl/worksheets/sheet1.xml", f"<worksheet {space}><sheetData>{''.join(f'<row>{chr(10).join(cell(chr(65 + i) + str(n + 1), x) for i, x in enumerate(line))}</row>' for n, line in enumerate(lines))}</sheetData></worksheet>")
        rows, date = fc.read_state_street(file.getvalue())
        self.assertEqual(date, "2026-12-22")
        self.assertEqual(self.parts(rows), {"AAPL": ("stock", 0.995), "US DOLLAR": ("cash", 0.005)})

    def test_invesco(self):
        holding = lambda ticker, name, kind, part: {"ticker": ticker, "issuerName": name, "securityTypeName": kind, "percentageOfTotalNetAssets": part, "currency": "USD"}
        rows, _ = fc.read_invesco({"effectiveDate": "2026-12-22", "holdings": [holding("T", "AT&amp;T Inc", "Common Stock", 60), holding("AMT", "American Tower Corp", "Real Estate Investment Trust", 39),
                                                                            holding(None, "Euro", "Currency", 1), holding(None, "Owed", "Currency", -2)]})
        self.assertEqual([(r["name"], r["kind"]) for r in rows], [("AT&T Inc", "stock"), ("American Tower Corp", "stock"), ("Euro", "cash")])

    def test_which_company(self):
        with patch.dict(fc.__dict__, {"ishares_canada": lambda s: ([1], "day", s)}):
            self.assertEqual(fc.full_list("XIU.TO", {"fundFamily": "BlackRock Asset Management Canada Ltd"}), ([1], "XIU.TO", "day"))
        self.assertIsNone(fc.full_list("ZCN.TO", {"fundFamily": "BMO Asset Management Inc"}))
        self.assertIsNone(fc.full_list("VCN.TO", {"fundFamily": "Vanguard Investments Canada Inc"}))

    def test_a_site_that_is_down_leaves_yahoo(self):
        ten_largest = Listing((Holding("Apple Inc", 0.08, "AAPL"),), False, "Yahoo")
        for answer in ({"side_effect": OSError("down")}, {"return_value": ([fc.row("Half a file", 0.3)], "iShares", None)}):
            with patch.object(fc, "full_list", **answer), patch.object(fh, "company", lambda s: {}), patch.object(fh, "from_yahoo", lambda s: ten_largest):
                self.assertEqual(fh.fetch("IVV"), ten_largest)


class Page(unittest.TestCase):
    def test_a_company_is_refused(self):
        with patch.object(funds, "company", lambda s: {"quoteType": "EQUITY"}), self.assertRaises(HTTPException) as error:
            funds.open_fund("AAPL")
        self.assertEqual(error.exception.status_code, 400)

    def test_bonds_and_stocks_have_little_in_common(self):
        stocks, bonds = [{"name": "Stocks", "part": 0.99}, {"name": "Cash", "part": 0.01}], [{"name": "Bonds", "part": 0.97}, {"name": "Cash", "part": 0.03}]
        self.assertAlmostEqual(funds.most_alike(stocks, bonds), 0.01)
        self.assertEqual(funds.most_alike([], bonds), 1)

    def test_side_by_side(self):
        rows = funds.side_by_side([{"name": "Technology", "part": 0.4}, {"name": "Energy", "part": 0.1}], [{"name": "Energy", "part": 0.6}, {"name": "Utilities", "part": 0.2}])
        self.assertEqual(rows, [{"name": "Energy", "a": 0.1, "b": 0.6}, {"name": "Technology", "a": 0.4, "b": 0}, {"name": "Utilities", "a": 0, "b": 0.2}])
        self.assertEqual(funds.side_by_side([{"name": "Technology", "part": 1}], []), [])    # a bond fund without sectors
        self.assertEqual(funds.side_by_side(None, None), [])

    def test_fee(self):
        self.assertAlmostEqual(funds.yearly_fee({"netExpenseRatio": 0.09}, {"fee": 0.5}), 0.0009)
        self.assertEqual(funds.yearly_fee({}, {"fee": 0.0018}), 0.0018)
        self.assertIsNone(funds.yearly_fee({}, {}))


if __name__ == "__main__":
    unittest.main()
