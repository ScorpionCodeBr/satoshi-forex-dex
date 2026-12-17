# Offline tests for the SFD vault payout properties (Phase 3
# preparation, ROADMAP.md): the whitepaper section 3.2 payout and
# cross-rate formulas checked against an independent exact-rational
# oracle (fractions.Fraction), never against a copy of the integer
# formulas in lifecycle.py. The full grid lives in
# scripts/verify_payout_properties.py; this wraps the same
# properties at a reduced grid plus the section 3.3 worked example
# as fixed vectors. Property verification over a grid is not a
# formal proof and not an independent audit.

import importlib.util
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import lifecycle  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "verify_payout_properties",
    Path(__file__).resolve().parents[2]
    / "scripts" / "verify_payout_properties.py")
verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify)

SATS = lifecycle.SATS_PER_BTC


class TestPayoutPropertiesReducedGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = verify.run_all(reduced=True)

    def test_no_property_fails(self):
        self.assertEqual(self.results.failures, [])

    def test_every_property_actually_ran(self):
        # A property that silently ran zero checks proves nothing.
        expected = {
            "constants", "collateral_floor",
            "floor_shortfall_lt_2_sats", "conservation",
            "monotonicity", "clamp_never_above_total",
            "clamp_at_floor", "peg_accuracy_sats",
            "peg_accuracy_value", "peg_clamped_shortfall",
            "hp_2x_return", "cet_price_cents", "cet_conservation",
            "cet_monotonicity", "cet_peg_accuracy",
            "cet_selection_outside_none", "cet_selection_inside",
            "cet_selection_nearest", "roll_trigger", "fee_floor",
            "cross_rate_identity", "cross_rate_peg_consistency",
        }
        for name in expected:
            self.assertGreater(self.results.counts.get(name, 0), 0,
                               f"property {name} ran no checks")

    def test_measured_worst_errors_within_spec_bounds(self):
        worst = self.results.worst
        # Round-half-up settlement: at most half a satoshi from the
        # exact spec claim M/P1 when unclamped.
        self.assertLessEqual(worst["peg_accuracy_sats"][0],
                             Fraction(1, 2))
        # Collateral floor: the exact claim at the 0.5x floor can
        # exceed the locked total by less than 2 sats, never more.
        self.assertLess(worst["floor_shortfall_lt_2_sats"][0], 2)
        # Nearest CET step: half a 50 bp step plus <1 bp of
        # integer-bps quantisation.
        self.assertLessEqual(worst["cet_selection_nearest"][0], 26)
        # HP 2x return error stays inside its sat-rounding bound.
        self.assertLessEqual(
            worst["hp_2x_return_frac_of_bound"][0], 1)


class TestWorkedExampleSection33(unittest.TestCase):
    """WHITEPAPER.md section 3.3: mint EUR 10,000 SATEUR at
    BTC/EUR EUR 83,333.33; user and HP lock 0.120000 BTC each.

    The paper prints BTC amounts to 6 decimal places, a display
    granularity of 100 sats, so a printed amount can sit up to
    50 sats from the exact value. The vectors therefore assert
    both: within 1 sat of the exact spec claim M/P1 (Fraction
    arithmetic), and within 50 sats of the amount printed in the
    paper.
    """

    P0 = 8_333_333        # EUR 83,333.33 in cents
    MINT = 1_000_000      # EUR 10,000 in cents
    # (P1 cents, paper user BTC, paper HP BTC, paper HP return)
    ROWS = [
        (7_500_000, "0.133333", "0.106667", Fraction(-20, 100)),
        (9_166_667, "0.109091", "0.130909", Fraction(20, 100)),
        (4_166_667, "0.240000", "0.000000", Fraction(-100, 100)),
        (16_666_667, "0.060000", "0.180000", Fraction(200, 100)),
    ]

    def test_collateral_matches_paper(self):
        coll = lifecycle.collateral_sats(self.P0, self.MINT)
        self.assertEqual(coll, 12_000_000)  # 0.120000 BTC per side

    def test_rows(self):
        total = 2 * lifecycle.collateral_sats(self.P0, self.MINT)
        for p1, paper_user, paper_hp, paper_return in self.ROWS:
            with self.subTest(p1=p1):
                user, hp = lifecycle.settle_sats(total, self.MINT, p1)
                exact_user = Fraction(self.MINT * SATS, p1)
                self.assertLessEqual(abs(user - exact_user), 1)
                self.assertLessEqual(
                    abs(hp - (total - exact_user)), 1)
                self.assertLessEqual(
                    abs(user - Fraction(paper_user) * SATS), 50)
                self.assertLessEqual(
                    abs(hp - Fraction(paper_hp) * SATS), 50)
                # HP return vs the paper's printed return: the
                # printed P1 is rounded to whole cents, so allow
                # the sat-rounding bound plus that cent rounding
                # (2 * 1 cent / P0 in return terms).
                hp_return = Fraction(hp * p1, SATS * self.MINT) - 1
                bound = (Fraction(5, 2) * p1 / (SATS * self.MINT)
                         + Fraction(2, self.P0))
                self.assertLessEqual(
                    abs(hp_return - paper_return), bound)


if __name__ == "__main__":
    unittest.main()
