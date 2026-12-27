"""Tax-loss harvesting simulator: which holdings are at a loss, and what selling them now would do to this year's tax.

It uses the tax estimate's rules for the country the person lives in, and never places a trade.
"""
from backend.portfolio.tax.tax import outcome, rate_on
from backend.portfolio.tax.tax_others import Others


def losers(country, person, now, prices, dividends, rates, today, picked=None):
    """The holdings at a loss, and the tax with and without selling the picked ones. picked: symbols, or None for all.

    prices: {symbol: latest price} of what is held, in the portfolio's currency.
    """
    trades, others = now["trades"], Others(now["book"]) if "book" in now else None

    def after(symbols):
        sales = [(today, s, "sell", now["positions"][s][0], prices[s]) for s in symbols]
        return outcome(country, person, [*trades, *sales], dividends, rates, today, others)

    year = country.trade_year(today)

    def this_year(rows):
        return next(y for y in rows if y["year"] == year)

    found, gains = [], []
    for symbol in now["positions"]:
        sale = after([symbol])[0][-1]
        change = sale["gain"] - sale["denied"]    # before any part of a loss is denied
        if change >= -0.005:
            gains.append({"symbol": symbol, "gain": change})
            continue
        found.append({"symbol": symbol, "qty": sale["qty"], "proceeds": sale["proceeds"], "cost": sale["cost"], "loss": -change,
                      "denied": sale["denied"], "short": sale["short"], "long": sale["long"], "watch_until": sale["watch_until"]})
    found.sort(key=lambda s: -s["loss"])
    symbols = [s["symbol"] for s in found if picked is None or s["symbol"] in picked]
    before, then = this_year(after([])[1]), this_year(after(symbols)[1])

    def summary(y):
        return {"net": y["gains"] + y["losses"], "tax": y["tax"], "gains_tax": y["gains_tax"], "losses_left": y["losses_left"]}

    return {"stocks": found, "picked": symbols, "before": summary(before), "after": summary(then), "saved": before["tax"] - then["tax"],
            "winners": sorted(gains, key=lambda g: -g["gain"])[:5], "label": country.label(year), "currency": country.currency, "terms": country.terms,
            "rate": rate_on(rates, today)}
