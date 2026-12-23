"""Research workspace: what you write and save about each company over weeks or months.

Folders, categories, theses, price targets, valuations, memos, templates and decisions are kept in their own tables in
trades.db, on this computer. Nothing here changes a trade. The reasons behind trades stay in the journal, and the
decision log only reads them.
"""
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from time import time
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

import currencies
import stock
from events import all_events
from performance import MARKET_TIME
from splits import in_todays_shares

ROOT = Path(__file__).parent
CATEGORIES = ("Growth", "Value", "Dividend", "Speculative")
# Decisions that aren't trades. The journal asks for the reason of every buy and sell.
DECISIONS = ("Plan to buy", "Plan to sell", "Keep holding", "Wait", "Decided against it", "Other")
LOG_LENGTH = 200         # newest decisions and trades in the log of all companies
PRICE_DAYS = 10          # enough to have the previous close after a long weekend

TABLES = """
CREATE TABLE IF NOT EXISTS research_companies (symbol TEXT PRIMARY KEY, name TEXT, category TEXT DEFAULT '', thesis TEXT DEFAULT '', updated REAL);
CREATE TABLE IF NOT EXISTS research_folders (id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS research_in_folders (folder INTEGER, symbol TEXT, PRIMARY KEY (folder, symbol));
CREATE TABLE IF NOT EXISTS research_arguments (id INTEGER PRIMARY KEY, symbol TEXT, side TEXT, text TEXT, state TEXT DEFAULT 'open', created REAL);
CREATE TABLE IF NOT EXISTS research_targets (id INTEGER PRIMARY KEY, symbol TEXT, target REAL, due TEXT, note TEXT, price REAL, created REAL);
CREATE TABLE IF NOT EXISTS research_valuations (id INTEGER PRIMARY KEY, symbol TEXT, method TEXT, value REAL, result TEXT, assumptions TEXT, note TEXT, price REAL, created REAL);
CREATE TABLE IF NOT EXISTS research_memos (id INTEGER PRIMARY KEY, symbol TEXT, title TEXT, body TEXT, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS research_decisions (id INTEGER PRIMARY KEY, symbol TEXT, decision TEXT, text TEXT, price REAL, created REAL);
CREATE TABLE IF NOT EXISTS research_templates (id INTEGER PRIMARY KEY, name TEXT, body TEXT)
"""
ITEMS = ("arguments", "targets", "valuations", "memos", "decisions")    # tables that belong to one company

# The words in braces are filled in when a memo starts. These are only added once, so you can change or remove them.
TEMPLATES = {
    "Company analysis": """{company} ({ticker})
{date}, price {price}

WHAT IT DOES
How does it make money, and who are its customers?

STRENGTHS
What stops others from taking its business?

FINANCES
Sales growth, profit margin, debt and free cash flow.

VALUATION
What is it worth, and which assumptions matter most?

RISKS
What could go wrong?

CONCLUSION
What would make me buy, and what would make me sell?
""",
    "Earnings review": """{company} ({ticker}), earnings review
{date}, price {price}

RESULTS
Sales and profit against last year and against what analysts expected.

WHAT CHANGED
What did management say about the coming year?

MY THESIS
Which arguments got stronger, and which got weaker?

NEXT STEP
""",
    "Quick check": """{company} ({ticker})
{date}, price {price}

Why it caught my eye:

Best argument for it:

Best argument against it:

What I need to find out next:
""",
}


# ------------------------------------------------------------------ what the page sends
class Company(BaseModel):
    """Only the parts that are sent are changed."""
    category: Literal["", *CATEGORIES] | None = None
    thesis: str | None = Field(None, max_length=5000)
    folders: list[int] | None = Field(None, max_length=200)


class Named(BaseModel):
    name: str = Field(max_length=80)

    @field_validator("name")
    @classmethod
    def tidy(cls, name):
        name = " ".join(name.split())
        if not name:
            raise ValueError("Empty name")
        return name


class Template(Named):
    body: str = Field(max_length=20000)


class Argument(BaseModel):
    side: Literal["for", "against"]
    text: str = Field(min_length=1, max_length=1000)


class State(BaseModel):
    state: Literal["open", "held up", "proved wrong"]


class Target(BaseModel):
    target: float = Field(gt=0, le=10_000_000)
    due: date | None = None
    note: str = Field("", max_length=500)


class Valuation(BaseModel):
    method: str = Field(min_length=1, max_length=60)
    value: float | None = Field(None, allow_inf_nan=False)     # per share
    result: str = Field("", max_length=200)                    # for a method that doesn't end in a value per share
    assumptions: list[tuple[str, str]] = Field(max_length=40)  # (name, value) as shown. Never amounts per share, which a split would change
    note: str = Field("", max_length=500)
    price: float = Field(gt=0, allow_inf_nan=False)            # that the value was compared with

    @field_validator("assumptions")
    @classmethod
    def short(cls, pairs):
        if any(len(name) > 100 or len(value) > 300 for name, value in pairs):
            raise ValueError("Too long")
        return pairs


class NewMemo(BaseModel):
    title: str = Field(max_length=200)
    body: str = Field("", max_length=200_000)


class Memo(NewMemo):
    seen: float    # when the copy on the page was saved


class Decision(BaseModel):
    decision: Literal[DECISIONS]
    text: str = Field(min_length=1, max_length=2000)
    price: float | None = Field(None, gt=0, allow_inf_nan=False)


# ------------------------------------------------------------------ prices since something was saved
def market_day(when):
    return datetime.fromtimestamp(when, MARKET_TIME).strftime("%Y-%m-%d")


def split_factor(symbol, saved, closes, splits):
    """How many of today's shares one share from back then has become."""
    trade = (market_day(saved["created"]), symbol, "buy", 1, saved["price"])
    return saved["price"] / float(in_todays_shares([trade], {symbol: splits}, {symbol: closes})[0][0][4])


def judge_target(target, factor, rows, today):
    """A target in today's shares, and the first day the price got there. rows: (day, high, low, close), oldest first."""
    goal, start, price = target["target"] / factor, target["price"] / factor, rows[-1][3]
    up = goal >= start
    since = market_day(target["created"])
    # The high and low of the day it was set can be from before that moment, so only the latest price counts then
    reached = next((day for day, high, low, _ in rows if day > since and (high >= goal if up else low <= goal)), None)
    if reached is None and (price >= goal if up else price <= goal):
        reached = rows[-1][0]
    due = target["due"]
    return {"target": goal, "start": start, "up": up, "gap": goal / price - 1, "reached": reached,
            "late": bool(due and (reached or today) > due)}


# ------------------------------------------------------------------ routes
def workspace_router(connect_trades, clean, download, today=lambda: datetime.now(MARKET_TIME).strftime("%Y-%m-%d")):
    """connect_trades: the journal's, so that its table exists. clean and download: app.py's, which imports this file."""
    router = APIRouter()

    def connect():
        con = connect_trades()
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'research_templates'").fetchone():
            con.execute("BEGIN IMMEDIATE")    # the page's first requests come together, and only one may add the templates
            new = not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'research_templates'").fetchone()
            for table in TABLES.split(";"):
                con.execute(table)
            if new:
                con.executemany("INSERT INTO research_templates (name, body) VALUES (?, ?)", TEMPLATES.items())
            con.execute("COMMIT")
        return con

    def rows(con, query, *values):
        found = con.execute(query, values)
        names = [column[0] for column in found.description]
        return [dict(zip(names, row)) for row in found]

    def touch(con, symbol):
        """Notes that you worked on a company just now, and its name if this app has already looked it up."""
        info = (stock.cache.get(symbol) or (0, {}))[1]
        con.execute("INSERT INTO research_companies (symbol, name, updated) VALUES (?, ?, ?) "
                    "ON CONFLICT (symbol) DO UPDATE SET name = COALESCE(excluded.name, name), updated = excluded.updated",
                    (symbol, info.get("longName") or info.get("shortName"), time()))

    def log(con, symbol=None, limit=-1):
        """Your decisions and trades together, newest first, with the reason from the journal."""
        where, values = ("WHERE symbol = ?", [symbol]) if symbol else ("", [])
        decided = rows(con, f"SELECT id, symbol, decision, text, price, created FROM research_decisions {where} ORDER BY created DESC, id DESC LIMIT ?", *values, limit)
        traded = rows(con, "SELECT id, ts, symbol, side, qty, local_price AS price, currency, COALESCE(reason, '') AS reason, COALESCE(note, '') AS text "
                           f"FROM trades LEFT JOIN journal ON trade_id = id {where} ORDER BY id DESC LIMIT ?", *values, limit)
        for d in decided:
            d["currency"] = currencies.currency_of(d["symbol"])
        for t in traded:
            t["created"] = datetime.fromisoformat(t.pop("ts")).replace(tzinfo=timezone.utc).timestamp()
        both = sorted([*decided, *traded], key=lambda x: -x["created"])
        return both if limit < 0 else both[:limit]

    def everything(con, symbol):
        """All that is saved about one company."""
        about = rows(con, "SELECT name, category, thesis, updated FROM research_companies WHERE symbol = ?", symbol)
        found = {"symbol": symbol, "saved": bool(about), **(about[0] if about else {"name": None, "category": "", "thesis": "", "updated": None})}
        for table in ("arguments", "targets", "valuations", "memos"):
            found[table] = rows(con, f"SELECT * FROM research_{table} WHERE symbol = ? ORDER BY created DESC, id DESC", symbol)
        for v in found["valuations"]:
            v["assumptions"] = json.loads(v["assumptions"])
        return {**found, "folders": [f for (f,) in con.execute("SELECT folder FROM research_in_folders WHERE symbol = ?", (symbol,))],
                "log": log(con, symbol)}

    def add(symbol, table, **values):
        """Saves one thing about a company, and returns all that is saved about it."""
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            columns = {"symbol": symbol, **values, "created": time()}
            con.execute(f"INSERT INTO research_{table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", tuple(columns.values()))
            touch(con, symbol)
            con.execute("COMMIT")
            return everything(con, symbol)

    def prices(symbol, saved):
        """The latest price, and the saved targets and valuations in today's shares."""
        first = min([market_day(s["created"]) for s in (*saved["targets"], *saved["valuations"])], default=today())
        start = (date.fromisoformat(first) - timedelta(days=PRICE_DAYS)).isoformat()
        try:
            data, splits, _ = download(symbol, adjust=False, start=start)
        except HTTPException as e:
            return {"error": e.detail, "unknown": e.status_code in (400, 404)}
        days = [d.strftime("%Y-%m-%d") for d in data.index]
        closes = [(d, float(c)) for d, c in zip(days, data.Close)]
        candles = [(d, float(h), float(l), float(c)) for d, h, l, c in zip(days, data.High, data.Low, data.Close)]
        price, previous = closes[-1][1], closes[-2][1] if len(closes) > 1 else None
        found = {"price": price, "currency": currencies.currency_of(symbol), "day": days[-1], "percent": price / previous - 1 if previous else None, "targets": {}, "valuations": {}}
        for t in saved["targets"]:
            found["targets"][t["id"]] = judge_target(t, split_factor(symbol, t, closes, splits), candles, today())
        for v in saved["valuations"]:
            factor = split_factor(symbol, v, closes, splits)
            found["valuations"][v["id"]] = {"value": None if v["value"] is None else v["value"] / factor, "price": v["price"] / factor}
        return found

    def folders(con):
        return rows(con, "SELECT id, name FROM research_folders ORDER BY name COLLATE NOCASE")

    @router.get("/workspace.js")
    def script():
        return FileResponse(ROOT / "workspace.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/company.js")
    def company_script():
        return FileResponse(ROOT / "company.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    # -------------------------------------------------------------- all companies
    def listed(con):
        """Every company you saved something about or watch."""
        counts = ", ".join(f"(SELECT COUNT(*) FROM research_{t} x WHERE x.symbol = c.symbol) AS {t}" for t in ITEMS)
        found = {c["symbol"]: {**c, "watched": False, "folders": []} for c in rows(con, f"SELECT c.*, {counts} FROM research_companies c")}
        for (symbol,) in con.execute("SELECT symbol FROM watchlist ORDER BY id"):
            empty = {"symbol": symbol, "name": None, "category": "", "thesis": "", "updated": None, "folders": [], **dict.fromkeys(ITEMS, 0)}
            found.setdefault(symbol, empty)["watched"] = True
        for folder, symbol in con.execute("SELECT folder, symbol FROM research_in_folders"):
            if symbol in found:
                found[symbol]["folders"].append(folder)
        for symbol, c in found.items():
            info = (stock.cache.get(symbol) or (0, {}))[1]
            c["name"] = c["name"] or info.get("longName")
        return sorted(found.values(), key=lambda c: (-(c["updated"] or 0), c["symbol"]))

    @router.get("/api/workspace")
    def overview():
        """Needs no prices, so your research opens when Yahoo doesn't answer."""
        with closing(connect()) as con:
            return {"companies": listed(con), "folders": folders(con), "categories": CATEGORIES, "decisions": DECISIONS,
                    "templates": rows(con, "SELECT id, name, body FROM research_templates ORDER BY name COLLATE NOCASE"),
                    "log": log(con, limit=LOG_LENGTH)}

    @router.get("/api/workspace/prices")
    def all_prices():
        with closing(connect()) as con:
            saved = {c["symbol"]: everything(con, c["symbol"]) for c in listed(con)}
        with ThreadPoolExecutor(8) as pool:
            return dict(zip(saved, pool.map(lambda s: prices(s, saved[s]), saved)))

    # -------------------------------------------------------------- folders and templates
    def rename_or_add(query, *values):
        """Runs a query that names a folder, and returns the folders."""
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            if con.execute("SELECT 1 FROM research_folders WHERE name = ? COLLATE NOCASE AND id != ?", (values[0], values[1] if len(values) > 1 else 0)).fetchone():
                raise HTTPException(400, f"You already have a folder called {values[0]}")
            con.execute(query, values)
            con.execute("COMMIT")
            return folders(con)

    @router.post("/api/workspace/folders")
    def add_folder(folder: Named):
        return rename_or_add("INSERT INTO research_folders (name) VALUES (?)", folder.name)

    @router.put("/api/workspace/folders/{folder_id}")
    def rename_folder(folder_id: int, folder: Named):
        return rename_or_add("UPDATE research_folders SET name = ? WHERE id = ?", folder.name, folder_id)

    @router.delete("/api/workspace/folders/{folder_id}")
    def remove_folder(folder_id: int):
        """The companies in it, and what you wrote about them, stay."""
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("DELETE FROM research_in_folders WHERE folder = ?", (folder_id,))
            con.execute("DELETE FROM research_folders WHERE id = ?", (folder_id,))
            con.execute("COMMIT")
            return folders(con)

    @router.post("/api/workspace/templates")
    def add_template(template: Template):
        with closing(connect()) as con:
            added = con.execute("INSERT INTO research_templates (name, body) VALUES (?, ?)", (template.name, template.body))
            return {"id": added.lastrowid, **template.model_dump()}

    @router.put("/api/workspace/templates/{template_id}")
    def change_template(template_id: int, template: Template):
        with closing(connect()) as con:
            if not con.execute("UPDATE research_templates SET name = ?, body = ? WHERE id = ?", (template.name, template.body, template_id)).rowcount:
                raise HTTPException(404, "That template was removed")
        return {"id": template_id, **template.model_dump()}

    @router.delete("/api/workspace/templates/{template_id}")
    def remove_template(template_id: int):
        with closing(connect()) as con:
            con.execute("DELETE FROM research_templates WHERE id = ?", (template_id,))
        return {"id": template_id}

    # -------------------------------------------------------------- one company
    @router.get("/api/workspace/company/{symbol}")
    def company(symbol: str):
        with closing(connect()) as con:
            return everything(con, clean(symbol))

    @router.get("/api/workspace/company/{symbol}/prices")
    def company_prices(symbol: str):
        symbol = clean(symbol)
        with closing(connect()) as con:
            saved = everything(con, symbol)
        return prices(symbol, saved)

    @router.get("/api/workspace/company/{symbol}/events")
    def company_events(symbol: str):
        """The past year's events and the latest news of any stock, also one you don't own or watch."""
        day = date.fromisoformat(today())
        return {**all_events([clean(symbol)], day), "today": day.isoformat()}

    @router.put("/api/workspace/company/{symbol}")
    def change_company(symbol: str, change: Company):
        symbol = clean(symbol)
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            touch(con, symbol)
            for column in ("category", "thesis"):
                if (value := getattr(change, column)) is not None:
                    con.execute(f"UPDATE research_companies SET {column} = ? WHERE symbol = ?", (value, symbol))
            if change.folders is not None:
                con.execute("DELETE FROM research_in_folders WHERE symbol = ?", (symbol,))
                con.executemany("INSERT OR IGNORE INTO research_in_folders SELECT id, ? FROM research_folders WHERE id = ?", [(symbol, f) for f in change.folders])
            con.execute("COMMIT")
            return everything(con, symbol)

    @router.delete("/api/workspace/company/{symbol}")
    def remove_company(symbol: str):
        """Removes your research on a company. Trades, their journal notes and the watchlist stay."""
        symbol = clean(symbol)
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            for table in (*ITEMS, "in_folders", "companies"):
                con.execute(f"DELETE FROM research_{table} WHERE symbol = ?", (symbol,))
            con.execute("COMMIT")
        return {"symbol": symbol}

    @router.post("/api/workspace/company/{symbol}/arguments")
    def add_argument(symbol: str, argument: Argument):
        return add(clean(symbol), "arguments", **argument.model_dump())

    @router.post("/api/workspace/company/{symbol}/targets")
    def add_target(symbol: str, target: Target):
        symbol = clean(symbol)
        price = float(download(symbol, "5d", adjust=False)[0].Close.iloc[-1])
        return add(symbol, "targets", target=target.target, due=target.due and target.due.isoformat(), note=target.note.strip(), price=price)

    @router.post("/api/workspace/company/{symbol}/valuations")
    def add_valuation(symbol: str, v: Valuation):
        if v.value is None and not v.result:
            raise HTTPException(400, "There is no value to save")
        return add(clean(symbol), "valuations", method=v.method, value=v.value, result=v.result, assumptions=json.dumps(v.assumptions), note=v.note.strip(), price=v.price)

    @router.post("/api/workspace/company/{symbol}/memos")
    def add_memo(symbol: str, memo: NewMemo):
        return add(clean(symbol), "memos", title=memo.title.strip(), body=memo.body, updated=time())

    @router.post("/api/workspace/company/{symbol}/decisions")
    def add_decision(symbol: str, d: Decision):
        return add(clean(symbol), "decisions", decision=d.decision, text=d.text.strip(), price=d.price)

    @router.put("/api/workspace/arguments/{item_id}")
    def judge_argument(item_id: int, change: State):
        with closing(connect()) as con:
            found = con.execute("SELECT symbol FROM research_arguments WHERE id = ?", (item_id,)).fetchone()
            if not found:
                raise HTTPException(404, "That argument was removed")
            con.execute("UPDATE research_arguments SET state = ? WHERE id = ?", (change.state, item_id))
            touch(con, found[0])
            return everything(con, found[0])

    @router.put("/api/workspace/memos/{memo_id}")
    def write_memo(memo_id: int, memo: Memo):
        """Saves a memo, unless it was changed in another window since the page read it."""
        with closing(connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            found = con.execute("SELECT symbol, updated FROM research_memos WHERE id = ?", (memo_id,)).fetchone()
            if not found:
                raise HTTPException(404, "This memo was removed")
            if found[1] != memo.seen:
                raise HTTPException(409, "This memo was changed in another window. Copy your text, then reload the page")
            now = time()
            con.execute("UPDATE research_memos SET title = ?, body = ?, updated = ? WHERE id = ?", (memo.title.strip(), memo.body, now, memo_id))
            touch(con, found[0])
            con.execute("COMMIT")
        return {"id": memo_id, "title": memo.title.strip(), "updated": now}

    @router.delete("/api/workspace/{table}/{item_id}")
    def remove_item(table: Literal[ITEMS], item_id: int):
        with closing(connect()) as con:
            found = con.execute(f"SELECT symbol FROM research_{table} WHERE id = ?", (item_id,)).fetchone()
            if not found:
                raise HTTPException(404, "That was already removed")
            con.execute(f"DELETE FROM research_{table} WHERE id = ?", (item_id,))
            touch(con, found[0])
            return everything(con, found[0])

    return router
