"""Checks of short positions, options, bonds and other currencies in the risk tools and the tax estimate, on made-up numbers.
Run with: python -m unittest tests.test_risk_positions"""
import unittest
from datetime import date, timedelta
from types import SimpleNamespace
from unittest import mock
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.portfolio import montecarlo
from backend.portfolio.positions import Bond, Money
from backend.portfolio.risk import portfolio_risk
from backend.portfolio.risk import risk_positions as rp
from backend.portfolio.risk import stress
from backend.portfolio.risk import value_at_risk
from backend.portfolio.tax import tax
from backend.portfolio.tax.tax_countries import COUNTRIES
from backend.portfolio.tax.tax_others import Others

DAYS = pd.bdate_range(end="2026-12-18", periods=1300)
dice = np.random.default_rng(5)
MARKET = dice.normal(0.0004, 0.01, len(DAYS))
ABC = 1.5 * MARKET + dice.normal(0, 0.01, len(DAYS))
SHARE = {"symbol": "ABC", "value": 5000.0}


def past(symbols, *_, **__):
    """In place of the real daily returns. A stock called NONE has no prices."""
    table = pd.DataFrame({"SPY": MARKET, **{s: ABC for s in symbols if s != "NONE"}}, DAYS)
    table.attrs["first_close"] = DAYS[0] - timedelta(days=1)
    return table, {s: "it has no prices" for s in symbols if s == "NONE"}, None


def option(kind="call", contracts=1, price=8.0, stock=100.0, strike=100.0, days=90, symbol="ABC", dollar=1.0):
    return rp.option_row({"name": f"{symbol} {kind}", "symbol": symbol, "kind": kind, "strike": strike, "contracts": contracts, "over": False, "days": days,
                          "stock": stock * dollar, "price": price * dollar, "value": price * dollar * contracts * 100}, dollar)


def short(value=-2000.0, of="ABC"):
    return {"symbol": f"{of} short", "kind": rp.SHORT, "of": of, "value": value, "worth": value, "units": -20}


def curves(levels):
    """A flat curve at each of the levels, one a day."""
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range(end="2026-12-18", periods=len(levels))]
    return {"us": {"days": days, "values": {"2": list(levels), "10": list(levels)}}}


def bond(price=100.0, kind="treasury", coupon=4.0, currency="USD", history=None, spread=(), value=1000.0):
    again = date.today()
    row = {"name": "A bond", "currency": currency, "value": value, "face": 1000, "maturity": again.replace(year=again.year + 9, day=1).isoformat(), "coupon": coupon, "price": price, "kind": kind}
    return rp.bond_row(row, "A bond", history or curves([4.0, 4.0, 4.1]), list(spread))


class Rows(unittest.TestCase):
    def test_an_option_counts_as_the_shares_it_moves_like(self):
        call, put, sold = option(), option("put"), option(contracts=-2)
        self.assertTrue(0.5 < call["value"] / 10000 < 0.62)
        self.assertTrue(-0.5 < put["value"] / 10000 < -0.35)
        self.assertAlmostEqual(sold["value"], -2 * call["value"], 4)
        self.assertAlmostEqual(option(dollar=1.4)["value"], 1.4 * call["value"], 4)

    def test_no_option_loses_more_than_it_is_worth(self):
        for row in (option(), option("put"), option(price=0.02, strike=200)):
            moves = np.linspace(-0.99, 3, 50)
            self.assertTrue((rp.option_gain(row, moves) >= -row["worth"] - 1e-6).all())
        self.assertAlmostEqual(float(rp.option_gain(option(), 0.0)), 0, 6)
        self.assertAlmostEqual(float(rp.option_gain(option(), -0.95)), -800, 0)
        # Sold: the money you got is the most to gain, and a doubled stock costs about 100 a share less what the buyer paid
        self.assertAlmostEqual(float(rp.option_gain(option(contracts=-1), -0.95)), 800, 0)
        self.assertTrue(-9400 < float(rp.option_gain(option(contracts=-1), 1.0)) < -9200)

    def test_a_small_move_is_about_its_delta_and_time_costs_the_buyer(self):
        row = option()
        self.assertAlmostEqual(float(rp.option_gain(row, 0.002)) / 0.002 / row["value"], 1, 1)
        self.assertLess(float(rp.option_gain(row, 0.0, 0.0, 21)), -50)

    def test_an_option_that_ended_is_left_out(self):
        self.assertIsNone(rp.option_row({"over": True, "stock": 100}, 1))


class Bonds(unittest.TestCase):
    def test_a_rise_in_yields_costs_about_the_duration(self):
        row = bond()
        moved = rp.bond_returns(row, pd.DatetimeIndex(row["curves"]["us"]["days"]))
        self.assertAlmostEqual(moved.iloc[1], row["yield"] / 100 / 252)
        self.assertAlmostEqual(moved.iloc[2] - moved.iloc[1], -row["duration"] * 0.001, 4)

    def test_only_a_company_bond_moves_with_the_extra_yield(self):
        flat = curves([4.0, 4.0])
        days = flat["us"]["days"]
        spread = [[days[0], 2.0], [days[1], 3.0]]    # half as much again
        safe, risky = (bond(70.0, kind, history=flat, spread=spread) for kind in ("treasury", "corporate"))
        self.assertEqual(rp.bond_shock(safe, *days), (0.0, False))
        lost, guessed = rp.bond_shock(risky, *days)
        self.assertFalse(guessed)
        self.assertAlmostEqual(lost, -risky["duration"] * risky["extra"] / 200, 1)
        self.assertLess(lost, -0.1)

    def test_a_large_shock_is_priced_in_full(self):
        history = curves([4.0, 7.0])
        row = bond(history=history)
        lost, _ = rp.bond_shock(row, *history["us"]["days"])
        self.assertTrue(-row["duration"] * 0.03 < lost < -row["duration"] * 0.03 * 0.8)

    def test_without_past_yields_it_only_moves_with_its_currency(self):
        row = bond(history={"ca": curves([4.0])["us"]})
        self.assertEqual(rp.bond_shock(row, "2020-01-01", "2020-02-01"), (0.0, True))
        self.assertEqual(rp.bond_returns(row, DAYS).abs().sum(), 0)
        self.assertIn("counts as not moving", rp.described([row])["notes"][-1])


@patch("backend.portfolio.risk.portfolio_risk.past_returns", past)
class Account(unittest.TestCase):
    def test_parts_are_of_the_whole_account_and_a_short_is_negative(self):
        _, weights, *_ = portfolio_risk.todays_mix([SHARE, short()], 10000)
        self.assertEqual(weights.to_dict(), {"ABC": 0.5, "ABC short": -0.2})

    def test_a_short_of_your_own_stock_cancels_it(self):
        hedged = value_at_risk.Mix([SHARE, short(-5000.0)], 10000).over(1)
        self.assertAlmostEqual(hedged.abs().max(), 0)

    def test_only_shares_count_as_before(self):
        plain = value_at_risk.Mix([SHARE], 10000)
        self.assertIsNone(plain.about)
        np.testing.assert_allclose(plain.over(1), ABC / 2)

    def test_a_bought_option_costs_at_most_its_price_and_a_sold_one_more_than_its_delta(self):
        bought, sold = option(price=2.0, strike=110), option(price=2.0, strike=110, contracts=-1)
        for h in (bought, sold):
            h["found"] = value_at_risk.Mix([h], 1000).over(21)
        self.assertGreaterEqual(bought["found"].min(), -0.2 - 1e-9)
        # The model's price stays above nothing, so both sides mirror each other
        self.assertAlmostEqual(sold["found"].min(), -bought["found"].max())
        self.assertLess(sold["found"].min(), sold["value"] / 1000 * pd.Series(ABC).rolling(21).sum().max())

    def test_a_stock_without_prices_moves_like_the_market_and_the_page_says_so(self):
        mix = value_at_risk.Mix([SHARE, short(of="NONE")], 10000)
        np.testing.assert_allclose(mix.returns["NONE short"], MARKET)
        self.assertIn("S&P 500", mix.about["notes"][-1])

    def test_an_account_without_money_gets_an_answer(self):
        with self.assertRaises(HTTPException):
            value_at_risk.Mix([short()], -5)

    def test_every_figure_of_value_at_risk_with_everything_in_it(self):
        found = value_at_risk.measure([SHARE, short(), option(), option("put", -1), bond()], 10000, 0.95, 21)
        self.assertEqual(found["others"]["kinds"], ["short positions", "options", "bonds"])
        self.assertGreaterEqual(found["shortfall"], found["var"])
        self.assertGreater(found["var"], 0)


class Stress(unittest.TestCase):
    def crash(self, *holdings):
        flat = pd.Series([100.0, 50.0], pd.DatetimeIndex(["2020-02-19", "2020-03-23"]))
        with patch.object(stress, "CRASHES", [("Crash", "2020-02-19", "2020-03-23")]):
            return stress.replay(holdings, 10000, {"ABC": flat}, flat, {"ABC": (1.0, True)}, rates={"USD": flat * 0 + 1})[0]

    def test_a_halved_stock_by_hand(self):
        self.assertEqual(self.crash(SHARE, short())["amount"], -1500)
        self.assertAlmostEqual(self.crash(option())["amount"], -800, 0)
        sold_put = self.crash(option("put", -1, 7.0))
        self.assertAlmostEqual(sold_put["amount"], -4300, 4)    # 50 a share at the end, less the 7 it was worth
        self.assertFalse(sold_put["estimated"])

    def test_money_in_another_currency_moves_with_its_rate(self):
        level = pd.Series([1.0, 0.9], pd.DatetimeIndex(["2020-02-19", "2020-03-23"]))
        cash = {"symbol": "Yen cash", "kind": rp.MONEY, "currency": "JPY", "value": 1000.0, "worth": 1000.0}
        gained, guessed = stress.other_change(cash, "2020-02-19", "2020-03-23", -0.5, {}, {}, {"JPY": level})
        self.assertAlmostEqual(gained, -100)
        self.assertFalse(guessed)


@patch("backend.portfolio.montecarlo.past_returns", past)
@patch("backend.portfolio.montecarlo.treasury_yield", lambda: (0.04, "2026-01-02"))
class Simulation(unittest.TestCase):
    def test_an_account_of_only_bonds_earns_their_yield(self):
        row = bond()
        found = montecarlo.forecast([row], 1000.0, 2000, 5, 0)
        self.assertAlmostEqual(found["cases"]["ordinary"]["average"], row["yield"] / 100, 6)
        self.assertEqual((found["in_stocks"], found["others"]["kinds"]), (0, ["bonds"]))

    def test_a_short_lowers_the_expected_return(self):
        with_short, without = (montecarlo.forecast(rows, 10000.0, 20000, 5, 0)["cases"]["ordinary"]["average"] for rows in ([SHARE, short()], [SHARE]))
        self.assertLess(with_short, without)


APPLE, NOTE = Bond("A1", "Apple 5% 2036", "USD"), Bond("T1", "Treasury 4% 2036", "USD")
PEOPLE = {"CA": {"income": 80000, "choice": "ON"}, "US": {"income": 90000, "choice": "single", "state": 5}, "GB": {"income": 30000}, "DE": {"income": 0, "choice": "single"},
          "AU": {"income": 80000}, "IN": {"income": 3000000}, "SG": {"income": 0}, "XX": {"income": 0, "gains_rate": 10, "dividends_rate": 20, "us_rate": 0}}


def book(bonds=(), coupons=(), repaid=(), money=()):
    """bonds: (date, key, side, face, clean price, built-up interest in %)"""
    keys = {b[1] for b in bonds}
    rows = [{"bond": k.id, "ts": f"{day}T15:00:00", "side": side, "face": face, "price": price, "accrued": built, "value": face * (price + built) / 100,
             "details": {"kind": "treasury" if k is NOTE else "corporate"}} for day, k, side, face, price, built in bonds]
    return Others(SimpleNamespace(empty=False, first="2026-01-05", currency_trades=list(money), series_of={k: None for k in keys}, bond_rows=rows,
                                  repaid=[{"date": d, "key": k, "face": f, "amount": a} for d, k, f, a in repaid],
                                  interest=[{"date": d, "key": k, "amount": a} for d, k, a in coupons]))


def year_of(code, others, trades=(), dividends=(), year=2026):
    sold, years = tax.outcome(COUNTRIES[code], PEOPLE[code], list(trades), list(dividends), [("2026-01-01", 1.0)], "2026-12-23", others)
    return sold, next(y for y in years if y["year"] == year)


BOUGHT = ("2026-02-02", APPLE, "buy", 10000, 90, 2)
SOLD = ("2026-08-03", APPLE, "sell", 5000, 100, 1)
YEN = [("2026-02-02", Money("JPY"), "buy", 100000, 0.010), ("2026-08-03", Money("JPY"), "sell", 100000, 0.015)]    # a gain of 500


class Taxes(unittest.TestCase):
    def test_built_up_interest_is_interest_and_not_a_gain(self):
        sold, found = year_of("CA", book([BOUGHT, SOLD], [("2026-06-01", APPLE, 250.0)]))
        self.assertAlmostEqual(sold[0]["gain"], 500)              # 5,000 at 100 that cost 90
        self.assertAlmostEqual(found["interest"], 250 - 200 + 50)    # the coupon, less what you paid the seller, and what the buyer paid you

    def test_a_bond_that_is_paid_back_counts_as_sold_at_100(self):
        sold, _ = year_of("CA", book([BOUGHT], repaid=[("2026-12-01", APPLE, 10000, 10000.0)]))
        self.assertAlmostEqual(sold[0]["gain"], 1000)

    def test_canada_leaves_out_200_of_the_net_currency_result(self):
        _, found = year_of("CA", book(money=YEN))
        self.assertAlmostEqual(found["taxable"], 150)    # half of 500 - 200
        self.assertAlmostEqual(found["gains"], 500)
        lost = [(*YEN[0][:4], 0.015), (*YEN[1][:4], 0.014)]    # a loss of 100 is all within the 200
        self.assertAlmostEqual(year_of("CA", book(money=lost))[1]["losses_left"], 0)

    def test_the_us_taxes_currency_as_income_and_states_leave_treasuries_out(self):
        self.assertAlmostEqual(year_of("US", book(money=YEN))[1]["income_tax"], 500 * 0.27)    # 22% and the state's 5%
        coupon = lambda key: year_of("US", book([("2026-02-02", key, "buy", 10000, 100, 0)], [("2026-06-01", key, 1000.0)]))[1]["income_tax"]
        self.assertAlmostEqual(coupon(APPLE), 270)
        self.assertAlmostEqual(coupon(NOTE), 220)

    def test_the_uk_leaves_1000_of_interest_and_all_currency_out(self):
        _, found = year_of("GB", book([("2026-05-04", APPLE, "buy", 90000, 100, 0)], [("2026-06-01", APPLE, 1500.0)], money=[("2026-05-04", *YEN[0][1:]), YEN[1]]))
        self.assertAlmostEqual(found["income_tax"], 100)    # 20% of the 500 above it
        self.assertEqual((found["gains"], found["gains_tax"], found["sales"]), (0, 0, 1))

    def test_australia_counts_both_as_income(self):
        _, found = year_of("AU", book([("2026-07-02", *BOUGHT[1:]), SOLD], money=[("2026-07-02", *YEN[0][1:]), YEN[1]]))
        self.assertAlmostEqual(found["as_income"], 1000)
        self.assertAlmostEqual(found["income_tax"], 1000 * 0.32)    # 30% and the Medicare levy. The 50 of interest is less than you paid the seller
        self.assertEqual(found["gains_tax"], 0)

    def test_germany_uses_a_loss_on_bonds_against_dividends(self):
        lost = [BOUGHT[:4] + (100, 0), SOLD[:4] + (60, 0)]    # a loss of 2,000
        dividends = [{"date": "2026-06-01", "amount": 4000.0}]
        found = [year_of("DE", o, dividends=dividends)[1] for o in (None, book(lost))]
        self.assertAlmostEqual(found[0]["dividend_tax"], (750 - 600) * 1.055 + 600)    # 25% of 3,000, and the US keeps 600 of it
        self.assertAlmostEqual(found[1]["dividend_tax"], 600)       # 25% of 1,000 is less than the US kept
        self.assertAlmostEqual(year_of("DE", book(lost))[1]["losses_left"], 2000)

    def test_the_other_countries(self):
        both = book([BOUGHT, SOLD], [("2026-06-01", APPLE, 250.0)], money=YEN)
        self.assertEqual(year_of("SG", both)[1]["tax"], 0)
        self.assertAlmostEqual(year_of("XX", both)[1]["tax"], 1000 * 0.10 + 100 * 0.20)
        sold, _ = year_of("IN", book([("2022-05-02", *BOUGHT[1:]), SOLD]))
        self.assertEqual((sold[0]["short"], sold[0]["long"]), (500, 0))    # short-term, even after four years

    def test_your_own_currency_has_no_gain(self):
        self.assertEqual(year_of("US", book(money=[(d, Money("USD"), *rest) for d, _, *rest in YEN]))[0], [])


if __name__ == "__main__":
    unittest.main()
