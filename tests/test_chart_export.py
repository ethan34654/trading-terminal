"""Checks of the Excel file of a graph. Nothing here goes online."""
import io
import unittest
from datetime import datetime
from unittest import mock

import openpyxl
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.common import chart_export as x


def candles(**more):
    return {"title": "MSFT price, 1-hour candles", "symbols": ["MSFT"], "x": "New York time", "y": "Price of one share, USD", "chart": "candles", "source": "Yahoo Finance",
            "about": [["Size of a candle", "1 hour"]], "columns": [{"name": "Time", "kind": "minute"}, *({"name": n, "kind": "price"} for n in ("Open", "High", "Low", "Close"))],
            "rows": [[1766574000 + 3600 * i, 10 + i, 12 + i, 9 + i, 11 + i] for i in range(5)], **more}


class Export(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(x.router)
        self.client = TestClient(app)
        x.names.clear()
        self.quotes = mock.patch.object(x, "quotes_of", return_value=({"MSFT": {"longName": "Microsoft Corporation", "fullExchangeName": "NasdaqGS"}}, None)).start()
        self.addCleanup(mock.patch.stopall)

    def open(self, graph):
        reply = self.client.post("/api/export/graph", json=graph)
        self.assertEqual(reply.status_code, 200, reply.text)
        book = openpyxl.load_workbook(io.BytesIO(reply.content))
        self.assertEqual(len(book.worksheets), 1)
        return reply, book.worksheets[0]

    def top(self, sheet):
        return {sheet.cell(r, 1).value: sheet.cell(r, 2).value for r in range(1, 14) if sheet.cell(r, 2).value is not None}

    def table(self, sheet):
        [table] = sheet.tables.values()
        rows = [[c.value for c in row] for row in sheet[table.ref]]
        return table, rows[0], rows[1:]

    def test_says_what_it_is_and_of_which_company(self):
        reply, sheet = self.open(candles())
        self.assertIn("msft-price-1-hour-candles-", reply.headers["content-disposition"])
        self.assertEqual(sheet.title, "MSFT price, 1-hour candles")
        self.assertEqual(sheet["A1"].value, "MSFT price, 1-hour candles")
        top = self.top(sheet)
        self.assertEqual(top["Company or fund"], "Microsoft Corporation (MSFT), NasdaqGS")
        self.assertEqual((top["Size of a candle"], top["Up the side"], top["Along the bottom"], top["Source"]), ("1 hour", "Price of one share, USD", "New York time", "Yahoo Finance"))

    def test_the_table_has_a_name_headings_and_every_point(self):
        _, sheet = self.open(candles())
        table, head, rows = self.table(sheet)
        self.assertEqual(table.name, "MSFT_price_1_hour_candles")
        self.assertEqual(head, ["Time", "Open", "High", "Low", "Close"])
        self.assertEqual(rows[0], [datetime(2025, 12, 24, 11), 10, 12, 9, 11])
        self.assertEqual(len(rows), 5)
        self.assertEqual(len(sheet._charts), 1)

    def test_works_when_yahoo_does_not_answer(self):
        self.quotes.side_effect = OSError
        _, sheet = self.open(candles())
        self.assertEqual(self.top(sheet)["Company or fund"], "MSFT")

    def test_kinds(self):
        _, sheet = self.open({"title": "Growth", "chart": "bar", "y": "Change, %", "columns": [{"name": "Year", "kind": "text"}, {"name": "Growth", "kind": "yield"}, {"name": "Growth", "kind": "date"}],
                              "rows": [["2024", 0.05, "2024-12-31"], ["=1+1", None, "soon"]]})
        table, head, rows = self.table(sheet)
        self.assertEqual(table.name, "Table_Growth")
        self.assertEqual(head, ["Year", "Growth", "Growth (2)"])
        self.assertEqual(rows, [["2024", 0.05, datetime(2024, 12, 31)], ["=1+1", None, "soon"]])    # a text stays a text
        self.assertEqual(sheet[table.ref][2][0].data_type, "s")
        top = self.top(sheet)
        self.assertEqual(top["Along the bottom"], "Change, %")    # the bars lie on their side
        self.assertNotIn("Up the side", top)

    def test_a_table_without_a_graph(self):
        _, sheet = self.open({"title": "Correlations", "chart": "", "y": "Correlation", "columns": [{"name": "Stock", "kind": "text"}, {"name": "A", "kind": "ratio"}], "rows": [["A", 1]]})
        self.assertEqual(sheet._charts, [])
        self.assertEqual(self.top(sheet)["Shows"], "Correlation")

    def test_a_column_with_different_units(self):
        texts = ["4.0%", "-6,000", "$1,234.50", "CA$12", "8.5×", "-1.23%", "$2.5B", "No free source", "4.00% to 4.25%", None]
        _, sheet = self.open({"title": "The economy now", "chart": "", "columns": [{"name": "Name", "kind": "text"}, {"name": "Japan", "kind": "mixed"}], "rows": [[str(i), t] for i, t in enumerate(texts)]})
        cells = [row[1] for row in sheet[self.table(sheet)[0].ref][1:]]
        self.assertEqual([c.value for c in cells], [0.04, -6000, 1234.5, 12, 8.5, -0.0123, 2.5e9, "No free source", "4.00% to 4.25%", None])
        self.assertEqual([c.number_format for c in cells[:7]], ["#,##0.0%", "#,##0", '"$"#,##0.00', '"CA$"#,##0', '#,##0.0"×"', "#,##0.00%", '"$"#,##0'])

    def test_names_that_excel_allows(self):
        self.assertEqual(x.sheet_name("A/B: [test]?"), "A B test")
        self.assertEqual(x.sheet_name("History"), "Graph")
        self.assertLessEqual(len(x.sheet_name("What today's account would have done in a day")), 31)
        self.assertEqual(x.table_name("MSFT1"), "Table_MSFT1")    # alone it is the address of a cell
        self.assertEqual(x.table_name("10-year yield"), "Table_10_year_yield")
        self.assertEqual(x.file_name("Every stock's part, %"), "every-stock-s-part")

    def test_refuses_what_is_no_graph(self):
        for wrong in ({"rows": []}, {"columns": []}, {"title": ""}, {"chart": "magic"}):
            self.assertEqual(self.client.post("/api/export/graph", json=candles(**wrong)).status_code, 422, wrong)


if __name__ == "__main__":
    unittest.main()
