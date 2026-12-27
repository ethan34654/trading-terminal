"""Checks of the volatility surface against made-up options with a known volatility. Run with: python -m unittest tests.test_volatility_surface"""
import math
import unittest
from datetime import datetime, timedelta
from unittest import mock

import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.forecast.forecast_models.options import option_price
from backend.options import volatility_surface as surface

STOCK, RATE, DIVIDEND = 100.0, 0.04, 0.03
AT = datetime(2030, 1, 30, 16, tzinfo=surface.MARKET_TIME)


def smile(strike):
    return 0.3 - 0.2 * math.log(strike / STOCK)    # lower strikes have more


def chain(days=60, volatility=smile, quoted=True, told=DIVIDEND, strikes=np.arange(50.0, 151, 5), traded=AT, spread=0.02):
    """told: the dividend that Yahoo reports, which can be wrong."""
    years = days / 365

    def option(kind, strike):
        price = option_price(kind, STOCK, strike, years, RATE, volatility(strike), DIVIDEND)
        return {"bid": price - spread / 2 if quoted else None, "ask": price + spread / 2 if quoted else None, "price": price, "quoted": quoted, "traded": traded.isoformat(), "open_interest": 1, "volatility": None}
    return {"symbol": "X", "name": "X", "stock": STOCK, "at": AT.isoformat(), "open": False, "delay": 15, "expiry": (AT + timedelta(days=days)).date().isoformat(), "days": days, "years": years,
            "rate": RATE, "dividend": told, "earnings": None, "earnings_estimated": False, "rows": [{"strike": float(k), "call": option("call", k), "put": option("put", k)} for k in strikes]}


class Smile(unittest.TestCase):
    def test_finds_the_volatility_that_was_put_in(self):
        for told in (DIVIDEND, 0.0):    # calls and puts give the right answer even if the dividend doesn't
            found = surface.read_smile(chain(told=told))
            self.assertAlmostEqual(found["expected"], STOCK * math.exp((RATE - DIVIDEND) * 60 / 365), 4)
            for p in found["points"]:
                self.assertAlmostEqual(p["volatility"], smile(p["strike"]), 4)
                self.assertEqual(p["kind"], "call" if p["strike"] >= found["expected"] else "put")
            self.assertAlmostEqual(found["level"], 0.3, 2)

    def test_skew(self):
        self.assertLess(surface.read_smile(chain())["tilt"], -0.02)
        self.assertAlmostEqual(surface.read_smile(chain(volatility=lambda k: 0.3))["tilt"], 0, 5)
        self.assertGreater(surface.read_smile(chain(volatility=lambda k: 0.3 + 0.2 * math.log(k / STOCK)))["tilt"], 0.02)

    def test_skew_needs_strikes_that_far_out(self):
        found = surface.read_smile(chain(days=365, strikes=np.arange(94.0, 109, 2)))
        self.assertIsNone(found["put"])
        self.assertIsNone(found["tilt"])

    def test_wide_and_old_prices_are_left_out(self):
        self.assertIsNone(surface.read_smile(chain(spread=60)))
        self.assertFalse(surface.read_smile(chain(quoted=False))["quoted"])
        self.assertIsNone(surface.read_smile(chain(quoted=False, traded=AT - timedelta(days=1))))
        self.assertIsNone(surface.read_smile(chain(strikes=[100, 105, 110])))

    def test_an_old_price_does_not_move_the_expected_price(self):
        odd = chain()
        row = next(r for r in odd["rows"] if r["strike"] == 100)
        row["call"]["price"] += 3
        self.assertAlmostEqual(surface.read_smile(odd)["expected"], STOCK * math.exp((RATE - DIVIDEND) * 60 / 365), 1)


class Surface(unittest.TestCase):
    def test_dates(self):
        days = {f"d{n:03}": n for n in (1, 3, 8, 15, 29, 200, 900)}
        self.assertEqual(surface.pick_dates(days), ["d008", "d015", "d029", "d200", "d900"])
        self.assertEqual(surface.pick_dates({"a": 2}), [])

    def test_never_beyond_the_strikes_or_over_a_hole(self):
        points = [{"at": a, "volatility": v} for a, v in ((0.9, 0.4), (1.0, 0.3), (1.1, 0.2), (1.4, 0.2))]
        self.assertEqual(surface.across(points, [0.8, 0.9, 1.0, 1.25, 1.4, 1.5]), [None, 0.4, 0.3, None, 0.2, None])
        self.assertTrue(0.3 < surface.across(points, [0.95])[0] < 0.4)

    def test_between_two_dates(self):
        smiles = [{"days": 20, "level": 0.2}, {"days": 40, "level": 0.4}]
        self.assertAlmostEqual(surface.at_days(smiles, 30), math.sqrt((0.04 * 20 + 0.16 * 40) / 2 / 30))
        self.assertEqual(surface.at_days(smiles, 5), 0.2)
        self.assertEqual(surface.at_days(smiles[:1], 30), 0.2)

    def test_whole_answer(self):
        chains = {c["expiry"]: c for c in (chain(days=n) for n in (30, 90, 365))}
        broken = (AT + timedelta(days=180)).date().isoformat()

        def get(symbol, expiry):
            if expiry == broken:
                raise HTTPException(502, "no answer")
            return chains[expiry]
        closes = pd.DataFrame({"Close": 100 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, 0.25 / math.sqrt(252), 1200)))}, index=pd.bdate_range("2025-06-01", periods=1200))
        left = {**{d: c["days"] for d, c in chains.items()}, broken: 180}
        with mock.patch.multiple(surface, get_expiries=lambda *_: list(left), seconds_left=lambda d, now: left[d] * 86400, get_chain=get, load=lambda s: closes):
            found = surface.get_surface("X")
        self.assertEqual([len(found["smiles"]), found["missing"]], [3, 1])
        middle = found["places"].index(1)
        for row in found["surface"]:
            self.assertEqual(len(row), len(found["places"]))
            self.assertAlmostEqual(row[middle], 0.3, 3)
        real = found["real"]
        for w in real["windows"]:
            self.assertTrue(w["low"] <= w["usual"] <= w["high"])
            self.assertAlmostEqual(w["usual"], 0.25, delta=0.03)
        self.assertEqual(real["past"][-1][1], real["month"])

    def test_young_stock(self):
        self.assertIsNone(surface.real_volatility(pd.Series([1.0, 1.1, 1.2]), 0.3))


if __name__ == "__main__":
    unittest.main()
