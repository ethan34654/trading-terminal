"""Market correlation network: which large companies, bonds and commodities move together, and how that changes under stress.

The numbers are correlations of daily price changes: 1 is always the same way, 0 is unrelated and -1 is always opposite.
Daily closes come from Yahoo. Bonds and commodities are measured by funds, because those trade during the same hours as
stocks. Futures close at other times, which would make them look less related than they are.

The X-ray does this for the stocks in the portfolio. This is about the market around them.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

import forecast
import xray
from market import SPARK_STOCKS, fetch_closes
from suggest import RETRY_SECONDS

ROOT = Path(__file__).parent
YEARS = 10                 # long enough to have several big falls in it
YEAR = 252                 # trading days
BIG_FALL = 0.15            # of the S&P 500, from its highest close to its lowest
MIN_DAYS = 20
MOST_MISSING = 0.1         # of a period's days. A company with fewer days than that is left out of the period
CALM, STRESS = 0.5, 0.8    # calm: the half of the days with the lowest VIX. Stress: the fifth with the highest
MOST_ADDED = 15
CHANGES = 6                # pairs listed on each side
MARKET, VIX = "SPY", "^VIX"

SECTORS = {
    "Technology": {"AAPL": "Apple", "MSFT": "Microsoft", "NVDA": "Nvidia", "AVGO": "Broadcom", "ORCL": "Oracle", "CRM": "Salesforce", "AMD": "AMD", "CSCO": "Cisco"},
    "Communication Services": {"GOOGL": "Alphabet", "META": "Meta Platforms", "NFLX": "Netflix", "DIS": "Disney", "TMUS": "T-Mobile US", "VZ": "Verizon", "T": "AT&T", "CMCSA": "Comcast"},
    "Consumer Cyclical": {"AMZN": "Amazon", "TSLA": "Tesla", "HD": "Home Depot", "LOW": "Lowe's", "MCD": "McDonald's", "NKE": "Nike", "SBUX": "Starbucks", "BKNG": "Booking"},
    "Consumer Defensive": {"WMT": "Walmart", "COST": "Costco", "PG": "Procter & Gamble", "KO": "Coca-Cola", "PEP": "PepsiCo", "PM": "Philip Morris", "MDLZ": "Mondelez", "CL": "Colgate-Palmolive"},
    "Energy": {"XOM": "Exxon Mobil", "CVX": "Chevron", "COP": "ConocoPhillips", "SLB": "SLB", "EOG": "EOG Resources", "VLO": "Valero", "MPC": "Marathon Petroleum", "OXY": "Occidental"},
    "Financial Services": {"JPM": "JPMorgan Chase", "BAC": "Bank of America", "WFC": "Wells Fargo", "GS": "Goldman Sachs", "BRK-B": "Berkshire Hathaway", "V": "Visa", "MA": "Mastercard", "AXP": "American Express"},
    "Healthcare": {"LLY": "Eli Lilly", "UNH": "UnitedHealth", "JNJ": "Johnson & Johnson", "MRK": "Merck", "ABBV": "AbbVie", "PFE": "Pfizer", "TMO": "Thermo Fisher", "ABT": "Abbott"},
    "Industrials": {"CAT": "Caterpillar", "GE": "GE Aerospace", "UNP": "Union Pacific", "RTX": "RTX", "LMT": "Lockheed Martin", "UPS": "UPS", "DE": "Deere", "BA": "Boeing"},
    "Basic Materials": {"LIN": "Linde", "SHW": "Sherwin-Williams", "FCX": "Freeport-McMoRan", "NEM": "Newmont", "APD": "Air Products", "ECL": "Ecolab", "NUE": "Nucor", "DOW": "Dow"},
    "Real Estate": {"PLD": "Prologis", "AMT": "American Tower", "EQIX": "Equinix", "SPG": "Simon Property", "O": "Realty Income", "PSA": "Public Storage", "WELL": "Welltower", "CCI": "Crown Castle"},
    "Utilities": {"NEE": "NextEra Energy", "SO": "Southern Company", "DUK": "Duke Energy", "AEP": "American Electric Power", "D": "Dominion Energy", "EXC": "Exelon", "SRE": "Sempra", "XEL": "Xcel Energy"},
}
# fund -> (label on the graph, what it holds)
BONDS = {
    "SHY": ("1-3y bonds", "US government bonds, 1 to 3 years"), "IEF": ("7-10y bonds", "US government bonds, 7 to 10 years"),
    "TLT": ("20y+ bonds", "US government bonds, 20 years and longer"), "TIP": ("Inflation bonds", "US government bonds that follow inflation"),
    "LQD": ("Company bonds", "Bonds of solid US companies"), "HYG": ("Risky bonds", "Bonds of risky US companies"),
}
COMMODITIES = {
    "GLD": ("Gold", "Gold"), "SLV": ("Silver", "Silver"), "PPLT": ("Platinum", "Platinum"), "CPER": ("Copper", "Copper"), "USO": ("Oil", "US crude oil"),
    "UNG": ("Natural gas", "US natural gas"), "CORN": ("Corn", "Corn"), "WEAT": ("Wheat", "Wheat"), "SOYB": ("Soybeans", "Soybeans"),
}
STOCKS = {s: sector for sector, companies in SECTORS.items() for s in companies}
NODES = {
    **{s: {"label": s, "name": SECTORS[sector][s], "kind": "stock", "group": sector} for s, sector in STOCKS.items()},
    **{s: {"label": label, "name": name, "kind": "bond", "group": "Bonds"} for s, (label, name) in BONDS.items()},
    **{s: {"label": label, "name": name, "kind": "commodity", "group": "Commodities"} for s, (label, name) in COMMODITIES.items()},
}
TIMES = {"1y": ("Past year", 1), "3y": ("Past 3 years", 3), "10y": ("Past 10 years", YEARS)}

log = logging.getLogger("uvicorn.error")


# ------------------------------------------------------------------ periods
def big_falls(closes, size=BIG_FALL):
    """Each fall of at least `size` as (day of the high, day of the low, change). A fall ends when the old high is reached again."""
    found, peak, low = [], closes.index[0], closes.index[0]

    def note():
        change = closes[low] / closes[peak] - 1
        if change <= -size:
            found.append((peak, low, float(change)))

    for day, close in closes.items():
        if close >= closes[peak]:
            note()
            peak = low = day
        elif close < closes[low]:
            low = day
    note()    # one that hasn't recovered yet
    return found


def periods(market, vix):
    """The stretches of time to compare, as {id: {name, days, ...}}. market: closes of the fund, vix: its closes or None."""
    days = market.index[1:]    # the first day has no change
    found = {}
    for key, (name, years) in TIMES.items():
        found[key] = {"name": name, "days": days[-years * YEAR:]}
    if vix is not None:
        # The VIX of the day before, so that a day's own moves don't decide which side it counts on
        before = vix.reindex(market.index, method="ffill", limit=3).shift(1).loc[days].dropna()
        low, high = before.quantile(CALM), before.quantile(STRESS)
        found["calm"] = {"name": "Calm days", "days": before.index[before <= low], "vix": float(low)}
        found["stress"] = {"name": "Stress days", "days": before.index[before >= high], "vix": float(high)}
    for peak, low, change in big_falls(market):
        inside = days[(days > peak) & (days <= low)]
        if len(inside) >= MIN_DAYS:
            found[f"fall-{peak:%Y-%m-%d}"] = {"name": "Fall of " + (f"{peak:%b}–{low:%b %Y}" if peak.year == low.year else f"{peak:%b %Y}–{low:%b %Y}"), "days": inside, "change": change}
    return found


# ------------------------------------------------------------------ correlation
def correlate(moves, days, symbols):
    """The correlation of every pair on those days, without the ones that miss too many of them, and who those are."""
    past = moves.loc[days, [MARKET, *symbols]]
    enough = past.notna().sum() >= len(days) * (1 - MOST_MISSING)
    here = [s for s in symbols if enough[s] and past[s].std() > 1e-9]
    return past[[MARKET, *here]].corr(min_periods=MIN_DAYS), [s for s in symbols if s not in here]


def without_market(corr):
    """What is left of the correlations after taking out the part of each move that goes along with the S&P 500 (partial correlation)."""
    names = [s for s in corr.columns if s != MARKET]
    link = corr.loc[names, MARKET].to_numpy()
    own = np.sqrt(np.clip(1 - link ** 2, 1e-9, None))
    values = (corr.loc[names, names].to_numpy() - np.outer(link, link)) / np.outer(own, own)
    np.fill_diagonal(values, 1)
    return pd.DataFrame(np.clip(values, -1, 1), names, names)


def average(block, same=False):
    """The average of a block of pairs. same: both sides are the same companies, so each pair counts once and none with itself."""
    values = np.asarray(block, float)
    if same:
        values = values[np.triu_indices(len(values), 1)]
    return float(np.nanmean(values)) if values.size and not np.isnan(values).all() else None


def sector_table(corr):
    """How tightly each sector moves together, and which other sector is closest to it."""
    members = {sector: [s for s in companies if s in corr.columns] for sector, companies in SECTORS.items()}
    rows = []
    for sector, own in members.items():
        if len(own) < 2:
            continue
        others = {name: average(corr.loc[own, theirs]) for name, theirs in members.items() if name != sector and theirs}
        rest = [s for name, theirs in members.items() if name != sector for s in theirs]
        nearest = max(others, key=others.get) if others else None
        rows.append({"sector": sector, "inside": average(corr.loc[own, own], True), "outside": average(corr.loc[own, rest]) if rest else None,
                     "nearest": nearest, "nearest_value": others.get(nearest)})
    return sorted(rows, key=lambda r: -r["inside"])


def under_stress(moves, found):
    """The same relations in each period, always between the same companies, and the pairs that changed most from calm to stress days."""
    whole, _ = correlate(moves, found["10y"]["days"], [s for s in NODES if s in moves])
    symbols = [s for s in whole.columns if s != MARKET]
    stocks = [s for s in symbols if s in STOCKS]
    columns = [k for k in found if k not in ("1y", "3y")]
    tables = {k: moves.loc[found[k]["days"], [MARKET, *symbols]].corr(min_periods=MIN_DAYS) for k in columns}
    sector = np.array([STOCKS[s] for s in stocks])
    pairs = np.triu(np.ones((len(stocks), len(stocks)), bool), 1)
    same = sector[:, None] == sector[None, :]

    def row(name, group, value):
        return {"name": name, "group": group, "values": [value(tables[k]) for k in columns]}

    of = lambda mask: lambda t: average(t.loc[stocks, stocks].to_numpy()[mask])
    rows = [row("Two companies", "stocks", of(pairs)), row("Two in the same sector", "stocks", of(pairs & same)), row("Two in different sectors", "stocks", of(pairs & ~same))]
    rows += [row(NODES[s]["name"], NODES[s]["group"], lambda t, s=s: average([t.loc[s, MARKET]])) for s in symbols if s not in STOCKS]
    changed = {"up": [], "down": []}
    if "stress" in tables:
        calm, stress = (tables[k].loc[symbols, symbols].to_numpy() for k in ("calm", "stress"))
        moved = [(float(stress[i, j] - calm[i, j]), i, j) for i in range(len(symbols)) for j in range(i) if not np.isnan(stress[i, j] - calm[i, j])]
        brief = lambda x: {"a": symbols[x[2]], "b": symbols[x[1]], "calm": float(calm[x[1], x[2]]), "stress": float(stress[x[1], x[2]])}
        moved.sort(key=lambda x: -x[0])
        changed = {"up": [brief(x) for x in moved[:CHANGES] if x[0] > 0], "down": [brief(x) for x in moved[::-1][:CHANGES] if x[0] < 0]}
    return {"columns": columns, "rows": rows, "companies": len(stocks), "changed": changed}


# ------------------------------------------------------------------ data and page
class Prices:
    """Closes of everything on the graph. They only change once a day, after the market has closed."""
    def __init__(self):
        self.loading = Lock()    # two open pages share one round of downloads
        self.day, self.tried, self.closes, self.missing, self.found = None, 0, {}, [], {}
        self.answers = {}

    def fetch(self):
        """{symbol: closes} of what Yahoo sends. Bonds pay interest every month, which their prices drop by, so theirs count it."""
        names = [*STOCKS, *COMMODITIES]

        def one(symbol):
            return {symbol: forecast.load(symbol)["Close"]}

        def several(symbols):
            return {s: pd.Series(list(c.values()), pd.to_datetime(list(c)), dtype=float) for s, c in fetch_closes(symbols, f"{YEARS}y").items()}

        def attempt(job):
            read, what = job
            try:
                return read(what)
            except Exception as e:
                log.warning("Correlation network: couldn't read prices of %s: %s", what, e)
                return {}

        jobs = [(one, s) for s in (MARKET, VIX, *BONDS)] + [(several, names[i:i + SPARK_STOCKS]) for i in range(0, len(names), SPARK_STOCKS)]
        with ThreadPoolExecutor(4) as pool:
            return {s: closes for found in pool.map(attempt, jobs) for s, closes in found.items()}

    def update(self):
        with self.loading:
            day = forecast.finished_day()
            if self.day == day and (not self.missing or time.time() - self.tried < RETRY_SECONDS):
                return
            found = self.fetch()
            self.tried, self.day, self.answers = time.time(), day, {}
            self.missing = [s for s in (MARKET, VIX, *NODES) if s not in found]
            self.closes, self.found = {}, {}
            if MARKET in found:
                market = found.pop(MARKET)
                market = market[market.index > day - pd.DateOffset(years=YEARS)]
                self.found = periods(market, found.pop(VIX, None))
                self.closes = {MARKET: market, **{s: c.reindex(market.index) for s, c in found.items()}}

    def moves(self, added=None):
        """Daily changes on the days that the US market was open. A day without a price leaves two changes out, not a double one."""
        return pd.DataFrame({**self.closes, **(added or {})}).pct_change(fill_method=None)


def network_router(clean):
    """clean: app.py's, passed in because app.py imports this file."""
    router = APIRouter()
    prices = Prices()

    def ready():
        prices.update()
        if not prices.closes:
            raise HTTPException(502, "Yahoo didn't send enough past prices. Try again in 15 minutes.")
        return prices.found

    def extra(symbols):
        """Closes and descriptions of stocks that the person adds, and why others can't be."""
        closes, nodes, refused = {}, {}, {}
        for symbol in symbols:
            try:
                data, currency = forecast.load_with_currency(symbol)
            except forecast.Problem as e:
                refused[symbol] = str(e)
                continue
            if currency not in ("USD", "CAD"):
                refused[symbol] = f"{symbol} trades outside North America, at other hours, so its daily moves can't be compared."
                continue
            facts = xray.facts_for(symbol) or {}
            closes[symbol] = data["Close"].reindex(prices.closes[MARKET].index)
            nodes[symbol] = {"label": symbol, "name": facts.get("name") or symbol, "kind": "stock", "group": "Funds you added" if facts.get("fund") else facts.get("sector") or "Unknown sector", "added": True}
        return closes, nodes, refused

    @router.get("/market_network.js")
    def script():
        return FileResponse(ROOT / "market_network.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @router.get("/api/network")
    def network(period: str = "1y", market: bool = True, added: str = ""):
        """market: count moves of the whole market too. added: more tickers, separated by commas."""
        found = ready()
        if period not in found:
            raise HTTPException(400, "Unknown length of time")
        symbols = list(dict.fromkeys(clean(s) for s in added.split(",") if s.strip()))
        symbols = [s for s in symbols if s not in NODES and s != MARKET]
        if len(symbols) > MOST_ADDED:
            raise HTTPException(400, f"You can add up to {MOST_ADDED} stocks")
        key = (period, market, tuple(symbols))
        if key in prices.answers:
            return prices.answers[key]
        closes, more, refused = extra(symbols)
        nodes = {**{s: n for s, n in NODES.items() if s in prices.closes}, **more}
        days = found[period]["days"]
        corr, too_new = correlate(prices.moves(closes), days, list(nodes))
        corr = corr.drop(index=MARKET, columns=MARKET) if market else without_market(corr)
        here = list(corr.columns)
        result = {
            "period": period, "market": market, "from": f"{days[0]:%Y-%m-%d}", "to": f"{days[-1]:%Y-%m-%d}", "days": len(days),
            "periods": [{"id": k, "name": p["name"], "days": len(p["days"]), "vix": p.get("vix"), "change": p.get("change")} for k, p in found.items()],
            "nodes": [{"symbol": s, **nodes[s]} for s in here],
            "matrix": [[None if np.isnan(v) else round(float(v), 3) for v in row] for row in corr.to_numpy()],
            "sectors": sector_table(corr), "too_new": too_new, "refused": refused, "missing": [s for s in prices.missing if s in NODES],
        }
        if not refused:
            if len(prices.answers) > 60:
                prices.answers.clear()
            prices.answers[key] = result
        return result

    @router.get("/api/network/stress")
    def stress():
        found = ready()
        if "stress" not in prices.answers:
            prices.answers["stress"] = under_stress(prices.moves(), found)
        return prices.answers["stress"]

    return router
