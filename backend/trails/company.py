"""One company or fund: its value by a DCF and other methods, its ratios, debt, dividends, earnings and owners."""
from backend.trails import ASSUMPTION, CALCULATED, CHOICE, DELAYED, ESTIMATE, ESTIMATED, MISSING, PRICE, PUBLISHED, YAHOO, detail, figure

MM = 1e6                 # the DCF counts in millions
GUESS = {"kind": ESTIMATE, "mark": ESTIMATED}
CLOSES = f"{YAHOO}, adjusted for splits and dividends"
REPORTS = f"Annual report, through {YAHOO}"
SHEET = f"Newest balance sheet, through {YAHOO}"
TREASURY = f"10-year US Treasury yield, {YAHOO}"
STAND_IN = "Stand-in, because today's yield wasn't available"
PREMIUM_WHY = "The extra return a year that stocks are expected to give over government bonds. Fixed in the app"
CAPM = "Risk-free rate + beta × equity risk premium (CAPM)"


def day_of(answer):
    return (answer.get("downloaded") or "")[:10] or None


# ------------------------------------------------------------------ value
def capm(risk_free, day, beta, premium):
    return [("Risk-free rate", risk_free, "percent", PRICE, TREASURY if day else STAND_IN, day), ("Beta", beta, "number", PUBLISHED, f"5 years of monthly returns against the S&P 500, {YAHOO}", None),
            ("Equity risk premium", premium, "percent", ASSUMPTION, PREMIUM_WHY, None)]


def dcf(r):
    a, b, year, sheet, day = r["assumptions"], r["basis"], r["fiscal_year_end"], r["sheet_day"], r["yield_date"]
    rate = r["inputs"]["discount"]
    equity, debt = b["shares"] * r["price"] * MM, b["debt"] * MM
    cases = {c["case"].capitalize(): c for c in r["cases"]}
    price = ("Price", r["price"], "USD", PRICE, YAHOO, None)
    discount = ("Discount rate (WACC)", rate, "percent", CHOICE if b["typed"] else CALCULATED, "The box above" if b["typed"] else "The average cost of its shares and debt", day)
    weights = [("Market value of its shares", equity, "USD", CALCULATED, "Price × shares today", None), ("Cost of equity", a["equity_cost"], "percent", CALCULATED, CAPM, day),
               ("Debt", debt, "USD", PUBLISHED, SHEET, sheet), ("Cost of debt", a["debt_cost"], "percent", CALCULATED, "Interest paid ÷ debt", year), ("Tax rate", a["tax"], "percent", CALCULATED, REPORTS, year)]
    wacc_notes = []
    if b["typed"]:
        wacc_notes.append(f"You typed this rate. The app's own would be {max(b['wacc'], b['lowest']):.2%}.")
    elif b["wacc"] < b["lowest"]:
        wacc_notes.append(f"The formula gives {b['wacc']:.2%}. The app never goes below {b['lowest']:.0%}, because the value grows without limit as the rate nears the growth after year 5.")

    def flow_of(x):
        after = "" if x["part"] == 1 else f"× the {x['part']:.0%} of the year after the balance sheet "
        return (f"Free cash flow {x['year']}, in today's money", x["fcf"] * x["part"] * MM / (1 + rate) ** x["wait"], "USD", ESTIMATE, f"{x['fcf'] * MM:,.0f} {after}÷ (1 + rate)^{x['wait']:.2f} years", None)

    def bridge(c):
        """From yearly cash flows to the value of one share, so that the numbers can be added up by hand."""
        if c["value"] is None:
            return detail([discount, ("Growth after year 5", c["terminal"], "percent", ASSUMPTION, "2.5%, or the number you typed, and 0.5 points less or more", None)], mark=MISSING, why="The discount rate must be above the growth after year 5, so there is no value.")
        flows = [flow_of(x) for x in c["rows"]]
        whole = (c["value"] * b["shares"] + b["debt"] + b["others"] - b["cash"]) * MM
        return detail([*flows, ("All years after year 5, in today's money", whole - sum(f[1] for f in flows), "USD", ESTIMATE, f"Next free cash flow ÷ (rate − growth after year 5) ÷ (1 + rate)^{c['rows'][-1]['wait']:.2f} years", None),
                       ("Cash", b["cash"] * MM, "USD", PUBLISHED, SHEET, sheet), ("Debt", debt, "USD", PUBLISHED, SHEET, sheet), ("Part of other owners", b["others"] * MM, "USD", PUBLISHED, f"Minority interest and preferred shares. {SHEET}", sheet), ("Shares", b["shares"] * MM, "number", CALCULATED, "Market value ÷ price", None),
                       discount, ("Growth after year 5", c["terminal"], "percent", ASSUMPTION, "2.5%, or the number you typed, and 0.5 points less or more", None)])

    formula = "(Free cash flows of 5 years + all years after them, in today's money, + cash − debt − part of other owners) ÷ shares"
    why = "It depends on guesses about the next years. Small changes in them move it a lot."
    gone = "A number that Yahoo lacks is replaced by a stand-in, and the page says which. Without enough years of sales, there is no value."
    start = {"Base": "Starts from how the company did in the past 3 years.", "Bear": "Growth, profit margin and later growth are a little lower than in the base case.",
             "Bull": "Growth, profit margin and later growth are a little higher than in the base case."}
    flow = "Sales × (operating margin × (1 − tax rate) + depreciation − investment) − 2% of the rise in sales"
    sales = ("Sales in the last year", b["revenue"] * MM, "USD", PUBLISHED, REPORTS, year)
    rows = lambda make: {n: detail(make(c)) for n, c in cases.items()}
    path = lambda c: [(f"Sales growth {x['year']}", x["growth"], "percent", ESTIMATE, "", None) for x in c["rows"]]
    return [
        *[{**figure(f"{n} case", formula, notes=[start[n]], missing=gone, as_of=year, source=f"{YAHOO} and your assumptions", **GUESS, why=why), **bridge(c)} for n, c in cases.items()],
        figure("Discount rate (WACC)", "(Market value of its shares × cost of equity + debt × cost of debt × (1 − tax rate)) ÷ (market value of its shares + debt)", weights, wacc_notes, kind=CHOICE if b["typed"] else CALCULATED, as_of=day,
               missing=f"Without a beta it uses 1, without interest paid 5% for debt, and without a Treasury yield {b['stand_in']:.2%}.", also=["Discount rate"]),
        figure("Cost of equity", CAPM, capm(a["risk_free"], day, a["beta"], b["premium"]), as_of=day, missing="Without a beta it uses 1."),
        figure("Cost of debt", "Interest paid ÷ debt at the end of that year, kept between 3% and 8%", as_of=year, source=REPORTS, missing="It uses 5%."),
        figure("Tax rate", "1 − profit after tax ÷ profit before tax, kept between 12% and 28%", as_of=year, source=REPORTS, missing="It uses 21%."),
        figure("Market value of its shares", "Price × shares today", [price, ("Shares", b["shares"] * MM, "number", CALCULATED, f"Market value ÷ price, {YAHOO}", None)]),
        figure("Value per share", formula, [discount, price], ["The base case with the discount rate of this row and the later growth of this column."], source=f"{YAHOO} and your assumptions", as_of=year, kind=ESTIMATE, missing="n/a where the discount rate isn't above the growth."),
        figure("Revenue growth, year 1", "Average yearly growth over the past 3 years, kept between 3% and 20%, or the number you typed", [sales], kind=ESTIMATE, as_of=year, rows=rows(path)),
        figure("Revenue growth, year 5", "Moves in equal steps from the first year's growth to 5% or less", kind=ESTIMATE, rows=rows(path)),
        figure("Operating margin, year 5", "Operating income ÷ sales of the last year. It falls a little each year in the bear case, and rises in the bull case", source=REPORTS, as_of=year, kind=ESTIMATE),
        figure("Growth after year 5", "2.5% unless you type another number, with 0.5 points less in the bear case and more in the bull case", kind=ASSUMPTION),
        figure("Free cash flow, year 5", flow, kind=ESTIMATE, rows=rows(lambda c: [("Sales in year 5", c["rows"][-1]["revenue"] * MM, "USD", ESTIMATE, "", None), ("Operating margin, year 5", c["rows"][-1]["margin"], "percent", ESTIMATE, "", None),
            ("Tax rate", a["tax"], "percent", CALCULATED, REPORTS, year), ("Depreciation, part of sales", a["da"], "percent", CALCULATED, REPORTS, year), ("Investment, part of sales", a["da"] * b["capex_ratio"], "percent", ESTIMATE, f"Moves there from {a['capex']:.1%} in the past", None)])),
        figure("Share of value from after year 5", "All years after year 5, in today's money ÷ value of the whole company", kind=ESTIMATE),
    ]


METHODS = {"dcf": ("DCF", "Free cash flows of the next 5 years and all later ones, in today's money, + cash − debt − part of other owners, ÷ shares. Click a case in the DCF section for every number."),
           "dividends": ("Dividend discount", "Dividends of the next 5 years and all later ones, in today's money. The first year has the current dividend, and it grows from the second on"),
           "residual": ("Residual income", "Book value per share + each year's profit above what shareholders ask for, in today's money"),
           "comparable": ("Comparable companies", "The price if it had the middle multiple of similar companies"),
           "reverse": ("Reverse DCF", "The sales growth at which the DCF gives today's price")}
NAMES = {"growth": "Growth in the first 5 years", "terminal": "Growth after year 5", "discount": "Discount rate", "roe": "Return on equity", "book_growth": "Growth of book value", "years": "Years with extra profit",
         "margin": "Operating margin", "premium": "Premium over the others", "peers": "Compared with"}
UNITS = {"years": "number", "peers": "text"}


def model_inputs(m):
    facts = m.get("facts") or {}
    known = [("Dividend a year", facts.get("dividend"), "USD", PUBLISHED, YAHOO, None), ("Book value per share", facts.get("book"), "USD", PUBLISHED, YAHOO, None), ("Profit per share", facts.get("eps"), "USD", PUBLISHED, YAHOO, None)]
    return [*[x for x in known if x[1] is not None], *[(NAMES[k], v, UNITS.get(k, "percent"), ESTIMATE, "Automatic, or your number", None) for k, v in (m.get("inputs") or {}).items() if k in NAMES]]


def valuation(r):
    price = ("Price", r["price"], "USD", PRICE, YAHOO, None)
    rows = {}
    for m in r["models"]:
        name, how = METHODS[m["model"]]
        found = {"mark": MISSING, "why": m["missing"]} if m.get("missing") else {}
        rows[name] = detail([*model_inputs(m), price], formula=how, notes=(m.get("warnings") or ())[:3], **found)
    return [
        figure("Value per share", "Worked out again with the numbers of this row and column", kind=ESTIMATE, source=f"{YAHOO} and assumptions", rows=rows, missing="A method that doesn't suit the company shows why instead of a number."),
        figure("Against the price", "Value per share ÷ price − 1", [price], kind=ESTIMATE),
        figure("Discount rate", CAPM + ", at least 6%, or the number you typed", missing="Without a beta it uses 1."),
        figure("Return on equity", "Fades in equal steps to what shareholders ask for", kind=ESTIMATE), figure("Book value at the start", "Book value of the year before × (1 + its growth)", kind=ESTIMATE),
        figure("Profit above what shareholders ask for", "(Return on equity − discount rate) × book value at the start", kind=ESTIMATE),
        figure("Middle of the others", "The middle multiple of the companies below", source=YAHOO), figure("Market value", RATIOS["Market value"], source=YAHOO, kind=PRICE), *ratios("P/E", "Forward P/E", "EV/EBITDA", "Price to sales", "Price to book"),
        figure("Now", "Its multiple at the latest price", source=YAHOO), figure("Usually between", "The middle half of its own multiples over the past years, week by week", source=f"Prices from {YAHOO} and reported figures"),
    ]


RATIOS = {"P/E": "Price ÷ profit per share of the past 12 months", "Forward P/E": "Price ÷ profit per share that analysts expect for the next fiscal year", "Price to sales": "Market value ÷ sales of the past 12 months",
          "Price to book": "Price ÷ (assets − debts) per share", "EV/EBITDA": "(Market value + debt − cash) ÷ earnings before interest, tax and depreciation", "Free cash flow yield": "Free cash flow of the past 12 months ÷ market value",
          "Market value": "Price × shares", "Gross margin": "(Sales − cost of what it sold) ÷ sales", "Profit margin": "Profit ÷ sales", "Operating margin": "Operating income ÷ sales", "Return on equity": "Profit ÷ (assets − debts)",
          "Debt to equity": "Debt ÷ (assets − debts)", "Debt to EBITDA": "Debt ÷ earnings before interest, tax and depreciation", "Current ratio": "Cash and what it is due within a year ÷ bills it must pay within a year",
          "Dividend yield": "Dividends of the next 12 months at the current rate ÷ price", "Payout ratio": "Dividends ÷ profit", "Sales growth": "Latest quarter ÷ the same quarter a year earlier − 1", "Profit growth": "Latest quarter ÷ the same quarter a year earlier − 1"}
WITH_PRICE = {"P/E", "Forward P/E", "Price to sales", "Price to book", "EV/EBITDA", "Free cash flow yield", "Market value", "Dividend yield"}
FROM_REPORTS = f"{YAHOO}, from the company's reports"
EXPECTED = {"Forward P/E": "Uses profit that analysts expect, which nobody knows yet."}


def ratios(*names):
    return [figure(n, RATIOS[n], source=FROM_REPORTS, missing="A loss or a missing number leaves it empty.") for n in names]


def glance():
    """For the small tables of your own stocks next to empty search boxes."""
    return [*ratios("P/E", "Forward P/E", "Price to book", "Market value", "Gross margin", "Profit margin", "Sales growth", "Debt to equity", "Dividend yield"), figure("Part of profit paid out", RATIOS["Payout ratio"], source=FROM_REPORTS),
            figure("Past year", "Latest price ÷ price a year earlier − 1, without dividends", source=YAHOO), figure("Yearly fee", "The fund's expense ratio", kind=PUBLISHED, source=YAHOO), figure("Yield", "Dividends of the past 12 months ÷ price", source=YAHOO),
            figure("Sold short", "Shares short ÷ shares that trade", kind=PUBLISHED, source=YAHOO, notes=["Counted twice a month."]), figure("Days to buy back", "Shares short ÷ usual daily volume", kind=PUBLISHED, source=YAHOO),
            figure("Usual move in a day", "Standard deviation of the past year's daily changes", source=YAHOO), figure("Usual move in a month", "Standard deviation of the past year's daily changes × √21", source=YAHOO),
            figure("Volatility, past year", "Standard deviation of the past year's daily changes × √252", source=YAHOO), figure("Volatility, past month", "Standard deviation of the past 21 daily changes × √252", source=YAHOO),
            figure("Next report", "The next earnings report. “est.” means the company hasn't confirmed the day", kind=PUBLISHED, source=f"{YAHOO}'s calendar"), figure("Expected profit per share", "Average of the analysts' estimates", kind=ESTIMATE, source=f"Analysts, collected by {YAHOO}")]


# ------------------------------------------------------------------ the company itself
def stock(r):
    price = ("Price", r["price"], r["currency"], PRICE, YAHOO, None)
    facts = [f for g in r["groups"] for f in g["facts"]]
    worth = next((f["value"] for f in facts if f["name"] == "Market value"), None)

    def fact(f):
        name = f["name"]
        inputs = [price] if name in WITH_PRICE else []
        if name in ("Price to sales", "EV/EBITDA", "Free cash flow yield") and worth:
            inputs.append(("Market value", worth, r["currency"], CALCULATED, "Price × shares", None))
        found = {"mark": MISSING, "why": f["missing"]} if f["missing"] else {"mark": ESTIMATED, "why": EXPECTED[name], "kind": ESTIMATE} if name in EXPECTED else {}
        source = FROM_REPORTS if name in RATIOS and name != "Market value" else YAHOO
        return figure(name, RATIOS.get(name, ""), inputs, [f["period"] + "."] if f["period"] else [], source=source, missing="n/a with the reason. A number that can't be right, such as a P/E of a company with a loss, is left out.", **found)

    return [figure("Price", "The latest price", kind=PRICE, source=YAHOO, as_of=r["price_date"]), figure("Between its low and high of the past year", "(Price − low) ÷ (high − low)", [price], source=YAHOO), *map(fact, facts)]


def stock_risk(r):
    p, c = r["prices"], r["capital"]
    month = p.get("month") or {}
    last = month["points"][-1]["month"] if month.get("points") else None
    months = ("Monthly returns", len(month.get("points") or []), "number", PRICE, CLOSES, last)
    how = "Covariance of its monthly returns with the S&P 500's ÷ variance of the S&P 500's"
    beta = ("Equity beta", r["equity_beta"], "number", PUBLISHED if r["from_yahoo"] else CALCULATED, YAHOO, last)
    sheet = [("Debt", c.get("debt"), "USD", PUBLISHED, SHEET, c.get("debt_day")), ("Market value of its shares", c.get("equity"), "USD", CALCULATED, "Price × shares", None), ("Tax rate", c.get("tax"), "percent", CALCULATED, REPORTS, c.get("year_end"))]
    lender = c.get("debt_beta") or {}
    lacking = {"mark": MISSING, "why": c["missing"]} if c.get("missing") else {}
    return [
        figure("Equity beta", how, [months], ["Yahoo's own number, over the past 5 years."] if r["from_yahoo"] else [], source=YAHOO, as_of=last, missing=f"It needs {r['months_needed']} months of prices."),
        figure("Asset beta", "Equity beta ÷ (1 + (1 − tax rate) × debt ÷ market value of its shares)", [beta, *sheet], ["Hamada's formula."], as_of=c.get("year_end"), **lacking),
        figure("Debt beta", "Extra yield of large companies with a similar rating ÷ equity risk premium", [("Extra yield", lender.get("extra"), "percent", PUBLISHED, "By rating, fixed in the app", None), ("Rating by its interest coverage", lender.get("rating"), "text", ESTIMATE, REPORTS, c.get("year_end"))],
               **GUESS, why="Measuring it needs prices of the company's bonds, so this goes by its rating instead."),
        figure("Yearly price swings", "Standard deviation of daily returns over the past year × √252", source=CLOSES), figure("Biggest fall", "1 − low ÷ the high before it", source=CLOSES),
        figure("Yahoo's", how, [months], source=YAHOO, as_of=last), figure("Adjusted", "⅔ × equity beta + ⅓", [beta], ["Blume's adjustment. Betas tend to drift to 1."], kind=ESTIMATE),
        figure("Now", how, source=CLOSES, as_of=last), figure("Beta", how, source=CLOSES, as_of=last), figure("S&P 500", "SPY's return in that month, with dividends", source=CLOSES), figure(r["symbol"], "Its return in that month, with dividends", source=CLOSES),
        figure("Explained", "Correlation with the S&P 500²", [("Part explained", month.get("explained"), "percent", CALCULATED, CLOSES, last)]),
    ]


def statements(r):
    ends = r["years"]["ends"]
    rows = {x["name"]: detail(formula=x["about"] + ".", kind=CALCULATED) for part in ("years", "quarters") for x in (r[part] or {}).get("ratios") or []}
    return [figure("Reported figure", kind=PUBLISHED, source=r["source"], as_of=ends[0] if ends else None, rows=rows, notes=[f"The company reports in {r['currency']}. Downloaded {day_of(r)}, and asked again after a few hours."], missing="n/a where the company didn't report the line.")]


def estimates(r):
    guess = {"kind": ESTIMATE, "source": r["source"], "as_of": day_of(r)}
    t = r.get("targets") or {}
    return [
        figure("Analysts' estimate", "Average of what analysts expect", missing="n/a where nobody published an estimate.", **guess, mark=ESTIMATED, why="An opinion of analysts, not a result."),
        figure("Average price target", "Average of the analysts' price targets for the next 12 months", [("Analysts", t.get("analysts"), "number", PUBLISHED, YAHOO, None)], **guess),
        figure("Actual", "Profit per share as reported", kind=PUBLISHED, source=YAHOO), figure("Expected", "Average estimate just before the report", **guess), figure("Surprise", "Actual ÷ expected − 1", source=YAHOO),
        figure("90-day change", "Average estimate now ÷ 90 days ago − 1", source=YAHOO), figure("Past 30 days", "Analysts who raised and lowered their estimate", kind=PUBLISHED, source=YAHOO),
    ]


def debt(r):
    s, c, end = r["score"], r["coverage"], r["year_end"]
    base = {"source": r["source"], "as_of": end}
    parts = [(p["name"], p["ratio"], "number", CALCULATED, f"Times {p['weight']}", end) for p in s["parts"]]
    facts = {f["name"]: f for f in r["facts"]}
    cover = [("Operating income", c["profit"], r["currency"], PUBLISHED, REPORTS, end), ("Interest paid", c["interest"], r["currency"], PUBLISHED, REPORTS, end)]
    return [
        figure("Altman score", "Sum of each ratio × its weight", parts, ["Altman's Z″ score, for companies outside manufacturing too. It was built to spot bankruptcies up to two years ahead."], missing="Without one of the ratios, there is no score.", **base),
        figure("Interest coverage", "Operating income ÷ interest paid", cover, **base, missing=c["missing"] or "n/a when the company has no interest or no operating income."),
        figure("Debt", "Loans, bonds and leases", [("Debt", r["debt"], r["currency"], PUBLISHED, REPORTS, end), ("Cash and short-term investments", r["cash"], r["currency"], PUBLISHED, REPORTS, end)], **{**base, "kind": PUBLISHED}),
        figure("Debt due within a year", "Loans, bonds and leases that it must pay back within a year", **{**base, "kind": PUBLISHED}),
        *[figure(n, RATIOS.get(n, ""), notes=[f["period"] + "."], **base) for n, f in facts.items() if n not in ("Debt",)],
        figure("Value", "The ratio, from the annual report", **base), figure("Weight", "Set by Altman's study", kind=PUBLISHED), figure("Points", "Value × weight", **base),
    ]


def credit(r):
    bonds, day = "BlackRock's lists of bonds and their prices", r["bond_day"]
    s, m, ref = r.get("spreads") or {}, r.get("model") or {}, r.get("refinancing") or {}
    guess = {**GUESS, "why": "Worked out by Merton's model from the stock's swings and the debt. Real defaults also depend on things it can't see."}
    chance = "The chance that the company is worth less than its debt after that time (Merton's model)"
    inputs = [("Yearly swings of the stock", m.get("swings"), "percent", CALCULATED, CLOSES, None), ("Market value of its shares", m.get("equity"), "USD", CALCULATED, YAHOO, None), ("Debt", r["debt"], "USD", PUBLISHED, REPORTS, r["debt_at"])]
    return [
        figure("Rating group", "The group of the lists that its bonds are in", kind=PUBLISHED, source=bonds, as_of=day, missing="Without a listed bond, the group follows from its interest coverage."),
        figure("Credit spread", "Average yield of its bonds − US Treasury yield for the same time", [("Bonds", s.get("count"), "number", PRICE, bonds, day), ("Average yield", s.get("yield"), "percent", CALCULATED, bonds, day)], as_of=day, missing="Without a listed bond, the usual spread of its rating group stands in."),
        figure("Debt", "Loans, bonds and leases", source=REPORTS, as_of=r["debt_at"], kind=PUBLISHED),
        figure("Interest coverage", "Operating profit ÷ interest paid", [("Operating profit", r["today"]["profit"], "USD", PUBLISHED, REPORTS, r["until"]), ("Interest paid", r["today"]["interest"], "USD", PUBLISHED, REPORTS, r["until"])], as_of=r["until"]) if r.get("today") else figure("Interest coverage", "Operating profit ÷ interest paid"),
        figure("Money for the first two years", "(Cash + a year of free cash flow left after dividends) ÷ debt due in the first two years", [("Cash", ref.get("cash"), "USD", PUBLISHED, REPORTS, r["debt_at"]), ("Left of a year's cash flow", ref.get("left"), "USD", CALCULATED, REPORTS, r["until"]), ("Due in two years", ref.get("two_years"), "USD", PUBLISHED, REPORTS, None)]),
        figure("Replacing debt at today's rates", "Debt due soon × (yield of its bonds today − rate it pays now)", [("Due soon", ref.get("soon"), "USD", PUBLISHED, REPORTS, None), ("Rate it pays now", ref.get("paid_rate"), "percent", CALCULATED, REPORTS, None), ("Rate today", ref.get("new_rate"), "percent", PRICE, bonds, day)], kind=ESTIMATE),
        figure("Default within 1 year", chance, inputs, **guess), figure("Within 5 years", chance, inputs, **guess),
        figure("Due", "The day it pays back the face value", kind=PUBLISHED, source=bonds), figure("Coupon", "Interest a year on the face value", kind=PUBLISHED, source=bonds), figure("Price", "Per 100 of face value", kind=PRICE, source=bonds, as_of=day), figure("Yield", "Yearly return at this price if you hold it to the end", source=bonds, as_of=day),
        figure("Spread", "Yield − US Treasury yield for the same time", source=f"{bonds} and the Federal Reserve", as_of=day),
    ]


def peers(r):
    rows = {m["name"]: detail(formula=m["period"] + ".", **({"mark": MISSING, "why": m["missing"]} if m["missing"] else {})) for m in r["measures"]}
    i = r["industry"] or {}
    note = [f"The industry's number is the middle of the {i['answered']} largest companies of {i['name']} that answered, out of {i['listed']}."] if i.get("answered") else []
    return [figure("Ratio", kind=CALCULATED, source=r["source"], as_of=day_of(r), rows=rows, notes=note, missing="A company without the number is left out of the middle. A middle needs at least 5 of the industry.")]


def ownership(r):
    late = {"kind": PUBLISHED, "source": r["source"], "as_of": r["quarter"]}
    old = {"mark": DELAYED, "why": "Funds report their holdings once a quarter, up to 45 days after its end."}
    return [
        figure("Held by institutions", "Shares that funds and banks reported ÷ all shares", **late, **old), figure("Held by insiders", "Shares of directors, executives and owners of over 10% ÷ all shares", **late),
        figure("Insider trades", "Shares that insiders got and sold in the past 6 months", kind=PUBLISHED, source="Reports to the SEC, within 2 business days of each trade"),
        figure("Reported holding", "", **late), figure("Change in shares", "Against the report of the quarter before", **late), figure("Worth", "Shares × price at the time of the report", **late), figure("Part of the company", "Its shares ÷ all shares", **late),
    ]


def company_numbers(r):
    ends = r["spans"]["years"]["ends"]
    return [figure("Company number", kind=PUBLISHED, source=r["source"], as_of=ends[-1] if ends else None, notes=["Margins, growth and ratios are worked out from the reported lines."], missing="n/a where neither source has the line. Yahoo has about 4 years, and the SEC has more.")]


# ------------------------------------------------------------------ dividends, earnings, short selling
def dividend_center(r):
    x, record = r["expected"], r.get("record") or {}
    guess = {"kind": ESTIMATE, "as_of": r["today"]}
    basis = {"latest": "The latest payment, repeated", "same": "The payments of a year ago, repeated"}.get(x["basis"], "Its past payments")
    pays = [(f"Ex-dividend date {p['date']}", p["amount"], r["currency"], PUBLISHED if p["listed"] else ESTIMATE, "Announced" if p["listed"] else basis, None) for p in x["payments"]]
    past = {"source": f"Past dividends from {YAHOO}, adjusted for splits", "as_of": x["last"]}
    paid = next(iter(r.get("payouts") or []), None)
    share = [("Dividends paid", paid["dividends"], r["currency"], PUBLISHED, REPORTS, paid["end"]), ("Profit", paid["profit"], r["currency"], PUBLISHED, REPORTS, paid["end"]), ("Free cash flow", paid["free"], r["currency"], PUBLISHED, REPORTS, paid["end"])] if paid else []
    checks = [(c["name"], f"{c['got']} of {c['points']} points", "text", CALCULATED, c["rule"], None) for c in (r.get("score") or {}).get("checks", [])]
    return [
        figure("Expected over the next 12 months", "Sum of the payments expected", [*pays, ("Price", r["price"], r["currency"], PRICE, YAHOO, r["price_date"])], **guess, mark=ESTIMATED, why="The company can still raise, cut or stop them."),
        figure("Paid over the past 12 months", "Sum of the payments", **past), figure("Your", "Your shares × dividends expected a share", [("Shares", r["held"], "number", CALCULATED, "Your trades", None), ("Expected a share", r["per_share"], r["currency"], ESTIMATE, basis, None)], **guess),
        figure("Goes to dividends", "Dividends paid ÷ profit", share, source=REPORTS), figure("out of 100", "Sum of the points below", checks, ["The app's own score. It isn't a rating by anyone else."]),
        figure("Growth", "Regular dividends of the past 12 months ÷ those that many years earlier, per year", **past), figure("Raised", "Years in a row with a higher regular dividend", [("Years without a cut", record.get("no_cut"), "number", CALCULATED, YAHOO, None)], **past),
        figure("Found", "From the company's reports and past dividends", source=YAHOO), figure("Points", "Full points up to the first limit, none from the second, and in between by how close it is"),
        figure("Paid as dividends", "Cash paid to shareholders", kind=PUBLISHED, source=REPORTS), figure("Profit", "", kind=PUBLISHED, source=REPORTS), figure("Part of profit", "Paid as dividends ÷ profit", source=REPORTS),
        figure("Free cash flow", "Cash from operations − investment", kind=PUBLISHED, source=REPORTS), figure("Part of free cash flow", "Paid as dividends ÷ free cash flow", source=REPORTS), figure("Per share", "", kind=PUBLISHED, source=YAHOO, notes=["Adjusted for later splits."]),
    ]


def earnings(r):
    s = r["summary"]
    base = {"source": YAHOO, "as_of": r["today"], "missing": "Yahoo sometimes sends no past reports. The page then says so."}
    guess = {"kind": ESTIMATE, "source": f"Analysts, collected by {YAHOO}"}
    return [
        figure("Beat expectations", "Reports with a profit above the average estimate ÷ all reports with one", [("Beat", s["beat"], "number", CALCULATED, YAHOO, None), ("Compared", s["judged"], "number", CALCULATED, YAHOO, None)], **base),
        figure("Typical surprise", "The middle of actual ÷ expected − 1", **base), figure("Typical price move", "The middle size of the stock's move on the first day after a report", [("Reports", s["moves"], "number", PRICE, YAHOO, None)], **base),
        figure("Profit per share", "As reported", **{**base, "kind": PUBLISHED}), figure("Surprise", "Actual ÷ average estimate − 1", **base), figure("On a year earlier", "÷ the same quarter a year earlier − 1", **base), figure("Sales", "As reported", **{**base, "kind": PUBLISHED}),
        figure("Sales surprise", "Actual ÷ average estimate − 1", **base), figure("Stock, first day", "Closing price of the first trading day after the report ÷ the close before it − 1", **base), figure("S&P 500, same day", "The same for SPY", **base),
        figure("Expected profit per share", "Average estimate for the next report", **guess),
    ]


def short_interest(r):
    x = r["latest"] or {}
    late = {"as_of": x.get("date"), "source": r["source"], "missing": "Exchanges count twice a month and publish about 8 trading days later."}
    old = {"mark": DELAYED, "why": "Shares sold short are counted only twice a month, and published about 8 trading days later."}
    short = ("Shares short", x.get("short"), "number", PUBLISHED, r["source"], x.get("date"))
    return [
        figure("Share of float sold short", "Shares short ÷ shares that trade", [short, ("Shares that trade", r["float"], "number", PUBLISHED, YAHOO, None)], **late, **old),
        figure("Days to cover", "Shares short ÷ usual daily volume", [short, ("Usual daily volume", x["short"] / x["days"] if x.get("days") else None, "number", PUBLISHED, r["source"], x.get("date"))], **late),
        figure("Shares short", "As reported by brokers", kind=PUBLISHED, **late), figure("Worth", "Shares short × latest price", [short, ("Price", r["price"], r["currency"], PRICE, YAHOO, None)], **late),
        figure("Change", "Against the report before", **late), figure("Part of float", "Shares short ÷ shares that trade today", **late), figure("Price then", "Closing price on that day", kind=PRICE, source=YAHOO), figure("Now", "", **late), figure("Counts from", "A limit set in the app", kind=ASSUMPTION),
        figure("Borrow fee", "What it costs a year to borrow the shares, as a part of their price", kind=PUBLISHED, source="Interactive Brokers, through iBorrowDesk"),
    ]


# ------------------------------------------------------------------ funds and backtest
def fund(r):
    lists = r.get("listed") or {}
    held = {"source": lists.get("source") or YAHOO, "as_of": lists.get("date"), "kind": PUBLISHED}
    partial = {"mark": MISSING, "why": "Free sources list only its largest holdings."} if lists and not lists.get("complete") else {}
    return [
        figure("Yearly fee", "The expense ratio, taken from the fund's price a little each day", kind=PUBLISHED, source=YAHOO), figure("Money in the fund", "", kind=PUBLISHED, source=YAHOO), figure("Income paid out", "Past 12 months ÷ price", source=YAHOO),
        figure("Holdings", "Lines in the fund's own list", [("Lines listed", len(r["holdings"]), "number", PUBLISHED, held["source"], held["as_of"]), ("10 largest", r["top_ten"], "percent", CALCULATED, "Added up", None)], **held, **partial),
        figure("Turnover", "Part of its holdings that it replaced in its last fiscal year", kind=PUBLISHED, source=YAHOO), figure("Part of the fund", "", **held, **partial),
    ]


def backtest(r):
    first, last = (r["curve"][0]["time"], r["curve"][-1]["time"]) if r["curve"] else (None, None)
    inputs = [("Starting money", r["start"], "USD", CHOICE, "The box above", None), ("Average it follows", f"{r['fast']} over {r['slow']} days", "text", CHOICE, "The boxes above", None), ("Daily prices", f"{first} to {last}", "text", PRICE, YAHOO, last)]
    notes = ["It decides by one day's close and trades at the next day's open. Prices are adjusted for splits and dividends. Trading costs and taxes are left out."]
    rows = {"A year": detail(formula="(Ended with ÷ starting money)^(1 ÷ years) − 1"), "Biggest": detail(formula="1 − low ÷ the high before it"), "Worst": detail(formula="1 − low ÷ the high before it")}
    return [figure("Backtest result", "Buys when the short average is above the long one, and sells when it is below", inputs, notes, as_of=last, rows=rows), figure("Price", "Opening price of the day after the signal", kind=PRICE, source=YAHOO), figure("Sold", "Opening price of the day after the signal", kind=PRICE, source=YAHOO),
            figure("Result", "Selling price ÷ buying price − 1", source=YAHOO)]


def corporate_actions(r):
    rows = {s["symbol"]: detail(as_of=s["shares"]["as_of"]) for s in r["stocks"] if s.get("shares")}
    return [figure("Shares now", "Shares that the company has given out", kind=PUBLISHED, source=FROM_REPORTS, rows=rows), figure("Over a year", "Shares now ÷ a year earlier − 1", source=FROM_REPORTS, rows=rows),
            figure("Bought back, last fiscal year", "Money spent on its own shares", kind=PUBLISHED, source=FROM_REPORTS), figure("Sold new shares for", "Money from new shares in the last fiscal year", kind=PUBLISHED, source=FROM_REPORTS)]
