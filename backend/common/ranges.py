"""The time ranges of the line graphs: which ones a graph's days can fill, and where each one starts. time_ranges.js does the same on the page."""
import pandas as pd

ALL = "all"
BACK = {"1w": pd.DateOffset(days=7), "1mo": pd.DateOffset(months=1), "3mo": pd.DateOffset(months=3), "6mo": pd.DateOffset(months=6), "ytd": None, "1y": pd.DateOffset(years=1),
        "2y": pd.DateOffset(years=2), "3y": pd.DateOffset(years=3), "5y": pd.DateOffset(years=5), "10y": pd.DateOffset(years=10), "20y": pd.DateOffset(years=20)}
PAST = {"1w": "past week", "1mo": "past month", "3mo": "past 3 months", "6mo": "past 6 months", "ytd": "this year", "1y": "past year", "2y": "past 2 years", "3y": "past 3 years", "5y": "past 5 years", "10y": "past 10 years", "20y": "past 20 years"}
FEWEST = 3    # points for a line worth looking at


def since_day(last, period):
    """The day a range starts on, counted back from its last day."""
    last = pd.Timestamp(last)
    return f"{last.year - 1}-12-31" if period == "ytd" else (last - BACK[period]).strftime("%Y-%m-%d")


def start_of(days, period):
    """Where the range starts in a list of days as text, oldest first: the last day that is at least that long ago. 0 for all of them."""
    if period not in BACK or not days:
        return 0
    since = since_day(days[-1], period)
    return max(sum(d <= since for d in days) - 1, 0)


def possible(days, fewest=FEWEST):
    """The ranges that are shorter than all the days, and have enough of them."""
    return [p for p in BACK if 0 < start_of(days, p) <= len(days) - fewest]


def usable(days, period, fewest=FEWEST):
    """The range itself, or all days if it can't be filled."""
    return period if period in possible(days, fewest) else ALL


def first_day(lines, period, fewest=FEWEST):
    """For figures that come out now and then, such as inflation: the first day that a range has, or "" for all of them. lines: the days of each line. The range is used if it can fill one of them."""
    last = max((days[-1] for days in lines if days), default="")
    if not last or not isinstance(period, str) or period not in BACK:
        return ""
    since = since_day(last, period)
    inside = [sum(d >= since for d in days) for days in lines]
    return since if any(n < len(days) for n, days in zip(inside, lines)) and max(inside) >= fewest else ""


def past(period, before=""):
    """The range in words, "past year", or nothing for all days. before: what comes in front of it, such as ", " or " over the "."""
    words = PAST.get(period, "")
    return words and (" " + words if words == PAST["ytd"] and before.endswith("the ") else before + words)
