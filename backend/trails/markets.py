"""The markets: stocks, world indexes, the economy, bonds, currencies, commodities, real estate, private investments and options."""
from datetime import datetime, timezone

from backend.trails import ASSUMPTION, CALCULATED, CHOICE, DELAYED, ESTIMATE, ESTIMATED, MISSING, PRICE, PUBLISHED, YAHOO, YOURS, detail, figure

CLOSES = f"{YAHOO}, adjusted for splits and dividends"
PERIODS = {"1 day": "the trading day before", "1 week": "a week earlier", "1 month": "a month earlier", "3 months": "3 months earlier", "This year": "the end of last year", "1 year": "a year earlier", "Past year": "a year earlier"}
GUESS = {"kind": ESTIMATE, "mark": ESTIMATED}
CORRELATION = "Covariance of the daily changes ÷ (one's standard deviation × the other's)"
SWINGS = "Standard deviation of daily changes × √252"


def moves(source, as_of=None, what="Latest price", **more):
    return [figure(name, f"{what} ÷ {'price' if what == 'Latest price' else 'level'} {then} − 1", source=source, as_of=as_of, **more) for name, then in PERIODS.items()]


def clock(seconds):
    return f"{datetime.fromtimestamp(seconds, timezone.utc):%Y-%m-%d %H:%M} UTC" if seconds else None


def day_of(seconds):
    return f"{datetime.fromtimestamp(seconds, timezone.utc):%Y-%m-%d}" if seconds else None


def lacking(names):
    return {"mark": MISSING, "why": f"Left out, because their data didn't arrive: {', '.join(map(str, names))}."} if names else {}


# ------------------------------------------------------------------ stocks
def market(r):
    s, v = r["stocks"], r["volatility"]
    out = []
    if s:
        lists = f"{YAHOO}'s lists of US stocks worth over ${r['size']:g} billion"
        many = [("Stocks counted", s["count"], "number", PRICE, lists, s["day"])]
        gap = lacking((r.get("failed") or {}).get("stocks"))
        out += [
            figure("Stocks rising", "Stocks above their last close ÷ all stocks counted", [("Rising", s["rising"], "number", PRICE, lists, s["day"]), *many], as_of=s["day"], **gap),
            figure("Above their 50-day average", "Stocks above the average of their past 50 closing prices ÷ all stocks counted", many, as_of=s["day"], **gap), figure("Above their 200-day average", "Stocks above the average of their past 200 closing prices ÷ all stocks counted", many, as_of=s["day"], **gap),
            figure("New 1-year highs and lows", "Stocks that reached their highest or lowest price of the past year", many, as_of=s["day"], **gap),
        ]
    if v:
        day, points = v["date"], ("VIX", v["vix"], "number", PRICE, f"Cboe, through {YAHOO}", v["date"])
        index = {"kind": PRICE, "source": f"Cboe, through {YAHOO}", "as_of": day}
        out += [
            figure("VIX", "The yearly swing of the S&P 500 that option prices expect over the next 30 days", notes=["About 1 day's move = VIX ÷ √252."], **index), figure("Compared with", "Days with a lower VIX ÷ all days before today, over the range of the graph", [points], as_of=day),
            figure("Lowest and highest", "Of the closes in the range of the graph", **index),
            figure("Expected over the next 3 months", "Like the VIX, from options of the next 3 months (VIX3M)", **index), figure("VXN", "Like the VIX, for the Nasdaq 100", **index),
            figure("S&P 500, past 20 trading days", "Standard deviation of the daily changes × √252 × 100", source=YAHOO, as_of=day),
        ]
    funds = {x["name"]: detail(source=f"{x['fund']}, a fund that follows it, {YAHOO}", as_of=x["date"]) for x in r["sectors"] or []}
    return [*out, figure("S&P 500", "Price now ÷ the last close − 1", source=f"SPY, {YAHOO}", as_of=s and s["day"]), *moves(YAHOO, s and s["day"], rows=funds), figure("Worth", "Price × shares", kind=PRICE, source=YAHOO), figure("Price", "", kind=PRICE, source=YAHOO, as_of=s and s["day"]),
            figure("Change", "Price ÷ last close − 1", source=YAHOO, as_of=s and s["day"]), figure("Now", "The sector's strength against the S&P 500, and whether it grows or shrinks", source=f"Sector funds, {YAHOO}", notes=["Compared with SPY over the past months. Both numbers are measured against their own usual size."])]


def world(r):
    rows = {x["name"]: detail(source=f"{x['symbol']}, {YAHOO}", as_of=x["date"], notes=[f"Last trade {clock(x['at'])}. " + ("The market is open, and Yahoo can be 15 minutes or more behind." if x["open"] else "The market is closed.")],
                              **({"mark": DELAYED, "why": "This market is open, and Yahoo's index levels can be 15 minutes or more behind."} if x["open"] else {})) for g in r["regions"] for x in g["indexes"]}
    plain = {n: {k: v for k, v in x.items() if k not in ("mark", "why")} for n, x in rows.items()}
    gap = lacking(r["missing"])
    return [figure("Level", "In the index's own currency, without dividends", kind=PRICE, source=YAHOO, rows=rows, **gap), *moves(YAHOO, what="Latest level", rows=plain), figure("Index level", kind=PRICE, source=YAHOO)]


def network(r):
    return [figure("Correlation", CORRELATION, source=CLOSES, as_of=r["to"], notes=[f"{r['days']} daily returns from {r['from']} to {r['to']}.", "Within and between sectors it is the average of all pairs of companies."], missing="A stock with too few prices is left out and named.", **lacking(r["missing"]))]


def network_stress(r):
    return [figure("Correlation", CORRELATION + ", on the days named above the column", source=CLOSES, missing="A pair without enough days stays empty.")]


def suggestions(r):
    checked = clock(r["checked_at"])
    return [
        figure("Price", "", kind=PRICE, source=YAHOO, as_of=checked), figure("P/E", "Price ÷ profit per share of the past 12 months", source=YAHOO, as_of=checked), figure("Dividend yield", "Dividends of the next 12 months at the current rate ÷ price", source=YAHOO, as_of=checked),
        figure("Past year", "Price ÷ price a year earlier − 1", source=YAHOO, as_of=checked), figure("Worst drop in the past year", "Low ÷ the high before it − 1", source=YAHOO, as_of=checked),
    ]


def sell_ideas(r):
    day = max((i["price_date"] for i in r["ideas"]), default=None)
    return [
        figure("Price", "", kind=PRICE, source=YAHOO, as_of=day), figure("P/E", "Price ÷ profit per share of the past 12 months", source=YAHOO, as_of=day),
        figure("Past year", "Price ÷ price a year earlier − 1", source=CLOSES, as_of=day), figure("Worst drop in the past year", "Low ÷ the high before it − 1", source=CLOSES, as_of=day),
        figure("Score", "Points earned ÷ points possible × 100, over the checks that Yahoo has a figure for", source=YAHOO, as_of=day),
        figure("Profit or loss on this sale", "Shares to sell × (price − your average cost)", source=f"{YOURS} and {YAHOO}", as_of=day),
    ]


# ------------------------------------------------------------------ economy
ECONOMY = {"Central bank rate": ("policy", "The rate that the central bank sets, or the top of its range"), "Inflation, past year": ("cpi", "Consumer prices ÷ the same month a year earlier − 1"), "Unemployment rate": ("unemployment", "People without a job who look for one ÷ everyone who works or looks"),
           "New jobs in the month": ("new_jobs", "Jobs this month − the month before"), "Employment growth, past year": ("jobs", "Jobs ÷ the same month a year earlier − 1"), "Economic growth, yearly rate": ("gdp", "(Output after inflation ÷ the quarter before)⁴ − 1"),
           "Economic growth, past year": ("gdp_year", "Output after inflation ÷ the same quarter a year earlier − 1"), "10-year government bond": ("10y", "The yearly return at today's price if you hold it for 10 years")}


def economic(series, names):
    """names: {start of a series' key: country as on the page}"""
    out = []
    for label, (key, how) in ECONOMY.items():
        rows = {}
        for code, country in names.items():
            found = series.get(f"{code}_{key}")
            if found and found["points"]:
                rows[country] = detail(source=found["source"], as_of=found["points"][-1][0])
        if rows:
            out.append(figure(label, how, kind=PUBLISHED, rows=rows, missing="A country without the figure shows a dash.", notes=["The date is the start of the month or quarter that it describes. Offices publish it weeks later and can revise it."] if key not in ("policy", "10y") else []))
    return out


def economy(r):
    s = r["series"]
    spreads = {}
    for name, key, how in (("US, 10-year minus 2-year", "us_slope", "10-year yield − 2-year yield"), ("Canada, 10-year minus 2-year", "ca_slope", "10-year yield − 2-year yield"), ("US company", "us_company", "Average yield of Moody's Baa bonds − 10-year Treasury yield"), ("US risky", "us_risky", "Average extra yield of bonds rated below BBB")):
        if s.get(key):
            spreads[name] = detail(source=s[key]["source"], as_of=s[key]["points"][-1][0], formula=how)
    return [*economic(s, {"us": "United States", "ca": "Canada"}), *[figure(n, "Difference between two yields, in percentage points", source="Federal Reserve, Bank of Canada and FRED", rows=spreads) for n in ("Now", "A month earlier", "A year earlier")],
            figure("Economic figure", "As published by the source named below the chart", kind=PUBLISHED)]


def economy_countries(r):
    return economic(r["series"], r["names"])


def economy_prices(r):
    rows = {x["name"]: detail(source=f"{x['symbol']}, {YAHOO}" if not x["monthly"] else "The month's average, IMF, through FRED", as_of=x["date"], **({"mark": DELAYED, "why": "This is the average price of a month, not today's price."} if x["monthly"] else {})) for part in ("currencies", "commodities") for x in r[part]}
    plain = {n: {k: v for k, v in x.items() if k not in ("mark", "why")} for n, x in rows.items()}
    return [figure("Price", "", kind=PRICE, source=YAHOO, rows=rows, **lacking(r["failed"])), *moves(YAHOO, rows=plain)]


def economy_calendar(r):
    return [figure("Announcement", "As collected by Yahoo's calendar. Expected numbers are averages of economists' guesses", kind=PUBLISHED, source=f"{YAHOO}'s calendar", as_of=clock(r["at"]), missing="It stays empty until the number is out.")]


# ------------------------------------------------------------------ bonds
def curves(r):
    c = {x["code"]: x for x in r["countries"]}
    us = c.get("us")
    base = {"source": us["source"], "as_of": us["day"], "kind": PUBLISHED} if us else {"kind": PUBLISHED}
    rows = {x["name"]: detail(source=x["source"], as_of=x["day"]) for x in r["countries"]}
    how = "The yearly return at today's price if you hold it to the end"
    return [
        *[figure(n, how, **base) for n in ("US 2-year", "US 10-year", "US 30-year")], figure("10-year minus 2-year", "10-year yield − 2-year yield", **{**base, "kind": CALCULATED}),
        figure("US 10-year, above inflation", "Yield of 10-year bonds that rise with inflation (TIPS)", kind=PUBLISHED, source="Federal Reserve, through FRED"), figure("Inflation expected for 10 years", "10-year yield − 10-year yield above inflation", source="Federal Reserve, through FRED", kind=ESTIMATE),
        figure("Yield", how + ". Lengths in between are worked out from their neighbors", kind=PUBLISHED, rows=rows, missing="A length that the country doesn't publish stays empty.", **lacking(r["failed"])),
    ]


def spreads(r):
    rows = {x["name"]: detail(as_of=x["day"], notes=[f"Data since {x['since']}."]) for x in r["rows"]}
    base = {"source": "ICE BofA's bond indexes, through FRED", "rows": rows}
    three = "Of the time range picked above the graphs. Free data goes back three years only."
    return [figure("Yield", "Average yearly return of the group's bonds at today's prices", kind=PUBLISHED, **base), figure("Spread", "Average yield − yield of US Treasury bonds with the same length, without the value of early repayment", kind=PUBLISHED, **base),
            figure("In a month", "Spread now − a month earlier", **base), figure("In a year", "Spread now − a year earlier", **base), figure("Lowest", three, **base), figure("Highest", three, **base)]


def bonds_found(r):
    base = {"source": "Bond lists of iShares funds", "as_of": r["day"], "missing": "A bond that no list has can't be found here.", **lacking(r["failed"])}
    return [figure("Price", "Per 100 of face value", kind=PRICE, **base), figure("Yield", "The yearly return at this price if you hold it to the end, or to the earliest repayment if that is less", **base), figure("Coupon", "Interest a year on the face value", kind=PUBLISHED, **base),
            figure("Spread", "Yield − US Treasury yield for the same time", **base), figure("Duration", "How many percent the price falls when yields rise 1 point", **base), figure("Matures", "", kind=PUBLISHED, **base)]


# ------------------------------------------------------------------ currencies
def currencies(r):
    rows = {x["name"]: detail(as_of=x["date"]) for x in r["rows"]}
    c = r["correlations"] or {}
    return [figure("Price in", "What one unit costs", kind=PRICE, source=YAHOO, rows=rows, **lacking(r["failed"])), *moves(YAHOO, rows=rows), figure("Past month", SWINGS + ", past month", source=YAHOO, rows=rows), figure("Past year", SWINGS + ", past year", source=YAHOO, rows=rows),
            figure("Correlation", CORRELATION, source=YAHOO, as_of=c.get("to"), notes=[f"Daily changes against {r['base']} from {c.get('from')} to {c.get('to')}."])]


def currency_interest(r):
    rows = {code: detail(source=x["source"], as_of=x["day"], **({"mark": DELAYED, "why": f"This rate comes out once a {x['every']}, so it isn't today's."} if x["every"] == "month" else {})) for code, x in r["rates"].items()}
    return [figure("Interest rate", "What banks pay each other for the time named next to it", kind=PUBLISHED, rows=rows, missing="A currency without a free source is left out."), figure("Against", "Its interest rate − the other currency's, in points", rows={k: detail(source=x["source"], as_of=x["day"]) for k, x in r["rates"].items()})]


def currency_pair(r):
    rates = [(f"Interest rate, {code}", x["now"] / 100, "percent", PUBLISHED, f"{x['source']}, {x['kind']}", x["day"]) for code, x in (r.get("interest") or {}).items() if x]
    base = {"source": YAHOO, "as_of": r["date"]}
    return [figure(f"1 {r['one']} costs", "", kind=PRICE, **base), *[figure(n, "Rate now ÷ rate at the start of the chart − 1", **base) for n in ("1 month", "3 months", "This year", "1 year", "5 years", "10 years", "15 years", "All")],
            figure("Past year's range", "Lowest and highest rate of the past year. The part is (now − low) ÷ (high − low)", [("Now", r["rate"], "number", PRICE, YAHOO, r["date"]), ("Low", r["low"], "number", PRICE, YAHOO, None), ("High", r["high"], "number", PRICE, YAHOO, None)], **base),
            figure("Volatility, 3 months", SWINGS, **base), figure("Interest rate gap", f"Interest rate of {r['one']} − {r['other']}", rates)]


def currency_forward(r):
    guess = {**GUESS, "why": "Worked out from interest rates, because no futures price was found."} if r["estimated"] else {}
    return [figure("Rate", "What the market agrees on today for an exchange on that day", [("Rate today", r["rate"], "number", PRICE, YAHOO, r["rate_day"])], kind=PRICE, source=f"Futures of the Chicago Mercantile Exchange, {YAHOO}", as_of=r["day"], notes=["Days between two contracts are worked out from both. It isn't a forecast."], **{**guess, **lacking(r["missing"])}),
            figure("Against today", "Rate ÷ rate today − 1"), figure("A year", "The difference from today's rate, for a whole year")]


def currency_exposure(r):
    total = ("Account value", r["total"], "money", CALCULATED, "Cash and stocks at the latest prices", None)
    foreign = [(x["name"], x["value"], "money", CALCULATED, "Shares × latest price", None) for x in r["rows"] if x["code"] != r["currency"]]
    rows = {x["name"]: detail([(f["name"], f["value"], "money", CALCULATED, "", None) for f in x["from"][:12]]) for x in r["rows"]}
    gap = {"mark": MISSING, "why": f"Nobody lists what {', '.join(r['unread'])} holds."} if r["unread"] else {}
    return [figure("In other currencies", "Value of what depends on another currency ÷ account value", [*foreign, total], **gap), figure("Usual swing in a year", SWINGS.replace("changes", "changes of the exchange rates × what you own in them today"), foreign, kind=ESTIMATE, source=YAHOO),
            figure("Exchange rates, past year", "What you own today × (1 − rate a year ago ÷ rate now)", foreign, source=YAHOO), figure("Exchange rates, since you bought", "What you paid, at today's rate − what you paid, at the rates back then", source=f"{YOURS} and {YAHOO}"),
            figure("Value", "Shares × latest price. For a fund, the part it holds in the currency", rows=rows, **gap), figure("Of account", "Value ÷ account value", [total], rows=rows)]


# ------------------------------------------------------------------ commodities
def commodities(r):
    rows = {}
    for x in r["rows"]:
        mark = {"mark": DELAYED, "why": "This is the average price of a month, not today's price."} if x["monthly"] else {"mark": DELAYED, "why": "This price is over a week old."} if x["old"] else {}
        rows[x["name"]] = detail([("Price", x["price"], "number", PRICE, f"{x['sign']} {x['unit']}", x["date"])], source="The month's average, IMF, through FRED" if x["monthly"] else f"The nearest futures contract, {YAHOO}", as_of=x["date"], **mark)
    plain = {n: {k: v for k, v in x.items() if k not in ("mark", "why")} for n, x in rows.items()}
    base = {"rows": plain, "source": YAHOO}
    days = r["days"] or {}
    newest = days.get("to") or max((x["date"] for x in r["rows"]), default=None)    # of the finished days
    step = "When a futures contract runs out, the next one takes its place. The step between the two is in the change, though nobody gained or lost it."
    return [figure("Price", "The nearest futures contract, or a month's average", kind=PRICE, source=YAHOO, rows=rows, **lacking(r["missing"])), *moves(YAHOO, notes=[step], rows=plain),
            figure("5 years, per year", "(Price now ÷ 5 years earlier)^(1 ÷ 5) − 1", notes=[step], **base), figure("Past 10 years, per year", "(Price now ÷ 10 years earlier)^(1 ÷ 10) − 1", notes=[step], source=YAHOO), figure("Volatility, past year", SWINGS, source=YAHOO, as_of=newest),
            figure("Usual month", "Middle size of the change of the monthly average, past 5 years", source=YAHOO, as_of=newest), figure("Biggest rise this year", "Price now ÷ the end of last year − 1. The largest of all", source=YAHOO, as_of=newest), figure("Biggest fall this year", "Price now ÷ the end of last year − 1. The lowest of all", source=YAHOO, as_of=newest),
            figure("Wildest day to day", SWINGS + ". The largest of all", source=YAHOO, as_of=newest), figure("Return in a year", "Price at the end of the year ÷ the end of the year before − 1", notes=[step], **base),
            figure("Correlation", CORRELATION, source=YAHOO, as_of=days.get("to"), notes=[f"{days.get('count')} daily changes from {days.get('from')}, or monthly ones of 5 years if you pick those."])]


def commodity(r):
    return [figure("Price", "Closing price of this contract", kind=PRICE, source=YAHOO), figure("Against the nearest", "Price ÷ price of the nearest contract − 1", source=YAHOO), figure("Over the past month", "Price ÷ price a month earlier − 1", source=YAHOO), figure("Contracts traded", "Average a day over the past month", kind=PRICE, source=YAHOO)]


# ------------------------------------------------------------------ real estate and private investments
def described(methods, **more):
    """Figures from the METHOD of a file, which already says how each is worked out."""
    return [figure(m["name"].split(",")[0].split(" (")[0], m["how"] + ".", source=m.get("source", ""), kind=m.get("kind", CALCULATED), **({"mark": ESTIMATED, "why": "Worked out by the app from the statements, because companies publish theirs only in press releases."} if m.get("kind") == ESTIMATE else {}), **more) for m in methods.values()]


def reits(r):
    fund = r.get("fund") or {}
    return [*described(r["method"]), figure("All US REITs, past year", "Growth with dividends of VNQ, a fund with all of them", source=CLOSES, as_of=fund.get("day")), figure("Market value", "Price × shares", kind=PRICE, source=YAHOO, as_of=clock(r["at"])), figure("Price", "", kind=PRICE, source=YAHOO, as_of=clock(r["at"])),
            *moves(CLOSES, day_of(r["at"]), **lacking(r["missing"]))]


def reit(r):
    return [figure("Price", "", kind=PRICE, source=YAHOO, as_of=day_of(r.get("at"))), *described(r["method"]), figure("Amount", "Sum of the past four reported quarters", kind=PUBLISHED, source=f"Financial statements at {YAHOO}", as_of=r.get("until")), figure("Middle of", "The middle of the REITs with the same kind of buildings", source=YAHOO)]


def housing(r):
    s = r["series"]

    def made(name, key, how, kind=CALCULATED, more=()):
        x = s.get(key)
        return [figure(name, how, more, kind=kind, source=x["source"], as_of=x["day"], notes=["The date is the start of the period that it describes."])] if x else []

    loan, house = s.get("MORTGAGE30US"), s.get("MSPUS")
    parts = [("Middle price of a new house", house["now"], "USD", PUBLISHED, house["source"], house["day"]), ("30-year mortgage rate", loan["now"] / 100, "percent", PUBLISHED, loan["source"], loan["day"]), ("Paid up front", 0.2, "percent", ASSUMPTION, "Fixed in the app", None)] if loan and house else []
    return [*made("US house prices", "CSUSHPISA", "Index ÷ a year earlier − 1"), *made("Canada, after inflation", "QCAR628BIS", "Index ÷ a year earlier − 1"), *made("30-year mortgage", "MORTGAGE30US", "Average rate that lenders offer", PUBLISHED),
            *made("Payment on a new house", "MSPUS", "The equal monthly payment that pays off the loan and its interest in 360 months", more=parts), *made("Commercial property", "COMREPUSQ159N", "Price index ÷ a year earlier − 1", PUBLISHED), *made("Late commercial loans", "DRCRELEXFACBS", "Loans over 30 days late ÷ all loans of US banks", PUBLISHED)]


def private_listed(r):
    base = {"source": CLOSES, "as_of": r["day"], **lacking(r["missing"])}
    group = "Average return of its members with dividends, each with the same money at the start"
    return [*[figure(n, group, **base) for n in r["groups"].values()], figure("S&P 500", "Growth of SPY with dividends", **base), *[figure(n, "Growth over the range of the graph, with dividends", **base) for n in ("The past", "This year")], figure("1 year", "Growth over the past year, with dividends", **base), figure("3 years, per year", "Growth^(1 ÷ 3) − 1", **base), figure("5 years, per year", "Growth^(1 ÷ 5) − 1", **base),
            figure("Biggest drop", "Low ÷ the high before it − 1", **base), figure("Volatility", SWINGS, **base), figure("Beta", "Covariance with SPY's returns ÷ variance of SPY's returns", **base), figure("Dividend yield", "A year of dividends ÷ price", source=YAHOO), figure("Price to book", "Price ÷ (assets − debts) per share", source=YAHOO)]


def private_mine(r):
    typed = {"kind": CHOICE, "source": "What you typed"}
    return [*described(r["method"]), figure("Worth", "What you typed, minus what you still owe on it", **typed), figure("Paid in", "", **typed), figure("Got back", "", **typed), figure("Paid", "", **typed)]


def real_estate_mine(r):
    rows = {x["symbol"]: detail([("Value", x["value"], "money", CALCULATED, "Shares × latest price", None), ("Part in real estate", x["part"], "percent", PUBLISHED, x["source"], x["date"])]) for x in r["rows"]}
    t = r["totals"]
    whole = ("Everything you have", r["everything"], "money", CALCULATED, "Account and private holdings", None)
    gap = lacking(r["unknown"])
    return [figure("Real estate in all", "Stocks and REITs + inside funds + your own property", [("Stocks and REITs", t["stock"], "money", CALCULATED, YOURS, None), ("Inside funds", t["fund"], "money", CALCULATED, "Fund lists", None), ("Your own property", t["own"], "money", CHOICE, "What you typed", None), whole], [r["method"]], **gap),
            figure("Stocks and REITs", "Value of your real estate stocks", [whole]), figure("Inside funds", "Value of each fund × the part it has in real estate", [(s, x["amount"], "money", CALCULATED, x["source"], x["date"]) for s, x in ((x["symbol"], x) for x in r["rows"]) if x["where"] == "fund"], **gap), figure("Your own property", "What you typed, minus what you owe on it", kind=CHOICE),
            figure("Worth", "Shares × latest price", source=YAHOO), figure("Real estate in it", "", kind=PUBLISHED, rows=rows), figure("Amount", "Worth × the part in real estate", rows=rows)]


# ------------------------------------------------------------------ options
def late(r):
    return {"mark": DELAYED, "why": f"Option prices from Yahoo are about {r.get('delay', 15)} minutes late."} if r.get("open", True) else {}


def chain(r):
    at = r["at"][:16].replace("T", " ") + " UTC"
    base, model = {"source": YAHOO, "as_of": at}, {"source": f"Prices from {YAHOO}", "as_of": at, "kind": ESTIMATE}
    inputs = [("Stock price", r["stock"], "USD", PRICE, YAHOO, at), ("Days left", r["days"], "number", CALCULATED, "Calendar days", None), ("Safe rate", r["rate"], "percent", PRICE, f"US Treasury yield, {YAHOO}", None), ("Dividend yield", r["dividend"], "percent", PUBLISHED, YAHOO, None)]
    implied = "The yearly volatility at which a binomial tree, which counts that the option can be used on any day, gives its price"
    return [figure("Option price", "Bid and ask are the best offers, and Last is the latest trade", kind=PRICE, missing="Without a bid and an ask, the last trade stands in.", **base, **late(r)), figure("Implied volatility", implied, inputs, ["From the options closest to today's price."], **model),
            figure("Expected move", "Stock price × implied volatility × √(days left ÷ 365)", [*inputs[:2], ("Implied volatility", r["volatility"], "percent", ESTIMATE, "From option prices", at)], ["The stock ends inside about 2 times out of 3, if option prices are right."], **model),
            *[figure(n, "", kind=PRICE, **base) for n in ("Volume", "Open interest", "Bid", "Ask", "Last")]]


def strategy(r):
    at = r["at"][:16].replace("T", " ") + " UTC"
    size = r["contracts"] * r["size"]
    legs = [(f"{'Buy' if x['count'] > 0 else 'Sell'} {abs(x['count'])} {x['kind']}{'' if x['strike'] is None else ' ' + format(x['strike'], 'g')}", x["price"], "USD", CHOICE if x["typed"] else PRICE, "Your price" if x["typed"] else YAHOO, at) for x in r["legs"]]
    base, model = {"source": f"Prices from {YAHOO}", "as_of": at}, {"source": "Binomial tree that counts early use", "as_of": at, "kind": ESTIMATE}
    inputs = [*legs, ("Shares", size, "number", CALCULATED, "Contracts × 100", None), ("Stock price", r["stock"], "USD", PRICE, YAHOO, at)]
    swing = ("Implied volatility", r["volatility"], "percent", ESTIMATE, "From option prices", at)
    return [figure("Maximum profit", "The most that all parts together can gain at expiration − what they cost", inputs, **base), figure("Maximum loss", "The most that all parts together can lose at expiration", inputs, **base), figure("Breaks even at", "The stock price at which the gain at expiration is zero", inputs, **base),
            figure("Chance of a profit", "The chance that the stock ends where the strategy gains, if it moves like the option prices say", [*inputs, swing, ("Days left", r["days"], "number", CALCULATED, "", None)], mark=ESTIMATED, why="An estimate from option prices. It isn't a forecast.", **model),
            figure("Money it ties up", "What it costs, or the most it can lose", inputs, **base), *[figure(n, how, [*inputs, swing], **model) for n, how in (("Delta", "Change in value if the stock rises $1"), ("Gamma", "Change in delta if the stock rises $1"), ("Theta", "Change in value for each day that passes"), ("Vega", "Change in value if implied volatility rises 1 point"), ("Rho", "Change in value if interest rates rise 1 point"))],
            figure("Price a share", "The middle of bid and ask, or your own", kind=PRICE, **base, **late(r)), figure("Total", "Price × shares", **base), figure("At expiration", "What each part is worth at that stock price − what it cost", inputs, **base), figure("Change", "Stock price ÷ today's − 1"),
            figure("In", "Estimated value on that day − what it cost", [*inputs, swing], **model)]


def surface(r):
    at = r["at"][:16].replace("T", " ") + " UTC"
    model = {"source": f"Option prices from {YAHOO}", "as_of": at, "kind": ESTIMATE, "missing": "A date with fewer than 5 usable strikes is left out."}
    implied = "The yearly volatility at which a binomial tree, which counts that options can be used on any day, gives their prices"
    return [figure("Implied volatility", implied, [("Stock price", r["stock"], "USD", PRICE, YAHOO, at)], **model), figure("Real volatility", "Standard deviation of the stock's daily changes × √252", source=CLOSES), figure("Term structure", "Implied volatility of the longest date compared with 30 days", **model), figure("Skew", "Calls with delta 0.25 − puts with delta 0.25, in points of volatility", **model),
            *[figure(n, implied, **model) for n in ("At today's price", "Puts, delta 0.25", "Calls, delta 0.25")], figure("Calls minus puts", "Calls with delta 0.25 − puts with delta 0.25", **model), figure("Expected move", "Implied volatility × √(days ÷ 365)", **model), figure("Volatility, past month", "Standard deviation of daily changes × √252", source=CLOSES)]
