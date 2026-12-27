"""A company's statements over as many years as there are: Yahoo's 4 years and 5 quarters, with older ones from its SEC reports.

Where both have a figure, Yahoo's is used, so that a number is the same here and in Financial statements. The two don't always
mean the same thing by a name, such as whether interest includes leases. So the SEC's figure is only used if it agrees with
Yahoo's in the periods that both have. Otherwise that figure just has a shorter history.
"""
from datetime import date

from fastapi import HTTPException

from backend.news.upcoming import remember

from . import filings, sec, statements

SAME_DAYS = 10          # Yahoo gives the end of the month for a year that ended some days before it
CLOSE = 0.01            # so near is the same figure
AGREEING = 0.75         # of the periods that both have. One can differ, when a company moved something between lines
SPLIT = 1.8             # times the share count of the period before. More looks like a stock split that Yahoo didn't count back


def agrees(pairs):
    """pairs: [(Yahoo's value, the SEC's), ...]"""
    return bool(pairs) and sum(abs(a - b) <= CLOSE * max(abs(a), abs(b)) for a, b in pairs) >= AGREEING * len(pairs)


def filled(line):
    """With the totals that follow from other lines, for companies that leave them out."""
    line = dict(line)
    get = line.get
    if get("liabilities") is None and get("assets") is not None and (equity := get("all_equity", get("equity"))) is not None:
        line["liabilities"] = get("assets") - equity
    if get("gross") is None and get("sales") is not None and get("cost") is not None:
        line["gross"] = get("sales") - get("cost")
    if get("free_cash") is None and get("operating_cash") is not None and get("capex") is not None:
        line["free_cash"] = get("operating_cash") + get("capex")
    return line


def one_line(parts):
    """{end: {key: value}} from {statement: {end: {key: value}}}."""
    found = {}
    for periods in parts.values():
        for end, values in periods.items():
            found.setdefault(end, {}).update(values)
    return found


def merge(yahoo, reports):
    """yahoo: {end: {key: value}}. reports: the same from sec.long_lines, with dates as text."""
    yahoo = {end: filled(line) for end, line in yahoo.items()}
    official = {}
    for text, line in reports.items():
        end = date.fromisoformat(text)
        official[next((e for e in yahoo if abs((e - end).days) <= SAME_DAYS), end)] = filled(line)
    keys = {key for line in yahoo.values() for key in line}
    good = [key for key in keys if agrees([(line[key], official[end][key]) for end, line in yahoo.items()
                                           if line.get(key) is not None and official.get(end, {}).get(key) is not None])]
    merged = {}
    for end in {*yahoo, *official}:
        mine, theirs = yahoo.get(end, {}), official.get(end, {})
        line = {**mine, **{key: theirs[key] for key in good if mine.get(key) is None and theirs.get(key) is not None}}
        if any(v is not None for v in line.values()):
            merged[end] = line
    return merged


def without_splits(lines):
    """Leaves out the shares and the profit per share of the periods before a jump, which are probably in old shares."""
    later = None
    for end in sorted(lines, reverse=True):
        shares = lines[end].get("shares")
        if shares and later and not 1 / SPLIT < shares / later < SPLIT:
            for old in lines:
                if old <= end:
                    lines[old].update(shares=None, eps=None)
            break
        later = shares or later
    return lines


def history(symbol, currency):
    """{"years" or "quarters": {end: {key: value}}} with the keys of statements.py, and when Yahoo's part was downloaded."""
    found, checked = remember(("all statements", symbol), lambda: statements.fetch(symbol))
    if found is None:
        raise HTTPException(502, f"Yahoo has no financial statements for {symbol} right now. Check the ticker, or try again in 15 minutes.")
    reports = None
    if currency == "USD":    # the figures read from the SEC are the ones in US dollars
        try:
            reports = sec.long_lines(symbol, filings.number_of(symbol)[0])
        except HTTPException:
            pass
    return {span: without_splits(merge(one_line(found[span]), (reports or {}).get(span, {}))) for span in ("years", "quarters")}, checked
