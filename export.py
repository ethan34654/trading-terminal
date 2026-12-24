"""Reports and export: a report about the open portfolio as an Excel workbook or as slides, your saved lists as a workbook, and one
list at a time as CSV.

report.py collects what a report says. The Excel report has every list of the portfolio behind it. Amounts are in the portfolio's
currency unless a column names another. Times are UTC. The files are made here and nothing is sent anywhere.
"""
import csv
import io
import json
import re
from contextlib import closing
from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

import currencies
import portfolios
from positions import SHARES, strike_text
from report import collect
from report_excel import write_book, write_report
from report_slides import write_slides
from shared import add_script
from transactions import KINDS, load_log, query

EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SLIDES = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
ENDINGS = {EXCEL: "xlsx", SLIDES: "pptx"}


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
                ("Unrealized profit", "gain"), ("Unrealized profit %", "change"), ("Part of account", "bar"), ("Trades in", "text"), ("Latest price there", "price")], rows

    def trades(self):
        noted = {n["trade_id"]: n for n in self.rows("journal", "SELECT trade_id, reason, note FROM journal")}
        rows = [[t["id"], utc(t["ts"]), t["symbol"], t["side"], t["qty"], t["price"], t["qty"] * t["price"], t["currency"], t["local_price"],
                 noted.get(t["id"], {}).get("reason", ""), noted.get(t["id"], {}).get("note", "")]
                for t in self.rows("trades", "SELECT id, ts, symbol, side, qty, price, currency, local_price FROM trades ORDER BY id DESC")]
        return [("Trade", "number"), ("Time (UTC)", "time"), ("Stock", "text"), ("Side", "text"), ("Shares", "number"), ("Price", "price"), ("Amount", "money"), ("Trades in", "text"), ("Price there", "price"),
                ("Reason", "text"), ("Note", "long")], rows

    def positions(self):
        now = self.portfolio()
        rows = [[s["symbol"], "Short", -s["qty"], s["avg"], s["price"], s["value"], s["pnl"], None, None] for s in now["shorts"]]
        rows += [[o["symbol"], f"{strike_text(o['strike'])} {o['kind']}", o["contracts"], o["avg"], o["price"], o["value"], o["pnl"], o["strike"], day(o["expiry"])] for o in now["options"]]
        return [("Stock", "text"), ("Position", "text"), ("Shares or contracts", "number"), ("Average price per share", "price"), ("Latest price per share", "price"), ("Value", "money"),
                ("Unrealized profit", "gain"), ("Strike, US dollars", "price"), ("Expires", "date")], rows

    def shorts_and_options(self):
        rows = [[utc(t["ts"]), "short", t["symbol"], "", t["side"], t["qty"], t["price"], t["qty"] * t["price"], None, None, t["note"]]
                for t in self.rows("short_trades", "SELECT * FROM short_trades ORDER BY id DESC")]
        rows += [[utc(t["ts"]), "option", t["symbol"], t["kind"], t["side"], t["qty"], t["price"], t["qty"] * SHARES * t["price"], t["strike"], day(t["expiry"]), t["note"]]
                 for t in self.rows("option_trades", "SELECT * FROM option_trades ORDER BY id DESC")]
        rows.sort(key=lambda r: r[0], reverse=True)
        return [("Time (UTC)", "time"), ("Type", "text"), ("Stock", "text"), ("Option", "text"), ("Side", "text"), ("Shares or contracts", "number"), ("Price per share", "price"), ("Amount", "money"),
                ("Strike, US dollars", "price"), ("Expires", "date"), ("Note", "long")], rows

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
        rows = [[utc(c["ts"]), "Added" if c["amount"] > 0 else "Withdrawn", c["amount"]] for c in self.rows("cash_changes", "SELECT ts, amount FROM cash_changes ORDER BY id DESC")]
        return [("Time (UTC)", "time"), ("What", "text"), ("Amount", "money")], rows

    def transactions(self):
        rows = [[utc(e["time"]), KINDS[e["kind"]], e["symbol"], e["text"], e["qty"], e["price"], e["amount"], e["balance"], e["ref"], e["note"]] for e in self.log()["entries"]]
        return [("Time (UTC)", "time"), ("Kind", "text"), ("Stock", "text"), ("What happened", "long"), ("Shares", "number"), ("Price", "price"), ("Change in cash", "money"),
                ("Cash after", "money"), ("Reference", "text"), ("Note", "long")], rows

    def watchlist(self):
        rows = [[w["symbol"]] for w in self.rows("watchlist", "SELECT symbol FROM watchlist ORDER BY id")]
        return [("Stock", "text")], rows

    def articles(self):
        rows = [[b["title"], ", ".join(json.loads(b["about"])), b["kind"], b["source"], b["time"][:10], b["note"], b["url"], utc(b["saved"])]
                for b in self.rows("bookmarks", "SELECT * FROM bookmarks ORDER BY saved DESC")]
        return [("Title", "long"), ("About", "text"), ("Kind", "text"), ("Source", "text"), ("Date", "text"), ("Your note", "long"), ("Link", "long"), ("Saved (UTC)", "time")], rows


# name in the address -> what it is called. The two groups are the two workbooks
PORTFOLIO = {"holdings": "Holdings", "transactions": "Transaction log", "trades": "Trades", "positions": "Shorts and options", "shorts_and_options": "Short and option trades", "orders": "Orders", "dividends": "Dividends", "cash": "Cash changes"}
SAVED = {"watchlist": "Watchlist", "articles": "Saved articles"}
BOOKS = {"portfolio": PORTFOLIO, "saved": SAVED}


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


def export_router(connect, load, account, portfolio, ask):
    """ask: report.finder's. The others are from app.py, passed in because app.py imports this file."""
    router = APIRouter()

    def lists(con):
        return Lists(con, portfolio, lambda: load_log(connect, load, account))

    def send(content, name, kind):
        if name in {*PORTFOLIO, "portfolio", "report"} and portfolios.current().id != portfolios.FIRST.id:    # so that files of two portfolios can be told apart
            name = "-".join([re.sub(r"[^a-z0-9]+", "-", portfolios.current().name.lower()).strip("-") or f"portfolio-{portfolios.current().id}", name])
        stamp = datetime.now().strftime("%Y-%m-%d")
        return Response(content, media_type=kind, headers={"Content-Disposition": f'attachment; filename="trading-terminal-{name}-{stamp}.{ENDINGS.get(kind, "csv")}"', "Cache-Control": "no-store"})

    add_script(router, "export.js")

    @router.get("/api/export")
    def choices():
        return BOOKS

    @router.get("/api/export/{book}.xlsx")
    def workbook(book: Literal["portfolio", "saved"]):
        about = [("Exported", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")), ("Times", "UTC, unless a column only has a date")]
        sheets = {}
        with closing(connect()) as con:
            source = lists(con)
            for name, title in BOOKS[book].items():
                try:
                    sheets[title] = getattr(source, name)()
                except HTTPException as e:
                    sheets[title] = f"Not included: {e.detail}"
        if book == "saved":
            return send(write_book([("Trading Terminal", "Your watchlist and saved articles"), *about], sheets), book, EXCEL)
        about = [("Portfolio", portfolios.current().name), ("Currency", currencies.NAMES[portfolios.current().currency]), ("Account", "A practice account with virtual money"),
                 *about, ("Prices", "Yahoo Finance. The latest price can be delayed by 15 minutes or more, or be the last close")]
        try:
            found = collect(ask)
        except HTTPException as e:    # the lists are still worth having
            found = None
            about.append(("Report", f"Not included: {e.detail}"))
        return send(write_report(found, about, sheets), book, EXCEL)

    @router.get("/api/export/report.pptx")
    def slides():
        return send(write_slides(collect(ask)), "report", SLIDES)

    @router.get("/api/export/{name}.csv")
    def one_list(name: str):
        if name not in PORTFOLIO | SAVED:
            raise HTTPException(404, "There is no such list")
        with closing(connect()) as con:
            return send(write_csv(*getattr(lists(con), name)()), name, "text/csv; charset=utf-8")

    return router
