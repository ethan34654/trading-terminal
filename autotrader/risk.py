"""The limits that every automatic trade has to pass, and what a trade really costs.

The engine and the test on past prices both ask check_buy right before a trade. There is no way around it: it doesn't
know which strategy is asking or how strong the signal is. Only whole shares are bought, only with cash that is there,
and only shares that are held can be sold, so the account can't borrow or go short.
"""
from dataclasses import dataclass, field

from pydantic import BaseModel, Field


class Limits(BaseModel):
    """Percentages are of the whole account."""
    position: float = Field(10, ge=1, le=100)            # most in one stock
    invested: float = Field(80, ge=1, le=100)            # most in all stocks together
    sector: float = Field(30, ge=1, le=100)              # most in one sector
    positions: int = Field(10, ge=1, le=50)              # stocks at once
    trades: int = Field(5, ge=1, le=100)                 # a day, after which it buys nothing
    daily_loss: float = Field(2, ge=0.1, le=50)          # after which it buys nothing until the next day
    pause_on_loss: bool = True                           # and pauses until you press Resume
    stop_loss: float = Field(8, ge=0, le=90)             # below the average cost. 0 is off
    take_profit: float = Field(20, ge=0, le=1000)        # above the average cost. 0 is off
    cooldown: int = Field(5, ge=0, le=60)                # days before a stock that hit its stop-loss can be bought again
    spread: float = Field(0.05, ge=0, le=5)              # between the prices to buy and to sell, in percent of the price
    slippage: float = Field(0.05, ge=0, le=5)            # how much worse than that a trade gets, in percent
    commission: float = Field(1, ge=0, le=100)           # per trade, in dollars


@dataclass
class Snapshot:
    """The account at one moment."""
    equity: float
    cash: float                                    # without what waiting buys will cost
    values: dict = field(default_factory=dict)     # stock -> what is in it, waiting buys included
    trades_today: int = 0
    loss_today: float = 0.0                        # part of the account lost since the last close
    blocked: bool = False                          # the daily loss limit was reached earlier today
    unknown: str = ""                              # why the account's value or today's loss can't be told, if it can't


def buy_price(price, limits):
    """What a share costs after half the spread and the slippage, before the commission."""
    return price * (1 + (limits.spread / 2 + limits.slippage) / 100)


def sell_price(price, limits):
    return price * (1 - (limits.spread / 2 + limits.slippage) / 100)


def fill(side, price, qty, limits):
    """(price per share with all costs in it, what the costs were in dollars)."""
    if side == "buy":
        paid = buy_price(price, limits) * qty + limits.commission
        return paid / qty, paid - price * qty
    got = sell_price(price, limits) * qty
    got -= min(limits.commission, got * 0.99)    # a commission can't make a sale cost money
    return got / qty, price * qty - got


def shares_for(equity, percent, price, limits):
    """Whole shares for a part of the account, never more than the limit for one stock."""
    room = equity * min(percent, limits.position) / 100 - limits.commission
    return max(int(room / buy_price(price, limits) + 1e-9), 0)


def check_buy(limits, now, symbol, cost, sector_of):
    """None if the buy is allowed, or (short code, why not).

    cost: with all costs. sector_of: a function that gives a stock's sector, or None if it isn't known right now.
    """
    share = lambda amount: f"{amount / now.equity:.1%}" if now.equity > 0 else "more than all"
    over = lambda amount, percent: amount > now.equity * percent / 100 + 0.005
    if now.unknown:
        return "value unknown", f"{now.unknown}, so the limits can't be checked"
    if now.blocked or now.loss_today * 100 >= limits.daily_loss:
        return "daily loss", f"the account lost {limits.daily_loss:g}% today, the daily loss limit, so it buys nothing until the next trading day"
    if now.trades_today >= limits.trades:
        return "trades", f"it already made {now.trades_today} trades today, and the limit is {limits.trades}"
    if symbol in now.values:
        return "held", "the account already owns it"
    if len(now.values) >= limits.positions:
        return "positions", f"it already owns {len(now.values)} stocks, and the limit is {limits.positions}"
    if cost > now.cash:
        return "cash", f"it costs ${cost:,.2f} and only ${max(now.cash, 0):,.2f} in cash is free"
    if over(cost, limits.position):
        return "position", f"it would put {share(cost)} of the account in one stock, and the limit is {limits.position:g}%"
    total = sum(now.values.values()) + cost
    if over(total, limits.invested):
        return "invested", f"{share(total)} of the account would be in stocks, and the limit is {limits.invested:g}%"
    sector = sector_of(symbol)
    if sector is None:
        return "sector unknown", "Yahoo didn't say which sector it is in, so the sector limit can't be checked"
    same = [(s, sector_of(s)) for s in now.values]
    if any(found is None for _, found in same):
        return "sector unknown", "Yahoo didn't say which sector every stock you own is in, so the sector limit can't be checked"
    group = cost + sum(now.values[s] for s, found in same if found == sector)
    if over(group, limits.sector):
        return "sector", f"{share(group)} of the account would be in {sector}, and the limit is {limits.sector:g}%"
    return None


def exit_levels(average, limits, own_stop=0, own_profit=0):
    """(stop-loss price, take-profit price), None where it is off. A strategy's own limit counts if it is tighter."""
    stop = min((p for p in (limits.stop_loss, own_stop) if p), default=0)
    profit = min((p for p in (limits.take_profit, own_profit) if p), default=0)
    return (average * (1 - stop / 100) if stop else None), (average * (1 + profit / 100) if profit else None)
