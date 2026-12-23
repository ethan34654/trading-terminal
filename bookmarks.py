"""Saved articles and events, each with your own note.

A copy of the headline and link is kept in trades.db, because news feeds drop articles after a few days.
"""
import json
from contextlib import closing
from datetime import datetime
from pathlib import Path
from time import time
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

COLUMNS = ("id", "key", "kind", "about", "title", "source", "url", "time", "note", "saved")


class Item(BaseModel):
    key: str = Field(min_length=1, max_length=2000)    # the link of an article, or what identifies an event
    kind: str = Field(max_length=20)
    about: list[str] = Field(max_length=60)            # tickers, or Market
    title: str = Field(min_length=1, max_length=1000)
    source: str = Field("", max_length=200)
    url: str = Field("", max_length=2000)
    time: str = Field(max_length=40)                   # a date, or a date and time

    @field_validator("url")
    @classmethod
    def web_link(cls, url):
        if url and (urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).hostname):
            raise ValueError("Not a web link")
        return url

    @field_validator("time")
    @classmethod
    def real_time(cls, when):
        datetime.fromisoformat(when)
        return when


class Note(BaseModel):
    note: str = Field(max_length=5000)


def bookmarks_router(connect_trades):
    router = APIRouter()

    def connect():
        con = connect_trades()
        con.execute("CREATE TABLE IF NOT EXISTS bookmarks (id INTEGER PRIMARY KEY, key TEXT UNIQUE, kind TEXT, about TEXT, title TEXT,"
                    "source TEXT, url TEXT, time TEXT, note TEXT DEFAULT '', saved REAL)")
        return con

    def read(con, where="", values=()):
        rows = con.execute(f"SELECT {', '.join(COLUMNS)} FROM bookmarks {where} ORDER BY saved DESC, id DESC", values)
        return [{**(row := dict(zip(COLUMNS, r))), "about": json.loads(row["about"])} for r in rows]

    @router.get("/bookmarks.js")
    def script():
        return FileResponse(Path(__file__).parent / "bookmarks.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/bookmarks")
    def listing():
        with closing(connect()) as con:
            return read(con)

    @router.post("/api/bookmarks")
    def add(item: Item):
        with closing(connect()) as con:
            # Saving the same article twice keeps the first copy and its note
            con.execute("INSERT OR IGNORE INTO bookmarks (key, kind, about, title, source, url, time, saved) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (item.key, item.kind, json.dumps(item.about), item.title, item.source, item.url, item.time, time()))
            return read(con, "WHERE key = ?", (item.key,))[0]

    @router.put("/api/bookmarks/{item_id}")
    def write_note(item_id: int, note: Note):
        with closing(connect()) as con:
            con.execute("UPDATE bookmarks SET note = ? WHERE id = ?", (note.note.strip(), item_id))
            found = read(con, "WHERE id = ?", (item_id,))
        if not found:
            raise HTTPException(404, "That saved item was removed")
        return found[0]

    @router.delete("/api/bookmarks/{item_id}")
    def remove(item_id: int):
        with closing(connect()) as con:
            con.execute("DELETE FROM bookmarks WHERE id = ?", (item_id,))
        return {"id": item_id}

    return router
