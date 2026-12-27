"""Transcripts of a company's earnings calls, from Alpha Vantage with your own free key.

A free key only has about 25 requests a day. So a transcript is only asked for when you click for it, never by itself,
and is then kept in trades.db for good.

The key is kept in a file in your home folder, outside the app's folder, so it can't end up on GitHub or in a copy of
trades.db. Nothing sends it back to the page. Alpha Vantage wants it in the address of a request and repeats it in some
of its answers, so neither addresses nor answers may be written in a log or an error message here.
"""
import json
import logging
import os
import re
import time
import urllib.parse
import urllib.request
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.common.shared import clean, num, words

from .common import head, open_company

KEY_FILE = Path.home() / ".trading-terminal" / "alpha-vantage-key.txt"
KEY = re.compile(r"[A-Za-z0-9]{8,64}")
ADDRESS = "https://www.alphavantage.co/query"
SOURCE = "Alpha Vantage"
FIRST_YEAR = 2010            # its oldest transcripts
QUARTER = re.compile(r"(20\d\d)Q([1-4])")
NONE_SECONDS = 86400         # before asking again for a transcript that it didn't have

log = logging.getLogger("uvicorn.error")


# ------------------------------------------------------------------ key
def read_key():
    """The saved key, or None."""
    try:
        key = KEY_FILE.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return key if KEY.fullmatch(key) else None


def save_key(key):
    try:
        KEY_FILE.parent.mkdir(mode=0o700, exist_ok=True)
        # Only this computer's user may read it. Windows ignores the mode, but keeps home folders private itself
        with open(os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
            file.write(key)
    except OSError:
        raise HTTPException(500, f"The key couldn't be saved in {KEY_FILE.parent}. Check that the disk isn't full.") from None


class Key(BaseModel):
    key: str


# ------------------------------------------------------------------ quarters
def month_of(seconds):
    """A quarter's last month, counted from year 0. Some quarters end a few days into the next month."""
    end = datetime.fromtimestamp(seconds, timezone.utc) - timedelta(days=10)
    return end.year * 12 + end.month - 1


def quarters(info, today):
    """(the company's fiscal quarters that have ended, newest first, as [{"quarter": "2026Q4", "ends": "2026-09"}], the newest one it reported).

    Alpha Vantage wants fiscal quarters. Without Yahoo's dates they are taken to be those of the calendar.
    """
    this_month = today.year * 12 + today.month - 1
    reported, year_end = num(info.get("mostRecentQuarter")), num(info.get("lastFiscalYearEnd"))
    if reported and year_end:
        month, last = month_of(reported), month_of(year_end)
        count = (last // 12) * 4 + 3 + round((month - last) / 3)    # quarters since year 0
    else:
        month = this_month - this_month % 3 - 1
        count = month // 3
    newest = count
    while month + 3 < this_month:    # one that ended since, whose call may have been held already
        month, count = month + 3, count + 1
    name = lambda n: f"{n // 4}Q{n % 4 + 1}"
    found = [{"quarter": name(n), "ends": f"{(m := month - 3 * (count - n)) // 12}-{m % 12 + 1:02d}"} for n in range(count, FIRST_YEAR * 4 - 1, -1)]
    return found, name(newest)


# ------------------------------------------------------------------ Alpha Vantage
def download(symbol, quarter, key):
    """Its answer. Never lets an error through, because that could name the address and so the key."""
    query = urllib.parse.urlencode({"function": "EARNINGS_CALL_TRANSCRIPT", "symbol": symbol, "quarter": quarter, "apikey": key})
    try:
        with urllib.request.urlopen(f"{ADDRESS}?{query}", timeout=30) as reply:
            return json.load(reply)
    except Exception as e:
        log.warning("Alpha Vantage didn't send a transcript: %s", type(e).__name__)
    raise HTTPException(502, "Alpha Vantage isn't answering right now. Try again in a few minutes.")


def read(reply):
    """The parts of the call as [{"speaker", "title", "text"}], or an error that says why there are none.

    An empty list means that it has no transcript. Refusals come as a sentence, in a reply that looks like a success.
    """
    if not isinstance(reply, dict):
        reply = {"?": ""}
    rows = reply.get("transcript")
    if isinstance(rows, list):
        rows = [{"speaker": words(r.get("speaker")), "title": words(r.get("title")), "text": r["content"].strip()}
                for r in rows if isinstance(r, dict) and isinstance(r.get("content"), str)]
        return [r for r in rows if r["text"]]
    said = " ".join(v for k, v in reply.items() if k in ("Information", "Note", "Error Message") and isinstance(v, str)).lower()
    if "premium endpoint" in said:
        raise HTTPException(402, "Alpha Vantage says transcripts need a paid plan with this key.")
    if "per second" in said or "sparingly" in said or "per minute" in said:    # before the daily limit, which the same sentence can name
        raise HTTPException(429, "That was too soon after the last request to Alpha Vantage. Wait a few seconds and try again.")
    if "per day" in said or "rate limit" in said:
        raise HTTPException(429, "You have used up today's requests to Alpha Vantage. A free key has about 25 a day, so try again tomorrow. Transcripts you already have still open.")
    if "apikey" in said or "api key" in said:
        raise HTTPException(401, "Alpha Vantage doesn't accept your key. Check it and paste it again.")
    if "invalid api call" in said or not reply:
        return []
    log.warning("Alpha Vantage sent an answer without a transcript that the app doesn't know")    # without its text, which can hold the key
    raise HTTPException(502, "Alpha Vantage sent an answer that the app can't read. Try again later.")


# ------------------------------------------------------------------ page
class Calls:
    def __init__(self, connect):
        self.connect_trades = connect
        self.asking = Lock()    # so that two clicks can't use up two requests
        self.router = APIRouter()
        for path, work, method in (("/api/company/{symbol}/calls", self.report, "GET"), ("/api/company/{symbol}/calls/{quarter}", self.saved, "GET"),
                                   ("/api/company/{symbol}/calls/{quarter}", self.fetch, "POST"),
                                   ("/api/transcript-key", self.set_key, "PUT"), ("/api/transcript-key", self.remove_key, "DELETE")):
            self.router.add_api_route(path, work, methods=[method])

    def connect(self):
        con = self.connect_trades()
        # parts: read's answer. An empty one means that there was no transcript at that time
        con.execute("CREATE TABLE IF NOT EXISTS call_transcripts (symbol TEXT, quarter TEXT, fetched REAL, parts TEXT, PRIMARY KEY (symbol, quarter))")
        return con

    def set_key(self, new: Key):
        key = new.key.strip()
        if not KEY.fullmatch(key):
            raise HTTPException(400, "That doesn't look like an Alpha Vantage key. It has only letters and digits, such as the 16 characters on their page.")
        save_key(key)
        return {"key": True}

    def remove_key(self):
        try:
            KEY_FILE.unlink(missing_ok=True)
        except OSError:
            raise HTTPException(500, f"The key couldn't be removed. Delete the file {KEY_FILE} yourself.") from None
        return {"key": False}

    def report(self, symbol: str):
        """The company's quarters, and which transcripts are here already. Asks Alpha Vantage nothing."""
        symbol, info = open_company(symbol)
        found, newest = quarters(info, date.today())
        with closing(self.connect()) as con:
            have = {q for (q,) in con.execute("SELECT quarter FROM call_transcripts WHERE symbol = ? AND parts != '[]'", (symbol,))}
        listed = {q["quarter"] for q in found}
        found = [{**q, "saved": q["quarter"] in have} for q in found]
        # Saved ones always stay in reach, even if Yahoo's dates are missing today and the list is a guess
        found += [{"quarter": q, "ends": None, "saved": True} for q in sorted(have - listed, reverse=True)]
        return {**head(symbol, info, SOURCE, None), "key": read_key() is not None, "quarters": found, "newest": newest,
                "guessed": not (info.get("mostRecentQuarter") and info.get("lastFiscalYearEnd")), "abroad": "." in symbol}

    def find(self, symbol, quarter):
        """(when it was fetched, its parts), or None."""
        with closing(self.connect()) as con:
            row = con.execute("SELECT fetched, parts FROM call_transcripts WHERE symbol = ? AND quarter = ?", (symbol, quarter)).fetchone()
        return row and (row[0], json.loads(row[1]))

    def answer(self, symbol, quarter, fetched, parts):
        return {**head(symbol, {}, SOURCE, fetched), "quarter": quarter, "parts": parts}

    def check(self, symbol, quarter):
        match = QUARTER.fullmatch(quarter)
        if not match or not FIRST_YEAR <= int(match[1]) <= date.today().year + 2:    # a fiscal year can be ahead of the calendar
            raise HTTPException(400, f"Pick a quarter from {FIRST_YEAR} or later")
        return clean(symbol), quarter

    def saved(self, symbol: str, quarter: str):
        """A transcript that is here already."""
        symbol, quarter = self.check(symbol, quarter)
        have = self.find(symbol, quarter)
        if not have or not have[1]:
            raise HTTPException(404, "This transcript isn't saved yet")
        return self.answer(symbol, quarter, *have)

    def fetch(self, symbol: str, quarter: str):
        """A transcript, which takes one request from the day's limit unless it is here already."""
        symbol, quarter = self.check(symbol, quarter)
        with self.asking:
            have = self.find(symbol, quarter)
            if have and (have[1] or time.time() - have[0] < NONE_SECONDS):
                fetched, parts = have
            else:
                key = read_key()
                if not key:
                    raise HTTPException(400, "Add your free Alpha Vantage key first")
                fetched, parts = time.time(), read(download(symbol, quarter, key))
                with closing(self.connect()) as con:
                    con.execute("INSERT OR REPLACE INTO call_transcripts VALUES (?, ?, ?, ?)", (symbol, quarter, fetched, json.dumps(parts)))
        if not parts:
            raise HTTPException(404, f"Alpha Vantage has no transcript of {symbol} for this quarter. The call may not have been held yet, or its text isn't in yet. The app asks again after a day at the earliest.")
        return self.answer(symbol, quarter, fetched, parts)
