"""Checks of the ticker search on made-up answers. Run with: python -m unittest test_search"""
import re
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
import search

NOW = time.time()


def quote(symbol, kind="EQUITY", currency="USD", reports="USD", price=10.0, at=NOW):
    return {"symbol": symbol, "quoteType": kind, "currency": currency, "financialCurrency": reports, "regularMarketPrice": price, "regularMarketTime": at}


def found(symbol, kind="EQUITY", industry="Software"):
    return {"symbol": symbol, "longname": f"{symbol} Inc.", "quoteType": kind, "exchDisp": "NYSE", "industry": industry}


SEARCHED = [found("AAA"), found("HOME", industry="REIT—Retail"), found("BNK", industry="Banks—Regional"), found("DANE"), found("FND", "ETF"), found("MIS.TO"),
            found("CAN.TO"), found("GONE"), found("OLD"), found("LON.L"), found("GC=F", "FUTURE"), found("MUT", "MUTUALFUND")]
QUOTES = {q["symbol"]: q for q in (quote("AAA"), quote("HOME"), quote("BNK"), quote("DANE", reports="DKK"), quote("FND", "ETF"), quote("MIS.TO", "ETF", "CAD", None), quote("CAN.TO", currency="CAD", reports="CAD"),
          {"symbol": "GONE", "quoteType": "NONE"}, quote("OLD", at=NOW - 60 * 86400), quote("LON.L", currency="GBP"), quote("MUT", "MUTUALFUND"))}


class Search(unittest.TestCase):
    def setUp(self):
        search.cache.clear()
        search.with_options.clear()
        for patched in (patch.object(search.yf, "Search", lambda *a, **k: type("Answer", (), {"quotes": SEARCHED})), patch.object(search, "quotes_of", lambda symbols: ({s: QUOTES[s] for s in symbols}, True)),
                        patch.object(search, "more_funds", lambda text: []), patch.object(search.real_estate, "reit_list", lambda: {})):
            patched.start()
            self.addCleanup(patched.stop)

    def symbols(self, use="", text="a"):
        return [m["symbol"] for m in search.find(text, use)]

    def test_only_what_still_trades_is_listed(self):
        self.assertEqual(self.symbols(), ["AAA", "HOME", "BNK", "DANE", "FND", "MIS.TO", "CAN.TO"])

    def test_each_box_gets_what_its_section_can_open(self):
        for use, wanted in {"reit": ["HOME"], "fund": ["FND", "MUT", "MIS.TO"], "company": ["AAA", "HOME", "BNK", "DANE", "CAN.TO"], "usd company": ["AAA", "HOME", "BNK", "DANE"],
                            "dollar reports": ["AAA", "HOME", "BNK"], "dcf": ["AAA"], "usd": ["AAA", "HOME", "BNK", "DANE", "FND"]}.items():
            self.assertEqual(self.symbols(use), wanted, use)

    def test_only_stocks_with_options(self):
        def expiries(symbol, now):
            if symbol == "AAA":
                return ["2030-01-18"]
            raise search.HTTPException(502 if symbol == "BNK" else 404, "")
        with patch.object(search.options, "get_expiries", expiries):
            self.assertEqual(self.symbols("options"), ["AAA", "BNK"])    # no answer isn't the same as no options

    def test_a_foreign_stock_needs_its_full_ticker(self):
        self.assertEqual(self.symbols(text="lon.l")[0], "LON.L")
        self.assertNotIn("LON.L", self.symbols("north america", "lon.l"))

    def test_matches_stay_when_no_price_can_be_checked(self):
        with patch.object(search, "quotes_of", lambda symbols: ({}, False)):
            self.assertIn("AAA", self.symbols())

    def test_reits_are_found_by_the_start_of_a_word(self):
        listed = {s: {"symbol": s, "name": n, "cap": c} for s, n, c in (("WELL", "Welltower Inc.", 9), ("AAR", "Plain Wells REIT", 5), ("ZZZ", "Farewell Homes REIT", 7))}
        with patch.object(search.real_estate, "reit_list", lambda: listed):
            self.assertEqual([m["symbol"] for m in search.more_reits("well")], ["WELL", "AAR"])
            self.assertEqual(search.more_reits("rei"), [])    # in the name of most of them

    def test_the_page_only_asks_for_searches_that_exist(self):
        used = {u for f in [*Path(app.__file__).parent.glob("*.js"), *Path(app.__file__).parent.glob("company_research/*.js")] for u in re.findall(r'data-for="([^"]*)"', f.read_text(encoding="utf-8"))}
        self.assertEqual(used - set(search.USES), {"held"})    # the page answers that one itself
        self.assertEqual(TestClient(app.app).get("/api/search?q=a&use=nonsense").status_code, 400)


if __name__ == "__main__":
    unittest.main()
