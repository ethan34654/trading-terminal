"""Market Forecasting Lab: runs several forecasting models on one stock, or on the whole portfolio as if it were one
stock, and tests how right each one would have been.

The test is walk-forward. It stands on a past day, gives each model only what was known then, asks for the next days,
compares that with what happened, and moves on. The tests don't overlap, so each one is new evidence. All models are
tested on the same days, next to baselines that take no skill.

Yahoo's adjusted prices don't leak later dividends or splits into a forecast: those scale all earlier prices alike, and
the models work with changes. Nothing here reads or writes trades.db.

The models are in the folder forecast_models, one file each. Its base.py explains how to add one.
"""
import logging
import re
import time
from datetime import datetime
from pathlib import Path
from threading import Lock, Thread
from uuid import uuid4

import numpy as np
import pandas as pd
import yfinance as yf
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from dcf import treasury_yield
import currencies
from forecast_models import discover
from forecast_models.base import RANGE, YEAR, Past
from forecast_portfolio import as_one_stock, describe, pick
from performance import MARKET_TIME
from suggest import RETRY_SECONDS

ROOT = Path(__file__).parent
HORIZONS = (5, 30, 90)
TEST_YEARS = (2, 5, 10)
MOST_MODELS = 5          # as many as the chart has colors for
MIN_TESTS = 20           # with fewer, a difference between two models says more about luck
CLEAR_T = 2.0            # t statistic from which a difference counts as clear, about 95% certain
RATE = "^TNX"            # 10-year US Treasury yield, the app's safe rate
MARKET = "SPY"           # its days are the trading days of a portfolio
PORTFOLIO = "Your portfolio"
KEEP_RUNS = 10
ABANDONED_SECONDS = 180  # a page asks for progress all the time. One in the background may do so once a minute
MODELS, REPORTS = discover()
MISSING_PACKAGE = "it needs a package that isn't installed. Close the app and start it again with start.bat"

log = logging.getLogger("uvicorn.error")
kept = {}                # ticker -> (last finished day, prices, currency)
failed = {}              # ticker -> time
loading = Lock()


class Problem(Exception):
    """Something the person should read."""


class Cancelled(Exception):
    pass


# ------------------------------------------------------------------ past prices
def finished_day():
    """The newest day whose closing price is final. Today's price can still change until the market has closed."""
    now = datetime.now(MARKET_TIME)
    return pd.Timestamp(now.date()) - pd.Timedelta(days=1 if now.hour < 17 else 0)


def load_with_currency(symbol):
    last = finished_day()
    with loading:
        if symbol in kept and kept[symbol][0] == last:
            return kept[symbol][1:]
        if time.time() - failed.get(symbol, 0) < RETRY_SECONDS:
            raise Problem(f"Yahoo didn't send prices for {symbol}. Try again in 15 minutes.")
        try:
            ticker = yf.Ticker(symbol)
            start = last - pd.DateOffset(years=max(TEST_YEARS) + 5)    # models train on the years before the test
            data = ticker.history(start=start.strftime("%Y-%m-%d"), auto_adjust=True)
            if data.empty:
                raise Problem(f"No prices found for {symbol}.")
            data = data[["Open", "High", "Low", "Close", "Volume"]].dropna()
            data.index = data.index.tz_localize(None).normalize()
            data = data[(data.index <= last) & (data[["Open", "High", "Low", "Close"]] > 0).all(axis=1)]
            currency = ticker.history_metadata["currency"]
        except Problem:
            raise
        except Exception:
            failed[symbol] = time.time()
            raise Problem(f"Yahoo didn't send prices for {symbol}. Try again in 15 minutes.")
        kept[symbol] = (last, data, currency)
        return data, currency


def load(symbol):
    """Daily prices up to the last finished day, adjusted for splits and dividends."""
    return load_with_currency(symbol)[0].copy()


def load_stock(symbol):
    data, currency = load_with_currency(symbol)
    if currency != "USD":
        raise Problem("Only USD stocks are supported for now.")
    if data.empty or finished_day() - data.index[-1] > pd.Timedelta(days=10):
        raise Problem(f"{symbol} has no recent prices.")
    return data.copy()


def load_portfolio(account, progress):
    """Today's holdings as the prices of one stock, and what the page says about them. account: app.py's portfolio."""
    values = {h["symbol"]: float(h["value"]) for h in account["holdings"]}
    days, frames = load(MARKET).index, {}
    for symbol in values:
        progress(0, 1, "")    # so a run that was stopped doesn't download the rest
        try:
            frame, unit = load_with_currency(symbol)
            source = currencies.learn(symbol, unit)[0]
            if source != account["currency"] and not frame.empty:
                columns = ["Open", "High", "Low", "Close"]
                frame = frame.assign(**frame[columns].mul(currencies.daily_rates(frame.index, source, account["currency"]), axis=0))
            frames[symbol] = frame.copy()
        except (Problem, HTTPException):
            pass    # it is listed as left out
    frames, left_out = pick(frames, values, days[-1])
    prices = as_one_stock(frames, values, days) if frames else None
    if prices is None:
        why = "; ".join(f"{s}, because {reason}" for s, reason in left_out.items())
        raise Problem("Too much of your money is in stocks without enough past prices" + (f": {why}." if why else "."))
    return prices, describe(frames, left_out, values, float(account["cash"]), prices)


# ------------------------------------------------------------------ walk-forward test
def on_same_days(frames, days):
    """Other tickers on the stock's trading days. A day without a price keeps the last one before it, never a later one."""
    return {symbol: frame.reindex(days, method="ffill") for symbol, frame in frames.items()}


def past_until(model, prices, extra, day):
    """What model may see at the close of row day. A copy, so nothing after it can be reached through it."""
    rows = slice(max(0, day + 1 - model.train_days), day + 1)
    return Past(prices.iloc[rows].copy(), {s: extra[s].iloc[rows].copy() for s in model.extra})


def test_days(count, first, horizon):
    """The rows to forecast from: one horizon apart, the last one with just enough days after it to check."""
    return list(range(count - 1 - horizon, first - 1, -horizon))[::-1]


def checked(forecast, horizon):
    for part in (forecast.center, forecast.low, forecast.high):
        if np.shape(part) != (horizon,) or not np.isfinite(part).all():
            raise ValueError("it gave no usable forecast")
    return forecast


def walk_forward(model, prices, extra, days, horizon, step=lambda: None):
    """The model's forecast from each of days, always from what was known by then. step is called after each one."""
    forecasts, fitted, fitted_on = [], None, None
    for day in days:
        past = past_until(model, prices, extra, day)
        if fitted_on is None or day - fitted_on >= model.refit_days:
            fitted, fitted_on = model.fit(past, horizon), day
        forecasts.append(checked(model.forecast(fitted, past, horizon), horizon))
        step()
    return forecasts


# ------------------------------------------------------------------ scores
def yearly_volatility(daily):
    """From daily moves or expected daily moves."""
    return float(np.sqrt(np.mean(np.square(daily)) * YEAR))


def sharpe(daily, safe):
    """Yearly Sharpe ratio, or None for something that never moved. daily and safe: returns per day."""
    more = np.asarray(daily) - safe
    return float(more.mean() / more.std(ddof=1) * np.sqrt(YEAR)) if len(more) > 1 and more.std(ddof=1) > 1e-12 else None


def follow(up, days, horizon, prices, safe):
    """Daily returns of owning the stock only while the forecast says it rises. Cash earns the safe rate.

    A forecast uses a day's close, so its trade happens at the next day's open.
    """
    opens, closes = prices.Open.to_numpy(), prices.Close.to_numpy()
    daily, owned = [], False
    for day, own in zip(days, up):
        for row in range(day + 1, day + 1 + horizon):
            if own:
                daily.append(closes[row] / (closes[row - 1] if owned else opens[row]) - 1)
            else:
                daily.append(opens[row] / closes[row - 1] - 1 if owned else safe[row])
            owned = own
    return np.array(daily)


def against(errors, baseline):
    """Whether the errors are clearly smaller than the baseline's, by a paired t test on the same days."""
    if len(errors) < MIN_TESTS:
        return "few"
    gap = np.asarray(baseline) - np.asarray(errors)
    spread = gap.std(ddof=1) / np.sqrt(len(gap))
    if spread < 1e-12 or abs(gap.mean() / spread) < CLEAR_T:
        return "close"
    return "better" if gap.mean() > 0 else "worse"


def score(kind, forecasts, days, horizon, prices, safe):
    """How right the forecasts were, and each one next to what happened."""
    log_prices = np.log(prices.Close.to_numpy())
    moved = np.array([log_prices[d + horizon] - log_prices[d] for d in days])
    in_range = np.array([f.low[-1] <= m <= f.high[-1] for f, m in zip(forecasts, moved)])
    if kind == "price":
        predicted, actual = np.expm1([f.center[-1] for f in forecasts]), np.expm1(moved)
        told, happened = predicted, actual
    else:
        returns = np.diff(log_prices, prepend=np.nan)
        predicted = np.array([yearly_volatility(f.daily_sd) for f in forecasts])
        actual = np.array([yearly_volatility(returns[d + 1:d + 1 + horizon]) for d in days])
        recent = np.array([yearly_volatility(returns[d + 1 - max(horizon, 21):d + 1]) for d in days])
        told, happened = predicted - recent, actual - recent
    says = np.abs(told) > 1e-9    # "no change" doesn't point up or down
    errors = predicted - actual
    result = {
        "mae": float(np.abs(errors).mean()), "rmse": float(np.sqrt((errors ** 2).mean())),
        "direction": float(np.mean((told > 0)[says] == (happened > 0)[says])) if says.any() else None,
        "in_range": float(in_range.mean()), "predicted": predicted.tolist(), "actual": actual.tolist(),
    }
    if kind == "price":
        result["low"], result["high"] = (np.expm1([getattr(f, side)[-1] for f in forecasts]).tolist() for side in ("low", "high"))
        rows = np.concatenate([np.arange(d + 1, d + 1 + horizon) for d in days])
        result["sharpe"] = sharpe(follow(told > 1e-9, days, horizon, prices, safe), safe[rows])
        result["bought"] = float(np.mean(told > 1e-9))
    return result


def safe_rates(days):
    """The safe return of each day, from the Treasury yield at that time."""
    try:
        yields = load(RATE).Close.reindex(days, method="ffill").bfill() / 100
    except Problem:
        yields = pd.Series(treasury_yield()[0], index=days)
    return yields.to_numpy() / YEAR


def compare(symbol, kind, horizon, years, keys, prices, extra, safe, progress=lambda done, total, name: None):
    """Today's forecast and the test of each chosen model and of the baselines."""
    chosen = [m for m in MODELS.values() if m.kind == kind and (m.baseline or m.key in keys)]
    since = prices.index[-1] - pd.DateOffset(years=years)
    needed = max(m.min_days for m in chosen) - 1
    wanted = int(np.searchsorted(prices.index, since))
    days = test_days(len(prices), max(needed, wanted), horizon)
    if len(days) < 2:
        raise Problem(f"{symbol} has {len(prices):,} days of prices, too few to train these models and then test them {horizon} days ahead.")
    total, done, results, errors = len(chosen) * (len(days) + 1), 0, [], {}
    for model in chosen:
        started = done

        def step():
            nonlocal done
            done += 1
            progress(done, total, model.name)

        progress(done, total, model.name)
        try:
            missing = [s for s in model.extra if s not in extra]
            if missing:
                raise Problem(f"Yahoo didn't send prices for {', '.join(missing)}")
            forecasts = walk_forward(model, prices, extra, days, horizon, step)
            today = walk_forward(model, prices, extra, [len(prices) - 1], horizon, step)[0]
            scores = score(kind, forecasts, days, horizon, prices, safe)
        except Cancelled:
            raise
        except Exception as e:
            if model.baseline:
                raise
            if not isinstance(e, (Problem, ValueError, ImportError)):
                log.exception("Forecast model %s failed on %s", model.key, symbol)
            errors[model.name] = (MISSING_PACKAGE if isinstance(e, ImportError) else str(e) if isinstance(e, (Problem, ValueError))
                                  else "something went wrong in it").rstrip(".")
            done = started + len(days) + 1
            continue
        close = float(prices.Close.iloc[-1])
        results.append({
            "key": model.key, "name": model.name, "baseline": model.baseline, "note": today.note,
            "path": {part: (close * np.exp(getattr(today, part))).tolist() for part in ("center", "low", "high")},
            "volatility": None if today.daily_sd is None else (today.daily_sd * np.sqrt(YEAR)).tolist(),
            "expected_volatility": None if today.daily_sd is None else yearly_volatility(today.daily_sd), "test": scores,
        })
    base = results[[r["baseline"] for r in results].index(True)]
    base_errors = np.abs(np.subtract(base["test"]["predicted"], base["test"]["actual"]))
    for r in results:
        r["against"] = None if r is base else against(np.abs(np.subtract(r["test"]["predicted"], r["test"]["actual"])), base_errors)
    shown = prices.iloc[-max(120, 2 * horizon):]
    returns = np.log(prices.Close).diff()
    stamp = lambda index: [d.strftime("%Y-%m-%d") for d in index]
    rows = np.concatenate([np.arange(d + 1, d + 1 + horizon) for d in days])
    actual = np.array(base["test"]["actual"])
    return {
        "symbol": symbol, "kind": kind, "horizon": horizon, "years": years, "range": RANGE, "min_tests": MIN_TESTS,
        "against": base["name"], "errors": errors, "late": bool(needed > wanted),
        "history": {"dates": stamp(shown.index), "closes": shown.Close.tolist(),
                    "volatility": (returns.pow(2).rolling(21).mean() * YEAR).pow(0.5).iloc[-len(shown):].tolist()},
        "tests": {"count": len(days), "from": stamp(prices.index[[days[0]]])[0], "to": stamp(prices.index[[days[-1] + horizon]])[0],
                  "days": stamp(prices.index[[d + horizon for d in days]]), "rose": float(np.mean(actual > 0)) if kind == "price" else None,
                  "holding_sharpe": sharpe(prices.Close.pct_change().to_numpy()[rows], safe[rows])},
        "models": sorted(results, key=lambda r: r["test"]["mae"]),
    }


# ------------------------------------------------------------------ runs
# A run can take minutes, so it works in the background and the page asks how far it is. One at a time, or they would
# slow each other and the rest of the app down.
runs = {}
working = Lock()
finished = []            # called with each result for a stock. model_record.py keeps them


def work(run, ask, account=None):
    """account: app.py's portfolio, to forecast that instead of a stock."""
    def progress(done, total, name):
        if run["cancelled"] or time.time() - run["asked"] > ABANDONED_SECONDS:
            raise Cancelled
        run["progress"] = {"part": done / total, "name": name}

    with working:
        try:
            progress(0, 1, "")
            name, held = ask.symbol, None
            if account:
                name = PORTFOLIO
                prices, held = load_portfolio(account, progress)
            else:
                prices = load_stock(ask.symbol)
            wanted = {s for key in ask.models for s in MODELS[key].extra}
            extra = {}
            for symbol in wanted:
                try:
                    extra[symbol] = load(symbol)
                except Problem:
                    pass    # only the models that need it fail
            found = compare(name, ask.kind, ask.horizon, ask.years, set(ask.models), prices,
                            on_same_days(extra, prices.index), safe_rates(prices.index), progress)
            result = clean_numbers({**found, "portfolio": held})
            if not account:
                for tell in finished:
                    tell(result)
            run["result"] = result
        except Cancelled:
            run["error"] = "Stopped."
        except Problem as e:
            run["error"] = str(e)
        except Exception:
            log.exception("The forecast run for %s failed", PORTFOLIO if account else ask.symbol)
            run["error"] = "Something went wrong while running the models. The terminal window shows the details."


def clean_numbers(value):
    """Plain Python numbers, with None for what isn't one, because JSON has no word for it."""
    if isinstance(value, dict):
        return {k: clean_numbers(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, np.ndarray)):
        return [clean_numbers(v) for v in value]
    if isinstance(value, np.generic):
        value = value.item()
    return None if isinstance(value, float) and not np.isfinite(value) else value


# ------------------------------------------------------------------ web
class Ask(BaseModel):
    symbol: str = ""
    portfolio: bool = False    # today's holdings together, instead of symbol
    kind: str
    horizon: int
    years: int
    models: list[str]


def report_values(report, sent, clean):
    """The person's inputs, checked against what the report asks for."""
    values = {}
    for box in report.inputs:
        text = str(sent.get(box["name"], box.get("value", ""))).strip()
        if box["type"] == "ticker":
            values[box["name"]] = clean(text)
        elif box["type"] == "tickers":
            values[box["name"]] = list(dict.fromkeys(clean(s) for s in re.split(r"[,\s]+", text) if s))
            if not values[box["name"]]:
                raise HTTPException(400, f"Fill in {box['label']}")
        elif box["type"] == "select":
            if text not in [value for value, _ in box["options"]]:
                raise HTTPException(400, f"Pick one of the choices for {box['label']}")
            values[box["name"]] = text
        else:
            try:
                number = float(text)
            except ValueError:
                raise HTTPException(400, f"{box['label']} has to be a number")
            if not box.get("min", -1e15) <= number <= box.get("max", 1e15):
                raise HTTPException(400, f"{box['label']} is out of range")
            values[box["name"]] = number
    return values


def forecast_router(clean, portfolio):
    """clean and portfolio: app.py's ticker check and account, passed in because app.py imports this file."""
    router = APIRouter()

    @router.get("/forecast.js")
    def script():
        return FileResponse(ROOT / "forecast.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/forecast/models")
    def models():
        def about(item, *fields):
            return {field: getattr(item, field) for field in ("key", "name", "category", "about", *fields)}
        return {"most": MOST_MODELS, "models": [about(m, "kind", "assumes", "baseline", "checked") for m in MODELS.values()],
                "reports": [about(r, "inputs") for r in REPORTS.values()]}

    @router.post("/api/forecast/runs")
    def start(ask: Ask):
        if not ask.portfolio:
            ask.symbol = clean(ask.symbol)
        if ask.kind not in ("price", "volatility") or ask.horizon not in HORIZONS or ask.years not in TEST_YEARS:
            raise HTTPException(400, "Invalid choice")
        ask.models = list(dict.fromkeys(ask.models))
        if any(key not in MODELS or MODELS[key].kind != ask.kind or MODELS[key].baseline for key in ask.models):
            raise HTTPException(400, "Unknown model")
        if not 1 <= len(ask.models) <= MOST_MODELS:
            raise HTTPException(400, f"Pick 1 to {MOST_MODELS} models")
        account = portfolio() if ask.portfolio else None
        if account and not account["holdings"]:
            raise HTTPException(400, "You don't own any stocks, so there is nothing to forecast yet. Buy one first.")
        key = uuid4().hex
        while len(runs) >= KEEP_RUNS:
            runs.pop(next(iter(runs)))["cancelled"] = True
        runs[key] = {"progress": {"part": 0, "name": ""}, "result": None, "error": None, "cancelled": False, "asked": time.time()}
        Thread(target=work, args=(runs[key], ask, account), daemon=True).start()    # daemon, so Ctrl+C doesn't wait for it
        return {"id": key}

    @router.get("/api/forecast/runs/{key}")
    def look(key: str):
        run = runs.get(key)
        if not run:
            raise HTTPException(404, "This run is gone, because the app restarted. Run it again.")
        run["asked"] = time.time()
        return {part: run[part] for part in ("progress", "result", "error")}

    @router.delete("/api/forecast/runs/{key}")
    def stop(key: str):
        run = runs.pop(key, None)
        if run:
            run["cancelled"] = True
        return {}

    @router.post("/api/forecast/reports/{key}")
    def report(key: str, sent: dict):
        if key not in REPORTS:
            raise HTTPException(404, "Unknown tool")
        values = report_values(REPORTS[key], sent, clean)
        try:
            return clean_numbers(REPORTS[key].run(load, values))
        except (Problem, ValueError) as e:
            raise HTTPException(400, str(e))
        except ImportError:
            raise HTTPException(500, f"This tool can't run, because {MISSING_PACKAGE}.")
        except Exception:
            log.exception("Forecast report %s failed", key)
            raise HTTPException(500, "Something went wrong in this tool. The terminal window shows the details.")

    return router
