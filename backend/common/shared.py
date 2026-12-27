"""Small tools that many files of the app use: checking a ticker, reading a number, serving a script, and answering errors."""
import logging
import re
import sqlite3
from pathlib import Path

from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

FRONTEND = Path(__file__).parents[2] / "frontend"    # the page and its scripts
TICKER = re.compile(r"[A-Z0-9.\-]{1,10}")

log = logging.getLogger("uvicorn.error")


# ------------------------------------------------------------------ input
def clean(symbol):
    """A ticker as Yahoo writes it, or an error that the page can show."""
    symbol = symbol.strip().upper()
    if not TICKER.fullmatch(symbol):
        raise HTTPException(400, f"Invalid ticker: {symbol[:20]}" if symbol else "Type a ticker first, such as AAPL")
    return symbol


def num(x):
    """A number from Yahoo or another source, or None for anything that isn't one, such as NaN, infinity or a missing value."""
    try:
        v = float(x)
    except (TypeError, ValueError, OverflowError):
        return None
    return v if abs(v) < float("inf") else None    # also turns NaN into None


def words(x):
    """Text on one line, or nothing if it isn't text."""
    return " ".join(x.split()) if isinstance(x, str) else ""


def records(frame):
    """A table from yfinance as a list of rows. It gives None for an empty one."""
    return [] if frame is None or frame.empty else frame.reset_index().to_dict("records")


def method(name, formula, inputs, notes=()):
    """How a figure was worked out, in the form that analytics.method shows and anything else can read.

    inputs: (name, value, unit, kind, source, as of). unit: percent, money, number or text. kind: "market price", "published
    data", "calculated" or "your choice". as of: the last day of the data, or None.
    """
    return {"name": name, "formula": formula, "notes": list(notes),
            "inputs": [dict(zip(("name", "value", "unit", "kind", "source", "as_of"), row)) for row in inputs]}


def written(day):
    return f"{day:%b} {day.day}, {day.year}"    # %-d doesn't work on Windows


# ------------------------------------------------------------------ web
def add_script(router, name):
    """Serves one of the page's scripts, such as portfolio/cash.js, at the same address as its place in frontend. The browser asks each time whether it changed, so an update shows right away."""
    def script():
        return FileResponse(FRONTEND / name, media_type="text/javascript", headers={"Cache-Control": "no-cache"})
    router.add_api_route(f"/{name}", script, methods=["GET"])


def what_is_wrong(errors):
    """The first problem with what was sent, in one sentence. errors: pydantic's."""
    first = errors[0] if errors else {}
    field = next((str(part) for part in reversed(first.get("loc", ())) if isinstance(part, str) and part not in ("body", "query", "path")), "")
    message = first.get("msg", "").removeprefix("Value error, ")
    if not field:
        return "Request failed, check your input"
    return f"Check your input for {field.replace('_', ' ')}: {message[:1].lower()}{message[1:]}"


def answer_errors(app):
    """Makes every error reach the page as {"detail": a sentence}, which is the one form that it can show."""

    @app.exception_handler(RequestValidationError)
    async def wrong_input(request, error):
        # Without repeating what was sent. FastAPI does that, and then fails itself on a number such as NaN
        return JSONResponse({"detail": what_is_wrong(error.errors())}, 422)

    @app.exception_handler(OverflowError)
    async def too_large(request, error):
        return JSONResponse({"detail": "That number is too large"}, 400)

    @app.exception_handler(sqlite3.OperationalError)
    async def file_trouble(request, error):
        log.error("trades.db: %s on %s %s", error, request.method, request.url.path, exc_info=error)
        if "locked" in str(error) or "busy" in str(error):
            return JSONResponse({"detail": "Your trades file is busy right now. Try again in a moment."}, 503)
        return JSONResponse({"detail": f"Your trades file couldn't be used ({error}). Check that the disk isn't full. The terminal window has the details."}, 500)

    @app.exception_handler(Exception)
    async def anything_else(request, error):
        # The server writes the whole error in the terminal window after this
        return JSONResponse({"detail": "Something went wrong in the app. The terminal window has the details."}, 500)
