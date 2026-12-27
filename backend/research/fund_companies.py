"""Full lists of what funds hold, from the fund companies' own sites. Free and without a key.

iShares (US and Canada), Vanguard (US), State Street (SPDR) and Invesco publish everything their funds hold. Each reader
gives rows for fund_holdings.Holding. A company that isn't here, or whose site changed, leaves the fund to Yahoo's list.
To add a company, write a reader and add it to COMPANIES. The SEC has a list for every US fund, but refuses programs that
don't send it someone's contact address, so the app doesn't use it.
"""
import csv
import io
import json
import re
import zipfile
from datetime import datetime
from html import unescape
from urllib.parse import quote
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from backend.common.shared import num
from backend.common.yahoo import BROWSER
from backend.news.upcoming import remember

TIMEOUT = 25
MOST_BYTES = 40_000_000
LIST_SECONDS = 24 * 3600
VANGUARD_ROWS = 20000
CANADA = ".TO"
# The fund company's name for a stock exchange -> the end of its tickers at Yahoo. Others keep only the company's name
EXCHANGES = {"toronto": CANADA, "nasdaq omx nordic": ".ST", "nyse euronext - euronext paris": ".PA", "euronext amsterdam": ".AS", "nyse euronext - euronext brussels": ".BR",
             "nyse euronext - euronext lisbon": ".LS", "tokyo": ".T", "london": ".L", "asx": ".AX", "xetra": ".DE", "six swiss": ".SW", "hong kong": ".HK", "borsa italiana": ".MI",
             "bolsa de madrid": ".MC", "copenhagen": ".CO", "helsinki": ".HE", "oslo": ".OL", "singapore": ".SI", "wiener": ".VI", "new zealand": ".NZ", "tel aviv": ".TA",
             "taiwan": ".TW", "korea": ".KS", "national stock exchange of india": ".NS", "nasdaq": "", "new york": "", "nyse": "", "cboe bzx": ""}
CURRENCIES = {"USD": "", "CAD": CANADA, "JPY": ".T", "GBP": ".L", "AUD": ".AX", "CHF": ".SW", "HKD": ".HK", "SEK": ".ST", "DKK": ".CO", "NOK": ".OL", "SGD": ".SI", "NZD": ".NZ", "ILS": ".TA", "TWD": ".TW", "INR": ".NS"}
# Two first letters of a security's number -> what it is priced in. For Vanguard, which doesn't say
PRICED_IN = {"US": "USD", "CA": "CAD", "JP": "JPY", "GB": "GBP", "CH": "CHF", "AU": "AUD", "HK": "HKD", "TW": "TWD", "KR": "KRW", "IN": "INR", "CN": "CNY", "SE": "SEK", "DK": "DKK", "NO": "NOK",
             "SG": "SGD", "NZ": "NZD", "IL": "ILS", "BR": "BRL", "MX": "MXN", "ZA": "ZAR", "SA": "SAR", "AE": "AED", "TH": "THB", "MY": "MYR", "ID": "IDR", "PL": "PLN", "TR": "TRY",
             "PH": "PHP", "CL": "CLP", "QA": "QAR", "KW": "KWD", "HU": "HUF", "CZ": "CZK", **dict.fromkeys(("DE", "FR", "NL", "IT", "ES", "FI", "BE", "IE", "AT", "PT", "LU", "GR"), "EUR")}
COUNTRIES = {"JP": ".T", "GB": ".L", "DE": ".DE", "FR": ".PA", "CH": ".SW", "AU": ".AX", "HK": ".HK", "TW": ".TW", "IN": ".NS", "IT": ".MI", "ES": ".MC", "SE": ".ST", "DK": ".CO", "NO": ".OL", "FI": ".HE"}
# Yahoo's names of the sectors inside funds, and the names on the lists of iShares -> Yahoo's names for stocks
SECTORS = {"realestate": "Real Estate", "consumer_cyclical": "Consumer Cyclical", "basic_materials": "Basic Materials",
           "consumer_defensive": "Consumer Defensive", "technology": "Technology", "communication_services": "Communication Services",
           "financial_services": "Financial Services", "utilities": "Utilities", "industrials": "Industrials",
           "energy": "Energy", "healthcare": "Healthcare"}
LISTED_SECTORS = {"information technology": "Technology", "communication": "Communication Services", "communication services": "Communication Services",
                  "consumer discretionary": "Consumer Cyclical", "consumer staples": "Consumer Defensive", "financials": "Financial Services", "health care": "Healthcare",
                  "industrials": "Industrials", "materials": "Basic Materials", "real estate": "Real Estate", "energy": "Energy", "utilities": "Utilities"}
# Two first letters of a security's number -> its country. Without Ireland, the Cayman Islands and other places where companies
# from elsewhere are registered: Tencent has a number from the Cayman Islands
FROM_NUMBER = {"US": "United States", "CA": "Canada", "JP": "Japan", "GB": "United Kingdom", "CH": "Switzerland", "AU": "Australia", "TW": "Taiwan", "KR": "South Korea",
               "IN": "India", "CN": "China", "FR": "France", "DE": "Germany", "NL": "Netherlands", "ES": "Spain", "SE": "Sweden", "IT": "Italy", "BR": "Brazil", "DK": "Denmark",
               "HK": "Hong Kong", "SG": "Singapore", "IL": "Israel", "ZA": "South Africa", "SA": "Saudi Arabia", "FI": "Finland", "BE": "Belgium", "MX": "Mexico",
               "AE": "United Arab Emirates", "NO": "Norway", "TH": "Thailand", "MY": "Malaysia", "PL": "Poland", "AT": "Austria", "GR": "Greece", "TR": "Turkey", "KW": "Kuwait",
               "ID": "Indonesia", "NZ": "New Zealand", "QA": "Qatar", "CL": "Chile", "PT": "Portugal", "PH": "Philippines", "HU": "Hungary", "CO": "Colombia", "CZ": "Czech Republic",
               "RO": "Romania", "EG": "Egypt", "IS": "Iceland", "PE": "Peru", "VN": "Vietnam"}
COUNTRY_NAMES = {"Korea (South)": "South Korea", "Russian Federation": "Russia", "European Union": "", "-": ""}    # as iShares writes them -> as Yahoo does
OWN_WAY = {"BRKB": "BRK-B", "BFB": "BF-B", "BFA": "BF-A", "LENB": "LEN-B", "HEIA": "HEI-A"}    # without a sign between the share class
CASH = re.compile(r"\bcash\b|\bcurrency\b| dollar$", re.IGNORECASE)
MONEY_FUND = re.compile(r"money market|cash cl inst|government & agency portfolio|liquidity fund|liquid assets portfolio|market liquidity", re.IGNORECASE)    # where funds park their cash
FUND = re.compile(r"\b(etf|ishares|vanguard .*(index|fund)|spdr)\b", re.IGNORECASE)


# ------------------------------------------------------------------ reading
def get(url):
    with urlopen(Request(url, headers=BROWSER), timeout=TIMEOUT) as reply:
        data = reply.read(MOST_BYTES + 1)
    if len(data) > MOST_BYTES:
        raise ValueError("the file is too large")
    return data


def number(text):
    return num(str(text).replace(",", "")) if text is not None else None


def date_in(text, *forms):
    for form in forms:
        try:
            return datetime.strptime(text.strip(), form).date().isoformat()
        except ValueError:
            pass


def ticker(symbol, ending):
    """A ticker as Yahoo writes it. ending: of its exchange, or None if that isn't known."""
    symbol = (symbol or "").strip().upper().strip(".")
    if ending is None or not symbol or symbol == "-":
        return ""
    if ending == ".HK":
        symbol = symbol.zfill(4)
    symbol = OWN_WAY.get(symbol, symbol) if not ending else symbol
    if not ending and symbol[0].isdigit():
        return ""    # from another country after all
    symbol = re.sub(r"[ ./]+", "-", symbol) + ending
    return symbol if re.fullmatch(r"[A-Z0-9.\-]{1,10}", symbol) else ""


def bond_id(cusip, isin):
    """The nine signs that both numbers of an American or Canadian bond have in common, or the whole number of another one."""
    cusip, isin = (cusip or "").strip("- "), (isin or "").strip("- ")
    return cusip or (isin[2:11] if isin[:2] in ("US", "CA") else isin)


def country_of(isin, name=""):
    """Where a security is from by its number, or nothing if that can't tell. An American certificate of a foreign company has an American number."""
    return "" if re.search(r"\b(ADR|ADS|GDR)\b", name or "", re.IGNORECASE) else FROM_NUMBER.get((isin or "")[:2], "")


def row(name, value, symbol="", kind="stock", id="", local="", currency="", sector="", country=""):
    """sector and country: as the list writes them, or nothing if it doesn't say."""
    name = " ".join(unescape(name or "").split())
    if MONEY_FUND.search(name) or (kind == "stock" and not symbol and CASH.search(name)):
        kind = "cash"
    elif kind == "stock" and FUND.search(name):
        kind = "fund"
    return {"name": name or symbol, "part": value, "symbol": symbol, "kind": kind, "id": id, "local": (local or "").strip().upper(),
            "currency": currency if re.fullmatch("[A-Z]{3}", currency or "") else "",
            "sector": LISTED_SECTORS.get((sector or "").lower(), ""), "country": COUNTRY_NAMES.get(country, country or "")}


def shares_of(rows):
    """Turns amounts of money into parts of the fund. What a fund owes, such as for trades that aren't settled, is left out."""
    total = sum(r["part"] for r in rows)
    if total <= 0:
        raise ValueError("no amounts")
    return [{**r, "part": r["part"] / total} for r in rows if r["part"] > 0]


# ------------------------------------------------------------------ iShares
def ishares_funds(site, address):
    """{ticker: address of its page} of all iShares funds of a country."""
    def load():
        found = json.loads(get(f"{site}{address}&siteEntryPassthrough=true"))
        return {f["localExchangeTicker"].upper(): f["productPageUrl"] for f in found.values() if f.get("localExchangeTicker") and f.get("productPageUrl")}
    return remember(("ishares", site), load, LIST_SECONDS)[0] or {}


def exchange_ending(name):
    name = (name or "").lower()
    return next((ending for part, ending in EXCHANGES.items() if part in name), None)


def read_ishares(text):
    lines = text.lstrip("\ufeff").splitlines()
    head = next(i for i, line in enumerate(lines) if line.startswith(("Ticker,", "Name,")))
    date = next((date_in(next(csv.reader([line]))[1], "%b %d, %Y") for line in lines[:head] if line.startswith("Fund Holdings as of,")), None)
    rows = []
    for r in csv.DictReader(lines[head:]):
        value, kind = number(r.get("Market Value")), (r.get("Asset Class") or "").lower()
        if value is None:
            if rows:
                break    # the small print below the table
            continue
        if "equity" in kind or kind in ("reit", "etf"):
            rows.append(row(r["Name"], value, ticker(r.get("Ticker"), exchange_ending(r.get("Exchange"))), local=r.get("Ticker"), currency=r.get("Market Currency"),
                            sector=r.get("Sector"), country=r.get("Location")))
        elif "fixed income" in kind or "bond" in kind:
            title = " ".join(x for x in (r["Name"], r.get("Coupon (%)") and f"{r['Coupon (%)']}%", r.get("Maturity")) if x and x != "-")
            rows.append(row(r["Name"], value, kind="bond", id=bond_id(r.get("CUSIP"), r.get("ISIN")) or title, currency=r.get("Market Currency"), country=r.get("Location")) | {"name": title})
        else:
            rows.append(row(r["Name"], value, kind="cash" if any(w in kind for w in ("cash", "money", "fx", "forward")) else "other"))
    return shares_of(rows), date


def ishares_page(name):
    """Where the list of a Canadian iShares fund is, such as XIU. With &asOfDate=20251231 behind it, the one of a past day."""
    site = "https://www.blackrock.com"
    page = ishares_funds(site, "/ca/investors/en/product-screener/product-screener-v3.1.jsn?dcrPath=/templatedata/config/product-screener-v3/data/en/ca-one/product-screener-backend-config").get(name)
    return page and f"{site}{page}/1464253357814.ajax?fileType=csv&fileName={quote(name)}_holdings&dataType=fund"


def ishares_file(symbol):
    """The text of an iShares fund's daily list, from the US site or for .TO the Canadian one. None if there is no such fund. bond_lists.py reads it too."""
    if symbol.endswith(CANADA):
        address = ishares_page(symbol.removesuffix(CANADA))
    else:
        site = "https://www.ishares.com"
        page = ishares_funds(site, "/us/product-screener/product-screener-v3.1.jsn?dcrPath=/templatedata/config/product-screener-v3/data/en/us-ishares/ishares-product-screener-backend-config").get(symbol)
        address = page and f"{site}{page}/latest-holdings.csv"
    return address and get(address).decode("utf-8", "replace")


def ishares_us(symbol):
    text = ishares_file(symbol)
    return text and (*read_ishares(text), "iShares")


def ishares_canada(symbol):
    text = ishares_file(symbol)
    return text and (*read_ishares(text), "iShares Canada")


# ------------------------------------------------------------------ Vanguard
def vanguard_ticker(r, american):
    """american: whether the fund is almost all American. Then its few foreign companies, such as Accenture, trade in New York too."""
    country = (r.get("isin") or "")[:2]
    return ticker(r.get("ticker"), "" if american or country == "US" else CANADA if country == "CA" else COUNTRIES.get(country))


def read_vanguard(stocks, bonds):
    """What Vanguard's page loads: one list of stocks and one of bonds. Their values are exact, and their percentages are rounded."""
    rows = []
    american = sum((r.get("isin") or "").startswith("US") for r in stocks) > 0.9 * len(stocks)    # a world fund is mostly American too, and its BA is BAE Systems as well as Boeing
    for r in stocks:
        rows.append(row(r.get("longName"), number(r.get("marketValue")) or 0, vanguard_ticker(r, american), local=r.get("ticker"),
                        currency="USD" if american else PRICED_IN.get((r.get("isin") or "")[:2]), country=country_of(r.get("isin"), r.get("longName"))))
    for r in bonds:    # its bond funds hold dollar bonds, or hedge the other ones into dollars
        title = " ".join(x for x in (r.get("longName"), r.get("couponRate") and f"{number(r['couponRate']):g}%", r.get("maturityDate")) if x)
        rows.append(row(r.get("longName"), number(r.get("marketValue")) or 0, kind="bond", id=bond_id(r.get("cusip"), r.get("isin")) or title, currency="USD", country=country_of(r.get("isin"))) | {"name": title})
    return shares_of(rows)


def vanguard(symbol):
    if symbol.endswith(CANADA):
        return None    # Vanguard Canada's site has no such file. Many of its funds hold American ones, which are read here
    found = {}
    for kind in ("stock", "bond"):
        found[kind] = json.loads(get(f"https://investor.vanguard.com/vmf/api/{quote(symbol)}/portfolio-holding/{kind}?start=1&count={VANGUARD_ROWS}"))
        got = found[kind].get("fund", {}).get("entity", [])
        found[kind]["rows"] = got if isinstance(got, list) else [got]
        if len(found[kind]["rows"]) < 0.98 * (number(found[kind].get("size")) or 0):
            raise ValueError("only a part of the list came")
    date = (found["stock"].get("asOfDate") or found["bond"].get("asOfDate") or "")[:10]
    return read_vanguard(found["stock"]["rows"], found["bond"]["rows"]), date or None, "Vanguard"


# ------------------------------------------------------------------ State Street
def sheet_rows(data):
    """The first sheet of an Excel file as lists of text. The app has no other use for a package that reads Excel files."""
    main = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(io.BytesIO(data)) as book:
        if sum(f.file_size for f in book.infolist()) > 4 * MOST_BYTES:
            raise ValueError("the file is too large")
        shared = ["".join(t.text or "" for t in s.iter(f"{main}t")) for s in ElementTree.fromstring(book.read("xl/sharedStrings.xml"))]
        sheet = ElementTree.fromstring(book.read("xl/worksheets/sheet1.xml"))
    for line in sheet.iter(f"{main}row"):
        cells = {}
        for cell in line:
            value = cell.find(f"{main}v")
            text = value.text if value is not None else "".join(t.text or "" for t in cell.iter(f"{main}t"))
            cells[re.match(r"[A-Z]+", cell.get("r"))[0]] = shared[int(text)] if cell.get("t") == "s" and text else text or ""
        yield cells


def read_state_street(data):
    rows, head, date = [], None, None
    for cells in sheet_rows(data):
        if head is None:
            if cells.get("A") == "Holdings:":
                date = date_in(cells.get("B", "").removeprefix("As of "), "%d-%b-%Y")
            if cells.get("A") == "Name":
                head = {name: column for column, name in cells.items()}
            continue
        at = lambda name: cells.get(head.get(name), "")
        part = number(at("Weight"))
        if part is None:
            if not cells.get("A"):
                break
            continue
        if "Coupon" in head:
            rows.append(row(at("Name"), part, kind="bond", id=bond_id("", at("Identifier")), currency=at("Local Currency")))
        else:
            rows.append(row(at("Name"), part, ticker(at("Ticker"), CURRENCIES.get(at("Local Currency"))), "cash" if at("Ticker") == "-" else "stock", local=at("Ticker"), currency=at("Local Currency")))
    return [{**r, "part": r["part"] / 100} for r in rows if r["part"] > 0], date


def state_street(symbol):
    return *read_state_street(get(f"https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/holdings-daily-us-en-{quote(symbol.lower())}.xlsx")), "State Street"


# ------------------------------------------------------------------ Invesco
def read_invesco(found):
    rows = []
    for r in found["holdings"]:
        part, kind = num(r.get("percentageOfTotalNetAssets")), (r.get("securityTypeName") or "").lower()
        if not part or part <= 0:
            continue
        if any(w in kind for w in ("stock", "depositary", "receipt", "reit", "real estate", "equity", "ordinary", "partnership", "fund", "etf")):
            rows.append(row(r.get("issuerName"), part / 100, ticker(r.get("ticker"), CURRENCIES.get(r.get("currency"))), local=r.get("ticker"), currency=r.get("currency")))
        elif any(w in kind for w in ("bond", "note", "loan", "debt", "treasury", "mortgage")):
            rows.append(row(r.get("issuerName"), part / 100, kind="bond", id=bond_id(r.get("cusip"), ""), currency=r.get("currency")))
        else:
            rows.append(row(r.get("issuerName"), part / 100, kind="cash" if any(w in kind for w in ("cash", "currency", "money")) else "other"))
    return rows, found.get("effectiveDate")


def invesco(symbol):
    page = get(f"https://www.invesco.com/us/financial-products/etfs/product-detail?audienceType=Investor&ticker={quote(symbol)}").decode("utf-8", "replace")
    number = re.search(r'<meta name="cusip" content="(\w{9})"', page)    # the lists are under a fund's number, except that of QQQ, which has its own site
    which = f"{number[1]}/holdings/fund?idType=cusip" if number else f"{quote(symbol)}/holdings/fund?idType=ticker&interval=monthly"
    return *read_invesco(json.loads(get(f"https://dng-api.invesco.com/cache/v1/accounts/en_US/shareclasses/{which}&productType=ETF"))), "Invesco"


# ------------------------------------------------------------------ which one
COMPANIES = [("blackrock", ishares_us), ("ishares", ishares_us), ("vanguard", vanguard), ("state street", state_street), ("spdr", state_street), ("invesco", invesco)]
EXAMPLES = {"IVV": "iShares", "XIU.TO": "BlackRock Canada", "VOO": "Vanguard", "SPY": "State Street", "QQQ": "Invesco"}    # the data check asks for these


def full_list(symbol, info):
    """(rows, day such as 2026-12-22, source), or None if the fund's company isn't one of these. An error if its site doesn't answer.

    info: Yahoo's data about the fund
    """
    name = f"{info.get('fundFamily') or ''} {info.get('longName') or ''}".lower()
    read = next((read for words, read in COMPANIES if words in name), None)
    if symbol.endswith(CANADA):
        read = ishares_canada if read is ishares_us else None
    elif "." in symbol:
        read = None
    found = read and read(symbol)
    return (found[0], found[2], found[1]) if found and found[0] else None
