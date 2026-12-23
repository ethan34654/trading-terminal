"""One calendar for earnings reports, dividends and economic announcements.

It downloads nothing of its own. The dates come from upcoming.py and economy.py, which keep their downloads for some hours.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from upcoming import fetch_calendar, load_upcoming, remember


def stock_events(found):
    """found: load_upcoming's. Every report and dividend date it knows, for the stocks you hold and watch."""
    today = found["today"]
    events = [{"date": max(e["from"], today), "until": e["to"] if e["to"] != e["from"] else None, "kind": "earnings", "symbol": e["symbol"],
               "held": e["held"], "sure": e["confirmed"], "eps": e["eps"], "currency": e["currency"]} for e in found["earnings"]["reports"]]
    paying = set()
    for stock in (found["dividends"] or {"stocks": []})["stocks"]:
        for p in stock["payments"]:
            paying.add((stock["symbol"], p["date"]))
            events.append({"date": p["date"], "kind": "dividend", "symbol": stock["symbol"], "held": True, "sure": p["listed"],
                           "per_share": p["amount"], "amount": p["amount"] * stock["qty"] * stock["rate"]})
    return events, paying


def watched_dividends(found, paying):
    """The next ex-dividend date of stocks you only watch, and of ones you hold if the forecast has none on that day."""
    held = {s["symbol"] for s in (found["dividends"] or {"stocks": []})["stocks"]}
    funds, today = set(found["earnings"]["funds"]), date.fromisoformat(found["today"])
    events = []
    for symbol in dict.fromkeys([*held, *found["watchlist"]]):
        if symbol in funds:
            continue    # Yahoo has no calendar for them
        dates, _ = remember(("calendar", symbol), lambda: fetch_calendar(symbol))    # load_upcoming just asked for it, so this is quick
        day = (dates or {}).get("Ex-Dividend Date")
        if day and day >= today and (symbol, day.isoformat()) not in paying:
            events.append({"date": day.isoformat(), "kind": "dividend", "symbol": symbol, "held": symbol in held, "sure": True, "per_share": None, "amount": None})
    return events


def economy_events(found):
    return [{"date": None, "kind": "economy", **e} for e in found["events"]]    # the page works out the date in its own time zone


def calendar_router(connect, portfolio, announcements):
    """announcements: Economy.calendar"""
    router = APIRouter()

    @router.get("/financial_calendar.js")
    def script():
        return FileResponse(Path(__file__).parent / "financial_calendar.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/financial-calendar")
    def listing():
        """Every date. What can't be loaded is named in problems, and the rest is still sent."""
        events, problems = [], []
        with ThreadPoolExecutor(1) as pool:
            economy = pool.submit(announcements)
            found = load_upcoming(connect, portfolio)
            stocks, paying = stock_events(found)
            events += stocks + watched_dividends(found, paying)
            if found["problem"]:
                problems.append(f"Your holdings couldn't be loaded, so their dividends are missing: {found['problem']}")
            if found["earnings"]["failed"]:
                problems.append(f"Yahoo didn't give a calendar for {', '.join(found['earnings']['failed'])}. The app asks again after 15 minutes.")
            try:
                answer = economy.result()
                events += economy_events(answer)
                if answer["failed"]:
                    problems.append("Yahoo didn't send new economic announcements, so those are older.")
            except HTTPException as e:
                problems.append(f"Economic announcements are missing: {e.detail}")
        return {"today": found["today"], "events": events, "problems": problems, "checked_at": found["checked_at"]}

    return router
