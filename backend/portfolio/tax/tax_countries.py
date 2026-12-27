"""Each country's tax on gains and dividends from US-listed shares, for one person who lives there. Also on US and Canadian bonds, and on money in other currencies.

To add a country, write a class like the ones here and add it to COUNTRIES. Rates were checked in December 2026. Sources:
Canada: see tax_rates.py. United States: IRS Revenue Procedure 2025-32, Topics 409 and 559, and Publication 550.
United Kingdom: Budget 2026, annex A, and helpsheet HS284. Australia: PwC's tax summaries and the Australian Taxation
Office. Germany: PwC's tax summaries, and the Constitutional Court's decision 2 BvL 3/21. India, Singapore, Hong Kong
and the United Arab Emirates: PwC's tax summaries and, for US shares held in India and Singapore, TaxGuru and Syfe.

Bonds and currencies, checked December 2026. Canada: Income Tax Act 39(1.1) and RBC's guide to currency gains. United States: Publication 550
and section 988 of the tax code. United Kingdom: HMRC's Capital Gains Manual CG53707 and CG78321, and LITRG on savings interest. Australia: the
Taxation Office on company bonds (traditional securities) and Division 775. Germany: sections 20 and 23 of the income tax act. India: section 50AA.
"""
from datetime import date, timedelta

from backend.portfolio.tax import tax_lots
from backend.portfolio.tax.tax_rates import PROVINCES, by_bracket, income_tax

NOT_ADVICE = "This is a learning tool, not tax advice."
FIFO = "A sale uses up your oldest shares of that stock first."


def calendar(day):
    return int(day[:4])


def starting(month, day_of_month):
    """For tax years that don't start in January. The year is the one it starts in."""
    return lambda day: int(day[:4]) - (day[5:] < f"{month:02d}-{day_of_month:02d}")


class Country:
    """What all countries share. A person is {income, choice, and any extra numbers the country asks for}."""
    name = code = currency = None
    asks_income = True
    choice = None                 # (question, {key: label}, the usual answer), such as the province
    extras = ()                   # [(key, question, usual answer), ...] for percentages the person types
    withheld = 0.15               # the part of a dividend that the US keeps
    rates_year = 2026             # the tax year the rates are for
    split_year = False            # whether a tax year covers parts of two calendar years
    terms = False                 # whether it matters how long shares were held
    watch = "Buying {symbol} by {date} could cancel this loss"    # after a sale at a loss, or None
    notes = ()
    other_notes = ()              # shown to people with bonds or other currencies
    bonds_as, money_as = "gain", "gain"    # how their profits are taxed: "gain" like shares, "income", or None if they aren't in the estimate

    def year_of(self, day):
        return calendar(day)

    def trade_year(self, day):
        return self.year_of(day)

    def label(self, year):
        return f"{year}-{(year + 1) % 100:02d}" if self.split_year else str(year)

    def sales(self, trades, rate):
        return tax_lots.first_in_first_out(trades, rate)

    def bond_sales(self, trades, rate):
        return self.sales(trades, rate)

    def money_sales(self, trades, rate):
        return tax_lots.first_in_first_out(trades, rate)

    def counted(self, sales):
        """The sales of a year that are taxed as gains, after what is free only for currencies."""
        return sales

    def on_income(self, person, income, dividends):
        """The tax on interest and on profits taxed like income, and the person with that income. income: {interest, state, bond, currency}

        state: the part of the interest that a US state may tax. The others can be below zero, for a loss.
        """
        raise NotImplementedError

    def whole_year(self, person, sales, dividends, income, carried):
        """One tax year's (tax on gains, on dividends, on interest and the like, taxable gains, losses to carry). Dividends and gains come on top of the income."""
        tax = 0
        if income["interest"] or income["bond"] or income["currency"]:
            tax, person = self.on_income(person, income, dividends)
        on_gains, on_dividends, taxable, carried = self.year(person, sales, dividends, carried)
        return on_gains, on_dividends, tax, taxable, carried

    def year(self, person, sales, dividends, carried):
        """One tax year's (tax on gains, tax on dividends, taxable gains, losses to carry). carried: the year before's, or {}."""
        raise NotImplementedError

    def credited(self, tax, dividends):
        """The tax the US kept counts towards the tax at home, but isn't paid back beyond that."""
        return max(tax, dividends * self.withheld)


def total_of(income):
    return income["interest"] + income["bond"] + income["currency"]


def net_of_losses(net, carried, free=0):
    """(gains left after earlier years' losses, losses left). free: gains that are tax-free anyway, which use up no losses."""
    used = min(carried, max(net - free, 0))
    return max(net, 0) - used, carried - used + max(-net, 0)


class Canada(Country):
    name, code, currency = "Canada", "CA", "CAD"
    choice = "Province or territory", {k: v[0] for k, v in PROVINCES.items()}, "ON"
    notes = (
        "It uses federal and provincial rates for 2026, and only the basic personal credit. Ontario's health premium and other credits, deductions and benefits are left out.",
        "Half of a capital gain is added to your income. The cost is the average cost of your shares. Losses lower gains in the same year, and what is left carries forward.",
        "If you sell at a loss and also buy the same stock from 30 days before to 30 days after, and still own shares at the end of that time, some or all of the loss doesn't count yet. It is added to the cost of the shares you keep.",
        "All dividends are treated as foreign, which suits US companies: fully taxed, with 15% kept by the US and counted towards your Canadian tax. Canadian companies' dividends are usually taxed less than shown here.",
        "A sale counts in the year it settles, one business day later. A TFSA or RRSP works differently, because gains inside them aren't taxed each year.",
    )

    CURRENCY_FREE = 200
    other_notes = (
        "Interest from bonds is fully taxed. Half of a bond's gain counts, like that of a stock. Interest you paid to a seller comes off the interest you get.",
        "The first C$200 of a year's gains or losses on other currencies doesn't count, and half of the rest does. Paying for a stock with such money counts as selling it.",
        "The face value of an inflation-protected bond grows each year. Canada taxes that every year, and this estimate only when you sell or are paid back.",
    )

    def trade_year(self, day):
        settled = date.fromisoformat(day) + timedelta(days=1)
        while settled.weekday() > 4:
            settled += timedelta(days=1)
        return settled.year

    def sales(self, trades, rate):
        return tax_lots.average_cost(trades, rate)

    def money_sales(self, trades, rate):
        return tax_lots.average_cost(trades, rate)

    def counted(self, sales):
        net = sum(s["gain"] for s in sales if s["what"] == "currency")
        off = min(abs(net), self.CURRENCY_FREE) * (-1 if net > 0 else 1)
        return [*sales, {"gain": off, "short": 0, "long": 0}] if off else sales

    def on_income(self, person, income, dividends):
        more = {**person, "income": person["income"] + total_of(income)}
        return income_tax(more["income"], person["choice"]) - income_tax(person["income"], person["choice"]), more

    def year(self, person, sales, dividends, carried):
        def tax(more):
            return income_tax(person["income"] + more, person["choice"])
        gains, left = net_of_losses(sum(s["gain"] for s in sales), carried.get("losses", 0))
        taxable = gains / 2
        with_dividends = tax(dividends)
        return tax(dividends + taxable) - with_dividends, self.credited(with_dividends - tax(0), dividends), taxable, {"losses": left}


class UnitedStates(Country):
    name, code, currency, withheld, terms = "United States", "US", "USD", 0, True
    choice = "How you file", {"single": "Single", "joint": "Married, filing jointly", "head": "Head of household"}, "single"
    extras = (("state", "Your state's income tax rate, %", 0),)
    LOSS_LIMIT = 3000
    money_as = "income"
    other_notes = (
        "Interest from bonds is taxed like your other income. States don't tax the interest of Treasuries, so your state's rate leaves it out. Interest you paid to a seller comes off the interest you get.",
        "A bond's gain is taxed like that of a stock. If you bought it below its face value on the market, a part can count as interest, which the app doesn't work out.",
        "Gains and losses on other currencies count as ordinary income, whether you exchange the money back or pay for a stock with it (section 988).",
        "The face value of an inflation-protected Treasury grows each year. That is taxed every year, and this estimate only counts it when you sell or are paid back.",
    )
    # Standard deduction, income tax brackets, long-term gains brackets, and where the 3.8% net investment income tax starts
    RATES = {
        "single": (16100, [(0, .10), (12400, .12), (50400, .22), (105700, .24), (201775, .32), (256225, .35), (640600, .37)],
                   [(0, 0), (49450, .15), (545500, .20)], 200000),
        "joint": (32200, [(0, .10), (24800, .12), (100800, .22), (211400, .24), (403550, .32), (512450, .35), (768700, .37)],
                  [(0, 0), (98900, .15), (613700, .20)], 250000),
        "head": (24150, [(0, .10), (17700, .12), (67450, .22), (105700, .24), (201750, .32), (256200, .35), (640600, .37)],
                 [(0, 0), (66200, .15), (579600, .20)], 200000),
    }
    notes = (
        "It uses federal rates and the standard deduction for 2026. Add your state's rate above to include it. Some states tax gains differently from other income.",
        f"{FIFO} Gains on shares held for more than a year get the lower long-term rates. Shorter ones are taxed like your other income.",
        "Losses lower gains first. Then up to $3,000 a year comes off your other income, and the rest carries forward.",
        "If you sell at a loss and buy the same stock from 30 days before to 30 days after, the loss doesn't count yet (a wash sale). It is added to the cost of the new shares. Selling only a part of one purchase isn't a wash sale.",
        "All dividends are treated as qualified, which gives them the long-term rates. That needs the shares to be held for about two months around the dividend.",
        "The extra 3.8% tax on investment income is included for high incomes. An IRA or 401(k) works differently.",
    )

    def sales(self, trades, rate):
        return tax_lots.first_in_first_out(trades, rate, wash_sales=True)

    def tax(self, person, ordinary, favored):
        """ordinary: gains taxed like income, or a loss that lowers it. favored: long-term gains and dividends."""
        deduction, brackets, gains_brackets, extra_from = self.RATES[person["choice"]]
        earned, state_free = person.get("earned", 0), person.get("state_free", 0)    # interest and currency gains
        ordinary += earned
        income = person["income"] + ordinary - deduction
        base = max(income, 0)
        top = base + max(favored + min(income, 0), 0)
        investment = max(ordinary, 0) + favored
        extra = .038 * min(investment, max(person["income"] + ordinary + favored - extra_from, 0))
        state = person["state"] / 100 * (ordinary + favored - state_free)
        return by_bracket(base, brackets) + by_bracket(top, gains_brackets) - by_bracket(base, gains_brackets) + extra + state

    def on_income(self, person, income, dividends):
        more = {**person, "earned": total_of(income), "state_free": income["interest"] - income["state"]}
        return self.tax(more, 0, 0) - self.tax(person, 0, 0), more

    def year(self, person, sales, dividends, carried):
        short = sum(s["short"] for s in sales) - carried.get("short", 0)
        long = sum(s["long"] for s in sales) - carried.get("long", 0)
        if short * long < 0:    # one is a loss, so it lowers the other
            small = min(abs(short), abs(long))
            short, long = (short - small, long + small) if short > 0 else (short + small, long - small)
        off = min(self.LOSS_LIMIT, max(-(short + long), 0), person["income"])
        from_short = min(off, max(-short, 0))
        left = {"short": max(-short, 0) - from_short, "long": max(-long, 0) - (off - from_short)}
        with_dividends = self.tax(person, 0, dividends)
        gains_tax = self.tax(person, max(short, 0) - off, dividends + max(long, 0)) - with_dividends
        return gains_tax, with_dividends - self.tax(person, 0, 0), max(short, 0) + max(long, 0) - off, left


class UnitedKingdom(Country):
    name, code, currency, split_year = "United Kingdom", "GB", "GBP", True
    year_of = staticmethod(starting(4, 6))
    watch = "Buying {symbol} by {date} would change the cost, and so this loss"
    ALLOWANCE, FADES_FROM = 12570, 100000
    BASIC, HIGHER = 37700, 125140          # where the basic and higher rate bands end, in taxable income
    GAINS_FREE, GAINS_RATES = 3000, (.18, .24)
    DIVIDENDS_FREE, DIVIDEND_RATES = 500, (.1075, .3575, .3935)
    notes = (
        "It uses the rates for April 6, 2026 to April 5, 2027. The first £3,000 of gains and £500 of dividends in a tax year are free.",
        "Gains are taxed at 18% while they fit in your basic rate band, and 24% above it.",
        "A sale is matched with shares you bought that day, then with ones bought in the next 30 days, then with the average cost of the rest.",
        "Losses lower gains in the same year. What is left carries forward and is only used on gains above £3,000. You need to report losses to HMRC to use them.",
        "The US keeps 15% of dividends if you filed form W-8BEN, which counts towards your UK tax.",
        "Scotland's income tax bands don't change this much, because gains and dividends use the UK ones. An ISA is free of UK tax, and a pension works differently.",
    )

    def sales(self, trades, rate):
        return tax_lots.uk_matching(trades, rate)

    money_as = None    # money in a foreign bank account is exempt
    STARTING, SAVINGS_FREE = 5000, (1000, 500, 0)    # interest without tax: at a low income, and by the highest band you reach
    other_notes = (
        "Interest is taxed like your other income, but the first £1,000 a year is free, or £500 if you pay the higher rate and nothing at the top rate. With a low income, up to £5,000 more is free. Interest you paid to a seller comes off the interest you get.",
        "Gains on bonds in US or Canadian dollars are taxed like those on shares. Only bonds in pounds are free of that tax. A bond first sold far below its face value has other rules, which the app doesn't check.",
        "Gains on money in a foreign bank account are free of tax for a person, so your exchanges are listed but not counted.",
    )

    def taxable(self, income):
        return max(income - max(self.ALLOWANCE - max(income - self.FADES_FROM, 0) / 2, 0), 0)

    def tax(self, income, dividends):
        """Income tax, with dividends as the top part of the income."""
        total = self.taxable(income + dividends)
        below = max(total - dividends, 0)
        free = min(below + self.DIVIDENDS_FREE, total)
        bands = 0, self.BASIC, self.HIGHER
        other, mine = list(zip(bands, (.20, .40, .45))), list(zip(bands, self.DIVIDEND_RATES))
        return by_bracket(below, other) + by_bracket(total, mine) - by_bracket(free, mine)

    def on_income(self, person, income, dividends):
        rates = list(zip((0, self.BASIC, self.HIGHER), (.20, .40, .45)))
        more = {**person, "income": person["income"] + total_of(income)}
        below, top, whole = self.taxable(person["income"]), self.taxable(more["income"]), self.taxable(more["income"] + dividends)
        start = max(top - total_of(income), 0)    # the interest is the top part. It can also use up some of the allowance
        free = max(self.STARTING - start, 0) + self.SAVINGS_FREE[(whole > self.BASIC) + (whole > self.HIGHER)]
        return by_bracket(top, rates) - by_bracket(min(start + free, top), rates) + by_bracket(start, rates) - by_bracket(below, rates), more

    def year(self, person, sales, dividends, carried):
        gains, left = net_of_losses(sum(s["gain"] for s in sales), carried.get("losses", 0), self.GAINS_FREE)
        taxable = max(gains - self.GAINS_FREE, 0)
        room = max(self.BASIC - self.taxable(person["income"] + dividends), 0)
        low = min(taxable, room)
        gains_tax = low * self.GAINS_RATES[0] + (taxable - low) * self.GAINS_RATES[1]
        on_dividends = self.tax(person["income"], dividends) - self.tax(person["income"], 0)
        return gains_tax, self.credited(on_dividends, dividends), taxable, {"losses": left}


class Australia(Country):
    name, code, currency, split_year, terms, watch = "Australia", "AU", "AUD", True, True, None
    year_of = staticmethod(starting(7, 1))
    BRACKETS = [(0, 0), (18200, .15), (45000, .30), (135000, .37), (190000, .45)]
    bonds_as = money_as = "income"
    other_notes = (
        "Interest, and gains on bonds and other currencies, are taxed like your other income, without the half-off rule. Losses on them lower that income. Interest you paid to a seller comes off the interest you get.",
        "People with less than A$250,000 in foreign bank accounts can choose to leave currency gains out. The app counts them.",
    )
    MEDICARE, MEDICARE_FROM, MEDICARE_STEP = .02, 28011, .10    # it grows by 10% of the income above this until it is 2%
    notes = (
        "It uses resident rates for July 2026 to June 2027, with the 2% Medicare levy and the low income tax offset. The Medicare levy surcharge is left out.",
        f"{FIFO} Only half of a gain is taxed if you held the shares for more than 12 months. Losses come off before that, and what is left carries forward.",
        "The half-off rule ends on July 1, 2027. After that, only growth above inflation will be taxed, at no less than 30%. The app doesn't include those new rules yet, so don't rely on it for sales after June 2027.",
        "The US keeps 15% of dividends if you filed form W-8BEN, which counts towards your Australian tax. Australian companies' franking credits aren't included.",
        "Selling at a loss and buying straight back can be refused by the tax office, and the app doesn't check for that.",
    )

    def tax(self, income):
        offset = 700 - .05 * (min(max(income, 37500), 45000) - 37500) - .015 * (max(income, 45000) - 45000)
        return max(by_bracket(income, self.BRACKETS) - max(offset, 0), 0) + \
            min(income * self.MEDICARE, max(income - self.MEDICARE_FROM, 0) * self.MEDICARE_STEP)

    def on_income(self, person, income, dividends):
        more = {**person, "income": max(person["income"] + total_of(income), 0)}
        return self.tax(more["income"]) - self.tax(person["income"]), more

    def year(self, person, sales, dividends, carried):
        rows = [(s["short"], s["long"]) for s in sales]
        short, long = sum(max(a, 0) for a, _ in rows), sum(max(b, 0) for _, b in rows)
        losses = carried.get("losses", 0) - sum(min(a, 0) + min(b, 0) for a, b in rows)
        used = min(losses, short)    # from the gains without the discount first, which helps the most
        short, losses = short - used, losses - used
        used = min(losses, long)
        long, losses = long - used, losses - used
        taxable = short + long / 2
        with_dividends = self.tax(person["income"] + dividends)
        gains_tax = self.tax(person["income"] + dividends + taxable) - with_dividends
        return gains_tax, self.credited(with_dividends - self.tax(person["income"]), dividends), taxable, {"losses": losses}


class Germany(Country):
    name, code, currency, asks_income, watch = "Germany", "DE", "EUR", False, None
    choice = "Tax-free amount", {"single": "Single, €1,000 a year", "joint": "Married, €2,000 a year"}, "single"
    FREE = {"single": 1000, "joint": 2000}
    RATE, SOLIDARITY = .25, 1.055
    bonds_as, money_as = "income", None
    other_notes = (
        "Interest and gains on bonds are taxed at the same flat rate. Losses on bonds lower interest, dividends and gains on shares, and what is left carries forward. Interest you paid to a seller comes off the interest you get.",
        "Gains on other currencies are listed but not in the tax. They are free if you held the money for more than a year. Otherwise they are taxed at your own income tax rate, which the app doesn't ask for, once they reach €1,000 in a year.",
    )
    notes = (
        "Gains and dividends are taxed at a flat 25% plus the solidarity surcharge, 26.375% together. Church tax is left out. If your own tax rate is below 25%, you can ask for that one instead, which the app doesn't do.",
        "The first €1,000 of investment income a year is free, or €2,000 for a married couple. It is used for dividends first. Other savings income you have would use it too.",
        f"{FIFO} Losses on shares lower only gains on shares, not dividends, and carry forward. The Constitutional Court wants that rule replaced by the end of 2027.",
        "The US keeps 15% of dividends if you filed form W-8BEN, which counts towards your German tax.",
        "Funds such as ETFs have their own rules in Germany, with part of the income tax-free. The app treats them like shares.",
    )

    def whole_year(self, person, sales, dividends, income, carried):
        other = total_of(income) - carried.get("other", 0)    # losses on bonds from earlier years come off here
        if not other:
            on_gains, on_dividends, taxable, left = self.year(person, sales, dividends, carried)
            return on_gains, on_dividends, 0, taxable, left
        free = self.FREE[person["choice"]]
        gains, losses = net_of_losses(sum(s["gain"] for s in sales), carried.get("losses", 0))
        withheld = dividends * self.withheld
        off = max(-other, 0)
        kept = max(dividends - off, 0)    # dividends after losses on bonds, which then lower gains on shares
        rest = max(off - dividends, 0)
        gains, left = max(gains - rest, 0), {"losses": losses, "other": max(rest - gains, 0)}
        taxed = []
        for amount in (kept, max(other, 0), gains):
            taxed.append(max(amount - free, 0))
            free = max(free - amount, 0)
        on_dividends = max(taxed[0] * self.RATE - withheld, 0) * self.SOLIDARITY + withheld
        flat = self.RATE * self.SOLIDARITY
        return taxed[2] * flat, on_dividends, taxed[1] * flat, taxed[2], left

    def year(self, person, sales, dividends, carried):
        free = self.FREE[person["choice"]]
        gains, left = net_of_losses(sum(s["gain"] for s in sales), carried.get("losses", 0))
        taxed_dividends = max(dividends - free, 0)
        taxable = max(gains - max(free - dividends, 0), 0)
        withheld = dividends * self.withheld
        on_dividends = max(taxed_dividends * self.RATE - withheld, 0) * self.SOLIDARITY + withheld
        return taxable * self.RATE * self.SOLIDARITY, on_dividends, taxable, {"losses": left}


class India(Country):
    name, code, currency, split_year, terms, withheld, watch = "India", "IN", "INR", True, True, .25, None
    year_of = staticmethod(starting(4, 1))
    BRACKETS = [(0, 0), (400000, .05), (800000, .10), (1200000, .15), (1600000, .20), (2000000, .25), (2400000, .30)]
    FREE, REBATE_UP_TO = 400000, 1200000
    LONG_RATE, CESS = .125, 1.04
    other_notes = (
        "Interest is added to your income. Gains on bonds that aren't listed in India always count as short-term, however long you held them (section 50AA). Interest you paid to a seller comes off the interest you get.",
        "Gains on other currencies are treated like those on shares: 12.5% after 24 months, and your income's rates before. The rules for them are less clear.",
    )
    notes = (
        "It uses the new tax regime's rates for April 2026 to March 2027, with the 4% cess. The surcharge on incomes above ₹50 lakh is left out, so tax is higher than shown for those.",
        f"{FIFO} US shares held for more than 24 months are taxed at 12.5%. Gains on newer ones are added to your income.",
        "Short-term losses lower any gain, and long-term losses lower only long-term gains. What is left can carry forward for 8 years.",
        "The US keeps 25% of dividends, which counts towards your Indian tax.",
        "Trades are converted at that day's market rate. The official rules use State Bank of India's rate from the end of the month before, so real amounts differ a little.",
    )

    def sales(self, trades, rate):
        return tax_lots.first_in_first_out(trades, rate, long_months=24)

    def bond_sales(self, trades, rate):
        return [{**s, "short": s["gain"], "long": 0} for s in self.sales(trades, rate)]

    def money_sales(self, trades, rate):
        return self.sales(trades, rate)

    def on_income(self, person, income, dividends):
        more = {**person, "income": person["income"] + total_of(income)}
        return self.tax(more["income"], 0) - self.tax(person["income"], 0), more

    def tax(self, ordinary, long):
        taxed_long = max(long - max(self.FREE - ordinary, 0), 0)
        # No tax on ordinary income up to 12 lakh, and just above it no more than the part above. Long-term gains don't get this.
        slab = min(by_bracket(ordinary, self.BRACKETS), max(ordinary + long - self.REBATE_UP_TO, 0))
        return (slab + taxed_long * self.LONG_RATE) * self.CESS

    def year(self, person, sales, dividends, carried):
        short = sum(s["short"] for s in sales) - carried.get("short", 0)
        long = sum(s["long"] for s in sales) - carried.get("long", 0)
        if short < 0 < long:
            used = min(-short, long)
            short, long = short + used, long - used
        left = {"short": max(-short, 0), "long": max(-long, 0)}
        short, long = max(short, 0), max(long, 0)
        with_dividends = self.tax(person["income"] + dividends, 0)
        gains_tax = self.tax(person["income"] + dividends + short, long) - with_dividends
        return gains_tax, self.credited(with_dividends - self.tax(person["income"], 0), dividends), short + long, left


class NoTax(Country):
    """Places without tax on a private investor's gains or dividends. The US still keeps part of the dividends."""
    asks_income, withheld, watch = False, .30, None

    def __init__(self, name, code, currency):
        self.name, self.code, self.currency = name, code, currency
        self.other_notes = (f"{name} doesn't tax a private investor's interest or gains from foreign bonds or currencies either. The US and Canada don't keep any of the interest.",)
        self.notes = (
            f"{name} doesn't tax a private investor's gains on shares or dividends from abroad. People who trade as a business can be treated differently.",
            "The US keeps 30% of dividends from US companies, because there is no tax treaty that lowers it. A broker takes it before you are paid.",
        )

    def year(self, person, sales, dividends, carried):
        return 0, dividends * self.withheld, 0, {}

    def on_income(self, person, income, dividends):
        return 0, person


class Other(Country):
    """For any country that isn't here: the person types the rates."""
    name, code, currency, asks_income, watch = "Another country", "XX", "USD", False, None
    extras = (("gains_rate", "Tax on gains, %", None), ("dividends_rate", "Tax on dividends, %", None), ("us_rate", "Dividend tax the US keeps, %", 30))
    other_notes = ("Interest from bonds is taxed at your rate for dividends, and gains on bonds and other currencies at your rate for gains.",)
    notes = (
        "It uses only the rates you typed, as flat percentages. Tax-free amounts, brackets and rules about how long you hold shares are left out.",
        f"{FIFO} Losses lower gains in the same year, and what is left carries forward. Tax years are assumed to start in January.",
        "The US keeps 30% of dividends unless your country has a tax treaty with it, which often makes it 15%. The app assumes that it counts towards the tax at home.",
        "Amounts are in US dollars, so gains or losses from exchange rates aren't included.",
    )

    def on_income(self, person, income, dividends):
        return total_of(income) * person["dividends_rate"] / 100, person

    def year(self, person, sales, dividends, carried):
        gains, left = net_of_losses(sum(s["gain"] for s in sales), carried.get("losses", 0))
        return (gains * person["gains_rate"] / 100, dividends * max(person["dividends_rate"], person["us_rate"]) / 100, gains, {"losses": left})


COUNTRIES = {c.code: c for c in (
    Australia(), Canada(), Germany(), NoTax("Hong Kong", "HK", "HKD"), India(), NoTax("Singapore", "SG", "SGD"),
    NoTax("United Arab Emirates", "AE", "AED"), UnitedKingdom(), UnitedStates(), Other())}
