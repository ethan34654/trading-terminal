"""The other large economies that can be added to the Economy tab, next to the United States and Canada.

Two free sources that need no account or key cover many countries at once:
- the Bank for International Settlements (BIS), the bank of the central banks, for their interest rates and inflation
- FRED, which passes on the OECD's figures for bond yields, jobs and growth, and the World Bank's for China's growth

When the BIS doesn't answer, FRED stands in for it: with the rate that banks pay each other overnight, which stays close to
the central bank's, and with the European statistics office's prices or the World Bank's inflation of whole years.

Not every country has every figure. LACKING says which ones a country doesn't have, so the page can say so.
"""
import csv
import io

import requests

BIS_URL = "https://stats.bis.org/api/v1/data/{flow}/{key}/all?startPeriod={start}&detail=dataonly"
FRED_SERIES = {"10y": "IRLTLT01{two}M156N", "unemployment": "LRHUTTTT{two}M156S", "jobs": "LFEMTTTT{two}Q647S",
               "gdp_year": "{three}GDPRQPSMEI", "gdp": "NAEXKP01{two}Q657S"}
EVERY = {"policy": "day", "10y": "month", "cpi": "month", "unemployment": "month", "jobs": "quarter", "gdp_year": "quarter", "gdp": "quarter",
         "overnight": "month", "price_level": "month"}    # any other series from FRED is yearly
FIGURES = ("policy", "2y", "10y", "cpi", "core", "ppi", "unemployment", "jobs", "new_jobs", "gdp_year", "gdp")    # all that the page can show
ALL = tuple(FRED_SERIES)

# Code -> name, three-letter code, and what FRED has. Without it: figures that stopped, or that FRED never had
COUNTRIES = {
    "cn": ("China", "CHN", ()),
    "de": ("Germany", "DEU", ALL),
    "jp": ("Japan", "JPN", ALL),
    "in": ("India", "IND", ("gdp_year", "gdp")),
    "gb": ("United Kingdom", "GBR", ALL),
    "fr": ("France", "FRA", ALL),
    "it": ("Italy", "ITA", ALL),
    "br": ("Brazil", "BRA", ("gdp_year", "gdp")),
    "kr": ("South Korea", "KOR", ALL),
    "au": ("Australia", "AUS", ALL),
    "mx": ("Mexico", "MEX", ALL),
    "es": ("Spain", "ESP", ALL),
    "id": ("Indonesia", "IDN", ("gdp_year", "gdp")),
    "tr": ("Turkey", "TUR", ("unemployment", "jobs", "gdp_year", "gdp")),
    "ch": ("Switzerland", "CHE", ("10y", "jobs", "gdp_year", "gdp")),
}
EURO = {"de", "fr", "it", "es"}    # the European Central Bank sets one rate for all of them
SAME_PRICES = EURO | {"ch", "tr"}    # Eurostat measures prices in these every month
NO_OVERNIGHT = {"cn", "mx"}    # China's stopped in 2025, and Mexico's is a full point away from the central bank's rate
YEARLY_ONLY = {"cn": ("NYGDPPCAPKDCHN", "POPTOTCNA647NWDB")}    # GDP per person after inflation, and the number of people

LACKING = {code: [f for f in FIGURES if f not in ("policy", "cpi", *has) and not (f == "gdp_year" and code in YEARLY_ONLY)]
           for code, (_, _, has) in COUNTRIES.items()}


def bis_area(code):
    return "XM" if code in EURO else code.upper()


def fred_ids(code):
    """{FRED's name: our name}"""
    _, three, has = COUNTRIES[code]
    ids = {FRED_SERIES[figure].format(two=code.upper(), three=three): figure for figure in has}
    if code not in NO_OVERNIGHT:
        ids[f"IRSTCI01{code.upper()}M156N"] = "overnight"
    ids[f"CP0000{code.upper()}M086NEST" if code in SAME_PRICES else f"FPCPITOTLZG{three}"] = "price_level" if code in SAME_PRICES else "year_inflation"
    return {**ids, **dict(zip(YEARLY_ONLY.get(code, ()), ("per_person", "people")))}


# ------------------------------------------------------------------ downloads. economy.py hands over its own helpers
def read_bis(text, rows_of):
    """{area: [[day, value], ...]} from the BIS's csv. A month is dated on its first day."""
    pairs = {}
    for row in csv.DictReader(io.StringIO(text)):
        day = row["TIME_PERIOD"]
        pairs.setdefault(row["REF_AREA"], []).append((day if len(day) == 10 else f"{day}-01", row["OBS_VALUE"]))
    return {area: rows for area, found in pairs.items() if (rows := rows_of(found))}


def fetch_bis(figure, ask, rows_of, weekly, start):
    if figure == "policy":
        flow, key = "WS_CBPOL", "D.{}"
        areas = sorted({bis_area(code) for code in COUNTRIES})
    else:
        flow, key = "WS_LONG_CPI", "M.{}.771"    # 771: the change over a year, in percent
        areas = sorted(code.upper() for code in COUNTRIES)
    text = ask(BIS_URL.format(flow=flow, key=key.format("+".join(areas)), start=start.isoformat()[:10 if figure == "policy" else 7]),
               headers={"Accept": "application/vnd.sdmx.data+csv;version=1.0.0"}).text
    found = read_bis(text, rows_of)
    return {area: weekly(rows) for area, rows in found.items()} if figure == "policy" else found


def fetch_fred(code, ask, read_fred, url, start):
    """A country's series. FRED sends several at once, but only as one table if they come out equally often."""
    def load(names):
        return read_fred(ask(url.format(id=",".join(names), start=start)).text)

    def load_known(names):
        """FRED refuses the whole list when it has dropped one of them, so then they are asked for one by one."""
        try:
            return load(names)
        except requests.HTTPError as e:
            if e.response is None or e.response.status_code != 404:
                raise
            return {k: rows for name in names for k, rows in load_known([name]).items()} if len(names) > 1 else {}

    ids, groups = fred_ids(code), {}
    for name, figure in ids.items():
        groups.setdefault(EVERY.get(figure, "year"), []).append(name)
    found = {name: rows for names in groups.values() for name, rows in load_known(names).items()}
    return {ids[name]: kept for name, rows in found.items() if (kept := [row for row in rows if row[0] >= start.isoformat()])}


# ------------------------------------------------------------------ working the figures out
def figures(code, policy, prices, fred, yearly):
    """What the page shows of one country, as {code_figure: {"points", "source", "every"}}. A figure without data is left out."""
    found = {}

    def add(figure, rows, source, every=None):
        if rows:
            found[f"{code}_{figure}"] = {"points": [[day, round(value, 4)] for day, value in rows], "source": source, "every": every or EVERY[figure]}

    if rate := policy.get(bis_area(code)):
        add("policy", rate, "Bank for International Settlements")
    else:
        add("policy", fred.get("overnight"), "OECD, through FRED (the overnight rate between banks, close to the central bank's rate)", "month")
    if inflation := prices.get(code.upper()):
        add("cpi", inflation, "Bank for International Settlements")
    elif fred.get("price_level"):
        add("cpi", yearly(fred["price_level"]), "Eurostat, through FRED")
    else:
        add("cpi", [[f"{day[:4]}-10-01", value] for day, value in fred.get("year_inflation", [])], "World Bank, through FRED", "year")
    for figure in ("10y", "unemployment", "gdp_year"):
        add(figure, fred.get(figure), "OECD, through FRED")
    add("jobs", yearly(fred.get("jobs", [])), "OECD, through FRED")
    add("gdp", [[day, ((1 + value / 100) ** 4 - 1) * 100] for day, value in fred.get("gdp", [])], "OECD, through FRED")
    if fred.get("per_person") and fred.get("people"):
        people = dict(map(tuple, fred["people"]))
        total = [[day, value * people[day]] for day, value in fred["per_person"] if day in people]
        # Dated in its last quarter, so that a chart doesn't show a year's growth before it happened
        add("gdp_year", [[f"{day[:4]}-10-01", value] for day, value in yearly(total)], "World Bank, through FRED", "year")
    return found
