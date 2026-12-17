# Offline tests for the insurance-claim cadence policy
# judge (insurance_claim_policy.py, DECISIONS.md section
# 16): due at 10,000 quote cents of claimable value at the
# booked centre rate or at a 30-day-old unclaimed accrual,
# zero claimable never due, exact rational value at the
# boundary, malformed input refusing whole. The judge is
# advisory and gates nothing; the bound/composed wiring
# (insurance_claim_due / pool_insurance_claim_due, a claim
# below the threshold still applying) is covered in
# test_bound_amm_lp.py and test_composed_lp.py.
#
# Every expected value below is a hand-computed literal:
# at rate 3/2 quote cents per base cent, 4,000 base cents
# are worth exactly 6,000 quote cents; at rate 1/3, 1 base
# cent is worth 1/3 of a quote cent and 3 base cents
# exactly 1. Thirty days is 30 * 86,400 = 2,592,000
# seconds.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import insurance_claim_policy as policy  # noqa: E402


class InsuranceClaimPolicyTest(unittest.TestCase):
    def test_zero_claimable_never_due(self):
        judgement = policy.judge(0, 0, 1, 1)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "zero")
        self.assertEqual(
            judgement.claimable_value_quote_cents, 0)
        # However old the (empty) accrual is asserted to
        # be, there is nothing to claim.
        judgement = policy.judge(
            0, 0, 1, 1, unclaimed_age_seconds=10 * 2_592_000)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "zero")

    def test_threshold_boundary_exact(self):
        # 9,999 quote cents: one cent below, not due.
        judgement = policy.judge(0, 9_999, 1, 1)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        self.assertEqual(
            judgement.claimable_value_quote_cents, 9_999)
        self.assertEqual(judgement.threshold_quote_cents,
                         10_000)
        # Exactly 10,000: due.
        judgement = policy.judge(0, 10_000, 1, 1)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "threshold")
        self.assertEqual(
            judgement.claimable_value_quote_cents, 10_000)
        # Above: due, value reported as itself.
        judgement = policy.judge(0, 25_000, 1, 1)
        self.assertTrue(judgement.due)
        self.assertEqual(
            judgement.claimable_value_quote_cents, 25_000)

    def test_base_leg_valued_at_centre_rate(self):
        # Rate 3/2: 4,000 base cents = 6,000 quote cents.
        # 6,000 + 3,999 = 9,999, not due; + 4,000 = 10,000,
        # due exactly.
        judgement = policy.judge(4_000, 3_999, 3, 2)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        self.assertEqual(
            judgement.claimable_value_quote_cents, 9_999)
        judgement = policy.judge(4_000, 4_000, 3, 2)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "threshold")
        self.assertEqual(
            judgement.claimable_value_quote_cents, 10_000)

    def test_fractional_value_judged_exactly(self):
        # Rate 1/3: 9,999 quote + 1 base cent = 9,999 1/3,
        # below the threshold; the reported value floors
        # to 9,999. 9,999 + 3 base cents = exactly 10,000.
        judgement = policy.judge(1, 9_999, 1, 3)
        self.assertFalse(judgement.due)
        self.assertEqual(
            judgement.claimable_value_quote_cents, 9_999)
        judgement = policy.judge(3, 9_999, 1, 3)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "threshold")
        self.assertEqual(
            judgement.claimable_value_quote_cents, 10_000)
        # A fractional value above the threshold floors
        # for reporting: 10,000 + 1/3 reports 10,000.
        judgement = policy.judge(1, 10_000, 1, 3)
        self.assertTrue(judgement.due)
        self.assertEqual(
            judgement.claimable_value_quote_cents, 10_000)

    def test_max_age_backstop(self):
        # One claimable cent, age one second short of
        # 30 days (2,592,000 s): not due.
        judgement = policy.judge(
            0, 1, 1, 1, unclaimed_age_seconds=2_591_999)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        self.assertEqual(
            judgement.max_unclaimed_age_seconds, 2_592_000)
        # Exactly 30 days: due by age.
        judgement = policy.judge(
            0, 1, 1, 1, unclaimed_age_seconds=2_592_000)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "max_age")
        self.assertEqual(
            judgement.claimable_value_quote_cents, 1)
        # No age asserted: below threshold is not due,
        # however the keeper's clock reads.
        judgement = policy.judge(0, 1, 1, 1)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        # Both conditions: the value rule names the reason.
        judgement = policy.judge(
            0, 10_000, 1, 1,
            unclaimed_age_seconds=2_592_000)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "threshold")

    def test_malformed_input_refuses(self):
        bad_calls = [
            # Negative claimable amounts.
            (-1, 0, 1, 1, None),
            (0, -1, 1, 1, None),
            # Bool / float / string amounts.
            (True, 0, 1, 1, None),
            (0, 1.0, 1, 1, None),
            (0, "100", 1, 1, None),
            # Non-positive or malformed rate.
            (0, 1, 0, 1, None),
            (0, 1, 1, 0, None),
            (0, 1, -1, 1, None),
            (0, 1, True, 1, None),
            (0, 1, 1, 1.5, None),
            # Malformed age.
            (0, 1, 1, 1, -1),
            (0, 1, 1, 1, True),
            (0, 1, 1, 1, 2_592_000.0),
        ]
        for base, quote, num, den, age in bad_calls:
            with self.assertRaises(
                    policy.InsuranceClaimPolicyError,
                    msg=f"judge({base!r}, {quote!r}, {num!r}, "
                        f"{den!r}, age={age!r}) did not refuse"):
                policy.judge(
                    base, quote, num, den,
                    unclaimed_age_seconds=age)


class _BadRepr:
    def __repr__(self):
        raise RuntimeError("hostile repr")


class AdversarialInputRegressionTest(unittest.TestCase):
    """Phase 3 preparation, twelfth part
    (scripts/verify_policy_properties.py)."""

    def test_hostile_repr_refuses_with_module_error(self):
        with self.assertRaises(policy.InsuranceClaimPolicyError):
            policy.judge(_BadRepr(), 0, 1, 1)

    def test_huge_negative_int_refuses_with_module_error(self):
        with self.assertRaises(policy.InsuranceClaimPolicyError) \
                as ctx:
            policy.judge(-(10 ** 5000), 0, 1, 1)
        self.assertLessEqual(len(str(ctx.exception)), 200)

    def test_forged_judgement_refuses(self):
        base = dict(due=True, reason="threshold",
                    claimable_value_quote_cents=10_000,
                    threshold_quote_cents=10_000,
                    max_unclaimed_age_seconds=2_592_000)
        for patch in (dict(due=1), dict(reason="bogus"),
                      dict(due=False),
                      dict(claimable_value_quote_cents=10_000.0),
                      dict(threshold_quote_cents=5_000),
                      dict(claimable_value_quote_cents=9_999)):
            with self.subTest(patch=patch):
                with self.assertRaises(
                        policy.InsuranceClaimPolicyError):
                    policy.InsuranceClaimJudgement(
                        **{**base, **patch})


if __name__ == "__main__":
    unittest.main()
