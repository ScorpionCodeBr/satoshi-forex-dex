# Offline tests for the SFD cadence-judge properties
# (Phase 3 preparation, ROADMAP.md): the re-centring
# cadence (DECISIONS.md sections 11/15: soft trigger
# clamp(50% of half-width, 15, 50) bps, hard override
# min(50, 75% of half-width), 24 h max centre age, 30 min
# minimum interval, fees guard, breaker stress rule), the
# insurance-claim cadence (section 16: 10,000 quote cents
# or 30 days) and the attributed-claim cadence (section
# 17: 100,000 sats or 30 days, 365-day unallocated-LP
# reminder, 5,000 quote cents for the re-centring keeper)
# checked as spec-level relations -- monotonicity, exact
# boundary flips, reason precedence, zero never due --
# never against a reimplementation of the judges. The full
# grid lives in scripts/verify_cadence_properties.py; this
# wraps the same properties at a reduced grid plus
# hand-computed fixed vectors. Property verification over
# a grid is not a formal proof and not an independent
# audit; the claim judges are advisory and gate nothing.

import importlib.util
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import attributed_claim_policy as attributed  # noqa: E402
import insurance_claim_policy as insurance  # noqa: E402
import recentre_policy as recentre  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "verify_cadence_properties",
    Path(__file__).resolve().parents[2]
    / "scripts" / "verify_cadence_properties.py")
verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify)

DAY = 86_400
MAX_UNCLAIMED = 30 * DAY            # 2,592,000, by hand
LP_MAX_UNCLAIMED = 365 * DAY        # 31,536,000, by hand


class TestCadencePropertiesReducedGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = verify.run_all(reduced=True)

    def test_no_property_fails(self):
        self.assertEqual(self.results.failures, [])

    def test_every_property_actually_ran(self):
        # A property that silently ran zero checks proves nothing.
        expected = {
            "constants",
            "recentre_deviation_exact",
            "recentre_threshold_bounds",
            "recentre_reason_known",
            "recentre_reason_implies_spec",
            "recentre_reason_precedence",
            "recentre_thresholds_monotone_in_half_width",
            "recentre_threshold_hand_points",
            "recentre_due_monotone_in_deviation",
            "recentre_due_monotone_in_age",
            "recentre_due_monotone_in_fees",
            "recentre_due_antitone_in_keeper_cost",
            "measured_fees_guard_bounded_by_max_age",
            "recentre_deviation_boundary_flip",
            "recentre_age_boundary_flip",
            "recentre_fees_boundary_flip",
            "recentre_direction_scale_invariance",
            "measured_age_fuzz_single_flip",
            "measured_degenerate_regime_judgements",
            "claim_cross_judge_consistency",
            "insurance_due_monotone_in_amount",
            "insurance_threshold_flip_exact",
            "insurance_fractional_boundary",
            "insurance_age_boundary_flip",
            "insurance_zero_never_due",
            "keeper_due_monotone_in_amount",
            "keeper_threshold_flip_exact",
            "keeper_age_boundary_flip",
            "keeper_zero_never_due",
            "sats_age_boundary_flip",
            "sats_lp_reminder_age",
            "sats_zero_never_due",
            "measured_sats_caller_max_age_unrestricted",
            "measured_insurance_subcent_reported_zero",
            "measured_keeper_subcent_reported_zero",
            "claim_zero_never_due_named",
            "claim_advisory_pure_and_ungated",
        }
        for prefix in ("insurance", "keeper", "sats"):
            for suffix in ("reported_thresholds",
                           "reported_value_floored",
                           "reason_known",
                           "reason_implies_spec",
                           "reason_precedence"):
                expected.add(f"{prefix}_{suffix}")
        for name in expected:
            self.assertGreater(self.results.counts.get(name, 0), 0,
                               f"property {name} ran no checks")

    def test_refusals_counted_separately(self):
        refusals = self.results.refusals
        for kind in ("recentre_rate_malformed",
                     "recentre_half_width_malformed",
                     "recentre_age_malformed",
                     "recentre_flag_malformed",
                     "recentre_fees_pair_malformed",
                     "recentre_fees_malformed",
                     "insurance_amount_malformed",
                     "insurance_rate_malformed",
                     "insurance_age_malformed",
                     "sats_amount_malformed",
                     "sats_max_age_malformed",
                     "sats_age_malformed",
                     "keeper_amount_malformed",
                     "keeper_rate_malformed",
                     "keeper_age_malformed"):
            self.assertGreater(refusals.get(kind, 0), 0, kind)

    def test_measured_values_within_spec_bounds(self):
        worst_max = self.results.worst_max
        worst_min = self.results.worst_min
        # The fees guard defers a soft trigger at most from
        # the 1,800 s interval end to the 86,400 s deadline.
        self.assertEqual(
            worst_max["measured_fees_guard_max_deferral_seconds"][0],
            86_400 - 1_800)
        # Section 15 age fuzz: about 600 s around each age
        # boundary can flip the judgement.
        self.assertEqual(
            worst_max["measured_age_fuzz_window_seconds"][0], 600)
        # Narrowest legal pool: hard override at 0.75 bps.
        self.assertEqual(
            worst_min["measured_narrow_pool_hard_override_bps"][0],
            Fraction(3, 4))


class TestHandComputedVectors(unittest.TestCase):
    """Fixed vectors computed by hand from the specification."""

    def test_recentre_genesis_terms(self):
        # Centre 1.0000, oracle 1.0025: deviation exactly
        # 25 bps, the genesis trigger; 1.00375 is exactly
        # the 37.5 bps hard override.
        soft = recentre.judge(10_000, 1, 10_025, 1, 50, 3_600)
        self.assertEqual((soft.due, soft.reason), (True, "trigger"))
        self.assertEqual(soft.deviation_bps, 25)
        hard = recentre.judge(10_000, 1, 10_000, 1, 50, 0,
                              fees_accrued_cents=0,
                              keeper_cost_cents=10**9)
        self.assertEqual(hard.reason, "not_due")
        hard = recentre.judge(40_000, 1, 40_150, 1, 50, 0,
                              fees_accrued_cents=0,
                              keeper_cost_cents=10**9)
        self.assertEqual((hard.due, hard.reason),
                         (True, "hard_deviation"))
        self.assertEqual(hard.deviation_bps, Fraction(75, 2))
        # Quiet centre: due only at the 24 h deadline.
        self.assertEqual(
            recentre.judge(10_000, 1, 10_000, 1, 50, DAY - 1).reason,
            "not_due")
        self.assertEqual(
            recentre.judge(10_000, 1, 10_000, 1, 50, DAY).reason,
            "max_age")

    def test_claim_thresholds_and_ages(self):
        self.assertFalse(insurance.judge(0, 9_999, 1, 1).due)
        self.assertEqual(insurance.judge(0, 10_000, 1, 1).reason,
                         "threshold")
        self.assertEqual(
            insurance.judge(0, 1, 1, 1,
                            unclaimed_age_seconds=MAX_UNCLAIMED - 1
                            ).reason,
            "not_due")
        self.assertEqual(
            insurance.judge(0, 1, 1, 1,
                            unclaimed_age_seconds=MAX_UNCLAIMED
                            ).reason,
            "max_age")
        self.assertFalse(attributed.judge_sats_claim(99_999).due)
        self.assertTrue(attributed.judge_sats_claim(100_000).due)
        self.assertFalse(
            attributed.judge_recentre_keeper_claim(0, 4_999, 1, 1).due)
        self.assertTrue(
            attributed.judge_recentre_keeper_claim(0, 5_000, 1, 1).due)
        # Zero is never due, however old.
        self.assertEqual(
            attributed.judge_sats_claim(
                0, unclaimed_age_seconds=10**12).reason,
            "zero")


class TestMeasuredFindings(unittest.TestCase):
    """Regression pins for measured findings from the full grid
    (scripts/verify_cadence_properties.py). These are
    observed implementation outputs recorded as evidence, not
    spec oracles: if they change, the finding must be
    re-examined, not silently updated."""

    def test_degenerate_half_width_regimes(self):
        # Half-width 1 bp: the hard override (0.75 bps) sits
        # far below the floored 15 bps soft trigger, so a
        # 1 bp drift is a hard override in normal operation
        # yet a breaker hold inside a breaker, whose refresh
        # keys on the soft trigger. Half-widths 1..19 share
        # hard < trigger; at 100+ both caps coincide at 50
        # and the soft reason never fires.
        self.assertEqual(
            recentre.judge(10_000, 1, 10_001, 1, 1, 3_600).reason,
            "hard_deviation")
        self.assertEqual(
            recentre.judge(10_000, 1, 10_001, 1, 1, 0,
                           breaker_active=True,
                           centre_booked_during_breaker=True).reason,
            "breaker_hold")
        self.assertEqual(
            recentre.judge(20_000, 1, 20_099, 1, 100, 3_600).reason,
            "not_due")
        self.assertEqual(
            recentre.judge(10_000, 1, 10_050, 1, 100, 3_600).reason,
            "hard_deviation")

    def test_subcent_claimable_reports_zero_but_can_be_due(self):
        # 1 base cent at rate 1/1,000,000 is worth a
        # millionth of a quote cent: reported claimable
        # floors to 0, the reason is not "zero", and an
        # asserted 30-day age makes it due.
        quiet = insurance.judge(1, 0, 1, 1_000_000)
        self.assertEqual(quiet.claimable_value_quote_cents, 0)
        self.assertEqual(quiet.reason, "not_due")
        aged = insurance.judge(
            1, 0, 1, 1_000_000,
            unclaimed_age_seconds=MAX_UNCLAIMED)
        self.assertEqual((aged.due, aged.reason), (True, "max_age"))

    def test_sats_max_age_is_caller_supplied(self):
        # The judge accepts any positive maximum age; only
        # the section 17 callers pass 30/365 days, so a
        # caller passing 1 second makes 1 sat due at age 1.
        # Advisory only: it gates nothing.
        judgement = attributed.judge_sats_claim(
            1, unclaimed_age_seconds=1, max_unclaimed_age_seconds=1)
        self.assertEqual((judgement.due, judgement.reason),
                         (True, "max_age"))


if __name__ == "__main__":
    unittest.main()
