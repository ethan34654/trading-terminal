"""Single bonds held with paper money: what they are worth on each day, and what they pay.

A bond costs its price plus the interest that has built up since the last coupon, both for each 100 of face value. The prices
are the ones that iShares publishes every evening, from bond_lists.py. The app saves them for the bonds you have traded.
Between two known prices, and for a bond that iShares no longer lists, a bond is priced at the yield of the last known price. So
it moves towards its face value as the maturity comes closer. Funds drop most bonds in their last year, so that matters.

Coupons and the money back at the end are worked out from the trades each time, like dividends. They can't be missed while the
app is off. Each is saved once with its amount, so a later price or exchange rate can't change it.

The face value of an inflation-protected Treasury (TIPS) grows with US consumer prices. The Treasury counts it from the index of
two and three months earlier, so it is known ahead of time. You type the face value at issue, and factor is how much it has grown.
"""
import json
import logging
import time
from bisect import bisect_right
from collections import namedtuple
from contextlib import closing
from datetime import date, timedelta
from functools import lru_cache
from threading import Lock

from backend.bonds import bond_lists
from backend.bonds import bond_math

Bond = namedtuple("Bond", "id name currency")    # the key of a bond in Book, see positions.py

ODD_INTEREST = 0.25       # for each 100 of face value. If the built-up interest in the list is this far from ours, the bond pays in another way
DISTRESSED = 20           # percent. Such a yield says that investors expect a default, so it doesn't pull the price to 100
OLD_DAYS = 7              # after this many days without a new price, the page says so
SMALLEST = {"treasury": 100, "tips": 100}    # face value of one bond. All others come in thousands
KEPT = ("id", "cusip", "name", "kind", "sector", "group", "likely", "currency", "coupon", "maturity", "issued")
INDEX = "CPIAUCNS"        # US consumer prices, without seasonal adjustment
INDEX_SECONDS = 12 * 3600
RETRY_SECONDS = 15 * 60

log = logging.getLogger("uvicorn.error")
loading = Lock()
done = {"lists": None, "index": 0}    # which lists were saved last, and when to ask for the index again


def label(b):
    """How a bond is named next to stocks, such as Apple Inc 4.65% 2046."""
    return f"{b['name']} {b['coupon']:g}% {b['maturity'][:4]}"


def smallest(kind):
    return SMALLEST.get(kind, 1000)


# ------------------------------------------------------------------ inflation
def index_on(months, day):
    """The Treasury's index for a day: between the consumer prices of three and two months earlier. months: {"2026-10": index}"""
    def month(back):
        year, number = divmod(day.year * 12 + day.month - 1 - back, 12)
        return f"{year}-{number + 1:02d}"

    names = sorted(months)

    def value(name):
        if name in months:
            return months[name]
        i = bisect_right(names, name)
        if i in (0, len(names)):    # not published yet
            return months[names[min(i, len(names) - 1)]]
        count = lambda m: int(m[:4]) * 12 + int(m[5:])    # one that never was, such as October 2025
        a, b = names[i - 1], names[i]
        return months[a] + (months[b] - months[a]) * (count(name) - count(a)) / (count(b) - count(a))

    old, new = value(month(3)), value(month(2))
    length = ((day.replace(day=1) + timedelta(days=32)).replace(day=1) - day.replace(day=1)).days
    return old + (new - old) * (day.day - 1) / length


def index_known(months, day):
    """Whether the index of a day is final."""
    year, number = divmod(day.year * 12 + day.month - 3, 12)
    return bool(months) and max(months) >= f"{year}-{number + 1:02d}"


# ------------------------------------------------------------------ prices from day to day
@lru_cache(50_000)
def carried(price, coupon, maturity, then, day):
    """The price on another day at the yield of a known one. maturity, then, day: dates"""
    if then == day or day >= maturity:
        return price
    try:
        rate = bond_math.yield_at(bond_math.flows(coupon, maturity, then), price)
        if rate is None or rate > DISTRESSED:
            return price
        return bond_math.price_at(bond_math.flows(coupon, maturity, day), rate)
    except (ValueError, OverflowError, ZeroDivisionError):
        return price


class Priced:
    """One bond over time. known: [(day, price, coupon), ...], oldest first. months: index_on's, for inflation-protected ones."""
    def __init__(self, about, known, months):
        self.about, self.known, self.months = about, known, months
        self.maturity = date.fromisoformat(about["maturity"])
        self.issued = date.fromisoformat(about["issued"]) if about.get("issued") else None
        self.days = [k[0] for k in known]
        if about["kind"] == "tips":
            self.first_index = index_on(months, bond_math.running(self.maturity, self.issued)[0]) if months and self.issued else None

    def last_known(self, day):
        return self.known[max(bisect_right(self.days, day.isoformat()) - 1, 0)]

    def factor(self, day):
        if self.about["kind"] != "tips" or not self.first_index:
            return 1.0
        grown = index_on(self.months, day) / self.first_index
        return max(grown, 1.0) if day >= self.maturity else grown    # the Treasury never pays back less than the face value

    def parts(self, day):
        """(price, built-up interest, factor) on a day before the maturity. The first two are before the factor."""
        then, price, coupon = self.last_known(day)
        return carried(price, coupon, self.maturity, date.fromisoformat(then), day), bond_math.built_up(coupon, self.maturity, day, self.issued), self.factor(day)

    def worth(self, day):
        """What 100 of face value costs with everything, in the bond's currency."""
        price, interest, factor = self.parts(day)
        return (price + interest) * factor

    def coupon(self, day):
        """What a coupon day pays for 100 of face value."""
        rate = self.last_known(day - bond_math.ONE_DAY)[2]
        return bond_math.coupon_on(rate, self.maturity, day, self.issued) * self.factor(day)

    def final(self, day):
        """Whether what is paid on this day can't change anymore."""
        return self.about["kind"] != "tips" or index_known(self.months, day)

    def next_coupon(self, today):
        day = bond_math.running(self.maturity, today)[1]
        return day.isoformat(), self.coupon(day)


# ------------------------------------------------------------------ the tables
COLUMNS = ("id", "ts", "bond", "side", "face", "price", "accrued", "factor", "value", "currency", "details")


def rows_of(con):
    return [{**(row := dict(zip(COLUMNS, found))), "details": json.loads(row["details"])}
            for found in con.execute(f"SELECT {', '.join(COLUMNS)} FROM bond_trades ORDER BY ts, id")]


def insert(con, ts, about, side, face, price, accrued, factor, value):
    con.execute("INSERT INTO main.bond_trades (portfolio, ts, bond, side, face, price, accrued, factor, value, currency, details) VALUES (this_portfolio(), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (ts, about["id"], side, face, price, accrued, factor, value, about["currency"], json.dumps({k: about.get(k) for k in KEPT})))


def keep_price(con, b):
    """Saves the price that a bond of bond_lists.py has now. All portfolios share these."""
    con.execute("INSERT OR REPLACE INTO bond_prices VALUES (?, ?, ?, ?)", (b["id"], b["date"], b["price"], b["coupon"]))


def index_months(con):
    return dict(con.execute("SELECT month, value FROM inflation_index"))


def priced(con, about, known=None):
    known = known or con.execute("SELECT day, price, coupon FROM bond_prices WHERE bond = ? ORDER BY day", (about["id"],)).fetchall()
    return Priced(about, known, index_months(con) if about["kind"] == "tips" else {})


def pay(con, bond, paying, trades, today, rate):
    """(coupons, the money back at the end or None) up to today, after saving the new ones.

    trades: [(day, side, face / 100), ...]. rate: what one unit of the bond's currency was worth in the portfolio's on a day
    """
    saved = {(day, kind): (face, per_100, amount) for day, kind, face, per_100, amount in
             con.execute("SELECT date, kind, face, per_100, amount FROM bond_payments WHERE bond = ?", (bond.id,))}

    def payment(day, kind, per_100):
        # Bought on a coupon day, a bond comes without that coupon. Sold on it, the seller still gets it
        name, held = day.isoformat(), sum(units if side == "buy" else -units for d, side, units in trades if d < day.isoformat())
        if held < 1e-9:
            return None
        if (name, kind) not in saved:
            amount = round(held * per_100(day) * rate((day - bond_math.ONE_DAY).isoformat()), 2)
            saved[name, kind] = held * 100, per_100(day), amount
            if paying.final(day):
                con.execute("INSERT OR IGNORE INTO main.bond_payments VALUES (this_portfolio(), ?, ?, ?, ?, ?, ?)", (bond.id, name, kind, *saved[name, kind]))
        face, each, amount = saved[name, kind]
        return {"key": bond, "bond": bond.id, "name": bond.name, "date": name, "face": face, "per_100": each, "currency": bond.currency, "amount": amount}

    first = date.fromisoformat(trades[0][0])
    coupons = [p for day in bond_math.coupon_dates(paying.maturity, first, min(today, paying.maturity)) if (p := payment(day, "interest", paying.coupon)) and p["amount"]]
    back = payment(paying.maturity, "face", lambda day: 100 * paying.factor(day)) if paying.maturity <= today else None
    return coupons, back


# ------------------------------------------------------------------ new prices
def refresh(connect, wanted=None):
    """Saves today's prices of every bond that was ever traded, once for each new list. wanted: a bond about to be traded.

    Without an answer from iShares or FRED, the prices from before are carried on.
    """
    with loading, closing(connect()) as con:
        about = {bond: json.loads(details) for bond, details in con.execute("SELECT bond, MAX(details) FROM main.bond_trades GROUP BY bond")}
        if wanted:
            about[wanted["id"]] = wanted
        if not about:
            return
        bonds, _ = bond_lists.every()
        key = id(bonds), frozenset(about)
        if bonds and done["lists"] != key:
            for bond in about.keys() & bonds.keys():
                keep_price(con, bonds[bond])
            done["lists"] = key
        if any(b["kind"] == "tips" for b in about.values()) and (time.time() >= done["index"] or not index_months(con)):
            done["index"] = time.time() + RETRY_SECONDS
            try:
                con.executemany("INSERT OR REPLACE INTO inflation_index VALUES (?, ?)", fetch_index())
                done["index"] = time.time() + INDEX_SECONDS
            except Exception as e:
                log.warning("US consumer prices didn't come, so inflation-protected bonds use the ones from before: %s", e)


def fetch_index():
    """[(month, index), ...] since 1997, when the first of these bonds came out."""
    from backend.economy.economy import FRED_URL, ask, read_fred
    found = read_fred(ask(FRED_URL.format(id=INDEX, start="1996-10-01")).text)[INDEX]
    rows = [(str(day)[:7], float(value)) for day, value in (found.items() if hasattr(found, "items") else found)]
    if len(rows) < 100:
        raise ValueError("too few months")
    return rows
