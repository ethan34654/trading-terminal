"""Turns today's holdings into one price table, so the forecasting lab can treat the whole portfolio like one stock.

The table says what today's mix would have been worth on each past day. Every day has today's percentages, so the past
swings like the portfolio does now. With today's number of shares instead, stocks that grew a lot would hardly count in
the older years.

Today's percentages come from after the test, which no forecast could have known. That can't be avoided, because the
question is about today's mix. It makes the past growth look better than it could have been, and the page says so.
"""
import numpy as np
import pandas as pd

MOST_MISSING = 0.25          # of the money in stocks. With more than this unmeasured, it would be another portfolio
OLDEST_PRICE = pd.Timedelta(days=10)
VOLUME = 1e6                 # any level will do, because models compare a day's volume with the days before it


def pick(frames, values, last):
    """The stocks whose prices can be used, and why others can't. frames: None for a stock Yahoo had no prices for."""
    used, left_out = {}, {}
    for symbol in values:
        frame = frames.get(symbol)
        if frame is None or frame.empty:
            left_out[symbol] = "Yahoo sent no past prices for it"
        elif last - frame.index[-1] > OLDEST_PRICE:
            left_out[symbol] = "it has no recent prices"
        else:
            used[symbol] = frame
    return used, left_out


def as_one_stock(frames, values, days):
    """The mix as Open, High, Low, Close and Volume by day, ending at what the holdings are worth now.

    frames: price tables by stock. values: today's money in every holding, also those without a table. days: trading days.
    Before a stock has prices, its money counts as if it were spread over the others. The table starts once at most
    MOST_MISSING of the money has to be spread like that. Returns None if that never happens.
    """
    money = pd.Series(values, dtype=float)
    weights = money[list(frames)] / money.sum()
    closes = pd.DataFrame({s: f.Close.reindex(days, method="ffill") for s, f in frames.items()})
    before = closes.shift()
    # On a day without trading, a stock opens and closes where it was
    opens = pd.DataFrame({s: f.Open.reindex(days) for s, f in frames.items()}).fillna(closes)
    traded = pd.DataFrame({s: f.Volume.where(f.Volume > 0).reindex(days, method="ffill") for s, f in frames.items()})

    known = before.notna() * weights
    covered = known.sum(axis=1)
    enough = np.flatnonzero(covered.to_numpy() >= 1 - MOST_MISSING - 1e-9)
    if not len(enough):
        return None
    first = enough[0]    # the first day with a return. The table starts at the close before it
    parts = known.iloc[first:].div(covered.iloc[first:], axis=0)

    def mixed(changes):
        return (changes.iloc[first:].fillna(0) * parts).sum(axis=1).to_numpy()

    growth = np.concatenate([[1], np.cumprod(1 + mixed(closes / before - 1))])
    close = growth / growth[-1] * money.sum()
    open_ = np.concatenate([close[:1], close[:-1] * (1 + mixed(opens / before - 1))])
    volume = VOLUME * np.exp(np.concatenate([[0], np.cumsum(mixed(np.log(traded).diff()))]))
    # The stocks' highs and lows came at different moments, so the day's real high and low of the mix aren't known
    return pd.DataFrame({"Open": open_, "High": np.maximum(open_, close), "Low": np.minimum(open_, close), "Close": close,
                         "Volume": volume}, index=days[first - 1:])


def describe(frames, left_out, values, cash, prices):
    """What the page says about the mix."""
    total = sum(values.values())
    began = {s: f.index[0] for s, f in frames.items() if f.index[0] > prices.index[0] + pd.Timedelta(days=7)}
    return {"value": total, "cash": cash, "left_out": left_out,
            "mix": [[s, values[s] / total] for s in sorted(values, key=lambda s: -values[s])],
            "newer": [[s, began[s].strftime("%Y-%m-%d")] for s in sorted(began, key=began.get)]}
