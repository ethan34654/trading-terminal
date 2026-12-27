"""Your account: what it is worth, what it made, and what taxes and dividends could come."""
from backend.trails import APP, CALCULATED, CHOICE, DELAYED, ESTIMATED, ESTIMATE, MISSING, PRICE, PUBLISHED, YAHOO, YOURS, detail, figure, short_term

AVERAGE = "What you paid for the shares you still have, divided by them. Selling doesn't change it, and splits do."
CLOSES = f"{YAHOO}, adjusted for splits and dividends"
NO_PRICE = "A stock without any price stops the whole account with a message, so a wrong total never shows."


def portfolio(p):
    own, held = p["currency"], p["holdings"]
    other = p.get("other_cash") or {}
    others = p["others"]
    added = sum(c["amount"] for c in p["cash_changes"])
    paid = sum(d["amount"] for d in p["dividends"])
    stocks = sum(h["value"] for h in held)
    old = [h["symbol"] for h in held if h["old_price"]]
    newest = max((h["price_date"] for h in held), default=None)
    stale = {"mark": DELAYED, "why": f"The newest price of {', '.join(old)} is over a week old."} if old else {}
    bonds, money = p.get("bond_value", 0), p.get("currency_value", 0)
    interest = sum(x["amount"] for x in p.get("interest", ()))
    listed = max((b["price_date"] for b in p.get("bonds", ())), default=None)
    positions = [row for row in (("Short positions and options", others - bonds - money, "money", CALCULATED, "What closing them now would bring in", newest),
                                 ("Bonds", bonds, "money", ESTIMATE, "Face value × (price + interest since the last coupon), prices from iShares", listed),
                                 ("Other currencies", money, "money", CALCULATED, f"Amounts × exchange rates from {YAHOO}", None)) if abs(row[1]) >= 0.005]
    extra = [("Short sales and options", sum(other.get(k, 0) for k in ("shorts", "options", "owed"))), ("Bonds sold or paid back, minus bought", other.get("bonds", 0)), ("Interest from bonds", interest), ("Other currencies sold, minus bought", other.get("currencies", 0))]
    whole = p["total"] or 1

    def rows(describe):
        return {h["symbol"]: describe(h) for h in held}

    def in_own(h):
        """The exchange rate, for a stock in another currency."""
        return [(f"1 {h['currency']} in {own}", h["rate"], "number", PRICE, YAHOO, h["price_date"])] if h["currency"] != own else []

    def price_row(h):
        return detail([(f"Closing or latest price, {h['currency']}", h["local_price"], h["currency"], PRICE, YAHOO, h["price_date"]), *in_own(h)], as_of=h["price_date"],
                      mark=DELAYED if h["old_price"] else None, why="This price is over a week old. The stock may have stopped trading." if h["old_price"] else "")

    def profit_row(h):
        rate = [("Of that, from the exchange rate", h["rate_pnl"], "money", CALCULATED, "What you paid, at today's rate instead of the rates back then", h["price_date"])] if h["currency"] != own else []
        return detail([("Shares", h["qty"], "number", CALCULATED, YOURS, None), ("Price", h["price"], "money", PRICE, YAHOO, h["price_date"]), ("Avg cost", h["avg"], "money", CALCULATED, YOURS, None), *rate])

    by_currency = {}
    for h in held:
        by_currency.setdefault(h["currency"], {"value": 0, "gain": 0, "rate": h["rate"], "day": h["price_date"]})
        by_currency[h["currency"]]["value"] += h["value"]
        by_currency[h["currency"]]["gain"] += h["rate_pnl"]
    mine = by_currency.setdefault(own, {"value": 0, "gain": 0, "rate": 1, "day": newest})
    mine["value"] += p["cash"] + others

    today = p["today"]
    return [
        figure("Account value", "Cash + stocks" + "".join(f" + {row[0][0].lower()}{row[0][1:]}" for row in positions), [
            ("Cash", p["cash"], "money", CALCULATED, "Your trades, dividends and cash changes", None),
            ("Stocks", stocks, "money", CALCULATED, f"Shares × latest price of {len(held)} stock{'s' * (len(held) != 1)}", newest), *positions], as_of=newest, missing=NO_PRICE, **stale),
        figure("Total return", "Account value − starting cash − cash you added or removed", [
            ("Account value", p["total"], "money", CALCULATED, "Cash and your stocks at the latest prices", newest),
            ("Starting cash", p["start"], "money", CHOICE, "This portfolio", None), ("Cash added or removed", added, "money", CHOICE, "Cash and dividends", None)],
            ["Counts dividends. Trading costs and taxes are left out."], as_of=newest, **stale),
        figure("Cash", "Starting cash + cash added or removed − bought + sold + dividends", [
            ("Starting cash", p["start"], "money", CHOICE, "This portfolio", None), ("Cash added or removed", added, "money", CHOICE, "Cash and dividends", None),
            ("Bought", p["bought"], "money", CALCULATED, YOURS, None), ("Sold", p["sold"], "money", CALCULATED, YOURS, None),
            ("Dividends", paid, "money", CALCULATED, "Shares on the ex-dividend date × dividend a share", None),
            *((name, amount, "money", CALCULATED, YOURS, None) for name, amount in extra if amount)]),
        figure("Interest from bonds", "Sum of face value × coupon a payment", [("Payments", len(p.get("interest", ())), "number", CALCULATED, "Each bond's coupon days", None)]),
        figure("Free cash", "Cash − what backs your short positions and sold options", [("Cash", p["cash"], "money", CALCULATED, YOURS, None),
            ("Backs your positions", p["cash"] - p["free"], "money", CALCULATED, "Short positions and options", newest)]),
        figure("Realized profit", "For each sale: shares sold × (selling price − average cost)", source=YOURS, notes=[AVERAGE]),
        figure("Dividends", "Sum of shares on each ex-dividend date × dividend a share", [("Payments", len(p["dividends"]), "number", PUBLISHED, YAHOO, max((d["date"] for d in p["dividends"]), default=None))],
               missing="A dividend that Yahoo doesn't list isn't paid into your cash."),
        figure("Today's change", "Account value now − at the close of the trading day before, without cash you added or removed",
               [(name_of(s), s["amount"], "money", CALCULATED, "Its part of the change", today["date"]) for s in today["stocks"][:12]] if today else [], as_of=today and today["date"]),
        figure("Profit or loss so far", "Value now − what you paid for each option, and what you got for each short sale − buying it back now", source=f"{YOURS}, prices from {YAHOO}", notes=["An option without a price is estimated with a binomial tree and marked."]),
        figure("Closing it all", "What closing your short positions and options would bring in or cost at the latest prices", source=YAHOO), figure("Cash that backs it", "Cash set aside for buying back short shares and for sold options", source=YOURS),
        figure("Net", "Added − withdrawn + dividends", source=YOURS), figure("Added", "Cash you added", source=YOURS), figure("Withdrawn", "Cash you took out", source=YOURS),
        figure("Shares", "Bought − sold, with splits, mergers and spin-offs", source=YOURS), figure("Avg cost", AVERAGE, source=YOURS, rows=rows(lambda h: detail([("Shares", h["qty"], "number", CALCULATED, YOURS, None),
            ("Paid for them", h["qty"] * h["avg"], "money", CALCULATED, YOURS, None)]))),
        figure("Price", "The latest price" + (f", in {own} at the exchange rate of the same day" if len(by_currency) > 1 else ""), kind=PRICE, source=YAHOO, missing=NO_PRICE, rows=rows(price_row)),
        figure("Value", "Shares × latest price", missing=NO_PRICE, rows=rows(lambda h: detail([("Shares", h["qty"], "number", CALCULATED, YOURS, None), ("Price", h["price"], "money", PRICE, YAHOO, h["price_date"])]))),
        figure("Unrealized", "Shares × (latest price − average cost)", missing=NO_PRICE, rows=rows(profit_row)),
        figure("Worth", "Stocks in this currency, and for the portfolio's own also the cash", rows={c: detail([("Worth", x["value"], "money", CALCULATED, "Shares × latest price", x["day"])]) for c, x in by_currency.items()}),
        figure("Part of your account", "Worth ÷ account value", rows={c: detail([("Worth", x["value"], "money", CALCULATED, "Shares × latest price", x["day"]), ("Account value", whole, "money", CALCULATED, APP, newest)]) for c, x in by_currency.items()}),
        figure("One unit is", "Exchange rate", kind=PRICE, source=YAHOO, rows={c: detail(as_of=x["day"]) for c, x in by_currency.items()}, missing="It uses the last known rate."),
        figure("Gain from the exchange rate", "What you paid, at today's rate − what you paid, at the rates back then", rows={c: detail([("One unit now", x["rate"], "number", PRICE, YAHOO, x["day"])]) for c, x in by_currency.items()}),
    ]


def name_of(s):
    return s.get("name") or s["symbol"]


def performance(r):
    if not r["points"]:
        return []
    first, last = r["points"][0], r["points"][-1]
    part = r.get("range", "all") != "all"
    since = f"Since {first['time']}, {'where the picked range starts' if part else 'the close before your first trade'}"
    put_in = ("Worth at the start, and cash changes" if part else "Put in", r["put_in"], "money", CALCULATED if part else CHOICE, YOURS if part else "Starting cash and cash changes", None)
    index = "^SP500TR, the S&P 500 with dividends reinvested, from " + YAHOO
    moves = "Your best and worst day compare the account with the day before, without cash you added or removed."
    return [
        figure("Your account", "Cash + shares held each day × that day's closing price", [put_in,
            ("Account value", last["account"], "money", CALCULATED, f"Your trades and {YAHOO}", last["time"])], [since + "."], as_of=last["time"],
            missing="On a day without a price for a stock, its last price before that counts.", **gone(r["missing"])),
        figure("Same money in the S&P 500", "Your money put into the index on the day you put it in", [put_in,
            ("Worth in the index", last["sp500"], "money", CALCULATED, index, last["time"])], [since + ".", "No fees or taxes are taken off."], as_of=last["time"]),
        figure("Difference", "Your account − same money in the S&P 500", [("Your account", last["account"], "money", CALCULATED, YOURS, last["time"]),
            ("Same money in the S&P 500", last["sp500"], "money", CALCULATED, index, last["time"])], as_of=last["time"]),
        figure("Your best day", "Value at the end of the day, before cash you removed ÷ value the day before, with cash you added − 1", notes=[moves], as_of=last["time"]),
        figure("Your worst day", "Value at the end of the day, before cash you removed ÷ value the day before, with cash you added − 1", notes=[moves], as_of=last["time"]),
    ]


def over_time(r):
    if not r["points"]:
        return []
    last, daily = r["points"][-1], r["size"] == "1d"
    end = last["time"] if daily else None
    prices = f"{YAHOO}, {'closing prices' if daily else 'hourly prices' if r['size'] == '1h' else '1-minute prices'}"
    worth = ("Worth now", last["value"], "money", CALCULATED, f"Your trades and {prices}", end)
    start = ("Worth at the start", r["base"], "money", CALCULATED, "The close before this range, or your money before your first trade", None)
    marks = gone(r["missing"])
    return [
        figure("Worth now", "Cash + shares held × latest price", source=prices, as_of=end, **marks),
        figure("Gain or loss", "Worth now − worth at the start − cash you added + cash you withdrew", [worth, start],
               ["The percentage links the change of every point, so cash you added or withdrew doesn't count in it either."], as_of=end, **marks),
        figure("Past minute", "Worth now − worth then − cash you added + cash you withdrew, while the market is open", source=prices, **marks,
               also=["Past hour", "Past day", "Past 7 days", "Past month", "Past year", "Since your first trade"], notes=["The past day starts at the close before."]),
        figure("At the start", "The close before this range, or your money before your first trade", source=prices),
        figure("Biggest drop", "The largest fall from a high to a later low, without cash you added or withdrew", source=prices, as_of=end),
        figure("Highest", "The highest point of the graph", source=prices, as_of=end), figure("Lowest", "The lowest point of the graph", source=prices, as_of=end),
    ]


def gone(symbols):
    return {"mark": MISSING, "why": f"Yahoo has no prices for {', '.join(symbols)}."} if symbols else {}


def attribution(r):
    most = r.get("most_put_in")

    def rows(make):
        return {s["symbol"]: detail(make(s)) for s in r["stocks"]}

    def parts(s):
        return [("Sold for", s["sold"], "money", CALCULATED, YOURS, None), ("Worth now", s["value"], "money", CALCULATED, f"Shares × latest price from {YAHOO}", None),
                ("Dividends", s["dividends"], "money", CALCULATED, f"Your shares × dividends from {YAHOO}", None), ("Paid", s["bought"], "money", CALCULATED, YOURS, None)]

    return [
        figure("Profit", "Sold for + worth now + dividends − paid", rows=rows(parts)),
        figure("From price", "Sold for + worth now − paid", rows=rows(lambda s: [x for x in parts(s) if x[0] != "Dividends"])),
        figure("From dividends", "Shares on each ex-dividend date × dividend a share", source=YAHOO),
        figure("Added to your return", "Profit ÷ the most you have had put in at one time", rows=rows(lambda s: [("Profit", s["profit"], "money", CALCULATED, YOURS, None), ("Most put in", most, "money", CALCULATED, "Your cash changes", None)])),
        figure("On what you paid", "Profit ÷ everything you paid for it", rows=rows(lambda s: [("Profit", s["profit"], "money", CALCULATED, YOURS, None), ("Paid", s["bought"], "money", CALCULATED, YOURS, None)])),
    ]


def benchmarks(r):
    if not r.get("rows"):
        return []
    end, start = r["times"][-1], r["times"][0]
    safe = ("Safe rate", r["risk_free"], "percent", *short_term(r))
    days = ("Daily returns", r["days"], "number", CALCULATED, f"{start} to {end}", end)
    short = f"It needs at least {r['min_days']} days."
    lines = "Your own line is the account without cash you added or removed. The funds' lines are " + CLOSES + "."
    yours = r["rows"]["account"]["return"]
    names = {("Your account" if name == "account" else name): row for name, row in r["rows"].items()}
    return [
        figure("Return", "Value at the end ÷ value at the start − 1", [days], [lines], as_of=end),
        figure("Same money there", "Your money put into it on the days you put it in", source=CLOSES, as_of=end),
        figure("Earned", "Same money there − the money you put in", as_of=end, rows={n: detail([("Worth", x["worth"], "money", CALCULATED, CLOSES, end), ("Put in", r["put_in"], "money", CHOICE, "Starting cash and cash changes", None)]) for n, x in names.items()}),
        figure("You against it", "Your return − its return, in points. The amount is what you earned − what it would have earned", as_of=end,
               rows={n: detail([("Your return", yours, "percent", CALCULATED, YOURS, end), ("Its return", x["return"], "percent", CALCULATED, CLOSES, end),
                                ("You earned", r["rows"]["account"]["earned"], "money", CALCULATED, YOURS, end), ("It would have earned", x["earned"], "money", CALCULATED, CLOSES, end)]) for n, x in names.items()}),
        figure("Biggest drop", "The largest fall from a high to a later low", [days], as_of=end),
        figure("Volatility", "Standard deviation of daily returns × √252", [days], missing=short, as_of=end),
        figure("Sharpe", "(Average daily return × 252 − safe rate) ÷ volatility", [safe, days], missing=short, as_of=end),
        figure("Sortino", "(Average daily return × 252 − safe rate) ÷ volatility of only the days below the safe rate", [safe, days], missing=short, as_of=end),
        figure("Beta", "Covariance with SPY's daily returns ÷ variance of SPY's daily returns", [days], missing=short, as_of=end),
    ]


def outperformance(r):
    if not r.get("days"):
        return []
    end, name = r["to"], r["name"]
    lists = f"{name}'s holdings of {r['list_day']}" if r.get("list_day") else f"{name}'s holdings"
    both = [("Your account", r["yours"], "percent", CALCULATED, f"Your trades and {YAHOO}", end), (name, r["index"], "percent", CALCULATED, f"{r['benchmark']}, {CLOSES}", end)]
    index_note = f"The index's sectors are rebuilt from {lists}, so they are close but not exact."
    each_day = "The effects of the days are linked, so that they add up to the whole difference (Cariño's method)."
    # The groups of effects under "Difference", with the names the section uses
    return [
        figure("Your account", "Growth of your account over the period, without cash you added or removed", both[:1], as_of=end),
        figure(name, f"Growth of {r['benchmark']} over the period, with dividends", both[1:], as_of=end),
        figure("Difference", f"Your account − {name}", both, as_of=end, notes=[each_day], **gone(r["missing"])),
        figure("Part of your account", "Average part over the days", source=YOURS, as_of=end),
        figure("Part of the index", "Average part over the days", source=lists, kind=ESTIMATE, notes=[index_note]),
        figure("Your return in it", "Growth of your stocks in the sector", source=CLOSES, as_of=end),
        figure("The index's", "Growth of the index's companies in the sector", source=CLOSES, kind=ESTIMATE, as_of=end, notes=[index_note]),
        figure("Added to your return", "Part of your account × return, day by day", as_of=end),
        figure("Added to the index's", "Part of the index × return of the currency, day by day", as_of=end),
        figure("From its size", "(Your part − the index's part) × (the sector's return in the index − the index's return)", as_of=end, notes=["Brinson and Fachler's method.", each_day]),
        figure("From your picks", "Your part × (your return in the sector − the index's return in it)", as_of=end, notes=[each_day]),
        figure("Effect", "Part of your account × (its return − what it is compared with), day by day", as_of=end, notes=[each_day]),
        figure("Its return", "Growth while you held it, with dividends", source=CLOSES, as_of=end),
        figure("Which returned", "Growth of what it is compared with, on the same days", source=CLOSES, as_of=end),
    ]


def upcoming(r):
    shares = {s["symbol"]: s for s in r["dividends"]["stocks"]}
    d, checked = r["dividends"], r["today"]
    guess = {"kind": ESTIMATE, "mark": ESTIMATED, "why": "Nobody knows these dividends yet. Companies can raise, cut or stop them."}
    basis = {"latest": "The latest payment, repeated", "same": "The same payments as a year ago"}
    failed = {"missing": "A stock without dividend data is left out and named below the table."}
    reports = {e["symbol"]: detail(mark=None if e["confirmed"] else ESTIMATED, why="" if e["confirmed"] else "Yahoo gives this date without the company having confirmed it.") for e in r["earnings"]["reports"]}
    due = d.get("next") if isinstance(d.get("next"), dict) else None
    return [
        figure("Next one", "The nearest day by which you must own the stock", kind=PUBLISHED if due and due.get("listed") else ESTIMATE, source=f"{YAHOO}'s calendar and past dividends", as_of=checked), figure("Shares", "Shares you own now", source=YOURS), figure("How it's worked out", ""),
        figure("Report date", "The next earnings report", kind=PUBLISHED, source=f"{YAHOO}'s calendar", as_of=checked, rows=reports, missing="A stock without a date is named below the table."),
        figure("Expected profit per share", "Average of the analysts' estimates", kind=PUBLISHED, source=f"Analysts, collected by {YAHOO}", as_of=checked),
        figure("Could pay over the next 12 months", "Sum over your stocks of shares × expected dividends a share", [(s, x["income"], "money", ESTIMATE, f"{x['qty']} shares, {len(x['payments'])} payments", None) for s, x in shares.items()],
               as_of=checked, **guess, **failed),
        figure("Compared with their value today", "Could pay over the next 12 months ÷ value of your stocks", [("Could pay over the next 12 months", d.get("income"), "money", ESTIMATE, APP, checked),
            ("Value of your stocks", d.get("value"), "money", CALCULATED, f"Shares × latest price from {YAHOO}", checked)], as_of=checked, kind=ESTIMATE),
        figure("Next 12 months", "Shares × expected dividends a share", as_of=checked, **guess, rows={s: detail([("Shares", x["qty"], "number", CALCULATED, YOURS, None), ("Payments expected", len(x["payments"]), "number", ESTIMATE, basis.get(x["basis"], "Its past payments"), x["last"]),
            ("Dividends a share together", sum(p["amount"] for p in x["payments"]), x["currency"], ESTIMATE, f"Past payments from {YAHOO}", x["last"])]) for s, x in shares.items()}),
        figure("Of its value", "Next 12 months ÷ value today", kind=ESTIMATE, rows={s: detail([("Next 12 months", x["income"], "money", ESTIMATE, APP, None), ("Value today", x["value"], "money", CALCULATED, YAHOO, checked)]) for s, x in shares.items()}),
        figure("Own it before", "The ex-dividend date: listed by Yahoo, or worked out from past dates", source=YAHOO, as_of=checked),
        figure("Per share", "The company's announced dividend, or its latest one", source=YAHOO, kind=ESTIMATE, as_of=checked),
        figure("Could pay", "Dividend a share × shares, in the portfolio's currency", kind=ESTIMATE, as_of=checked),
    ]


def tax(r):
    now = next((y for y in r["years"] if y["year"] == r["this_year"]), None)
    if not now:
        return []
    cur, rules = r["currency"], f"The tax rules of the country you chose, {r['rates_label']}"
    guess = {"kind": ESTIMATE, "mark": ESTIMATED, "why": "A simplified estimate. Deductions, credits and other income can change it."}
    rate = [f"Amounts in {r['own']} are converted at each day's exchange rate from {YAHOO}."] if cur != r["own"] else []

    def line(name, key, source):
        return name, now[key], cur, CALCULATED, source, None

    return [
        figure("Estimated tax", " + ".join(["Tax on gains", "tax on dividends", *(["tax on interest and other income"] if r["others"] else [])]), [line("Tax on gains", "gains_tax", rules), line("Tax on dividends", "dividend_tax", rules), *([line("Tax on interest and other income", "income_tax", rules)] if r["others"] else [])], rate, **guess),
        figure("Net capital gain", "For each sale: sold for − cost, added up", [line("Gains", "gains", YOURS), line("Losses", "losses", YOURS)], rate, also=["Net capital loss"]),
        figure("Dividends", "Dividends paid in the tax year", [line("Dividends", "dividends", f"Your shares × dividends from {YAHOO}")], rate),
        figure("Tax on gains", "Taxable gains × the rates for your income", [line("Taxable gains", "taxable", YOURS)], [rules + "."], **guess),
        figure("Tax on dividends", "Dividends × the rates for your income", [line("Dividends", "dividends", YOURS)], [rules + "."], **guess),
        figure("Total tax", "Tax on gains + tax on dividends" + " + tax on interest and other income" * r["others"], **guess),
        *([figure("Interest", "Coupons + built-up interest from buyers − built-up interest you paid to sellers", [line("Interest", "interest", f"Your bond trades and the bonds' terms")], rate),
           figure("Taxed like income", "Gains − losses on bonds and other currencies that your country adds to your income", [line("Gains less losses", "as_income", YOURS)], rate, also=["Like income"]),
           figure("Tax on interest and other income", "(Interest + what is taxed like income) × the rates for your income", [line("Interest", "interest", YOURS), line("Taxed like income", "as_income", YOURS)], [rules + "."], **guess, also=["Tax on both"])] if r["others"] else []),
        figure("Taxable gains", "Gains − losses, after the parts that your country leaves untaxed", [line("Gains", "gains", YOURS), line("Losses", "losses", YOURS)]),
        figure("Gains", "Sales above their cost, added up", source=YOURS), figure("Losses", "Sales below their cost, added up", source=YOURS),
        figure("Losses to use in later years", "Losses that this year's gains didn't use up", source=rules),
        figure("Sold for", "Shares × selling price", source=YOURS), figure("Cost", "What the shares sold had cost, in the way your country counts it", source=YOURS), figure("Gain or loss", "Sold for − cost", source=YOURS),
    ]


def transactions(r):
    return [
        figure("Price", "What you typed or the market price at that moment. For a dividend, the amount a share", source=f"{YOURS}, and dividends from {YAHOO}"), figure("Price since then", "Latest price ÷ price of the trade − 1, with splits taken into account", source=YAHOO),
        figure("Cash after", "Cash before + or − this amount", [("Starting cash", r["start"], "money", CHOICE, "This portfolio", None), ("Cash at the end", r["cash"], "money", CALCULATED, "After every entry", None)],
               ["Added up from every entry, this " + ("matches" if r["matches"] else "doesn't match") + " the cash of your account."], **({} if r["matches"] else {"mark": MISSING, "why": "The entries don't add up to your cash."})),
        figure("Cash", "Shares × price, or the cash you moved", source=YOURS),
    ]
