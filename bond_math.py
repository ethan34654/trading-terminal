"""The arithmetic of one bond with a fixed coupon: price, yield, accrued interest, duration and convexity.

Prices are for each 100 of face value and clean, so without the interest that has built up since the last coupon, as bond
prices are quoted everywhere. Yields and coupons are in percent a year. A yield counts interest on interest as often as the
coupon is paid, which is the usual way for US and Canadian bonds.
"""
import calendar
from dataclasses import dataclass
from datetime import date, timedelta

LOWEST, HIGHEST = -20.0, 1000.0    # yields in percent. A bond near default can be far above 100
MOST_YEARS = 120
ONE_DAY = timedelta(days=1)


@dataclass(frozen=True)
class Flows:
    """What a bond still pays for each 100 of face value."""
    days: tuple        # of each payment
    amounts: tuple
    periods: tuple     # coupon periods from now to each payment
    accrued: float     # interest since the last coupon, which a buyer pays on top of the price
    often: int         # coupons a year


def months_before(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    last = calendar.monthrange(year, month + 1)[1]
    end = day.day == calendar.monthrange(day.year, day.month)[1]    # a bond that matures on the last day of a month also pays on last days
    return date(year, month + 1, last if end else min(day.day, last))


def flows(coupon, maturity, on, often=2):
    """on: the day it is bought. Counts back from the maturity, because that is when the last coupon comes."""
    if maturity <= on:
        raise ValueError("The bond has to mature after today")
    if (maturity - on).days > MOST_YEARS * 366:
        raise ValueError(f"The bond can run for {MOST_YEARS} years at most")
    days, n = [], 0
    while (day := months_before(maturity, 12 // often * n)) > on:
        days.append(day)
        n += 1
    days.reverse()
    first = (days[0] - on).days / (days[0] - day).days    # the part of the running coupon period that is left
    each = coupon / often
    amounts = [each] * len(days)
    amounts[-1] += 100
    return Flows(tuple(days), tuple(amounts), tuple(first + i for i in range(len(days))), each * (1 - first), often)


def sums(paid, rate):
    """The value of all payments at a yield, and its first and second derivatives. rate: percent a year."""
    each = 1 + rate / 100 / paid.often
    value = slope = bend = 0.0
    for amount, n in zip(paid.amounts, paid.periods):
        now = amount * each ** -n
        value += now
        slope -= n * now
        bend += n * (n + 1) * now
    return value, slope / each / paid.often, bend / each ** 2 / paid.often ** 2


def price_at(paid, rate):
    return sums(paid, rate)[0] - paid.accrued


def yield_at(paid, price):
    """The yield that makes the payments worth this price. None if no yield does, such as for a price of 0."""
    if price <= 0:
        return None
    target, low, high = price + paid.accrued, LOWEST, HIGHEST
    if not sums(paid, high)[0] <= target <= sums(paid, low)[0]:
        return None
    rate = min(max(paid.amounts[0] * paid.often / price * 100 if len(paid.days) > 1 else 5.0, 0.1), 50.0)
    for _ in range(100):
        value, slope, _ = sums(paid, rate)
        if abs(value - target) < 1e-9:
            break
        low, high = (rate, high) if value > target else (low, rate)
        rate -= (value - target) / slope * 100
        if not low < rate < high:    # Newton's step went too far
            rate = (low + high) / 2
    return rate


def measure(paid, rate, coupon):
    """Everything about a bond at this yield. Durations are in years. dv01: what each 100 of face value loses when the yield rises by 0.01 point."""
    value, slope, bend = sums(paid, rate)
    price, modified = value - paid.accrued, -slope / value
    return {"price": price, "yield": rate, "current_yield": coupon / price * 100 if price > 0 else None, "accrued": paid.accrued, "paid": value,
            "macaulay": modified * (1 + rate / 100 / paid.often), "modified": modified, "convexity": bend / value, "dv01": -slope / 10000}


def moved(duration, convexity, points):
    """The part of its value that something with this duration gains or loses when yields rise by so many points."""
    return -duration * points / 100 + convexity * (points / 100) ** 2 / 2


# ------------------------------------------------------------------ one day after another, for a bond that you hold
def coupon_dates(maturity, after, until, often=2):
    """The days after one day and up to another on which the bond pays, oldest first."""
    found, n = [], 0
    while (day := months_before(maturity, 12 // often * n)) > after:
        if day <= until:
            found.append(day)
        n += 1
    return found[::-1]


def running(maturity, day, often=2):
    """The last coupon day up to a day before the maturity, and the next one."""
    n = 0
    while months_before(maturity, 12 // often * (n + 1)) > day:
        n += 1
    return months_before(maturity, 12 // often * (n + 1)), months_before(maturity, 12 // often * n)


def built_up(coupon, maturity, day, issued=None, often=2):
    """Interest since the last coupon, for each 100 of face value. A new bond only earns it from the day it was issued."""
    last, coming = running(maturity, day, often)
    start = max(last, issued) if issued else last
    return coupon / often * max((day - start).days, 0) / (coming - last).days


def coupon_on(coupon, maturity, day, issued=None, often=2):
    """What one coupon day pays for each 100 of face value. The first coupon of a new bond is for less than a whole period."""
    last = running(maturity, day - ONE_DAY, often)[0]
    start = max(last, issued) if issued else last
    return coupon / often * max((day - start).days, 0) / (day - last).days
