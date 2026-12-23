"""Tests a strategy on past prices, with the same signals, limits and costs as the live engine.

Two results come out, and both are only about the past:
- With your settings over the whole period. If you tried several settings and kept the best, this one flatters.
- Walk-forward: every year uses the settings that did best in the two years before it, so none of them was picked with
  knowledge of the year it is judged on. This is the fairer one.

A signal uses the closes up to a day and trades at the next day's open. A stop-loss is checked against the day's low, at the
open if that was already lower. If a day reached both the stop-loss and the take-profit, the stop-loss counts.
"""
import numpy as np
import pandas as pd

from backtest import yearly
from benchmarks import summary
from forecast import MARKET, MIN_TESTS, MODELS, against, load, on_same_days, past_until

from . import risk
from .strategies import KINDS, as_days, told_by, together

YEARS = (2, 5, 10)
TRAIN_YEARS = 2
START = 25_000
CHECK_DAYS = 5           # forecasts are made once a week


class Prices:
    """Everything a test needs, as tables with one row per trading day of the market."""
    def __init__(self, frames, market):
        self.days = market.index
        self.symbols = list(frames)
        self.closes = together(frames, self.days)
        table = lambda name: pd.DataFrame({s: f[name].reindex(self.days) for s, f in frames.items()}).to_numpy()
        self.open, self.high, self.low = table("Open"), table("High"), table("Low")    # empty on a day without trades
        self.close = self.closes.to_numpy()
        self.market = market.Close.to_numpy()
        self.names = as_days(self.days)


def simulate(kind, ready, settings, prices, first, last, limits, size, sector_of, start=START):
    """Trades from the open of row first to the close of row last. size: percent of the account per trade.

    ready: the kind's indicators for the same rows. Returns the account's value at
    each close, starting with the money, the finished trades, the open ones, and the average part that was in stocks.
    """
    column = {s: i for i, s in enumerate(prices.symbols)}
    cash, held, values, trades, used, cooling, parts = start, {}, [start], [], set(), {}, []
    stop_at, profit_at = settings.get("stop_loss", 0), settings.get("take_profit", 0)
    worth = lambda table, row: sum(h["qty"] * (table[row, column[s]] if np.isfinite(table[row, column[s]]) else prices.close[row - 1, column[s]]) for s, h in held.items())

    def sell(symbol, price, row, why):
        nonlocal cash
        h = held.pop(symbol)
        got, _ = risk.fill("sell", price, h["qty"], limits)
        cash += got * h["qty"]
        trades.append({"symbol": symbol, "bought": h["day"], "sold": prices.names[row], "qty": h["qty"], "paid": h["paid"], "got": got,
                       "profit": (got - h["paid"]) * h["qty"], "return": got / h["paid"] - 1, "why": why})

    for row in range(first, last + 1):
        signals, done = kind.decide(ready, row - 1, held), 0
        for s in signals:
            price = prices.open[row, column[s.symbol]]
            if s.action == "sell" and s.symbol in held and np.isfinite(price):
                sell(s.symbol, price, row, s.why)
                done += 1
        buys = [s for s in signals if s.action == "buy" and s.symbol not in held and (s.symbol, s.event) not in used and cooling.get(s.symbol, -1) < row]
        if buys:
            invested = worth(prices.open, row)
            equity = cash + invested
            for s in buys:
                price = prices.open[row, column[s.symbol]]
                if not np.isfinite(price):
                    continue
                qty = risk.shares_for(equity, size, price, limits)
                if not qty:
                    continue
                paid, _ = risk.fill("buy", price, qty, limits)
                at_open = {h: held[h]["qty"] * (prices.open[row, column[h]] if np.isfinite(prices.open[row, column[h]]) else prices.close[row - 1, column[h]]) for h in held}
                now = risk.Snapshot(equity, cash, at_open, done, max(0, 1 - equity / values[-1]))
                if risk.check_buy(limits, now, s.symbol, paid * qty, sector_of):
                    continue
                cash -= paid * qty
                held[s.symbol] = {"qty": qty, "paid": paid, "day": prices.names[row]}
                used.add((s.symbol, s.event))
                done += 1
        for symbol in list(held):
            low, high, opened = (t[row, column[symbol]] for t in (prices.low, prices.high, prices.open))
            stop, profit = risk.exit_levels(held[symbol]["paid"], limits, stop_at, profit_at)
            if stop and low <= stop:
                sell(symbol, min(opened, stop), row, "stop-loss")
                cooling[symbol] = row + limits.cooldown
            elif profit and high >= profit:
                sell(symbol, max(opened, profit), row, "take-profit")
        values.append(cash + worth(prices.close, row))
        parts.append(1 - cash / values[-1])
    open_now = [{"symbol": s, "bought": h["day"], "return": prices.close[last, column[s]] / h["paid"] - 1} for s, h in held.items()]
    return np.array(values), trades, open_now, float(np.mean(parts))


def trade_facts(trades):
    """Win rate and average profit of finished trades."""
    profits = np.array([t["profit"] for t in trades], dtype=float)
    wins, losses = profits[profits > 0], profits[profits <= 0]
    mean = lambda x: float(x.mean()) if len(x) else None
    return {"trades": len(trades), "win_rate": float(np.mean(profits > 0)) if len(profits) else None, "average": mean(profits),
            "average_win": mean(wins), "average_loss": mean(losses), "average_return": mean(np.array([t["return"] for t in trades], dtype=float))}


def measured(values, prices, first, last, risk_free):
    """The figures of one line. Its values start at the close before row first."""
    market = prices.market[first - 1:last + 1]
    row = summary(values, market[1:] / market[:-1] - 1, risk_free)
    return {**row, "final": float(values[-1]), "yearly": yearly(values[-1] / values[0], prices.names[first - 1], prices.names[last])}


def make_forecasts(model, horizon, prices, frames, extra, rows, tell):
    """{(row, symbol): (expected return, chance of a rise)} and what happened after them, for each weekly row."""
    found, checks = {}, []
    for n, symbol in enumerate(prices.symbols):
        frame = frames[symbol]
        others = on_same_days(extra, frame.index)
        fitted = fitted_on = None
        logs = np.log(frame.Close.to_numpy())
        for k, row in enumerate(rows):
            tell((n + k / len(rows)) / len(prices.symbols), symbol)
            at = frame.index.searchsorted(prices.days[row], side="right") - 1
            if at < model.min_days or frame.index[at] != prices.days[row]:
                continue
            past = past_until(model, frame, others, at)
            if fitted_on is None or at - fitted_on >= model.refit_days:
                try:
                    fitted, fitted_on = model.fit(past, horizon), at
                except ValueError as e:
                    found[row, symbol] = f"the model couldn't be trained: {e}"
                    continue
            rise, chance = told_by(model.forecast(fitted, past, horizon))
            found[row, symbol] = rise, chance
            if at + horizon < len(logs):
                checks.append((row, rise, float(np.expm1(logs[at + horizon] - logs[at]))))
    return found, checks


def against_same_price(checks, horizon):
    """Whether the forecasts were closer than guessing "the price stays the same".

    Stocks move together, so all forecasts of one day are averaged into one test, and only days a full horizon apart count.
    """
    days = {}
    for row, told, happened in checks:
        days.setdefault(row, []).append((abs(told - happened), abs(happened)))
    picked, last = [], -10 ** 9
    for row in sorted(days):
        if row - last >= horizon:
            picked.append(np.mean(days[row], axis=0))
            last = row
    if not picked:
        return None
    errors, same = np.array(picked).T
    return {"tests": len(picked), "least": MIN_TESTS, "error": float(errors.mean()), "same": float(same.mean()), "verdict": against(errors, same)}


def test(kind_key, settings, symbols, size, limits, years, frames, market, sector_of, risk_free, tell=lambda part, name: None):
    """frames: {symbol: daily prices}, adjusted for splits and dividends. tell(part done, what) is called often, and may stop the test by raising."""
    kind = KINDS[kind_key]
    prices = Prices({s: frames[s] for s in symbols if s in frames}, market)
    ends = len(prices.days) - 1
    wanted = int(np.searchsorted(prices.days, prices.days[-1] - pd.DateOffset(years=years)))
    train = TRAIN_YEARS * 252
    grid = [{**settings, **choice} for choice in kind.grid]
    if settings not in grid:
        grid.insert(0, settings)
    warm_up = max(kind.days_needed(g) for g in grid)
    has = np.isfinite(prices.close).sum(axis=1)
    listed = int(np.argmax(has >= min(2, has[-1])))          # rows before it have too few of the stocks
    if kind_key == "forecast":
        warm_up = MODELS[settings["model"]].min_days + CHECK_DAYS
    first = max(wanted, listed + warm_up + train + 1)
    if ends - first < 120:
        raise ValueError("These stocks have too few past prices for this strategy. It needs about three years of them, or more for a forecasting model")

    checks = None
    extra_parts = {}
    if kind_key == "forecast":
        model = MODELS[settings["model"]]
        starts, _ = kind.rows(prices.closes)
        rows = [r for r in sorted(set(starts[first - train - CHECK_DAYS:ends + 1])) if r > 0]
        others = {}
        for name in model.extra:
            others[name] = load(name)
        forecasts, checks = make_forecasts(model, settings["horizon"], prices, frames, others, rows, lambda part, name: tell(part * 0.9, f"forecasts for {name}"))
        extra_parts["forecasts"] = forecasts
        if not any(isinstance(v, tuple) for v in forecasts.values()):
            raise ValueError("The model gave no forecasts for these stocks")

    ready = [kind.prepare(g, prices.closes, **extra_parts) for g in grid]
    begun = 0.9 if kind_key == "forecast" else 0
    run = lambda n, a, b, money=START: simulate(kind, ready[n], grid[n], prices, a, b, limits, size, sector_of, money)

    values, trades, still_open, invested = run(grid.index(settings), first, ends)

    # Walk-forward: a year at a time, each with the settings that did best in the two years before it
    walked, walk_trades, periods, walk_parts = [START], [], [], []
    count = max(1, round((ends - first + 1) / 252))
    edges = np.linspace(first, ends + 1, count + 1).astype(int)
    for n, (a, b) in enumerate(zip(edges, edges[1:] - 1)):
        tried = []
        for g in range(len(grid)):
            tell(begun + (1 - begun) * (n + g / len(grid)) / count, "the walk-forward years")
            before, *_ = run(g, a - train, a - 1)
            moves = before[1:] / before[:-1] - 1
            tried.append(moves.mean() / moves.std() if moves.std() > 1e-9 else 0.0)
        best = int(np.argmax(tried))
        part, done, _, used = run(best, a, b, walked[-1])
        periods.append({"from": prices.names[a], "to": prices.names[b], "settings": {k: grid[best][k] for k in kind.grid[0]},
                        "return": float(part[-1] / part[0] - 1), "market": float(prices.market[b] / prices.market[a - 1] - 1)})
        walked.extend(part[1:])
        walk_trades += done
        walk_parts.append(used)

    # The same money in all of the stocks from the start, and in the market
    there = np.isfinite(prices.close[first - 1])
    grown = prices.close[first - 1:ends + 1][:, there] / prices.close[first - 1][there]
    lines = {"yours": values, "walk": np.array(walked), "stocks": START * grown.mean(axis=1), "market": START * prices.market[first - 1:ends + 1] / prices.market[first - 1]}
    return {
        "kind": kind_key, "settings": settings, "symbols": prices.symbols, "years": years, "start": START, "size": size,
        "from": prices.names[first - 1], "to": prices.names[ends], "late": first > wanted, "times": prices.names[first - 1:ends + 1],
        "lines": {name: line.tolist() for name, line in lines.items()},
        "rows": {name: measured(line, prices, first, ends, risk_free) for name, line in lines.items()},
        "facts": {"yours": {**trade_facts(trades), "invested": invested}, "walk": {**trade_facts(walk_trades), "invested": float(np.mean(walk_parts))}}, "periods": periods, "grid": len(grid),
        "trades": trades[-50:][::-1], "open": still_open, "limits": limits.model_dump(),
        "forecasts": against_same_price(checks, settings["horizon"]) if checks is not None else None,
    }


test.__test__ = False    # not a unit test
