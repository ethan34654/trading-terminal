"""Sector rotation: which sectors are gaining or losing strength against the S&P 500.

Two numbers place a sector on the chart, both in percentage points against the S&P 500:
- ahead: its price change over the longer time minus that of the S&P 500
- lately: the same over the shorter time at the end of it
"""
import pandas as pd

VIEWS = {"quarter": (3, 1), "year": (12, 3)}    # the longer and the shorter time, in months
TRAIL_WEEKS = 6


def past_move(closes, days, end, months):
    """Price change over the months up to days[end], or None if the prices start later."""
    start = f"{pd.Timestamp(days[end]) - pd.DateOffset(months=months):%Y-%m-%d}"
    first = max((i for i in range(end + 1) if days[i] <= start), default=None)
    return None if first is None else closes[days[end]] / closes[days[first]] - 1


def group(ahead, lately):
    if ahead >= 0:
        return "leading" if lately >= 0 else "weakening"
    return "improving" if lately >= 0 else "lagging"


def trail(sector, index, months):
    """The place of a sector at the end of each of the past weeks, oldest first and the latest day last. Closes are {date: close}."""
    days = [d for d in index if d in sector]    # days that both have, so that both changes cover the same time
    found = []
    for back in range(TRAIL_WEEKS, -1, -1):
        end = len(days) - 1 - back * 5
        if end < 0:
            continue
        moves = [past_move(c, days, end, m) for m in months for c in (sector, index)]
        if None not in moves:
            ahead, lately = moves[0] - moves[1], moves[2] - moves[3]
            found.append({"date": days[end], "ahead": ahead, "lately": lately, "group": group(ahead, lately)})
    return found


def rotation(sectors, index):
    """{view: the sectors with their trails, the furthest ahead first}. sectors: {name: (fund, closes)}."""
    result = {}
    for view, months in VIEWS.items():
        rows = [{"name": name, "fund": fund, "trail": trail(closes, index, months)} for name, (fund, closes) in sectors.items()]
        result[view] = sorted((r for r in rows if r["trail"]), key=lambda r: -r["trail"][-1]["ahead"])
    return result
