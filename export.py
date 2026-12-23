"""Export: your portfolio and research as Excel workbooks, or one list at a time as CSV.

Everything comes from trades.db and the latest prices. The portfolio lists are about the open portfolio, with amounts in its
currency unless a column names another. Times are UTC. Nothing leaves the computer.
"""
import csv
import io
import json
import re
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

import currencies
import portfolios
from transactions import KINDS, load_log, query

CELL = 32_000               # Excel holds 32,767 characters in a cell
EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FORMATS = {"money": "#,##0.00", "price": "#,##0.00##", "percent": "0.00%", "date": "yyyy-mm-dd", "time": "yyyy-mm-dd hh:mm:ss", "text": "@"}
WIDTHS = {"money": 15, "price": 13, "percent": 11, "date": 12, "time": 20, "number": 11, "text": 18, "long": 60}


# ------------------------------------------------------------------ the lists
# Each is a list of (heading, kind of value) and the rows. Times are given in seconds or as saved by SQLite
def utc(value):
    if value in (None, ""):
        return None
    if isinstance(value, str):
        return datetime.fromisoformat(value).replace(tzinfo=None, microsecond=0)
    return datetime.fromtimestamp(value, timezone.utc).replace(tzinfo=None, microsecond=0)


def day(value):
    return date.fromisoformat(value[:10]) if value else None


class Lists:
    def __init__(self, con, portfolio, log):
        self.con, self.portfolio, self.log = con, portfolio, log

    def rows(self, table, sql):
        return query(self.con, table, sql)

    def holdings(self):
        now = self.portfolio()
        total = now["total"] or 1
        rows = [[h["symbol"], h["qty"], h["avg"], h["price"], h["qty"] * h["avg"], h["value"], h["pnl"], h["price"] / h["avg"] - 1 if h["avg"] else None, h["value"] / total, h["currency"], h["local_price"]]
                for h in now["holdings"]]
        rows.append(["Cash", None, None, None, None, now["cash"], None, None, now["cash"] / total, now["currency"], None])
        return [("Stock", "text"), ("Shares", "number"), ("Average cost", "price"), ("Latest price", "price"), ("Total cost", "money"), ("Value", "money"),
                ("Unrealized profit", "money"), ("Unrealized profit %", "percent"), ("Part of account", "percent"), ("Trades in", "text"), ("Latest price there", "price")], rows

    def trades(self):
        noted = {n["trade_id"]: n for n in self.rows("journal", "SELECT trade_id, reason, note FROM journal")}
        rows = [[t["id"], utc(t["ts"]), t["symbol"], t["side"], t["qty"], t["price"], t["qty"] * t["price"], t["currency"], t["local_price"],
                 noted.get(t["id"], {}).get("reason", ""), noted.get(t["id"], {}).get("note", "")]
                for t in self.rows("trades", "SELECT id, ts, symbol, side, qty, price, currency, local_price FROM trades ORDER BY id DESC")]
        return [("Trade", "number"), ("Time (UTC)", "time"), ("Stock", "text"), ("Side", "text"), ("Shares", "number"), ("Price", "price"), ("Amount", "money"), ("Trades in", "text"), ("Price there", "price"),
                ("Reason", "text"), ("Note", "long")], rows

    def orders(self):
        rows = [[o["id"], utc(o["placed"]), o["symbol"], o["side"], o["kind"], o["qty"], o["price"], o["limit_price"], o["status"], utc(o["closed"]), o["fill"], o["currency"], o["note"]]
                for o in self.rows("orders", "SELECT * FROM orders ORDER BY id DESC")]
        return [("Order", "number"), ("Placed (UTC)", "time"), ("Stock", "text"), ("Side", "text"), ("Type", "text"), ("Shares", "number"), ("Price", "price"),
                ("Limit price", "price"), ("Status", "text"), ("Filled or cancelled (UTC)", "time"), ("Filled at", "price"), ("Prices are in", "text"), ("Note", "long")], rows

    def dividends(self):
        rows = [[day(d["date"]), d["symbol"], d["shares"], d["per_share"], d["amount"]]
                for d in self.rows("dividends", "SELECT * FROM dividends ORDER BY date DESC, symbol")]
        return [("Ex-dividend date", "date"), ("Stock", "text"), ("Shares", "number"), ("Per share", "price"), ("Amount", "money")], rows

    def cash(self):
        rows = [[utc(c["ts"]), "Added" if c["amount"] > 0 else "Removed", c["amount"]] for c in self.rows("cash_changes", "SELECT ts, amount FROM cash_changes ORDER BY id DESC")]
        return [("Time (UTC)", "time"), ("What", "text"), ("Amount", "money")], rows

    def transactions(self):
        rows = [[utc(e["time"]), KINDS[e["kind"]], e["symbol"], e["text"], e["qty"], e["price"], e["amount"], e["balance"], e["ref"], e["note"]] for e in self.log()["entries"]]
        return [("Time (UTC)", "time"), ("Kind", "text"), ("Stock", "text"), ("What happened", "long"), ("Shares", "number"), ("Price", "price"), ("Change in cash", "money"),
                ("Cash after", "money"), ("Reference", "text"), ("Note", "long")], rows

    def companies(self):
        folders = {}
        for f in self.rows("research_in_folders", "SELECT symbol, name FROM research_in_folders JOIN research_folders ON id = folder ORDER BY name"):
            folders.setdefault(f["symbol"], []).append(f["name"])
        watched = [w["symbol"] for w in self.rows("watchlist", "SELECT symbol FROM watchlist ORDER BY id")]
        saved = self.rows("research_companies", "SELECT * FROM research_companies ORDER BY symbol")
        rows = [[c["symbol"], c["name"], c["category"], ", ".join(folders.get(c["symbol"], [])), "yes" if c["symbol"] in watched else "no", c["thesis"], utc(c["updated"])] for c in saved]
        rows += [[s, "", "", "", "yes", "", None] for s in watched if s not in {c["symbol"] for c in saved}]
        return [("Stock", "text"), ("Company", "text"), ("Category", "text"), ("Folders", "text"), ("On watchlist", "text"), ("Thesis", "long"), ("Changed (UTC)", "time")], rows

    def arguments(self):
        rows = [[a["symbol"], "For" if a["side"] == "for" else "Against", a["text"], a["state"], utc(a["created"])]
                for a in self.rows("research_arguments", "SELECT * FROM research_arguments ORDER BY symbol, created")]
        return [("Stock", "text"), ("Side", "text"), ("Argument", "long"), ("How it turned out", "text"), ("Written (UTC)", "time")], rows

    def targets(self):
        rows = [[t["symbol"], t["target"], day(t["due"]), t["price"], utc(t["created"]), t["note"]] for t in self.rows("research_targets", "SELECT * FROM research_targets ORDER BY symbol, created")]
        return [("Stock", "text"), ("Target", "price"), ("By", "date"), ("Price when you set it", "price"), ("Set (UTC)", "time"), ("Note", "long")], rows

    def valuations(self):
        rows = [[v["symbol"], v["method"], v["value"], v["result"], v["price"], "; ".join(f"{a}: {b}" for a, b in json.loads(v["assumptions"])), v["note"], utc(v["created"])]
                for v in self.rows("research_valuations", "SELECT * FROM research_valuations ORDER BY symbol, created")]
        return [("Stock", "text"), ("Method", "text"), ("Value per share", "price"), ("Result", "text"), ("Price that day", "price"), ("Assumptions", "long"), ("Note", "long"), ("Saved (UTC)", "time")], rows

    def memos(self):
        rows = [[m["symbol"], m["title"], m["body"], utc(m["created"]), utc(m["updated"])] for m in self.rows("research_memos", "SELECT * FROM research_memos ORDER BY symbol, created")]
        return [("Stock", "text"), ("Title", "text"), ("Memo", "long"), ("Written (UTC)", "time"), ("Changed (UTC)", "time")], rows

    def decisions(self):
        rows = [[d["symbol"], d["decision"], d["text"], d["price"], utc(d["created"])] for d in self.rows("research_decisions", "SELECT * FROM research_decisions ORDER BY created DESC")]
        return [("Stock", "text"), ("Decision", "text"), ("Why", "long"), ("Price that day", "price"), ("Written (UTC)", "time")], rows

    def articles(self):
        rows = [[b["title"], ", ".join(json.loads(b["about"])), b["kind"], b["source"], b["time"][:10], b["note"], b["url"], utc(b["saved"])]
                for b in self.rows("bookmarks", "SELECT * FROM bookmarks ORDER BY saved DESC")]
        return [("Title", "long"), ("About", "text"), ("Kind", "text"), ("Source", "text"), ("Date", "text"), ("Your note", "long"), ("Link", "long"), ("Saved (UTC)", "time")], rows


# name in the address -> what it is called. The two groups are the two workbooks
PORTFOLIO = {"holdings": "Holdings", "transactions": "Transaction log", "trades": "Trades", "orders": "Orders", "dividends": "Dividends", "cash": "Cash changes"}
RESEARCH = {"companies": "Companies", "arguments": "Arguments", "targets": "Price targets", "valuations": "Valuations", "memos": "Memos", "decisions": "Decisions", "articles": "Saved articles"}
BOOKS = {"portfolio": PORTFOLIO, "research": RESEARCH}


# ------------------------------------------------------------------ files
def csv_cell(value):
    if isinstance(value, datetime):
        return value.isoformat(" ")
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, str) and re.match(r"[=+\-@\t\r]", value):
        return "'" + value    # a spreadsheet would run such a text as a formula
    return value


def write_csv(columns, rows):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([name for name, _ in columns])
    writer.writerows([csv_cell(v) for v in row] for row in rows)
    return out.getvalue().encode("utf-8-sig")    # without the mark at the start, Excel misreads accents


def in_parts(columns, rows):
    """Splits a text that is too long for one cell over more rows, with the other cells repeated."""
    for row in rows:
        long = max((len(v) for v in row if isinstance(v, str)), default=0)
        for at in range(0, max(long, 1), CELL):
            yield [v[at:at + CELL] if isinstance(v, str) and len(v) > CELL else v for v in row]


def write_book(about, sheets):
    """about: lines for the first sheet. sheets: {name: (columns, rows) or the reason why it is missing}."""
    try:
        import xlsxwriter
    except ImportError:
        raise HTTPException(501, "Excel files need the package XlsxWriter. Close the app and start it with start.bat to install it, or export as CSV")
    out = io.BytesIO()
    book = xlsxwriter.Workbook(out, {"in_memory": True})
    formats = {kind: book.add_format({"num_format": f, "valign": "top"}) for kind, f in FORMATS.items()}
    formats["number"] = book.add_format({"valign": "top"})
    formats["long"] = book.add_format({"text_wrap": True, "valign": "top"})
    head, title = book.add_format({"bold": True, "bottom": 1}), book.add_format({"bold": True, "font_size": 14})
    first = book.add_worksheet("About")
    first.set_column(0, 0, 28)
    first.set_column(1, 1, 90)
    for i, (name, value) in enumerate(about):
        first.write_string(i, 0, name, title if i == 0 else head)
        first.write(i, 1, value, formats["money"]) if isinstance(value, float) else first.write_string(i, 1, str(value))
    for name, found in sheets.items():
        sheet = book.add_worksheet(name)
        if isinstance(found, str):
            sheet.write_string(0, 0, found)
            continue
        columns, rows = found
        for c, (label, kind) in enumerate(columns):
            sheet.write_string(0, c, label, head)
            sheet.set_column(c, c, max(WIDTHS[kind], len(label) + 3))
        count = 0
        for count, row in enumerate(in_parts(columns, rows), 1):
            for c, (value, (_, kind)) in enumerate(zip(row, columns)):
                if value in (None, ""):
                    continue
                if isinstance(value, datetime | date):
                    sheet.write_datetime(count, c, value, formats[kind])
                elif isinstance(value, str):
                    sheet.write_string(count, c, value, formats["long" if kind == "long" else "text"])    # never as a formula or a link
                else:
                    sheet.write_number(count, c, value, formats[kind])
        sheet.freeze_panes(1, 0)
        sheet.autofilter(0, 0, max(count, 1), len(columns) - 1)
    book.close()
    return out.getvalue()


def export_router(connect, load, account, portfolio):
    router = APIRouter()

    def lists(con):
        return Lists(con, portfolio, lambda: load_log(connect, load, account))

    def send(content, name, kind):
        if name in PORTFOLIO | BOOKS and name != "research" and portfolios.current().id != portfolios.FIRST.id:    # so that files of two portfolios can be told apart
            name = "-".join([re.sub(r"[^a-z0-9]+", "-", portfolios.current().name.lower()).strip("-") or f"portfolio-{portfolios.current().id}", name])
        stamp = datetime.now().strftime("%Y-%m-%d")
        return Response(content, media_type=kind, headers={"Content-Disposition": f'attachment; filename="trading-terminal-{name}-{stamp}.{"xlsx" if kind == EXCEL else "csv"}"', "Cache-Control": "no-store"})

    @router.get("/export.js")
    def script():
        return FileResponse(Path(__file__).parent / "export.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/export")
    def choices():
        return BOOKS

    @router.get("/api/export/{book}.xlsx")
    def workbook(book: Literal["portfolio", "research"]):
        about = [("Trading Terminal", f"Your {book}, from a practice account with virtual money"),
                 ("Exported", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")), ("Times", "UTC, unless a column only has a date")]
        sheets = {}
        with closing(connect()) as con:
            source = lists(con)
            for name, title in BOOKS[book].items():
                try:
                    sheets[title] = getattr(source, name)()
                except HTTPException as e:
                    sheets[title] = f"Not included: {e.detail}"
        if book == "portfolio":
            about += [("Prices", "Yahoo Finance. The latest price can be delayed by 15 minutes or more, or be the last close"), ("Portfolio", portfolios.current().name), ("Currency", currencies.NAMES[portfolios.current().currency])]
            try:
                now = portfolio()
                about += [("Account total", float(now["total"])), ("Cash", float(now["cash"])), ("Total return", float(now["return"])), ("Realized profit", float(now["realized"]))]
            except HTTPException as e:
                about.append(("Account total", f"Not included: {e.detail}"))
        else:
            about.append(("Amounts per share", "In the shares of the day you saved them. A stock split since then isn't counted here"))
        return send(write_book(about, sheets), book, EXCEL)

    @router.get("/api/export/{name}.csv")
    def one_list(name: str):
        if name not in PORTFOLIO | RESEARCH:
            raise HTTPException(404, "There is no such list")
        with closing(connect()) as con:
            return send(write_csv(*getattr(lists(con), name)()), name, "text/csv; charset=utf-8")

    return router
