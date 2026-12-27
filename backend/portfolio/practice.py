"""Short selling and trading options with paper money: placing the trades, and what happens to them later by itself.

positions.py works out what they are worth and how much cash has to back them. This file saves new trades, ends options on
their last day, reads option prices, and buys positions back when the cash behind them runs low. The last two happen in a
background thread, and also whenever the page asks for the account, so an option that expired while the app was closed
ends with the closing price of its last day at the next start.

On its last day, an option is worth what it would bring in if it was used then. That amount is paid in cash, with two
exceptions, as in a real account: a sold call takes the shares you own at the strike, and a sold put without a bought one
buys the shares at the strike.
"""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from datetime import date, datetime, timedelta
from threading import Lock

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.bonds import bond_positions
from backend.bonds.bond_positions import label
from backend.common import currencies
from backend.common.currencies import money
from backend.forecast.forecast_models.options import option_price
from backend.options.options import STRATEGIES, get_chain
from backend.portfolio import portfolios
from backend.portfolio.performance import MARKET_TIME, trading_date
from backend.trade.orders import SPLIT_JUMP, is_open
from backend.portfolio.positions import (EXPIRED, FORCED, LEAST, SETTLE_MINUTES, SHARES, TINY, Series, clock, ends, insert_option, insert_short, intrinsic, keep_price,
                       name, shares_ahead, strike_text, utc, written)
from backend.common.shared import add_script
from backend.common.yahoo import is_old

CHECK_SECONDS = 5 * 60          # while the market is open
QUIET_SECONDS = 30 * 60         # while it is closed
LATE_MINUTES = 45               # after the close, for the last prices and for options that expired that day
ASK_SECONDS = 4 * 60            # between two requests for the same options, also after a failed one
RETRY_SECONDS = 10 * 60         # before it looks again for the closing price of an expired option
SHOW_FORCED_DAYS = 7
MOST_CONTRACTS = 1000

log = logging.getLogger("uvicorn.error")


class Short(BaseModel):
    symbol: str
    side: str = Field(pattern="^(short|cover)$")
    qty: int = Field(gt=0, le=1_000_000)
    preview: bool = False       # only says what it would do


class Leg(BaseModel):
    kind: str = Field(pattern="^(call|put)$")
    strike: float = Field(gt=0, le=1e6)
    contracts: int = Field(ge=-MOST_CONTRACTS, le=MOST_CONTRACTS)    # below zero to sell


class OptionTrade(BaseModel):
    symbol: str
    expiry: date
    legs: list[Leg] = Field(min_length=1, max_length=4)
    shares: int = Field(0, ge=0, le=1_000_000)    # to buy together with them
    strategy: str = ""
    preview: bool = False


class Close(BaseModel):
    symbol: str
    kind: str = Field(pattern="^(call|put)$")
    strike: float
    expiry: date
    contracts: float | None = Field(None, gt=0, allow_inf_nan=False)    # None for all of them
    preview: bool = False


# ------------------------------------------------------------------ whether a trade fits the cash
def own(amount):
    return money(amount, portfolios.current().currency)


def too_little(now, needed):
    """Why there isn't enough cash for something. now: account's answer in app.py."""
    if now["book"].empty or now["cash"] - now["free"] < 0.005:
        return "Not enough cash"
    return (f"Not enough free cash. This needs {own(needed)}, and you have {own(max(now['free'], 0))}. "
            f"{own(now['cash'] - now['free'])} of your {own(now['cash'])} in cash has to stay, because it backs your short positions and sold options.")


def owned(now):
    return {symbol: qty for symbol, (qty, _) in now["positions"].items()}


def why_not(now, symbol, side, qty, price):
    """Why these shares can't be bought or sold, or None. price is in the portfolio's currency."""
    if side == "buy":
        if symbol in now["book"].shorts:
            return f"You are short {now['book'].shorts[symbol][0]:,} {symbol}. Buy those back first, with Short or buy back."
        return too_little(now, qty * price) if qty * price > now["free"] else None
    held = owned(now)
    if qty > held.get(symbol, 0):
        return "Not enough shares"
    free = now["cash"] + qty * price - now["book"].tied({**held, symbol: held[symbol] - qty})
    if free < -0.005 and free < now["free"]:
        return f"These shares back a call you sold on {symbol}. Close that option first, under Short positions and options in the Portfolio tab."
    return None


def check_room(before, after):
    """Refuses a trade that would leave less than nothing in free cash. One that improves things is always fine."""
    if after["free"] < -0.005 and after["free"] < before["free"] - 0.005:
        raise HTTPException(400, too_little(before, before["free"] - after["free"]))


# ------------------------------------------------------------------ option prices
def session_day(chain):
    return datetime.fromisoformat(chain["at"]).astimezone(MARKET_TIME).date().isoformat()


def find_option(chain, kind, strike):
    row = next((r for r in chain["rows"] if abs(r["strike"] - strike) < 0.006), None)
    return row and row[kind]


def traded_today(option, chain):
    """Whether the last trade is from the same day as the stock's price, so that the two fit together."""
    return bool(option["last"] and option["traded"]) and datetime.fromisoformat(option["traded"]).astimezone(MARKET_TIME).date().isoformat() == session_day(chain)


def worth(option, chain, series):
    """What an option is worth: between bid and ask, or its last trade of the day, or what the options near today's price imply. Or None."""
    if option and option["quoted"]:
        return option["price"]
    least = intrinsic(series.kind, chain["stock"], series.strike)
    if option and traded_today(option, chain):
        return max(option["last"], least)
    if chain["volatility"]:
        return max(option_price(series.kind, chain["stock"], series.strike, max(chain["years"], 0), chain["rate"], chain["volatility"], chain["dividend"]), least)
    return None


def fill(option, chain, buying, what):
    """The price in US dollars at which an option can be traded now. You buy at the ask and sell at the bid."""
    if option:
        price = option["ask" if buying else "bid"]
        if price:
            return price
        if option["ask"] and not buying:
            raise HTTPException(400, f"Nobody is offering to buy the {what} right now, so it can't be sold")
        if traded_today(option, chain):
            return option["last"]
    raise HTTPException(400, f"There is no current price for the {what}. Nobody quotes it, and it didn't trade that day. Try again while the market is open, or pick another one.")


class Practice:
    """connect, clean and account: app.py's. load: the saved trades and market_data, without ending expired options first."""
    def __init__(self, connect, clean, load, account):
        self.connect, self.clean, self.load, self.account = connect, clean, load, account
        self.asked = {}         # {(symbol, expiry): when its options were last asked for}
        self.asking = Lock()    # several sections of the page load at the same moment
        self.looked = {}        # {(portfolio, expired options): when it last looked for their closing price}
        self.jumped = {}        # {key: when its price was first seen after a jump}
        self.wake = threading.Event()
        self.stopping = False
        self.router = APIRouter(lifespan=self.lifespan)
        add_script(self.router, "portfolio/positions.js")
        for path, work in (("/api/short", self.short), ("/api/options/trade", self.trade_options), ("/api/options/close", self.close_option)):
            self.router.add_api_route(path, work, methods=["POST"])

    # Reading prices

    def refresh(self, book):
        """Reads the prices of the options you have from Yahoo and saves them, unless that happened a moment ago."""
        groups = {}
        for series in book.options:
            if book.now < ends(series.expiry):
                groups.setdefault((series.symbol, series.expiry), []).append(series)
        with self.asking:
            due = [g for g in groups if time.time() - self.asked.get(g, 0) >= ASK_SECONDS]
            if not due:
                return
            with ThreadPoolExecutor(4) as pool:
                chains = list(pool.map(self.chain_or_none, due))
            with closing(self.connect()) as con:
                for group, chain in zip(due, chains):
                    self.asked[group] = time.time()
                    for series in groups[group] if chain else ():
                        price = worth(find_option(chain, series.kind, series.strike), chain, series)
                        if price is not None:
                            keep_price(con, series, price, chain["stock"], datetime.fromisoformat(chain["at"]))

    @staticmethod
    def chain_or_none(group):
        try:
            return get_chain(*group)
        except Exception:    # the last known price is carried on instead
            return None

    # Requests from the page

    def shown(self, now):
        """What /api/portfolio says about short positions and options."""
        book = now["book"]
        if book.empty:
            return {"shorts": [], "options": [], "others": 0, "backing": 0, "missing_cash": 0, "forced": [], "other_trades": [], "other_cash": {}, "owed": [],
                    "bonds": [], "currencies": [], "bond_value": 0, "currency_value": 0, "interest": [], "repaid": [], "bond_trades": [], "currency_trades": []}
        shorts, least = book.short_list(), {r["key"]: r for r in book.ties(owned(now), LEAST)}
        for row in shorts:
            row["bought_back_at"] = self.limit_price(now, least, row["symbol"])
        rows = book.history()
        since = utc(clock() - timedelta(days=SHOW_FORCED_DAYS))
        side = lambda trades: sum(float(q) * p * (1 if way == "sell" else -1) for _, _, way, q, p in trades)
        in_lists = lambda payments: [{k: v for k, v in p.items() if k != "key"} for p in payments]
        # others is everything that isn't shares or cash. The sections that only know those count it as cash
        return {"bonds": book.bond_list(), "currencies": book.money_list(), "bond_value": book.bond_value(), "currency_value": book.money_value(), "interest": in_lists(book.interest), "repaid": in_lists(book.repaid),
                "bond_trades": [{**{k: r[k] for k in ("id", "ts", "bond", "side", "face", "price", "accrued", "factor", "value", "currency")}, "name": label(r["details"])} for r in reversed(book.bond_rows)],
                "currency_trades": book.currency_rows[::-1],
                "shorts": shorts, "options": book.option_list(), "others": book.value(), "backing": now["cash"] - now["free"], "missing_cash": max(-now["free"], 0),
                "forced": [r for r in rows if r["note"] == FORCED and r["ts"] >= since], "other_trades": rows, "owed": book.dividends,
                "other_cash": {"shorts": side(book.short_trades), "options": side(book.option_trades), "owed": sum(d["amount"] for d in book.dividends),
                               "bonds": side(book.bond_trades), "interest": sum(p["amount"] for p in book.interest), "currencies": side(book.currency_trades)}}

    @staticmethod
    def limit_price(now, least, symbol):
        """The stock price above which the app buys a short position back, if nothing else changes. In the portfolio's currency."""
        mine = least[f"short:{symbol}"]
        rest = sum(r["amount"] for r in least.values()) - mine["amount"]
        return max(now["cash"] - rest, 0) / ((1 + LEAST) * mine["qty"])

    def short(self, order: Short):
        """Sells borrowed shares, or buys them back, at the latest price."""
        symbol = self.clean(order.symbol)
        self.settle_expired()
        _, data = self.load(symbol)
        closes = data[0]
        if not closes[symbol]:
            raise HTTPException(404, f"Yahoo has no prices for {symbol} right now. Check the ticker, or try again in a few minutes")
        day, price = closes[symbol][-1]
        if order.side == "short" and is_old(day):
            raise HTTPException(400, f"The newest price of {symbol} is from {written(day)}, which is too old to sell at. It may no longer trade.")
        currency = currencies.currency_of(symbol)
        local = price / currencies.rate(currency, portfolios.current().currency, day)
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")    # leaving without COMMIT undoes everything
            before = self.account(con, *data)
            if order.side == "short" and symbol in before["positions"]:
                raise HTTPException(400, f"You own {before['positions'][symbol][0]:,} shares of {symbol}. Sell those first. Shorting is for a stock you don't own.")
            have = before["book"].shorts.get(symbol, (0, 0))[0]
            if order.side == "cover" and order.qty > have:
                raise HTTPException(400, f"You are short {have:,} {symbol}, so you can buy back up to {have:,}" if have else f"You have no short position in {symbol}")
            insert_short(con, symbol, order.side, order.qty, price, currency, local)
            after = self.account(con, *data)
            check_room(before, after)
            if not order.preview:
                con.execute("COMMIT")
        found = {"symbol": symbol, "side": order.side, "qty": order.qty, "price": price, "currency": currency, "local_price": local, **self.change(before, after)}
        if symbol in after["book"].shorts:
            found["bought_back_at"] = self.limit_price(after, {r["key"]: r for r in after["book"].ties(owned(after), LEAST)}, symbol)
        return found

    @staticmethod
    def change(before, after):
        return {"cash": after["cash"] - before["cash"], "backing": after["cash"] - after["free"] - (before["cash"] - before["free"]), "free_before": before["free"], "free": after["free"],
                "profit": after["realized"] - before["realized"]}

    def trade_options(self, order: OptionTrade):
        """Buys and sells options that expire on one day, all at once or not at all."""
        symbol, expiry = self.clean(order.symbol), order.expiry.isoformat()
        if any(leg.contracts == 0 for leg in order.legs):
            raise HTTPException(400, "Enter how many contracts, as a whole number from 1")
        if len({(leg.kind, leg.strike) for leg in order.legs}) < len(order.legs):
            raise HTTPException(400, "The same option is in this twice")
        note = STRATEGIES[order.strategy]["name"] if order.strategy in STRATEGIES else ""
        chain = get_chain(symbol, expiry)
        moves = []
        for leg in order.legs:
            series = Series(symbol, leg.kind, round(leg.strike, 2), expiry)
            option = find_option(chain, leg.kind, leg.strike)
            if not option:
                raise HTTPException(400, f"There is no {leg.kind} with a strike of {strike_text(leg.strike)} on this date")
            moves.append((series, leg.contracts, fill(option, chain, leg.contracts > 0, f"{strike_text(leg.strike)} {leg.kind}"), worth(option, chain, series)))
        return self.save_options(symbol, chain, moves, note, order.shares, order.preview)

    def close_option(self, order: Close):
        """Ends an option you have, or part of it, by trading the other way."""
        series = Series(self.clean(order.symbol), order.kind, round(order.strike, 2), order.expiry.isoformat())
        trades, data = self.load()
        with closing(self.connect()) as con:
            book = self.account(con, *data, trades=trades)["book"]
        if series not in book.options:
            raise HTTPException(400, "You don't have this option anymore")
        held = book.options[series][0] / SHARES
        contracts = abs(held) if order.contracts is None else order.contracts
        if contracts > abs(held) + TINY:
            raise HTTPException(400, f"You have {abs(held):g} of these contracts")
        if abs(contracts - abs(held)) > TINY and contracts % 1:
            raise HTTPException(400, "Enter whole contracts, or all of them")
        if book.now >= ends(series.expiry):
            raise HTTPException(400, "This option has expired. It ends by itself once the closing price of its last day is known.")
        buying = held < 0
        chain = self.chain_or_none((series.symbol, series.expiry))
        option = chain and find_option(chain, series.kind, series.strike)
        if option:
            price, middle = fill(option, chain, buying, name(series)), worth(option, chain, series)
        else:    # Yahoo doesn't list it, for example after an odd split. Then nothing but the estimate is left
            price = middle = book.option_usd(series)[0]
            chain = {"stock": book.usd_closes(series.symbol)[-1][1] if data[0].get(series.symbol) else book.known[series][-1].stock, "at": book.now.isoformat()}
        return self.save_options(series.symbol, chain, [(series, contracts if buying else -contracts, price, middle)], "", 0, order.preview, estimated=not option)

    def save_options(self, symbol, chain, moves, note, shares, preview, estimated=False):
        """moves: [(series, contracts, price, what it is worth), ...], in US dollars. shares: how many to buy together with them."""
        self.settle_expired()
        _, data = self.load(symbol)
        closes = data[0]
        rate = currencies.rate("USD", portfolios.current().currency)
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            before = self.account(con, *data)
            if shares:
                if not closes[symbol] or is_old(closes[symbol][-1][0]):
                    raise HTTPException(400, f"There is no current price for {symbol}, so the shares can't be bought")
                price = closes[symbol][-1][1]
                if symbol in before["book"].shorts:
                    raise HTTPException(400, why_not(before, symbol, "buy", shares, price))
                con.execute("INSERT INTO main.trades (portfolio, symbol, side, qty, price, currency, local_price) VALUES (this_portfolio(), ?, 'buy', ?, ?, 'USD', ?)",
                            (symbol, shares, price, price / rate))
            for series, contracts, price, middle in moves:
                if not preview and middle is not None and not estimated:
                    keep_price(con, series, middle, chain["stock"], datetime.fromisoformat(chain["at"]))
                insert_option(con, series, "buy" if contracts > 0 else "sell", abs(contracts), price * rate, price, chain["stock"], note)
            after = self.account(con, *data)
            check_room(before, after)
            if not preview:
                con.execute("COMMIT")
        open_ended = any(r["back"] is not None and not isinstance(r["key"], str) and r["key"].symbol == symbol for r in after["book"].ties(owned(after)))
        return {"symbol": symbol, "legs": [{**series._asdict(), "name": name(series), "contracts": contracts, "local_price": price, "total": -contracts * SHARES * price * rate} for series, contracts, price, _ in moves],
                "shares": shares, "share_price": closes[symbol][-1][1] if shares else None, "estimated": estimated, "note": note, "open_ended": open_ended, **self.change(before, after)}

    # What happens by itself

    def settle_expired(self):
        """Ends the current portfolio's options whose last day is over."""
        moment = clock()
        with closing(self.connect()) as con:
            open_ones = con.execute("SELECT symbol, expiry, SUM(CASE side WHEN 'buy' THEN qty ELSE -qty END) AS held FROM option_trades WHERE expiry <= ? "
                                    "GROUP BY symbol, kind, strike, expiry HAVING ABS(held) > 0.000001", (moment.astimezone(MARKET_TIME).date().isoformat(),)).fetchall()
        waiting = tuple(sorted({(s, e) for s, e, _ in open_ones if moment >= ends(e) + timedelta(minutes=SETTLE_MINUTES)}))
        key = portfolios.current().id, waiting
        if not waiting or time.time() - self.looked.get(key, 0) < RETRY_SECONDS:
            return
        self.looked[key] = time.time()
        try:
            _, data = self.load()
        except HTTPException:
            del self.looked[key]
            raise
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            self.settle(con, data)
            con.execute("COMMIT")

    def settle(self, con, data):
        now = self.account(con, *data)
        book, held, cash = now["book"], owned(now), now["cash"]
        due = sorted(book.due(), key=lambda d: (d[0].expiry, d[1] < 0, d[0].strike))    # bought ones first, because their cash may be needed
        bought_puts = {}
        for series, shares, _ in due:
            if series.kind == "put" and shares > 0:
                bought_puts[series.symbol, series.expiry] = bought_puts.get((series.symbol, series.expiry), 0) + shares
        for series, shares, close in due:
            symbol, rate = series.symbol, book.usd(series.expiry)
            value = intrinsic(series.kind, close, series.strike)
            cash += shares * value * rate
            if value > 0 and shares < 0:
                if series.kind == "call":
                    move = min(-shares, held.get(symbol, 0)) // SHARES * SHARES
                else:
                    paired = min(-shares, bought_puts.get((symbol, series.expiry), 0))
                    bought_puts[symbol, series.expiry] = bought_puts.get((symbol, series.expiry), 0) - paired
                    move = (-shares - paired) // SHARES * SHARES
                    if symbol in book.shorts or move * close * rate > cash + 0.005:
                        move = 0
                move = int(move)
            else:
                move = 0
            stamp, trade_id = utc(ends(series.expiry)), None
            if move:
                latest = con.execute("SELECT MAX(ts) FROM trades").fetchone()[0]    # trades are kept in order
                traded = max(stamp, latest or stamp)
                ahead = shares_ahead(book.splits.get(symbol, ()), book.usd_closes(symbol), trading_date(traded), close)
                if (move / ahead).denominator == 1:
                    side = "sell" if series.kind == "call" else "buy"
                    trade_id = con.execute("INSERT INTO main.trades (portfolio, ts, symbol, side, qty, price, currency, local_price) VALUES (this_portfolio(), ?, ?, ?, ?, ?, 'USD', ?)",
                                           (traded, symbol, side, int(move / ahead), close * rate * float(ahead), close * float(ahead))).lastrowid
                    held[symbol] = held.get(symbol, 0) + (move if side == "buy" else -move)
                    cash += move * close * rate * (1 if side == "sell" else -1)
            ahead = float(shares_ahead(book.splits.get(symbol, ()), book.usd_closes(symbol), series.expiry, close))    # the row is written in that day's shares
            insert_option(con, series._replace(strike=round(series.strike * ahead, 2)), "buy" if shares < 0 else "sell", abs(shares) / SHARES / ahead, value * rate * ahead, value * ahead, close * ahead,
                          EXPIRED, stamp, trade_id)

    def check_all(self):
        """The day's prices of bonds, and every portfolio with short positions or options. Trouble with one of them doesn't hold up the others."""
        try:
            bond_positions.refresh(self.connect)    # so that a day's price is saved even if nobody looks at the page
        except Exception:
            log.exception("Saving the prices of your bonds failed")
        for portfolio in portfolios.every(self.connect):
            with portfolios.use(portfolio):
                try:
                    with closing(self.connect()) as con:
                        if not con.execute("SELECT EXISTS (SELECT 1 FROM short_trades) OR EXISTS (SELECT 1 FROM option_trades)").fetchone()[0]:
                            continue
                    self.settle_expired()
                    self.buy_back()
                except HTTPException as e:
                    log.warning("Short positions and options of %s weren't checked: %s", portfolio.name, e.detail)
                except Exception:
                    log.exception("Checking the short positions and options of %s failed", portfolio.name)

    def buy_back(self):
        """Closes the largest positions that can lose without a limit, until enough cash is behind the rest."""
        _, data = self.load()
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            skipped = set()
            while True:
                now = self.account(con, *data)
                book, ties = now["book"], now["book"].ties(owned(now), LEAST)
                if now["cash"] >= sum(r["amount"] for r in ties) - 0.005:
                    break
                able = [r for r in ties if r["back"] is not None and r["key"] not in skipped]
                if not able:
                    break
                worst = max(able, key=lambda r: r["amount"])
                key = worst["key"]
                symbol = key.removeprefix("short:") if isinstance(key, str) else key.symbol
                if not self.sure_of(symbol, data[0].get(symbol)) or not isinstance(key, str) and book.option_usd(key)[1]:
                    skipped.add(key)
                    continue
                currency, rate = currencies.currency_of(symbol), book.rate(symbol)
                if isinstance(key, str):
                    day, price = data[0][symbol][-1]
                    insert_short(con, symbol, "cover", worst["qty"], price, currency, price / currencies.rate(currency, portfolios.current().currency, day), FORCED)
                else:
                    price = book.option_usd(key)[0]
                    insert_option(con, key, "buy", worst["qty"] / SHARES, price * rate, price, book.price(symbol) / rate, FORCED)
                log.info("Bought back %s, because too little cash was left behind it", symbol if isinstance(key, str) else name(key))
            con.execute("COMMIT")

    def sure_of(self, symbol, closes):
        """False without a recent price, and in the first hour after a jump, because it can be a split that Yahoo hasn't reported yet."""
        if not closes or is_old(closes[-1][0]):
            return False
        if len(closes) > 1 and max(closes[-1][1] / closes[-2][1], closes[-2][1] / closes[-1][1]) > SPLIT_JUMP:
            return time.time() - self.jumped.setdefault((symbol, closes[-1][0]), time.time()) >= 3600
        return True

    @asynccontextmanager
    async def lifespan(self, app):
        self.stopping = False
        threading.Thread(target=self.run, daemon=True).start()
        yield
        self.stopping = True
        self.wake.set()

    def run(self):
        while not self.stopping:
            self.wake.clear()
            try:
                self.check_all()
            except Exception:
                log.exception("Checking the short positions and options failed")
            self.wake.wait(CHECK_SECONDS if is_open(time.time(), LATE_MINUTES) else QUIET_SECONDS)
