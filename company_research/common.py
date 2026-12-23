"""What the four parts share."""
from datetime import datetime, timezone

from fastapi import HTTPException

from stock import FUNDS, company
from valuation import clean


def open_company(symbol):
    """(ticker, Yahoo's company data or {}). Funds are refused, because they have no statements, estimates or insiders."""
    symbol = clean(symbol)
    info = company(symbol) or {}
    if info.get("quoteType") in FUNDS:
        raise HTTPException(400, f"{symbol} is a fund. This section is for single companies.")
    return symbol, info


def head(symbol, info, source, checked):
    """What every reply starts with. checked: when the data was downloaded, in seconds."""
    return {"symbol": symbol, "name": info.get("longName") or info.get("shortName") or symbol, "source": source,
            "downloaded": datetime.fromtimestamp(checked, timezone.utc).isoformat() if checked else None}


def growth(new, old):
    """The change as a fraction. None when a percentage would mislead: after a loss, from zero, or when the sign flipped."""
    return new / old - 1 if new is not None and old is not None and old > 0 and new >= 0 else None


def records(frame):
    return [] if frame is None or frame.empty else frame.reset_index().to_dict("records")


def words(x):
    return " ".join(x.split()) if isinstance(x, str) else ""


def day(x):
    """A pandas or Python date as text, or None."""
    return x.strftime("%Y-%m-%d") if x is not None and x == x and hasattr(x, "strftime") else None
