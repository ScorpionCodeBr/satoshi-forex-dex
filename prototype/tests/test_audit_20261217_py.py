# Regression tests for the 2026-12-17 adversarial audit
# remediation (Python front). Each test names the audit
# finding it closes and fails on the pre-fix code.

import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "oracle"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import insurance  # noqa: E402
from test_insurance import NOW, DAY, minted_keeper  # noqa: E402

YEAR = 365 * DAY
WEEK = 7 * DAY


class TestTask05InsuranceAccumulator(unittest.TestCase):
    """P2/G2 flooring + P4 52-vs-53 roll-fee ceiling."""

    def test_hourly_accrual_small_vault_not_floored_away(self):
        # ~111k sats collateral (< ~292k threshold): each
        # hourly accrual at 3% is ~0.38 sat, flooring to 0
        # forever pre-fix. With the sub-satoshi accumulator
        # three hourly accruals pay 1 whole sat, and a year
        # of hourly accruals equals the single annual accrual
        # exactly (cadence cannot change the fee).
        keeper, minted = minted_keeper()
        coll = minted.engine_entry["collateral_sats_per_side"]
        self.assertLess(coll, 292_000)
        amounts = []
        for hour in (1, 2, 3):
            entry = keeper.accrue("vault-1", NOW + hour * 3600)
            amounts.append(entry["amount_sats"])
        self.assertEqual(sum(amounts), 1)
        self.assertEqual(keeper.payable_sats("vault-1"), 1)
        # Exact rational remainder is journaled and < 1 sat.
        state = keeper.stability("vault-1")
        remainder = Fraction(
            state["payable_remainder_num"],
            insurance.STABILITY_REMAINDER_DENOMINATOR)
        exact = Fraction(coll * 300 * 3 * 3600,
                         10_000 * YEAR)
        self.assertEqual(1 + remainder, exact)
        # Journal replay recomputes the accumulator exactly.
        loaded = insurance.InsuranceKeeper.from_dict(
            keeper.to_dict())
        self.assertEqual(loaded.journal, keeper.journal)
        self.assertEqual(loaded.stability("vault-1"), state)

    def test_split_accrual_equals_single_exactly(self):
        split, _ = minted_keeper()
        for hour in range(1, 25):
            split.accrue("vault-1", NOW + hour * 3600)
        single, _ = minted_keeper()
        whole = single.accrue("vault-1", NOW + DAY)
        self.assertEqual(split.payable_sats("vault-1"),
                         whole["amount_sats"])
        self.assertEqual(
            split.stability("vault-1")["payable_remainder_num"],
            single.stability("vault-1")["payable_remainder_num"])

    def test_roll_fee_rolling_365d_cap_52(self):
        coll = 10_000_000
        # 52 weekly charges at t=0..357d; the 53rd at 364d is
        # inside the rolling 365-day window and must be free,
        # even though it is >= 7 days after the last charge.
        history = [NOW + i * WEEK for i in range(52)]
        self.assertEqual(
            insurance.roll_fee_sats(
                coll, history[-1], NOW + 364 * DAY,
                charge_history=history), 0)
        # At t=365d the t=0 charge leaves the (now-365d, now]
        # window, so charging resumes: never more than 52
        # charges in any rolling 365-day window.
        self.assertEqual(
            insurance.roll_fee_sats(
                coll, history[-1], NOW + YEAR,
                charge_history=history), coll // 10_000)
        # Simulated lineage rolling weekly for 3 years never
        # exceeds 52 charges in any rolling window.
        charges = []
        last = None
        for week in range(3 * 52 + 2):
            t = NOW + week * WEEK
            if insurance.roll_fee_sats(
                    coll, last, t, charge_history=charges):
                charges.append(t)
                last = t
        for t in charges:
            in_window = [c for c in charges
                         if t - YEAR < c <= t]
            self.assertLessEqual(len(in_window), 52)


if __name__ == "__main__":
    unittest.main()


import recentre_policy  # noqa: E402


class TestTask06RecentringPrecedence(unittest.TestCase):
    """P3: breaker_hold vs hard_override inversion at
    narrow CL half-widths (hard < soft for hw 1..19)."""

    def judge(self, deviation_bps_num, hw, **kw):
        # centre 1.0, oracle 1 + deviation/10000 exactly
        return recentre_policy.judge(
            100, 100, 10_000 + deviation_bps_num, 10_000,
            hw, kw.pop("age", 3600), **kw)

    def test_hard_never_below_soft_any_half_width(self):
        for hw in range(1, 10_000):
            j = self.judge(0, hw)
            self.assertGreaterEqual(j.hard_bps, j.trigger_bps,
                                    f"hw={hw}")

    def test_narrow_pool_thresholds_floored_at_25(self):
        for hw in (1, 10, 19, 24, 25):
            j = self.judge(0, hw)
            self.assertEqual(j.trigger_bps, Fraction(15))
            self.assertEqual(j.hard_bps, Fraction(75, 4))

    def test_emergency_deviation_not_trapped_in_breaker_hold(self):
        # hw=10, deviation 16 bps: pre-fix soft=15, hard=7.5,
        # breaker branch held it (16>=15 actually stress)...
        # the trapped band was hard<=dev<soft, e.g. dev=10:
        # above hard (emergency) yet breaker_hold pre-fix.
        j = self.judge(10, 10, breaker_active=True,
                       centre_booked_during_breaker=True, age=60)
        # Post-fix hard=18.75 > dev=10: genuinely not due.
        self.assertEqual(j.reason, "breaker_hold")
        # At/above hard, breaker refresh fires (min(soft,hard)
        # = soft = 15 post-fix, so 15 already refreshes).
        j = self.judge(15, 10, breaker_active=True,
                       centre_booked_during_breaker=True, age=60)
        self.assertEqual(j.reason, "breaker_stress")
        j = self.judge(19, 10, breaker_active=True,
                       centre_booked_during_breaker=True, age=60)
        self.assertEqual(j.reason, "breaker_stress")
        # Non-breaker: 19 bps is hard deviation, 16 trigger.
        self.assertEqual(self.judge(19, 10).reason,
                         "hard_deviation")
        self.assertEqual(self.judge(16, 10).reason, "trigger")
