# Offline tests for prototype/funding_curve.py: the decided kinked
# HP funding curve (audit 2026-12-17 P0-2/M1, DECISIONS.md 21-22,
# wired in section 34) and divergence fee (G1/M8). Parameter
# consistency across params.json, this module, insurance.py and
# the documents is test_funding_parameters_ssot.py.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import funding_curve as fc  # noqa: E402


class TestKinkedFundingRate(unittest.TestCase):
    def test_wired_no_vestigial_flag_or_duplicated_band(self):
        # The curve is wired (economics_wiring.py); a flag
        # nothing read and a second copy of the old band were
        # removed rather than left to disagree again.
        self.assertFalse(hasattr(fc, "ENABLED_BY_DEFAULT"))
        self.assertFalse(hasattr(fc, "LIVE_STABILITY_MAX_BPS"))

    def test_audit_m1_knots_exact(self):
        self.assertEqual(fc.kinked_funding_rate_bps(0), 300)
        self.assertEqual(fc.kinked_funding_rate_bps(8_000), 300)
        self.assertEqual(fc.kinked_funding_rate_bps(9_500, fc.AUDIT_M1_KNOTS), 3_000)
        self.assertEqual(fc.kinked_funding_rate_bps(10_000, fc.AUDIT_M1_KNOTS), 5_000)

    def test_audit_m1_interpolation(self):
        # Halfway 80% -> 95%: 300 + (3000-300)/2 = 1650.
        self.assertEqual(fc.kinked_funding_rate_bps(8_750, fc.AUDIT_M1_KNOTS), 1_650)
        # Halfway 95% -> 100%: 3000 + (5000-3000)/2 = 4000.
        self.assertEqual(fc.kinked_funding_rate_bps(9_750, fc.AUDIT_M1_KNOTS), 4_000)

    def test_above_full_utilisation_caps_not_unbounded(self):
        self.assertEqual(fc.kinked_funding_rate_bps(12_000, fc.AUDIT_M1_KNOTS), 5_000)
        self.assertEqual(fc.kinked_funding_rate_bps(-500), 300)

    def test_monotone_non_decreasing(self):
        rates = [fc.kinked_funding_rate_bps(u)
                 for u in range(0, 10_001, 250)]
        self.assertEqual(rates, sorted(rates))

    def test_council_capped_knots(self):
        k = fc.COUNCIL_CAPPED_KNOTS
        self.assertEqual(fc.kinked_funding_rate_bps(8_000, k), 300)
        self.assertEqual(fc.kinked_funding_rate_bps(9_000, k), 750)
        self.assertEqual(fc.kinked_funding_rate_bps(10_000, k), 1_200)
        self.assertEqual(fc.kinked_funding_rate_bps(15_000, k), 1_200)

    def test_default_is_decided_capped_curve(self):
        # Regression (DECISIONS 21-22/25): the default used to be
        # the audit's rejected 30-50% segment, so a caller who
        # wired the obvious call would ship the rejected fee.
        self.assertEqual(fc.kinked_funding_rate_bps(10_000), 1_200)
        self.assertEqual(fc.kinked_funding_rate_bps(99_999), 1_200)
        self.assertFalse(fc.mint_paused_at_funding_cap(10_000))
        self.assertTrue(fc.mint_paused_at_funding_cap(10_001))
        with self.assertRaises(ValueError):
            fc.kinked_funding_rate_bps(True)

    def test_invalid_knots_rejected(self):
        with self.assertRaises(ValueError):
            fc.kinked_funding_rate_bps(5_000, ((100, 300), (10_000, 500)))
        with self.assertRaises(ValueError):
            fc.kinked_funding_rate_bps(5_000, ((0, 500), (10_000, 300)))
        with self.assertRaises(ValueError):
            fc.kinked_funding_rate_bps(5_000, ())
        with self.assertRaises(ValueError):
            fc.kinked_funding_rate_bps(50.0)


class TestFundingSplit(unittest.TestCase):
    def test_decided_split_and_conservation(self):
        hp, fund = fc.funding_split_bps(300)
        self.assertEqual((hp, fund), (240, 60))
        for rate in (0, 1, 101, 800, 1_200, 5_000):
            hp, fund = fc.funding_split_bps(rate)
            self.assertEqual(hp + fund, rate)
            self.assertEqual(fund, rate * 20 // 100)


class TestDynamicDivergenceFee(unittest.TestCase):
    def test_inside_threshold_band_is_free(self):
        self.assertEqual(fc.dynamic_divergence_fee_bps(0), 0)
        self.assertEqual(fc.dynamic_divergence_fee_bps(100), 0)
        self.assertEqual(fc.dynamic_divergence_fee_bps(-99), 0)

    def test_claws_back_excess_divergence(self):
        # -30% crash hour, 1h TWAP: divergence 1765 bps (DECISIONS
        # section 3); fee = 1765 - 100 = 1665 bps.
        self.assertEqual(fc.dynamic_divergence_fee_bps(1_765), 1_665)
        self.assertEqual(fc.dynamic_divergence_fee_bps(-1_765), 1_665)

    def test_cap_and_slope(self):
        self.assertEqual(fc.dynamic_divergence_fee_bps(9_000), 2_000)
        self.assertEqual(
            fc.dynamic_divergence_fee_bps(1_100, slope_percent=50), 500)

    def test_invalid_inputs_rejected(self):
        with self.assertRaises(ValueError):
            fc.dynamic_divergence_fee_bps(100.0)
        with self.assertRaises(ValueError):
            fc.dynamic_divergence_fee_bps(100, threshold_bps=-1)


if __name__ == "__main__":
    unittest.main()
