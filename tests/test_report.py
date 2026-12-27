"""Checks of the Excel report on made-up numbers.
Run with: python -m unittest tests.test_report"""
import io
import json
import re
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException

from backend.common.shared import FRONTEND
from backend.portfolio import portfolios
from backend.portfolio.look_through import UNLISTED
from backend.portfolio.reports import report
from backend.portfolio.reports.report_excel import write_report

DAYS = ["2026-01-30", "2026-02-02", "2026-02-27", "2026-03-31"]


def holding(symbol, qty, avg, price):
    return {"symbol": symbol, "qty": qty, "avg": avg, "price": price, "value": qty * price, "pnl": qty * (price - avg), "price_date": DAYS[-1], "currency": "USD", "local_price": price}


def account(*holdings, cash=500.0):
    total = cash + sum(h["value"] for h in holdings)
    return {"currency": "USD", "cash": cash, "total": total, "return": total - 1000, "start": 1000.0, "cash_changes": [], "realized": 0.0, "dividends": [], "others": 0, "holdings": list(holdings), "trades": [[1]], "other_trades": []}


def row(gain, **more):
    return {"return": gain, "worst_drop": -0.1, "volatility": None, "sharpe": None, "sortino": None, "beta": None, "worth": 1000 * (1 + gain), "earned": 1000 * gain, **more}


MIX = {"volatility": 0.2, "beta": 1.0, "worst_drop": -0.1, "made": 0.1, "diversification": 1.2, "stocks": 2, "sectors": {"Technology": 1.0}}


def full():
    """A report with every part. The numbers only have to fit together where a check looks at them."""
    found = {
        "benchmarks": {"rows": {"account": row(0.2), "SPY": row(0.1)}, "about": {"SPY": "500 companies"}, "times": DAYS, "worth": {"account": [1000, 1100, 1000, 1200], "SPY": [1000, 1020, 1050, 1100]}, "lines": {"account": [1, 1.1, 1.0, 1.2], "SPY": [1, 1.02, 1.05, 1.1]}, "days": 3, "min_days": 60,
                       "risk_free": 0.04, "risk_free_day": DAYS[-1], "missing": ["XYZ"]},
        "risk": {"drop": {"worst": {"part": 0.1, "from": {"time": DAYS[1]}, "to": {"time": DAYS[2]}}}},
        "metrics": {"account": {"volatility": 0.2, "beta": 1.1}, "together": {"sharpe": 0.5, "sortino": 0.7}, "stocks": [{"symbol": "AAA", "beta": 1.2, "sharpe": 0.4, "sortino": None}], "left_out": {"NEW": "it is too new"}, "to": DAYS[-1]},
        "loss": {"var": 0.02, "shortfall": 0.03, "var_money": 24.0, "shortfall_money": 36.0, "market": {"var": 0.015}, "methods": [{"name": "The past", "var": 0.02, "var_money": 24.0, "shortfall": 0.03, "shortfall_money": 36.0}], "worst": [{"to": DAYS[1], "change": -0.05, "market": -0.04, "most": "AAA", "most_change": -0.03}], "confidence": 0.95, "period": "day", "from": DAYS[0], "to": DAYS[-1],
                 "method": {"name": "Value at risk", "formula": "=the worst days", "notes": ["A note."], "inputs": [{"name": "Account value", "value": 1200.0, "unit": "money", "kind": "market price", "source": "Yahoo", "as_of": DAYS[-1]}]}},
        "by_holding": {"stocks": [{"symbol": "AAA", "money": 0.7, "risk": 0.9, "volatility": 0.3}, {"symbol": "BBB", "money": 0.3, "risk": 0.1, "volatility": 0.1}], "volatility": 0.2, "separately": 0.25, "sectors": [{"name": "Technology", "money": 1.0, "risk": 1.0, "symbols": ["AAA", "BBB"]}], "from": DAYS[0], "to": DAYS[-1]},
        "factors": {"mix": {"factors": [{"name": "Market", "value": 1.0, "low": 0.9, "high": 1.1, "clear": True}]}, "economy": [{"what": "Oil gets 10% more expensive", "effect": 0.01, "low": -0.01, "high": 0.02, "clear": False}], "from": DAYS[0], "to": DAYS[-1]},
        "selling": {"sizes": [{"markets": [{"key": "crisis", "days": 0.01, "cost": 0.0001}]}], "to": DAYS[-1]},
        "stress": {"crashes": [{"name": "Covid crash", "from": "2020-02-19", "to": "2020-03-23", "market": -0.34, "account": -0.3, "amount": -360.0, "estimated": 0.0}], "to": DAYS[-1]},
        "why": {"name": "S&P 500", "yours": 0.2, "index": 0.1, "effects": {"sectors": 0.03, "picks": 0.09, "cash": -0.02, "rest": 0.0}, "from": DAYS[0], "to": DAYS[-1],
                "sectors": [{"name": "Technology", "weight": 0.7, "index_weight": 0.3, "return": 0.2, "index_return": 0.1, "from_sector": 0.01, "from_picks": 0.02}], "periods": [{"name": "Feb 2026", "yours": 0.1, "index": 0.05}]},
        "profit": {"stocks": [{"symbol": "AAA", "bought": 500.0, "sold": 0, "value": 700.0, "dividends": 0, "profit": 200.0, "held": True}, {"symbol": "BBB", "bought": 310.0, "sold": 0, "value": 300.0, "dividends": 0, "profit": -10.0, "held": True}]},
        "inside": {"companies": [{"name": "AAA", "title": "Aaa & Co", "value": 800.0, "from": {"AAA": 700.0, "BBB": 100.0}}], "smaller": {"count": 2, "value": 50.0, "direct": 0},
                   "not_companies": [{"name": UNLISTED, "value": 150.0, "from": {"BBB": 150.0}}], "gray": [UNLISTED],
                   **{k: [{"name": "Technology", "value": 1000.0, "from": {"AAA": 700.0, "BBB": 300.0}}] for k in ("sectors", "countries")}, "warnings": [], "funds": ["BBB"], "hidden": [], "fund_rows": [{"symbol": "BBB", "name": "Bbb", "value": 300.0, "fee": 0.001, "cost": 0.3, "known": 1.0, "lists": [{"source": "Its maker", "date": DAYS[-1]}]}]},
        "journal": {"trades": [{"id": 1, "ts": f"{DAYS[1]} 16:00:00", "symbol": "AAA", "side": "buy", "reason": "Looks cheap", "note": "=1+1 " + "long " * 500}, {"id": 2, "ts": f"{DAYS[1]} 16:00:00", "symbol": "SOLD", "side": "buy", "reason": "Other", "note": ""}]},
        "outcomes": {"1": {"profit": 200.0, "cost": 500.0}},
        "tape": {"items": [{"name": "S&P 500", "digits": 2, "price": 7000.0, "date": DAYS[-1], "yield": False, "change": 0.01}, {"name": "US 10Y", "digits": 2, "price": 4.0, "date": DAYS[-1], "yield": True, "change": -0.02}], "open": False},
        "market": {"stocks": {"rising": 5, "count": 10, "over_200": 0.5, "sectors": {"Energy": {"rising": 1, "falling": 3, "flat": 0}}, "gainers": [{"symbol": f"G{i}", "name": "Riser", "sector": "Energy", "cap": 5.0, "price": 10.0, "change": 20 - i} for i in range(20)]},
                   "rotation": {"quarter": [{"name": "Energy", "trail": [{"date": DAYS[1], "ahead": -0.1, "lately": 0.1, "group": "improving"}, {"date": DAYS[2], "ahead": 0.1, "lately": 0.1, "group": "leading"}]}]}, "sectors": [{"name": n, "fund": "X", "month": m} for n, m in (("Energy", 0.02), ("S&P 500", 0.03), ("Utilities", -0.01))], "volatility": {"vix": 15.0, "rank": 0.2, "history": [{"time": d, "value": 15.0} for d in DAYS]}},
        "economy": {"series": {f"{place}_{k}": {"points": [["2025-01-01", 2.0], ["2026-01-01", 3.0]], "source": "FRED"} for place in report.PLACES for k in (*dict(report.RATES), *dict(report.FIGURES))}, "failed": []},
        "falls": {"times": DAYS, "below": {"yours": [0, 0, -0.1, 0], "market": [0, 0, 0, 0]}, "falls": [{"depth": -0.1, "from": DAYS[1], "low": DAYS[2], "back": None, "days_down": 1, "days_up": None}],
                  "rolling": [{"name": "30 days", "stats": {"yours": {"latest": 0.1, "middle": 0.1, "best": 0.2, "best_day": DAYS[2], "worst": -0.1, "worst_day": DAYS[1], "positive": 0.5}}, "beat": None}]},
        "together": {"symbols": ["AAA", "BBB"], "matrix": [[1, 0.5], [0.5, 1]], "with_others": [0.5, 0.5], "closest": [{"a": "AAA", "b": "BBB", "value": 0.5}], "from": DAYS[0], "to": DAYS[-1]},
        "overlap": {"pairs": []},
        "moves": {"moves": {"companies": [{"symbol": "AAA", "name": "Aaa", "sector": "Technology", "return": 0.1, "gain": 10.0}], "funds": [{"symbol": "BBB", "return": 0.1, "gain": 10.0, "helped": [{"symbol": "AAA", "gain": 10.0}], "hurt": []}]}, "from": DAYS[0], "to": DAYS[-1]},
        "abroad": {"rows": [{"name": "US dollar", "value": 900.0, "part": 0.75}, {"name": "Canadian dollar", "value": 300.0, "part": 0.25, "month": 0.01, "year": 0.02, "gain": 5.0}]},
        "mixes": {"stocks": [{"symbol": "AAA", "current": 0.7}, {"symbol": "BBB", "current": 0.3}], "current": MIX, "mixes": [{**MIX, "name": "Lowest risk", "aim": "Calm", "weights": [0.4, 0.6]}, {"name": "Views", "missing": "No views"}], "limit": 0.5, "from": DAYS[0], "to": DAYS[-1]},
        "outlook": {"runs": 100, "years": 2, "monthly": 50.0, "target": 1500.0, "cases": {"past": {"average": 0.1, "reach": 0.3, "lose": 0.2, "end": {"5": 900.0, "50": 1300.0, "95": 2000.0}, "drop": {"typical": 0.2, "bad": 0.4}, "bands": {k: list(range(25)) for k in ("5", "25", "50", "75", "95")}}}, "to": DAYS[-1]},
        "upcoming": {"dividends": {"stocks": [{"symbol": "BBB", "qty": 3, "value": 300.0, "rate": 1, "a_year": 2, "income": 6.0, "payments": [{"date": "2026-05-01", "amount": 1.0}, {"date": "2026-11-01", "amount": 1.0}]}, {"symbol": "AAA", "qty": 5, "value": 700.0, "income": 0, "payments": []}]},
                     "earnings": {"reports": [{"symbol": "AAA", "held": True, "from": "2026-05-01", "to": "2026-05-03", "confirmed": False, "eps": None, "currency": "USD"}, {"symbol": "WATCHED", "held": False}]}},
        "targets": {"AAA": 50.0, "CCC": 10.0},
        "patterns": {"facts": {"sales": 1, "win_rate": 1.0, "average_win": 5.0, "average_loss": None, "profit_factor": None, "days_won": 3, "days_lost": None}, "groups": [{"key": "reason", "rows": [{"name": "Looks cheap", "buys": 1, "made_money": 1, "cost": 500.0, "profit": 200.0}]}],
                     "habits": [{"title": "Selling too early", "verdict": "clear", "costly": True, "unit": "result", "text": "", "sides": [{"name": "Your sales", "count": 1, "average": 0.1}, {"name": "", "count": 0, "average": None}]}]},
        "actions": {"stocks": [{"symbol": "AAA", "actions": [{"kind": "split", "date": "2026-01-05", "title": "2 for 1"}, {"kind": "split", "date": "2020-01-05", "title": "Long ago"}, {"kind": "buyback", "date": "2026-01-05", "title": "Bought back"}], "shares": {"change": -0.02, "as_of": "2026-03-01", "since": "2025-03-01"}}]},
        "world": {"regions": [{"name": "Asia", "indexes": [{"name": "Nikkei 225", "place": "Japan", "price": 60000.0, "date": DAYS[-1], "ytd": 0.1}]}]},
        "prices": {k: [{"name": k, "about": "Something", "price": 1.4, "date": DAYS[-1], "month": 0.01, "year": -0.1}] for k in ("currencies", "commodities")},
        "calendar": {"now": "2026-04-01T00:00:00+00:00", "events": [{"time": f"{d}T12:30:00+00:00", "country": "US", "name": "New jobs", "unit": "K", "actual": a, "previous": 10.0} for d, a in (("2026-03-30", 23.5), ("2026-03-31", None), ("2026-04-03", None))]},
        "days": {"base": 1000.0, "points": [{"time": d, "value": v, "gain": v - 1000, "growth": v / 1000} for d, v in zip(DAYS, (1000.0, 1100.0, 1000.0, 1200.0))], "compared": {"day": {"gain": 200.0, "part": 0.2, "value": 1000.0}}, "compared_at": 1774974600},
        **{name: {"base": 1190.0, "points": [{"time": 1774949400 + i * step, "value": 1190.0 + i * 10, "gain": i * 10.0, "growth": 1 + i / 119} for i in range(2)]} for name, step in (("hours", 3600), ("minutes", 60))},
        "bonds": {"bonds": [{"id": "B1", "name": "Bond 5% 2030", "bought": True, "value": 1010.0, "yield": 4.5, "duration": 3.5, "maturity": "2030-05-15"}], "funds": [{"symbol": "BBB", "value": 300.0}],
                  "all": {"value": 1310.0, "moves": [{"points": p, "part": -p * 0.035} for p in (-1, 0, 1)], "scenarios": [{"name": "All yields rise by 1 point", "change": -45.0}]}, "payments": [{"year": 2026, "coupons": 50.0, "face": 0}, {"year": 2027, "coupons": 50.0, "face": 1000.0}]},
        "sell": {"ideas": [{"symbol": "AAA", "kind": "part", "shares": 2, "owned": 5, "proceeds": 280.0, "gain": 80.0, "weight": 0.58, "weight_after": 0.35, "score": 45, "why": ["Too much in one company"], "against": []}],
                 "keep": [{"symbol": "BBB", "name": "Bbb", "value": 300.0, "weight": 0.25, "score": None, "reason": "A fund"}], "rules": {"max_score": 40, "trim_above": 0.2}},
        "tax": {"currency": "USD", "years": [{"label": "2026", "gains": 10.0, "losses": 0, "taxable": 10.0, "dividends": 5.0, "interest": 0, "gains_tax": 1.5, "dividend_tax": 0.75, "income_tax": 0, "tax": 2.25}], "notes": ["A learning tool."],
                "sales": [{"date": DAYS[1], "symbol": "AAA", "qty": 1, "proceeds": 110.0, "cost": 100.0, "gain": 10.0, "denied": 0, "year": 2026}]},
        "harvest": {"stocks": [{"symbol": "BBB", "qty": 3, "proceeds": 300.0, "cost": 330.0, "loss": 30.0, "denied": 0, "watch_until": "2026-05-01"}], "after": {"tax": -2.25}, "saved": 4.5},
        "news": {"articles": [{"time": f"{DAYS[-1]}T10:00:00+00:00", "title": "A headline", "about": ["AAA"], "source": "Somewhere", "url": "https://example.com/a"}]},
    }
    models = [{"model": "dcf", "value": 150.0, "low": 120.0, "high": 180.0, "missing": None}, {"model": "dividends", "value": None, "missing": "It pays no dividend."}, {"model": "residual", "value": 80.0, "missing": None},
              {"model": "comparable", "value": None, "missing": None, "warnings": ["Too different"]}, {"model": "reverse", "value": None, "missing": None, "implied": 0.1, "past": 0.05}]
    valued = {"AAA": {"name": "Aaa & Co", "price": 140.0, "models": models, "market": {"targetLowPrice": 130, "targetHighPrice": None}}, "BBB": "BBB isn't a single company"}
    mine = account(holding("AAA", 5, 100.0, 140.0), holding("BBB", 3, 110.0, 100.0), cash=200.0)
    mine["bonds"] = [{"id": "B1", "name": "Bond 5% 2030", "currency": "USD", "face": 1000.0, "local_avg": 99.0, "price": 100.0, "accrued": 1.0, "value": 1010.0, "pnl": 20.0, "rate_pnl": 0, "interest": 0, "next": "2026-05-15", "next_amount": 25.0, "maturity": "2030-05-15", "price_date": DAYS[-1]}]
    mine["currencies"] = [{"name": "Euro", "currency": "EUR", "amount": 100.0, "avg": 1.1, "rate": 1.2, "value": 120.0, "pnl": 10.0}]
    mine["currency_value"], mine["bond_value"] = 120.0, 1010.0
    return report.Report("Mine & yours", "USD", datetime(2026, 4, 1, tzinfo=timezone.utc), mine, found, {"Headlines": "No answer"}, valued)


def bare():
    """Only the account loaded."""
    return report.Report("Mine", "JPY", datetime(2026, 4, 1, tzinfo=timezone.utc), account(holding("AAA", 5, 100.0, 90.0)), {}, {name: "No answer" for _, _, name in report.ASKED.values()}, {"AAA": "No answer"})


HOLDINGS = ([("Stock", "text"), ("Shares", "number"), ("Average cost", "price"), ("Latest price", "price"), ("Total cost", "money"), ("Value", "money"), ("Unrealized profit", "gain"), ("Unrealized profit %", "change"), ("Part of account", "bar")],
            [["AAA", 5, 100.0, 140.0, 500.0, 700.0, 200.0, 0.4, 700 / 1200], ["BBB", 3, 110.0, 100.0, 330.0, 300.0, -30.0, -1 / 11, 300 / 1200], ["Cash", None, None, None, None, 200.0, None, None, 200 / 1200]])


PORTFOLIO = ["Performance", "Value over time", "Bonds and cash", "Allocation", "Funds", "Risk", "Stress test", "Correlation", "Attribution", "Other mixes", "Outlook", "Income and dates", "Journal", "Sell ideas", "Tax estimate", "Valuation"]
MARKET = ["Market", "Sectors", "Biggest moves", "World", "News"]
ECONOMY = ["Economy", "Interest rates", "Jobs and growth", "Commodities, currencies", "Announcements"]


class Excel(unittest.TestCase):
    def book(self, found, values=True):
        import openpyxl
        return openpyxl.load_workbook(io.BytesIO(write_report(found, [("Portfolio", "Mine")], {"Holdings": HOLDINGS})), data_only=values)

    def test_every_part_has_a_sheet(self):
        book = self.book(full())
        self.assertEqual(book.sheetnames, ["Summary", *PORTFOLIO, *MARKET, *ECONOMY, "Method", "Value by day", "Value by hour", "Value by minute", "Daily values", "Economy by month", "VIX by day", "Holdings"])
        plain = {"Journal", "Valuation", "News", "Announcements"}
        self.assertEqual({name for name in (*PORTFOLIO, *MARKET, *ECONOMY) if not book[name]._charts}, plain)
        self.assertEqual(len(book["Summary"]._charts), 4)
        self.assertEqual([c.value for c in book["Daily values"][5]][1:], [120, 110, 0, 0])

    def test_the_page_names_the_same_sheets(self):
        page = (FRONTEND / "portfolio/reports/export.js").read_text(encoding="utf-8")
        for part, sheets in (("Portfolio", PORTFOLIO), ("Market", MARKET), ("Economy", ECONOMY)):
            self.assertEqual(json.loads(re.search(rf'\["{part}", "#\w+", (\[.*?\])\]', page)[1]), sheets)

    def test_charts_read_the_rows_of_their_table(self):
        book = self.book(full())
        for sheet in book:
            for chart in sheet._charts:
                for one in chart.series:
                    name, cells = one.val.numRef.f.replace("'", "").replace("$", "").split("!")
                    found = [c.value for row in (book[name][cells] if ":" in cells else ((book[name][cells],),)) for c in row]
                    self.assertTrue(any(isinstance(v, int | float) for v in found), (sheet.title, one.val.numRef.f))
                    self.assertFalse(any(isinstance(v, str) for v in found), (sheet.title, one.val.numRef.f))

    def test_figures_of_the_new_sheets(self):
        found = full()
        self.assertEqual([row[1:3] for row in report.economy_table(found).rows][0], [0.03, 0.02])    # the latest, and a year earlier
        self.assertEqual([(row[0], row[1]) for row in report.income_month_table(found).rows], [("May 2026", 3.0), ("Nov 2026", 3.0)])
        self.assertEqual([row[3] for row in report.action_table(found).rows], ["2.0% fewer shares than in March 2025", "2 for 1"])
        self.assertEqual([(row[0], round(row[3], 4)) for row in report.target_table(found).rows], [("AAA", round(700 / 1200 - 0.5, 4)), ("CCC", -0.1), ("BBB", 0.25)])
        self.assertEqual([[row[3] for row in t.rows] for t in report.event_tables(found)], [["10 thousand"], ["23.5 thousand"]])    # one that is late is in neither
        self.assertEqual([len(t.rows) for t in report.mover_tables(found)], [15, 0, 0, 0])
        self.assertEqual([row[0] for row in report.mix_table(found).rows], ["Your mix now", "Lowest risk"])
        self.assertEqual([row[3] for row in report.outlook_tables(found)[0].rows], [0, 12, 24])
        self.assertEqual(report.habit_table(found).rows, [["Selling too early", "Costs you", "Your sales: +10.0% (1)"]])
        self.assertEqual(report.rotation_table(found).rows[0][:2] + report.rotation_table(found).rows[0][4:5], ["Energy", "Leading", "Improving"])

    def test_the_portfolio_over_time(self):
        found = full()
        self.assertEqual([(row[1], row[4], row[6]) for row in report.value_table(found, "days").rows], [(1000, 0, 1000), (1100, 100, 1020), (1000, -100, 1050), (1200, 200, 1100)])
        self.assertEqual([round(x, 4) for x in report.range_table(found).rows[-1][-3:]], [200, -100, round(-1 / 11, 4)])    # best and worst day, and the drop from the high
        self.assertEqual([(row[0], round(row[-1], 3)) for row in report.cash_table(found).rows], [("US dollar, main cash", 0.625), ("Euro", 0.375)])

    def test_the_economy_has_the_countries_that_were_picked(self):
        found = full()
        jp = {"cpi": ("year", [["2024-10-01", 2.7], ["2025-10-01", 3.2]]), "gdp_year": ("quarter", [["2025-10-01", 1.1]]), "unemployment": ("month", [["2026-01-01", 2.4]])}
        found.found["countries"] = {"series": {f"jp_{k}": {"points": points, "source": "OECD", "every": every} for k, (every, points) in jp.items()}, "failed": ["the OECD"]}
        found.places = report.chosen_places("ca,jp")
        table = report.economy_table(found)
        self.assertEqual([name for name, _ in table.columns], ["Figure", "Canada", "Canada, a year earlier", "Canada, for", "Japan", "Japan, a year earlier", "Japan, for"])
        self.assertEqual([(round(row[4], 4), round(row[5], 4), row[6]) for row in table.rows if row[0] == "Inflation, past year"], [(0.032, 0.027, "2025")])
        self.assertEqual(next(row[1:] for row in table.rows if row[0].startswith("New jobs")), [3.0, 2.0, "Jan 2026", None, None, None])
        self.assertNotIn("Japan inflation", [name for name, _ in report.month_figures(found).columns])    # that one is for whole years
        self.assertIn("2.4% in Japan", dict(report.economy_notes(found))["Jobs"])
        self.assertNotIn("Bonds", dict(report.economy_notes(found)))    # the sentence is about the US
        self.assertEqual([one.tx.strRef.f if one.tx.strRef else one.tx.v for one in self.book(found)["Economy"]._charts[1].series], ["Canada", "Japan"])
        self.assertIn("OECD", " ".join(row[3] for row in report.method_table(found).rows))
        self.assertIn("the OECD", " ".join(row[1] for row in report.missing_table(found).rows))

    def test_places_that_cant_be_shown(self):
        start = {"us": "US", "ca": "Canada"}
        self.assertEqual([report.chosen_places(x) for x in (None, "", "xx,,", 5)], [start] * 4)
        self.assertEqual(list(report.chosen_places("jp,us,jp,de,fr,it")), ["jp", "us", "de", "fr"])

    def test_the_outlook_is_the_one_you_filled_in(self):
        found = full()
        self.assertEqual(len(report.chance_table(found).columns), 8)
        found.picked = {"outlook": {"target": 1500}}
        table = report.chance_table(found)
        self.assertEqual((table.title, table.columns[3][0], table.rows[0][3]), ("After 2 years", "Chance of $1,500.00", 0.3))
        self.assertIn("adding $50.00 each month", table.note)

    def test_the_same_day_months_earlier(self):
        self.assertEqual([report.ago("2026-03-31", 1), report.ago("2026-01-15", 12), report.ago("2026-01-15", 1)], ["2026-02-28", "2025-01-15", "2025-12-15"])

    def test_formulas_give_the_values_that_were_written(self):
        now, formulas = self.book(full())["Holdings"], self.book(full(), False)["Holdings"]
        self.assertEqual([formulas[c].value for c in ("E2", "F2", "G2", "H2", "F5")], ["=B2*C2", "=B2*D2", "=F2-E2", "=D2/C2-1", "=SUM(F2:F4)"])
        self.assertEqual([now[c].value for c in ("E2", "F2", "G2", "F5")], [500, 700, 200, 1200])
        cell = formulas["I2"].value.split("!")[1].replace("$", "")
        self.assertEqual(self.book(full())["Summary"][cell].value, 1200)    # the account value

    def test_text_is_never_a_formula(self):
        note = next(c for r in self.book(full(), False)["Journal"].iter_rows() for c in r if str(c.value).startswith("=1+1"))
        self.assertEqual(note.data_type, "s")

    def test_what_is_missing_is_named(self):
        book = self.book(bare())
        self.assertEqual(book.sheetnames, ["Summary", "Valuation", "Method", "Holdings"])
        told = [r[0].value for r in book["Summary"].iter_rows()]
        self.assertTrue({name for _, _, name in report.ASKED.values()} <= set(told))

    def test_without_a_report_the_lists_remain(self):
        self.assertEqual(self.book(None).sheetnames, ["Summary", "Holdings"])


class Collecting(unittest.TestCase):
    def test_asks_about_the_open_portfolio_and_keeps_the_reasons(self):
        app = FastAPI()

        @app.get("/api/one")
        def one(add: int = 0):
            return {"answer": 1 + add}

        @app.post("/api/one")
        def changed(sent: dict):
            return {"answer": sent["add"]}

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
            self.assertEqual(ask("/api/one", body={"add": 5}), {"answer": 5})
            with self.assertRaises(HTTPException) as problem:
                ask("/api/two")
        self.assertEqual((problem.exception.status_code, problem.exception.detail, seen), (502, "No answer today", [b"7"] * 3))

    def test_one_failure_doesnt_stop_the_report(self):
        def ask(path, **options):
            if path == "/api/portfolio":
                return account(holding("AAA", 5, 100.0, 90.0))
            if path == "/api/news":
                return {"articles": []}
            raise HTTPException(502, "Down")
        found = report.collect(ask)
        self.assertEqual((list(found.found), found.missing["Attribution"], found.valued), (["news"], "Down", {"AAA": "Down"}))

    def test_asks_for_what_you_picked(self):
        asked = {}

        def ask(path, **options):
            if path == "/api/portfolio":
                return account(holding("AAA", 5, 100.0, 90.0))
            asked.setdefault(path, []).append(options)
            if options.get("share") == "bad":
                raise HTTPException(422, "Invalid")
            return {}
        picked = {"countries": {"codes": "us,jp"}, "tax": {"country": "CA"}, "selling": {"share": "bad"}, "outlook": {"years": 3}, "mixes": {"most": 40}, "why": {"period": "month"}, "news": {"no": 1}, "loss": "text"}
        found = report.collect(ask, picked)
        self.assertEqual(asked["/api/economy/countries"], [{"codes": "jp"}])
        self.assertEqual(list(found.places.values()), ["US", "Japan"])
        self.assertEqual((asked["/api/tax"], asked["/api/harvest"]), ([{"country": "CA"}],) * 2)
        self.assertEqual(asked["/api/liquidity"], [{"share": "bad"}, {}])    # as the page starts, when the app can't do what was sent
        self.assertEqual(asked["/api/montecarlo"], [{"body": {"target": 950.0, "years": 3, "monthly": 0}}])
        self.assertEqual((asked["/api/optimize"], asked["/api/outperformance"]), ([{"body": {"most": 40}}], [{"benchmark": "SPY", "period": "month"}]))
        self.assertEqual((asked["/api/news"], asked["/api/value-at-risk"]), ([{}], [{}]))
        asked.clear()
        found = report.collect(ask)
        self.assertNotIn("/api/economy/countries", asked)
        self.assertNotIn("/api/tax", asked)
        self.assertIn("Tax estimate", found.missing)

    def test_nothing_to_report(self):
        with self.assertRaises(HTTPException) as problem:
            report.collect(lambda path, **_: {**account(), "trades": []})
        self.assertEqual(problem.exception.status_code, 400)

    def test_every_address_exists(self):
        from backend import app
        known = app.app.openapi()["paths"]
        self.assertEqual([path for path, _, _ in report.ASKED.values() if path not in known] + [path for path, _ in report.TAXED.values() if path not in known], [])
        self.assertIn("/api/valuation/{symbol}", known)


if __name__ == "__main__":
    unittest.main()
