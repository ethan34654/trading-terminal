"""Writes the Excel files: the portfolio report with charts and every list behind it, and plain lists on their own.

Charts are Excel's own and read the cells next to them, and sums are formulas, so a file can be checked and changed.
"""
import io
from dataclasses import dataclass
from datetime import date, datetime

from fastapi import HTTPException

from backend.portfolio.reports import report as content

CELL = 32_000               # Excel holds 32,767 characters in a cell
LINK = 2_000                # and 2,079 in a link
CHANGE, GAIN = "+0.0%;-0.0%;0.0%", "+#,##0.00;-#,##0.00;0.00"
FORMATS = {"money": "#,##0.00", "price": "#,##0.00##", "percent": "0.0%", "bar": "0.0%", "date": "yyyy-mm-dd", "time": "yyyy-mm-dd hh:mm:ss", "text": "@", "wide": "@", "link": "@",
           "change": CHANGE, "tilt": CHANGE, "gain": GAIN, "ratio": "0.00", "value": "#,##0.00", "signed": "@", "right": "@", "number": "#,##0.######", "long": "@",
           "minute": "yyyy-mm-dd hh:mm", "rate": "#,##0.0000##", "yield": "0.00%", "points": "+0.00%;-0.00%;0.00%", "jobs": "+#,##0.0;-#,##0.0;0.0"}
WIDTHS = {"money": 15, "price": 13, "percent": 12, "bar": 14, "date": 12, "time": 20, "number": 11, "text": 18, "wide": 32, "long": 60, "link": 50, "change": 12, "tilt": 12, "gain": 15, "ratio": 11,
          "value": 13, "signed": 16, "right": 14, "minute": 18, "rate": 13, "yield": 12, "points": 13, "jobs": 14}
RIGHT = {"money", "price", "percent", "bar", "date", "time", "number", "change", "tilt", "gain", "ratio", "value", "signed", "right", "minute", "rate", "yield", "points", "jobs"}
WRAP = {"long", "wide"}
UP, DOWN, INK, DIM, LINE, HEAD, BAR = "#0C7552", "#C0342A", "#17242F", "#55677A", "#D5DEE6", "#17242F", "#A9C9EA"
# In a fixed order, and tested to stay apart for color-blind readers. The account is always the first
COLORS = ["#1A5FA8", "#D08A00", "#14906A", "#8A5CC7", "#C0504A", "#4F9AD8", "#B0468F"]
QUIET = "#9FB0BF"
PLACE_COLORS = [COLORS[0], COLORS[4], COLORS[1], COLORS[5]]    # of the countries on one chart. These four stay apart too
CHART_ROWS = 12             # that a chart covers, of 26 pixels each
CHART_WIDTH, GAP = 620, 14
DAILY, HISTORY, VIX = "Daily values", "Economy by month", "VIX by day"
VALUES = {"days": "Value by day", "hours": "Value by hour", "minutes": "Value by minute"}    # the sheets that the line charts read
# The parts of the report, and the color of their tabs
PARTS = {"Portfolio": COLORS[0], "Market": COLORS[1], "Economy": COLORS[2], "Behind the numbers": QUIET, "Your lists": INK}


@dataclass
class Chart:
    """series: (name, its column in the table, color). A series without a color is green above zero and red below it.
    first: how many rows of the table to show. sheet: the one with the table, if it is another. dates: whether the first column has them."""
    title: str
    kind: str
    table: content.Table
    series: list
    number: str = "0%"
    first: int = 0
    sheet: str = ""
    dates: bool = False
    clock: str = ""                # how to write the first column, if it has moments of the day
    lowest: float | None = None    # where the scale starts
    skip: int = 0                  # how many rows of the table come before the first one to show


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
    def page(self, name, title, about, part=None):
        sheet = self.book.add_worksheet(name)
        sheet.hide_gridlines(2)
        sheet.set_landscape()
        sheet.fit_to_pages(1, 0)
        sheet.set_default_row(20)
        sheet.set_row(0, 30)
        sheet.write_string(0, 0, title, self.look(bold=True, font_size=18))
        sheet.write_string(1, 0, about, self.look(font_color=DIM))
        if part:
            sheet.set_tab_color(PARTS[part])
            sheet.write_url(2, 0, "internal:'Summary'!A1", self.look(font_color=COLORS[0], underline=1), "Back to the summary")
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
            sheet.write_string(r, c, label, self.look(bold=True, font_color="#FFFFFF", bg_color=HEAD, text_wrap=True, valign="vcenter", **({"align": "right"} if kind in RIGHT and c else {"align": "left", "indent": 1 if c else 0})))
            self.widen(sheet, c, max(WIDTHS[kind], *(len(word) + 3 for word in label.split() or [""])))
        first = r + 1
        rows = list(in_parts(table.columns, table.rows))
        kind_at = lambda i, c, kind: table.kinds[i] if table.kinds and kind == table.columns[1][1] else kind
        for r, row in enumerate(rows, first):
            tall = max([1, *(-(-len(v) // WIDTHS[k]) for v, (_, k) in zip(row, table.columns) if k in WRAP and isinstance(v, str))])
            sheet.set_row(r, min(16 * tall + 4, 400))
            for c, (value, (_, kind)) in enumerate(zip(row, table.columns)):
                kind = kind_at(r - first, c, kind)
                self.write(sheet, r, c, value, kind, bottom=1, bottom_color=LINE, **({} if c and kind in RIGHT else {"align": "left", "indent": 1 if c else 0}))
        last = first + len(rows) - 1
        if not rows:
            return first + 1, (first, first)
        for c, (label, kind) in enumerate(table.columns):
            self.color(sheet, kind, first, c, last, c)
        for i, kind in enumerate(table.kinds):
            self.color(sheet, kind, first + i, 1, first + i, 1)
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

    def heat(self, sheet, r1, c1, r2, c2, low=0):
        """Shades the cells by their value, from white at 0 to blue at the highest. low: the lowest possible value, which is orange."""
        scale = {"type": "3_color_scale", "min_type": "num", "min_value": -1, "min_color": "#E3A33B", "mid_type": "num", "mid_value": 0, "max_type": "num", "max_value": 1} if low else {"type": "2_color_scale"}
        sheet.conditional_format(r1, c1, r2, c2, {**scale, "mid_color": "#FFFFFF", "min_color": scale.get("min_color", "#FFFFFF"), "max_color": "#7FAEDD"} if low else {**scale, "min_color": "#FFFFFF", "max_color": "#7FAEDD"})

    def chart(self, sheet, one, start, r, x=0, width=CHART_WIDTH, column=0):
        """Draws a Chart. start: the first row of its table's rows. r, column, x: where it goes, as a cell and pixels to its right."""
        name, rows = one.sheet or sheet.get_name(), one.table.rows[one.skip:one.first or None]
        first, last, line, single = start + one.skip, start + one.skip + len(rows) - 1, one.kind == "line", len(one.series) == 1
        chart = self.book.add_chart({"type": one.kind})
        for label, c, color in one.series:
            drawn = {"name": label, "categories": [name, first, 0, last, 0], "values": [name, first, c, last, c], "gap": 60, "overlap": -5}
            if line:
                drawn["line"] = {"color": color, "width": 2.25 if color == COLORS[0] else 1.5}
            elif color:
                drawn["fill"] = {"color": color}
            else:
                drawn["points"] = [{"fill": {"color": DOWN if (row[c] or 0) < 0 else UP}} for row in rows]
            if single and not line:
                drawn["data_labels"] = {"value": True, "num_format": one.number, "font": {"color": DIM, "size": 9}}
            chart.add_series(drawn)
        text = {"color": DIM, "size": 9}
        names, values = {"num_font": text, "line": {"color": LINE}, "label_position": "low"}, {"num_font": text, "num_format": one.number, "line": {"none": True}, "major_gridlines": {"visible": True, "line": {"color": "#E4EAF0", "width": 0.75}}}
        if one.dates:
            months = max(1, (rows[-1][0] - rows[0][0]).days // 30)
            names.update(date_axis=True, num_format="yyyy" if months > 60 else "mmm yyyy", major_unit=1 if months > 60 else max(1, months // 6), major_unit_type="years" if months > 60 else "months")
        if one.clock:    # as names, because Excel's date axis has room for one value a day
            names.update(text_axis=True, num_format=one.clock, interval_unit=max(1, len(rows) // 8), interval_tick=max(1, len(rows) // 8))
        if one.lowest is not None:
            values["min"] = one.lowest
        if single and not line:
            values.update(visible=False, major_gridlines={"visible": False})
        if one.kind == "bar":    # lies on its side, and so do its axes
            names["reverse"] = True
            names, values = values, names
        chart.set_x_axis(names)
        chart.set_y_axis(values)
        chart.show_blanks_as("span")
        chart.set_title({"name": one.title, "name_font": {"size": 12, "bold": True, "color": INK}, "overlay": False, "layout": {"x": 0.02, "y": 0.03}})
        chart.set_legend({"none": True} if single else {"position": "bottom", "font": text})
        chart.set_chartarea({"border": {"color": LINE}})
        chart.set_size({"width": width, "height": CHART_ROWS * 26 - 6})
        sheet.insert_chart(r, column, chart, {"x_offset": 2 + x, "y_offset": 6, "object_position": 3, "description": one.title})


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
    first = book.page("Summary", f"{name}: portfolio, market and economy", content.headline(report) if report else "Every list of this portfolio")
    for c, width in ((0, 40), (1, 24), (2, 3)):
        first.set_column(c, c, width)
    first.set_column(3, 13, 12)
    heading = lambda r, text, color=INK: first.write_string(r, 0, text, book.look(bold=True, font_size=13, font_color=color))
    r, value_cell = 3, None
    for label, value, kind in content.facts(report) if report else []:
        book.write(first, r, 0, label, "text", font_color=DIM, bottom=1, bottom_color=LINE)
        book.write(first, r, 1, value, kind, bold=True, bottom=1, bottom_color=LINE)
        book.color(first, kind, r, 1, r, 1)
        value_cell = value_cell or f"Summary!$B${r + 1}"
        r += 1
    pages, shown = report_pages(book, report) if report else ([], {})
    if growth := shown.get("growth"):
        book.chart(first, *growth, 3, width=760, column=3)
        r = max(r, 3 + CHART_ROWS)
    r += 1
    if small := [shown[k] for k in ("sectors", "market", "inflation") if k in shown]:
        wide = (1260 - GAP * (len(small) - 1)) // len(small)
        for i, one in enumerate(small):
            book.chart(first, *one, r, x=i * (wide + GAP), width=wide)
        r += CHART_ROWS + 1
    if report:
        for part, notes in (("Portfolio", content.highlights(report)), ("Market", content.market_notes(report)), ("Economy", content.economy_notes(report))):
            if notes:
                heading(r, f"What stands out: {part.lower()}", PARTS[part])
                for label, sentence in notes:
                    r += 1
                    first.write_string(r, 0, label, book.look(bold=True))
                    first.write_string(r, 1, sentence, book.look())
                r += 2
    lists = [("Your lists", title, f"{len(found[1]):,} {'row' if len(found[1]) == 1 else 'rows'}" if not isinstance(found, str) else found) for title, found in sheets.items()]
    top = [r, r]
    for side, groups in enumerate((("Portfolio", "Your lists"), ("Market", "Economy", "Behind the numbers"))):    # next to each other, to keep it short
        for group in groups:
            if not (found := [(title, what) for g, title, what in [*pages, *lists] if g == group]):
                continue
            column, at = side * 6, top[side]
            first.write_string(at, column, f"In this file: {group.lower()}", book.look(bold=True, font_size=13, font_color=PARTS[group]))
            for at, (title, what) in enumerate(found, at + 1):
                first.write_url(at, column, f"internal:'{title}'!A1", book.look(font_color=COLORS[0], underline=1), title)
                first.write_string(at, column + 1 + side, what, book.look())
            top[side] = at + 2
    r = max(top) - 1
    r += 1
    heading(r, "About this file")
    for label, value in about:
        r += 1
        first.write_string(r, 0, label, book.look(font_color=DIM))
        book.write(first, r, 1, value, "money" if isinstance(value, float) else "text", align="left")
    if report and (left := content.missing_table(report)).rows:
        r += 2
        heading(r, left.title)
        for what, why in left.rows:
            r += 1
            first.write_string(r, 0, what, book.look(font_color=DIM))
            first.write_string(r, 1, why, book.look())

    for title, found in sheets.items():
        own = title == "Holdings" and value_cell and not isinstance(found, str)
        sheet, count = book.list_sheet(title, found, holding_formulas(value_cell) if own else None)
        sheet.set_tab_color(PARTS["Your lists"])
        if own:
            bold = lambda kind: book.kind(kind, bold=True, top=1)
            sheet.write_string(count + 1, 0, "Total", bold("text"))
            for c, kind in ((4, "money"), (5, "money"), (6, "gain"), (8, "bar")):
                sheet.write_formula(count + 1, c, f"=SUM({book.cell(1, c)}:{book.cell(count, c)})", bold(kind), sum(row[c] or 0 for row in found[1]))
    return book.close()


def report_pages(book, report):
    """Writes the sheets of the report. Returns (part, name, what is on it) of each, and {name: (chart, where its table starts)} of those that the summary shows too."""
    pages, shown = [], {}

    def page(part, name, about, tables, charts=(), keep=None):
        """keep: the name under which the summary shows the first chart. Returns the sheet and {title: (first row, last row)} of its tables."""
        tables, charts = [t for t in tables if t.rows], [c for c in charts if c.table.rows]
        if not tables:
            return None, {}
        sheet, at = book.page(name, name, about, part), {}
        odd = len(charts) % 2    # then the first one gets a row of its own
        r = 4 + CHART_ROWS * ((len(charts) + 1) // 2)
        for t in tables:
            r, at[t.title] = book.table(sheet, r, t)
            r += 1
        for i, one in enumerate(charts):
            start = 1 if one.sheet else at[one.table.title][0]
            row, place = divmod(i + odd if i else 0, 2)
            book.chart(sheet, one, start, 3 + row * CHART_ROWS, x=place * (CHART_WIDTH + GAP), width=2 * CHART_WIDTH + GAP if odd and not i else CHART_WIDTH)
            if keep and not i:
                one.sheet = name if not one.sheet else one.sheet
                shown[keep] = one, start
        pages.append((part, name, about))
        return sheet, at

    portfolio_pages(book, report, page, shown)
    market_pages(report, page)
    economy_pages(report, page)
    page("Behind the numbers", "Method", "How each figure was worked out, and from what", [content.method_table(report), content.input_table(report)])
    values = [(name, content.value_table(report, key), about) for (key, name), about in zip(VALUES.items(), ("What the account was worth each day, and the same money in each benchmark", content.graph_name(report, "hours"), content.graph_name(report, "minutes")))]
    for name, table, about in (*values, (DAILY, content.daily_table(report), "Growth of 100, and how far below its high each day was"), (HISTORY, content.history_table(report), "Rates, inflation and jobs, month by month"), (VIX, content.vix_table(report), content.vix_table(report).note.rstrip("."))):
        if table.rows:
            sheet, _ = book.list_sheet(name, (table.columns, table.rows))
            sheet.set_tab_color(PARTS["Behind the numbers"])
            pages.append(("Behind the numbers", name, about))
    return pages, shown


def facts_table(title, facts):
    """Single numbers, of which each has its own kind."""
    return content.Table(title, [("Figure", "wide"), ("Value", "right")], [[name, value] for name, value, _ in facts], kinds=[kind for _, _, kind in facts])


def lowest(table, columns):
    """Where the scale of a line chart starts: a round number a bit below its lowest value."""
    values = [row[c] for row in table.rows for c in columns if row[c] is not None]
    if not values:
        return None
    room = max(max(values) - min(values), abs(max(values)) * 0.002, 1)
    step = 10 ** (len(str(int(room))) - 1)
    return (min(values) - room * 0.05) // step * step


def portfolio_pages(book, report, page, shown):
    mine, other = COLORS[0], QUIET
    daily = content.daily_table(report)
    lines, below = [], []
    for c, (label, kind) in enumerate(daily.columns):
        if kind == "ratio":
            lines.append((label, c, COLORS[len(lines) % len(COLORS)]))
        elif kind == "change":
            below.append((label.split(",")[0], c, COLORS[len(below)]))
    floor = int(min(min(row[c] for _, c, _ in lines if row[c] is not None) for row in daily.rows if any(row[c] is not None for _, c, _ in lines)) // 10 * 10) if daily.rows else None
    begins = lambda drawn: next((i for i, row in enumerate(daily.rows) if any(row[c] is not None for _, c, _ in drawn)), 0)    # the two graphs can have other ranges
    page("Portfolio", "Performance", "Your return next to your benchmarks, and the drops on the way",
         [content.benchmark_table(report), content.rolling_table(report), content.falls_table(report), content.month_table(report)],
         [Chart("Growth of 100" + content.span(report, "benchmarks", ", "), "line", daily, lines, "0", sheet=DAILY, dates=True, lowest=floor, skip=begins(lines)), *([Chart("How far below its high" + content.span(report, "falls", ", "), "line", daily, below, sheet=DAILY, dates=True, skip=begins(below))] if below else [])], keep="growth")

    days, hours, minutes = (content.value_table(report, key) for key in VALUES)
    same = [(label.removeprefix("Same money in "), c, COLORS[1 + (c - 6) % (len(COLORS) - 1)]) for c, (label, _) in enumerate(days.columns) if c > 5]
    gone = content.ranges.past(report.get("days").get("period"), ", ")
    page("Portfolio", "Value over time", "What the account was worth by day, hour and minute", [content.compared_table(report), content.range_table(report)],
         [Chart("Your account and the same money in each index" + gone, "line", days, [("Your account", 1, mine), *same], "#,##0", sheet=VALUES["days"], dates=True, lowest=lowest(days, [1, *(c for _, c, _ in same)])),
          Chart("Gain or loss" + (gone or " since your first trade"), "line", days, [("Gain or loss", 2, mine)], "#,##0", sheet=VALUES["days"], dates=True),
          Chart(content.graph_name(report, "hours"), "line", hours, [("Value", 1, mine)], "#,##0", sheet=VALUES["hours"], clock="mmm d hh:mm", lowest=lowest(hours, [1])),
          Chart(content.graph_name(report, "minutes"), "line", minutes, [("Value", 1, mine)], "#,##0", sheet=VALUES["minutes"], clock="hh:mm", lowest=lowest(minutes, [1]))])

    money, pays, moves = content.cash_table(report), content.payment_table(report), content.bond_move_table(report)
    page("Portfolio", "Bonds and cash", "Single bonds, bond funds and money in other currencies", [content.bond_table(report), content.bond_fund_table(report), money, content.bond_scenario_table(report), moves, pays],
         [Chart("Your cash by currency", "bar", money, [("Worth", 4, mine)], "#,##0"), Chart("What your bonds pay each year", "column", pays, [("Coupons", 1, mine), ("Face value back", 2, COLORS[1])], "#,##0"), Chart("Your bonds if all yields move", "column", moves, [("Change in value", 1, None)], "+0.0%;-0.0%")])

    allocation = content.allocation_tables(report)
    sector, company, country = allocation or [content.Table("", [], [])] * 3
    page("Portfolio", "Allocation", "What the account depends on, counting what your funds hold", [content.target_table(report), sector, company, country, content.currency_table(report)],
         [Chart("By sector", "bar", sector, [("Part of account", 2, mine)], "0.0%", first=10), Chart("By company, inside funds too", "bar", company, [("Part of account", 3, mine)], "0.0%", first=10)], keep="sectors")

    moved = content.fund_company_table(report)
    page("Portfolio", "Funds", "What your funds cost, what they share and why they moved", [content.fund_table(report), content.overlap_table(report), content.fund_move_table(report), moved, content.hidden_table(report)],
         [Chart("Companies that moved your funds, gain or loss", "column", moved, [("Gain or loss", 4, None)], "#,##0")])

    holdings, sectors = content.holding_risk_table(report), content.sector_risk_table(report)
    parts = [("Part of the money", 1, other), ("Part of the risk", 2, mine)]
    page("Portfolio", "Risk", "How much the account can move, and what causes it",
         [facts_table("The whole account", content.risk_facts(report)), holdings, sectors, content.loss_table(report), content.factor_table(report), content.selling_table(report)],
         [Chart("Money and risk by holding", "column", holdings, parts, first=12), Chart("Money and risk by sector", "column", sectors, parts)])

    crashes, worst, economy = content.stress_table(report), content.worst_day_table(report), content.sensitivity_table(report)
    page("Portfolio", "Stress test", "What today's holdings would have done in bad times", [crashes, worst, economy],
         [Chart(crashes.title, "column", crashes, [("S&P 500", 3, other), ("Your account", 4, mine)]), Chart(economy.title, "bar", economy, [("Your stocks", 1, None)], "+0.0%;-0.0%")])

    together, alone = content.correlation_table(report), content.alone_table(report)
    sheet, at = page("Portfolio", "Correlation", "Whether your holdings spread the risk or move as one", [together, alone, content.pair_table(report)],
                     [Chart(alone.title, "column", alone, [("Correlation", 1, mine)], "0.00")])
    if sheet and together.rows:
        a, b = at[together.title]
        book.heat(sheet, a, 1, b, len(together.columns) - 1, low=-1)

    effects, profits, picks = content.effect_table(report), content.profit_table(report), content.sector_effect_table(report)
    page("Portfolio", "Attribution", "Where the return came from", [effects, profits, picks],
         [Chart(effects.title, "column", effects, [("Difference", 1, None)], "+0.0%;-0.0%"), Chart(profits.title, "column", profits, [("Profit", 5, None)], "#,##0", first=15)])

    mixes, weights, spread = content.mix_table(report), content.weight_table(report), content.mix_sector_table(report)
    sheet, at = page("Portfolio", "Other mixes", "The same stocks, split in ways that aim for less risk or more return", [mixes, weights, spread],
                     [Chart("Volatility, a year", "bar", mixes, [("Volatility", 1, mine)], "0.0%"), Chart("Biggest drop", "bar", mixes, [("Biggest drop", 3, DOWN)], "0.0%")])
    for table in (weights, spread):
        if sheet and table.rows:
            a, b = at[table.title]
            book.heat(sheet, a, 1, b, len(table.columns) - 1)

    futures = content.outlook_tables(report)
    band = [("Great, 1 in 20 is higher", 5, UP), ("Above average", 4, COLORS[5]), ("Middle", 3, mine), ("Below average", 2, COLORS[1]), ("Poor, 1 in 20 is lower", 1, DOWN)]
    page("Portfolio", "Outlook", "The range that the account could end up in", [content.chance_table(report), *futures], [Chart(t.title, "line", t, band, "#,##0") for t in futures])

    income, months = content.income_table(report), content.income_month_table(report)
    page("Portfolio", "Income and dates", "Dividends and earnings ahead, and what the companies did", [months, income, content.earnings_table(report), content.action_table(report)],
         [Chart(months.title, "column", months, [("Dividends", 1, mine)], "#,##0"), Chart("Dividends of the next 12 months, by stock", "bar", income, [("Expected dividends", 2, mine)], "#,##0", first=10)])

    page("Portfolio", "Journal", "Why you bought, and what your trades say about you",
         [facts_table("Your sales", content.sale_facts(report)), content.reason_table(report), content.habit_table(report), content.thesis_table(report)])

    score, losses = content.score_table(report), next((t for t in content.tax_tables(report) if t.title.startswith("Losses")), content.Table("", [], []))
    page("Portfolio", "Sell ideas", "What simple rules say about the stocks you own", [content.sell_table(report), content.keep_table(report), score], [Chart("Score of each stock, out of 100", "column", score, [("Score", 1, mine)], "0")])
    page("Portfolio", "Tax estimate", "What your trades could cost in tax, and which losses could lower it", content.tax_tables(report), [Chart("Losses you could take this year", "bar", losses, [("Loss", 4, None)], "#,##0", first=12)])

    values = content.valuation_table(report)
    sheet, at = page("Portfolio", "Valuation", "What each stock could be worth", [values, content.not_valued(report)])
    if sheet and values.rows:
        a, b = at[values.title]
        for sign, color in ((">", UP), ("<", DOWN)):
            sheet.conditional_format(a, 3, b, 10, {"type": "formula", "criteria": f'=AND(D{a + 1}<>"",D{a + 1}{sign}$C{a + 1})', "format": book.book.add_format({"font_color": color})})
        sheet.freeze_panes(0, 1)


def market_pages(report, page):
    sectors, vix = content.market_sector_table(report), content.vix_table(report)
    page("Market", "Market", "The latest prices, and how calm the market is", [content.price_table(report), facts_table("Behind the index", content.breadth_facts(report))],
         [Chart(f"VIX, the volatility that investors expect, {vix.note.rstrip('.').lower()}", "line", vix, [("VIX", 1, COLORS[1])], "0", sheet=VIX, dates=True)])
    breadth = content.breadth_table(report)
    page("Market", "Sectors", "Which parts of the US market lead", [sectors, content.rotation_table(report), breadth],
         [Chart("US sectors, past month", "column", sectors, [("Month", 4, None)], "0.0%"), Chart("Stocks that rose and fell", "column", breadth, [("Rose", 1, UP), ("Fell", 2, DOWN)], "0")], keep="market")
    movers = content.mover_tables(report)
    page("Market", "Biggest moves", "Large and mid-size US stocks", movers,
         [Chart(t.title, "bar", t, [("Change", 5, None)], "+0.0%;-0.0%", first=10) for t in movers[:2]])
    world = content.world_table(report)
    page("Market", "World", "Stock indexes around the world", [world], [Chart("World indexes, this year", "column", world, [("This year", 8, None)], "0%")])
    page("Market", "News", "About your stocks and the market", [content.news_table(report)])


def economy_pages(report, page):
    colors = dict(zip(report.places.values(), PLACE_COLORS))
    history, months, growth = content.history_table(report), content.month_figures(report), content.growth_table(report)

    def lines(title, table, called, kind="line", number="0%"):
        """One line or column for each country that has the figure. called: how its heading goes on after the country's name."""
        at = {label: c for c, (label, _) in enumerate(table.columns)}
        series = [(place, at[f"{place} {called}"], color) for place, color in colors.items() if f"{place} {called}" in at]
        first = next((i for i, row in enumerate(table.rows) if any(row[c] is not None for _, c, _ in series)), 0)    # the graphs can have other ranges
        return Chart(title, kind, table if series else content.Table("", [], []), series, number, skip=first, **({"sheet": HISTORY, "dates": True} if kind == "line" else {}))

    places = content.and_list(list(colors))
    page("Economy", "Economy", f"{places}, as picked on the Economy tab", [content.economy_table(report)], [lines("Inflation, past year", history, "inflation"), lines("Unemployment", history, "unemployment")], keep="inflation")
    page("Economy", "Interest rates", "What money costs, and how that changed", [content.rate_table(report)],
         [lines("Central bank rate", history, "central bank rate"), lines("10-year government bond", history, "10-year bond"), lines("2-year government bond", history, "2-year bond"), lines("10-year minus 2-year bond", history, "10-year minus 2-year")])
    page("Economy", "Jobs and growth", "Month by month, and growth by quarter", [months, growth],
         [lines("New jobs, thousands", months, "new jobs, thousands", "column", "#,##0"), lines("Economic growth, past year", growth, "past year", "column", "0.0%")])
    commodities, pairs = content.moving_table(report, "commodities"), content.moving_table(report, "currencies")
    page("Economy", "Commodities, currencies", "What raw materials and currencies did", [commodities, pairs],
         [Chart("Commodities, past year", "column", commodities, [("Year", 8, None)], "0%"), Chart("Currencies, past year", "column", pairs, [("Year", 8, None)], "0.0%")])
    page("Economy", "Announcements", "Economic figures that came out, and those to come", content.event_tables(report))
