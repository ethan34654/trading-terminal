"""Short positions, options, single bonds and other currencies in the risk tools, next to the shares you own.

Each position becomes a row like that of a stock. Its value is how much it moves with: below zero for a short position, and
for an option the shares that it moves like now, which is its delta. The rows then go through the same code as the stocks. The parts
are of the whole account, because short positions and options have no amount of money in them that says how large they are.

An option doesn't move in a straight line. Where large losses matter (value at risk and the stress test), it is priced again for every
move, at the volatility that today's price implies.

Free data has no past prices of single bonds. So a bond's past moves are worked out from what its government's yields did on
each day, with its own duration. Of a bond that isn't a government's, the extra yield changes by the same percentage as that
of Moody's Baa companies, so a risky bond moves more (duration times spread, Ben Dor and others, 2007).
"""
from datetime import date

import numpy as np
import pandas as pd

from backend.bonds import bond_math
from backend.bonds import bond_rates
from backend.common import currencies
from backend.forecast.forecast_models.options import implied_volatility, option_price
from backend.portfolio import portfolios

SHORT, OPTION, BOND, MONEY = "Short positions", "Options", "Single bonds", "Other currencies"
KINDS = (SHORT, OPTION, BOND, MONEY)
YEAR = 252                 # trading days
RATE = 0.04                # a year, for options. The same as in positions.py
USUAL_VOLATILITY = 0.4     # when a price implies none
CALM = 0.05                # for an option that costs no more than using it now would bring in
GRID = np.concatenate([np.linspace(-0.999, 0, 200), np.linspace(0.005, 1, 200), np.linspace(1.05, 9, 80)])    # moves of a stock at which an option is priced. Between them is a straight line
SPREAD = "BAA10Y"          # Moody's Baa companies over the 10-year Treasury, since 1986
SAFE = ("treasury", "tips")    # they pay nothing on top of their curve
GAP_DAYS = 10              # a yield that was missing for longer starts anew

rates = None               # bond_rates.Rates, set by app.py


def setup(connect):
    global rates
    rates = bond_rates.Rates(connect)


def others(holdings):
    return [h for h in holdings if h.get("kind")]


def shares(holdings):
    return [h for h in holdings if not h.get("kind")]


# ------------------------------------------------------------------ what you hold
def everything(now):
    """app.py's portfolio, with the other positions behind the shares in holdings. For tools that ask others() about them."""
    return {**now, "holdings": [*now["holdings"], *rows(now)]}


def rows(now):
    own, found = now.get("currency"), []
    for p in now.get("shorts", ()):
        found.append({"symbol": f"{p['symbol']} short", "kind": SHORT, "of": p["symbol"], "value": p["value"], "worth": p["value"], "units": p["qty"]})
    if now.get("options"):
        dollar = currencies.rate("USD", own)
        found += [row for p in now["options"] if (row := option_row(p, dollar))]
    if now.get("bonds"):
        names = [b["name"] for b in now["bonds"]]
        curves, spread = bond_history()
        found += [bond_row(b, b["name"] if names.count(b["name"]) == 1 else f"{b['name']} ({b['id']})", curves, spread) for b in now["bonds"]]
    for m in now.get("currencies", ()):
        found.append({"symbol": f"{m['name']} cash", "kind": MONEY, "currency": m["currency"], "value": m["value"], "worth": m["value"], "units": m["amount"]})
    return [r for r in found if abs(r["value"]) > 1e-9]


def option_row(p, dollar):
    """dollar: what a US dollar is worth in the portfolio's currency. None for an option that ended or whose stock has no price."""
    if p["over"] or p["stock"] <= 0:
        return None
    stock, price, years = p["stock"] / dollar, p["price"] / dollar, max(p["days"], 0.5) / 365
    volatility = implied_volatility(p["kind"], price, stock, p["strike"], years, RATE) if price > 0 else None
    if volatility is None:
        volatility = CALM if price <= max(stock - p["strike"] if p["kind"] == "call" else p["strike"] - stock, 0) + 0.01 else USUAL_VOLATILITY
    row = {"symbol": p["name"], "kind": OPTION, "of": p["symbol"], "type": p["kind"], "strike": p["strike"], "years": years, "volatility": volatility,
           "stock": stock, "shares": p["contracts"] * 100, "dollar": dollar, "worth": p["value"], "units": p["contracts"]}
    step = 0.001
    delta = (model(row, np.array([1 + step])) - model(row, np.array([1 - step])))[0] / (2 * step * stock)
    return {**row, "value": float(delta * stock * row["shares"] * dollar), "table": {}}


def model(row, times, days=0):
    """An option's price in US dollars after the stock was multiplied by times and some trading days went by."""
    return np.asarray(option_price(row["type"], row["stock"] * np.maximum(times, 1e-6), row["strike"], max(row["years"] - days / YEAR, 0), RATE, row["volatility"]))


def option_gain(row, stock, dollar=0.0, days=0):
    """What an option you hold or sold gains when its stock moves by a part and the US dollar by another, in the portfolio's currency."""
    if days not in row["table"]:
        now = row["worth"] / row["shares"] / row["dollar"]
        # The model's change is added to the real price, because the two can differ. An option is never worth less than nothing
        row["table"][days] = np.maximum(now + model(row, 1 + GRID, days) - model(row, np.array([1.0]))[0], 0)
    after = np.interp(stock, GRID, row["table"][days])
    return row["shares"] * row["dollar"] * after * (1 + np.asarray(dollar)) - row["worth"]


# ------------------------------------------------------------------ bonds
def bond_history():
    """(yield curves, Moody's spread as rows of [day, points]). Empty where a source doesn't answer."""
    curves, _ = rates.curves(("us", "ca", "real"))
    found, _ = rates.get("spreads", {SPREAD: lambda: bond_rates.fred(SPREAD)})
    return curves, found.get(SPREAD) or []


def curve_of(b):
    return "real" if b["kind"] == "tips" else "ca" if b["currency"] == "CAD" else "us"


def bond_row(b, name, curves, spread):
    """b: positions.py's row of a bond."""
    today, maturity = date.today(), date.fromisoformat(b["maturity"])
    row = {"symbol": name, "kind": BOND, "currency": b["currency"], "value": b["value"], "worth": b["value"], "units": b["face"], "yield": 0.0, "daily": None, "why": None, "curves": curves, "spread": spread}
    try:
        paid = bond_math.flows(b["coupon"], maturity, today)
        rate = bond_math.yield_at(paid, b["price"])
    except ValueError:
        paid = rate = None
    if rate is None:
        return {**row, "why": "its price fits no yield"}
    curve = curve_of(b)
    if curve not in curves:
        return {**row, "yield": rate, "why": "past yields aren't available right now"}
    years = (maturity - today).days / 365.25
    base = bond_rates.on_curve(bond_rates.curve_on(curves[curve], curves[curve]["days"][-1]), years)
    extra = 0.0 if b["kind"] in SAFE or base is None else max(rate - base, 0.0)
    facts = bond_math.measure(paid, rate, b["coupon"])
    row.update({"yield": rate, "paid": paid, "years": years, "curve": curve, "extra": extra, "duration": facts["modified"], "convexity": facts["convexity"]})
    moved = curve_moves(curves[curve], years)
    if extra:
        level = pd.Series([v for _, v in spread], pd.DatetimeIndex([d for d, _ in spread]), dtype=float)
        moved = pd.concat([moved, extra * level.pct_change()], axis=1).sort_index().fillna(0).sum(axis=1)
    return {**row, "daily": moved}


def curve_moves(found, years):
    """How many points the yield for this many years moved on each day."""
    days = pd.DatetimeIndex(found["days"])
    steps, lengths = {}, []
    for name, values in found["values"].items():
        level = pd.Series(values, days, dtype=float).dropna()
        gaps = level.index.to_series().diff().dt.days
        steps[float(name)] = level.diff().where(gaps <= GAP_DAYS)
        lengths.append(float(name))
    table = pd.DataFrame(steps)[sorted(lengths)]
    known, points = table.notna().to_numpy(), table.to_numpy()
    at = np.array(sorted(lengths))
    return pd.Series([np.interp(years, at[k], p[k]) if k.any() else 0.0 for k, p in zip(known, points)], table.index)


def bond_returns(row, days):
    """A bond's return in its own currency up to each day from the one before: what its yield did, and the yield itself for the time between."""
    if row["daily"] is None:
        return pd.Series(0.0, days)
    level = row["daily"].cumsum()
    points = level.reindex(level.index.union(days)).ffill().reindex(days).diff().fillna(0)
    return bond_math.moved(row["duration"], row["convexity"], points) + row["yield"] / 100 / YEAR


def bond_shock(row, start, end):
    """(what a bond would lose or gain at once if yields moved as they did from one day to another, whether that is an estimate)"""
    if row["daily"] is None:
        return 0.0, True
    def points(curve):
        a, b = (bond_rates.curve_on(row["curves"][curve], day) for day in (start, end)) if curve in row["curves"] else ({}, {})
        both = [y for y in a if y in b]
        return bond_rates.on_curve({y: b[y] for y in both}, row["years"]) - bond_rates.on_curve({y: a[y] for y in both}, row["years"]) if both else None
    moved, guessed = points(row["curve"]), False
    if moved is None:    # before Canada's and the inflation-protected yields begin, those of ordinary Treasuries stand in
        moved, guessed = points("us") or 0.0, True
    if row["extra"]:
        before, after = (bond_rates.at_or_before(row["spread"], day) for day in (start, end))
        if before and after:
            moved += row["extra"] * (after / before - 1)
        else:
            guessed = True
    paid = row["paid"]
    return bond_math.sums(paid, max(row["yield"] + moved, bond_math.LOWEST))[0] / bond_math.sums(paid, row["yield"])[0] - 1, guessed


# ------------------------------------------------------------------ past days
def money_returns(currency, days):
    """The daily change of what one unit of a currency is worth in the portfolio's."""
    own = portfolios.current().currency
    if currency == own:
        return pd.Series(0.0, days)
    return currencies.daily_rates(days, currency, own).pct_change(fill_method=None).fillna(0)


def underlying(holdings):
    """The stocks behind short positions and options."""
    return list(dict.fromkeys(h["of"] for h in others(holdings) if "of" in h))


def add_returns(returns, holdings, left_out, market):
    """returns with a column for each other position: the daily return of the stock, bond or currency that its value moves with.

    returns: daily ones in the portfolio's currency, with a column for each stock in underlying() that has prices. market: the column that stands
    in for the others. An option also gets the columns that option_gains reads.
    """
    days, new = returns.index, {}
    dollars = None
    for h in others(holdings):
        name = h["symbol"]
        if h["kind"] in (SHORT, OPTION):
            daily = returns[market if h["of"] in left_out else h["of"]]
            if h["kind"] == OPTION:
                dollars = money_returns("USD", days) if dollars is None else dollars
                stock = (1 + daily) / (1 + dollars) - 1
                new[f"{name}: stock"], new[f"{name}: dollar"] = stock, dollars
                daily = stock + dollars * h["worth"] / h["value"]    # the exchange rate only moves what the option is worth
        else:
            daily = money_returns(h["currency"], days)
            if h["kind"] == BOND:
                daily = (1 + bond_returns(h, days)) * (1 + daily) - 1
        new[name] = daily
    if not new:
        return returns
    both = pd.concat([returns, pd.DataFrame(new, index=days)], axis=1)
    both.attrs = dict(returns.attrs)
    return both


def why_guessed(holdings, left_out):
    """What the page says about positions whose own past isn't known."""
    found = []
    for h in others(holdings):
        if h.get("of") in left_out:
            found.append(f"{h['symbol']}: its stock counts as moving like the S&P 500, because {left_out[h['of']]}.")
        elif h.get("why"):
            found.append(f"{h['symbol']}: it counts as not moving, except for its currency, because {h['why']}.")
    return found


# ------------------------------------------------------------------ words
def described(holdings, left_out=(), full=False):
    """What the page says about how the other positions count, or None without any. full: whether options are priced again for every move."""
    more = others(holdings)
    if not more:
        return None
    kinds = {h["kind"] for h in more}
    notes = []
    if SHORT in kinds:
        notes.append("A short position counts the other way round: it loses when its stock rises. That loss has no limit.")
    if OPTION in kinds:
        notes.append("Options are priced again for every move, at the volatility their prices imply now. In a real crash that volatility jumps, so options you sold can lose more than shown." if full else
                     "An option counts as the number of shares it moves like right now (its delta). That changes as the stock moves, so Value at risk and the Stress test show large moves better.")
    if BOND in kinds:
        notes.append("Free data has no past prices of single bonds. Their moves are worked out from past government yields and, for companies, from the extra yield of Moody's Baa companies. News about one company isn't in there. "
                     "Sources: Federal Reserve, Bank of Canada, FRED.")
    if MONEY in kinds:
        notes.append("Money in other currencies moves with its exchange rate.")
    names = [name for kind, name in ((SHORT, "short positions"), (OPTION, "options"), (BOND, "bonds"), (MONEY, "other currencies")) if kind in kinds]
    return {"kinds": names, "notes": [*notes, *why_guessed(holdings, left_out or {})]}
