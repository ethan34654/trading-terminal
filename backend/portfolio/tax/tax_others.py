"""Single bonds and money in other currencies in the tax estimate. The amounts here are in the portfolio's currency until tax.py turns them into the country's.

A bond's price includes the interest that has built up since the last coupon. Nearly every country taxes that part as interest and not as
a gain. So the part you paid when you bought a bond comes off the next interest it pays you, and the part a buyer pays you counts as interest.

Paying for a stock with money you hold in its currency counts as selling that money, because that is how the app saves it.
"""
from backend.portfolio.performance import trading_date
from backend.portfolio.positions import Money, title

TREASURIES = ("treasury", "tips")    # US states don't tax their interest


class Others:
    """bonds and money: (date, key, side, amount, price) like the trades of shares, a bond without its built-up interest.
    interest: (date, amount, whether a US state may tax it, key), below zero for what you paid to a seller."""
    def __init__(self, book):
        self.bonds, self.money, self.interest, self.names = [], [], [], {}
        if book.empty:
            return
        self.first = book.first
        self.money = [(day, key, side, amount, price) for day, key, side, amount, price in book.currency_trades]
        taxed, keys = {}, {key.id: key for key in book.series_of}
        for r in book.bond_rows:
            key, day = keys[r["bond"]], trading_date(r["ts"])
            taxed[key] = r["details"]["kind"] not in TREASURIES
            built_up = r["value"] * r["accrued"] / (r["price"] + r["accrued"])
            self.bonds.append((day, key, r["side"], r["face"] / 100, (r["value"] - built_up) / r["face"] * 100))
            if built_up:
                self.interest.append((day, built_up if r["side"] == "sell" else -built_up, taxed[key], key))
        self.bonds += [(p["date"], p["key"], "sell", p["face"] / 100, p["amount"] / p["face"] * 100) for p in book.repaid]
        self.interest += [(p["date"], p["amount"], taxed[p["key"]], p["key"]) for p in book.interest]
        self.bonds.sort(key=lambda t: t[0])
        self.interest.sort(key=lambda p: p[0])
        names = [key.name for key in taxed]
        self.names = {key: key.name if names.count(key.name) == 1 else f"{key.name} ({key.id})" for key in taxed} | {t[1]: title(t[1]) for t in self.money}

    def __bool__(self):
        return bool(self.bonds or self.money)

    def without(self, currency):
        """The exchanges that can have a gain for someone whose own money is this currency."""
        return [t for t in self.money if t[1] != Money(currency)]

    def received(self, rate):
        """[(date, interest, whether a US state may tax it), ...] in the country's money, after what you paid to sellers."""
        owed, found = {}, []
        for day, amount, taxed, key in self.interest:
            amount *= rate(day)
            if amount < 0:
                owed[key] = owed.get(key, 0) - amount
                continue
            off = min(owed.get(key, 0), amount)
            owed[key] = owed.get(key, 0) - off
            found.append((day, amount - off, taxed))
        return found
