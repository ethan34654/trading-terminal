"""Checks of company research on made-up numbers. Run with: python -m unittest tests.test_company_research"""
import sqlite3
import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch

import pandas as pd

from backend.research.company_research import estimates, filings, ownership, peers, sec, statements
from backend.research.company_research.common import growth

Y25, Y24, Y23 = date(2025, 12, 31), date(2024, 12, 31), date(2023, 12, 31)


class Statements(unittest.TestCase):
    parts = {
        "income": {Y25: {"sales": 200, "gross": 100, "profit": 20}, Y24: {"sales": 160, "gross": 60, "profit": -5}, Y23: {"sales": 100}},
        "balance": {Y25: {"assets": 400, "equity": 100, "short_debt": 10, "long_debt": 40}, Y24: {"assets": 300, "equity": -1, "long_debt": 40}},
        "cash": {Y25: {"capex": -30}, Y24: {"capex": -20}},
    }

    def rows(self, which):
        found = statements.span_report(self.parts, "years")
        return {r["key"]: r for s in found["statements"] if s["key"] == which for r in s["rows"]}

    def test_parts_and_growth(self):
        income = self.rows("income")
        self.assertEqual(income["gross"]["part"][:2], [0.5, 0.375])
        self.assertAlmostEqual(income["sales"]["year"][0], 0.25)
        self.assertIsNone(income["profit"]["year"][0])     # after a loss
        self.assertIsNone(income["sales"]["year"][2])      # nothing earlier
        self.assertNotIn("tax", income)                    # no figures at all
        self.assertAlmostEqual(self.rows("cash")["capex"]["year"][0], 0.5)    # spending more is growth, though both are negative
        self.assertAlmostEqual(self.rows("cash")["capex"]["part"][0], -0.15)

    def test_quarters_compare_with_the_right_one(self):
        ends = [date(2026, 9, 30), date(2026, 6, 30), date(2025, 9, 30)]
        parts = {"income": dict(zip(ends, [{"sales": 120}, {"sales": 100}, {"sales": 80}])), "balance": {}, "cash": {}}
        sales = statements.span_report(parts, "quarters")["statements"][0]["rows"][0]
        self.assertAlmostEqual(sales["quarter"][0], 0.2)
        self.assertAlmostEqual(sales["year"][0], 0.5)
        self.assertIsNone(sales["quarter"][1])             # the quarter before is missing

    def test_ratios(self):
        found = {r["name"]: r["values"] for r in statements.span_report(self.parts, "years")["ratios"]}
        self.assertEqual(found["Debt to equity"][:2], [0.5, None])    # none with negative equity
        self.assertEqual(found["Return on equity"][0], 0.2)
        bank = {r["name"] for r in statements.span_report(self.parts, "years", True)["ratios"]}
        self.assertNotIn("Debt to equity", bank)

    def test_reading_skips_nearly_empty_columns(self):
        table = pd.DataFrame({pd.Timestamp(Y25): [5.0, 2.0, 1.0], pd.Timestamp(Y24): [4.0, None, None]}, index=["Total Revenue", "Gross Profit", "Net Income"])
        self.assertEqual(list(statements.read(table, statements.INCOME)), [Y25])

    def test_growth(self):
        self.assertIsNone(growth(5, 0))
        self.assertIsNone(growth(-5, 10))
        self.assertAlmostEqual(growth(5, 10), -0.5)


class LongHistory(unittest.TestCase):
    def test_yearly_values(self):
        row = lambda start, end, value, filed, form="10-K": {"start": start, "end": end, "val": value, "filed": filed, "form": form}
        facts = {"New": {"units": {"USD": [row("2024-01-01", "2024-12-31", 30, "2025-02-01")]}},
                 "Old": {"units": {"USD": [
                     row("2023-01-01", "2023-12-31", 20, "2024-02-01"), row("2023-01-01", "2023-12-31", 21, "2025-02-01"),    # corrected a year later
                     row("2023-10-01", "2023-12-31", 6, "2024-02-01"), row("2024-01-01", "2024-12-31", 99, "2025-02-01"),
                     row("2022-01-01", "2022-12-31", 7, "2023-02-01", "10-Q")]}}}
        self.assertEqual(sec.points(facts, ("New", "Old"), sec.years), [("2023-12-31", 21), ("2024-12-31", 30)])

    def test_quarters_from_running_totals(self):
        row = lambda start, end, value: {"start": start, "end": end, "val": value, "filed": "2026-02-01", "form": "10-K" if end[5:] == "12-31" else "10-Q"}
        rows = [row("2025-01-01", "2025-12-31", 100), row("2025-01-01", "2025-03-31", 10), row("2025-01-01", "2025-06-30", 30), row("2025-01-01", "2025-09-30", 60),
                row("2025-07-01", "2025-09-30", 31)]    # given on its own, which wins over the difference
        self.assertEqual(sec.quarters(rows), {"2025-03-31": 10, "2025-06-30": 20, "2025-09-30": 31, "2025-12-31": 40})

    def test_growth_needs_the_same_quarter(self):
        found = sec.with_growth([("2024-09-28", 100), ("2025-06-28", 90), ("2025-09-27", 120)])
        self.assertAlmostEqual(found[2][2], 0.2)
        self.assertIsNone(found[1][2])


class Estimates(unittest.TestCase):
    def test_period_ends_cross_the_year(self):
        stamp = lambda *d: datetime(*d, tzinfo=timezone.utc).timestamp()
        self.assertEqual(estimates.period_ends({"mostRecentQuarter": stamp(2026, 9, 30), "lastFiscalYearEnd": stamp(2026, 9, 30)}),
                         {"0q": "2026-12", "+1q": "2027-03", "0y": "2027-09", "+1y": "2028-09"})

    def test_revisions(self):
        trend = [{"period": "0q", "90daysAgo": 2.0, "60daysAgo": 2.1, "30daysAgo": 2.1, "7daysAgo": 2.2, "current": 2.2},
                 {"period": "0y", "90daysAgo": float("nan"), "60daysAgo": 1, "30daysAgo": 1, "7daysAgo": 1, "current": 1}]
        found = estimates.revisions(trend, [{"period": "0q", "upLast30days": 3, "downLast30days": 1}])
        self.assertEqual(list(found), ["0q"])
        self.assertAlmostEqual(found["0q"]["percent"], 0.1)
        self.assertEqual((found["0q"]["up"], found["0q"]["down"]), (3, 1))

    def test_ratings_and_targets(self):
        months = estimates.rating_months([{"period": "-1m", "strongBuy": 1, "buy": 2, "hold": 0, "sell": 0, "strongSell": 0}, {"period": "0m", "strongBuy": 0, "buy": 0, "hold": 0}])
        self.assertEqual([(m["months_ago"], m["total"]) for m in months], [(1, 3)])
        self.assertAlmostEqual(estimates.price_targets({"current": 100, "mean": 110}, 5)["upside"], 0.1)
        self.assertIsNone(estimates.price_targets({"current": 100}, 5))


class Ownership(unittest.TestCase):
    def test_history_builds_up_by_quarter(self):
        con = sqlite3.connect(":memory:", isolation_level=None)
        book = ownership.Ownership(lambda: con)
        book.connect()

        def found(quarter, big, total):
            return {"institutions": [{"name": "Big", "reported": quarter, "percent": big}], "major": {"institutionsPercentHeld": total}}

        for figures in (found("2026-06-30", 0.05, 0.6), found("2026-09-30", 0.06, 0.61), found("2026-09-30", 0.07, 0.62)):    # the last one replaces the one before
            book.save(con, "ABC", figures)
        history = book.history(con, "ABC")
        self.assertEqual([(t["reported"], t["percent"]) for t in history["totals"]], [("2026-06-30", 0.6), ("2026-09-30", 0.62)])
        self.assertEqual(history["owners"], {"Big": {"2026-06-30": 0.05, "2026-09-30": 0.07}})


class Filings(unittest.TestCase):
    def test_kinds(self):
        for form, group in {"10-K": "annual", "10-K/A": "annual", "40-F": "annual", "10-Q": "quarterly", "8-K": "announcement", "DEF 14A": "proxy", "4": "insider",
                            "4/A": "insider", "144": "insider", "SCHEDULE 13G/A": "owner", "SC 13D": "owner", "424B2": "offering", "S-3ASR": "offering", "XYZ": "other"}.items():
            self.assertEqual(filings.kind_of(form)[0], group, form)

    def test_both_lists_merge(self):
        official = filings.from_sec(320193, {"accessionNumber": ["0000320193-26-000026"], "form": ["8-K"], "filingDate": ["2026-10-30"], "reportDate": [""],
                                             "items": ["2.02,9.01"], "primaryDocument": ["a.htm"]})
        self.assertEqual(official[0]["about"], "Results")
        self.assertEqual(official[0]["url"], "https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/a.htm")
        yahoo = filings.from_yahoo([
            {"type": "8-K", "date": date(2026, 10, 30), "title": "x", "edgarUrl": "https://finance.yahoo.com/sec-filing/AAPL/0000320193-26-000026_320193"},
            {"type": "10-K", "date": date(2022, 10, 30), "title": "y", "edgarUrl": "https://finance.yahoo.com/sec-filing/AAPL/0000320193-22-000001_320193"},
            {"type": "10-K", "date": date(2022, 10, 30), "title": "z", "edgarUrl": "https://example.com/nothing"}])
        merged = filings.merge(official, yahoo)
        self.assertEqual([(f["form"], f["about"]) for f in merged], [("8-K", "Results"), ("10-K", "")])

    def test_insider_forms_get_the_trades_of_their_day(self):
        forms = [filings.filing(1, "a", "4", "2026-11-04", "2026-11-02"), filings.filing(1, "b", "4", "2026-11-04", "2026-11-01"), filings.filing(1, "c", "10-Q", "2026-11-04", "2026-11-02")]
        found = filings.with_trades(forms, {"2026-11-02": ["Jane Doe sold 5 shares"]})
        self.assertEqual([f.get("trades") for f in found], [["Jane Doe sold 5 shares"], [], None])



class Peers(unittest.TestCase):
    def test_median_range_and_place(self):
        found = peers.summary(4, [1, 2, 3, None, 4, 100], 5)
        self.assertEqual((found["median"], found["low"], found["high"], found["count"]), (3, 2, 4, 5))
        self.assertEqual((found["below"], found["above"]), (3, 1))    # the equal one is neither

    def test_too_few_companies_give_no_median(self):
        found = peers.summary(None, [1, None, 2], 5)
        self.assertEqual((found["median"], found["count"], found["below"]), (None, 2, None))

    def test_sector_stands_in_for_a_thin_industry(self):
        info = {"industry": "Consumer Electronics", "sector": "Technology"}
        lists = {"industry": ["A", "B"], "sector": [f"S{i}" for i in range(40)]}
        with patch.object(peers, "largest_others", side_effect=lambda _, group="industry": lists[group]):
            kind, name, companies, listed = peers.benchmark(info)
            self.assertEqual((kind, name, len(companies), listed), ("sector", "Technology", peers.LARGEST, 2))
            lists["industry"] = list("ABCDE")
            self.assertEqual(peers.benchmark(info), ("industry", "Consumer Electronics", list("ABCDE"), 5))

    def test_report_with_your_own_competitors(self):
        def company(symbol):
            if symbol == "GONE":
                return None
            margin = {"ME": 0.3, "RIVAL": 0.1}.get(symbol, 0.2)
            return {"quoteType": "ETF" if symbol == "FUND" else "EQUITY", "longName": symbol, "currency": "USD", "industry": "Tools", "currentPrice": 10, "profitMargins": margin}
        with patch.object(peers, "company", company), patch.object(peers, "open_company", lambda s: (s, company(s))), patch.object(peers, "latest_price", lambda s: 10.0), \
                patch.object(peers, "largest_others", return_value=list("ABCDE")), patch.object(peers.time, "sleep"):
            found = peers.report("ME", "rival, me, gone, fund")
        self.assertEqual([(c["symbol"], bool(c["problem"])) for c in found["competitors"]], [("RIVAL", False), ("GONE", True), ("FUND", True)])
        margin = next(m for m in found["measures"] if m["name"] == "Profit margin")
        self.assertEqual((margin["value"], margin["industry"]["median"], margin["industry"]["below"], margin["each"]), (0.3, 0.2, 5, {"RIVAL": 0.1}))


if __name__ == "__main__":
    unittest.main()
