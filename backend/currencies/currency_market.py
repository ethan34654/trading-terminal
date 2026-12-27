"""Currency market: which currencies rise and fall, how much they move and which move together, what interest they pay, what
exchanging them later costs today, and how much of a portfolio depends on them.

Every source is free and needs no account or key:
- Yahoo, for exchange rates and for the currency futures of the Chicago Mercantile Exchange (CME)
- FRED, Eurostat and the Bank for International Settlements, for interest rates

currencies.py has the exchange rates that the rest of the app counts your money with. This is about the market around them.
"""
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import requests
import yfinance as yf
from fastapi import APIRouter, HTTPException
from scipy.cluster.hierarchy import leaves_list, linkage
from scipy.spatial.distance import squareform

from backend.common import currencies
from backend.common.shared import add_script, num
from backend.common.yahoo import Together, sound
from backend.economy import economy as statistics
from backend.market.market import changes
from backend.news.upcoming import remember
from backend.portfolio.performance import MARKET_TIME
from backend.portfolio.positions import CURRENCY_NAMES as NAMES
from backend.portfolio.xray import facts_for
from backend.research import fund_holdings
from backend.trade.stock import company
from backend.trails import markets as how, traced

INSIDE_FUNDS = {"DKK": "Danish krone", "TWD": "Taiwan dollar", "ILS": "Israeli shekel", "PLN": "Polish zloty", "THB": "Thai baht", "MYR": "Malaysian ringgit", "IDR": "Indonesian rupiah",
                "SAR": "Saudi riyal", "AED": "Emirati dirham", "TRY": "Turkish lira", "PHP": "Philippine peso", "CLP": "Chilean peso", "CZK": "Czech koruna", "HUF": "Hungarian forint",
                "KWD": "Kuwaiti dinar", "QAR": "Qatari riyal", "RON": "Romanian leu", "PEN": "Peruvian sol", "COP": "Colombian peso"}    # not in the ranking
SAME = {"CNH": "CNY"}       # the yuan outside mainland China
AVERAGE = "AVG"             # measures a currency against all of them together, so that the dollar has a place in the ranking too
YEARS = 15                  # Yahoo's rates from before 2010 have many wrong days
PRICE_SECONDS = 10 * 60
CONTRACT_SECONDS = 6 * 3600
MONTH, QUARTER, YEAR = 21, 65, 260    # weekdays. Currencies trade on nearly all of them, stocks only on about 252 a year
WRONG = 0.04                # a rate this far from the days on both sides of it is a mistake in the data

# FRED passes on the OECD's 3-month interest rates between banks. It has no current ones for the euro, the pound and the rupee
THREE_MONTH = {"IR3TIB01USM156N": "USD", "IR3TIB01JPM156N": "JPY", "IR3TIB01CAM156N": "CAD", "IR3TIB01AUM156N": "AUD", "IR3TIB01CHM156N": "CHF", "IR3TIB01NZM156N": "NZD",
               "IR3TIB01SEM156N": "SEK", "IR3TIB01NOM156N": "NOK", "IR3TIB01MXM156N": "MXN", "IR3TIB01KRM156N": "KRW", "IR3TIB01CNM156N": "CNY", "IR3TIB01ZAM156N": "ZAR"}
POUND = "IUDSOIA"           # SONIA, what banks pay each other for a night
EURO_TABLE = "irt_st_m?geo=EA&int_rt=IRT_M3"
CENTRAL_BANK = {"INR": "IN", "BRL": "BR"}    # only their central banks' rates are free and current
NO_RATE = ("SGD", "HKD")

# CME futures. All are priced as US dollars for one unit of the currency
FUTURES = {"EUR": "6E", "JPY": "6J", "GBP": "6B", "CAD": "6C", "AUD": "6A", "CHF": "6S", "NZD": "6N", "MXN": "6M"}
QUARTERS = {3: "H", 6: "M", 9: "U", 12: "Z"}
CONTRACTS = 6
ESTIMATED = ("SEK", "NOK", "ZAR")    # money moves freely in and out of these, so interest rates decide their forward rates
AHEAD = {"1 month": 30, "3 months": 91, "6 months": 182, "12 months": 365}    # days
ESTIMATE_DAYS = 91           # the interest rates are for 3 months
SPARE_DAYS = 20              # how far past the last contract its trend is followed

HEDGED = re.compile(r"\bhedged\b", re.IGNORECASE)
UNKNOWN = "?"

log = logging.getLogger("uvicorn.error")
together = Together(30)


# ------------------------------------------------------------------ exchange rates
def without_mistakes(rates):
    """Leaves out days that no other day agrees with, such as a franc that costs 8% less for one day. The newest two stay, because
    nothing shows yet whether they are right."""
    rates = rates[~((rates.index.month == 1) & (rates.index.day == 1))]    # no market is open, and Yahoo often has a wrong rate
    usual = rates.rolling(5, center=True, min_periods=3).median()
    wrong = (np.log(rates / usual).abs() > WRONG)
    wrong.iloc[-2:] = False
    return rates[~wrong]


def fetch_rates(code, years=YEARS):
    data = yf.Ticker(f"{code}=X").history(start=date.today() - timedelta(days=366 * years), auto_adjust=False)
    data = sound(data, ["Close"], code)
    if len(data) < YEAR:
        raise ValueError("too few rates")
    closes = data.Close.astype(float)
    closes.index = pd.DatetimeIndex(closes.index.strftime("%Y-%m-%d"))
    return without_mistakes(closes)


def load_values():
    def load(code):
        found, _ = remember(("currency market", code), lambda: fetch_rates(code), PRICE_SECONDS)
        if found is None:
            log.warning("Currency market: Yahoo didn't send rates for %s", code)
        return found
    codes = [c for c in NAMES if c != "USD"]
    with ThreadPoolExecutor(6) as pool:
        found = {c: rates for c, rates in zip(codes, pool.map(load, codes)) if rates is not None}
    if not found:
        raise HTTPException(502, "Yahoo didn't send any exchange rates. Try again in 15 minutes")
    return dollar_values(found)


def dollar_values(per_dollar):
    """What one unit of each currency was worth in US dollars, a column each. Holidays of one market keep its last rate."""
    table = pd.DataFrame(per_dollar).sort_index()
    table = table[table.index.dayofweek < 5].ffill(limit=5)
    return (1 / table).assign(USD=1.0)[[c for c in NAMES if c == "USD" or c in table]]


def values():
    return together.get("values", load_values).copy()


def measured_in(table, base):
    """The worth of each currency in another one, or against the average of all."""
    if base == AVERAGE:
        logs = np.log(table)
        whole = logs.dropna()    # an average over fewer currencies would jump on the day that one is missing
        return np.exp(whole.sub(whole.mean(axis=1), axis=0))
    return table.div(table[base], axis=0)


def moves(series):
    """Daily changes as logarithms, so that a rise and the fall that undoes it are equally large."""
    return np.log(series).diff().iloc[1:]


def volatility(daily):
    """How much something moves in a usual year, worked out from daily changes."""
    return float(daily.std(ddof=1) * np.sqrt(YEAR))


def as_rows(series, digits=6):
    return [[f"{day:%Y-%m-%d}", float(f"{value:.{digits}g}")] for day, value in series.dropna().items()]


# ------------------------------------------------------------------ ranking and correlations
def ranking(table, base):
    """One row per currency: its rate, its changes over several periods and how much it moves."""
    rows = []
    for code, series in measured_in(table, base).items():
        series = series.dropna()
        if code == base or len(series) < 2:
            continue
        daily = moves(series)
        rows.append({"code": code, "name": NAMES[code], "rate": None if base == AVERAGE else float(series.iloc[-1]), "date": f"{series.index[-1]:%Y-%m-%d}",
                     **changes({f"{d:%Y-%m-%d}": float(v) for d, v in series.tail(300).items()}),
                     "volatility_month": volatility(daily.tail(MONTH)), "volatility_year": volatility(daily.tail(YEAR))})
    return rows


def correlations(table, base):
    """How the currencies moved together over the past year, with similar ones next to each other."""
    daily = moves(measured_in(table, base).tail(YEAR + 1)).drop(columns=base, errors="ignore").dropna(axis=1, thresh=QUARTER)
    corr = daily.corr().clip(-1, 1)
    codes = list(corr.columns)
    if len(codes) > 2:
        apart = 1 - corr.to_numpy()
        apart = (apart + apart.T) / 2
        np.fill_diagonal(apart, 0)
        codes = [codes[i] for i in leaves_list(linkage(squareform(apart, checks=False), "average", optimal_ordering=True))]
    corr = corr.loc[codes, codes]
    pairs = sorted(({"a": a, "b": b, "value": float(corr.loc[a, b])} for i, a in enumerate(codes) for b in codes[:i]), key=lambda p: p["value"])
    return {"codes": codes, "matrix": corr.round(3).to_numpy().tolist(), "closest": pairs[-1:], "furthest": pairs[:1],
            "from": f"{daily.index[0]:%Y-%m-%d}", "to": f"{daily.index[-1]:%Y-%m-%d}"}


# ------------------------------------------------------------------ interest rates
def fetch_fred(names):
    url = statistics.FRED_URL.format(id=",".join(names), start=statistics.first_day())
    try:
        return statistics.read_fred(statistics.ask(url).text)
    except requests.HTTPError as e:
        if len(names) == 1 or e.response is None or e.response.status_code != 404:
            raise
    found = {}
    for name in names:    # FRED refuses the whole list when it has dropped one of them
        try:
            found.update(fetch_fred([name]))
        except requests.HTTPError:
            log.warning("Currency market: FRED no longer has %s", name)
    return found


def fetch_euro():
    answer = statistics.ask(f"{statistics.others.EUROSTAT_URL}{EURO_TABLE}&format=JSON&lang=EN&sinceTimePeriod={statistics.first_day().year}").json()
    return {"EUR": statistics.others.read_eurostat(answer, statistics.rows_of)}


RATE_SOURCES = {"currency rates": lambda: {k: v for k, v in fetch_fred(list(THREE_MONTH)).items() if v}, "currency pound": lambda: {"GBP": statistics.weekly(fetch_fred([POUND])[POUND])},
                "currency euro": fetch_euro, "bis policy": statistics.other_sources(["in"])["bis policy"]}    # the last one is shared with the Economy tab
RATE_NAMES = {"currency rates": "FRED", "currency pound": "FRED", "currency euro": "Eurostat", "bis policy": "the Bank for International Settlements"}


def interest(found):
    """{currency: its interest rate over time, what kind it is and who publishes it}. found: {source: its series}"""
    rates = {}

    def add(code, rows, kind, source, every):
        if rows:
            rates[code] = {"points": rows, "now": rows[-1][1], "day": rows[-1][0], "kind": kind, "source": source, "every": every}

    for name, code in THREE_MONTH.items():
        add(code, found.get("currency rates", {}).get(name), "3 months", "OECD, through FRED", "month")
    add("EUR", found.get("currency euro", {}).get("EUR"), "3 months", "Eurostat", "month")
    add("GBP", found.get("currency pound", {}).get("GBP"), "overnight", "Bank of England, through FRED", "day")
    for code, area in CENTRAL_BANK.items():
        add(code, found.get("bis policy", {}).get(area), "central bank", "Bank for International Settlements", "day")
    return rates


# ------------------------------------------------------------------ forward rates
def delivery(year, month):
    """The third Wednesday, when the currencies of a CME contract change hands."""
    first = date(year, month, 1)
    return first + timedelta(days=(2 - first.weekday()) % 7 + 14)


def contracts(code, today):
    """The next quarterly contracts as [(Yahoo's name, day of delivery)]. One that is about to end is left out."""
    found, year, month = [], today.year, (today.month + 2) // 3 * 3
    while len(found) < CONTRACTS:
        day = delivery(year, month)
        if (day - today).days > 7:
            found.append((f"{FUTURES[code]}{QUARTERS[month]}{year % 100:02d}.CME", day))
        year, month = (year + 1, 3) if month == 12 else (year, month + 3)
    return found


def fetch_contract(symbol):
    try:
        closes = yf.Ticker(symbol).history(period="1mo", auto_adjust=False)["Close"].dropna()
    except Exception:    # not listed yet
        return {}
    return {f"{d:%Y-%m-%d}": float(c) for d, c in closes.items() if c > 0}


def fetch_contracts(code):
    listed = contracts(code, datetime.now(MARKET_TIME).date())
    with ThreadPoolExecutor(6) as pool:
        prices = list(pool.map(lambda c: fetch_contract(c[0]), listed))
    found = settled(list(zip([day for _, day in listed], prices)))
    if not found:
        raise ValueError("no contracts")
    return found


def settled(listed):
    """(the day of the prices, [(day of delivery, price), ...]) from one finished day that all of them share.

    The contracts for later dates trade rarely, so on an unfinished day their last prices can be hours apart. listed: [(day of delivery, {day: price})]
    """
    first = listed[0][1]
    if len(first) < 2:
        return None
    for day in sorted(first)[-2:-6:-1]:
        found = []
        for due, prices in listed:
            if day not in prices:
                break
            found.append((due, prices[day]))
        if len(found) > 1:
            return day, found
    return None


def growth_line(found, today):
    """How far a currency's forward value is above its value today, as [(days ahead, logarithm), ...].

    Only the steps from one contract to the next are used, because those prices are from the same moment. Yahoo's exchange rate is
    from another one. The time until the first contract gets the pace of the first step.
    """
    days = [(due - today).days for due, _ in found]
    pace = np.log(found[1][1] / found[0][1]) / (days[1] - days[0])
    line = [(0, 0.0), (days[0], pace * days[0])]
    for at in range(1, len(found)):
        line.append((days[at], line[-1][1] + float(np.log(found[at][1] / found[at - 1][1]))))
    return line


def along(line, day):
    """The value of a growth_line on a day, or None if that is too far past its end."""
    if day > line[-1][0] + SPARE_DAYS:
        return None
    (x0, y0), (x1, y1) = next(((a, b) for a, b in zip(line, line[1:]) if day <= b[0]), (line[-2], line[-1]))
    return float(y0 + (y1 - y0) * (day - x0) / (x1 - x0))


def forward_line(code, rates, today):
    """(growth_line of a currency against the dollar, where it comes from, the day of its prices). None without a source."""
    if code == "USD":
        return [(0, 0.0), (max(AHEAD.values()), 0.0)], None, None
    if code in FUTURES:
        found, _ = remember(("currency contracts", code), lambda: fetch_contracts(code), CONTRACT_SECONDS)
        return (growth_line(found[1], today), "futures", found[0]) if found else None
    if code in ESTIMATED and code in rates and "USD" in rates:
        years = ESTIMATE_DAYS / 365
        gain = np.log((1 + rates["USD"]["now"] / 100 * years) / (1 + rates[code]["now"] / 100 * years))
        return [(0, 0.0), (ESTIMATE_DAYS - SPARE_DAYS, float(gain) * (1 - SPARE_DAYS / ESTIMATE_DAYS)), (ESTIMATE_DAYS, float(gain))], "estimate", rates[code]["day"]
    return None


def forwards(one, other, spot, rates, today):
    """What one unit of a currency costs in the other for an exchange on a later day, agreed now."""
    lines = {code: forward_line(code, rates, today) for code in (one, other)}
    missing = [code for code, line in lines.items() if line is None]
    if missing:
        return {"rows": [], "missing": missing, "expected": [c for c in missing if c in FUTURES or c in ESTIMATED]}
    rows = []
    longest = ESTIMATE_DAYS if any(line[1] == "estimate" for line in lines.values()) else max(AHEAD.values())
    for name, days in AHEAD.items():
        parts = [along(lines[code][0], days) for code in (one, other)]
        if days <= longest and None not in parts:
            change = float(np.exp(parts[0] - parts[1]) - 1)
            rows.append({"name": name, "day": (today + timedelta(days=days)).isoformat(), "rate": spot * (1 + change), "change": change,
                         "yearly": float((1 + change) ** (365 / days) - 1)})
    return {"rows": rows, "missing": [], "estimated": [c for c, line in lines.items() if line[1] == "estimate"],
            "day": min((line[2] for line in lines.values() if line[1] == "futures"), default=None)}


# ------------------------------------------------------------------ one pair
def pair_facts(series):
    """series: what one unit cost in the other currency, by day."""
    past, daily = series[series.index > series.index[-1] - pd.DateOffset(years=1)], moves(series)
    rolling = (daily.rolling(QUARTER).std() * np.sqrt(YEAR)).dropna()
    now = float(rolling.iloc[-1])
    weekly = rolling.groupby([rolling.index.isocalendar().year, rolling.index.isocalendar().week]).tail(1)
    low, high, last = float(past.min()), float(past.max()), float(series.iloc[-1])
    return {"rate": last, "date": f"{series.index[-1]:%Y-%m-%d}", "low": low, "high": high, "place": (last - low) / (high - low) if high > low else None,
            **changes({f"{d:%Y-%m-%d}": float(v) for d, v in series.tail(300).items()}),
            "points": as_rows(series), "volatility": now, "calmer": float((rolling < now).mean()), "volatility_since": f"{rolling.index[0]:%Y-%m-%d}",
            "volatility_points": as_rows(weekly * 100, 4)}


# ------------------------------------------------------------------ portfolio
def spread_fund(symbol, quoted):
    """{currency: part} of a fund, by what the things in it are priced in. UNKNOWN has what no list says.

    A fund that hedges takes the exchange rates out again, so all of it counts in the currency it is priced in.
    """
    def name(fund):
        info = company(fund) or {}
        return f"{info.get('longName') or ''} {info.get('shortName') or ''}", info.get("currency") or currencies.currency_of(fund)

    if HEDGED.search(name(symbol)[0]):
        return {quoted: 1.0}
    parts, known = {}, 0
    for fund, piece in (fund_holdings.pieces(symbol) or {}).items():
        words, home = name(fund)
        home = currencies.SMALL_UNITS.get(home, (home,))[0]
        hedged = HEDGED.search(words)
        for h in piece.listing.rows:
            code = home if hedged or h.kind == "cash" else "" if h.kind == "fund" else h.currency or (currencies.currency_of(h.symbol) if h.symbol and h.kind == "stock" else "")
            if code:
                code = SAME.get(code, currencies.SMALL_UNITS.get(code, (code,))[0])
                parts[code] = parts.get(code, 0) + piece.share * h.part
                known += piece.share * h.part
    if known > 1:
        return {code: part / known for code, part in parts.items()}
    return {**parts, **({UNKNOWN: 1 - known} if known < 0.9995 else {})}


def spread_holding(symbol, quoted):
    """{currency: part} of a stock or fund, or None if Yahoo gave no details about it."""
    facts = facts_for(symbol)
    if facts is None:
        return None
    if facts["fund"]:
        return spread_fund(symbol, quoted)
    code = facts.get("currency")
    return {code if re.fullmatch("[A-Z]{3}", code or "") else UNKNOWN: 1.0}


def exposure(account, parts, worth):
    """How much of an account depends on each currency, and what exchange rates do to it.

    parts: {stock: {currency: part}, or None if it could not be read}. worth: {currency: its value in the account's currency by day}, for the foreign ones that have rates
    """
    own, total = account["currency"], account["total"]
    # Bonds and other currencies are in what shares_only counts as cash, and have their own currencies here
    cash = account["cash"] - account.get("bond_value", 0) - account.get("currency_value", 0)
    rows = {own: {"code": own, "value": cash, "from": {"Cash": cash} if abs(cash) >= 0.005 else {}}}
    for h in account["holdings"]:
        for code, part in (parts[h["symbol"]] or {UNKNOWN: 1.0}).items():
            row = rows.setdefault(code, {"code": code, "value": 0, "from": {}})
            row["value"] += h["value"] * part
            row["from"][h["symbol"]] = h["value"] * part
    for name, code, value in [*((b["name"], b["currency"], b["value"]) for b in account.get("bonds", ())), *((f"{m['name']} cash", m["currency"], m["value"]) for m in account.get("currencies", ()))]:
        row = rows.setdefault(code, {"code": code, "value": 0, "from": {}})
        row["value"] += value
        row["from"][name] = row["from"].get(name, 0) + value
    foreign = [r for code, r in rows.items() if code in worth and code != own]
    for row in foreign:
        past = changes({f"{d:%Y-%m-%d}": float(v) for d, v in worth[row["code"]].dropna().tail(300).items()})
        row["month"], row["year"] = past["month"], past["year"]
        row["gain"] = None if past["year"] is None else row["value"] * (1 - 1 / (1 + past["year"]))    # with the same shares at the same prices all year
    swing = None
    if foreign:
        daily = pd.DataFrame({r["code"]: moves(worth[r["code"]].dropna().tail(YEAR + 1)) for r in foreign}).fillna(0)
        swing = volatility(daily @ pd.Series({r["code"]: r["value"] for r in foreign}))
    for row in rows.values():
        row["part"] = row["value"] / total if total > 0 else 0
        row["name"] = {**INSIDE_FUNDS, **NAMES}.get(row["code"], row["code"])
        row["from"] = [{"name": s, "value": v} for s, v in sorted(row["from"].items(), key=lambda p: -p[1])]
    so_far = [*(h["rate_pnl"] for h in [*account["holdings"], *account.get("bonds", ())] if h["currency"] != own), *(m["pnl"] for m in account.get("currencies", ()))]
    known = [r["gain"] for r in foreign if r["gain"] is not None]
    outside = sum(r["value"] for code, r in rows.items() if code not in (own, UNKNOWN))
    return {"currency": own, "total": total, "rows": sorted(rows.values(), key=lambda r: (r["code"] == UNKNOWN, -r["value"])), "foreign": outside,
            "swing": swing, "gain": sum(known) if known else None, "no_rates": [c for c in rows if c not in (own, UNKNOWN) and c not in worth],
            "unread": [h["symbol"] for h in account["holdings"] if parts[h["symbol"]] is None],
            "so_far": sum(so_far) if so_far else None}


def worth_in(own, codes):
    """{currency: its value in own by day}, without those that Yahoo has no rates for. Also for ones that only turn up inside funds, such as the Danish krone."""
    table = values()
    if own not in table:
        raise HTTPException(502, f"Yahoo didn't send exchange rates for {own}. Try again in 15 minutes")
    others = [c for c in codes if c not in table]
    with ThreadPoolExecutor(6) as pool:
        found = list(pool.map(lambda code: remember(("currency market", code), lambda: fetch_rates(code, 2), CONTRACT_SECONDS)[0], others))
    for code, rates in zip(others, found):
        if rates is not None:
            table[code] = 1 / rates.reindex(table.index).ffill(limit=5)
    return {code: table[code] / table[own] for code in codes if code in table}


# ------------------------------------------------------------------ web
def currency_market_router(economy, portfolio):
    """economy: the Economy tab, which keeps downloads of interest rates in trades.db. portfolio: app.py's, passed in because app.py imports this file."""
    router = APIRouter()
    add_script(router, "currencies/currency_market.js")

    def interest_rates():
        def load():
            found, failed = economy.refresh(RATE_SOURCES, statistics.KEEP_SECONDS)
            return interest({name: value for name, (_, value) in found.items()}), sorted({RATE_NAMES[name] for name in failed})
        return together.get("rates", load)

    @router.get("/api/currency-market")
    @traced(how.currencies)
    def overview(base: str = "USD"):
        """All currencies measured in one of them."""
        table = values()
        if base != AVERAGE and base not in table:
            raise HTTPException(400, f"No exchange rates for {base[:5]} right now")
        return {"base": base, "names": NAMES, "rows": ranking(table, base), "correlations": correlations(table, base), "failed": [c for c in NAMES if c not in table]}

    @router.get("/api/currency-market/interest")
    @traced(how.currency_interest)
    def rates_now():
        rates, failed = interest_rates()
        return {"rates": {code: {k: v for k, v in rate.items() if k != "points"} for code, rate in rates.items()}, "none": NO_RATE, "names": NAMES, "failed": failed}

    def one_pair(one, other):
        if one == other:
            raise HTTPException(400, "Pick two different currencies")
        table = values()
        if missing := [c for c in (one, other) if c not in table]:
            raise HTTPException(400, f"No exchange rates for {missing[0][:5]} right now")
        return (table[one] / table[other]).dropna()

    @router.get("/api/currency-market/pair")
    @traced(how.currency_pair)
    def pair(one: str, other: str):
        series = one_pair(one, other)
        rates, _ = interest_rates()
        return {"one": one, "other": other, **pair_facts(series), "interest": {c: rates.get(c) for c in (one, other)}}

    @router.get("/api/currency-market/forward")
    @traced(how.currency_forward)
    def forward(one: str, other: str):
        series = one_pair(one, other)
        return {"one": one, "other": other, "rate": float(series.iloc[-1]), "rate_day": f"{series.index[-1]:%Y-%m-%d}", "past": as_rows(series.tail(YEAR)),
                **forwards(one, other, float(series.iloc[-1]), interest_rates()[0], datetime.now(MARKET_TIME).date())}

    @router.get("/api/currency-market/exposure")
    @traced(how.currency_exposure)
    def exposed():
        account = portfolio()
        holdings, own = account["holdings"], account["currency"]
        with ThreadPoolExecutor(4) as pool:
            parts = dict(zip([h["symbol"] for h in holdings], pool.map(lambda h: spread_holding(h["symbol"], h["currency"]), holdings)))
        needed = {code for part in parts.values() for code in part or ()} | {x["currency"] for x in [*account["bonds"], *account["currencies"]]}
        needed -= {own, UNKNOWN}
        return exposure(account, parts, worth_in(own, needed) if needed else {})

    return router
