"""Commodity markets: prices of energy, metals, crops and livestock, their past returns, how much they swing, the futures
contracts behind them, and which ones move together.

Every source is free and needs no key:
- Yahoo, for daily futures prices, the latest ones and the single contracts
- the IMF's monthly averages through FRED, for coal and nickel. Yahoo's only coal future (MTF=F) ended in December 2025,
  and it never had one for nickel

A daily price is that of the nearest futures contract. When that one runs out the next one takes its place, and the step
between the two is in the series without anyone having gained or lost it.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

import numpy as np
import pandas as pd
import yfinance as yf
from fastapi import APIRouter, HTTPException
from yfinance.data import YfData

from backend.common import currencies
from backend.common import yahoo
from backend.common.shared import add_script, num
from backend.common.yahoo import OLD_PRICE_DAYS, RETRY_SECONDS, finished_closes, plain_days, sound
from backend.economy import economy
from backend.market.world import QUOTE_URL
from backend.news.upcoming import remember
from backend.portfolio.performance import MARKET_TIME
from backend.portfolio.risk.metrics import YEAR, today
from backend.trails import markets as how, traced

YEARS = 10
LATEST_SECONDS = 9 * 60                      # between requests for the latest prices. The page asks every 10 minutes
JUMP = 1.5                                   # a latest price this many times the last close is a mistake
MARGIN = pd.DateOffset(years=1, days=20)     # so that the first year has the end of the one before it
SWING_DAYS = 63                              # about three months, for the line of past volatility
MONTHS = 60                                  # that the month-to-month numbers look back
FEW_DAYS, FEW_MONTHS = 120, 36               # with fewer changes than this, a number about them is left out
CONTRACT_MONTHS = 25                         # how far ahead to look for futures contracts
AHEAD = {"TTF": 6}                           # Yahoo has none of its contracts later than this
FEW_CONTRACTS = 4                            # with fewer, the page says that Yahoo's list is short
LETTERS = "FGHJKMNQUVXZ"                     # the exchanges' letters for January to December
ANY = LETTERS

GROUPS = ("Energy", "Metals", "Crops", "Livestock")
# id: (name, group, unit, currency sign or "" for US cents, digits after the point, Yahoo's exchange code, contract months, exchange, contract size)
FUTURES = {
    "CL": ("Oil, WTI", "Energy", "a barrel", "$", 2, "NYM", ANY, "NYMEX, New York", "1,000 barrels"),
    "BZ": ("Oil, Brent", "Energy", "a barrel", "$", 2, "NYM", ANY, "NYMEX, New York", "1,000 barrels"),
    "NG": ("Natural gas, US (Henry Hub)", "Energy", "per million British thermal units", "$", 3, "NYM", ANY, "NYMEX, New York", "10,000 million British thermal units"),
    "TTF": ("Natural gas, Europe (TTF)", "Energy", "a megawatt hour", "€", 2, "NYM", ANY, "NYMEX, New York", "1 megawatt for every hour of the month"),
    "HO": ("Heating oil", "Energy", "a gallon", "$", 3, "NYM", ANY, "NYMEX, New York", "42,000 gallons"),
    "RB": ("Gasoline", "Energy", "a gallon", "$", 3, "NYM", ANY, "NYMEX, New York", "42,000 gallons"),
    "GC": ("Gold", "Metals", "an ounce", "$", 2, "CMX", ANY, "COMEX, New York", "100 ounces"),
    "SI": ("Silver", "Metals", "an ounce", "$", 2, "CMX", ANY, "COMEX, New York", "5,000 ounces"),
    "PL": ("Platinum", "Metals", "an ounce", "$", 2, "NYM", "FJNV", "NYMEX, New York", "50 ounces"),
    "PA": ("Palladium", "Metals", "an ounce", "$", 2, "NYM", "HMUZ", "NYMEX, New York", "100 ounces"),
    "HG": ("Copper", "Metals", "a pound", "$", 3, "CMX", ANY, "COMEX, New York", "25,000 pounds"),
    "ALI": ("Aluminum", "Metals", "a tonne", "$", 2, "CMX", ANY, "COMEX, New York", "25 tonnes"),
    "ZC": ("Corn", "Crops", "cents a bushel", "", 2, "CBT", "HKNUZ", "CBOT, Chicago", "5,000 bushels"),
    "ZW": ("Wheat", "Crops", "cents a bushel", "", 2, "CBT", "HKNUZ", "CBOT, Chicago", "5,000 bushels"),
    "ZS": ("Soybeans", "Crops", "cents a bushel", "", 2, "CBT", "FHKNQUX", "CBOT, Chicago", "5,000 bushels"),
    "KC": ("Coffee", "Crops", "cents a pound", "", 2, "NYB", "HKNUZ", "ICE, New York", "37,500 pounds"),
    "SB": ("Sugar", "Crops", "cents a pound", "", 2, "NYB", "HKNV", "ICE, New York", "112,000 pounds"),
    "CC": ("Cocoa", "Crops", "a tonne", "$", 0, "NYB", "HKNUZ", "ICE, New York", "10 tonnes"),
    "CT": ("Cotton", "Crops", "cents a pound", "", 2, "NYB", "HKNVZ", "ICE, New York", "50,000 pounds"),
    "LE": ("Live cattle", "Livestock", "cents a pound", "", 2, "CME", "GJMQVZ", "CME, Chicago", "40,000 pounds"),
    "HE": ("Lean hogs", "Livestock", "cents a pound", "", 2, "CME", "GJKMNQVZ", "CME, Chicago", "40,000 pounds")}
# id: (name, group, unit, sign, digits, FRED's name)
MONTHLY = {"COAL": ("Coal, Australia", "Energy", "a tonne", "$", 2, "PCOALAUUSDM"), "NICKEL": ("Nickel", "Metals", "a tonne", "$", 0, "PNICKUSDM")}
START = {"ALI": pd.Timestamp(2019, 7, 1)}    # before this it hardly traded, and Yahoo's prices have gaps and jumps
ORDER = ["CL", "BZ", "HO", "RB", "NG", "TTF", "COAL", "GC", "SI", "PL", "PA", "HG", "ALI", "NICKEL", "ZC", "ZW", "ZS", "KC", "SB", "CC", "CT", "LE", "HE"]
OTHERS = {"^GSPC": "S&P 500", "DX-Y.NYB": "US dollar"}    # to compare with

log = logging.getLogger("uvicorn.error")


# ------------------------------------------------------------------ downloads
class Daily:
    """Keeps an answer for the rest of the New York day. After a failure it waits before it asks again, and gives the older answer if there is one."""
    def __init__(self):
        self.kept, self.failed, self.locks, self.lock = {}, {}, {}, Lock()

    def get(self, key, fetch):
        with self.lock:
            lock = self.locks.setdefault(key, Lock())
        with lock:
            day, value = self.kept.get(key, (None, None))
            if day == today() or time.time() - self.failed.get(key, 0) < RETRY_SECONDS:
                return value
            try:
                value = fetch()
                if value is None or not len(value):
                    raise ValueError("an empty answer")
            except Exception as e:
                log.warning("Commodities: couldn't read %s: %s", key, e)
                self.failed[key] = time.time()
                return value
            self.kept[key] = today(), value
            return value


daily = Daily()


def fetch_monthly(name):
    start = (today() - pd.DateOffset(years=YEARS) - MARGIN).date()
    rows = economy.read_fred(economy.ask(economy.FRED_URL.format(id=name, start=start)).text)[name]
    return pd.Series([v for _, v in rows], index=pd.DatetimeIndex([d for d, _ in rows]))


def load(key):
    """The prices of one commodity by day, or by month for the monthly ones. None without an answer."""
    if key in MONTHLY:
        return daily.get(key, lambda: fetch_monthly(MONTHLY[key][5]))
    symbol, start = key if key in OTHERS else f"{key}=F", today() - pd.DateOffset(years=YEARS) - MARGIN
    first_time = symbol not in yahoo.failed
    closes = finished_closes(symbol, start)
    if closes is None and first_time:    # Yahoo sometimes sends no past prices for a future, and all of them when asked again
        yahoo.failed.pop(symbol, None)
        closes = finished_closes(symbol, start)
    return closes if closes is None or key not in START else closes[closes.index >= START[key]]


def load_all():
    keys = [*ORDER, *OTHERS]
    with ThreadPoolExecutor(8) as pool:
        found = dict(zip(keys, pool.map(load, keys)))
    return {k: closes for k, closes in found.items() if closes is not None and len(closes) > 1}


def fetch_latest():
    """{id: (price, time)} of every future, with one request."""
    names = {f"{key}=F": key for key in FUTURES}
    reply = YfData().get_raw_json(QUOTE_URL, params={"symbols": ",".join(names)})    # yfinance has the key that Yahoo wants for this
    found = {}
    for q in reply["quoteResponse"]["result"]:
        price, at, key = num(q.get("regularMarketPrice")), num(q.get("regularMarketTime")), names.get(q.get("symbol"))
        if key and price and price > 0 and at and q.get("currency"):
            found[key] = price / currencies.learn(q["symbol"], q["currency"])[1], at
    if not found:
        raise ValueError("no prices")
    return found


def with_latest(prices, latest):
    """The same prices with that of the day that is still going on at the end, and the time of the newest one."""
    found, newest = dict(prices), None
    for key, (price, at) in latest.items():
        closes = prices.get(key)
        if closes is None:
            continue
        day = pd.Timestamp(at, unit="s", tz="UTC").tz_convert(MARKET_TIME).tz_localize(None).normalize()
        if day > closes.index[-1] and 1 / JUMP < price / closes.iloc[-1] < JUMP:
            found[key] = pd.concat([closes, pd.Series([price], index=pd.DatetimeIndex([day]))])
        newest = max(newest or 0, at)
    return found, newest


# ------------------------------------------------------------------ working the figures out
def before(closes, day):
    """The last price up to a day, or None if the prices only start later or have a gap of more than a month there."""
    earlier = closes[closes.index <= day]
    return float(earlier.iloc[-1]) if len(earlier) and (day - earlier.index[-1]).days <= 35 else None


def moves(closes):
    """The change over each period up to the newest price. Over more than one year it is per year."""
    last, now = closes.index[-1], float(closes.iloc[-1])
    starts = {"month": last - pd.DateOffset(months=1), "ytd": pd.Timestamp(last.year - 1, 12, 31), "year": last - pd.DateOffset(years=1),
              "five": last - pd.DateOffset(years=5), "ten": last - pd.DateOffset(years=10)}
    found = {name: before(closes, day) for name, day in starts.items()}
    power = {"five": 1 / 5, "ten": 1 / 10}
    return {name: None if then is None else (now / then) ** power.get(name, 1) - 1 for name, then in found.items()}


def by_year(closes, first):
    """{year: change from the last price of the year before to the last one of this year}, from the year first."""
    ends = closes.groupby(closes.index.year).last()
    return {int(year): float(ends[year] / ends[year - 1] - 1) for year in ends.index if year >= first and year - 1 in ends.index}


def month_averages(closes, now, monthly=False):
    """The average price of every finished month, by its first day, so that daily prices can be put next to monthly averages."""
    if monthly:
        return closes
    found = closes.groupby(closes.index.to_period("M").to_timestamp()).mean()
    return found[found.index < pd.Timestamp(now.year, now.month, 1)]


def steps(closes):
    return np.log(closes).diff().dropna()


def swing(closes):
    """Volatility: how far the daily changes of the past year spread, as a part of the price per year."""
    changes = steps(closes).iloc[-YEAR:]
    return float(changes.std() * YEAR ** 0.5) if len(changes) >= FEW_DAYS else None


def past_swings(closes):
    """The same over each three months, once a week."""
    found = (steps(closes).rolling(SWING_DAYS).std() * YEAR ** 0.5).dropna()
    return thin(found)


def month_swing(averages):
    """The middle size of a month's change, up or down, over the past five years."""
    changes = averages.pct_change(fill_method=None).dropna().iloc[-MONTHS:]
    return float(changes.abs().median()) if len(changes) >= FEW_MONTHS else None


def thin(closes):
    """The last value of each week, which is as much as a chart of ten years can show."""
    return closes.groupby(closes.index.to_period("W")).tail(1)


def rows_of(closes, digits=4):
    return [[f"{d:%Y-%m-%d}", round(float(v), digits)] for d, v in closes.items()]


def correlations(columns, count, few):
    """How the changes of each two move together over the last count of them, on days or months that all of them have. None with too few.

    columns: {id: prices}
    """
    together = pd.DataFrame(columns).dropna()
    changes = np.log(together).diff().dropna().iloc[-count:]
    if len(changes) < few or len(changes.columns) < 2:
        return None
    return {"ids": list(changes.columns), "matrix": [[num(round(v, 3)) if v == v else None for v in row] for row in changes.corr().to_numpy().tolist()],
            "from": f"{changes.index[0]:%Y-%m-%d}", "to": f"{changes.index[-1]:%Y-%m-%d}", "count": len(changes)}


def about(key):
    name, group, unit, sign, digits = (FUTURES.get(key) or MONTHLY[key])[:5]
    return {"id": key, "name": name, "group": group, "unit": unit, "sign": sign, "digits": digits, "monthly": key in MONTHLY}


def overview_of(prices, now, latest=None):
    """Everything the page shows at first. prices: from load_all. latest: from fetch_latest, for prices and changes. How much
    something swings and what moves together only use finished days."""
    current, at = with_latest(prices, latest or {})
    rows, averages, first = [], {}, now.year - YEARS
    for key, closes in prices.items():
        monthly = key in MONTHLY
        averages[key] = month_averages(closes, now, monthly)
        if key in OTHERS:
            continue
        finished, closes = closes, current[key]
        year = closes[closes.index > closes.index[-1] - pd.DateOffset(years=1)]
        rows.append({**about(key), "price": float(closes.iloc[-1]), "date": f"{closes.index[-1]:%Y-%m-%d}", "low": float(year.min()), "high": float(year.max()),
                     "old": (now - closes.index[-1]).days > (100 if monthly else OLD_PRICE_DAYS), "moves": moves(closes),
                     "years": by_year(closes, first), "swing": None if monthly else swing(finished), "month_swing": month_swing(averages[key]),
                     "points": rows_of(closes if monthly else thin(closes))})
    fresh = {k: c for k, c in prices.items() if k not in MONTHLY and (now - c.index[-1]).days <= OLD_PRICE_DAYS}    # one that ended would leave no days in common
    return {"rows": rows, "at": at, "years": list(range(first, now.year + 1)), "names": OTHERS, "missing": [about(k)["name"] for k in ORDER if k not in prices],
            "days": correlations(fresh, YEAR, FEW_DAYS),
            "months": correlations({k: a for k, a in averages.items() if len(a) > FEW_MONTHS}, MONTHS, FEW_MONTHS)}


# ------------------------------------------------------------------ futures contracts
def contracts_of(key, now):
    """[(first day of the delivery month, Yahoo's name)] of the contracts that can exist in the coming two years."""
    exchange, letters = FUTURES[key][5:7]
    months = [pd.Timestamp(now.year, now.month, 1) + pd.DateOffset(months=i) for i in range(AHEAD.get(key, CONTRACT_MONTHS) + 1)]
    return [(m, f"{key}{LETTERS[m.month - 1]}{m.year % 100:02d}.{exchange}") for m in months if LETTERS[m.month - 1] in letters]


def fetch_contract(symbol):
    """Its closes and traded contracts of the past three months, or None if Yahoo doesn't have it."""
    data = yf.Ticker(symbol).history(period="3mo", auto_adjust=False)
    if data.empty or not data.Close.notna().any():
        return None
    data = plain_days(sound(data, ["Close"], symbol))
    data = data[data.index < today()]
    return data[["Close", "Volume"]] if len(data) else None


def curve_of(found):
    """The contracts with a price on the newest day, and what each cost a month before. found: [(delivery month, table)]"""
    if not found:
        return None
    newest = max(table.index[-1] for _, table in found)
    then, rows = newest - pd.DateOffset(months=1), []
    for month, table in found:
        traded = table.Volume[table.index > then].sum()
        if table.index[-1] == newest and traded > 0:    # without any trade its price is only an estimate
            old = table.Close[table.index <= then]
            rows.append({"month": f"{month:%Y-%m-%d}", "price": float(table.Close.iloc[-1]), "traded": int(traded),
                         "before": float(old.iloc[-1]) if len(old) and (then - old.index[-1]).days <= OLD_PRICE_DAYS else None})
    return {"day": f"{newest:%Y-%m-%d}", "before": f"{then:%Y-%m-%d}", "rows": rows, "slope": slope(rows)} if rows else None


def slope(rows):
    """The price a year further ahead against the nearest one. A whole year, because gas in winter always costs more than in summer."""
    first = pd.Timestamp(rows[0]["month"])
    months = lambda r: (pd.Timestamp(r["month"]).year - first.year) * 12 + pd.Timestamp(r["month"]).month - first.month
    year = min(rows, key=lambda r: abs(months(r) - 12))
    return {"from": rows[0]["month"], "to": year["month"], "change": year["price"] / rows[0]["price"] - 1} if abs(months(year) - 12) <= 1 else None


def fetch_curve(key):
    wanted = contracts_of(key, today())

    def one(contract):
        try:
            return contract[0], fetch_contract(contract[1])
        except Exception as e:
            log.warning("Commodities: couldn't read %s: %s", contract[1], e)
            return contract[0], None

    with ThreadPoolExecutor(8) as pool:
        return curve_of([(month, table) for month, table in pool.map(one, wanted) if table is not None])


# ------------------------------------------------------------------ web
router = APIRouter()
add_script(router, "commodities/commodities.js")


@router.get("/api/commodities")
@traced(how.commodities)
def commodities():
    prices = load_all()
    if not any(key in prices for key in ORDER):
        raise HTTPException(502, "Neither Yahoo nor FRED sent any prices. Try again in 15 minutes")
    return overview_of(prices, today(), remember(("commodity prices",), fetch_latest, LATEST_SECONDS)[0])


@router.get("/api/commodities/{key}")
@traced(how.commodity)
def commodity(key: str):
    """The past volatility of one commodity, and its futures contracts."""
    if key not in ORDER:
        raise HTTPException(404, "No such commodity")
    if key in MONTHLY:
        return {"swings": [], "contract": None, "curve": None}
    closes = load(key)
    curve = daily.get(f"contracts of {key}", lambda: fetch_curve(key))
    return {"swings": [] if closes is None or len(closes) <= SWING_DAYS else rows_of(past_swings(closes)),
            "contract": {"exchange": FUTURES[key][7], "size": FUTURES[key][8], "symbol": key}, "curve": curve, "few": FEW_CONTRACTS}
