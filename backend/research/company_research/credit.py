"""Credit and default risk of one company: what its bonds pay above government bonds, when its debt is due, what new debt would
cost, and how likely a default is by three different ways, also if things go wrong.

Letter ratings of S&P, Moody's and Fitch aren't free, so none is shown. The three ways to a default probability are
- how often companies of its rating group defaulted in the past
- what its bond prices imply. Lenders also want a reward for the risk itself, so this is higher than what happens on average
- Merton's model, in which a company defaults when its business becomes worth less than its debt. It takes the short form of
  Bharath and Shumway (2008), "Forecasting Default with the Merton Distance to Default Model", with today's share price and its swings.
They answer the same question from different sides, so the page shows them next to each other and not as one number.
"""
from datetime import date
from math import exp, log

import pandas as pd
from fastapi import HTTPException, Query
from scipy.stats import norm

from backend.bonds import bond_lists
from backend.common.yahoo import finished_closes
from backend.portfolio.risk.metrics import volatility
from backend.trade.stock_risk import LARGE, RATINGS, usual_rating

from . import company_bonds, debt, filings, sec
from .common import head
from .long import history

HORIZONS = (1, 5)           # years
RECOVERED = 0.4             # of the money that lenders usually get back after a default, the market's convention for ordinary bonds
MOST_BONDS = 400
FEWEST_DAYS = 120
NEAR_YEARS = 3              # debt due by then has to be replaced soon
SAME = (0.7, 1.3)           # the list of what is due adds up to about the debt on the balance sheet
MM = 1e6
# Average share of companies that defaulted within 1, 5 and 10 years, 1981-2024. S&P Global Ratings, "2024 Annual Global Corporate
# Default And Rating Transition Study", table 24: https://maalot.co.il/Publications/FTS20250331162126.pdf
PAST = {bond_lists.GOOD: (0.0005, 0.0039, 0.0103), bond_lists.BBB: (0.0014, 0.0136, 0.0286), bond_lists.BB: (0.0056, 0.0575, 0.1044),
        bond_lists.LOW: (0.0293, 0.1560, 0.2202), bond_lists.UNSURE: (0.0008, 0.0077, 0.0185)}
PAST_ROW = {bond_lists.GOOD: "A", bond_lists.BBB: "BBB", bond_lists.BB: "BB", bond_lists.LOW: "B", bond_lists.UNSURE: "all investment grade companies"}
PAST_WORST = (0.2612, 0.4653, 0.5043)       # of CCC and lower, which are in "B or lower" too
NO_MODEL = {
    "financial": "This model isn't made for financial companies. The money that they owe to customers is what they work with, so it would look like trouble",
    "lender": "Much of its debt pays for loans to its customers, so the model would make it look weaker than it is",
}
# (name, what is assumed): operating profit and share price in percent, price swings as a multiple, cost of new debt in percentage points
SCENARIOS = [("Mild recession", (-20, -25, 1.3, 1)), ("Deep crisis", (-45, -50, 2, 4)), ("Only borrowing gets dearer", (0, 0, 1, 3)), ("Its own business fails", (-70, -60, 1.7, 5))]


# ------------------------------------------------------------------ default chances
def implied(spread, years):
    """The chance of a default within some years that makes up for what the bonds pay extra."""
    return 1 - exp(-max(spread, 0) / (1 - RECOVERED) * years)


def merton(equity, owed, swings, rate, years):
    """The chance that the company is worth less than its debt after some years. equity: market value. swings: of its shares over a year."""
    if not owed:
        return 0.0
    whole = equity + owed
    risk = equity / whole * swings + owed / whole * (0.05 + 0.25 * swings)
    distance = (log(whole / owed) + (rate - risk ** 2 / 2) * years) / (risk * years ** 0.5)
    return float(norm.cdf(-distance))


def chances(base, share=0, swings=1):
    """{years: Merton's chance}. Within a year the debt that is due by then counts in full and the rest for half, as is usual. Later all of it does."""
    if base["swings"] is None:
        return None
    near = base["short"] + base["long"] / 2
    return {years: merton(base["equity"] * (1 + share / 100), near if years == 1 else base["short"] + base["long"], base["swings"] * swings, base["rate"][years], years) for years in HORIZONS}


# ------------------------------------------------------------------ scenarios
def scenario(base, profit=0, share=0, swings=1, rate=0, replace=True):
    """What is left of the interest coverage, and the chances of a default, after some bad news.

    profit, share: change in percent. swings: a multiple. rate: percentage points on top of what new debt costs today. The debt
    that is due soon is replaced at that rate, and the rest keeps its interest. replace=False: no debt is replaced, as things are today.
    """
    result = {"profit": None, "interest": None, "cover": None, "rating": None, "chances": chances(base, share, swings)}
    if base["profit"] is not None and base["interest"]:
        earned = base["profit"] + abs(base["profit"]) * profit / 100
        interest = base["interest"] + (base["soon"] * (base["new_rate"] + rate / 100 - base["paid_rate"]) if replace and base["new_rate"] is not None and base["soon"] else 0)
        interest = max(interest, 0)
        result |= {"profit": earned, "interest": interest, "cover": earned / interest if interest else None}
        found = usual_rating(result["cover"]) if result["cover"] is not None and base["large"] else None
        result["rating"] = found and found[0]
    return result


# ------------------------------------------------------------------ what it owes
def schedule(symbol, currency, debts):
    """What is due in each fiscal year, from its annual report. debts: {end: all debt on the balance sheet}. None if it doesn't list it."""
    found = sec.download(symbol, filings.number_of(symbol)[0]) if currency == "USD" else None
    due = found and found["due"]
    if not due or (date.today() - date.fromisoformat(due["end"])).days > debt.OLD_DAYS:    # some companies stopped listing it in a form that programs can read
        return None
    end = date.fromisoformat(due["end"])
    known = next((debts[e] for e in debts if abs((e - end).days) <= 10), None)
    listed = sum(v or 0 for v in (*due["years"], due["later"]))
    ends = [(pd.Timestamp(end) + pd.DateOffset(years=n)).date() for n in range(1, 6)]
    return {"end": due["end"], "years": [{"end": e.isoformat(), "amount": v} for e, v in zip(ends, due["years"])], "later": due["later"], "listed": listed, "debt": known,
            "complete": None not in (*due["years"], due["later"]), "differs": bool(known) and not SAME[0] <= listed / known <= SAME[1]}


def all_debt(line):
    return None if line.get("long_debt") is None and line.get("short_debt") is None else (line.get("short_debt") or 0) + (line.get("long_debt") or 0)


def figures(symbol):
    """Everything the page and its scenarios start from."""
    symbol, info = debt.open_patiently(symbol)
    no_cover, no_score = debt.kinds(symbol, info)
    currency = info.get("financialCurrency") or info.get("currency")
    lines, checked = history(symbol, currency)
    years, quarters = lines["years"], lines["quarters"]
    found, _ = company_bonds.market()
    bonds = company_bonds.bonds_of(found, symbol, head(symbol, info, "", None)["name"]) if found else []
    spreads = company_bonds.compared(found, bonds) if bonds else None

    # The newest balance sheet, and the profit and interest of the four quarters up to now or of the last fiscal year
    balances = {**years, **quarters}
    at = max((e for e, line in balances.items() if all_debt(line) is not None), default=None)
    sheet = balances[at] if at else {}
    end = max((e for e, line in years.items() if line.get("operating") is not None), default=None)
    newest = max((e for e, line in quarters.items() if line.get("operating") is not None), default=None)
    recent = debt.last_year(quarters, newest) if newest else None
    if recent and None not in (recent["operating"], recent["interest"]):
        earned, until = recent, newest
    else:
        earned, until = years.get(end, {}), end
    interest = None if earned.get("interest") is None else abs(earned["interest"])

    due = schedule(symbol, currency, {e: all_debt(line) for e, line in years.items()})
    owed = all_debt(sheet)
    before = [all_debt(line) for e, line in balances.items() if until and 330 <= (until - e).days <= 400 and all_debt(line)]
    average = (owed + before[0]) / 2 if owed and before else owed
    paid = interest / average if interest and average and not no_cover else None
    soon = sum(y["amount"] or 0 for y in due["years"][:NEAR_YEARS]) if due else sheet.get("short_debt")
    cap = debt.market_value(info)
    curve = found["curve"] if found else None
    ten = company_bonds.on_curve(curve, 10) if curve else None
    large = currency == "USD" and (cap or 0) >= LARGE * MM
    rating = usual_rating(earned["operating"] / interest) if large and interest and earned.get("operating") is not None and not no_cover else None
    if spreads:
        new_rate, new_from = spreads["yield"], "bonds"
    elif rating and ten:
        new_rate, new_from = ten + rating[1], rating[0]
    else:
        new_rate, new_from = None, None

    kept_out = NO_MODEL["financial"] if info.get("sector") == "Financial Services" else NO_MODEL["lender"] if no_cover else None
    moves = None
    if not kept_out:
        closes = finished_closes(symbol, pd.Timestamp.today() - pd.DateOffset(years=1))
        moves = closes.pct_change().dropna() if closes is not None else None
    usable = moves is not None and len(moves) >= FEWEST_DAYS and cap and owed is not None and curve
    base = {"equity": cap, "short": sheet.get("short_debt") or 0, "long": sheet.get("long_debt") or 0, "swings": volatility(moves) if usable else None,
            "rate": {n: company_bonds.on_curve(curve, n) for n in HORIZONS} if curve else None,
            "profit": None if no_cover else earned.get("operating"), "interest": None if no_cover else interest, "soon": soon, "paid_rate": paid,
            "new_rate": new_rate if paid is not None else None, "large": large}
    why = kept_out or (None if usable else "It has no debt on its balance sheet" if owed == 0 else "It needs the market value, the debt and a year of share prices, and one of them is missing")
    return {"symbol": symbol, "info": info, "checked": checked, "currency": currency, "market": found, "bonds": bonds, "spreads": spreads, "base": base, "no_model": why, "no_cover": no_cover,
            "due": due, "owed": owed, "at": at, "until": until, "new_from": new_from, "years": years}


# ------------------------------------------------------------------ routes
def refinancing(f):
    """How well it could pay what was due soon at the time of its annual report, with the cash it had then, and what replacing it would cost now."""
    base, due = f["base"], f["due"]
    year = next((line for e, line in f["years"].items() if due and abs((e - date.fromisoformat(due["end"])).days) <= 10), {})
    cash, free = year.get("cash"), year.get("free_cash")
    left = None if free is None or f["no_cover"] else free + (year.get("dividends") or 0)    # dividends are negative
    soon = due["years"][0]["amount"] + due["years"][1]["amount"] if due and None not in (due["years"][0]["amount"], due["years"][1]["amount"]) else None
    extra = base["soon"] * (base["new_rate"] - base["paid_rate"]) if base["new_rate"] is not None and base["soon"] else None
    return {"cash": cash, "left": left, "two_years": soon, "covered": (cash + max(left, 0)) / soon if soon and left is not None and cash is not None else None,
            "paid_rate": base["paid_rate"], "new_rate": base["new_rate"], "new_from": f["new_from"], "soon": base["soon"], "soon_years": NEAR_YEARS if due else 1, "extra": extra}


def report(symbol: str):
    f = figures(symbol)
    base, bonds, spreads, market = f["base"], f["bonds"], f["spreads"], f["market"]
    group = company_bonds.group_of(bonds)
    today = scenario(base, replace=False)
    result = {
        **head(f["symbol"], f["info"], "Yahoo Finance, the company's reports to the SEC, iShares and the US Treasury", f["checked"]),
        "currency": f["currency"], "no_lists": market is None, "bond_day": market and market["day"], "curve": market and market["curve"],
        "bonds": bonds[:MOST_BONDS], "group": group, "groups": list(company_bonds.GROUPS), "spreads": spreads,
        "past": group and {"row": PAST_ROW[group], "rates": PAST[group], "worst": PAST_WORST if group == bond_lists.LOW else None},
        "implied": spreads and {years: implied(spreads["spread"], years) for years in HORIZONS},
        "model": {"chances": today["chances"], "missing": f["no_model"], "swings": base["swings"], "equity": base["equity"]},
        "debt": f["owed"], "debt_at": f["at"] and f["at"].isoformat(), "due": f["due"], "refinancing": refinancing(f),
        "no_cover": f["no_cover"], "until": f["until"] and f["until"].isoformat(), "recovered": RECOVERED, "large": base["large"],
        "today": today, "scenarios": [{"name": name, "assumed": assumed, **scenario(base, *assumed)} for name, assumed in SCENARIOS],
    }
    if not f["owed"] and not bonds:
        raise HTTPException(404, f"{result['name']} has no debt on its latest balance sheet and none of its bonds are in the lists, so there is no credit risk to show.")
    return result


def own_scenario(symbol: str, profit: float = Query(0, ge=-200, le=200), share: float = Query(0, ge=-99, le=200),
                 swings: float = Query(1, ge=0.2, le=5), rate: float = Query(0, ge=-5, le=30)):
    return scenario(figures(symbol)["base"], profit, share, swings, rate)
