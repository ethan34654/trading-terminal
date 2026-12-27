"""Checks of the finance models against known answers and made-up data. Run with: python -m unittest tests.test_finance_models"""
import unittest
from unittest import mock

import numpy as np
import pandas as pd

from backend.forecast.forecast_models import bayes, factors, kalman, options, tail, var
from backend.forecast.forecast_models.base import RANGE_Z
from tests.test_forecast import made_up_prices


class BlackScholes(unittest.TestCase):
    # The example in Hull's Options, Futures, and Other Derivatives
    KNOWN = dict(stock=42, strike=40, years=0.5, rate=0.10, volatility=0.20)

    def test_a_textbook_price(self):
        self.assertAlmostEqual(options.option_price("call", **self.KNOWN), 4.76, 2)    # without dividends, using it early adds nothing
        self.assertAlmostEqual(options.option_price("put", **self.KNOWN, early=False), 0.81, 2)

    def test_using_it_early_matches_a_plain_tree(self):
        """Cox, Ross and Rubinstein's tree with many steps, the average of an even and an odd number of them."""
        def plain(sign, stock, strike, years, rate, volatility, dividend, steps):
            dt = years / steps
            up = np.exp(volatility * dt ** 0.5)
            part = (np.exp((rate - dividend) * dt) - 1 / up) / (up - 1 / up)
            prices = stock * up ** np.arange(-steps, steps + 1, 2.0)
            worth = np.maximum(sign * (prices - strike), 0)
            for _ in range(steps):
                prices = prices[1:] / up
                worth = np.maximum(np.exp(-rate * dt) * (part * worth[1:] + (1 - part) * worth[:-1]), sign * (prices - strike))
            return worth[0]
        for kind, strike, years, volatility, dividend in (("put", 100, 1, 0.25, 0), ("put", 120, 30 / 365, 0.25, 0), ("put", 85, 0.5, 0.6, 0.02), ("call", 90, 1, 0.3, 0.05), ("call", 110, 2, 0.2, 0.03)):
            known = 1 if kind == "call" else -1, 100, strike, years, 0.05, volatility, dividend
            self.assertAlmostEqual(options.option_price(kind, *known[1:]), (plain(*known, 1500) + plain(*known, 1501)) / 2, delta=0.003)

    def test_never_below_what_using_it_now_gives(self):
        prices = options.option_price("put", np.linspace(40, 160, 25), 100, 0.4, 0.05, 0.3)
        self.assertTrue((prices >= np.maximum(100 - np.linspace(40, 160, 25), 0)).all())
        self.assertAlmostEqual(options.option_price("put", 60, 100, 0.4, 0.05, 0.3), 40)

    def test_greeks_match_small_changes(self):
        for kind in ("call", "put"):
            known = {**self.KNOWN, "dividend": 0.03}
            found = options.greeks(kind, **known)

            def change(name, step):
                return (options.option_price(kind, **{**known, name: known[name] + step}) - options.option_price(kind, **{**known, name: known[name] - step})) / 2
            self.assertAlmostEqual(found["delta"], change("stock", 0.3) / 0.3, delta=0.001)
            self.assertAlmostEqual(found["vega"], change("volatility", 1e-3) / 1e-1, 3)
            self.assertAlmostEqual(found["theta"], -change("years", 1e-3) / 1e-3 / 365, 4)
            self.assertAlmostEqual(found["rho"], change("rate", 1e-3) / 1e-1, 3)
            up, down = (options.greeks(kind, **{**known, "stock": 42 + s})["delta"] for s in (0.01, -0.01))
            self.assertAlmostEqual(found["gamma"], (up - down) / 0.02, 2)

    def test_implied_volatility_finds_the_way_back(self):
        for kind in ("call", "put"):
            price = options.option_price(kind, 100, 110, 0.3, 0.04, 0.37, 0.01)
            self.assertAlmostEqual(options.implied_volatility(kind, price, 100, 110, 0.3, 0.04, 0.01), 0.37, 6)
        self.assertIsNone(options.implied_volatility("call", 5, 100, 80, 0.3, 0.04))    # below what using it now would give
        self.assertIsNone(options.implied_volatility("call", 101, 100, 80, 0.3, 0.04))
        self.assertIsNone(options.implied_volatility("put", 20, 100, 120, 0.1, 0.04))    # exactly what using it now gives


class Factors(unittest.TestCase):
    def test_reading_the_file(self):
        text = "This file was made with data\n\n,Mkt-RF,SMB,HML,RF\n19260701,    0.09,   -0.25,   -0.27,    0.01\n19260702,   -99.99,   -0.33,   -0.06,    0.01\n19260706,0.17,0.30,-0.39,0.01\n\nCopyright 2026"
        table = factors.read_factors(text, factors.COLUMNS["3"])
        self.assertEqual(len(table), 2)
        self.assertAlmostEqual(table.loc["1926-07-06", "Value"], -0.0039)

    def test_it_finds_the_loads_and_the_parts_add_up(self):
        dice, days = np.random.default_rng(1), pd.bdate_range("2015-01-01", periods=1500)
        table = pd.DataFrame(dice.normal(0.0003, 0.01, (1500, 5)), days, factors.COLUMNS["5"]).assign(Safe=0.0001)
        returns = table.Safe + 1.2 * table.Market - 0.5 * table.Size + 0.4 * table.Value + dice.normal(0, 0.005, 1500)
        prices = pd.DataFrame({"Close": 100 * (1 + returns).cumprod()})
        load = lambda s: prices if s == "X" else pd.DataFrame({"Close": 4.0}, days)
        with mock.patch.object(factors, "load_factors", return_value=table):
            found = factors.FamaFrench().run(load, {"symbols": ["X"], "years": "5", "count": "5"})
        loads, drivers = (t["rows"][0] for t in found["tables"])
        for text, real in zip(loads[1:4], (1.2, -0.5, 0.4)):
            self.assertAlmostEqual(float(text), real, delta=0.05)
        self.assertIn("large companies and cheap value stocks", found["headline"])
        average, *pieces = (float(text.split("%")[0]) for text in drivers[1:])
        self.assertAlmostEqual(average, sum(pieces), delta=0.4)    # each is rounded to 0.1

    def test_capm(self):
        market = made_up_prices(seed=2)
        doubled = pd.DataFrame({"Close": 100 * (1 + 2 * market.Close.pct_change().fillna(0)).cumprod()})
        load = lambda s: {"SPY": market, "X": doubled}.get(s, market.assign(Close=0.0 if s == "^IRX" else 4.0))
        row = factors.Capm().run(load, {"symbols": ["X"], "years": "2", "premium": 5})["tables"][0]["rows"][0]
        self.assertEqual((row[1], row[3]), ("2.00", "14.0%"))
        with self.assertRaises(ValueError):
            factors.returns_of(lambda s: market.iloc[600:], ["X"], 4, market.index)    # too new


class Kalman(unittest.TestCase):
    def test_range_matches_simulated_futures(self):
        # The variance by formula against many simulated futures with the same settings
        keep, ratio, steps, dice = 0.97, 0.01, 30, np.random.default_rng(1)
        returns = dice.normal(0.0005, 0.01, 1000)
        past = mock.Mock(returns=returns)
        found = kalman.Kalman().forecast((keep, ratio), past, steps)
        state, unsure, noise, average, _ = kalman.hidden_drift(returns, keep, ratio)
        drift = state + dice.normal(0, np.sqrt(unsure * noise), 40000)
        total = np.zeros(40000)
        for _ in range(steps):
            total += average + drift + dice.normal(0, np.sqrt(noise), 40000)
            drift = keep * drift + dice.normal(0, np.sqrt(ratio * noise), 40000)
        self.assertAlmostEqual((found.high[-1] - found.center[-1]) / RANGE_Z, total.std(), delta=0.02 * total.std())
        self.assertAlmostEqual(found.center[-1], total.mean(), delta=0.03 * total.std())

    def test_trend_follows_a_steady_rise_and_never_looks_ahead(self):
        rise = np.arange(600) * 0.002
        self.assertAlmostEqual(kalman.follow_trend(rise, 30)[-1, 1], 0.002, 5)
        logs = np.log(made_up_prices().Close.to_numpy())
        np.testing.assert_array_equal(kalman.follow_trend(logs, 30)[:700], kalman.follow_trend(logs[:700], 30))

    def test_chance_slope(self):
        dice = np.random.default_rng(1)
        slopes = [kalman.follow_trend(np.cumsum(dice.normal(0, 0.01, 400)), 10)[-1, 1] for _ in range(400)]
        self.assertAlmostEqual(kalman.chance_slope(0.01, 10), np.std(slopes), delta=0.12 * np.std(slopes))

    def test_beta_follows_a_change(self):
        dice = np.random.default_rng(1)
        market = dice.normal(0, 0.01, 1500)
        stock = np.where(np.arange(1500) < 750, 0.5, 1.5) * market + dice.normal(0, 0.005, 1500)
        found = kalman.moving_beta(stock, market)
        self.assertAlmostEqual(found[740], 0.5, delta=0.25)
        self.assertAlmostEqual(found[-1], 1.5, delta=0.25)


class Bayes(unittest.TestCase):
    def test_a_sure_belief_stays_and_an_unsure_one_follows_the_data(self):
        returns = np.random.default_rng(1).normal(0.001, 0.01, 1000)
        self.assertAlmostEqual(bayes.update(returns, 0.0, 1e-9)[0][-1], 0, 6)
        self.assertAlmostEqual(bayes.update(returns, 0.0, 10)[0][-1], returns.mean(), 6)

    def test_the_chances_add_up(self):
        found = bayes.BayesReport().run(lambda s: made_up_prices(), {"symbol": "X", "belief": 8, "unsure": 10, "years": "2", "ahead": "252"})
        for column in (1, 2):
            self.assertAlmostEqual(sum(float(row[column][:-1]) for row in found["tables"][0]["rows"]), 100, delta=4)


class Together(unittest.TestCase):
    def setUp(self):
        dice = np.random.default_rng(1)
        self.data = dice.normal(0, 0.01, (1500, 2))
        for row in range(1, 1500):
            self.data[row, 0] += 0.5 * self.data[row - 1, 1]    # the second leads the first, and not the other way around

    def test_it_finds_who_leads(self):
        self.assertEqual(var.choose_lags(self.data, 4), 1)
        self.assertAlmostEqual(var.fit_var(self.data, 1)[1][0][0, 1], 0.5, delta=0.08)
        self.assertLess(var.helps(self.data, 1, 0, 1), 1e-6)
        self.assertGreater(var.helps(self.data, 1, 1, 0), 0.01)

    def test_forecast_matches_statsmodels(self):
        from statsmodels.tsa.api import VAR
        for lags in (0, 1, 2):
            centers, spreads = var.predict(var.fit_var(self.data, lags), self.data, 6)
            if lags:
                theirs = VAR(self.data).fit(lags)
                np.testing.assert_allclose(np.diff(centers, axis=0, prepend=0), theirs.forecast(self.data[-lags:], 6), atol=1e-10)
                np.testing.assert_allclose(spreads[0], np.sqrt(np.diag(theirs.sigma_u)))
            else:
                np.testing.assert_allclose(centers[-1], 6 * self.data.mean(axis=0))
        # The range of the total change, against simulated futures
        constant, (matrix,), surprises, _ = var.fit_var(self.data, 1)
        dice, now, total = np.random.default_rng(2), np.tile(self.data[-1], (40000, 1)), 0
        for _ in range(6):
            now = constant + now @ matrix.T + dice.multivariate_normal([0, 0], surprises, 40000)
            total = total + now
        np.testing.assert_allclose(var.predict(var.fit_var(self.data, 1), self.data, 6)[1][-1], total.std(axis=0), rtol=0.02)

    def test_tool(self):
        tables = {s: made_up_prices(seed=n) for n, s in enumerate(["X", *var.GROUPS["world"]])}
        found = var.VarReport().run(tables.__getitem__, {"symbol": "X", "group": "world", "years": "5", "weeks": "4"})
        self.assertEqual([len(t["rows"]) for t in found["tables"]], [5, 5, 5])
        self.assertEqual(len(var.VarReport().run(tables.__getitem__, {"symbol": "SPY", "group": "world", "years": "5", "weeks": "4"})["tables"][0]["rows"]), 4)


class Extremes(unittest.TestCase):
    def test_it_finds_the_shape(self):
        from scipy.stats import genpareto
        for shape in (-0.2, 0.05, 0.3):
            found = tail.fit_tail(genpareto.rvs(shape, scale=0.02, size=20000, random_state=1))
            self.assertAlmostEqual(found[0], shape, delta=0.03)
            self.assertAlmostEqual(found[1], 0.02, delta=0.001)

    def test_limits_of_a_known_distribution(self):
        from scipy.stats import t
        found = tail.Tail(0.01 * t.rvs(4, size=100000, random_state=1))
        self.assertAlmostEqual(found.loss(0.001), 0.01 * t.isf(0.001, 4), delta=0.004)
        self.assertAlmostEqual(found.loss(0.01), 0.01 * t.isf(0.01, 4), delta=0.001)

    def test_tool(self):
        values = {"symbol": "X", "years": "10", "amount": 1000}
        found = tail.TailRisk().run(lambda s: made_up_prices(), values)
        self.assertEqual({len(s["values"]) for s in found["charts"][0]["series"]}, {len(found["charts"][0]["dates"])})
        for prices in (made_up_prices(500), made_up_prices().assign(Close=1.0)):
            with self.assertRaises(ValueError):
                tail.TailRisk().run(lambda s: prices, values)


if __name__ == "__main__":
    unittest.main()
