"""Which widgets are on the dashboard, where they are and how large. Kept in trades.db as one row."""
import json
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator

ROOT = Path(__file__).parent
COLUMNS = 12
MAX_ROW = 2000
REMOVED = ("research", "intelligence")    # widgets of tabs that are gone. A layout saved before that can still have them


class Wide(BaseModel):
    """A place on a wide screen, in columns and rows."""
    x: int = Field(ge=0, lt=COLUMNS)
    y: int = Field(ge=0, le=MAX_ROW)
    w: int = Field(ge=1, le=COLUMNS)
    h: int = Field(ge=1, le=100)

    @model_validator(mode="after")
    def fits(self):
        if self.x + self.w > COLUMNS:
            raise ValueError("Too wide")
        return self


class Narrow(BaseModel):
    """A place on a phone, where widgets stand below each other."""
    y: int = Field(ge=0, le=MAX_ROW)
    h: int = Field(ge=1, le=100)


class Widget(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9-]{1,40}$")
    type: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    stock: str | None = Field(None, pattern=r"^[A-Z0-9.\-]{1,10}$")
    wide: Wide
    narrow: Narrow | None = None    # none until it is changed on a phone


class Layout(BaseModel):
    widgets: list[Widget] | None = Field(max_length=60)    # none for the standard dashboard

    @model_validator(mode="after")
    def no_doubles(self):
        if self.widgets and len({w.id for w in self.widgets}) < len(self.widgets):
            raise ValueError("Two widgets have the same id")
        return self


def dashboard_router(connect_trades):
    router = APIRouter()

    def connect():
        con = connect_trades()
        con.execute("CREATE TABLE IF NOT EXISTS dashboard (id INTEGER PRIMARY KEY CHECK (id = 1), widgets TEXT)")
        return con

    def script(name):
        return lambda: FileResponse(ROOT / name, media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    for name in ("dashboard.js", "dashboard_widgets.js"):
        router.get(f"/{name}")(script(name))

    @router.get("/api/dashboard")
    def saved():
        with closing(connect()) as con:
            row = con.execute("SELECT widgets FROM dashboard").fetchone()
        return {"widgets": [w for w in json.loads(row[0]) if w["type"] not in REMOVED] if row else None}

    @router.put("/api/dashboard")
    def save(layout: Layout):
        found = layout.model_dump()
        with closing(connect()) as con:
            if layout.widgets is None:
                con.execute("DELETE FROM dashboard")
            else:
                con.execute("INSERT OR REPLACE INTO dashboard (id, widgets) VALUES (1, ?)", (json.dumps(found["widgets"]),))
        return found

    return router
