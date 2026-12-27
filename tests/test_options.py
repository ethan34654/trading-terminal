"""Checks of the Options tab against known answers and made-up option prices. Run with: python -m unittest tests.test_options"""
import math
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.forecast.forecast_models.options import option_price
from backend.options import options

STOCK, VOLATILITY, RATE = 100.0, 0.3, 0.04
EXPIRY = "2030-03-01"
NOW = datetime(2030, 1, 30, 16, tzinfo=options.MARKET_TIME)


def made_up_chain(volatility=VOLATILITY, quoted=True, **about):
    """Options 5 dollars apart, each with a spread of 10 cents around its Black-Scholes price."""
    strikes, years = np.arange(60.0, 141.0, 5), 30 / 365

    def table(kind):
        prices = np.array([option_price(kind, STOCK, k, years, RATE, volatility) for k in strikes])
        return pd.DataFrame({"strike": strikes, "bid": (prices - 0.05).clip(0) * quoted, "ask": (prices + 0.05) * quoted, "lastPrice": prices, "volume": np.nan,
                             "openInterest": 5, "lastTradeDate": pd.Timestamp("2030-01-30", tz="UTC"), "contractSize": "REGULAR"})
    found = SimpleNamespace(calls=table("call"), puts=table("put"), underlying={"regularMarketPrice": STOCK, "regularMarketTime": NOW.timestamp(), "currency": "USD", **about})
    with mock.patch.object(options, "rate_for", return_value=RATE):
        return options.read_chain("X", EXPIRY, found, NOW)


def build(strategy, chain=None, **more):
    return options.build(chain or made_up_chain(), options.Ask(symbol="X", expiry=EXPIRY, strategy=strategy, **more))


class Chain(unittest.TestCase):
    def test_reading(self):
        chain = made_up_chain()
        self.assertAlmostEqual(chain["days"], 30)
        self.assertAlmostEqual(chain["volatility"], VOLATILITY, 3)
        row = next(r for r in chain["rows"] if r["strike"] == 105)
        self.assertAlmostEqual(row["put"]["volatility"], VOLATILITY, 3)
        self.assertIsNone(row["call"]["volume"])    # Yahoo's gaps don't become zeros
        self.assertEqual(row["call"]["open_interest"], 5)

    def test_without_quotes_the_last_trade_is_used(self):
        chain = made_up_chain(quoted=False)
        option = next(r for r in chain["rows"] if r["strike"] == 100)["call"]
        self.assertIsNone(option["bid"])
        self.assertFalse(option["quoted"])
        self.assertEqual(options.fill_price(option, -1, "market"), (option["last"], True))
        self.assertEqual(options.fill_price({**option, "ask": 9.0}, 1, "market"), (9.0, False))    # nobody bids, but it can be bought
        self.assertTrue(any("last trade" in w for w in build("covered_call", chain)["warnings"]))

    def test_other_currencies_and_missing_prices_are_refused(self):
        for about in ({"currency": "CAD"}, {"regularMarketPrice": None}):
            with self.assertRaises(HTTPException):
                made_up_chain(**about)

    def test_earnings_only_before_expiration(self):
        self.assertIsNone(made_up_chain(earningsTimestampStart=(NOW + timedelta(days=60)).timestamp())["earnings"])
        self.assertEqual(made_up_chain(earningsTimestampStart=(NOW + timedelta(days=10)).timestamp())["earnings"], "2030-02-09")

    def test_dates_and_cache(self):
        soon, later = ((datetime.now(options.MARKET_TIME) + timedelta(days=d)).strftime("%Y-%m-%d") for d in (7, 35))
        ticker = mock.Mock(options=("2020-01-03", soon, later))
        options.chains.clear(), options.expiries.clear()
        with mock.patch.object(options.yf, "Ticker", return_value=ticker), mock.patch.object(options, "read_chain", return_value={}):
            self.assertEqual([e["date"] for e in options.get_chain("X")["expiries"]], [soon, later])
            options.get_chain("X", later)
            ticker.option_chain.assert_called_once_with(later)
            with self.assertRaises(HTTPException):
                options.get_chain("X", "2020-01-03")
        options.chains.clear(), options.expiries.clear()


class Strategies(unittest.TestCase):
    def check(self, found, best, worst, even):
        for got, want in ((found["best"], best), (found["worst"], worst)):
            self.assertIsNone(got) if want is None else self.assertAlmostEqual(got, want)
        np.testing.assert_allclose(found["even"], even)

    def test_known_results(self):
        # Worked out by hand from the prices given
        self.check(build("covered_call", strikes=[105], prices=[None, 2]), 700, 9800, [98])
        self.check(build("cash_secured_put", strikes=[95], prices=[3]), 300, 9200, [92])
        self.check(build("protective_put", strikes=[95], prices=[None, 2]), None, 700, [102])
        self.check(build("bull_call_spread", strikes=[100, 110], prices=[5, 2]), 700, 300, [103])
        self.check(build("bear_put_spread", strikes=[90, 100], prices=[2, 5]), 700, 300, [97])
        self.check(build("iron_condor", strikes=[85, 90, 110, 115], prices=[1, 2, 2, 1]), 200, 300, [88, 112])
        self.check(build("iron_condor", strikes=[85, 90, 110, 115], prices=[1, 2, 2, 1], contracts=3), 600, 900, [88, 112])

    def test_limits_match_the_curve(self):
        for key in options.STRATEGIES:
            found = build(key)
            profits = [p for _, p, _ in found["curve"]]
            if found["best"] is not None:
                self.assertLessEqual(max(profits), found["best"] + 1e-6)
            self.assertGreaterEqual(min(profits), -found["worst"] - 1e-6)
            self.assertEqual(found["strikes"], sorted(set(found["strikes"])))

    def test_you_buy_at_the_ask_and_sell_at_the_bid(self):
        market, middle = (build("bull_call_spread", strikes=[100, 110], fill=fill)["cost"] for fill in ("market", "middle"))
        self.assertAlmostEqual(market - middle, 10)

    def test_chance_matches_simulated_prices(self):
        years = 30 / 365
        ends = STOCK * np.exp((RATE - VOLATILITY ** 2 / 2) * years + VOLATILITY * math.sqrt(years) * np.random.default_rng(1).standard_normal(200_000))
        for key in options.STRATEGIES:
            found = build(key)
            won = np.mean([options.at_end(found["legs"], s) > 0 for s in ends[:20_000]])
            self.assertAlmostEqual(found["chance"], won, delta=0.012, msg=key)

    def test_value_before_the_end(self):
        now = next(p for p in build("bull_call_spread", fill="middle")["curve"] if p[0] == STOCK)
        self.assertAlmostEqual(now[2], 0, 2)    # bought and sold at the middle, nothing is gained yet
        for _, end, before in build("iron_condor", ahead=30)["curve"]:
            self.assertAlmostEqual(end, before, 4)

    def test_greeks_of_the_position_match_a_small_move(self):
        found, chain = build("covered_call"), made_up_chain()
        value = lambda s: options.before_end(found["legs"], s, chain["years"], RATE, 0) * 100
        self.assertAlmostEqual(found["greeks"]["delta"], (value(STOCK + 0.01) - value(STOCK - 0.01)) / 0.02, 3)

    def test_bad_input_is_refused(self):
        for more in ({"strikes": [110, 100]}, {"strikes": [100]}, {"strikes": [100, 101]}, {"prices": [1]}, {"prices": [-1, 1]}):
            with self.assertRaises(HTTPException, msg=str(more)):
                build("bull_call_spread", **more)

    def test_impossible_prices_are_pointed_out(self):
        self.assertTrue(any("never lose" in w for w in build("bull_call_spread", strikes=[100, 110], prices=[1, 2])["warnings"]))
        self.assertTrue(any("can't make a profit" in w for w in build("bull_call_spread", strikes=[100, 110], prices=[20, 2])["warnings"]))


class Calculator(unittest.TestCase):
    def test_against_the_textbook(self):
        # Hull's example: 42 and 40, half a year, 10% continuous, 20% volatility
        known = dict(kind="call", stock=42, strike=40, days=182.5, volatility=20, rate=math.expm1(0.1) * 100)
        found = options.calculate(options.Option(**known))
        self.assertAlmostEqual(found["price"], 4.76, 2)
        up, down = (options.calculate(options.Option(**{**known, "rate": math.expm1(0.1 + s) * 100}))["price"] for s in (1e-4, -1e-4))
        self.assertAlmostEqual(found["rho"], (up - down) / 0.02, 5)

    def test_curves_pass_through_the_input(self):
        option = options.Option(kind="put", stock=50, strike=55, days=1, volatility=80, rate=0)
        found = options.calculate(option)
        for name, curve in found["curves"].items():
            here = next(p for p in curve if p["x"] == getattr(option, name))
            self.assertAlmostEqual(here["price"], found["price"])
            self.assertTrue(all(math.isfinite(v) for p in curve for v in p.values()))

    def test_volatility_that_a_real_price_implies(self):
        known = {"kind": "put", "stock": 100, "strike": 95, "days": 60, "volatility": 42, "rate": 4, "dividend": 1}
        price = options.calculate(options.Option(**known))["price"]
        self.assertAlmostEqual(options.calculate(options.Option(**{**known, "volatility": 20, "real": price}))["implied"], 0.42, 5)
        self.assertIsNone(options.calculate(options.Option(**{**known, "real": 500}))["implied"])
        self.assertIsNone(options.calculate(options.Option(**known))["implied"])


if __name__ == "__main__":
    unittest.main()
