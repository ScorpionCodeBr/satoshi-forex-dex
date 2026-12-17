# SOL-03 corrected redemption factor R_X: independent tests.
#
# The audited form R_new = R_old * (1 - U_value / S) under-covers
# when R_old < 1 (cut = R_old * U_value: 50 measured against a
# 100 deficit) and goes negative when U_value > S
# (test_audit_20261217_py.py::test_sol03_r_factor_divergence).
# Expected values below are hand-computed Fractions, never
# produced by calling the function under test.
#
# Unit convention used throughout: btc_price_units_per_btc =
# 100,000,000 units per BTC, so 1 sat is worth exactly 1 unit
# and uncovered_sats reads directly as uncovered value in
# units. One test uses a non-trivial price to pin the
# U * P / 10**8 conversion itself.

import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

from cap_ladder import (  # noqa: E402
    CapLadderError, corrected_redemption_factor)

PRICE = 100_000_000  # units per BTC: 1 sat == 1 unit exactly


def update(r_old, uncovered, supply, price=PRICE):
    return corrected_redemption_factor(
        r_old, uncovered, supply, price)


class TestCorrectedRFactor(unittest.TestCase):
    def test_measured_50_vs_100_now_cuts_100(self):
        # The audit's measured case: R_old = 1/2, S = 1000,
        # U_value = 100. Old form, by hand: R_new = 1/2 * 9/10
        # = 9/20, cut = 1000 * (1/2 - 9/20) = 50, not 100.
        # This assert is the regression witness: the key
        # assertion below fails under the old formula.
        r_old, supply, u_value = Fraction(1, 2), 1000, Fraction(100)
        old_r_new = r_old * (1 - u_value / supply)
        self.assertEqual(old_r_new, Fraction(9, 20))
        self.assertEqual(supply * (r_old - old_r_new), 50)
        self.assertNotEqual(supply * (r_old - old_r_new), u_value)
        # Corrected, by hand: R_new = 1/2 - 100/1000 = 2/5.
        got = update(r_old, 100, supply)
        self.assertEqual(got.r_new, Fraction(2, 5))
        self.assertEqual(got.liability_cut_units, 100)
        self.assertEqual(supply * (r_old - got.r_new), 100)
        self.assertEqual(got.uncovered_shortfall_units, 0)
        self.assertEqual(got.uncovered_value_units, 100)

    def test_uncovered_above_supply_clamps_and_exposes(self):
        # Old form: 1 * (1 - 2000/1000) = -1. Corrected: the
        # whole 1000 of liability is cut, R clamps at exactly
        # 0, and the other 1000 stays visible as shortfall.
        self.assertLess(Fraction(1) * (1 - Fraction(2000, 1000)), 0)
        got = update(1, 2000, 1000)
        self.assertEqual(got.r_new, 0)
        self.assertEqual(got.liability_cut_units, 1000)
        self.assertEqual(got.uncovered_shortfall_units, 1000)

    def test_shortfall_against_remaining_liability_not_supply(self):
        # R_old = 1/4, S = 1000: only 250 of liability remains,
        # so a 400 deficit (below S, above S * R_old) clamps R
        # to 0 with exactly 150 uncovered. The old form would
        # have reported R = 1/4 * 3/5 = 3/20 and hidden this.
        got = update(Fraction(1, 4), 400, 1000)
        self.assertEqual(got.r_new, 0)
        self.assertEqual(got.liability_cut_units, 250)
        self.assertEqual(got.uncovered_shortfall_units, 150)

    def test_exact_boundary_uncovered_equals_liability(self):
        # U_value = S * R_old exactly: R reaches 0, nothing
        # left over, no off-by-one in either direction.
        got = update(Fraction(3, 8), 375, 1000)
        self.assertEqual(got.r_new, 0)
        self.assertEqual(got.liability_cut_units, 375)
        self.assertEqual(got.uncovered_shortfall_units, 0)
        # One unit less: R = 3/8 - 374/1000 = 1/1000.
        got = update(Fraction(3, 8), 374, 1000)
        self.assertEqual(got.r_new, Fraction(1, 1000))
        self.assertEqual(got.uncovered_shortfall_units, 0)
        # One unit more: clamped, exactly 1 exposed.
        got = update(Fraction(3, 8), 376, 1000)
        self.assertEqual(got.r_new, 0)
        self.assertEqual(got.uncovered_shortfall_units, 1)

    def test_endpoints_and_zero_deficit(self):
        # R_old = 1, U = 250, S = 1000: R = 3/4 (old and
        # corrected forms agree only at R_old = 1).
        self.assertEqual(update(1, 250, 1000).r_new, Fraction(3, 4))
        # U = 0 never moves R, at any R.
        for r in (Fraction(0), Fraction(1, 3), Fraction(1)):
            got = update(r, 0, 999)
            self.assertEqual(got.r_new, r)
            self.assertEqual(got.liability_cut_units, 0)
            self.assertEqual(got.uncovered_shortfall_units, 0)
        # Terminal R_old = 0: nothing to absorb with, the full
        # deficit is exposed instead of erroring away. (The
        # divide-by-R_old correction is undefined here.)
        got = update(0, 77, 1000)
        self.assertEqual(got.r_new, 0)
        self.assertEqual(got.liability_cut_units, 0)
        self.assertEqual(got.uncovered_shortfall_units, 77)

    def test_price_conversion_exact(self):
        # U = 3 sats, P = 9,000,000 cents per BTC: U_value =
        # 27,000,000 / 10**8 = 27/100 cents, kept exact, never
        # floored to 0. S = 1 cent, R_old = 1: R = 73/100.
        got = update(1, 3, 1, price=9_000_000)
        self.assertEqual(got.uncovered_value_units, Fraction(27, 100))
        self.assertEqual(got.r_new, Fraction(73, 100))
        self.assertEqual(got.liability_cut_units, Fraction(27, 100))

    def test_repeated_haircuts_compose_exactly(self):
        # Two 100 deficits at S = 1000 from R = 1 must land
        # where one 200 deficit lands (4/5): the old form
        # decayed multiplicatively and never got there
        # (9/10 * 9/10 = 81/100, cutting 190, not 200).
        step1 = update(1, 100, 1000)
        self.assertEqual(step1.r_new, Fraction(9, 10))
        step2 = update(step1.r_new, 100, 1000)
        self.assertEqual(step2.r_new, Fraction(4, 5))
        self.assertEqual(update(1, 200, 1000).r_new, Fraction(4, 5))
        self.assertNotEqual(Fraction(9, 10) ** 2, Fraction(4, 5))

    def test_conservation_bounds_monotonicity_grid(self):
        # Exact grid; U_value recomputed from the source
        # definition U * P / 10**8 in the test, and the cut
        # cross-checked as S * (R_old - R_new), an independent
        # route to the same quantity.
        for supply in (1, 7, 1000, 999_999):
            for r_old in (Fraction(0), Fraction(1, 7),
                          Fraction(1, 2), Fraction(99, 100),
                          Fraction(1)):
                previous_r = None
                previous_shortfall = None
                for sats in (0, 1, 13, 250, 1000, 5_000, 2_000_000):
                    price = 37_000_001  # awkward on purpose
                    got = update(r_old, sats, supply, price=price)
                    u_value = Fraction(sats * price, 100_000_000)
                    self.assertEqual(got.uncovered_value_units, u_value)
                    self.assertEqual(
                        got.liability_cut_units
                        + got.uncovered_shortfall_units, u_value)
                    self.assertEqual(
                        supply * (r_old - got.r_new),
                        got.liability_cut_units)
                    self.assertTrue(0 <= got.r_new <= r_old)
                    self.assertGreaterEqual(
                        got.uncovered_shortfall_units, 0)
                    if u_value <= supply * r_old:
                        # Liability suffices: full cut, no residual.
                        self.assertEqual(got.liability_cut_units, u_value)
                        self.assertEqual(got.uncovered_shortfall_units, 0)
                    else:
                        self.assertEqual(got.r_new, 0)
                        self.assertEqual(
                            got.uncovered_shortfall_units,
                            u_value - supply * r_old)
                    if previous_r is not None:
                        # Bigger deficit: R never rises, shortfall
                        # never falls.
                        self.assertLessEqual(got.r_new, previous_r)
                        self.assertGreaterEqual(
                            got.uncovered_shortfall_units,
                            previous_shortfall)
                    previous_r = got.r_new
                    previous_shortfall = got.uncovered_shortfall_units

    def test_malformed_inputs_refused(self):
        bad = [
            (True, 1, 1000, PRICE),            # bool is not a factor
            (0.5, 1, 1000, PRICE),             # float, never exact
            ("1/2", 1, 1000, PRICE),
            (Fraction(-1, 100), 1, 1000, PRICE),
            (Fraction(101, 100), 1, 1000, PRICE),
            (2, 1, 1000, PRICE),
            (Fraction(1, 2), -1, 1000, PRICE),
            (Fraction(1, 2), True, 1000, PRICE),
            (Fraction(1, 2), 1.0, 1000, PRICE),
            (Fraction(1, 2), 1, 0, PRICE),     # no supply, no factor
            (Fraction(1, 2), 1, -1000, PRICE),
            (Fraction(1, 2), 1, True, PRICE),
            (Fraction(1, 2), 1, 1000.0, PRICE),
            (Fraction(1, 2), 1, 1000, 0),      # price must be positive
            (Fraction(1, 2), 1, 1000, -1),
            (Fraction(1, 2), 1, 1000, 1.5),
            (Fraction(1, 2), 1, 1000, True),
            (None, 1, 1000, PRICE),
        ]
        for args in bad:
            with self.assertRaises(CapLadderError, msg=repr(args)):
                corrected_redemption_factor(*args)

    def test_result_is_exact_and_frozen(self):
        got = update(Fraction(1, 3), 1, 7, price=37_000_001)
        for field in (got.r_new, got.uncovered_value_units,
                      got.liability_cut_units,
                      got.uncovered_shortfall_units):
            self.assertIsInstance(field, Fraction)
        with self.assertRaises(Exception):
            got.r_new = Fraction(1)


if __name__ == "__main__":
    unittest.main()
