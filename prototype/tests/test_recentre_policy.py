# Offline tests for the SFD AMM re-centring cadence policy
# (recentre_policy.py, DECISIONS.md section 11): soft
# trigger clamp(50% of half-width, 15, 50) bps, hard
# override min(50, 75% of half-width) bps, 24 h maximum
# centre age, 30 min minimum interval, fees-vs-cost guard
# on the soft trigger only, breaker stress-tier rule.
# Expected values are hand-computed literals, not derived
# from the module's formulas: the centre is 108/100 =
# 1.08 throughout, so the oracle rates below are 1.08
# moved by a known number of basis points by hand --
# +24 bps is 1.082592, +25 bps is 1.0827, +37 bps is
# 1.083996, +37.5 bps is 1.08405, +50 bps is 1.0854,
# -25 bps is 1.0773, +15 bps is 1.08162, +18.75 bps is
# 1.082025, +30 bps is 1.08324, +45 bps is 1.08486.

import sys
import unittest
from dataclasses import FrozenInstanceError
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

from recentre_policy import (  # noqa: E402
    RecentringPolicyError, judge)

CENTRE = (108, 100)          # 1.08
FLAT = (108, 100)            # deviation 0 bps
UP24 = (1082592, 1000000)    # +24 bps from 1.08
UP25 = (10827, 10000)        # +25 bps
DOWN25 = (10773, 10000)      # -25 bps
UP37 = (1083996, 1000000)    # +37 bps
UP37_5 = (108405, 100000)    # +37.5 bps
UP50 = (10854, 10000)        # +50 bps
UP15 = (108162, 100000)      # +15 bps
UP18_75 = (1082025, 1000000)  # +18.75 bps
UP30 = (108324, 100000)      # +30 bps
UP45 = (108486, 100000)      # +45 bps
GENESIS_HW = 50              # trigger 25, hard 37.5
HOUR = 3600                  # past interval, before max age


def call(oracle=FLAT, hw=GENESIS_HW, age=HOUR, **kw):
    return judge(CENTRE[0], CENTRE[1], oracle[0], oracle[1],
                 hw, age, **kw)


class TestThresholds(unittest.TestCase):
    def test_genesis_thresholds_exact(self):
        j = call(UP25)
        self.assertEqual(j.deviation_bps, Fraction(25))
        self.assertEqual(j.trigger_bps, Fraction(25))
        self.assertEqual(j.hard_bps, Fraction(75, 2))

    def test_narrow_pool_clamps_to_floor(self):
        # Half-width 25: 50% is 12.5, clamped up to the
        # 15 bps floor; hard is 75% = 18.75, under the cap.
        j = call(UP15, hw=25)
        self.assertEqual(j.trigger_bps, Fraction(15))
        self.assertEqual(j.hard_bps, Fraction(75, 4))
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "trigger")

    def test_narrow_pool_hard_boundary(self):
        j = call(UP18_75, hw=25)
        self.assertEqual(j.deviation_bps, Fraction(75, 4))
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "hard_deviation")

    def test_wide_pool_clamps_to_cap(self):
        # Half-width 200: 50% is 100, clamped to 50; hard
        # min(50, 150) is also 50, so +50 bps is the hard
        # override, not the soft trigger.
        j = call(UP50, hw=200)
        self.assertEqual(j.trigger_bps, Fraction(50))
        self.assertEqual(j.hard_bps, Fraction(50))
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "hard_deviation")

    def test_mid_pool_unclamped(self):
        # Half-width 60: trigger 30, hard 45, no clamp.
        j = call(UP30, hw=60)
        self.assertEqual(j.trigger_bps, Fraction(30))
        self.assertEqual(j.hard_bps, Fraction(45))
        self.assertEqual(j.reason, "trigger")
        self.assertEqual(call(UP45, hw=60).reason,
                         "hard_deviation")


class TestSoftTrigger(unittest.TestCase):
    def test_exactly_at_trigger_is_due(self):
        j = call(UP25)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "trigger")

    def test_one_bp_below_trigger_not_due(self):
        j = call(UP24)
        self.assertEqual(j.deviation_bps, Fraction(24))
        self.assertFalse(j.due)
        self.assertEqual(j.reason, "not_due")

    def test_downward_deviation_counts(self):
        j = call(DOWN25)
        self.assertEqual(j.deviation_bps, Fraction(25))
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "trigger")

    def test_flat_fresh_centre_not_due(self):
        j = call(FLAT)
        self.assertFalse(j.due)
        self.assertEqual(j.reason, "not_due")


class TestHardOverride(unittest.TestCase):
    def test_exactly_at_hard_is_due(self):
        j = call(UP37_5)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "hard_deviation")

    def test_below_hard_is_soft_trigger(self):
        self.assertEqual(call(UP37).reason, "trigger")

    def test_hard_ignores_min_interval_and_guard(self):
        j = call(UP37_5, age=60, fees_accrued_cents=1,
                 keeper_cost_cents=100)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "hard_deviation")


class TestMaxAgeAndInterval(unittest.TestCase):
    def test_max_age_boundary(self):
        self.assertEqual(call(FLAT, age=86399).reason,
                         "not_due")
        j = call(FLAT, age=86400)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "max_age")

    def test_max_age_reason_wins_over_trigger(self):
        self.assertEqual(call(UP25, age=86400).reason,
                         "max_age")

    def test_min_interval_boundary(self):
        j = call(UP25, age=1799)
        self.assertFalse(j.due)
        self.assertEqual(j.reason, "min_interval")
        j = call(UP25, age=1800)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "trigger")

    def test_min_interval_needs_a_trigger(self):
        self.assertEqual(call(UP24, age=60).reason,
                         "not_due")


class TestFeesGuard(unittest.TestCase):
    def test_fees_below_cost_defers_soft_trigger(self):
        j = call(UP25, fees_accrued_cents=99,
                 keeper_cost_cents=100)
        self.assertFalse(j.due)
        self.assertEqual(j.reason, "deferred_fees")

    def test_fees_equal_to_cost_does_not_defer(self):
        j = call(UP25, fees_accrued_cents=100,
                 keeper_cost_cents=100)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "trigger")

    def test_fees_above_cost_does_not_defer(self):
        j = call(UP25, fees_accrued_cents=101,
                 keeper_cost_cents=100)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "trigger")

    def test_guard_never_defers_max_age(self):
        j = call(FLAT, age=86400, fees_accrued_cents=0,
                 keeper_cost_cents=100)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "max_age")

    def test_no_guard_figures_no_deferral(self):
        self.assertTrue(call(UP25).due)


class TestBreaker(unittest.TestCase):
    def test_centre_not_booked_during_breaker_is_due(self):
        j = call(FLAT, age=0, breaker_active=True,
                 centre_booked_during_breaker=False)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "breaker_stress")

    def test_fresh_booked_centre_holds(self):
        j = call(UP24, age=3599, breaker_active=True,
                 centre_booked_during_breaker=True)
        self.assertFalse(j.due)
        self.assertEqual(j.reason, "breaker_hold")

    def test_booked_centre_age_boundary(self):
        j = call(FLAT, age=3600, breaker_active=True,
                 centre_booked_during_breaker=True)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "breaker_stress")

    def test_booked_centre_at_trigger_refreshes(self):
        j = call(UP25, age=60, breaker_active=True,
                 centre_booked_during_breaker=True)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "breaker_stress")

    def test_breaker_ignores_guard_and_interval(self):
        j = call(FLAT, age=0, breaker_active=True,
                 centre_booked_during_breaker=False,
                 fees_accrued_cents=0, keeper_cost_cents=100)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "breaker_stress")


class TestMalformed(unittest.TestCase):
    def test_bad_rates_refuse(self):
        for args in [(True, 100, 108, 100),
                     (108, 0, 108, 100),
                     (108, 100, -108, 100),
                     (108, 100, 108, 0),
                     (108.0, 100, 108, 100),
                     (108, 100, "108", 100)]:
            with self.subTest(args=args):
                with self.assertRaises(RecentringPolicyError):
                    judge(args[0], args[1], args[2], args[3],
                          GENESIS_HW, HOUR)

    def test_bad_half_width_refuses(self):
        for hw in (0, 10000, -50, True, 50.0, "50"):
            with self.subTest(hw=hw):
                with self.assertRaises(RecentringPolicyError):
                    call(FLAT, hw=hw)

    def test_bad_age_refuses(self):
        for age in (-1, True, 3600.0, "3600"):
            with self.subTest(age=age):
                with self.assertRaises(RecentringPolicyError):
                    call(FLAT, age=age)

    def test_bad_breaker_flags_refuse(self):
        for kw in ({"breaker_active": 1},
                   {"breaker_active": "yes"},
                   {"centre_booked_during_breaker": 0},
                   {"centre_booked_during_breaker": None}):
            with self.subTest(kw=kw):
                with self.assertRaises(RecentringPolicyError):
                    call(FLAT, **kw)

    def test_half_a_guard_refuses(self):
        with self.assertRaises(RecentringPolicyError):
            call(UP25, fees_accrued_cents=100)
        with self.assertRaises(RecentringPolicyError):
            call(UP25, keeper_cost_cents=100)

    def test_bad_guard_figures_refuse(self):
        for kw in ({"fees_accrued_cents": -1,
                    "keeper_cost_cents": 100},
                   {"fees_accrued_cents": 100,
                    "keeper_cost_cents": -1},
                   {"fees_accrued_cents": True,
                    "keeper_cost_cents": 100},
                   {"fees_accrued_cents": 100,
                    "keeper_cost_cents": 100.0}):
            with self.subTest(kw=kw):
                with self.assertRaises(RecentringPolicyError):
                    call(UP25, **kw)


class TestJudgementShape(unittest.TestCase):
    def test_judgement_is_immutable(self):
        j = call(UP25)
        with self.assertRaises(FrozenInstanceError):
            j.due = False


class _BadRepr:
    def __repr__(self):
        raise RuntimeError("hostile repr")


class TestAdversarialInputRegression(unittest.TestCase):
    """Phase 3 preparation, twelfth part
    (scripts/verify_policy_properties.py)."""

    def test_hostile_repr_refuses_with_module_error(self):
        with self.assertRaises(RecentringPolicyError):
            judge(_BadRepr(), 1, 1, 1, 50, 0)
        with self.assertRaises(RecentringPolicyError):
            judge(1, 1, 1, 1, 50, 0, breaker_active=_BadRepr())

    def test_huge_int_refuses_with_module_error(self):
        with self.assertRaises(RecentringPolicyError) as ctx:
            judge(1, 1, 1, 1, 10 ** 5000, 0)
        self.assertLessEqual(len(str(ctx.exception)), 200)

    def test_forged_judgement_refuses(self):
        from recentre_policy import RecentreJudgement
        base = dict(due=True, reason="trigger",
                    deviation_bps=Fraction(25),
                    trigger_bps=Fraction(25),
                    hard_bps=Fraction(75, 2))
        for patch in (dict(due=1), dict(reason="bogus"),
                      dict(due=False), dict(deviation_bps=25),
                      dict(deviation_bps=Fraction(24)),
                      dict(reason="hard_deviation"),
                      dict(trigger_bps=Fraction(14))):
            with self.subTest(patch=patch):
                with self.assertRaises(RecentringPolicyError):
                    RecentreJudgement(**{**base, **patch})

    def test_narrow_breaker_hold_shape_is_genuine(self):
        # Audit P3 fixed: at a narrow half-width the
        # effective-width floor makes hard (18.75) >= soft
        # (15), so a 10 bp deviation is genuinely below both
        # and the breaker hold traps no emergency deviation;
        # at 15 bps the breaker refresh fires.
        j = judge(10_000, 1, 10_010, 1, 1, 0,
                  breaker_active=True,
                  centre_booked_during_breaker=True)
        self.assertEqual(j.reason, "breaker_hold")
        self.assertLess(j.deviation_bps, j.trigger_bps)
        self.assertLessEqual(j.trigger_bps, j.hard_bps)
        j = judge(10_000, 1, 10_015, 1, 1, 0,
                  breaker_active=True,
                  centre_booked_during_breaker=True)
        self.assertEqual(j.reason, "breaker_stress")


if __name__ == "__main__":
    unittest.main()
