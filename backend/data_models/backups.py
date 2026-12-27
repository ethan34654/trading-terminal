"""A copy of trades.db every day, and putting one back.

trades.db holds everything that is yours: trades, notes, orders, alerts, the watchlist and the dashboard. What the browser
remembers, such as the chosen countries and filters, is sent here by backups.js and kept in the same file, so a copy has that too.

The copies are in the folder backups, next to trades.db. Every copy is read back and compared before it counts, and
an older one is only removed after a newer one was made. Putting a copy back first saves what is there now.
"""
import json
import logging
import re
import sqlite3
import threading
import time
from contextlib import asynccontextmanager, closing
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from backend.common.shared import add_script
from backend.portfolio import portfolios
from backend.portfolio.portfolios import copy_checked, rows_in, table_names

FOLDER = "backups"
CHECK_SECONDS = 15 * 60       # whether a new day has begun
DAYS = 14                     # daily copies that are kept, and after that
MONTHS = 12                   # the first one of each month
MOST = 10                     # of the copies made before putting one back
MOST_SETTINGS = 1_000_000     # characters
NAME = re.compile(r"trades-(\d{4}-\d\d-\d\d)(?:-(\d{6}))?-(daily|yours|before-restore)\.db")
OLDER = re.compile(r"trades-backup-(\d{4}-\d\d-\d\d)(?:-\d+)?\.db")    # made by portfolios.py, next to trades.db
TRADES = ("trades", "short_trades", "option_trades", "bond_trades", "currency_trades")

log = logging.getLogger("uvicorn.error")


def from_page(x_portfolio: str = Header()):
    """Only the app's own page sends this header. Another website that is open in the browser can't, so it can't start anything here."""


GUARD = [Depends(from_page)]


class Settings(BaseModel):
    values: dict[str, str]


class Chosen(BaseModel):
    name: str = Field(max_length=100)


def read_only(path):
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


class Backups:
    """path: a function that gives where trades.db is, as for portfolios_router."""
    def __init__(self, path):
        self.path = path
        self.working = threading.Lock()    # one copy or restore at a time
        self.known = {}                    # {(name, size, time): what is in it}
        self.problem = ""                  # why the last daily copy failed
        self.stopping = threading.Event()
        self.router = APIRouter(lifespan=self.lifespan)
        add_script(self.router, "data_models/backups.js")
        self.router.add_api_route("/api/backups", self.listing, methods=["GET"])
        self.router.add_api_route("/api/backups", self.now, methods=["POST"], dependencies=GUARD)
        self.router.add_api_route("/api/backups/restore", self.restore, methods=["POST"], dependencies=GUARD)
        self.router.add_api_route("/api/settings", self.settings, methods=["GET"])
        self.router.add_api_route("/api/settings", self.keep_settings, methods=["PUT"], dependencies=GUARD)

    @property
    def file(self):
        return Path(self.path())

    @property
    def folder(self):
        return self.file.with_name(FOLDER)

    # Making copies

    def make(self, kind, moment=None):
        """Saves a copy and returns its path, or None if there is no trades.db yet. self.working has to be held."""
        if not self.file.exists():
            return None
        moment = moment or datetime.now()
        self.folder.mkdir(exist_ok=True)
        while True:
            target = self.folder / f"trades-{moment:%Y-%m-%d}{'' if kind == 'daily' else f'-{moment:%H%M%S}'}-{kind}.db"
            if not target.exists():
                break
            if kind == "daily":
                return target
            moment += timedelta(seconds=1)    # never over an older copy
        with closing(sqlite3.connect(self.file)) as con:
            con.execute("BEGIN IMMEDIATE")    # nobody can write meanwhile, or the copy would differ
            copy_checked(self.file, target)
            con.execute("ROLLBACK")
        self.tidy()
        return target

    def make_or_refuse(self, kind):
        try:
            return self.make(kind)
        except (OSError, sqlite3.Error) as e:
            log.exception("Copying %s failed", self.file)
            raise HTTPException(500, f"Your trades couldn't be copied to a backup, so nothing was changed ({e}). Check that the disk isn't full.")

    def daily(self):
        """Makes the copy of today if there is none."""
        with self.working:
            try:
                self.make("daily")
                self.problem = ""
            except (OSError, sqlite3.Error) as e:
                log.exception("The daily backup failed")
                self.problem = f"Today's backup failed: {e}. Check that the disk isn't full. The app keeps trying."

    def tidy(self):
        """Removes the oldest copies that made themselves. Yours always stay."""
        found = {}
        for path in self.folder.iterdir():
            if match := NAME.fullmatch(path.name):
                found.setdefault(match[3], []).append((path.name, match[1], path))
        daily = sorted(found.get("daily", []))
        first = {day[:7]: name for name, day, _ in reversed(daily)}    # of each month
        kept = {name for name, *_ in daily[-DAYS:]} | {first[month] for month in sorted(first)[-MONTHS:]}
        gone = [path for name, _, path in daily if name not in kept]
        gone += [path for *_, path in sorted(found.get("before-restore", []))[:-MOST]]
        for path in gone:
            try:
                path.unlink()
            except OSError:
                log.warning("The old backup %s couldn't be removed", path.name)

    @asynccontextmanager
    async def lifespan(self, app):
        self.stopping.clear()
        threading.Thread(target=self.run, daemon=True).start()
        yield
        self.stopping.set()

    def run(self):
        while True:
            self.daily()
            if self.stopping.wait(CHECK_SECONDS):
                return

    # What there is

    def paths(self):
        """{name: (path, day, clock or None, kind)} of every copy."""
        found = {}
        for path in self.folder.iterdir() if self.folder.is_dir() else ():
            if match := NAME.fullmatch(path.name):
                found[path.name] = path, match[1], match[2], match[3]
        for path in self.file.parent.glob("trades-backup-*.db"):
            if match := OLDER.fullmatch(path.name):
                found[path.name] = path, match[1], None, "older"
        return found

    def inside(self, path):
        """How many trades a copy has, of all portfolios, and when the last one was made. None if it can't be read."""
        about = path.stat()
        key = path.name, about.st_size, about.st_mtime
        if key not in self.known:
            try:
                with closing(read_only(path)) as con:
                    have = [t for t in TRADES if t in table_names(con)]
                    last = [ts for t in have if (ts := con.execute(f"SELECT MAX(ts) FROM {t}").fetchone()[0])]
                    self.known[key] = {"trades": sum(rows_in(con, t) for t in have), "last": max(last, default=None)}
            except sqlite3.Error:
                self.known[key] = None
        return self.known[key]

    def listing(self):
        rows = []
        for name, (path, day, clock, kind) in self.paths().items():
            try:
                made = path.stat()
                rows.append({"name": name, "day": day, "at": made.st_mtime, "kind": kind, "size": made.st_size, "inside": self.inside(path)})
            except OSError:    # removed just now
                continue
        rows.sort(key=lambda r: (r["at"], r["name"]), reverse=True)
        return {"copies": rows, "folder": str(self.folder), "problem": self.problem, "days": DAYS, "months": MONTHS}

    def now(self):
        """A copy that you asked for."""
        with self.working:
            made = self.make_or_refuse("yours")
        if not made:
            raise HTTPException(400, "There is nothing to save yet")
        return {"name": made.name}

    # Putting one back

    def check(self, path):
        """Refuses a copy that can't replace trades.db."""
        try:
            with closing(read_only(path)) as con:
                sound = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and "trades" in table_names(con)
                version = con.execute("PRAGMA user_version").fetchone()[0]
        except sqlite3.Error:
            sound = False
        if not sound:
            raise HTTPException(400, "This copy is damaged, so nothing was changed. Pick another one.")
        if version > portfolios.VERSION:
            raise HTTPException(400, "This copy is from a newer version of the app, so nothing was changed. Update the app first.")

    def restore(self, chosen: Chosen):
        """Makes trades.db the same as a copy, after saving how it is now."""
        with self.working:
            if chosen.name not in (found := self.paths()):
                raise HTTPException(404, "This copy isn't there anymore")
            path = found[chosen.name][0]
            self.check(path)
            before = self.make_or_refuse("before-restore")
            try:
                # Either everything is replaced or nothing. A file that others have open can't be swapped on Windows, so what is in it is
                with closing(read_only(path)) as source, closing(sqlite3.connect(self.file)) as target:
                    source.backup(target)
                    settings = self.read_settings(target)
            except sqlite3.Error as e:
                log.exception("Restoring %s failed", path)
                raise HTTPException(500, f"The copy couldn't be put back, so your trades are as they were ({e}).")
            log.info("Put back %s. What was there before is in %s", path.name, before and before.name)
        return {"name": path.name, "before": before and before.name, "settings": settings}

    # What the browser remembers

    @staticmethod
    def read_settings(con):
        if "page_settings" not in table_names(con):
            return None
        row = con.execute("SELECT body FROM main.page_settings WHERE id = 1").fetchone()
        return row and json.loads(row[0])

    def settings(self):
        with closing(portfolios.connect(self.file)) as con:
            return {"values": self.read_settings(con)}

    def keep_settings(self, new: Settings):
        body = json.dumps(new.values)
        if len(body) > MOST_SETTINGS:
            raise HTTPException(400, "There is too much to keep")
        with closing(portfolios.connect(self.file)) as con:
            con.execute("CREATE TABLE IF NOT EXISTS main.page_settings (id INTEGER PRIMARY KEY CHECK (id = 1), saved REAL, body TEXT)")
            con.execute("INSERT OR REPLACE INTO main.page_settings VALUES (1, ?, ?)", (time.time(), body))
        return {"kept": len(new.values)}
