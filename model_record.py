"""Model record: how good the forecasting models have been, over every stock they were tested on.

There are two kinds of evidence, both kept in trades.db:
- Past tests. Each run of the forecasting lab tests its models on past days. The newest test of each model on each stock
  is kept here, so that they can be put together.
- Saved forecasts. The same run also gives a forecast from today. That is saved, and checked once its days have passed.
  Nobody could know the answer beforehand, which makes this the fairest test, but it takes months to gather.

A model is measured by how much smaller its errors are than those of the lab's first baseline on the same days. Every
stock counts equally, or the wildest one would decide the result.
"""
import json
import logging
import time
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import forecast
from forecast_models.base import RANGE

ROOT = Path(__file__).parent
KEYS = ("symbol", "kind", "horizon", "model")
TEST_COLUMNS = (*KEYS, "name", "baseline", "at", "years", "days", "predicted", "actual", "base", "in_range")
SAVED_COLUMNS = (*KEYS, "start", "made", "name", "baseline", "price", "predicted", "low", "high", "path", "end", "actual", "moved")
YEAR_TESTS = 4        # with fewer tests in a year, a model gets no score for it

log = logging.getLogger("uvicorn.error")


def round_all(values):
    return [round(float(v), 6) for v in values]


# ------------------------------------------------------------------ scores
def periods(days, horizon):
    """The number of the period that each day falls in. A period is as long as a forecast.

    Tests of several stocks on nearly the same days saw the same market, so together they are one piece of evidence.
    """
    found, start, number = {}, None, -1
    for day in sorted(set(days)):
        if start is None or np.busday_count(start, day) >= horizon:
            start, number = day, number + 1
        found[day] = number
    return [found[day] for day in days]


def ratio(errors, base):
    """How much smaller the errors are than the baseline's: 0.1 is 10% smaller, and below 0 they are larger."""
    return 1 - float(np.mean(errors) / np.mean(base)) if np.mean(base) > 0 else None


def score_model(tests, horizon):
    """One model's result over several stocks. tests: rows with days, predicted, actual, base and in_range, one per stock."""
    days, years, mine, theirs, stocks = [], [], [], [], []
    hits = said = 0
    for t in tests:
        predicted, actual, base = (np.array(t[part], float) for part in ("predicted", "actual", "base"))
        errors, base_errors = np.abs(predicted - actual), np.abs(base - actual)
        size = base_errors.mean()
        if size <= 0:
            continue
        stocks.append({"symbol": t["symbol"], "skill": ratio(errors, base_errors), "tests": len(errors)})
        days += t["days"]
        mine += (errors / size).tolist()
        theirs += (base_errors / size).tolist()
        says = np.abs(predicted) > 1e-9    # "no change" doesn't point up or down
        hits += int(((predicted > 0) == (actual > 0))[says].sum())
        said += int(says.sum())
    if not stocks:
        return None
    mine, theirs = np.array(mine), np.array(theirs)
    by_period = defaultdict(list)
    for i, period in enumerate(periods(days, horizon)):
        by_period[period].append(i)
    groups = list(by_period.values())
    by_year = defaultdict(list)
    for i, day in enumerate(days):
        by_year[day[:4]].append(i)
    counts = np.array([len(t["days"]) for t in tests])
    return {
        "skill": float(np.mean([s["skill"] for s in stocks])), "stocks": sorted(stocks, key=lambda s: -s["skill"]),
        "tests": len(days), "periods": len(groups), "direction": hits / said if said and tests[0]["kind"] == "price" else None,    # volatility is never below zero
        "in_range": float(np.average([t["in_range"] for t in tests], weights=counts)),
        "verdict": forecast.against([mine[g].mean() for g in groups], [theirs[g].mean() for g in groups]),
        "years": {year: ratio(mine[g], theirs[g]) for year, g in by_year.items() if len(g) >= YEAR_TESTS},
    }


def scoreboard(rows, horizon):
    """Every model in rows, best first."""
    by_model = defaultdict(list)
    for row in rows:
        by_model[row["model"]].append(row)
    found = []
    for key, tests in by_model.items():
        if key != first_baseline(tests[0]["kind"]).key and (score := score_model(tests, horizon)):
            found.append({"key": key, "name": tests[0]["name"], "baseline": bool(tests[0]["baseline"]), **score})
    return sorted(found, key=lambda m: -m["skill"])


def first_baseline(kind):
    return next(m for m in forecast.MODELS.values() if m.baseline and m.kind == kind)


# ------------------------------------------------------------------ what a run gives
def tests_of(result, at):
    base = next(m for m in result["models"] if m["key"] == first_baseline(result["kind"]).key)
    return [(result["symbol"], result["kind"], result["horizon"], m["key"], m["name"], m["baseline"], at, result["years"], json.dumps(result["tests"]["days"]),
             json.dumps(round_all(m["test"]["predicted"])), json.dumps(round_all(m["test"]["actual"])), json.dumps(round_all(base["test"]["predicted"])),
             m["test"]["in_range"]) for m in result["models"]]


def forecasts_of(result, at):
    """The forecasts from the last known day. low, high and path are changes since then, and so is predicted, except for volatility."""
    price = result["history"]["closes"][-1]
    change = lambda values: [v / price - 1 for v in values]
    rows = []
    for m in result["models"]:
        path = {part: round_all(change(m["path"][part])) for part in ("center", "low", "high")}
        predicted = path["center"][-1] if result["kind"] == "price" else m["expected_volatility"]
        rows.append((result["symbol"], result["kind"], result["horizon"], m["key"], result["history"]["dates"][-1], at, m["name"], m["baseline"],
                     price, predicted, path["low"][-1], path["high"][-1], json.dumps(path), None, None, None))
    return rows


def outcome(closes, start, horizon, kind):
    """What happened since the day of a forecast: how many of its days have passed, and once all have, the result.

    closes: adjusted, from one download. Later dividends and splits scale all of them alike, so changes stay right.
    """
    day = closes.index.searchsorted(np.datetime64(start))
    if day >= len(closes) or closes.index[day] != np.datetime64(start):
        return None
    since = closes.iloc[day:day + horizon + 1]
    passed = len(since) - 1
    moved = float(since.iloc[-1] / since.iloc[0] - 1)
    if passed < horizon:
        return {"passed": passed, "moved": moved}
    actual = moved if kind == "price" else forecast.yearly_volatility(np.diff(np.log(since.to_numpy())))
    return {"passed": passed, "moved": moved, "actual": actual, "end": since.index[-1].strftime("%Y-%m-%d")}


def group_saved(rows):
    """Saved forecasts of the same stock from the same day together, newest first."""
    groups = defaultdict(list)
    for r in rows:
        groups[r["symbol"], r["start"]].append(r)
    return [{"symbol": s, "start": start, "models": models} for (s, start), models in sorted(groups.items(), key=lambda g: (g[0][1], g[0][0]), reverse=True)]


def as_tests(groups):
    """Finished saved forecasts in the form of past tests, one per stock and model."""
    base_key, found = None, {}
    for g in groups:
        base_key = base_key or first_baseline(g["models"][0]["kind"]).key
        base = next((m["predicted"] for m in g["models"] if m["model"] == base_key), None)
        for m in g["models"]:
            if m["actual"] is None or base is None:
                continue
            row = found.setdefault((m["symbol"], m["model"]), {**m, "days": [], "predicted": [], "actual": [], "base": [], "inside": []})
            row["days"].append(m["end"])
            for part, value in (("predicted", m["predicted"]), ("actual", m["actual"]), ("base", base), ("inside", m["low"] <= m["moved"] <= m["high"])):
                row[part].append(value)
    return [{**row, "in_range": float(np.mean(row["inside"]))} for row in found.values()]


# ------------------------------------------------------------------ web
class Group(BaseModel):
    symbol: str
    kind: str
    horizon: int
    start: str


class ModelRecord:
    def __init__(self, connect_trades):
        self.connect_trades = connect_trades
        self.router = APIRouter()
        self.router.add_api_route("/model_record.js", self.script, methods=["GET"])
        self.router.add_api_route("/api/models/record", self.record, methods=["GET"])
        self.router.add_api_route("/api/models/saved/remove", self.remove, methods=["POST"])
        forecast.finished.append(self.keep)

    def script(self):
        return FileResponse(ROOT / "model_record.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    def connect(self):
        con = self.connect_trades()
        con.execute("CREATE TABLE IF NOT EXISTS model_tests (symbol TEXT, kind TEXT, horizon INTEGER, model TEXT, name TEXT, baseline INTEGER, at REAL, years INTEGER,"
                    "days TEXT, predicted TEXT, actual TEXT, base TEXT, in_range REAL, PRIMARY KEY (symbol, kind, horizon, model))")
        con.execute("CREATE TABLE IF NOT EXISTS saved_forecasts (symbol TEXT, kind TEXT, horizon INTEGER, model TEXT, start TEXT, made REAL, name TEXT, baseline INTEGER,"
                    "price REAL, predicted REAL, low REAL, high REAL, path TEXT, end TEXT, actual REAL, moved REAL, PRIMARY KEY (symbol, kind, horizon, model, start))")
        return con

    def keep(self, result):
        """Called with every finished run of the lab on a stock. A problem here must not cost the person the result."""
        try:
            at = time.time()
            with closing(self.connect()) as con:
                con.execute("BEGIN IMMEDIATE")
                con.executemany(f"INSERT OR REPLACE INTO model_tests VALUES ({', '.join('?' * len(TEST_COLUMNS))})", tests_of(result, at))
                # The first forecast from a day stays, so that it can't be changed afterwards
                con.executemany(f"INSERT OR IGNORE INTO saved_forecasts VALUES ({', '.join('?' * len(SAVED_COLUMNS))})", forecasts_of(result, at))
                con.execute("COMMIT")
        except Exception:
            log.exception("The results for %s couldn't be saved", result.get("symbol"))

    def read(self, con, table, columns, kind, horizon):
        rows = con.execute(f"SELECT {', '.join(columns)} FROM {table} WHERE kind = ? AND horizon = ? ORDER BY rowid", (kind, horizon))
        # A model whose file was removed stays out
        return [row for r in rows if (row := dict(zip(columns, r)))["model"] in forecast.MODELS]

    def check_saved(self, rows):
        """Fills in what happened. Finished ones are saved, so they never need prices again."""
        closes, done = {}, []
        for r in rows:
            r["passed"] = r["horizon"] if r["actual"] is not None else None
            if r["actual"] is not None:
                continue
            if r["symbol"] not in closes:
                try:
                    closes[r["symbol"]] = forecast.load(r["symbol"]).Close
                except forecast.Problem:
                    closes[r["symbol"]] = None
            prices = closes[r["symbol"]]
            found = None if prices is None else outcome(prices, r["start"], r["horizon"], r["kind"])
            if found:
                r.update(found)
                if "actual" in found:
                    done.append((r["end"], r["actual"], r["moved"], *(r[k] for k in KEYS), r["start"]))
        if done:
            with closing(self.connect()) as con:
                con.executemany("UPDATE saved_forecasts SET end = ?, actual = ?, moved = ? WHERE symbol = ? AND kind = ? AND horizon = ? AND model = ? AND start = ?", done)

    def record(self, kind: str = "price", horizon: int = 30):
        """Both kinds of evidence for one kind of forecast."""
        if kind not in ("price", "volatility") or horizon not in forecast.HORIZONS:
            raise HTTPException(400, "Invalid choice")
        with closing(self.connect()) as con:
            tests = self.read(con, "model_tests", TEST_COLUMNS, kind, horizon)
            saved = self.read(con, "saved_forecasts", SAVED_COLUMNS, kind, horizon)
        for row in tests:
            row.update({part: json.loads(row[part]) for part in ("days", "predicted", "actual", "base")})
        self.check_saved(saved)
        for row in saved:
            row["path"] = json.loads(row["path"])
        groups = group_saved(saved)
        live = as_tests(groups)
        rose = [a > 0 for r in tests if r["model"] == first_baseline(kind).key for a in r["actual"]]
        return forecast.clean_numbers({
            "kind": kind, "horizon": horizon, "against": first_baseline(kind).name, "range": RANGE, "min_periods": forecast.MIN_TESTS,
            "tested": {"models": scoreboard(tests, horizon), "stocks": sorted({r["symbol"] for r in tests}), "rose": float(np.mean(rose)) if rose and kind == "price" else None,
                       "from": min((r["days"][0] for r in tests), default=None), "to": max((r["days"][-1] for r in tests), default=None),
                       "at": min((r["at"] for r in tests), default=None)},
            "live": {"models": scoreboard(live, horizon), "groups": groups, "done": sum(g["models"][0]["actual"] is not None for g in groups)},
        })

    def remove(self, group: Group):
        with closing(self.connect()) as con:
            con.execute("DELETE FROM saved_forecasts WHERE symbol = ? AND kind = ? AND horizon = ? AND start = ?", (group.symbol, group.kind, group.horizon, group.start))
        return {}
