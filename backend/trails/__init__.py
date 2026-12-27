"""Where the numbers on the page come from and how they were worked out.

An answer of the app can carry a "trail": a list of figures, each with the name that the page shows above, next to or beside
the number. sources.js finds the number by that name, so clicking it shows the source, the date, the formula and what went in.
The functions in this folder take an answer that is already worked out and only describe it. They never change a number.
"""
import logging
from functools import wraps

from backend.common.shared import method

log = logging.getLogger("uvicorn.error")

YAHOO = "Yahoo Finance"
FRED = "FRED, Federal Reserve Bank of St. Louis"
YOURS = "Your trades"
APP = "This app"

# What a number is. The first four are shared.method's. An assumption is a number that the app fixes
PRICE, PUBLISHED, CALCULATED, CHOICE, ESTIMATE, ASSUMPTION = "market price", "published data", "calculated", "your choice", "estimate", "assumption"

DELAYED, ESTIMATED, MISSING = "delayed", "estimated", "missing"    # the quiet marks next to a number


def clip(found):
    """Without what is empty, so that an answer stays small."""
    return {k: v for k, v in found.items() if v not in (None, "", [], {}, ())}


def inputs_of(rows):
    return method("", "", rows)["inputs"]


def figure(name, formula="", inputs=(), notes=(), *, kind=CALCULATED, source="", as_of=None, missing="", mark=None, why="", rows=None, also=()):
    """One number, or all numbers under one heading.

    name: as on the page. An input with the name of another figure in the same trail opens that one, so WACC leads to the cost of equity.
    inputs: shared.method's. kind: what the number is. as_of: the last day of its data. missing: what happens when data is missing.
    mark: DELAYED, ESTIMATED or MISSING, and why: the reason. rows: {name of the row, such as a stock: detail(...)} in a table.
    also: other names it has on the page.
    """
    return {**method(name, formula, inputs, notes), **clip({"kind": kind, "source": source, "as_of": as_of, "missing": missing, "mark": mark, "why": why,
                                                           "rows": rows, "also": list(also)})}


def detail(inputs=(), *, kind="", source="", as_of=None, mark=None, why="", formula="", notes=()):
    """What is different about one row of a figure."""
    return clip({"inputs": inputs_of(inputs), "kind": kind, "source": source, "as_of": as_of, "mark": mark, "why": why, "formula": formula, "notes": list(notes)})


def left_out(names):
    """(mark, why) for a result that some stocks aren't in. names: {symbol: why}"""
    return {"mark": MISSING, "why": "Left out: " + "; ".join(f"{s}, because {why}" for s, why in names.items())} if names else {}


def short_term(answer):
    """(source, last day) of the safe rate from short_rate.over, as the end of an input."""
    if not answer["risk_free_day"]:
        return "Stand-in, because the interest rates weren't available", None
    return f"Average {answer['risk_free_name']} over the same days, {answer['risk_free_source']}", answer["risk_free_day"]


def explained(answer, describe):
    """The answer with its trail. A mistake in a description must never cost anyone the numbers, so it is only logged."""
    if not isinstance(answer, dict):
        return answer
    try:
        return {**answer, "trail": describe(answer)}
    except Exception:
        log.exception("No trail for an answer: %s failed", describe.__name__)
        return answer


def traced(describe):
    """For the line below @router.get(...): what the endpoint answers also gets its trail."""
    def around(endpoint):
        @wraps(endpoint)
        def answer(*args, **kwargs):
            return explained(endpoint(*args, **kwargs), describe)
        return answer
    return around
