"""Global search: what a financial number means and where to see it, sectors, and everything you wrote or saved yourself.

Companies come from search.py. global_search.js finds the sections of the app by itself, because it can see them.
"""
import json
import re
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

from screener import SECTORS
from transactions import query

SHOWN = 6           # of each kind
AROUND = 60         # characters before and after a match in a longer text

# name, other words for it, what it means, its name on the stock page or "", and its filter in the stock screener or ""
METRICS = [
    ("P/E", "pe ratio price to earnings price earnings multiple", "Price compared with a year of profit per share", "P/E", "pe"),
    ("Forward P/E", "forward pe ratio price to expected earnings", "Price compared with the profit per share analysts expect", "Forward P/E", "forward_pe"),
    ("Price to sales", "ps ratio p/s", "Market value compared with a year of sales", "Price to sales", ""),
    ("Price to book", "pb ratio p/b book value", "Price compared with assets minus debts per share", "Price to book", "pb"),
    ("EV/EBITDA", "enterprise value ebitda multiple", "Market value plus debt minus cash, compared with earnings before interest, tax and depreciation", "EV/EBITDA", ""),
    ("Market value", "market cap capitalization size", "All the company's shares at the latest price", "Market value", "cap"),
    ("Free cash flow yield", "fcf yield", "Cash left after running and investing in the business, as part of market value", "Free cash flow yield", ""),
    ("Free cash flow margin", "fcf margin cash margin", "Cash left after running and investing in the business, as part of sales", "", "cash_margin"),
    ("Gross margin", "gross profit", "Part of sales left after the cost of making what it sells", "Gross margin", ""),
    ("Profit margin", "net margin net income", "Part of sales kept as profit", "Profit margin", "margin"),
    ("Return on equity", "roe profitability", "Profit compared with assets minus debts", "Return on equity", "roe"),
    ("Sales growth", "revenue growth", "The latest quarter's sales against a year earlier", "Sales growth", "growth"),
    ("Profit growth", "earnings growth eps growth", "The latest quarter's profit against a year earlier", "Profit growth", ""),
    ("Debt to equity", "leverage d/e gearing", "Debt compared with assets minus debts", "Debt to equity", "debt_equity"),
    ("Debt to EBITDA", "leverage", "Debt compared with earnings before interest, tax and depreciation", "Debt to EBITDA", ""),
    ("Current ratio", "liquidity working capital", "Cash and what it is due within a year, compared with the bills it must pay within a year", "Current ratio", ""),
    ("Dividend yield", "dividends income payout", "A year of dividends as part of the price", "Dividend yield", "dividend"),
    ("Payout ratio", "dividends payout", "Dividends as part of profit", "Payout ratio", ""),
    ("Beta", "market risk sensitivity", "How much a stock moves with the S&P 500, where 1 is the same", "Beta", ""),
    ("Shares traded a day", "volume liquidity turnover", "How many shares change hands on an average day", "Shares traded a day", "volume"),
    ("Highest price of the past year", "52 week high 1-year high", "The highest price of the past year", "Highest price", "high"),
    ("Change over a year", "price change yearly return performance", "How far the price moved in a year, without dividends", "Price change", "year"),
    ("Distance from 200-day average", "moving average sma trend", "How far the price is above or below its average of the past 200 days", "", "average"),
]
SHORT = {"ps": "Price to sales", "pb": "Price to book", "roe": "Return on equity", "fcf": "Free cash flow yield"}


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def matches(text, wanted):
    """Whether every word of the search starts a word of the text. One or two letters have to be the whole word."""
    have = words(text)
    return all(any(h.startswith(w) if len(w) > 2 else h == w for h in have) for w in wanted)


def find_metrics(text):
    wanted = words(text)
    plain = "".join(wanted)    # so that "pe" and "p/e" are the same
    if not wanted:
        return []
    found = []
    for name, other, meaning, fact, screen in METRICS:
        exact = "".join(words(name)).startswith(plain) and len(plain) > 1
        if exact or matches(f"{name} {other}", wanted):
            # Such as ROE, which is also the ticker of a fund. The number is the likelier meaning
            whole = plain == "".join(words(name)) or SHORT.get(plain) == name
            found.append((not whole, not exact, {"name": name, "meaning": meaning, "fact": fact, "filter": screen, "exact": whole}))
    return [f for *_, f in sorted(found, key=lambda f: f[:2])][:SHOWN]


def find_sectors(text):
    wanted = words(text)
    return [s for s in SECTORS if wanted and len("".join(wanted)) > 1 and matches(s, wanted)]


def snippet(text, wanted):
    """The part of a text around the first match."""
    text = " ".join(text.split())
    at = min((m.start() for w in wanted if (m := re.search(rf"\b{re.escape(w)}", text, re.IGNORECASE))), default=0)
    start = max(0, at - AROUND)
    return ("…" if start else "") + text[start:at + AROUND].strip() + ("…" if at + AROUND < len(text) else "")


def own_things(con):
    """Everything you wrote or saved, newest first within each kind, as (kind, symbol, title, text, what the page opens)."""
    for m in query(con, "research_memos", "SELECT symbol, title, body FROM research_memos ORDER BY updated DESC"):
        yield "Memo", m["symbol"], m["title"] or "Memo without a title", m["body"], "company"
    for c in query(con, "research_companies", "SELECT symbol, name, thesis FROM research_companies ORDER BY updated DESC"):
        if c["thesis"]:
            yield "Thesis", c["symbol"], c["name"] or c["symbol"], c["thesis"], "company"
    for a in query(con, "research_arguments", "SELECT symbol, side, text FROM research_arguments ORDER BY created DESC"):
        yield f"Argument {a['side']}", a["symbol"], a["symbol"], a["text"], "company"
    for d in query(con, "research_decisions", "SELECT symbol, decision, text FROM research_decisions ORDER BY created DESC"):
        yield "Decision", d["symbol"], d["decision"], d["text"], "company"
    for kind, table in (("Price target", "targets"), ("Valuation", "valuations")):
        for t in query(con, f"research_{table}", f"SELECT symbol, note FROM research_{table} WHERE note != '' ORDER BY created DESC"):
            yield kind, t["symbol"], t["symbol"], t["note"], "company"
    for f in query(con, "research_folders", "SELECT name FROM research_folders ORDER BY name"):
        yield "Folder", "", f["name"], "", "workspace"
    for n in query(con, "journal", "SELECT symbol, side, reason, note FROM journal JOIN trades ON id = trade_id ORDER BY id DESC"):
        yield "Journal note", n["symbol"], n["reason"] or f"Your {n['side']}", n["note"], "journal"
    for b in query(con, "bookmarks", "SELECT about, title, note FROM bookmarks ORDER BY saved DESC"):
        yield "Saved article", ", ".join(json.loads(b["about"])), b["title"], b["note"], "saved"


def find_own(con, text):
    wanted = words(text)
    if len("".join(wanted)) < 2:
        return []
    found = []
    for kind, symbol, title, body, opens in own_things(con):
        in_title = matches(f"{symbol} {title}", wanted)
        if in_title or matches(f"{symbol} {title} {body}", wanted):
            found.append((not in_title, {"kind": kind, "symbol": symbol, "title": title, "text": snippet(body or "", wanted), "opens": opens}))
    return [f for _, f in sorted(found, key=lambda f: f[0])][:SHOWN]


def global_search_router(connect):
    router = APIRouter()

    @router.get("/global_search.js")
    def script():
        return FileResponse(Path(__file__).parent / "global_search.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/global-search")
    def search(q: str):
        """Needs no internet connection."""
        q = q[:100]
        with closing(connect()) as con:
            return {"metrics": find_metrics(q), "sectors": find_sectors(q), "own": find_own(con, q)}

    return router
