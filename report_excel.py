"""Writes the Excel files: the portfolio report with charts and every list behind it, and plain lists on their own.

Charts are Excel's own and read the cells next to them, and sums are formulas, so a file can be checked and changed.
"""
import io
from datetime import date, datetime

from fastapi import HTTPException

import report as content

CELL = 32_000               # Excel holds 32,767 characters in a cell
LINK = 2_000                # and 2,079 in a link
CHANGE, GAIN = "+0.0%;-0.0%;0.0%", "+#,##0.00;-#,##0.00;0.00"
FORMATS = {"money": "#,##0.00", "price": "#,##0.00##", "percent": "0.0%", "bar": "0.0%", "date": "yyyy-mm-dd", "time": "yyyy-mm-dd hh:mm:ss", "text": "@", "wide": "@", "link": "@",
           "change": CHANGE, "tilt": CHANGE, "gain": GAIN, "ratio": "0.00", "value": "#,##0.00", "signed": "@", "right": "@", "number": "#,##0.######", "long": "@"}
WIDTHS = {"money": 15, "price": 13, "percent": 12, "bar": 14, "date": 12, "time": 20, "number": 11, "text": 18, "wide": 30, "long": 60, "link": 50, "change": 12, "tilt": 12, "gain": 15, "ratio": 11,
          "value": 13, "signed": 16, "right": 14}
RIGHT = {"money", "price", "percent", "bar", "date", "time", "number", "change", "tilt", "gain", "ratio", "value", "signed", "right"}
WRAP = {"long", "wide"}
UP, DOWN, INK, DIM, LINE, HEAD, BAR = "#0C7552", "#C0342A", "#17242F", "#55677A", "#D5DEE6", "#17242F", "#A9C9EA"
# In a fixed order, and tested to stay apart for color-blind readers. The account is always the first
COLORS = ["#1A5FA8", "#D08A00", "#14906A", "#8A5CC7", "#C0504A", "#4F9AD8", "#B0468F"]
QUIET = "#9FB0BF"
CHART_ROWS = 12             # that a chart covers, of 26 pixels each
CHART_WIDTH = 620
DAILY = "Daily values"      # the sheet that the line charts read


def in_parts(columns, rows):
    """Splits a text that is too long for one cell over more rows, with the other cells repeated."""
    for row in rows:
        long = max((len(v) for v in row if isinstance(v, str)), default=0)
        for at in range(0, max(long, 1), CELL):
            yield [v[at:at + CELL] if isinstance(v, str) and len(v) > CELL else v for v in row]


class Book:
    """A workbook with one look for all its sheets."""
    def __init__(self):
        try:
            import xlsxwriter
            from xlsxwriter.utility import xl_rowcol_to_cell
        except ImportError:
            raise HTTPException(501, "Excel files need the package XlsxWriter. Close the app and start it with start.bat to install it, or export as CSV")
        self.cell = xl_rowcol_to_cell
        self.out = io.BytesIO()
        self.book = xlsxwriter.Workbook(self.out, {"in_memory": True})
        self.formats = {}

    def look(self, **options):
        key = tuple(sorted(options.items()))
        if key not in self.formats:
            self.formats[key] = self.book.add_format({"valign": "top", "font_color": INK, **options})
        return self.formats[key]

    def kind(self, kind, **more):
        return self.look(num_format=FORMATS[kind], **{**({"text_wrap": True} if kind in WRAP else {}), **({"align": "right"} if kind in RIGHT else {}), **more})

    def close(self):
        self.book.close()
        return self.out.getvalue()

    def write(self, sheet, r, c, value, kind, **more):
        style = self.kind(kind, **more)
        if value in (None, ""):
            sheet.write_blank(r, c, None, style)
        elif isinstance(value, datetime | date):
            sheet.write_datetime(r, c, value, style)
        elif kind == "link" and value.startswith(("https://", "http://")) and len(value) < LINK:
            sheet.write_url(r, c, value, self.look(font_color=COLORS[0], underline=1), value)
        elif isinstance(value, str):
            sheet.write_string(r, c, value, style)    # never as a formula or a link
        else:
            sheet.write_number(r, c, value, style)

    def color(self, sheet, kind, r1, c1, r2, c2):
        """Green for gains and red for losses, and bars in the cells for parts of a whole. Follows a cell when it is changed."""
        if kind in ("change", "gain", "tilt"):
            good, bad = (DOWN, UP) if kind == "tilt" else (UP, DOWN)
            sheet.conditional_format(r1, c1, r2, c2, {"type": "cell", "criteria": ">", "value": 0, "format": self.book.add_format({"font_color": good})})
            sheet.conditional_format(r1, c1, r2, c2, {"type": "cell", "criteria": "<", "value": 0, "format": self.book.add_format({"font_color": bad})})
        elif kind == "bar":
            sheet.conditional_format(r1, c1, r2, c2, {"type": "data_bar", "bar_solid": True, "bar_color": BAR, "min_type": "num", "min_value": 0, "bar_negative_color": "#E9B4AF"})

    # ---- plain lists
    def list_sheet(self, name, found, formulas=None):
        """found: (columns, rows), or the reason why it is missing. formulas: {column: a function of the row's number in Excel}"""
        sheet = self.book.add_worksheet(name)
        if isinstance(found, str):
            sheet.write_string(0, 0, found)
            return sheet, 0
        columns, rows = found
        for c, (label, kind) in enumerate(columns):
            sheet.write_string(0, c, label, self.look(bold=True, font_color="#FFFFFF", bg_color=HEAD, text_wrap=True))
            sheet.set_column(c, c, max(WIDTHS[kind], len(label) + 3))
        count = 0
        for count, row in enumerate(in_parts(columns, rows), 1):
            for c, (value, (_, kind)) in enumerate(zip(row, columns)):
                if formulas and c in formulas and value is not None:
                    sheet.write_formula(count, c, formulas[c](count + 1), self.kind(kind), value)
                elif value not in (None, ""):
                    self.write(sheet, count, c, value, kind)
        if count:
            for c, (_, kind) in enumerate(columns):
                self.color(sheet, kind, 1, c, count, c)
        sheet.set_landscape()
        sheet.fit_to_pages(1, 0)
        sheet.repeat_rows(0)
        sheet.freeze_panes(1, 0)
        sheet.autofilter(0, 0, max(count, 1), len(columns) - 1)
        return sheet, count

    # ---- sheets of the report
    def page(self, name, title, about):
        sheet = self.book.add_worksheet(name)
        sheet.hide_gridlines(2)
        sheet.set_landscape()
        sheet.fit_to_pages(1, 0)
        sheet.set_default_row(20)
        sheet.set_row(0, 30)
        sheet.write_string(0, 0, title, self.look(bold=True, font_size=18))
        sheet.write_string(1, 0, about, self.look(font_color=DIM))
        sheet.widths = {}
        return sheet

    def widen(self, sheet, c, width):
        if width > sheet.widths.get(c, 0):
            sheet.widths[c] = width
            sheet.set_column(c, c, width)

    def table(self, sheet, r, table):
        """Writes a table from row r on. Returns the next free row, and where the table's own rows are as (first, last)."""
        sheet.write_string(r, 0, table.title, self.look(bold=True, font_size=13))
        if table.note:
            sheet.write_string(r + 1, 0, table.note, self.look(font_color=DIM, italic=True))
            r += 1
        r += 1
        lines = max(1, *(-(-(len(label) + 2) // WIDTHS[kind]) for label, kind in table.columns))
        sheet.set_row(r, 18 * lines + 4)
        for c, (label, kind) in enumerate(table.columns):
            sheet.write_string(r, c, label, self.look(bold=True, font_color="#FFFFFF", bg_color=HEAD, text_wrap=True, valign="vcenter", **({"align": "right"} if kind in RIGHT else {"indent": 1} if c else {})))
            self.widen(sheet, c, WIDTHS[kind])
        first = r + 1
        rows = list(in_parts(table.columns, table.rows))
        for r, row in enumerate(rows, first):
            tall = max([1, *(-(-len(v) * 1.1 // WIDTHS[k]) for v, (_, k) in zip(row, table.columns) if k in WRAP and isinstance(v, str))])
            sheet.set_row(r, min(16 * tall + 4, 400))
            for c, (value, (_, kind)) in enumerate(zip(row, table.columns)):
                self.write(sheet, r, c, value, kind, bottom=1, bottom_color=LINE, **({"indent": 1} if c and kind not in RIGHT else {}))
        last = first + len(rows) - 1
        if not rows:
            return first + 1, (first, first)
        for c, (label, kind) in enumerate(table.columns):
            self.color(sheet, kind, first, c, last, c)
        end = last + 1
        if table.total:
            for c, (label, kind) in enumerate(table.columns):
                if label in table.total:
                    value = sum(row[c] for row in rows if row[c] is not None)
                    sheet.write_formula(end, c, f"=SUM({self.cell(first, c)}:{self.cell(last, c)})", self.kind(kind, bold=True, top=1), value)
                    self.color(sheet, kind if kind != "bar" else "", end, c, end, c)
                else:
                    sheet.write(end, c, "Total" if c == 0 else "", self.look(bold=True, top=1))
            end += 1
        return end + 1, (first, last)

    def chart(self, sheet, place, title, kind, rows, series, number="0%", legend=True, width=CHART_WIDTH, source=None, column=0, signs=()):
        """series: (name, its column, color). rows: (first, last), with the names in column 0. place: 0 for the left one, 1 for the next.

        A series without a color is green above zero and red below it, and signs are its values. source: the name of the sheet with the numbers, if it is another one.
        """
        name = source or sheet.get_name()
        chart = self.book.add_chart({"type": kind})
        first, last = rows
        for label, c, color in series:
            one = {"name": label, "categories": [name, first, 0, last, 0], "values": [name, first, c, last, c], "gap": 60, "overlap": -5}
            if kind == "line":
                one["line"] = {"color": color, "width": 2.25 if c == 1 else 1.5}
            elif color:
                one["fill"] = {"color": color}
            else:
                one["points"] = [{"fill": {"color": DOWN if v is not None and v < 0 else UP}} for v in signs]
            if len(series) == 1 and kind != "line":
                one["data_labels"] = {"value": True, "num_format": number, "font": {"color": DIM, "size": 9}}
            chart.add_series(one)
        text = {"color": DIM, "size": 9}
        names, values = {"num_font": text, "line": {"color": LINE}, "label_position": "low"}, {"num_font": text, "num_format": number, "line": {"none": True}, "major_gridlines": {"visible": True, "line": {"color": "#E4EAF0", "width": 0.75}}}
        if kind == "line":
            names.update(date_axis=True, num_format="mmm yyyy", major_unit=max(1, (last - first) // 150), major_unit_type="months")
            values["min"] = self.floor
        elif kind == "bar":
            names["reverse"] = True
        if len(series) == 1 and kind != "line":
            values.update(visible=False, major_gridlines={"visible": False})
        if kind == "bar":    # lies on its side, and so do its axes
            names, values = values, names
        chart.set_x_axis(names)
        chart.set_y_axis(values)
        chart.set_title({"name": title, "name_font": {"size": 12, "bold": True, "color": INK}, "overlay": False, "layout": {"x": 0.02, "y": 0.03}})
        chart.set_legend({"position": "bottom", "font": text} if legend and len(series) > 1 else {"none": True})
        chart.set_chartarea({"border": {"color": LINE}})
        chart.set_size({"width": width, "height": CHART_ROWS * 26 - 6})
        sheet.insert_chart(2, column, chart, {"x_offset": 2 + place * (width + 14), "y_offset": 6, "object_position": 3, "description": title})

    floor = None    # of the line chart's scale


def write_book(about, sheets):
    """Lists without a report. about: lines for the first sheet. sheets: {name: (columns, rows) or the reason why it is missing}."""
    book = Book()
    first = book.page("About", about[0][0], about[0][1])
    first.set_column(0, 0, 28)
    first.set_column(1, 1, 90)
    for i, (name, value) in enumerate(about[1:], 3):
        first.write_string(i, 0, name, book.look(bold=True))
        book.write(first, i, 1, value, "money" if isinstance(value, float) else "text", align="left")
    for name, found in sheets.items():
        book.list_sheet(name, found)
    return book.close()


# ------------------------------------------------------------------ the report
def holding_formulas(value_cell):
    """The columns of the list of holdings that follow from the others. See Lists.holdings in export.py."""
    return {4: lambda r: f"=B{r}*C{r}", 5: lambda r: f"=B{r}*D{r}", 6: lambda r: f"=F{r}-E{r}", 7: lambda r: f"=D{r}/C{r}-1", 8: lambda r: f"=F{r}/{value_cell}"}


def write_report(report, about, sheets):
    """report: from report.py, or None if there is nothing to say yet. about: (name, value) lines about the file. sheets: as in write_book."""
    book = Book()
    name = dict(about).get("Portfolio", "Portfolio")
    first = book.page("Summary", f"{name}: portfolio report", content.headline(report) if report else "Every list of this portfolio")
    first.set_column(0, 0, 40)
    first.set_column(1, 1, 24)
    first.set_column(2, 2, 3)
    first.set_column(3, 13, 12)
    r, value_cell = 3, None
    for label, value, kind in content.facts(report) if report else []:
        book.write(first, r, 0, label, "text", font_color=DIM, bottom=1, bottom_color=LINE)
        book.write(first, r, 1, value, kind, bold=True, bottom=1, bottom_color=LINE)
        book.color(first, kind, r, 1, r, 1)
        value_cell = value_cell or f"Summary!$B${r + 1}"
        r += 1
    pages = report_pages(book, report, first) if report else []
    r = max(r, 3 + CHART_ROWS if pages else 0) + 1
    if report:
        first.write_string(r, 0, "What stands out", book.look(bold=True, font_size=13))
        for heading, sentence in content.highlights(report):
            r += 1
            first.write_string(r, 0, heading, book.look(bold=True))
            first.write_string(r, 1, sentence, book.look())
        r += 2
        first.write_string(r, 0, "In this file", book.look(bold=True, font_size=13))
    wanted = [*pages, *((title, f"{len(found[1]):,} {'row' if len(found[1]) == 1 else 'rows'}" if not isinstance(found, str) else found) for title, found in sheets.items())]
    for title, what in wanted:
        r += 1
        first.write_url(r, 0, f"internal:'{title}'!A1", book.look(font_color=COLORS[0], underline=1), title)
        first.write_string(r, 1, what, book.look())
    r += 2
    first.write_string(r, 0, "About this file", book.look(bold=True, font_size=13))
    for label, value in about:
        r += 1
        first.write_string(r, 0, label, book.look(font_color=DIM))
        book.write(first, r, 1, value, "money" if isinstance(value, float) else "text", align="left")
    if report and (left := content.missing_table(report)).rows:
        r += 2
        first.write_string(r, 0, left.title, book.look(bold=True, font_size=13))
        for what, why in left.rows:
            r += 1
            first.write_string(r, 0, what, book.look(font_color=DIM))
            first.write_string(r, 1, why, book.look())

    for title, found in sheets.items():
        own = title == "Holdings" and value_cell and not isinstance(found, str)
        sheet, count = book.list_sheet(title, found, holding_formulas(value_cell) if own else None)
        if own:
            bold = lambda kind: book.kind(kind, bold=True, top=1)
            sheet.write_string(count + 1, 0, "Total", bold("text"))
            for c, kind in ((4, "money"), (5, "money"), (6, "gain"), (8, "bar")):
                sheet.write_formula(count + 1, c, f"=SUM({book.cell(1, c)}:{book.cell(count, c)})", bold(kind), sum(row[c] or 0 for row in found[1]))
    return book.close()


def report_pages(book, report, first):
    """Writes the sheets of the report. Returns (name, what is on it) of each."""
    pages = []

    def page(name, about, tables, charts=lambda sheet, at: 0):
        """charts: gets where the rows of each table are, and returns how many charts it made"""
        tables = [t for t in tables if t.rows]
        if not tables:
            return None, {}
        sheet = book.page(name, name, about)
        top = 3 + CHART_ROWS if charts(sheet, None) else 3
        at = {}
        for t in tables:
            top, at[t.title] = book.table(sheet, top, t)
            top += 1
        charts(sheet, at)
        pages.append((name, about))
        return sheet, at

    daily = content.daily_table(report)
    if daily.rows:
        lines = [(label, c, COLORS[c - 1]) for c, (label, _) in enumerate(daily.columns) if c]
        lowest = min(min(row[1:]) for row in daily.rows)
        book.floor = int(lowest // 10 * 10)

        def growth(sheet, at):
            if at is not None:
                book.chart(sheet, 0, "Growth of 100", "line", (1, len(daily.rows)), lines, "0", width=900, source=DAILY)
            return 1
        page("Performance", "Your return next to your benchmarks", [content.benchmark_table(report), content.month_table(report)], growth)
        book.chart(first, 0, "Growth of 100", "line", (1, len(daily.rows)), lines, "0", width=760, source=DAILY, column=3)

    allocation = content.allocation_tables(report)

    def shares(sheet, at):
        if at is not None:
            for place, title in enumerate(("By sector", "By company, inside funds too")):
                a, b = at[title]
                book.chart(sheet, place, title, "bar", (a, min(b, a + 9)), [("Part of account", 2 if place == 0 else 3, COLORS[0])], "0.0%")
        return 2
    page("Allocation", "What the account depends on, counting what your funds hold", allocation, shares)

    risk = content.Table("The whole account", [("Figure", "wide"), ("Value", "right")], [])
    by_holding, crashes = content.holding_risk_table(report), content.stress_table(report)

    def dangers(sheet, at):
        made = [bool(by_holding.rows), bool(crashes.rows)]
        if at is not None:
            place = 0
            if by_holding.rows:
                a, b = at[by_holding.title]
                book.chart(sheet, place, "Part of the money and part of the risk", "column", (a, min(b, a + 11)), [("Part of the money", 1, QUIET), ("Part of the risk", 2, COLORS[0])])
                place += 1
            if crashes.rows:
                book.chart(sheet, place, crashes.title, "column", at[crashes.title], [("S&P 500", 3, QUIET), ("Your account", 4, COLORS[0])])
        return sum(made)
    whole = content.risk_facts(report)
    risk.rows = [[label, value] for label, value, _ in whole]
    sheet, at = page("Risk", "How much the account can move, and what causes it", [risk, by_holding, crashes, content.factor_table(report)], dangers)
    if sheet and whole:
        for r, (_, value, kind) in enumerate(whole, at[risk.title][0]):    # each row has its own kind of number
            book.write(sheet, r, 1, value, "right" if isinstance(value, str) else kind, bottom=1, bottom_color=LINE)

    effects, profits = content.effect_table(report), content.profit_table(report)

    def causes(sheet, at):
        if at is not None:
            place = 0
            if effects.rows:
                book.chart(sheet, place, effects.title, "column", at[effects.title], [("Difference", 1, None)], "+0.0%;-0.0%", signs=[row[1] for row in effects.rows])
                place += 1
            if profits.rows:
                a, b = at[profits.title]
                book.chart(sheet, place, profits.title, "column", (a, min(b, a + 14)), [("Profit", 5, None)], "#,##0", signs=[row[5] for row in profits.rows[:15]])
        return bool(effects.rows) + bool(profits.rows)
    page("Attribution", "Where the return came from", [effects, profits, content.sector_effect_table(report), content.period_table(report)], causes)

    page("Theses", "Why you bought what you hold", [content.thesis_table(report)])
    values = content.valuation_table(report)
    sheet, at = page("Valuation", "What each stock could be worth", [values, content.not_valued(report)])
    if sheet and values.rows:
        a, b = at[values.title]
        for sign, color in ((">", UP), ("<", DOWN)):
            sheet.conditional_format(a, 3, b, 10, {"type": "formula", "criteria": f'=AND(D{a + 1}<>"",D{a + 1}{sign}$C{a + 1})', "format": book.book.add_format({"font_color": color})})
        sheet.freeze_panes(0, 1)

    sectors = content.market_sector_table(report)

    def moves(sheet, at):
        if at is not None and sectors.rows:
            book.chart(sheet, 0, "US sectors, past month", "column", at[sectors.title], [("Month", 4, None)], "0.0%", width=900, signs=[row[4] for row in sectors.rows])
        return bool(sectors.rows)
    said = content.Table("In short", [("About", "wide"), ("What happened", "text")], [list(c) for c in content.commentary(report)])
    page("Market", "Commentary made from the figures below", [said, sectors, content.price_table(report), content.economy_table(report)], moves)
    page("News", "About your stocks and the market", [content.news_table(report)])
    page("Method", "How each figure was worked out, and from what", [content.method_table(report), content.input_table(report)])
    if daily.rows:
        book.list_sheet(DAILY, (daily.columns, daily.rows))
        pages.append((DAILY, "The days behind the charts. Every line starts at 100"))
    return pages
