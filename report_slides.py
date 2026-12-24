"""Writes the portfolio report as PowerPoint slides.

Charts and tables are PowerPoint's own, and the colors and fonts are the file's theme, so everything can be edited there.
"""
import io
import math
import re

from fastapi import HTTPException

import report as content
from report import and_list, percent, said
from report_excel import COLORS, DOWN, QUIET, UP

NAVY, INK, DIM, LINE, PALE, WHITE = "#0F2A43", "#17242F", "#55677A", "#D5DEE6", "#F1F4F7", "#FFFFFF"
FONT = "Calibri"
WIDE, HIGH, EDGE = 13.333, 7.5, 0.6      # inches
TOP, BOTTOM = 1.75, 6.7                  # where the content of a slide starts and ends
INNER = WIDE - 2 * EDGE
MOST_HOLDINGS = 12
NO_STYLE = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"    # PowerPoint's name for a table without lines and fills


def ratio(x):
    return "–" if x is None else f"{x:.2f}"


def share(x):
    return "–" if x is None else f"{x:.1%}"


def change(x):
    """A colored text, green above zero and red below it."""
    return "–" if x is None else ("0.0%", INK) if abs(x) < 0.0005 else (f"{x:+.1%}", UP if x > 0 else DOWN)


def short(text, most):
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0].rstrip(",;:") + "…"


class Deck:
    def __init__(self, footer):
        try:
            import pptx
        except ImportError:
            raise HTTPException(501, "PowerPoint files need the package python-pptx. Close the app and start it with start.bat to install it")
        from pptx.chart.data import CategoryChartData
        from pptx.dml.color import RGBColor
        from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION, XL_TICK_MARK
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
        from pptx.oxml import parse_xml
        from pptx.util import Inches, Pt
        self.Data, self.RGB, self.Type, self.Legend, self.Label, self.Tick = CategoryChartData, RGBColor, XL_CHART_TYPE, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION, XL_TICK_MARK
        self.Shape, self.Anchor, self.Align, self.parse, self.Inches, self.Pt = MSO_SHAPE, MSO_ANCHOR, PP_ALIGN, parse_xml, Inches, Pt
        self.file = pptx.Presentation()
        self.file.slide_width, self.file.slide_height = Inches(WIDE), Inches(HIGH)
        self.theme()
        self.cover_layout, self.layout = self.layouts(footer)

    # ---- the frame that all slides share
    def theme(self):
        """The colors and fonts that PowerPoint offers when someone edits the slides."""
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT
        part = self.file.slide_master.part.part_related_by(RT.THEME)
        text = part.blob.decode("utf-8")
        colors = dict(dk1=INK, lt1=WHITE, dk2=NAVY, lt2=PALE, **{f"accent{i}": c for i, c in enumerate(COLORS[:6], 1)}, hlink=COLORS[0], folHlink=COLORS[3])
        for name, color in colors.items():
            text = re.sub(rf"<a:{name}>.*?</a:{name}>", f'<a:{name}><a:srgbClr val="{color[1:]}"/></a:{name}>', text, flags=re.S)
        text = re.sub(r'(<a:(?:major|minor)Font>\s*<a:latin typeface=")[^"]*', rf"\g<1>{FONT}", text)
        part._blob = text.encode("utf-8")

    def layouts(self, footer):
        """Keeps two of the usual layouts and fits them to wide slides."""
        layouts = self.file.slide_layouts
        cover, plain = layouts.get_by_name("Title Slide"), layouts.get_by_name("Title Only")
        for other in [x for x in layouts if x not in (cover, plain)]:
            layouts.remove(other)
        for holder in (self.file.slide_master, cover, plain):
            for shape in list(holder.placeholders):
                if shape.placeholder_format.type in (13, 15, 16):    # number, footer and date, which are written below instead
                    shape._element.getparent().remove(shape._element)
        for holder in (self.file.slide_master, plain):
            title = next(s for s in holder.placeholders if s.placeholder_format.type == 1)
            self.put(title, EDGE, 0.42, INNER, 0.7)
            frame = title.text_frame
            frame.vertical_anchor, frame.word_wrap = self.Anchor.MIDDLE, True
            frame.margin_left = frame.margin_right = 0
        for shape in self.file.slide_master.placeholders:
            if shape.placeholder_format.type == 2:
                self.put(shape, EDGE, TOP, INNER, BOTTOM - TOP)
        style = self.file.slide_master._element.find(".//{*}titleStyle/{*}lvl1pPr")
        style.set("algn", "l")
        size = style.find("{*}defRPr")
        size.set("sz", "2800")
        size.set("b", "1")
        for shape, y, height in zip(sorted(cover.placeholders, key=lambda s: s.placeholder_format.idx), (1.5, 2.75), (1.2, 0.6)):
            self.put(shape, 0.9, y, 11.5, height)
            shape.text_frame.margin_left = 0
        cover.background.fill.solid()
        cover.background.fill.fore_color.rgb = self.color(NAVY)
        self.on_layout(plain, EDGE, footer, "l")
        self.on_layout(plain, WIDE - EDGE - 1, None, "r")
        return cover, plain

    def on_layout(self, layout, x, text, align):
        """A small line at the bottom of every slide, or the slide's number."""
        inside = (f'<a:r><a:rPr lang="en-US" sz="1000"><a:solidFill><a:srgbClr val="{DIM[1:]}"/></a:solidFill></a:rPr><a:t></a:t></a:r>' if text else
                  f'<a:fld id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" type="slidenum"><a:rPr lang="en-US" sz="1000"><a:solidFill><a:srgbClr val="{DIM[1:]}"/></a:solidFill></a:rPr><a:t>1</a:t></a:fld>')
        width = 9 if text else 1
        emu = lambda inches: int(self.Inches(inches))
        shape = self.parse(
            '<p:sp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            f'<p:nvSpPr><p:cNvPr id="{90 + len(layout.shapes)}" name="{"Footer" if text else "Slide number"} text"/><p:cNvSpPr txBox="1"/><p:nvPr userDrawn="1"/></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{emu(x)}" y="{emu(7.02)}"/><a:ext cx="{emu(width)}" cy="{emu(0.28)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
            f'<p:txBody><a:bodyPr wrap="square" lIns="0" rIns="0" tIns="0" bIns="0" anchor="ctr"/><a:lstStyle/><a:p><a:pPr algn="{align}"/>{inside}</a:p></p:txBody></p:sp>')
        if text:
            shape.find(".//{*}t").text = text
        layout.shapes._spTree.append(shape)

    # ---- pieces
    def color(self, value):
        return self.RGB.from_string(value[1:])

    def put(self, shape, x, y, width, height):
        shape.left, shape.top, shape.width, shape.height = (self.Inches(v) for v in (x, y, width, height))

    def slide(self, title, about=""):
        slide = self.file.slides.add_slide(self.layout)
        slide.shapes.title.text = title
        if about:
            self.text(slide, EDGE, 1.14, INNER, 0.36, [[(about, 14, DIM, False)]])
        return slide

    def text(self, slide, x, y, width, height, paragraphs, align=None, anchor=None, gap=0):
        """paragraphs: lists of (text, size, color, bold)"""
        box = slide.shapes.add_textbox(*(self.Inches(v) for v in (x, y, width, height)))
        frame = box.text_frame
        frame.word_wrap = True
        frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
        frame.vertical_anchor = anchor or self.Anchor.TOP
        for i, runs in enumerate(paragraphs):
            line = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
            line.alignment, line.space_after = align, self.Pt(gap)
            for text, size, color, bold in runs:
                self.run(line, text, size, color, bold)
        return box

    def run(self, line, text, size, color, bold=False, link=None):
        run = line.add_run()
        run.text, run.font.size, run.font.bold = text, self.Pt(size), bold
        run.font.color.rgb = self.color(color)
        if link:
            run.hyperlink.address = link

    def card(self, slide, x, y, width, height):
        shape = slide.shapes.add_shape(self.Shape.RECTANGLE, *(self.Inches(v) for v in (x, y, width, height)))
        shape.fill.solid()
        shape.fill.fore_color.rgb = self.color(PALE)
        shape.line.fill.background()
        shape._element.remove(shape._element.find("{*}style"))    # which adds a shadow

    def tiles(self, slide, y, found, height=1.15):
        """A row of large numbers. found: (label, text or colored text)"""
        gap = 0.2
        width = (INNER - gap * (len(found) - 1)) / len(found)
        for i, (label, value) in enumerate(found):
            text, color = value if isinstance(value, tuple) else (value, INK)
            x = EDGE + i * (width + gap)
            self.card(slide, x, y, width, height)
            self.text(slide, x + 0.18, y + 0.14, width - 0.3, height - 0.2, [[(label, 12, DIM, False)], [(text, 24 if len(text) < 14 else 20, color, True)]], gap=2)

    def points(self, slide, x, y, width, height, found, columns=1):
        """Short sentences with a heading each, in cards."""
        lines = math.ceil(len(found) / columns)
        gap = 0.18
        tall, wide = min((height - gap * (lines - 1)) / lines, 1.25), (width - gap * (columns - 1)) / columns
        for i, (heading, sentence) in enumerate(found):
            left, top = x + (i % columns) * (wide + gap), y + (i // columns) * (tall + gap)
            self.card(slide, left, top, wide, tall)
            self.text(slide, left + 0.18, top, wide - 0.36, tall, [[(heading, 13, COLORS[0], True)], [(sentence, 14, INK, False)]], anchor=self.Anchor.MIDDLE, gap=1)

    def caption(self, slide, text):
        self.text(slide, EDGE, 6.79, INNER, 0.2, [[(text, 10, DIM, False)]])

    def title_of(self, slide, x, y, width, text):
        self.text(slide, x, y, width, 0.3, [[(text, 14, INK, True)]])

    def table(self, slide, x, y, columns, rows, size=12, height=None, bold_last=False, least=0.32):
        """columns: (heading, width, "l" or "r"). A cell is a text or (text, color) or (text, color, link). Returns the rows that didn't fit in height."""
        def lines(cell, width):
            text = cell[0] if isinstance(cell, tuple) else cell
            return max(1, math.ceil(len(text) * size * 0.0072 / (width - 0.16)))

        heads = max(lines(label, width) for label, width, _ in columns)
        tall = [max(least, max(lines(cell, c[1]) for cell, c in zip(row, columns)) * size * 0.0172 + 0.1) for row in rows]
        fit, used = len(rows), heads * size * 0.0172 + 0.12
        head_height = used
        if height:
            for i, h in enumerate(tall):
                used += h
                if used > height + 0.01:
                    fit = i
                    break
        shown = rows[:fit]
        frame = slide.shapes.add_table(len(shown) + 1, len(columns), *(self.Inches(v) for v in (x, y, sum(c[1] for c in columns), head_height + sum(tall[:fit]))))
        frame.name = columns[0][0] or "Table"
        grid = frame.table
        grid.horz_banding = False
        frame._element.find(".//{*}tableStyleId").text = NO_STYLE
        for c, (_, width, _) in enumerate(columns):
            grid.columns[c].width = self.Inches(width)
        for r, row in enumerate([[label for label, _, _ in columns], *shown]):
            grid.rows[r].height = self.Inches(head_height if r == 0 else tall[r - 1])
            for c, value in enumerate(row):
                text, color, link = (*value, None)[:3] if isinstance(value, tuple) else (value, INK, None)
                cell = grid.cell(r, c)
                cell.margin_left = cell.margin_right = self.Inches(0.08)
                cell.margin_top = cell.margin_bottom = self.Inches(0.03)
                cell.vertical_anchor = self.Anchor.MIDDLE
                line = cell.text_frame.paragraphs[0]
                line.alignment = self.Align.RIGHT if columns[c][2] == "r" else self.Align.LEFT
                last = bold_last and r == len(shown)
                self.run(line, text or " ", size, WHITE if r == 0 else color, r == 0 or last or (c == 0 and len(columns) > 2), link)
                if r == 0:
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = self.color(NAVY)
                else:
                    self.rule(cell)
        return rows[fit:]

    def rule(self, cell):
        """A thin line below a cell."""
        line = self.parse(f'<a:lnB xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" w="6350"><a:solidFill><a:srgbClr val="{LINE[1:]}"/></a:solidFill></a:lnB>')
        cell._tc.get_or_add_tcPr().insert(0, line)

    def chart(self, slide, x, y, width, height, kind, names, series, number, about, signs=False):
        """series: (name, values, color). signs: green above zero and red below it."""
        data = self.Data(number_format=number)
        data.categories = names
        for name, values, _ in series:
            data.add_series(name, values)
        types = {"line": self.Type.LINE, "column": self.Type.COLUMN_CLUSTERED, "bar": self.Type.BAR_CLUSTERED, "ring": self.Type.DOUGHNUT}
        frame = slide.shapes.add_chart(types[kind], *(self.Inches(v) for v in (x, y, width, height)), data)
        frame.name = about
        frame._element.find(".//{*}cNvPr").set("descr", about)
        chart, one = frame.chart, len(series) == 1
        chart.font.size, chart.font.name = self.Pt(11), FONT
        chart.font.color.rgb = self.color(DIM)
        chart.has_title = False
        chart.has_legend = kind == "ring" or not one
        if chart.has_legend:
            chart.legend.position = self.Legend.RIGHT if kind == "ring" else self.Legend.BOTTOM
            chart.legend.include_in_layout = False
        plot = chart.plots[0]
        if kind == "ring":
            for i, color in enumerate(series[0][2]):
                fill = plot.series[0].points[i].format
                fill.fill.solid()
                fill.fill.fore_color.rgb = self.color(color)
                fill.line.color.rgb = self.color(WHITE)
            plot._element.find("{*}holeSize").set("val", "62")
            return chart
        across, up = chart.category_axis, chart.value_axis
        across.format.line.color.rgb = self.color(LINE)
        across.major_tick_mark = up.major_tick_mark = self.Tick.NONE
        across.tick_label_position = self.Label.LOW
        across.has_major_gridlines = False
        up.format.line.fill.background()
        up.tick_labels.number_format, up.tick_labels.number_format_is_linked = number, False
        up.major_gridlines.format.line.color.rgb = self.color("#E4EAF0")
        if kind == "line":
            for (_, _, color), found in zip(series, plot.series):
                found.smooth = False
                found.format.line.color.rgb = self.color(color)
                found.format.line.width = self.Pt(2.5 if color == COLORS[0] else 1.5)
            across.tick_labels.number_format, across.tick_labels.number_format_is_linked = "mmm yyyy", False
            months = max(1, (names[-1] - names[0]).days // 330)    # between two dates below the line, so that they stay level
            unit = '<c:{} xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" val="{}"/>'
            after = across._element.find("{*}baseTimeUnit")
            for tag, value in (("majorTimeUnit", "months"), ("majorUnit", months)):
                after.addnext(self.parse(unit.format(tag, value)))
            low = min(min(values) for _, values, _ in series)
            up.minimum_scale = low // 10 * 10
            return chart
        plot.gap_width, plot.overlap = 55 + 85 * max(0, 6 - len(names)), -5    # so that a few bars don't get thick
        for (_, values, color), found in zip(series, plot.series):
            found.invert_if_negative = False
            if signs:
                for i, v in enumerate(values):
                    fill = found.points[i].format.fill
                    fill.solid()
                    fill.fore_color.rgb = self.color(UP if (v or 0) >= 0 else DOWN)
            else:
                found.format.fill.solid()
                found.format.fill.fore_color.rgb = self.color(color)
        if one:
            up.visible = up.has_major_gridlines = False
            plot.has_data_labels = True
            labels = plot.data_labels
            labels.show_value, labels.number_format, labels.number_format_is_linked = True, number, False
            labels.font.size = self.Pt(11)
            labels.font.color.rgb = self.color(INK)
        if kind == "bar":
            across.reverse_order = True
        return chart


# ------------------------------------------------------------------ slides
def write_slides(report):
    """report: from report.py. A slide without its numbers is left out, and the last ones say what is missing."""
    deck = Deck(f"{report.name}  |  {said(report.made.date().isoformat())}  |  Practice account with virtual money")
    for add in (cover, overview, performance, holdings, inside, risk, crashes, attribution, profits, theses, valuations, market, headlines, method):
        add(deck, report)
    deck.file.core_properties.title = f"{report.name}: portfolio report"
    deck.file.core_properties.author = "Trading Terminal"
    out = io.BytesIO()
    deck.file.save(out)
    return out.getvalue()


def cover(deck, report):
    slide = deck.file.slides.add_slide(deck.cover_layout)
    title, about = sorted(slide.placeholders, key=lambda s: s.placeholder_format.idx)[:2]
    times = report.get("benchmarks").get("times")
    for shape, text, size, color in ((title, report.name, 44, WHITE), (about, "Portfolio report" + (f", {said(times[0])} to {said(times[-1])}" if times else f", {said(report.made.date().isoformat())}"), 20, "#CADCEC")):
        line = shape.text_frame.paragraphs[0]
        line.alignment = deck.Align.LEFT
        deck.run(line, text, size, color, size == 44)
    found = [("Account value", report.money(report.account["total"])), ("Total profit", report.money(report.account["return"]))]
    rows = report.get("benchmarks").get("rows", {})
    if rows:
        name, other = content.benchmark(report)
        found.append(("Return", f"{rows['account']['return']:+.1%}"))
        if other:
            found.append((f"{name}, same days", f"{other['return']:+.1%}"))
    for i, (label, value) in enumerate(found):
        deck.text(slide, 0.9 + i * 3, 4.5, 2.8, 1.2, [[(label, 14, "#CADCEC", False)], [(value, 28, WHITE, True)]], gap=4)
    deck.text(slide, 0.9, 6.6, 11.5, 0.4, [[("A practice account with virtual money. Prices from Yahoo Finance can be delayed. This isn't investment advice.", 12, "#CADCEC", False)]])


def overview(deck, report):
    account, loss = report.account, report.get("loss")
    slide = deck.slide(content.headline(report), "The account at a glance")
    worst = (report.get("risk").get("drop") or {}).get("worst")
    found = [("Account value", report.money(account["total"])), ("Total profit", (report.money(account["return"]), UP if account["return"] >= 0 else DOWN)), ("Cash", report.money(account["cash"]))]
    found += [("Biggest drop", change(-worst["part"]))] if worst else []
    found += [("A bad day (1 in 20) costs", report.money(loss["var_money"]))] if loss else []
    deck.tiles(slide, TOP, found)
    if points := content.highlights(report):
        deck.title_of(slide, EDGE, 3.2, INNER, "What stands out")
        deck.points(slide, EDGE, 3.6, INNER, BOTTOM - 3.6, points, columns=2)


def performance(deck, report):
    found = report.get("benchmarks")
    if not found.get("rows"):
        return
    yours = found["rows"]["account"]
    beaten = [n for n, r in found["rows"].items() if n != "account" and yours["return"] > r["return"]]
    others = len(found["rows"]) - 1
    title = f"The account beat {and_list(beaten)}" if beaten and len(beaten) < 4 else f"The account beat all {others} benchmarks" if beaten and len(beaten) == others else f"The account beat {len(beaten)} of {others} benchmarks" if beaten else "The account trailed its benchmarks" if others else "How the account grew"
    slide = deck.slide(title, f"Growth of 100, dividends included, in {content.currencies.NAMES[report.currency]}s")
    rows = [["Your account" if n == "account" else n, short(found["about"].get(n, ""), 60), change(r["return"]), change(r["worst_drop"]), share(r["volatility"]), ratio(r["sharpe"]), ratio(r["sortino"]), ratio(r["beta"])] for n, r in found["rows"].items()]
    table = 0.33 + 0.32 * len(rows)
    lines = [("Your account" if n == "account" else n, [v * 100 for v in line], COLORS[i]) for i, (n, line) in enumerate(found["lines"].items())]
    deck.chart(slide, EDGE, 1.6, INNER, BOTTOM - table - 0.2 - 1.6, "line", [content.day(t) for t in found["times"]], lines, "0", "Growth of 100 for the account and its benchmarks")
    deck.table(slide, EDGE, BOTTOM - table - 0.05, [("", 1.6, "l"), ("What it is", 4.633, "l"), ("Return", 1, "r"), ("Biggest drop", 1.3, "r"), ("Volatility", 1.1, "r"), ("Sharpe", 0.85, "r"), ("Sortino", 0.85, "r"), ("Beta", 0.8, "r")], rows)
    note = f"Volatility and the ratios need {found['min_days']} trading days. " if found["days"] < found["min_days"] else ""
    deck.caption(slide, f"{note}{said(found['times'][0])} to {said(found['times'][-1])}. Source: Yahoo Finance and your trades.")


def holdings(deck, report):
    account = report.account
    held, total = sorted(account["holdings"], key=lambda h: -h["value"]), account["total"]
    if not held or total <= 0:
        return
    slide = deck.slide(f"{held[0]['symbol']} is the largest of {len(held)} holdings" if len(held) > 1 else f"All the stock money is in {held[0]['symbol']}", "Holdings and what each one made since it was bought")
    rows = [[h["symbol"], f"{h['qty']:,}", report.money(h["avg"]), report.money(h["price"]), report.money(h["value"]), share(h["value"] / total), change(h["price"] / h["avg"] - 1 if h["avg"] else None)] for h in held[:MOST_HOLDINGS]]
    if rest := held[MOST_HOLDINGS:]:
        value, cost = sum(h["value"] for h in rest), sum(h["qty"] * h["avg"] for h in rest)
        rows.append([f"{len(rest)} others", "", "", "", report.money(value), share(value / total), change(value / cost - 1 if cost else None)])
    if account["others"]:
        rows.append(["Shorts, options", "", "", "", report.money(account["others"]), share(account["others"] / total), ""])
    rows.append(["Cash", "", "", "", report.money(account["cash"]), share(account["cash"] / total), ""])
    deck.table(slide, EDGE, TOP, [("Holding", 1.45, "l"), ("Shares", 0.8, "r"), ("Average cost", 1.25, "r"), ("Price", 1.2, "r"), ("Value", 1.4, "r"), ("Part", 0.8, "r"), ("Profit", 0.95, "r")], rows)
    slices = [(h["symbol"], h["value"], COLORS[i]) for i, h in enumerate(held[:5])]
    slices += [("Other holdings", sum(h["value"] for h in held[5:]), QUIET)] if held[5:] else []
    slices += [("Cash", account["cash"], LINE)] if account["cash"] > 0 else []
    deck.title_of(slide, 8.85, TOP, 3.9, "Parts of the account")
    deck.chart(slide, 8.75, TOP + 0.3, 4.05, 3.6, "ring", [f"{n}  {v / total:.0%}" for n, v, _ in slices], [("Value", [v for _, v, _ in slices], [c for _, _, c in slices])], "#,##0", "Parts of the account by holding")
    deck.caption(slide, "Prices from Yahoo Finance. Profit compares the price with the average cost, without dividends.")


def inside(deck, report):
    found, total = report.get("inside"), report.account["total"]
    if not found or total <= 0:
        return
    sectors = [r for r in found["sectors"] if r["value"] > 0 and r["name"] not in found["gray"]][:10]
    companies = [r for r in found["companies"] if r["value"] > 0][:10]
    if not sectors or not companies:
        return
    funds = found["funds"]
    slide = deck.slide(f"{sectors[0]['name']} is {percent(sectors[0]['value'] / total, 0)} of the account" + (", counting what the funds hold" if funds else ""), f"The companies and sectors behind the holdings{f', with a look inside {and_list(funds)}' if funds and len(funds) < 5 else ''}")
    half = (INNER - 0.4) / 2
    for x, title, rows, name in ((EDGE, "Largest companies", companies, lambda r: short(r["title"] or r["name"], 26)), (EDGE + half + 0.4, "Sectors", sectors, lambda r: r["name"])):
        deck.title_of(slide, x, TOP, half, f"{title}, part of the account")
        deck.chart(slide, x, TOP + 0.3, half, BOTTOM - TOP - 0.3, "bar", [name(r) for r in rows], [("Part of account", [r["value"] / total for r in rows], COLORS[0])], "0.0%", f"{title} as parts of the account")
    if funds:
        deck.caption(slide, "From the lists that funds publish. Bonds and cash inside funds, and what no free list names, aren't shown.")


def risk(deck, report):
    found, whole, loss = report.get("by_holding"), report.get("metrics").get("account") or {}, report.get("loss")
    if not found and not loss:
        return
    stocks = found.get("stocks", [])[:12]
    top = max(stocks, key=lambda s: s["risk"] - s["money"], default=None)
    slide = deck.slide(f"{top['symbol']} is {percent(top['money'], 0)} of the stock money and {percent(top['risk'], 0)} of the risk" if top and len(stocks) > 1 else "How much the account can move", "Risk of today's holdings, on past prices")
    tiles = [("Volatility, a year", share(whole.get("volatility"))), ("Beta to SPY", ratio(whole.get("beta")))] if whole else []
    if loss:
        tiles += [("Value at risk, 95%, 1 day", report.money(loss["var_money"])), ("Average loss beyond it", report.money(loss["shortfall_money"]))]
    if len(stocks) > 1:
        tiles.append(("Risk removed by spreading", percent(1 - found["volatility"] / found["separately"], 0)))
    deck.tiles(slide, TOP, tiles)
    if stocks:
        deck.title_of(slide, EDGE, 3.12, INNER, "Part of the money and part of the risk")
        deck.chart(slide, EDGE, 3.4, INNER, BOTTOM - 3.4, "column", [s["symbol"] for s in stocks], [("Part of the money", [s["money"] for s in stocks], QUIET), ("Part of the risk", [s["risk"] for s in stocks], COLORS[0])], "0%", "Each holding's part of the money in stocks and of the risk")
    deck.caption(slide, "Value at risk: on 1 day in 20, the loss would have been this much or more. " + (f"Prices from {said(loss['from'])} to {said(loss['to'])}." if loss else ""))


def crashes(deck, report):
    found, factors = report.get("stress").get("crashes", []), report.get("factors").get("mix", {}).get("factors", [])
    if not found:
        return
    worst = min(found, key=lambda c: c["account"])
    slide = deck.slide(f"A repeat of the {short(worst['name'], 40).lower() if not worst['name'].startswith('US') else worst['name']} would cost about {percent(worst['account'], 0)}", "What today's holdings would have done in past crashes, and what drives them")
    width = 7.4 if factors else INNER
    deck.title_of(slide, EDGE, TOP, width, "Past crashes on today's holdings")
    deck.chart(slide, EDGE, TOP + 0.3, width, BOTTOM - TOP - 0.3, "column", [c["name"] for c in found], [("S&P 500", [c["market"] for c in found], QUIET), ("Your account", [c["account"] for c in found], COLORS[0])], "0%", "The S&P 500 and the account in past crashes")
    if factors:
        x = EDGE + width + 0.4
        deck.title_of(slide, x, TOP, 4.3, "Factor exposure")
        deck.table(slide, x, TOP + 0.35, [("Factor", 1.45, "l"), ("Exposure", 1, "r"), ("Likely range", 1.85, "r")], [[f["name"], ratio(f["value"]), f"{f['low']:.2f} to {f['high']:.2f}"] for f in factors])
        deck.text(slide, x, TOP + 3.1, 4.3, 1.6, [[("A market exposure of 1 moves as much as the market. Above zero on Size, Value or Momentum means the holdings act like small, cheap or recently rising companies. A range that includes zero says nothing.", 13, DIM, False)]])
    deck.caption(slide, "Stocks that didn't trade yet are estimated from their beta. Factors from Kenneth French, Dartmouth College.")


def attribution(deck, report):
    found = report.get("why")
    table = content.effect_table(report)
    if not table.rows:
        return
    ahead = found["yours"] - found["index"]
    big = max((row for row in table.rows if row[1] * ahead > 0), key=lambda row: abs(row[1]), default=table.rows[0])
    slide = deck.slide(f"{big[0]} did the most to put the account {'ahead of' if ahead >= 0 else 'behind'} the {found['name']}", f"The account made {found['yours']:+.1%} and the index {found['index']:+.1%}. The parts add up to the difference of {content.points(ahead)}")
    deck.title_of(slide, EDGE, TOP, 5.6, "What made the difference")
    deck.chart(slide, EDGE, TOP + 0.3, 5.6, BOTTOM - TOP - 0.3, "column", [r[0] for r in table.rows], [("Difference", [r[1] for r in table.rows], None)], "+0.0%;-0.0%;0.0%", "Effects that made the return differ from the index", signs=True)
    deck.title_of(slide, 6.55, TOP, 6.2, "By sector")
    rows = [[s["name"], share(s["weight"]), share(s["index_weight"]), change(s["return"]), change(s["index_return"]), change((s["from_sector"] or 0) + s["from_picks"])] for s in found["sectors"][:11]]
    deck.table(slide, 6.55, TOP + 0.35, [("Sector", 2.083, "l"), ("You had", 0.75, "r"), ("Index had", 0.85, "r"), ("Your return", 0.85, "r"), ("Index return", 0.85, "r"), ("Added", 0.8, "r")], rows, height=BOTTOM - TOP - 0.35)
    deck.caption(slide, f"Brinson-Fachler attribution, {said(found['from'])} to {said(found['to'])}. Finished days only, so it can end a day before the other slides.")


def profits(deck, report):
    stocks, months = report.get("profit").get("stocks", []), content.month_table(report)
    if all(abs(s["profit"]) < 0.005 for s in stocks):
        return
    shown = stocks if len(stocks) <= 14 else [*stocks[:7], *stocks[-7:]]
    best, worst = stocks[0], stocks[-1]
    title = f"{best['symbol']} made the most and {worst['symbol']} lost the most" if best["profit"] > 0 > worst["profit"] else f"{best['symbol']} made the most" if best["profit"] > 0 else f"{worst['symbol']} lost the most"
    slide = deck.slide(title, "Profit by stock, with dividends and what was sold" + (". The 7 best and 7 worst" if len(stocks) > 14 else ""))
    side = len(months.rows) > 0
    width = 7.6 if side else INNER
    deck.title_of(slide, EDGE, TOP, width, f"Profit in {content.currencies.NAMES[report.currency]}s")
    deck.chart(slide, EDGE, TOP + 0.3, width, BOTTOM - TOP - 0.3, "bar", [s["symbol"] for s in shown], [("Profit", [s["profit"] for s in shown], None)], "#,##0", "Profit by stock", signs=True)
    if side:
        columns = months.columns[1:5]
        deck.title_of(slide, 8.6, TOP, 4.1, "Return by month")
        deck.table(slide, 8.6, TOP + 0.35, [("Month", 1.13, "l"), *((label.replace("Your account", "You"), 3 / len(columns), "r") for label, _ in columns)], [[row[0], *(change(v) for v in row[1:5])] for row in months.rows[:12]], height=BOTTOM - TOP - 0.35)


def theses(deck, report):
    table = content.thesis_table(report)
    rows, seen = [], set()
    for symbol, bought, reason, note, profit, result in table.rows:
        if symbol not in seen:    # the newest one of each stock. The Excel report has all of them
            seen.add(symbol)
            rows.append([symbol, said(bought.isoformat()), reason, short(note, 260), change(result)])
    without = content.without_thesis(report)
    title = "Why each stock is in the account"
    while rows:
        slide = deck.slide(title, "From the trading journal, with how that buy did")
        left = deck.table(slide, EDGE, TOP, [("Stock", 1.1, "l"), ("Bought", 1.35, "l"), ("Reason", 2.2, "l"), ("Thesis", 6.283, "l"), ("Return", 1.2, "r")], rows, size=14, height=BOTTOM - TOP, least=0.5)
        if without:
            deck.caption(slide, f"No note yet for {and_list(without) if len(without) < 12 else f'{len(without)} holdings'}. Add one in the trading journal.")
        rows, title = left if len(left) < len(rows) else [], "Why each stock is in the account, continued"


def valuations(deck, report):
    found = content.valuation_table(report).rows
    if not found:
        return
    dcf = [row for row in found if row[3] is not None]
    above = sum(row[3] > row[2] for row in dcf)
    slide = deck.slide(f"The DCF puts {above} of {len(dcf)} stocks above today's price" if dcf else "What the stocks could be worth", "Value per share by method, in US dollars. Green is above today's price, red is below")

    def value(v, price):
        return "–" if v is None else (f"{v:,.0f}", UP if v > price else DOWN)

    def span(low, high, price):
        return "–" if low is None or high is None else (f"{low:,.0f} to {high:,.0f}", UP if low > price else DOWN if high < price else INK)

    rows = [[r[0], f"{r[2]:,.2f}", value(r[3], r[2]), span(r[4], r[5], r[2]), value(r[6], r[2]), value(r[7], r[2]), value(r[8], r[2]), span(r[9], r[10], r[2]), share(r[11]), share(r[12])] for r in found]
    deck.table(slide, EDGE, TOP, [("Stock", 1.05, "l"), ("Price", 1.05, "r"), ("DCF", 0.95, "r"), ("DCF, bear to bull", 1.6, "r"), ("Dividends", 1.15, "r"), ("Residual income", 1.15, "r"), ("Similar companies", 1.25, "r"), ("Analyst targets", 1.6, "r"),
                                 ("Growth the price assumes", 1.283, "r"), ("Past sales growth", 1.05, "r")], rows, size=13, least=0.34)
    alone = [s for s, v in report.valued.items() if isinstance(v, str)]
    deck.caption(slide, "The methods often disagree, so read them as a range. A dash means that a method doesn't suit the company." + (f" Not valued: {and_list(alone)}." if 0 < len(alone) < 10 else ""))


def market(deck, report):
    said_now, sectors = content.commentary(report), content.market_sector_table(report).rows
    sectors = [s for s in sectors if s[4] is not None]
    if not said_now:
        return
    real = [s for s in sectors if s[0] != content.WHOLE]
    slide = deck.slide(f"{sum(s[4] > 0 for s in real)} of {len(real)} US sectors rose over the past month" if sectors else "The market in short", "Market commentary, made from the latest figures")
    width = 5.9 if sectors else INNER
    deck.points(slide, EDGE, TOP, width, BOTTOM - TOP, said_now)
    if sectors:
        deck.title_of(slide, 6.9, TOP, 5.8, "US sectors, past month")
        deck.chart(slide, 6.9, TOP + 0.3, 5.833, BOTTOM - TOP - 0.3, "bar", [s[0] for s in sectors], [("Month", [s[4] for s in sectors], None)], "+0.0%;-0.0%;0.0%", "Return of US sectors over the past month", signs=True)
    deck.caption(slide, "Sources: Yahoo Finance" + (", " + ("Bank of Canada and Statistics Canada" if report.currency == "CAD" else "Federal Reserve and Bureau of Labor Statistics through FRED") if report.get("economy") else "") + ".")


def headlines(deck, report):
    news, prices = report.get("news").get("articles", []), content.price_table(report).rows
    if not news:
        return
    slide = deck.slide("Recent headlines", "About your stocks and the market. Click one to open it")
    width = 7.7 if prices else INNER
    deck.table(slide, EDGE, TOP, [("Headline", width - 2.7, "l"), ("About", 1.2, "l"), ("Source", 1.5, "l")], [[(short(a["title"], 100), COLORS[0], a["url"]), short(", ".join(a["about"]), 16), short(a["source"], 26)] for a in news], height=BOTTOM - TOP, least=0.4)
    if prices:
        color = lambda text: UP if text.startswith("+") else DOWN
        deck.table(slide, EDGE + width + 0.4, TOP, [("Market", 1.25, "l"), ("Latest", 1.35, "r"), ("On the day", 1.433, "r")], [[name, latest, (moved, color(moved))] for name, latest, moved, _ in prices], least=0.4)
    deck.caption(slide, "Headlines link to their publisher. A rising yield is shown in green too, which isn't good news for bonds.")


def method(deck, report):
    table, left = content.method_table(report), content.missing_table(report).rows
    rows = [[row[0], row[1], row[2], short(row[3], 60), said(row[4].isoformat()) if row[4] else "–"] for row in table.rows]
    title = "How the numbers were made"
    while rows:
        slide = deck.slide(title, "The Excel report has the inputs of the risk figures and more detail")
        rest = deck.table(slide, EDGE, TOP, [("Figure", 2.3, "l"), ("How it is worked out", 5.133, "l"), ("Kind", 1.2, "l"), ("Source", 2.2, "l"), ("Data up to", 1.3, "l")], rows, height=BOTTOM - TOP)
        rows, title = rest if len(rest) < len(rows) else [], "How the numbers were made, continued"
    if left:
        slide = deck.slide("What is left out", "These parts couldn't be loaded or measured when the report was made")
        deck.table(slide, EDGE, TOP, [("What", 3.6, "l"), ("Why", 8.533, "l")], [[what, short(why, 200)] for what, why in left], size=13, height=BOTTOM - TOP)
