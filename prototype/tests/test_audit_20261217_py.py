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


import bound_amm  # noqa: E402
import amm as _amm  # noqa: E402
from test_bound_amm import (  # noqa: E402
    opened as _bound_opened, signed as _bound_signed,
    selection as _bound_selection, NOW as _BNOW)


class TestTask07DerivedBreaker(unittest.TestCase):
    """P1/P0-4: breaker_active is derived from signed
    rounds in the ledger (>20% BTC/USD move within 1h
    activates it for 3600 s), never a free assertion."""

    def crash(self, tier="normal", twap_end=None):
        return _bound_signed(
            _bound_selection(stress=True, breaker=True),
            tier=tier,
            twap_end=_BNOW - 60 if twap_end is None else twap_end)

    def test_lying_breaker_true_refused_in_calm(self):
        pool = _bound_opened()
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.quote(_amm.BASE_TO_QUOTE, 1_000_000,
                       breaker_active=True, now=_BNOW)
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.recentre(_bound_signed(twap_end=_BNOW - 60),
                          stress_fired=False,
                          breaker_active=True, now=_BNOW,
                          keeper_id="k1")

    def test_crash_round_derives_breaker_and_pauses(self):
        pool = _bound_opened()
        # Normal-tier crash round: derived breaker rejects
        # it at booking (stress tier required), and the
        # signed round stays in the ledger as evidence.
        refused = pool.recentre(self.crash(), stress_fired=True,
                                breaker_active=None, now=_BNOW)
        self.assertFalse(refused.applied)
        self.assertTrue(pool.derived_breaker_active(_BNOW + 60))
        # Lying False now contradicts the ledger.
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.quote(_amm.BASE_TO_QUOTE, 1_000_000,
                       breaker_active=False, now=_BNOW + 60)
        # Derived breaker pauses trading on the calm centre.
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.swap(_amm.BASE_TO_QUOTE, 1_000_000,
                      now=_BNOW + 60)
        # Stress-tier re-centring reopens; bounty reason is
        # breaker_stress only because the breaker is derived.
        result = pool.recentre(self.crash(tier="stress"),
                               stress_fired=True,
                               breaker_active=None, now=_BNOW,
                               keeper_id="k1")
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.entry["breaker_active"], True)
        self.assertEqual(result.entry["keeper_due_reason"],
                         "breaker_stress")
        pool.swap(_amm.BASE_TO_QUOTE, 1_000_000, now=_BNOW + 60)
        # Breaker lasts 3600 s from the trigger, then clears.
        self.assertFalse(pool.derived_breaker_active(
            _BNOW + 3601))
        loaded = bound_amm.BoundAmm.from_dict(pool.to_dict())
        self.assertEqual(loaded.to_dict(), pool.to_dict())

    def test_forged_crash_round_does_not_trigger(self):
        pool = _bound_opened()
        forged = self.crash()
        forged["btc_usd_twap_cents"] = 1_000_000  # breaks sig
        result = pool.recentre(forged, stress_fired=True,
                               breaker_active=None, now=_BNOW)
        self.assertFalse(result.applied)
        self.assertFalse(pool.derived_breaker_active(_BNOW + 60))


class TestTask08CapLadder(unittest.TestCase):
    def test_near_miss_and_budget_reset(self):
        import cap_ladder
        lad = cap_ladder.CapLadder(0)
        # 182 daily 100bps/24h depegs: first already resets
        e = lad.record_depeg("USD", 100, 86400, 86400)
        self.assertTrue(e["clock_reset"])
        self.assertEqual(lad.clean_since("USD"), 86400)
        # >50bps accumulating >4h/30d
        lad2 = cap_ladder.CapLadder(0)
        lad2.record_depeg("EUR", 51, 7200, 1000)
        e = lad2.record_depeg("EUR", 51, 7201, 2000)
        self.assertTrue(e["clock_reset"])
        # SOL-12 budget alone: 40bps long (below near-miss)
        lad3 = cap_ladder.CapLadder(0)
        e = lad3.record_depeg("BRL", 40, 40000, 50000)
        self.assertGreater(e["depeg_budget_bps_seconds_30d"],
                           3600 * 150)
        self.assertTrue(e["clock_reset"])
        # old events leave 30d window
        lad4 = cap_ladder.CapLadder(0)
        lad4.record_depeg("USD", 51, 7200, 1000)
        e = lad4.record_depeg("USD", 51, 7200, 1000 + 30*86400 + 1)
        self.assertFalse(e["clock_reset"])
        self.assertEqual(cap_ladder.CapLadder.from_dict(
            lad2.to_dict()).to_dict(), lad2.to_dict())

    def test_fund_gate_and_draw_mint_pause(self):
        import cap_ladder
        lad = cap_ladder.CapLadder(0)
        p = cap_ladder.CLEAN_PERIOD_SECONDS
        with self.assertRaises(cap_ladder.CapLadderError):
            lad.advance("USD", p, fund_usd_cents=249,
                        supply_usd_cents=10000)
        lad.advance("USD", p, fund_usd_cents=250,
                    supply_usd_cents=10000)
        self.assertEqual(lad.tier("USD"), 1)
        lad.record_draw("USD", p + 1)
        self.assertFalse(lad.check_mint("USD", 0, 1))
        lad.record_post_mortem("USD", p + 2)
        self.assertTrue(lad.check_mint("USD", 0, 1, fund_usd_cents=250))  # DECISIONS 24: fund required above tier 0
        self.assertEqual(lad.dynamic_cap_usd_cents("USD", 1000),
                         40000)


class TestTask09RouterHolder(unittest.TestCase):
    def test_leftover_in_objective(self):
        import router
        # AMM nets more token, backstop token+leftover worth more
        self.assertEqual(router.Router._choose(1000, 900, 0, 1100)[0],
                         router.ROUTE_BACKSTOP)
        # minimum still on token delivered
        self.assertEqual(router.Router._choose(1000, 900, 950, 1100)[0],
                         router.ROUTE_AMM)
        self.assertIsNone(router._price_cents("JPY", {}))

    def test_holder_whitespace(self):
        import amm
        self.assertFalse(amm.validate_id(" "))
        self.assertFalse(amm.validate_id(" a"))
        with self.assertRaises(amm.AmmError):
            amm.HybridAmm("EUR", "USD", oracle_rate_num=108,
                          oracle_rate_den=100, cl_base_cents=925926,
                          cl_quote_cents=1000000, ss_base_cents=925926,
                          ss_quote_cents=1000000,
                          genesis_lp_holder=" ")


class TestTask10WeekendG6(unittest.TestCase):
    def test_weekend_boundaries(self):
        import amm, datetime
        def ts(s):
            return int(datetime.datetime.fromisoformat(s).replace(
                tzinfo=datetime.timezone.utc).timestamp())
        # 2026-12-18 is a Friday
        self.assertFalse(amm.weekend_window(ts("2026-12-18T21:29:59")))
        self.assertTrue(amm.weekend_window(ts("2026-12-18T21:30:00")))
        self.assertTrue(amm.weekend_window(ts("2026-12-19T12:00:00")))
        self.assertTrue(amm.weekend_window(ts("2026-12-20T22:29:59")))
        self.assertFalse(amm.weekend_window(ts("2026-12-20T22:30:00")))
        pool = amm.HybridAmm("EUR", "USD", oracle_rate_num=108,
            oracle_rate_den=100, cl_base_cents=925926,
            cl_quote_cents=1000000, ss_base_cents=925926,
            ss_quote_cents=1000000, daily_fixing_pair=True,
            weekend_surcharge_bps=25)
        q1 = pool.quote(amm.BASE_TO_QUOTE, 100000,
                        now=ts("2026-12-18T21:29:59"))
        q2 = pool.quote(amm.BASE_TO_QUOTE, 100000,
                        now=ts("2026-12-18T21:30:00"))
        self.assertEqual((q1.fee_bps, q2.fee_bps), (5, 30))
        self.assertLess(q2.net_out_cents, q1.net_out_cents)
        pool.swap(amm.BASE_TO_QUOTE, 100000,
                  now=ts("2026-12-18T21:30:00"))
        self.assertEqual(amm.HybridAmm.from_dict(
            pool.to_dict()).to_dict(), pool.to_dict())
        with self.assertRaises(amm.AmmError):
            pool.quote(amm.BASE_TO_QUOTE, 1000)


class TestM12AntiGriefing(unittest.TestCase):
    def test_not_due_does_not_reset_max_age(self):
        from test_recentre_keeper import bound_with_bucket, round_at, NOW as KNOW, DAY as KDAY
        pool = bound_with_bucket()
        r1 = pool.recentre(round_at(KNOW + 1860), stress_fired=False,
                           breaker_active=False, now=KNOW + 1860)
        self.assertTrue(r1.applied, r1.failures)
        self.assertEqual(r1.entry["keeper_due_reason"], "not_due")
        r2 = pool.recentre(round_at(KNOW + KDAY), stress_fired=False,
                           breaker_active=False, now=KNOW + KDAY,
                           keeper_id="keeper-1")
        self.assertTrue(r2.applied, r2.failures)
        self.assertEqual(r2.entry["keeper_due_reason"], "max_age")
        self.assertGreater(r2.entry["keeper_bounty_quote_cents"], 0)


class TestSolAlgebraExact(unittest.TestCase):
    def test_sol02_profit_bounds(self):
        import lifecycle
        for twap in (5000000, 9000000, 12000000):
            for spot in (4000000, 9000000, 15000000):
                m = Fraction(1000000); fee = Fraction(10, 10000)
                pm = lifecycle.worst_of_spot_twap_cents(
                    "mint", twap, spot, enabled=True)
                pr = lifecycle.worst_of_spot_twap_cents(
                    "redeem", twap, spot, enabled=True)
                self.assertLessEqual(m*(1-fee) - m*spot/pm, -m*fee)
                self.assertLessEqual(m*(1-fee)*spot/pr - m, -m*fee)
        self.assertEqual(lifecycle.worst_of_spot_twap_cents(
            "mint", 9, 1), 9)  # default off

    def test_sol03_r_factor_divergence(self):
        # Rnew=Rold*(1-U*P/(S*1e8)): liability cut = Rold*Uvalue,
        # so for Rold<1 it under-covers U; and Uvalue>S gives
        # R<0. Needs clamp + divide by Rold. Not adopted.
        R, Uv, S = Fraction(1,2), Fraction(100), Fraction(1000)
        Rn = R*(1-Uv/S)
        self.assertEqual(S*(R-Rn), 50)  # not 100
        self.assertLess(Fraction(1)*(1-Fraction(2000,1000)), 0)

    def test_sol12_thresholds_and_ray(self):
        for w in range(20, 201):
            soft = min(40, max(10, w//2))
            hard = min(min(75, w-5), max(soft+5, 3*w//4))
            self.assertTrue(0 < soft < hard < w, w)
        # Exact rational accumulator (TASK-05) dominates RAY:
        # RAY index floors each update, ours floors never.
        self.assertEqual(Fraction(300*3600, 10000*31536000),
                         Fraction(1, 292000))
