"""Risk: how much the account can swing and fall, and what drives that."""
from backend.trails import ASSUMPTION, CALCULATED, CHOICE, ESTIMATED, ESTIMATE, MISSING, PRICE, PUBLISHED, YAHOO, YOURS, detail, figure, left_out, short_term

CLOSES = f"{YAHOO}, adjusted for splits and dividends"
WEIGHTS = "Today's mix of stocks on every past day. This isn't what your account did."
SPREAD = "Its money counts as if it were spread over your other stocks."
SHORT = "A stock with less than a year of prices is left out and named below. " + SPREAD


def as_inputs(method):
    """shared.method's inputs again as rows."""
    return [tuple(i[k] for k in ("name", "value", "unit", "kind", "source", "as_of")) for i in method["inputs"]]


def overview(r):
    worst = r["drop"] and r["drop"]["worst"]
    return [
        figure("Biggest drop so far", "1 − value at the low ÷ value at the high before it", [("Value at the high", worst["from"]["value"], "money", CALCULATED, YOURS, worst["from"]["time"]),
            ("Value at the low", worst["to"]["value"], "money", CALCULATED, YOURS, worst["to"]["time"]), ("Trading days followed", r["drop"]["days"], "number", CALCULATED, "Since your first trade", None)] if worst else [],
            ["From closing prices, and without cash you added or removed."]),
    ]


def metrics(r):
    if not r.get("from"):
        return []
    end, market = r["to"], r["market"]
    safe = ("Safe rate", r["risk_free"], "percent", *short_term(r))
    days = ("Daily returns", 252, "number", PRICE, f"{CLOSES}. {r['from']} to {end}", end)
    index = ("Volatility of the S&P 500", market["volatility"], "percent", CALCULATED, f"SPY, {CLOSES}", end)
    names = {**{s["symbol"]: s for s in r["stocks"]}, **({"Your stocks together": r["together"]} if r["together"] else {}), "S&P 500": market}
    together, account = r["together"] or {}, r["account"] or {}
    gap = left_out(r["left_out"])
    in_stocks = account["volatility"] / together["volatility"] if together.get("volatility") and account else None

    def average(x):
        return [("Average return a year", x["average"], "percent", CALCULATED, "Average daily return × 252", end)] if x.get("average") is not None else []

    def correlation(x):
        moves = x.get("volatility") and x["beta"] * market["volatility"] / x["volatility"]
        return [("Correlation with the S&P 500", moves, "number", CALCULATED, "Of the daily returns", end)] if moves is not None else []

    def beta_inputs(x):
        return [*correlation(x), ("Volatility", x.get("volatility"), "percent", CALCULATED, "Standard deviation of daily returns × √252", end), index]

    sharpe, sortino = "(Average return a year − safe rate) ÷ volatility", "(Average return a year − safe rate) ÷ volatility of only the falls below the safe rate"
    beta = "Correlation × volatility ÷ volatility of the S&P 500, which equals covariance ÷ variance"
    vol = "Standard deviation of daily returns × √252"
    ratio = lambda x: [*average(x), safe, ("Volatility", x.get("volatility"), "percent", CALCULATED, vol, end)]
    rows = lambda make: {n: detail(make(x)) for n, x in names.items()}
    more = r.get("others")
    if more:
        volatility = figure("Volatility of your account", "Standard deviation of the account's daily returns × √252. Each day's return = sum of (size of a position ÷ account value) × the return of what it moves with",
                            [days, ("Counted next to your stocks", ", ".join(more["kinds"]), "text", CALCULATED, YOURS, None)], [WEIGHTS, *more["notes"]], as_of=end, missing=SHORT, **gap)
    return [
        volatility if more else figure("Volatility of your account", "Volatility of your stocks × part of your account in them, because cash doesn't move", [days, ("Volatility of your stocks", together.get("volatility"), "percent", CALCULATED, "Without the cash", end), ("Part of your account in stocks", in_stocks, "percent", CALCULATED, "Value of your stocks ÷ account value", None)], [WEIGHTS], as_of=end, missing=SHORT, **gap),
        figure("Beta of your account", beta, beta_inputs(account), [WEIGHTS], as_of=end, missing=SHORT, **gap),
        figure("Sharpe ratio of your stocks", sharpe, ratio(together), [WEIGHTS], as_of=end, missing=SHORT, **gap),
        figure("Sortino ratio of your stocks", sortino, ratio(together)[:-1], [WEIGHTS], as_of=end, missing=SHORT, **gap),
        figure("Volatility", vol, [days], as_of=end, missing=SHORT, also=["Volatility of your stocks"]), figure("Beta", beta, as_of=end, missing=SHORT, rows=rows(beta_inputs)),
        figure("Sharpe ratio", sharpe, as_of=end, missing=SHORT, rows=rows(ratio)), figure("Sortino ratio", sortino, as_of=end, missing=SHORT, rows=rows(lambda x: ratio(x)[:-1])),
        figure("Safe rate", f"What money without risk earned: the average {r['risk_free_name']} over the same days", [safe], kind=PRICE, source=r["risk_free_source"], as_of=r["risk_free_day"], missing="A fixed 4% stands in."),
    ]


def value_at_risk(r):
    inputs, end, gap = as_inputs(r["method"]), r["to"], left_out(r["left_out"])
    notes, period = [WEIGHTS, *r["method"]["notes"], *(r.get("others") or {}).get("notes", [])], r["period"]
    var = ("Value at risk", r["var"], "percent", CALCULATED, "Of the account", end)
    count = max(1, round(r["separate"]))
    few = [f"Only about {count} separate {period}s were this bad, so the answer hangs on a few events."] if r["few"] else []
    ways = {"The past as it was": "The past returns as they were, in order. No bell curve is assumed.", "The past at today's volatility": "Each past return × volatility now ÷ volatility back then.",
            "Normal distribution": "z × standard deviation − average return. Real markets have more very bad days than this."}
    rows = lambda key: {w["name"]: detail([("Account value", r["total"], "money", CALCULATED, "The latest prices", None), ("Part of the account", w[key], "percent", CALCULATED, ways.get(w["name"], ""), end)], notes=[ways.get(w["name"], "")]) for w in r["methods"]}
    return [
        figure("Value at risk", f"The loss that only the worst {1 - r['confidence']:.1%} of past {period}s passed × account value", inputs, [*notes, *few], as_of=end, missing=SHORT, rows=rows("var"), **gap),
        figure("Expected shortfall", f"The average loss in the worst {1 - r['confidence']:.1%} of past {period}s × account value", [*inputs, var], [*notes, *few], as_of=end, missing=SHORT, rows=rows("shortfall"), **gap),
        figure("The same money in the S&P 500", "Value at risk of SPY × account value", [("Value at risk of SPY", r["market"]["var"], "percent", CALCULATED, CLOSES, end), inputs[0]], as_of=end),
        figure("Volatility now", "√(0.94 × yesterday's variance + 0.06 × the latest return²) × √252, day by day", [("Volatility in the period", r["volatility_usual"], "percent", CALCULATED, "Standard deviation × √252", end)],
               ["The newest days count the most, as in RiskMetrics."], as_of=end),
        figure("Your account", "Today's mix × each stock's return in those days", as_of=end, source=CLOSES, notes=[WEIGHTS]), figure("S&P 500", "SPY's return in those days", as_of=end, source=CLOSES),
        figure("Passed", "Days on which the loss was larger than the limit set the day before", as_of=end, source=CLOSES), figure("Should be about", "Days tested × (1 − confidence)", as_of=end),
    ]


def by_holding(r):
    inputs, end, gap = as_inputs(r["method"]), r["to"], left_out(r["left_out"])
    stocks = {s["symbol"]: s for s in r["stocks"]}
    more = r.get("others")
    whole, weights = ("your account", [WEIGHTS, *more["notes"]]) if more else ("your stocks", [WEIGHTS])
    own = {s: detail([("Money", x["money"], "percent", CALCULATED, f"Part of {whole}", None), ("Own volatility", x["volatility"], "percent", CALCULATED, CLOSES, end),
                      (f"Volatility of {whole}", r["volatility"], "percent", CALCULATED, "All of them together", end)]) for s, x in stocks.items()}
    parts = f"Weight × covariance with {whole if more else 'all your stocks'} ÷ variance of {whole if more else 'all your stocks'}"
    both = [("If they all moved in step", r["separately"], "percent", CALCULATED, "Each stock's volatility × its weight, added up", end), (f"Volatility of {whole}", r["volatility"], "percent", CALCULATED, CLOSES, end)]
    return [
        figure(f"Volatility of {whole}", "√(weights × covariances of daily returns × weights) × √252", inputs, weights, as_of=end, missing=SHORT, **gap),
        figure("If they all moved in step", "Sum of weight × own volatility", as_of=end, missing=SHORT),
        figure("Removed by spreading", f"1 − volatility of {whole} ÷ volatility if they all moved in step", both, as_of=end),
        figure("Average loss on the worst days", f"Average return of {whole} on the worst 5% of days", inputs[1:4], weights, as_of=end),
        figure("Size" if more else "Money", "Value ÷ account value. For an option, the value of the shares it moves like" if more else "Value ÷ value of all your stocks", source=YOURS), figure("Risk", parts, inputs, as_of=end, rows=own, missing=SHORT),
        figure("Risk for its size", "Risk ÷ money. Above 1, it adds more risk than its size", as_of=end), figure("Loss on the worst days", "Weight × its average return on those days ÷ the average of all your stocks on them", as_of=end),
        figure("Own volatility", "Standard deviation of its daily returns × √252", source=CLOSES, as_of=end), figure("Volatility of all if you sold it", "Volatility of your stocks with this one as cash", source=CLOSES, as_of=end),
    ]


def factors(r):
    m, end = r["method"], r["to"]
    inputs, gap = as_inputs(m), left_out(r["left_out"])
    part = "Exposure × covariance of the factor with your stocks ÷ variance of your stocks"
    fit = {"as_of": end, "missing": "Days without factor data are left out. Dartmouth publishes them about two months late."}
    return [
        figure("Risk from the whole market", part, inputs, **fit, **gap), figure("Risk from the other factors", part + ", added up for size, value, quality, investment and momentum", inputs, **fit),
        figure("Risk from your own picks", "1 − the part of the moves that the factors explain (R²)", inputs, **fit),
        figure("Exposure", m["formula"], inputs, m["notes"], **fit), figure("Part of the risk", part, inputs, **fit), figure("Return from it, a year", "Exposure × the factor's average daily return × 252", **fit),
        figure("Your account" if r.get("others") else "Your stocks", "Slope of your weekly returns on the change, next to the S&P 500 × the size of the change", inputs[2:3], kind=ESTIMATE, as_of=r["economy_to"], missing="A market without a year of prices is left out."),
        figure("Likely range", "The estimate ± about 2 standard errors", kind=ESTIMATE, as_of=r["economy_to"]),
        figure("Moves explained", "R² of the fit on the six factors", inputs[:2], **fit),
        *[figure(name, "Exposure: how much it moved when the factor moved 1%, with the other factors held still", inputs[:2], **fit) for name in ("Market", "Size", "Value", "Quality", "Investment", "Momentum")],
        figure("Part of your account", "Value ÷ account value", source=YOURS) if r.get("others") else figure("Part of your stocks", "Value ÷ value of all your stocks", source=YOURS),
    ]


def liquidity(r):
    m, end = r["method"], r["to"]
    inputs = as_inputs(m)
    base = {"as_of": end, "missing": "A stock without trading data is left out and named below."} | left_out(r["left_out"])
    guess = {"kind": ESTIMATE, "mark": ESTIMATED, "why": "Free data has no order book, so the cost is an estimate by the square root rule."}
    days = "Value ÷ (money traded a day × your part of it)"
    cost = "Daily volatility × √(what you sell in a day ÷ money traded that day)"
    return [
        figure("Sold within a day", "Part of your money in stocks that one day of trading can take", inputs, m["notes"], **base),
        figure("Cost on an ordinary day", cost, inputs, m["notes"], as_of=end, **guess), figure("Cost in a crisis", cost, inputs, m["notes"], as_of=end, **guess), figure("Cost", cost, inputs, as_of=end, **guess),
        figure("Room to grow", "How much larger your stocks could be and still sell within a day", inputs, as_of=end, also=["Sells within a day up to"]),
        figure("Traded on an ordinary day", "Middle of the past 3 months of closing price × shares traded", kind=PRICE, source=YAHOO, as_of=end), figure("Your part of it", "What you own ÷ money traded on an ordinary day", as_of=end),
        figure("Time to sell", days, inputs, as_of=end), figure("In a crisis", m["formula"], inputs, m["notes"], as_of=end), figure("You own", "Shares × latest price", source=YOURS),
        *[figure(name, days, inputs, as_of=end) for name in ("Ordinary days", "Quiet market", "Crisis")],
    ]


def stress(r):
    names = {c["name"]: c for c in r["crashes"]}
    unsure = {h["symbol"] for h in r["holdings"] if not h["measured"]}

    def row(c):
        guessed = [s["symbol"] for s in c["stocks"] if s["estimated"]]
        inputs = [(s["symbol"], s["change"], "percent", ESTIMATE if s["estimated"] else PRICE, "The S&P 500's fall × its beta" if s["estimated"] else CLOSES, c["to"]) for s in c["stocks"]]
        why = f"{', '.join(guessed)} didn't trade yet, so the market's fall times the stock's beta stands in for {'them' if len(guessed) > 1 else 'it'}."
        return detail(inputs, kind=ESTIMATE if guessed else "", mark=ESTIMATED if guessed else None, why=why if guessed else "", as_of=c["to"])

    rows = {n: row(c) for n, c in names.items()}
    beta = ["A stock without enough prices for a beta moves like the market: " + ", ".join(sorted(unsure)) + "."] if unsure else []
    money = f", in {r['currency']} at the exchange rates of those days (Federal Reserve, through FRED)" if r["currency"] != "USD" or r["converted"] else ""
    return [
        figure("S&P 500", "Return from the high to the low, by closing prices, with dividends" + money, source=f"^SP500TR, {YAHOO}", rows={n: detail(as_of=c["to"]) for n, c in names.items()}),
        figure("Your account", "Sum of each stock's value today × its change in that crash" + money, source=CLOSES, notes=[*beta, *(r.get("others") or {}).get("notes", [])], rows=rows), figure("Change", "What today's account would have lost ÷ account value", source=CLOSES, notes=beta, rows=rows),
        figure("S&P 500 back at its high", "First day that the index closed at its old high again, in US dollars", source=f"^SP500TR, {YAHOO}"),
    ]


def drawdown(r):
    if not r["times"]:
        return []
    end, base = r["times"][-1], {"source": CLOSES, "missing": SHORT}
    period = "Value at the end ÷ value at the start − 1, for each run of that many days"
    return [
        figure("Fall", "Value at the low ÷ value at the high before it − 1", as_of=end, **base, **left_out(r["left_out"])),
        figure("Way down", "Trading days from the high to the low", as_of=end), figure("Way back", "Trading days from the low until the old high was reached", as_of=end),
        figure("Latest", period, as_of=end, **base), figure("Middle", period + ". The middle one", as_of=end, **base), figure("Best", period + ". The highest one", as_of=end, **base), figure("Worst", period + ". The lowest one", as_of=end, **base),
        figure("Times it made money", "Runs above 0 ÷ all runs", as_of=end, **base),
    ]


def frontier(r):
    end = r["to"]
    safe = ("Safe rate", r["safe"], "percent", PRICE, f"{'Average ' if r['returns'] == 'past' else ''}{r['safe_name']}, {r['safe_source']}", r["safe_day"])
    days = ("Daily returns", r["days"], "number", PRICE, f"{CLOSES}. {r['from']} to {end}", end)
    past = r["returns"] == "past"
    expected = "Average daily return × 252" if past else "Safe rate + beta × premium for the risk"
    rest = [] if past else [safe, ("Premium for the risk", r["premium"], "percent", ASSUMPTION, "Fixed in the app", None)]
    guess = {"kind": ESTIMATE, "mark": ESTIMATED, "why": "The past average says little about the years to come." if past else "What would be fair for the risk, not a forecast."}
    return [
        figure("Expected return", expected, [days, *rest], as_of=end, **guess), figure("Volatility", "√(weights × covariances of daily returns × weights) × √252", [days], as_of=end, missing=SHORT, **left_out(r["left_out"])),
        figure("Your mix today", "Value ÷ value of the stocks picked here", source=YOURS), figure("This mix", "The parts with the least risk for that return, each at most the limit you set", [days, ("Most in one stock", r["limit"] / 100, "percent", CHOICE, "The box above", None)], as_of=end),
        figure("What it made", "Return in the past year of a mix chosen without that year", source=CLOSES, as_of=end),
    ]


def optimize(r):
    end = r["to"]
    days = ("Daily returns", f"{r['from']} to {end}", "text", PRICE, CLOSES, end)
    limit = ("Most in one stock", r["limit"], "percent", CHOICE, "The box above", None)
    base = {"as_of": end, "source": CLOSES, "missing": SHORT}
    hindsight = "The mix was chosen from the same year of prices, so it looks better here than it should."
    how = [m["name"] + ": " + m["method"]["formula"] for m in r["mixes"]]
    return [
        figure("Volatility", "√(weights × covariances of daily returns × weights) × √252", [days], [hindsight], **base), figure("Biggest drop", "1 − low ÷ the high before it, with these parts on every day of the past year", [days], [hindsight], **base),
        figure("Expected return a year", "Sum of part × expected return of each stock", [days], ["How each stock's return is expected is under “How it works” of each method."], as_of=end, kind=ESTIMATE, mark=ESTIMATED, why="Nobody knows next year's return."),
        figure("Diversification", "Average of the stocks' own volatilities, by their parts ÷ volatility of the mix", [days], **base), figure("Stocks in the mix", "Stocks with a part above zero"), figure("Adds the most risk", "The stock with the largest part of risk", **base),
        figure("Suggested", "The parts that fit the method's aim best, within your limits", [days, limit], how, **base), figure("Now", "Value ÷ value of all stocks picked here", source=YOURS),
        figure("Part of risk", "Part × covariance with the whole mix ÷ variance of the mix", [days], **base), figure("Change", "Suggested part × money ÷ price − shares you own", source=YAHOO),
        figure("Part of what they are all worth", "Market value ÷ market value of all these stocks", source=YAHOO), figure("Return the market implies", "δ × covariance with the mix of all these stocks by market value + safe rate", **{**base, "kind": ESTIMATE}),
        figure("Return used", "The return the market implies, moved by what you expect (Black-Litterman)", **{**base, "kind": ESTIMATE}), figure("In the mix", "The parts that fit the method's aim best", [limit], **base),
        figure("Part of the mix", "The parts that fit each method's aim best, within your limits", [days, limit], how, **base),
    ]


def montecarlo(r):
    end = r["to"]
    both = [("Simulated futures", r["runs"], "number", ASSUMPTION, "Fixed in the app", None), ("Account value", r["start"], "money", CALCULATED, "The latest prices", None), ("Part in stocks", r["in_stocks"], "percent", CALCULATED, "The rest is cash that earns nothing", None),
            ("Added each month", r["monthly"], "money", CHOICE, "The box above", None), ("Years", r["years"], "number", CHOICE, "The box above", None), ("Past returns", f"{r['from']} to {end}", "text", PRICE, CLOSES, end),
            *([("Counted next to stocks", ", ".join(r["others"]["kinds"]), "text", CALCULATED, YOURS, None)] if r.get("others") else [])]
    guess = {"kind": ESTIMATE, "as_of": end, "missing": SHORT}
    repeat = ["The random numbers start the same way every time, so the same inputs give the same result."]
    safe = ("Safe rate", r["risk_free"], "percent", PRICE, f"10-year US Treasury yield, {YAHOO}" if r["risk_free_day"] else "Stand-in", r["risk_free_day"])
    ordinary = [safe, ("Beta of your stocks", r["beta"], "number", CALCULATED, CLOSES, end), ("Premium for the risk", r["premium"], "percent", ASSUMPTION, "Fixed in the app", None), ("Part in stocks", r["in_stocks"], "percent", CALCULATED, YOURS, None)]
    share = lambda what: figure(what[0], what[1], both, repeat, **guess, mark=ESTIMATED, why="A simulation from past returns, not a forecast.")
    return [
        figure("Average return a year", "Past average: average daily return × 252. Ordinary: (safe rate + beta × premium for the risk) × part in stocks" + ". Plus the yield of bonds and what short positions and options are expected to make or lose" * bool(r.get("others")), ordinary, **guess),
        *map(share, [("Chance of reaching", "Futures that end at or above your goal ÷ all futures"), ("Middle result", "Half of the futures end above it"), ("90% of the runs end between", "The 5th and 95th percentile of the end values"),
                     ("Chance of ending with less than you put in", "Futures that end below what you put in ÷ all futures"), ("The worst 1 run in 20", "What you put in − the 5th percentile of the end values"),
                     ("Biggest drop along the way, typical run", "The middle of each future's largest fall from a high"), ("Biggest drop along the way, worst 1 run in 20", "The 95th percentile of each future's largest fall"),
                     ("Bad (5%)", "The 5th percentile after that many years"), ("Middle", "The middle after that many years"), ("Good (95%)", "The 95th percentile after that many years")]),
    ]


def harvest(r):
    guess = {"kind": ESTIMATE, "mark": ESTIMATED, "why": "A simplified estimate. Deductions, credits and other income can change it."}
    return [
        figure("Realized in", "Gains − losses of the sales in this tax year", source=YOURS), figure("After these sales", "Realized so far + the losses you picked", **guess),
        figure("Losses left for later years", "Losses that this year's gains don't use up", **guess), figure("Worth now", "Shares × latest price", source=YAHOO), figure("Cost", "What the shares cost, in the way your country counts it", source=YOURS), figure("Loss", "Worth now − cost"),
    ]


def xray(r):
    s, total = r["summary"], r["total"]
    open_ones = [f for f in r["fund_rows"] if f.get("answered")]
    closed = r["closed_funds"]
    days = [part.get("date") or part.get("day") for f in open_ones for part in f["lists"] if isinstance(part, dict)]
    inputs = [("Account value", total, "money", CALCULATED, "Cash and stocks at the latest prices", None), ("Held directly", s["direct"], "money", CALCULATED, YOURS, None), ("In funds", s["in_funds"], "money", CALCULATED, YOURS, None)]
    lists = [(f"What {f['symbol']} holds", f["value"], "money", PUBLISHED, ", ".join(sorted({p.get("source") or YAHOO for p in f["lists"] if isinstance(p, dict)})), next((p.get("date") or p.get("day") for p in f["lists"] if isinstance(p, dict)), None)) for f in open_ones]
    gap = {"mark": MISSING, "why": f"Nobody lists what {', '.join(closed)} holds, so it isn't in here."} if closed else {}
    how, base = {k: v["how"] for k, v in r["methods"].items()}, {"as_of": max((d for d in days if d), default=None), "missing": "A fund that nobody lists stays one block, and the part that is unknown is named."}
    company = {c["symbol"]: detail([(n, v, "money", CALCULATED, "Directly" if n == c["symbol"] else f"Value of {n} × the part it has in this company", None) for n, v in c["from"].items()]) for c in r["companies"] if c.get("symbol")}
    named = {c["name"]: detail([(n, v, "money", CALCULATED, "", None) for n, v in list(c["from"].items())[:12]]) for part in ("sectors", "countries") for c in r[part] if c.get("from")}
    return [
        figure("Largest company", how["companies"], [*inputs, *lists], **base, **gap), figure("10 largest companies", "Sum of the ten largest exposures ÷ account value", inputs, **base, **gap),
        figure("Companies you own", "Different companies, held directly or inside funds", [*inputs[1:], *lists], **base, **gap), figure("Spreads your money like", how["spread"], inputs, **base, **gap),
        figure("Inside funds", "Value of your funds ÷ account value", inputs), figure("Fees of your funds", how["fees"], [(f["symbol"], f["fee"], "percent", PUBLISHED, YAHOO, None) for f in r["fund_rows"] if f["fee"] is not None], missing="A fund without a known fee is left out."),
        figure("Directly", "Shares × latest price", source=YOURS), figure("Through funds", how["companies"], lists, **base), figure("Together", how["companies"], **base, rows=company), figure("Of account", "Its amount ÷ account value", inputs[:1], rows={**company, **named}, **base),
        figure("Value", how["sectors"] + " " + how["countries"], lists, rows=named, **base), figure("Yearly fee", "The fund's expense ratio", kind=PUBLISHED, source=YAHOO, missing="It shows as unknown and isn't counted."), figure("A year", "Yearly fee × value"),
        figure("Added", how["moves"]), figure("Its return", "With dividends, in your currency", source=CLOSES), figure("Points", "Added ÷ account value at the start"),
    ]


def correlation(r):
    end = r.get("to")
    return [figure("Correlation", "Covariance of two stocks' daily returns ÷ (one's standard deviation × the other's)", [("Daily returns", f"{r['from']} to {end}", "text", PRICE, CLOSES, end)] if end else [], as_of=end,
                   notes=["1 means they always moved together, 0 not at all, and −1 against each other."], missing="A stock with less than a year of prices is left out.", also=["Average with the others"], **left_out(r["left_out"]))]
