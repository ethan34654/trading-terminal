"""Any graph of the page as an Excel file: what it shows and of what, the points it is drawn from as an Excel table, and the same graph
as one of Excel's own.

chart_export.js sends what is on the screen, so the file has the view that is open, such as the 1-hour candles. The file is made here
and nothing is sent anywhere, except that Yahoo is asked for the names of the companies.
"""
import re
import time
from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend.common import currencies
from backend.common.search import quotes_of
from backend.common.shared import TICKER, add_script
from backend.portfolio import portfolios
from backend.portfolio.reports.report_excel import CELL, COLORS, DIM, DOWN, FORMATS, HEAD, INK, LINE, RIGHT, UP, WIDTHS, Book

EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MOST_ROWS, MOST_COLUMNS = 100_000, 200
MOST_LINES = 12             # in Excel's graph. The table has all of them
MOST_NAMES = 20             # companies whose names are looked up
NAME_SECONDS = 24 * 3600
CHART_WIDTH, CHART_HEIGHT = 760, 400

Cell = float | str | None


# "$1,234.50", "CA$12", "-0.7%" and "+23,900" of a mixed column
WRITTEN = re.compile(r"([+-]?)([^\d\s.,+-]{0,4})([\d,]*\.?\d+)([KMBT]?)([%×]?)")
TIMES = {"": 1, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}


class Column(BaseModel):
    name: str = Field(max_length=200)
    kind: Literal["date", "minute", "price", "rate", "money", "number", "ratio", "percent", "yield", "change", "points", "text", "mixed"] = "number"    # mixed: numbers written as the page has them, each with its own unit, such as "4.0%" and "$12"


class Graph(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    symbols: list[str] = Field([], max_length=60)
    about: list[tuple[str, str]] = Field([], max_length=30)    # more lines about it, such as the length of time
    account: bool = False    # whether it shows the open portfolio
    x: str = Field("", max_length=200)
    y: str = Field("", max_length=200)
    source: str = Field("", max_length=2000)
    chart: Literal["line", "column", "bar", "stacked", "scatter", "pie", "candles", ""] = "line"
    plot: list[int] = Field([], max_length=MOST_COLUMNS)    # the columns with the lines. Without it, every column of numbers
    columns: list[Column] = Field(min_length=1, max_length=MOST_COLUMNS)
    rows: list[list[Cell]] = Field(min_length=1, max_length=MOST_ROWS)


# ------------------------------------------------------------------ names
names = {}    # symbol -> (time, "Microsoft Corporation (MSFT), NasdaqGS")


def called(symbols):
    """Each ticker with its company or fund, or alone if Yahoo doesn't say."""
    symbols = [s for s in dict.fromkeys(s.strip().upper() for s in symbols) if TICKER.fullmatch(s)]
    new = [s for s in symbols[:MOST_NAMES] if time.time() - names.get(s, (0,))[0] > NAME_SECONDS]
    if new:
        try:
            found, _ = quotes_of(new)
        except Exception:
            found = {}
        for s in new:
            q = found.get(s) or {}
            if name := q.get("longName") or q.get("shortName"):
                place = q.get("fullExchangeName") or q.get("exchangeName")
                names[s] = time.time(), f"{name} ({s})" + (f", {place}" if place else "")
    return [names[s][1] if s in names else s for s in symbols]


# ------------------------------------------------------------------ what Excel allows
def sheet_name(title):
    """At most 31 characters, and none of []:*?/\\ in them."""
    name = " ".join(re.sub(r"[\[\]:*?/\\]", " ", title).split())
    if len(name) > 31:
        name = name[:32].rsplit(" ", 1)[0][:31] if " " in name[:32] else name[:31]
    name = name.strip("' ,.")
    return name if name and name.lower() != "history" else "Graph"    # which Excel keeps for itself


def table_name(title):
    """Letters, digits and _, and nothing that could be the address of a cell, such as MSFT1."""
    name = "_".join(re.findall(r"[A-Za-z0-9]+", title))[:80].strip("_") or "Graph"
    return name if "_" in name and name[0].isalpha() else f"Table_{name}"


def file_name(title):
    return "-".join(re.findall(r"[a-z0-9]+", title.lower()))[:80].strip("-") or "graph"


def headings(columns):
    """Excel needs a different name above every column of a table."""
    found, seen = [], set()
    for i, c in enumerate(columns, 1):
        base = name = " ".join(c.name.split()) or f"Column {i}"
        n = 2
        while name.lower() in seen:
            name, n = f"{base} ({n})", n + 1
        seen.add(name.lower())
        found.append(name)
    return found


def value_of(value, kind):
    """A cell as Excel keeps it. A date that can't be read stays a text."""
    if value is None or value == "":
        return None
    try:
        if kind == "date":
            return date.fromisoformat(value[:10]) if isinstance(value, str) else datetime.fromtimestamp(value, timezone.utc).date()
        if kind == "minute" and not isinstance(value, str):    # the clock where the stock trades, sent as if that were UTC
            return datetime.fromtimestamp(value, timezone.utc).replace(tzinfo=None, microsecond=0)
    except (ValueError, OverflowError, OSError, TypeError):
        pass
    return value[:CELL] if isinstance(value, str) else value


def written(text):
    """The number in a text and how Excel shows it the same way, or None if it isn't one."""
    found = WRITTEN.fullmatch(text)
    if not found:
        return None
    sign, currency, digits, size, unit = found.groups()
    value = round(float(digits.replace(",", "")) * TIMES[size] / (100 if unit == "%" else 1), 12) * (-1 if sign == "-" else 1)
    places = 0 if size else len(digits.partition(".")[2])
    shown = "#,##0" + (f".{'0' * places}" if places else "") + {"%": "%", "×": '"×"', "": ""}[unit]
    return value, (f'"{currency}"' if currency and '"' not in currency else "") + shown


# ------------------------------------------------------------------ the file
def draw(book, sheet, graph, heads, first, last, at):
    """The same graph as Excel's own, which follows the table when a number in it is changed. at: the column it goes in."""
    numbers = [i for i, c in enumerate(graph.columns) if i and c.kind not in ("text", "date", "minute", "mixed")]
    lines = [i for i in graph.plot if i in numbers][:MOST_LINES] if graph.plot else numbers[:MOST_LINES]
    if not graph.chart or not lines or len(heads) < 2:
        return
    name, kind = sheet.get_name(), graph.chart
    candles, line = kind == "candles" and len(lines) >= 4, kind in ("line", "candles")
    chart = book.book.add_chart({"type": "stock"} if candles else {"type": "line"} if line else {"type": "scatter"} if kind == "scatter"
                                else {"type": "column", "subtype": "stacked"} if kind == "stacked" else {"type": kind})
    for n, c in enumerate(lines[:4] if candles else lines[:1] if kind == "pie" else lines):
        color = COLORS[n % len(COLORS)]
        one = {"name": [name, first - 1, c], "categories": [name, first, 0, last, 0], "values": [name, first, c, last, c]}
        if candles:
            one["line"] = {"none": True}
        elif line:
            one["line"] = {"color": color, "width": 1.75, **({"dash_type": "dash"} if n >= len(COLORS) else {})}
        elif kind == "scatter":
            one["marker"] = {"type": "circle", "size": 5, "fill": {"color": color}, "border": {"none": True}}
        elif kind == "pie":
            one["data_labels"] = {"percentage": True, "position": "best_fit"}
        else:
            one["fill"] = {"color": color}
            if len(lines) == 1:
                one.update(invert_if_negative=True, invert_if_negative_color=DOWN)
        chart.add_series(one)
    if candles:
        chart.set_up_down_bars({"up": {"fill": {"color": UP}, "border": {"color": UP}}, "down": {"fill": {"color": DOWN}, "border": {"color": DOWN}}})
        chart.set_high_low_lines({"line": {"color": DIM, "width": 0.75}})
    text = {"color": DIM, "size": 9}
    x_kind, y_kind = graph.columns[0].kind, graph.columns[lines[0]].kind
    named = (graph.y, graph.x) if kind == "bar" and graph.x else (graph.x, graph.y)    # bars lie on their side, so what the bottom counts is their size
    across = {"name": named[0] or heads[0], "name_font": text, "num_font": text, "label_position": "low", "line": {"color": LINE}}
    if x_kind == "date" and kind != "scatter":
        across.update(date_axis=True, num_format="d mmm yyyy")
    elif x_kind == "minute":
        across.update(text_axis=True, num_format="d mmm hh:mm", interval_unit=max(1, (last - first) // 8))
    elif x_kind != "text":
        across["num_format"] = FORMATS[x_kind]
    up = {"name": named[1] or (heads[lines[0]] if len(lines) == 1 else ""), "name_font": text, "num_font": text, "num_format": FORMATS[y_kind], "line": {"none": True}, "major_gridlines": {"visible": True, "line": {"color": LINE, "width": 0.75}}}
    if kind == "bar":    # lies on its side, and so do its axes
        across["reverse"] = True
        across, up = up, across
    if kind != "pie":
        chart.set_x_axis(across)
        chart.set_y_axis(up)
    chart.show_blanks_as("span" if line else "gap")
    chart.set_title({"name": graph.title, "name_font": {"size": 12, "bold": True, "color": INK}})
    chart.set_legend({"none": True} if candles or len(lines) == 1 and kind != "pie" else {"position": "bottom", "font": text})
    chart.set_size({"width": CHART_WIDTH, "height": max(CHART_HEIGHT, min(24 * (last - first + 1) + 90, 1200)) if kind == "bar" else CHART_HEIGHT})
    sheet.insert_chart(0, at, chart, {"x_offset": 20, "y_offset": 10, "object_position": 3, "description": graph.title})


def write_graph(graph, about):
    """graph: a Graph. about: (name, text) lines for the top of the sheet."""
    book = Book()
    sheet = book.book.add_worksheet(sheet_name(graph.title))
    book.book.set_properties({"title": graph.title, "comments": "Made by Trading Terminal"})
    sheet.set_row(0, 28)
    sheet.write_string(0, 0, graph.title, book.look(bold=True, font_size=16))
    for r, (label, text) in enumerate(about, 1):
        sheet.write_string(r, 0, label, book.look(bold=True, font_color=DIM))
        sheet.write_string(r, 1, text[:CELL], book.look())

    heads, wide = headings(graph.columns), len(graph.columns)
    head = len(about) + 2
    first, last = head + 1, head + len(graph.rows)
    for c, column in enumerate(graph.columns):
        kind = "text" if column.kind == "mixed" else column.kind
        style, longest = book.kind(kind), 0
        for r, row in enumerate(graph.rows, first):
            value = value_of(row[c] if c < len(row) else None, column.kind)
            if value is None:
                continue
            if column.kind == "mixed" and isinstance(value, str) and (number := written(value)):
                sheet.write_number(r, c, number[0], book.look(num_format=number[1], align="right"))
                continue
            book.write(sheet, r, c, value, kind, **({"align": "right"} if column.kind == "mixed" else {})) if isinstance(value, (str, date)) else sheet.write_number(r, c, value, style)
            if isinstance(value, str):
                longest = max(longest, len(value))
        words = max((len(w) for w in heads[c].split()), default=0)
        label = max((len(name) for name, _ in about), default=0) if not c else 0
        sheet.set_column(c, c, min(60, max(WIDTHS[kind], words + 5, len(heads[c]) / 2 + 5, longest + 2, label + 3)))    # with room for the button that filters
    look = lambda c: book.look(bold=True, font_color="#FFFFFF", bg_color=HEAD, text_wrap=True, valign="vcenter", align="right" if c.kind in RIGHT or c.kind == "mixed" else "left")
    sheet.set_row(head, 34)
    sheet.add_table(head, 0, last, wide - 1, {"name": table_name(graph.title), "style": "Table Style Light 1", "columns": [{"header": h, "header_format": look(c)} for h, c in zip(heads, graph.columns)]})
    draw(book, sheet, graph, heads, first, last, wide)
    sheet.set_landscape()
    sheet.fit_to_pages(1, 0)
    sheet.repeat_rows(head)
    return book.close()


def sides(graph):
    """What each side counts. Bars lie on their side, and a pie or a table has no sides."""
    if graph.chart == "bar" and not graph.x:
        return [("Along the bottom", graph.y)]
    return [("Up the side" if graph.chart not in ("pie", "") else "Shows", graph.y), ("Along the bottom", graph.x)]


router = APIRouter()
add_script(router, "common/chart_export.js")


@router.post("/api/export/graph")
def export_graph(graph: Graph):
    found = called(graph.symbols)
    about = [("Graph" if graph.chart else "Table", graph.title)]
    if found:
        about.append(("Company or fund" if len(found) == 1 else "Companies or funds", "; ".join(found)))
    if graph.account:
        about += [("Portfolio", f"{portfolios.current().name}, a practice account with virtual money"), ("Currency", currencies.NAMES[portfolios.current().currency])]
    about += graph.about
    about += [(name, text) for name, text in sides(graph) if text]
    about.append(("Rows", f"{len(graph.rows):,}"))
    if graph.source:
        about.append(("Source", graph.source))
    about.append(("Exported", datetime.now().strftime("%Y-%m-%d %H:%M") + " on this computer's clock"))
    name = f"{file_name(graph.title)}-{datetime.now():%Y-%m-%d}.xlsx"
    return Response(write_graph(graph, about), media_type=EXCEL, headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
