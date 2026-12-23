"""Canadian income tax for one person: federal and provincial rates for 2026.

Sources, checked December 2026: the Canada Revenue Agency's rates and brackets for 2026 and its payroll formulas (T4127, July
2026), and KPMG's Tax Facts 2026-2027 for Quebec and the basic personal amounts. Manitoba's thresholds are the ones
in T4127 and Tax Facts, because the agency's page for individuals shows older ones.
"""
YEAR = 2026

# Each bracket as (income from, rate)
FEDERAL = [(0, .14), (58523, .205), (117045, .26), (181440, .29), (258482, .33)]
FEDERAL_BASIC = 16452, 14829, 181440, 258482    # the basic personal amount falls from the first to the second between these incomes
QUEBEC_ABATEMENT = .165                         # Quebec residents pay this much less federal tax, and more to Quebec
ONTARIO_SURTAX = [(5818, .20), (7446, .36)]     # on Ontario tax above these amounts, one on top of the other
MANITOBA_FADE = 200000, 400000                  # the basic personal amount shrinks to nothing between these incomes

# (name, basic personal amount, brackets)
PROVINCES = {
    "AB": ("Alberta", 22769, [(0, .08), (61200, .10), (154259, .12), (185111, .13), (246813, .14), (370220, .15)]),
    "BC": ("British Columbia", 13216, [(0, .056), (50363, .077), (100728, .105), (115648, .1229), (140430, .147), (190405, .168), (265545, .205)]),
    "MB": ("Manitoba", 15780, [(0, .108), (47000, .1275), (100000, .174)]),
    "NB": ("New Brunswick", 13664, [(0, .094), (52333, .14), (104666, .16), (193861, .195)]),
    "NL": ("Newfoundland and Labrador", 13094, [(0, .087), (44678, .145), (89354, .158), (159528, .178), (223340, .198), (285319, .208),
                                                (570638, .213), (1141275, .218)]),
    "NT": ("Northwest Territories", 18198, [(0, .059), (53003, .086), (106009, .122), (172346, .1405)]),
    "NS": ("Nova Scotia", 11932, [(0, .0879), (30995, .1495), (61991, .1667), (97417, .175), (157124, .21)]),
    "NU": ("Nunavut", 19659, [(0, .04), (55801, .07), (111602, .09), (181439, .115)]),
    "ON": ("Ontario", 12989, [(0, .0505), (53891, .0915), (107785, .1116), (150000, .1216), (220000, .1316)]),
    "PE": ("Prince Edward Island", 15000, [(0, .095), (33928, .1347), (65820, .166), (106890, .1762), (142520, .19), (200000, .20)]),
    "QC": ("Quebec", 18952, [(0, .14), (54345, .19), (108680, .24), (132245, .2575)]),
    "SK": ("Saskatchewan", 20381, [(0, .105), (54532, .125), (155805, .145)]),
    "YT": ("Yukon", None, [(0, .064), (58523, .09), (117045, .109), (181440, .128), (500000, .15)]),    # uses the federal basic amount
}


def by_bracket(income, brackets):
    return sum((min(income, end) - start) * rate
               for (start, rate), end in zip(brackets, [*(b[0] for b in brackets[1:]), float("inf")]) if income > start)


def between(income, start, end):
    """How far income is from start to end, from 0 to 1."""
    return min(max((income - start) / (end - start), 0), 1)


def income_tax(income, province):
    """A year's federal and provincial tax on a taxable income in Canadian dollars, with only the basic personal amount as a credit."""
    high, low, start, end = FEDERAL_BASIC
    federal_basic = high - (high - low) * between(income, start, end)
    federal = max(by_bracket(income, FEDERAL) - federal_basic * FEDERAL[0][1], 0)
    _, basic, brackets = PROVINCES[province]
    if province == "YT":
        basic = federal_basic
    elif province == "MB":
        basic *= 1 - between(income, *MANITOBA_FADE)
    local = max(by_bracket(income, brackets) - basic * brackets[0][1], 0)
    if province == "ON":
        local += sum(max(local - above, 0) * rate for above, rate in ONTARIO_SURTAX)
    elif province == "QC":
        federal *= 1 - QUEBEC_ABATEMENT
    return federal + local
