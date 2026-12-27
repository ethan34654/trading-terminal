"""Short positions, options, bonds and other currencies held with paper money: what they are worth, what they tie up, and what they did to the cash.

Shares you own stay in the table trades, as they always did. Short sales are in short_trades and options in
option_trades. Bonds are in bond_trades, which bond_positions.py is about, and exchanged money is in currency_trades. A portfolio
without any of them gets exactly the numbers it had before those existed.

A short sale is the mirror image of a purchase: splits, mergers and dividends do the same to it, with the cash going the
other way. So it goes through the same code as a purchase, and the signs are turned around at the end.

Options are kept per share, and one contract is 100 shares. Yahoo has no past option prices. The app saves the prices it
sees, and works out the days in between with a model, from the volatility the last known price implies.

Money in another currency is held like a stock, whose price is the exchange rate. What an exchange between two other
currencies was worth in the portfolio's own is saved with it, so it counts as selling one and buying the other.

There are no loans here. The cash itself has to back what you owe:
- a short position, and a sold call without shares behind it: what buying it back costs now, and BUFFER of the shares' value
- other sold options: the most they can still cost on their last day, counting bought options with the same date
- a sold call on shares you own: nothing but those shares
Below LEAST instead of BUFFER, practice.py buys positions back.
"""
from bisect import bisect_left, bisect_right
from collections import namedtuple
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
from functools import lru_cache
from math import log
from time import time

from backend.bonds import bond_positions
from backend.bonds.bond_positions import Bond
from backend.common import currencies
from backend.forecast.forecast_models.options import CLOSE, implied_volatility, option_price
from backend.portfolio.cash import pay_dividends
from backend.portfolio.holding_changes import saved_changes
from backend.portfolio.performance import MARKET_TIME, trading_date
from backend.portfolio.portfolios import current
from backend.portfolio.splits import restate

SHARES = 100            # per contract
BUFFER = 0.5            # of the shorted shares' value, from your own money, to open a position and to be out of trouble
LEAST = 0.3             # with less than this, the app buys positions back
RATE = 0.04             # a year. Prices are only carried from one known price to the next, so it hardly matters
FRESH_SECONDS = 20 * 60    # an option price from the market this recent is used as it is,
FRESH_MOVE = 0.02          # unless the stock has moved more than this since
SETTLE_MINUTES = 30     # after the close, so that the closing price is final
MISSING_DAYS = 4        # how long to wait for the closing price of an option's last day before the one before it is used
USUAL_VOLATILITY = 0.4  # when no known price implies one
TINY = 1e-6
EXPIRED = "expired"     # the note of the trade that ends an option on its last day
FORCED = "forced"       # the note of a trade that the app made because too little cash was left

Series = namedtuple("Series", "symbol kind strike expiry")    # strike in US dollars and in today's shares
Known = namedtuple("Known", "day quoted price stock at")      # an option price that was seen, in US dollars. quoted: not from a trade, which pays the spread

Money = namedtuple("Money", "currency")    # the key of money in another currency
CALENDAR = "^GSPC"      # bonds and currencies count on the days that this has prices for, which are the days of US stocks

# The ones that can be bought. currencies.NAMES has fewer, because a portfolio can't count in all of them
CURRENCY_NAMES = {"USD": "US dollar", "EUR": "Euro", "JPY": "Japanese yen", "GBP": "British pound", "CAD": "Canadian dollar", "AUD": "Australian dollar",
                  "CHF": "Swiss franc", "NZD": "New Zealand dollar", "SEK": "Swedish krona", "NOK": "Norwegian krone", "CNY": "Chinese yuan", "INR": "Indian rupee",
                  "KRW": "South Korean won", "SGD": "Singapore dollar", "HKD": "Hong Kong dollar", "MXN": "Mexican peso", "BRL": "Brazilian real", "ZAR": "South African rand"}

fetched = {}    # {Series: when its price was last read from the market, in seconds}


def clock():
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------ names and dates
def written(day):
    d = date.fromisoformat(day)
    return f"{d:%b} {d.day}, {d.year}"


def strike_text(strike):
    return f"${strike:,.2f}".removesuffix(".00")


def name(series):
    return f"{series.symbol} {strike_text(series.strike)} {series.kind}, {written(series.expiry)}"


def title(key):
    """What the page calls a bond or money in another currency."""
    return key.name if isinstance(key, Bond) else f"{CURRENCY_NAMES.get(key.currency, key.currency)} cash"


def ends(expiry):
    """The moment an option expires."""
    return datetime.fromisoformat(expiry).replace(hour=CLOSE, tzinfo=MARKET_TIME)


def utc(when):
    """As trades.db writes a time."""
    return when.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def intrinsic(kind, stock, strike):
    return max(stock - strike if kind == "call" else strike - stock, 0.0)


# ------------------------------------------------------------------ option prices between the known ones
@lru_cache(5000)
def implied(kind, price, stock, strike, years):
    return implied_volatility(kind, price, stock, strike, years, RATE) if years > 0 and price > 0 else None


modeled = lru_cache(20_000)(option_price)    # the charts ask for the same past days again and again


def years_left(expiry, when):
    return max((ends(expiry) - when).total_seconds(), 0) / 86400 / 365


def carried(series, known, stock, when):
    """An option's price at another moment and stock price, if its volatility is still what the known price implied."""
    left, then = years_left(series.expiry, when), years_left(series.expiry, known.at)
    worth = intrinsic(series.kind, stock, series.strike)
    if left <= 0:
        return worth
    volatility = implied(series.kind, known.price, known.stock, series.strike, then)
    if volatility:
        return max(modeled(series.kind, stock, series.strike, left, RATE, volatility), worth)
    # No volatility explains the price, as for an option deep in the money. It keeps what it cost above its own value
    extra = max(known.price - intrinsic(series.kind, known.stock, series.strike), 0)
    return worth + extra * (left / then if then > 0 else 0)


# ------------------------------------------------------------------ splits
def shares_ahead(splits, closes, day, price=None):
    """Today's shares for each share of that day. price: the stock's at the trade, because on the day of a split the time matters.

    closes: [(date, close), ...] in today's shares and in the currency of price.
    """
    total = Fraction(1)
    for d, ratio in reversed(splits):
        ratio = Fraction(ratio).limit_denominator(10000)
        if d == day and price:
            before = next((c for x, c in reversed(closes) if x < d), None)
            if before is None:
                continue
            new = before * float(total)
            if abs(log(price / (new * float(ratio)))) < abs(log(price / new)):
                total *= ratio
        elif d > day:
            total *= ratio
    return total


# ------------------------------------------------------------------ following positions
def follow(trades):
    """{key: (held, average price, realized profit)} after trades as (day, key, side, qty, price). Short is below zero."""
    found = {}
    for _, key, side, qty, price, *_ in trades:
        held, avg, realized = found.get(key, (0.0, 0.0, 0.0))
        move = float(qty) if side == "buy" else -float(qty)
        if held * move < 0:
            closing = min(abs(move), abs(held))
            realized += closing * (float(price) - avg) * (1 if held > 0 else -1)
            if abs(move) > abs(held) + TINY:    # through zero and on to the other side
                avg = float(price)
        else:
            avg = (abs(held) * avg + abs(move) * float(price)) / (abs(held) + abs(move))
        held += move
        found[key] = (held if abs(held) > TINY else 0.0, avg, realized)
    return found


def flow(trades):
    """The cash that trades brought in, or took if below zero."""
    return sum(float(qty) * float(price) * (1 if side == "sell" else -1) for _, _, side, qty, price, *_ in trades)


# ------------------------------------------------------------------ the tables
SHORT_COLUMNS = ("id", "ts", "symbol", "side", "qty", "price", "currency", "local_price", "note")
OPTION_COLUMNS = ("id", "ts", "symbol", "kind", "strike", "expiry", "side", "qty", "price", "local_price", "stock", "note", "trade_id")

CURRENCY_COLUMNS = ("id", "ts", "sold", "sold_amount", "bought", "bought_amount", "value")


def short_rows(con):
    return [dict(zip(SHORT_COLUMNS, row)) for row in con.execute(f"SELECT {', '.join(SHORT_COLUMNS)} FROM short_trades ORDER BY ts, id")]


def option_rows(con):
    return [dict(zip(OPTION_COLUMNS, row)) for row in con.execute(f"SELECT {', '.join(OPTION_COLUMNS)} FROM option_trades ORDER BY ts, id")]


def needed(con):
    """The stocks whose prices this portfolio needs for its shorts and options, CALENDAR for bonds and currencies, and the day of the first such trade or None."""
    rows = con.execute("SELECT symbol, MIN(ts) FROM short_trades GROUP BY symbol UNION ALL SELECT symbol, MIN(ts) FROM option_trades GROUP BY symbol").fetchall()
    rows += [(CALENDAR, ts) for (ts,) in con.execute("SELECT MIN(ts) FROM bond_trades UNION ALL SELECT MIN(ts) FROM currency_trades") if ts]
    return {s for s, _ in rows}, trading_date(min(ts for _, ts in rows)) if rows else None


def first_moment(con):
    """When the first trade of any kind was made, as trades.db writes it, or None."""
    tables = ("trades", "short_trades", "option_trades", "bond_trades", "currency_trades")
    return min((ts for (ts,) in con.execute(" UNION ALL ".join(f"SELECT MIN(ts) FROM {t}" for t in tables)) if ts), default=None)


def currency_rows(con):
    return [dict(zip(CURRENCY_COLUMNS, row)) for row in con.execute(f"SELECT {', '.join(CURRENCY_COLUMNS)} FROM currency_trades ORDER BY ts, id")]


def insert_short(con, symbol, side, qty, price, currency, local, note="", ts=None):
    return con.execute("INSERT INTO main.short_trades (portfolio, ts, symbol, side, qty, price, currency, local_price, note) VALUES (this_portfolio(), ?, ?, ?, ?, ?, ?, ?, ?)",
                       (ts or utc(clock()), symbol, side, qty, price, currency, local, note)).lastrowid


def insert_option(con, series, side, contracts, price, local, stock, note="", ts=None, trade_id=None):
    return con.execute("INSERT INTO main.option_trades (portfolio, ts, symbol, kind, strike, expiry, side, qty, price, local_price, stock, note, trade_id) "
                       "VALUES (this_portfolio(), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (ts or utc(clock()), series.symbol, series.kind, series.strike, series.expiry, side, contracts, price, local, stock, note, trade_id)).lastrowid


def keep_price(con, series, price, stock, at):
    """Saves the latest price of an option on the day of at, for the account's history. All portfolios share these."""
    fetched[series] = time()
    day = at.astimezone(MARKET_TIME).date().isoformat()
    con.execute("INSERT OR REPLACE INTO option_prices (symbol, kind, strike, expiry, day, price, stock, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (*series, day, price, stock, at.timestamp()))


# ------------------------------------------------------------------ everything together
class Book:
    """The shorts, options, bonds and other currencies of the current portfolio. Amounts are in its currency, unless a name says usd.

    trades: all of them as (day, key, side, qty, price), like the trades of shares. timed: the same as (when it was made, trade), without
    a time for what happened by itself, such as a bond that was paid back. The key of a short position is
    "short:" and the stock, that of an option is its Series, and the others have a Bond or Money. closes: a price per day for each key. With both, the
    code that follows shares through time follows these too.
    """
    def __init__(self, con, closes, splits, paid, now=None):
        self.now = now or clock()
        self.closes, self.splits = closes, splits
        self.today_there = self.now.astimezone(MARKET_TIME).date()
        shorts, options, bonds, exchanges = short_rows(con), option_rows(con), bond_positions.rows_of(con), currency_rows(con)
        self.short_rows, self.option_rows, self.bond_rows, self.currency_rows = shorts, options, bonds, exchanges
        self.empty = not shorts and not options and not bonds and not exchanges
        self.bonds, self.money, self.interest, self.repaid, self.series_of = {}, {}, [], [], {}
        self.shorts, self.options, self.trades, self.dividends, self.split_notes, self.swaps = {}, {}, [], [], [], []
        self.timed = []
        self.short_trades, self.option_trades, self.bond_trades, self.currency_trades = [], [], [], []
        self.cash = self.realized = 0
        if self.empty:
            return
        self.first = min(trading_date(r["ts"]) for r in [*shorts, *options, *bonds, *exchanges])
        self.usd = currencies.converter("USD", current().currency, self.first)
        self.read_shorts(con, shorts, paid)
        self.read_options(con, options)
        self.read_bonds(con, bonds)
        self.read_exchanges(exchanges)
        self.trades = [t for _, t in self.timed]
        self.short_trades = [t for t in self.trades if isinstance(t[1], str)]
        self.option_trades = [t for t in self.trades if isinstance(t[1], Series)]
        self.bond_trades = [t for t in self.trades if isinstance(t[1], Bond)]
        self.currency_trades = [t for t in self.trades if isinstance(t[1], Money)]
        places = {str: self.shorts, Series: self.options, Bond: self.bonds, Money: self.money}
        self.trades.sort(key=lambda t: t[0])
        for key, (held, avg, realized) in follow(self.trades).items():
            self.realized += realized
            if held:
                places[type(key)][key] = (held, avg)
        self.shorts = {key.removeprefix("short:"): (round(-held), avg) for key, (held, avg) in self.shorts.items()}
        self.cash = flow(self.trades) + sum(d["amount"] for d in [*self.dividends, *self.interest])

    def read_shorts(self, con, rows, paid):
        if not rows:
            return
        mirrored = [(trading_date(r["ts"]), r["symbol"], "buy" if r["side"] == "short" else "sell", r["qty"], r["price"], r["ts"]) for r in rows]
        restated, applied, swaps = restate(mirrored, self.splits, self.closes, saved_changes(con))
        self.dividends = [{**d, "amount": -d["amount"]} for d in pay_dividends(con, restated, self.splits, paid, "short_dividends")]
        self.split_notes = [{**s, "cash": -s["cash"]} for s in applied]
        self.swaps = [{**s, "cash": -s["cash"]} for s in swaps]
        self.timed += [(ts[0] if ts else None, (day, f"short:{symbol}", "sell" if side == "buy" else "buy", qty, price)) for day, symbol, side, qty, price, *ts in restated]

    def read_options(self, con, rows):
        self.known = {}    # {series: [Known, ...]}, oldest first
        for r in rows:
            day, series, ahead = self.today(r)
            self.timed.append((r["ts"], (day, series, r["side"], r["qty"] * SHARES * ahead, r["price"] / ahead)))
            if r["note"] != EXPIRED:
                self.known.setdefault(series, []).append(Known(day, False, r["local_price"] / ahead, r["stock"] / ahead, datetime.fromisoformat(r["ts"]).replace(tzinfo=timezone.utc)))
        for symbol in {r["symbol"] for r in rows}:
            for kind, strike, expiry, day, price, stock, at in con.execute("SELECT kind, strike, expiry, day, price, stock, at FROM option_prices WHERE symbol = ? ORDER BY at", (symbol,)):
                ahead = float(shares_ahead(self.splits.get(symbol, ()), self.usd_closes(symbol), day, stock))
                series = Series(symbol, kind, round(strike / ahead, 2), expiry)
                if series in self.known:
                    self.known[series].append(Known(day, True, price / ahead, stock / ahead, datetime.fromtimestamp(at, timezone.utc)))
        for series, points in self.known.items():
            points.sort(key=lambda k: (k.day, k.quoted, k.at))

    def read_bonds(self, con, rows):
        """Amounts of a bond are in 100 of face value, and a price is what those cost with the interest that has built up."""
        self.priced, self.own_rates = {}, {}
        groups = {}
        for r in rows:
            groups.setdefault(r["bond"], []).append(r)
        for mine in groups.values():
            about = mine[0]["details"]
            key = Bond(about["id"], bond_positions.label(about), about["currency"])
            priced = self.priced[key] = bond_positions.priced(con, about)
            rate = self.rate_of(key.currency)
            trades = [(trading_date(r["ts"]), r["side"], r["face"] / 100, r["value"] / r["face"] * 100, (r["price"] + r["accrued"]) * r["factor"]) for r in mine]
            coupons, back = bond_positions.pay(con, key, priced, [t[:3] for t in trades], self.today_there, rate)
            self.interest += coupons
            self.timed += [(r["ts"], (day, key, side, units, price)) for r, (day, side, units, price, _) in zip(mine, trades)]
            self.series_of[key] = [(day, key, side, units, local) for day, side, units, _, local in trades]
            if back:
                self.repaid.append(back)
                self.timed.append((None, (back["date"], key, "sell", back["face"] / 100, back["amount"] / back["face"] * 100)))
        self.interest.sort(key=lambda p: (p["date"], p["name"]))

    def read_exchanges(self, rows):
        home = current().currency
        for r in rows:
            for currency, side, amount in ((r["sold"], "sell", r["sold_amount"]), (r["bought"], "buy", r["bought_amount"])):
                if currency != home:
                    self.timed.append((r["ts"], (trading_date(r["ts"]), Money(currency), side, amount, r["value"] / amount)))

    def rate_of(self, currency):
        """A function that gives what one unit of a currency was worth in the portfolio's on a day."""
        cache = self.__dict__.setdefault("rates", {})
        if currency not in cache:
            cache[currency] = currencies.converter(currency, current().currency, self.first)
        return cache[currency]

    def today(self, row):
        """The day of a saved option trade, and its series and shares per share in today's terms."""
        day = trading_date(row["ts"])
        ahead = float(shares_ahead(self.splits.get(row["symbol"], ()), self.usd_closes(row["symbol"]), day, row["stock"]))
        return day, Series(row["symbol"], row["kind"], round(row["strike"] / ahead, 2), row["expiry"]), ahead

    def usd_closes(self, symbol):
        cache = self.__dict__.setdefault("in_dollars", {})
        if symbol not in cache:
            cache[symbol] = [(d, c / self.usd(d)) for d, c in self.closes.get(symbol, ())]
        return cache[symbol]

    # What things are worth

    def rate(self, symbol):
        """What a US dollar is worth in the portfolio's currency, on the day of the stock's latest price."""
        rows = self.closes.get(symbol)
        return self.usd(rows[-1][0]) if rows else self.usd("9999")

    def price(self, symbol):
        rows = self.closes.get(symbol)
        if rows:
            return rows[-1][1]
        return next((float(t[4]) for t in reversed(self.trades) if t[1] == f"short:{symbol}"), 0.0)    # Yahoo no longer has it

    def option_usd(self, series):
        """The latest price of an option in US dollars, and whether it is an estimate."""
        known, rows = self.known[series][-1], self.usd_closes(series.symbol)
        if self.now >= ends(series.expiry):    # it waits for the closing price
            close = self.last_close(series)
            return intrinsic(series.kind, close, series.strike) if close is not None else known.price, True
        recent = time() - fetched.get(series, 0) < FRESH_SECONDS or known.quoted and (self.now - known.at).total_seconds() < FRESH_SECONDS
        if not rows:
            return known.price, not recent
        if recent and abs(rows[-1][1] / known.stock - 1) < FRESH_MOVE:
            return known.price, False
        return carried(series, known, rows[-1][1], self.now), True

    def last_close(self, series):
        """The stock's close in US dollars on the last day of an option, or the one before it if Yahoo doesn't have that day."""
        return next((c for d, c in reversed(self.usd_closes(series.symbol)) if d <= series.expiry), None)

    def option_closes(self, series):
        """[(day, price), ...] from its first trade on, in the portfolio's currency. After its last day, it stays at what it was worth then."""
        points = self.known[series]
        days = [k.day for k in points]
        found = []
        rows = self.usd_closes(series.symbol)
        for i, (day, stock) in enumerate(rows):
            if day < days[0]:
                continue
            if i == len(rows) - 1 and self.now < ends(series.expiry):
                price = self.option_usd(series)[0]
            elif day >= series.expiry:
                price = intrinsic(series.kind, self.last_close(series), series.strike)
            else:
                price = carried(series, points[bisect_right(days, day) - 1], stock, ends(day))
            found.append((day, price * self.usd(day)))
        return found

    def other_price(self, key):
        """What 100 of face value of a bond, or one unit of a currency, is worth now."""
        if isinstance(key, Money):
            return self.rate_of(key.currency)("9999")
        return self.priced[key].worth(self.today_there) * self.rate_of(key.currency)("9999")

    def other_closes(self, key):
        """[(day, price), ...] of a bond or a currency, from the last trading day before its first trade on. The last one is today's."""
        first = min(t[0] for t in self.trades if t[1] == key)
        days = [d for d, _ in self.closes.get(CALENDAR) or ()]
        if not days:    # Yahoo didn't send them
            start = date.fromisoformat(first) - timedelta(days=4)
            days = [d.isoformat() for n in range((self.today_there - start).days + 1) if (d := start + timedelta(days=n)).weekday() < 5]
        days = days[max(bisect_left(days, first) - 1, 0):]
        if isinstance(key, Money):
            rate = self.rate_of(key.currency)
            return [*((d, rate(d)) for d in days[:-1]), (days[-1], self.other_price(key))]
        priced, rate = self.priced[key], self.rate_of(key.currency)
        back = next((p["amount"] / p["face"] * 100 for p in self.repaid if p["key"] == key), None)    # what it is worth from its last day on
        found = [(d, priced.worth(day) * rate(d) if (day := date.fromisoformat(d)) < priced.maturity else back or 0) for d in days]
        if found and self.today_there < priced.maturity:
            found[-1] = found[-1][0], self.other_price(key)
        return found

    def all_closes(self):
        """The closes of every key, next to those of the shares."""
        extra = {}
        for key in {t[1] for t in self.trades}:
            extra[key] = self.closes.get(key.removeprefix("short:"), []) if isinstance(key, str) else self.option_closes(key) if isinstance(key, Series) else self.other_closes(key)
        return {**self.closes, **extra}

    def moves(self, parts):
        """look.day_change's stocks, with a name for each short position and one row for all options on a stock."""
        found = {}
        for part in parts:
            key = part["symbol"]
            if key in self.closes:
                found[key] = part
            elif isinstance(key, str):
                found[key] = {**part, "symbol": key.removeprefix("short:"), "name": f"{key.removeprefix('short:')} short"}
            elif isinstance(key, (Bond, Money)):
                found[key] = {**part, "symbol": None, "name": title(key)}
            else:
                row = found.setdefault((key.symbol,), {"symbol": key.symbol, "name": f"{key.symbol} options", "amount": 0, "percent": None})
                row["amount"] += part["amount"]
        return sorted(found.values(), key=lambda p: (-p["amount"], p["symbol"] or p["name"]))

    def bond_list(self):
        rows = []
        for key, (units, avg) in sorted(self.bonds.items(), key=lambda x: (self.priced[x[0]].maturity, x[0])):
            priced, rate, worth = self.priced[key], self.rate_of(key.currency)("9999"), self.other_price(key)
            price, interest, factor = priced.parts(self.today_there)
            day, coupon = priced.next_coupon(self.today_there)
            known, _, percent = priced.last_known(self.today_there)
            paid = follow(self.series_of[key])[key][1]    # in the bond's own currency
            rows.append({**priced.about, "name": key.name, "issuer": priced.about["name"], "coupon": percent, "face": units * 100, "price": price, "accrued": interest, "factor": factor, "rate": rate,
                         "avg": avg, "local_avg": paid, "worth": worth, "value": units * worth, "pnl": units * (worth - avg), "rate_pnl": units * (paid * rate - avg), "price_date": known,
                         "old": (self.today_there - date.fromisoformat(known)).days > bond_positions.OLD_DAYS, "interest": sum(p["amount"] for p in self.interest if p["key"] == key),
                         "next": day, "next_amount": coupon * units * rate})
        return rows

    def money_list(self):
        rows = []
        for key, (amount, avg) in sorted(self.money.items()):
            rate = self.other_price(key)
            rows.append({"currency": key.currency, "name": CURRENCY_NAMES.get(key.currency, key.currency), "amount": amount, "avg": avg, "rate": rate, "value": amount * rate, "pnl": amount * (rate - avg)})
        return rows

    def short_list(self):
        rows = []
        for symbol, (qty, avg) in self.shorts.items():
            price, closes = self.price(symbol), self.closes.get(symbol)
            rows.append({"symbol": symbol, "qty": qty, "avg": avg, "price": price, "value": -qty * price, "pnl": qty * (avg - price), "price_date": closes[-1][0] if closes else None,
                         "currency": currencies.currency_of(symbol), "owed": -sum(d["amount"] for d in self.dividends if d["symbol"] == symbol)})
        return rows

    def option_list(self):
        rows = []
        for series, (shares, avg) in sorted(self.options.items(), key=lambda x: (x[0].expiry, x[0].symbol, x[0].strike)):
            usd, estimated = self.option_usd(series)
            price = usd * self.rate(series.symbol)
            rows.append({**series._asdict(), "name": name(series), "contracts": round(shares / SHARES, 4), "avg": avg, "price": price, "value": shares * price,
                         "pnl": shares * (price - avg), "estimated": estimated, "over": self.now >= ends(series.expiry), "days": max((date.fromisoformat(series.expiry) - self.now.astimezone(MARKET_TIME).date()).days, 0),
                         "stock": self.price(series.symbol)})
        return rows

    def history(self):
        """Every short sale and option trade as it was made, newest first, for the page."""
        rows = [{"id": f"short{r['id']}", "ts": r["ts"], "symbol": r["symbol"], "name": f"{r['symbol']} shares", "what": "Shorted" if r["side"] == "short" else "Bought back",
                 "qty": r["qty"], "size": 1, "price": r["price"], "currency": r["currency"], "local_price": r["local_price"], "side": "sell" if r["side"] == "short" else "buy", "note": r["note"]}
                for r in self.short_rows]
        for r in self.option_rows:
            rows.append({"id": f"option{r['id']}", "ts": r["ts"], "symbol": r["symbol"], "name": name(Series(r["symbol"], r["kind"], r["strike"], r["expiry"])),
                         "what": "Expired" if r["note"] == EXPIRED else "Bought" if r["side"] == "buy" else "Sold", "qty": r["qty"], "size": SHARES, "price": r["price"],
                         "currency": "USD", "local_price": r["local_price"], "side": r["side"], "note": r["note"], "trade_id": r["trade_id"]})
        return sorted(rows, key=lambda r: r["ts"], reverse=True)

    def value(self):
        """What closing all of it now would bring in, or cost if below zero."""
        if self.empty:
            return 0
        return sum(-qty * self.price(s) for s, (qty, _) in self.shorts.items()) + sum(
            shares * self.option_usd(series)[0] * self.rate(series.symbol) for series, (shares, _) in self.options.items()) + self.bond_value() + self.money_value()

    def bond_value(self):
        return sum(units * self.other_price(key) for key, (units, _) in self.bonds.items())

    def money_value(self):
        return sum(amount * self.other_price(key) for key, (amount, _) in self.money.items())

    # What it ties up

    def ties(self, owned, part=BUFFER):
        """What has to stay in cash, as [{key, amount, back}, ...]. back: what buying the position back costs, for the ones that can grow without a limit.

        owned: {symbol: shares}. part: BUFFER or LEAST.
        """
        rows = []
        for symbol, (qty, _) in self.shorts.items():
            value = qty * self.price(symbol)
            rows.append({"key": f"short:{symbol}", "amount": value * (1 + part), "back": value, "qty": qty})
        groups = {}
        for series, (shares, _) in self.options.items():
            groups.setdefault(series.symbol, {}).setdefault(series.expiry, []).append([series, shares])
        for symbol, by_date in groups.items():
            covered, rate = float(owned.get(symbol, 0)), self.rate(symbol)
            for leg in sorted((leg for legs in by_date.values() for leg in legs if leg[0].kind == "call" and leg[1] < 0), key=lambda leg: leg[0].strike):
                used = min(covered, -leg[1])
                leg[1] += used
                covered -= used
            for expiry, legs in by_date.items():
                over = -sum(shares for series, shares in legs if series.kind == "call")    # sold calls without a bought one
                for leg in sorted((leg for leg in legs if leg[0].kind == "call" and leg[1] < 0), key=lambda leg: -leg[0].strike):
                    if over <= TINY:
                        break
                    bare = min(over, -leg[1])
                    leg[1] += bare
                    over -= bare
                    back = bare * self.option_usd(leg[0])[0] * rate
                    rows.append({"key": leg[0], "amount": back + part * bare * self.price(symbol), "back": back, "qty": bare})
                at = [0, *(series.strike for series, shares in legs if abs(shares) > TINY)]
                worst = -min(sum(shares * intrinsic(series.kind, s, series.strike) for series, shares in legs) for s in at) * rate
                if worst > 0.005:
                    rows.append({"key": (symbol, expiry), "amount": worst, "back": None, "qty": 0})
        return rows

    def tied(self, owned, part=BUFFER):
        return 0 if self.empty else sum(r["amount"] for r in self.ties(owned, part))

    # The last day

    def due(self):
        """Options that expired and whose closing price is known, as (series, shares, close in US dollars)."""
        found = []
        for series, (shares, _) in self.options.items():
            if self.now < ends(series.expiry) + timedelta(minutes=SETTLE_MINUTES):
                continue
            exact = any(d == series.expiry for d, _ in self.usd_closes(series.symbol))
            if exact or (self.now - ends(series.expiry)).days >= MISSING_DAYS:
                close = self.last_close(series)
                if close is not None:
                    found.append((series, shares, close))
        return found
