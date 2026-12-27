import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")    # before numpy loads. The forecast models' matrices are so small that sharing them out costs more than it saves

import yfinance as yf
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from backend.alternatives.private_investments import private_investments_router
from backend.alternatives.real_estate import real_estate_router
from backend.bonds import bond_positions
from backend.bonds.bonds import bonds_router
from backend.commodities.commodities import router as commodities_router
from backend.common import currencies
from backend.common.chart_export import router as chart_export_router
from backend.common.global_search import global_search_router
from backend.common.look import day_change, look_router
from backend.common.search import USES, Unavailable as SearchUnavailable, find
from backend.common.shared import FRONTEND, add_script, answer_errors, clean, written
from backend.common.sources import sources_router
from backend.common.tape import tape_router
from backend.common.yahoo import PRICES, Together, is_old, sound, with_todays_close
from backend.currencies.currency_market import currency_market_router
from backend.currencies.exchange import Exchange, keep_proceeds, pay_from_held
from backend.dashboard.dashboard import dashboard_router
from backend.data_models.backups import Backups
from backend.data_models.data_quality import DataQuality
from backend.data_models.model_record import ModelRecord
from backend.economy.economy import Economy
from backend.forecast.forecast import forecast_router
from backend.ideas.idea_test import router as idea_test_router
from backend.ideas.screener import Screener
from backend.ideas.sell_ideas import sell_ideas
from backend.ideas.suggest import Unavailable, suggest
from backend.market.market import Market
from backend.market.market_network import network_router
from backend.market.world import router as world_router
from backend.news.bookmarks import bookmarks_router
from backend.news.events import events_router
from backend.news.financial_calendar import calendar_router
from backend.news.news import latest_news
from backend.news.upcoming import upcoming_router
from backend.options.options import options_router
from backend.options.volatility_surface import volatility_surface_router
from backend.portfolio import portfolios
from backend.portfolio import positions
from backend.portfolio.benchmarks import benchmarks_router
from backend.portfolio.cash import cash_changes, cash_days, cash_parts, cash_router, counts_from, pay_dividends
from backend.portfolio.corporate_actions import corporate_actions_router
from backend.portfolio.holding_changes import holding_changes_router, received, saved_changes
from backend.portfolio.journal import Journal
from backend.portfolio.montecarlo import montecarlo_router
from backend.portfolio.optimize import optimize_router
from backend.portfolio.outperformance import outperformance_router
from backend.portfolio.performance import MARKET_TIME, SP500, compare, fetch_from, ranged, trading_date
from backend.portfolio.portfolio_time import portfolio_time_router
from backend.portfolio.practice import Practice, check_room, why_not
from backend.portfolio.rebalance import rebalance_router
from backend.portfolio.reinvest import Reinvest
from backend.portfolio.reports.export import export_router
from backend.portfolio.reports.report import finder
from backend.portfolio.results import results_router
from backend.portfolio.risk import risk_positions
from backend.portfolio.risk.analytics import analytics_router
from backend.portfolio.risk.metrics import metrics_router
from backend.portfolio.risk.risk import biggest_drop, spread
from backend.portfolio.splits import restate
from backend.portfolio.tax.tax import tax_router
from backend.portfolio.transactions import transactions_router
from backend.portfolio.xray import xray_router
from backend.research.backtest import MAX_WINDOW, backtest, download_from, min_days, test_start
from backend.research.company_numbers import router as company_numbers_router
from backend.research.company_research import company_research_router
from backend.research.competitors import competitors_router
from backend.research.dcf import router as dcf_router
from backend.research.dividend_center import dividend_center_router
from backend.research.earnings import Earnings
from backend.research.football_field import football_field_router
from backend.research.funds import funds_router
from backend.research.reactions import reactions_router
from backend.research.short_interest import short_interest_router
from backend.research.valuation import router as valuation_router
from backend.research.your_stocks import your_stocks_router
from backend.trade.alerts import AlertBook
from backend.trade.candles import RANGES, SIZES, candles_of
from backend.trade.compare_chart import router as compare_chart_router
from backend.trade.extended_hours import extended_hours_router
from backend.trade.orders import OrderBook
from backend.trade.seasonality import router as seasonality_router
from backend.trade.stock import details
from backend.trade.stock_risk import router as stock_risk_router
from backend.trade.technical import technical_router
from backend.trails import account as about_account, company as about_company, markets as about_markets, risk as about_risk, traced

ROOT = Path(__file__).parents[1]
DB = ROOT / "trades.db"    # next to start.bat
WATCHLIST_LIMIT = 50

downloads = Together(20)    # seconds. The page asks for everything again every 3 minutes

app = FastAPI()
answer_errors(app)
app.include_router(dcf_router)
app.include_router(valuation_router)
app.include_router(idea_test_router)
app.include_router(company_numbers_router)


def connect():
    """trades.db as the portfolio on the page sees it. See portfolios.py before you write to it."""
    con = portfolios.connect(DB)
    con.execute("CREATE TABLE IF NOT EXISTS watchlist (id INTEGER PRIMARY KEY, symbol TEXT UNIQUE)")
    return con


app.add_middleware(portfolios.ChoosePortfolio, connect=connect)


def download(symbol, period=None, adjust=True, start=None):
    """download_now, or its answer from some seconds ago: opening a page needs the same prices in many sections at once."""
    data, splits, dividends = downloads.get((symbol, period, adjust, start), lambda: download_now(symbol, period, adjust, start))
    return data.copy(), list(splits), list(dividends)


def download_now(symbol, period, adjust, start):
    """Daily prices, the stock splits among those days as (date, new shares per old share), and the dividends as (date, per share).

    Amounts are in the stock's own currency, which currencies.currency_of gives afterwards.
    """
    try:
        ticker = yf.Ticker(symbol)
        data = with_todays_close(ticker, ticker.history(period=period, start=start, auto_adjust=adjust))
        # Read before dropping the days without prices, because a split can show up before that day's first price
        splits = [(d.strftime("%Y-%m-%d"), float(r)) for d, r in data.get("Stock Splits", {}).items() if r > 0 and r != 1]
        dividends = [(d.strftime("%Y-%m-%d"), float(x)) for d, x in data.get("Dividends", {}).items() if x > 0]
        data = data if data.empty else sound(data, symbol=symbol)
        unit = None if data.empty else ticker.history_metadata["currency"]
    except Exception:
        raise HTTPException(502, "Price data unavailable, try again shortly")
    if data.empty:
        raise HTTPException(404, f"Yahoo has no prices for {symbol} right now. Check the ticker, or try again in a few minutes")
    _, units = currencies.learn(symbol, unit)
    if units != 1:    # London prices come in pence
        data = data.assign(**(data[PRICES] / units))
        dividends = [(d, x / units) for d, x in dividends]
    return data, splits, dividends


def history(symbol, period=None, adjust=True, start=None):
    return download(symbol, period, adjust, start)[0]


def dollar_history(symbol, *args, **options):
    """For the research tools that only write US dollars."""
    data = history(symbol, *args, **options)
    if currencies.currency_of(symbol) != "USD":
        raise HTTPException(400, "Only stocks that trade in US dollars work here for now")
    return data


def market_data(symbols, start):
    """Closes, splits and dividends since start for each stock, from the same download so that they agree.

    Closes and dividends are in the portfolio's currency. Also has the stocks that came from a merger or spin-off, because no trade names them,
    and the ones of your short positions and options. With bonds or other currencies, it has positions.CALENDAR for the trading days.
    """
    with closing(connect()) as con:
        more, since = positions.needed(con)
        symbols = list(dict.fromkeys([*symbols, *received(con), *sorted(more)]))
    start = min(start, fetch_from(since)) if since else start

    def load(symbol):
        try:
            data, splits, dividends = download(symbol, adjust=False, start=start)
        except HTTPException as e:
            if e.status_code == 404:
                return [], [], []    # no longer listed
            raise
        return [(d.strftime("%Y-%m-%d"), float(c)) for d, c in data.Close.items()], splits, dividends

    with ThreadPoolExecutor(8) as pool:
        loaded = dict(zip(symbols, pool.map(load, symbols)))
    target = portfolios.current().currency
    for symbol, (closes, splits, dividends) in loaded.items():
        closes, dividends = currencies.convert_market_data(symbol, closes, dividends, target, start)
        loaded[symbol] = closes, splits, dividends
    data = tuple({s: found[part] for s, found in loaded.items()} for part in range(3))
    if positions.CALENDAR in more:
        bond_positions.refresh(connect)    # the latest prices of your bonds
    if more - {positions.CALENDAR}:
        with closing(connect()) as con:
            book = positions.Book(con, *data)
        practice.refresh(book)    # the latest prices of your options
    return data


def closes_and_splits(symbols, start):
    return market_data(symbols, start)[:2]


def watch_row(symbol):
    """Latest price and the change since the previous close, not adjusted for dividends."""
    closes = history(symbol, "5d", adjust=False).Close
    price = float(closes.iloc[-1])
    change = percent = None
    if len(closes) > 1:
        previous = float(closes.iloc[-2])
        change = price - previous
        percent = change / previous * 100
    return {"symbol": symbol, "price": price, "change": change, "percent": percent, "currency": currencies.currency_of(symbol)}


def watch_row_or_error(symbol):
    try:
        return watch_row(symbol)
    except HTTPException as e:
        return {"symbol": symbol, "error": e.detail}


def saved_trades(con):
    """Every trade as (New York date, symbol, side, qty, price), oldest first."""
    rows = con.execute("SELECT ts, symbol, side, qty, price FROM trades ORDER BY id").fetchall()
    return [(trading_date(ts), *rest) for ts, *rest in rows]


def replay(trades):
    """Cash from trades alone, realized profit and open positions after trades that are all in today's shares."""
    cash = portfolios.current().start
    realized = 0
    positions = {}
    for _, symbol, side, qty, price, *_ in trades:
        held, avg = positions.get(symbol, (0, 0))
        if side == "buy":
            cash -= qty * price
            avg = (held * avg + qty * price) / (held + qty)
            held += qty
        else:
            cash += qty * price
            realized += qty * (price - avg)
            held -= qty
        positions[symbol] = (held, avg)
    return cash, realized, {s: (int(held), avg) for s, (held, avg) in positions.items() if held > 0}


def local_costs(trades, own):
    """{symbol: what the shares held now cost in the stock's own currency}, by average cost as in replay.

    trades: in today's shares, where a saved one ends with its exchange rate: what one unit of the stock's currency cost.
    own: the portfolio's currency
    """
    held = {}
    for day, symbol, side, qty, price, *rate in trades:
        shares, cost = held.get(symbol, (0, 0))
        if side == "buy":
            paid = rate[0] if rate else currencies.rate(currencies.currency_of(symbol), own, day)    # shares from a merger
            held[symbol] = shares + qty, cost + float(qty * price) / paid
        else:
            held[symbol] = shares - qty, cost * float(1 - qty / shares)
    return {symbol: cost for symbol, (_, cost) in held.items()}


def load_traded(*extra):
    """The saved trades, and market_data for every stock in them and the extra ones."""
    practice.settle_expired()    # may add a trade
    return load_saved(*extra)


def load_saved(*extra):
    with closing(connect()) as con:
        trades = saved_trades(con)
    today = trading_date(positions.utc(positions.clock()))
    return trades, market_data(sorted({*extra, *(t[1] for t in trades)}), fetch_from(trades[0][0] if trades else today))


def account(con, closes, splits, paid, trades=None):
    """The whole account after every trade, split, dividend and cash change. trades: the saved ones, if already loaded.

    trades, positions, splits and dividends in the answer are about the shares you own. Short positions, options, bonds and other currencies are in book, and
    already counted in cash and realized. free is the cash that doesn't have to back them, so what you can spend.
    """
    if any(s not in closes for s in {*received(con), *positions.needed(con)[0]}):
        raise HTTPException(503, "Your holdings changed while prices were loading. Try again.")    # a merger or spin-off was just recorded
    restated, applied, swaps = restate(saved_trades(con) if trades is None else trades, splits, closes, saved_changes(con))
    dividends = pay_dividends(con, restated, splits, paid)
    changes = cash_changes(con)
    cash, realized, held = replay(restated)
    cash += sum(d["amount"] for d in dividends) + sum(c["amount"] for c in changes)
    book = positions.Book(con, closes, splits, paid)
    cash += book.cash
    cash = cash if abs(cash) >= 0.005 else 0
    return {"cash": cash, "free": cash - book.tied({s: qty for s, (qty, _) in held.items()}), "book": book, "realized": realized + book.realized, "positions": held, "trades": restated,
            "splits": applied, "dividends": dividends, "changes": changes, "swaps": swaps}


risk_positions.setup(connect)    # where past yields for the risk of your bonds are kept


class Order(BaseModel):
    symbol: str
    side: str = Field(pattern="^(buy|sell)$")
    qty: int = Field(gt=0, le=1000000)
    held: bool = False      # pays with money held in the stock's own currency, or keeps what a sale brings in there


class Watch(BaseModel):
    symbol: str


practice = Practice(connect, clean, load_saved, account)
app.include_router(practice.router)    # short selling and options with paper money
app.include_router(Exchange(connect, load_traded, account).router)    # buying and selling bonds and other currencies with paper money
journal = Journal(connect, closes_and_splits)
app.include_router(journal.router)
app.include_router(OrderBook(connect, clean, market_data, saved_trades, account, why_not).router)    # orders that wait for a price
app.include_router(cash_router(connect, load_traded, account))    # adding and removing cash
app.include_router(Reinvest(journal.connect, load_traded, account).router)    # buys shares with dividends
app.include_router(rebalance_router(connect, clean, load_traded, account))
app.include_router(tax_router(connect, clean, load_traded, account))
app.include_router(holding_changes_router(connect, clean, load_traded, account))    # mergers and spin-offs


@app.get("/")
def index():
    # Never kept by the browser, because it names the portfolio
    return HTMLResponse(portfolios.page(FRONTEND / "index.html"), headers={"Cache-Control": "no-store"})


@app.get("/api/quote/{symbol}")
def quote(symbol: str, period: str = "1y", interval: str = "1d", outside: bool = False):
    """Candles of a day, an hour or a minute each. Days count dividends, and the shorter ones can't.

    outside: with the minutes before and after market hours. Yahoo's longer candles have too many mistakes there.
    """
    symbol = clean(symbol)
    if interval not in SIZES or period not in RANGES[interval]:
        raise HTTPException(400, "Invalid period")
    if interval != "1d":
        return {"symbol": symbol, **candles_of(symbol, interval, period, outside and interval == "1m"), "currency": currencies.currency_of(symbol)}
    data = history(symbol, period)
    candles = [
        {"time": d.strftime("%Y-%m-%d"), "open": r.Open, "high": r.High, "low": r.Low, "close": r.Close}
        for d, r in data.iterrows()
    ]
    return {"symbol": symbol, "price": candles[-1]["close"], "currency": currencies.currency_of(symbol), "candles": candles}


# Version 4.2.3 of TradingView's library. Kept here, because the page can't start without it
add_script(app, "common/lightweight-charts.js")


add_script(app, "common/fresh.js")    # updates what is on screen
add_script(app, "common/elements.js")
add_script(app, "common/search.js")
add_script(app, "common/setup.js")    # remembers how you left each tab
add_script(app, "common/time_ranges.js")    # the time ranges of the line graphs


@app.get("/api/search")
def search(q: str, use: str = ""):
    """Stocks and funds that match a company name or ticker. use: what the box needs, one of search.py's USES."""
    if use not in USES:
        raise HTTPException(400, "Unknown kind of search")
    try:
        return find(q, use)
    except SearchUnavailable:
        raise HTTPException(502, "Name search is unavailable right now. Type a ticker instead, such as AAPL.")


add_script(app, "trade/stock.js")


@app.get("/api/stock/{symbol}")
@traced(about_company.stock)
def stock(symbol: str):
    """A stock's price over the past year, its financial ratios and what the company does."""
    symbol = clean(symbol)
    found = details(symbol, history(symbol, "1y", adjust=False))
    return {**found, "currency": currencies.currency_of(symbol)}


app.include_router(look_router(clean, history))    # logos and small price lines
app.include_router(tape_router())    # the market bar above everything, and what else makes the page a terminal
app.include_router(stock_risk_router)    # equity, asset and debt beta of the stock on the chart
app.include_router(technical_router(clean, history))    # technical analysis on the price chart
app.include_router(extended_hours_router(connect, clean, history))    # prices before and after market hours
app.include_router(compare_chart_router)    # stocks and indexes as lines from the same start
app.include_router(seasonality_router)    # how a stock did in each month of the year


add_script(app, "research/backtest.js")


@app.get("/api/backtest/{symbol}")
@traced(about_company.backtest)
def run_backtest(symbol: str, period: str = "5y", fast: int = 1, slow: int = 20):
    symbol = clean(symbol)
    if period not in ("1y", "2y", "5y", "10y"):
        raise HTTPException(400, "Invalid period")
    if not 1 <= fast < slow <= MAX_WINDOW:
        raise HTTPException(400, f"Use a short average that is shorter than the long one, and a long one of up to {MAX_WINDOW} days")
    start = test_start(datetime.now(MARKET_TIME).date(), int(period[:-1]))
    data = dollar_history(symbol, start=download_from(start, slow))
    if len(data) < min_days(slow):
        raise HTTPException(400, f"{symbol} has {len(data)} days of prices, and this rule needs at least {min_days(slow)}")
    days = [d.strftime("%Y-%m-%d") for d in data.index]
    if days[-1] < start:
        raise HTTPException(400, f"{symbol} has no prices from this period")
    return {"symbol": symbol, **backtest(days, data.Open.tolist(), data.Close.tolist(), fast, slow, start)}


app.include_router(Screener(connect).router)    # stock screener and its alerts
app.include_router(competitors_router(connect, clean, dollar_history))    # companies side by side


add_script(app, "ideas/suggest.js")


@app.get("/api/suggestions")
@traced(about_markets.suggestions)
def suggestions():
    """Stocks that pass the rules in suggest.py, with whole-share amounts that fit the available cash. In US dollars, like the stocks."""
    with closing(connect()) as con:
        watched = [s for (s,) in con.execute("SELECT symbol FROM watchlist ORDER BY id")]
    account = portfolio()
    try:
        rate = currencies.rate(account["currency"], "USD")
        return suggest(watched, account["free"] * rate, account["total"] * rate, {h["symbol"]: h["value"] * rate for h in account["holdings"]})
    except Unavailable:
        raise HTTPException(502, "Company data unavailable, try again in 15 minutes")


add_script(app, "ideas/sell_ideas.js")


@app.get("/api/sell-ideas")
@traced(about_markets.sell_ideas)
def ideas_to_sell():
    """The stocks you own that the rules in sell_ideas.py would sell, all or part, and why the others stay."""
    return sell_ideas(portfolio())


@app.post("/api/trade")
def trade(order: Order):
    symbol = clean(order.symbol)
    data = load_traded(symbol, *([positions.CALENDAR] if order.held else []))[1]
    closes = data[0]
    if not closes[symbol]:
        raise HTTPException(404, f"Yahoo has no prices for {symbol} right now. Check the ticker, or try again in a few minutes")
    day, price = closes[symbol][-1]
    if order.side == "buy" and is_old(day):
        raise HTTPException(400, f"The newest price of {symbol} is from {written(date.fromisoformat(day))}, which is too old to buy at. It may no longer trade.")
    currency = currencies.currency_of(symbol)
    local = price / currencies.rate(currency, portfolios.current().currency, day)
    with closing(connect()) as con:
        con.execute("BEGIN IMMEDIATE")
        before = now = account(con, *data)
        if order.held and order.side == "buy":    # the same as exchanging that money first, at the rate of the stock's price
            pay_from_held(con, now, currency, order.qty * local, order.qty * price)
            now = account(con, *data)
        if problem := why_not(now, symbol, order.side, order.qty, price):
            raise HTTPException(400, problem)
        con.execute(
            "INSERT INTO main.trades (portfolio, symbol, side, qty, price, currency, local_price) VALUES (this_portfolio(), ?, ?, ?, ?, ?, ?)",
            (symbol, order.side, order.qty, price, currency, local),
        )
        if order.held and order.side == "sell":
            keep_proceeds(con, currency, order.qty * local, order.qty * price)
            check_room(before, account(con, *data))
        con.execute("COMMIT")
    return {"symbol": symbol, "side": order.side, "qty": order.qty, "price": price, "currency": currency, "local_price": local, "held": order.held}


def together(now):
    """The trades of shares, short sales, options, bonds and currencies in one list, oldest first. now: account's answer."""
    return sorted([*now["trades"], *now["book"].trades], key=lambda t: t[0]) if now["book"].trades else now["trades"]


def shares_only():
    """portfolio() for what only knows shares and cash. Short positions, options, bonds and other currencies count as cash, as if they were closed now."""
    now = portfolio()
    return {**now, "cash": now["cash"] + now["others"]}


def portfolio():
    mine = portfolios.current()
    saved, data = load_traded()
    closes = data[0]
    with closing(connect()) as con:
        trades = con.execute("SELECT ts, symbol, side, qty, price, id, currency, local_price FROM trades ORDER BY id DESC").fetchall()
        rates = [price / local for *_, price, _, _, local in reversed(trades)][:len(saved)]    # a trade can arrive in between
        now = account(con, *data, trades=[(*t, rate) for t, rate in zip(saved, rates)])
    cash, held, book = now["cash"], now["positions"], now["book"]
    abroad = any(currencies.currency_of(s) != mine.currency for s in held)
    local_cost = local_costs(now["trades"], mine.currency) if abroad else {}
    holdings = []
    for symbol, (qty, avg) in held.items():
        if not closes[symbol]:
            raise HTTPException(404, f"Yahoo has no prices for {symbol} right now. Check the ticker, or try again in a few minutes")
        day, price = closes[symbol][-1]
        currency = currencies.currency_of(symbol)
        row = {"symbol": symbol, "qty": qty, "avg": avg, "price": price, "value": qty * price, "pnl": qty * (price - avg),
               "price_date": day, "old_price": is_old(day),    # a stock that stopped trading keeps its last price
               "currency": currency, "rate": 1, "local_price": price, "local_avg": avg, "rate_pnl": 0}
        if currency != mine.currency:
            rate = currencies.rate(currency, mine.currency, day)
            cost = local_cost[symbol]
            # Of the profit, the part that comes from the exchange rate: what you paid, at today's rate instead of back then
            row.update(rate=rate, local_price=price / rate, local_avg=cost / qty, rate_pnl=cost * rate - qty * avg)
        holdings.append(row)
    total = cash + sum(h["value"] for h in holdings) + book.value()
    added = sum(c["amount"] for c in now["changes"])

    swapped = sum(s["moved"] for s in now["swaps"])    # cost that went from one stock to another, without any cash

    def traded(side):
        return float(sum(qty * price for _, _, s, qty, price, *_ in now["trades"] if s == side)) - swapped

    moved = [*now["dividends"], *({**d, "symbol": f"short:{d['symbol']}"} for d in book.dividends), *({**p, "symbol": p["key"]} for p in book.interest)]
    today = day_change(together(now), book.all_closes(), moved, total, [(counts_from(c["ts"]), c["amount"]) for c in now["changes"]])
    if today and not book.empty:
        today["stocks"] = book.moves(today["stocks"])
    return {"currency": mine.currency, "cash": cash, "free": now["free"], "total": total, "return": total - mine.start - added,    # added cash isn't profit
            "today": today, **practice.shown(now),
            "start": mine.start, "bought": traded("buy"), "sold": traded("sell"),
            "dividends": now["dividends"], "cash_changes": now["changes"],
            "cash_days": cash_days(mine.start, together(now), moved, now["changes"]),
            "cash_parts": cash_parts(now["trades"], {"shorts": book.short_trades, "options": book.option_trades, "bonds": book.bond_trades, "currencies": book.currency_trades},
                                     {"dividends": now["dividends"], "owed": book.dividends, "interest": book.interest}, now["changes"], now["swaps"]),
            "realized": now["realized"], "holdings": holdings, "trades": trades,
            "splits": [s for s in now["splits"] if s["symbol"] in held or s["cash"]], "missing": [s for s, rows in closes.items() if not rows and s != positions.CALENDAR]}


app.get("/api/portfolio")(traced(about_account.portfolio)(portfolio))    # portfolio() itself, which other files use, stays without the trail


app.include_router(company_research_router(connect))    # statements, estimates, owners and filings
app.include_router(funds_router())    # what funds hold and cost, and their overlap
app.include_router(short_interest_router(clean, download))    # shares sold short, days to cover and squeeze signs
app.include_router(football_field_router(connect))    # past multiples and takeovers for the football field
app.include_router(Earnings(connect).router)    # past earnings against estimates
app.include_router(AlertBook(connect, clean, download, portfolio, lambda: performance(), lambda: risk(), lambda: economy.calendar()).router)    # smart alerts
app.include_router(forecast_router(clean, shares_only))    # forecasting lab
app.include_router(options_router(clean))    # option chain, strategies and Greeks
app.include_router(volatility_surface_router(clean))    # implied volatility by strike and date
app.include_router(upcoming_router(connect, portfolio))    # earnings dates and dividend forecast


add_script(app, "portfolio/performance.js")


def account_history():
    """What compare in performance.py needs to follow the account from day to day, or None before the first trade."""
    practice.settle_expired()
    with closing(connect()) as con:
        trades = [(trading_date(ts), *rest, ts) for ts, *rest in con.execute("SELECT ts, symbol, side, qty, price FROM trades ORDER BY id")]
        first_ts = positions.first_moment(con)
    if not first_ts:
        return None
    symbols = sorted({t[1] for t in trades})
    data = market_data([SP500, *symbols], fetch_from(trading_date(first_ts)))
    closes = data[0]
    sp500 = closes.pop(SP500)
    if not sp500:
        raise HTTPException(404, f"No data for {SP500}")
    with closing(connect()) as con:
        now = account(con, *data, trades=trades)
    book = now["book"]
    timed = [(t[5] if len(t) > 5 else None, t[:5]) for t in now["trades"]]    # a split or a merger has no moment of its own
    return {"first_trade": trading_date(first_ts), "first_ts": first_ts, "trades": [t[:5] for t in together(now)], "closes": book.all_closes(), "sp500": sp500,
            # Cash added or removed before the first trade is part of the starting money
            "start": portfolios.current().start + sum(c["amount"] for c in now["changes"] if c["ts"] <= first_ts),
            "changes": [(counts_from(c["ts"]), c["amount"]) for c in now["changes"] if c["ts"] > first_ts],
            # The same with the moment of each, for the hours and minutes of a day
            "timed": [*timed, *book.timed], "timed_changes": [(c["ts"], c["amount"]) for c in now["changes"] if c["ts"] > first_ts],
            "dividends": now["dividends"], "short_dividends": book.dividends, "interest": book.interest, "missing": [s for s in symbols if not closes[s]]}


def performance():
    """Daily account value and S&P 500 comparison since the first trade."""
    past = account_history()
    if not past:
        return {"first_trade": None, "points": [], "missing": []}
    put_in = [past["start"]]
    for _, amount in past["changes"]:
        put_in.append(put_in[-1] + amount)
    points = compare(past["trades"], past["closes"], past["sp500"], past["start"], [(d["date"], d["amount"]) for d in [*past["dividends"], *past["short_dividends"], *past["interest"]]], past["changes"])
    return {"first_trade": past["first_trade"], "points": points, "put_in": put_in[-1], "most_put_in": max(put_in), "changes": len(past["changes"]),
            "missing": past["missing"]}


@app.get("/api/performance")
@traced(about_account.performance)
def performance_in(period: str = "all"):
    """performance() itself, which other files use, always has all days."""
    return ranged(performance(), period)


app.include_router(portfolio_time_router(account_history, performance))    # the account by minute, hour and day


add_script(app, "portfolio/risk/risk.js")


def risk():
    """Each stock's, sector's and cash's part of the account, and its biggest drop since the first trade."""
    now = shares_only()
    result = {**spread(now["holdings"], now["cash"], now["total"]), "first_trade": None, "drop": None}
    try:
        history = performance()
    except HTTPException as e:
        return {**result, "drop_error": e.detail}    # the rest doesn't need the daily history
    if history["points"]:
        points = history["points"]
        if len(points) > 1:
            # Prices can move between the two downloads
            if points[-1]["account"] > 0.005:
                points[-1]["growth"] *= now["total"] / points[-1]["account"]
            points[-1]["account"] = now["total"]
        result.update(first_trade=history["first_trade"], drop=biggest_drop(points))
    return result


app.get("/api/risk")(traced(about_risk.overview)(risk))


app.include_router(metrics_router(portfolio))
app.include_router(optimize_router(shares_only, connect))
app.include_router(xray_router(shares_only, connect))
app.include_router(results_router(connect, load_traded, account))
app.include_router(benchmarks_router(connect, performance))    # your return next to indices and funds
app.include_router(outperformance_router(account_history))    # why it beat or trailed an index
app.include_router(portfolios.portfolios_router(connect, lambda: DB, portfolio))
app.include_router(montecarlo_router(portfolio))
app.include_router(analytics_router(shares_only, portfolio, performance, connect, clean, load_traded, account, history))    # portfolio analytics


@app.get("/api/watchlist")
def watchlist():
    with closing(connect()) as con:
        symbols = [s for (s,) in con.execute("SELECT symbol FROM watchlist ORDER BY id")]
    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(watch_row_or_error, symbols))


@app.post("/api/watchlist")
def watch(item: Watch):
    symbol = clean(item.symbol)
    row = watch_row(symbol)
    with closing(connect()) as con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT 1 FROM watchlist WHERE symbol = ?", (symbol,)).fetchone():
            raise HTTPException(400, f"{symbol} is already on your watchlist")
        if con.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0] >= WATCHLIST_LIMIT:
            raise HTTPException(400, f"The watchlist holds up to {WATCHLIST_LIMIT} stocks. Remove one first.")
        con.execute("INSERT INTO watchlist (symbol) VALUES (?)", (symbol,))
        con.execute("COMMIT")
    return row


@app.delete("/api/watchlist/{symbol}")
def unwatch(symbol: str):
    symbol = clean(symbol)
    with closing(connect()) as con:
        con.execute("DELETE FROM watchlist WHERE symbol = ?", (symbol,))
    return {"symbol": symbol}


app.include_router(Market().router)    # market dashboard
app.include_router(world_router)    # stock indexes around the world
app.include_router(network_router(clean))    # what moves together in the market
economy = Economy(connect)
app.include_router(economy.router)    # interest rates, inflation, jobs and growth in the US and Canada
app.include_router(currency_market_router(economy, shares_only))    # exchange rates, forward rates and what your portfolio depends on
app.include_router(commodities_router)    # energy, metals, crops and livestock
app.include_router(real_estate_router(connect, portfolio))    # REITs, the housing market and your part in real estate
app.include_router(private_investments_router(connect, portfolio))    # listed private equity, and private holdings you enter
app.include_router(corporate_actions_router(connect, clean, load_traded, account))    # splits, deals, buybacks and new shares
app.include_router(dividend_center_router(portfolio))
app.include_router(reactions_router())    # what a stock does after earnings
app.include_router(events_router(connect, portfolio))    # events and news of each stock
app.include_router(bookmarks_router(connect))    # saved articles and events
app.include_router(dashboard_router(connect))    # the widgets on the dashboard
app.include_router(bonds_router(connect, portfolio))    # yield curves, credit spreads, single bonds and what rates do to yours
app.include_router(your_stocks_router(connect, portfolio, history))    # figures of your own stocks next to the empty search boxes
app.include_router(calendar_router(connect, portfolio, economy.calendar))    # earnings, dividends and announcements in one calendar
app.include_router(transactions_router(connect, load_traded, account))    # everything that moved cash or shares
app.include_router(export_router(connect, load_traded, account, portfolio, finder(app)))    # reports, and Excel and CSV files
app.include_router(chart_export_router)    # any graph as an Excel file
app.include_router(global_search_router(connect))
app.include_router(DataQuality(connect, download, portfolio).router)    # whether the data can be trusted
app.include_router(sources_router(connect))    # a click on a number shows where it came from
app.include_router(ModelRecord(connect).router)    # how good the forecasting models have been
app.include_router(Backups(lambda: DB).router)    # a copy of trades.db every day


add_script(app, "news/news.js")


@app.get("/api/news")
def news(fresh: bool = False):
    """Up to 9 recent articles about the stocks you hold or watch and the market."""
    with closing(connect()) as con:
        traded = [s for (s,) in con.execute("SELECT DISTINCT symbol FROM trades")]
        watched = [s for (s,) in con.execute("SELECT symbol FROM watchlist ORDER BY id")]
    try:
        held = [h["symbol"] for h in sorted(portfolio()["holdings"], key=lambda h: -h["value"])]
    except HTTPException:
        held = traded    # prices are unavailable, so include sold stocks rather than miss one you hold
    found = latest_news([*held, *watched], fresh)
    if found is None:
        raise HTTPException(502, "News unavailable, try again shortly")
    return found
