# Offline tests for the re-centring cadence judge wired
# into the keeper path (bound_amm.BoundAmm.recentre_due,
# mirrored as composed.ComposedKeeper.pool_recentre_due;
# DECISIONS.md section 11, recentre_policy.py). The pool
# derives the centre rate, CL half-width, centre age and
# booked-during-breaker flag itself; the caller supplies
# only the current oracle rate, now, the breaker flag and
# the optional fees/cost pair. The judgement accessor is
# advisory: it journals nothing and mutates nothing.
# Partial cadence enforcement (DECISIONS.md section 15)
# lives inside recentre() itself and is tested in
# test_recentre_keeper.py.
#
# Expected values are hand-computed, not derived from
# the judge's formulas. The genesis round below books
# the centre 9,100,000 / 8,425,146 (the round's BTC/USD
# TWAP cents over its derived BTC/EUR cents, as in
# test_bound_amm.py) at booked_at = NOW, with the
# genesis CL half-width of 50 bps, so the decided soft
# trigger is 25 bps and the hard override 37.5 bps.
# Oracle rates are that centre moved by a known number
# of basis points by hand: +7 bps multiplies the centre
# by 10007/10000, +24 bps by 1253/1250, +25 bps by
# 401/400, +37.5 bps by 803/800. A stress-tier
# re-centring during a breaker books the centre
# 4,646,250 / 4,301,685 at booked_at = NOW.
#
# Rounds are built and signed exactly as in
# test_bound_amm.py (attestation_v2.build_round_v2 +
# oracle.sign_round under the tier keys): no signing
# shortcut bypasses attestation_v2 validation.

import copy
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import attestation_v2  # noqa: E402
import bound_amm  # noqa: E402
import composed  # noqa: E402
import engine  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

NOW = 1_796_990_000
ORACLE_SET_ID = "ab" * 32
TIER_SECRETS = {"normal": (11).to_bytes(32, "big"),
                "stress": (13).to_bytes(32, "big")}
TIER_PUBKEYS = {t: pubkey_from_secret(s)
                for t, s in TIER_SECRETS.items()}

USD = 100
BASE = 90_000 * USD
EUR_CENTS = 46_296_296   # 500,000 / 1.08 EUR, floored
USD_CENTS = 50_000_000   # 500,000 USD
# Genesis terms at the decided 50 bps half-width.
TERMS = dict(cl_base_cents=EUR_CENTS, cl_quote_cents=USD_CENTS,
             cl_range_bps=50, ss_base_cents=EUR_CENTS,
             ss_quote_cents=USD_CENTS, ss_amplification=100)

CENTRE = (9_100_000, 8_425_146)
FLAT = CENTRE                                  # deviation 0
UP7 = (9_100_000 * 10007, 8_425_146 * 10000)   # +7 bps
UP24 = (9_100_000 * 1253, 8_425_146 * 1250)    # +24 bps
UP25 = (9_100_000 * 401, 8_425_146 * 400)      # +25 bps
UP37_5 = (9_100_000 * 803, 8_425_146 * 800)    # +37.5 bps
STRESS_CENTRE = (4_646_250, 4_301_685)
HOUR = 3600          # past the interval, before max age
DAY = 86_400         # the 24 h maximum centre age


def selection(stress=False, breaker=False):
    # amm_rate rounds attest the 5-minute TWAP (whitepaper
    # section 5), as in test_bound_amm.py.
    if stress and breaker:
        sel = stress_twap.select_attested_price(
            63_000 * USD, 44_100 * USD, 53_550 * USD,
            4_646_250, 76_500 * USD)
    else:
        sel = stress_twap.select_attested_price(
            BASE, 92_000 * USD, 91_000 * USD, None, BASE)
    # Same attested price, produced by the real 300s
    # selector over a flat per-minute grid window;
    # selections are spec-shaped and refuse a forged
    # window. Stress/breaker stay the keeper's hourly
    # readings, passed explicitly by callers at booking.
    price = sel.attested_price_cents
    end = NOW - (NOW % 60)
    return stress_twap.select_amm_rate(
        [(end - 300 + 60 * i, price) for i in range(6)])


def signed(sel=None, tier="normal", **overrides):
    kwargs = dict(
        selection=sel if sel is not None else selection(),
        twap_end=NOW,
        btc_usd_spot_prices={"coinbase": 90_010.0,
                             "kraken": 89_990.0,
                             "bitstamp": 90_000.0},
        btc_eur_spot_prices={"coinbase": 83_340.0,
                             "kraken": 83_330.0,
                             "bitstamp": 83_333.33},
        eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                        "bitstamp": 1.0801},
        ecb_date="2026-12-10", threshold_tier=tier,
        oracle_set_id=ORACLE_SET_ID, now=NOW)
    kwargs.update(overrides)
    sel = kwargs["selection"]
    if hasattr(sel, "twap_end") \
            and kwargs["twap_end"] != sel.twap_end:
        # A time-shifted amm_rate fixture is a real 300s
        # selector window ending at the requested minute (same
        # flat price); the builder refuses an amm_rate price
        # signed under any window but its own.
        end = kwargs["twap_end"] - (kwargs["twap_end"] % 60)
        sel = stress_twap.select_amm_rate(
            [(end - 300 + 60 * i, sel.attested_price_cents)
             for i in range(6)])
        kwargs.update(selection=sel, twap_end=sel.twap_end)
    rnd, halts = attestation_v2.build_round_v2(**kwargs)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS[tier])


def bound():
    return bound_amm.BoundAmm(
        "pool-eur-usd", "EUR", "USD",
        oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)


def opened(**term_overrides):
    pool = bound()
    result = pool.open(signed(), stress_fired=False,
                       breaker_active=False, now=NOW,
                       **dict(TERMS, **term_overrides))
    assert result.applied, result.failures
    assert pool.oracle_rate == CENTRE, pool.oracle_rate
    return pool


def breaker_booked():
    """Pool whose centre was booked during a breaker at
    the stress tier, booked_at = NOW."""
    pool = opened()
    stress = signed(selection(stress=True, breaker=True),
                    tier="stress", twap_end=NOW - 60)
    result = pool.recentre(stress, stress_fired=True,
                           breaker_active=True, now=NOW)
    assert result.applied, result.failures
    assert pool.oracle_rate == STRESS_CENTRE, pool.oracle_rate
    return pool


def snapshot(pool):
    state = pool.to_dict()
    return ({k: state[k] for k in ("journal", "amm")},
            len(pool.booking_ledger.entries))


class RecentreDueTest(unittest.TestCase):
    def judge(self, pool, oracle_rate=FLAT, age=HOUR, **kw):
        return pool.recentre_due(
            oracle_rate[0], oracle_rate[1], now=NOW + age, **kw)

    def test_quiet_market_not_due(self):
        pool = opened()
        j = self.judge(pool, UP24)
        self.assertFalse(j.due)
        self.assertEqual(j.reason, "not_due")
        self.assertEqual(j.deviation_bps, Fraction(24))
        self.assertEqual(j.trigger_bps, Fraction(25))
        self.assertEqual(j.hard_bps, Fraction(75, 2))

    def test_exactly_at_trigger_is_due(self):
        pool = opened()
        j = self.judge(pool, UP25)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "trigger")
        self.assertEqual(j.deviation_bps, Fraction(25))

    def test_half_width_comes_from_the_pool(self):
        # A 10 bps half-width pool: the audit P3 effective
        # floor (25 bps) gives the 15 bps trigger and an
        # 18.75 bps hard override. The keeper
        # supplies no half-width, so these thresholds can
        # only come from the pool's own terms.
        pool = opened(cl_range_bps=10)
        j = self.judge(pool, UP7)
        self.assertFalse(j.due)
        self.assertEqual(j.reason, "not_due")
        self.assertEqual(j.deviation_bps, Fraction(7))
        self.assertEqual(j.trigger_bps, Fraction(15))
        self.assertEqual(j.hard_bps, Fraction(75, 4))

    def test_min_interval_delays_soft_trigger(self):
        pool = opened()
        j = self.judge(pool, UP25, age=1799)
        self.assertFalse(j.due)
        self.assertEqual(j.reason, "min_interval")
        # At exactly 30 minutes the interval has passed.
        j = self.judge(pool, UP25, age=1800)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "trigger")

    def test_fees_guard_defers_soft_trigger_only(self):
        pool = opened()
        j = self.judge(pool, UP25, fees_accrued_cents=99,
                       keeper_cost_cents=100)
        self.assertFalse(j.due)
        self.assertEqual(j.reason, "deferred_fees")
        # Fees covering the cost exactly do not defer.
        j = self.judge(pool, UP25, fees_accrued_cents=100,
                       keeper_cost_cents=100)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "trigger")

    def test_hard_deviation_ignores_interval_and_guard(self):
        pool = opened()
        j = self.judge(pool, UP37_5, age=60,
                       fees_accrued_cents=0,
                       keeper_cost_cents=100)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "hard_deviation")
        self.assertEqual(j.deviation_bps, Fraction(75, 2))

    def test_max_age_at_exactly_24h_quiet_market(self):
        pool = opened()
        j = self.judge(pool, FLAT, age=DAY - 1)
        self.assertFalse(j.due)
        self.assertEqual(j.reason, "not_due")
        j = self.judge(pool, FLAT, age=DAY)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "max_age")
        self.assertEqual(j.deviation_bps, Fraction(0))

    def test_breaker_stress_when_centre_not_booked_in_it(self):
        # Genesis centre was booked calm, so a breaker
        # makes a stress-tier booking due at once, however
        # young and quiet the centre is.
        pool = opened()
        refused = pool.recentre(
            signed(selection(stress=True, breaker=True)),
            stress_fired=True, breaker_active=None, now=NOW)
        self.assertFalse(refused.applied)
        j = self.judge(pool, FLAT, age=60, breaker_active=True)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "breaker_stress")

    def test_breaker_hold_then_refresh_at_one_hour(self):
        pool = breaker_booked()
        # The derived trigger is the genesis amm_rate window's
        # own grid end (NOW floored to the minute), so the
        # breaker clears this many seconds after the booking.
        clears = HOUR - NOW % 60
        for age in (600, clears - 1):
            j = self.judge(pool, STRESS_CENTRE, age=age,
                           breaker_active=True)
            self.assertFalse(j.due, age)
            self.assertEqual(j.reason, "breaker_hold")
        # At exactly 1 hour after the trigger the derived
        # breaker itself has cleared ([trigger, trigger+3600));
        # a quiet centre is simply not due. Claiming it still
        # on refuses.
        j = self.judge(pool, STRESS_CENTRE, age=clears)
        self.assertFalse(j.due)
        self.assertEqual(j.reason, "not_due")
        with self.assertRaises(bound_amm.BoundAmmError):
            self.judge(pool, STRESS_CENTRE, age=clears,
                       breaker_active=True)

    def test_malformed_input_refuses_whole(self):
        pool = opened()
        before = snapshot(pool)
        attempts = (
            # bool is not an int for now.
            lambda: pool.recentre_due(*FLAT, now=True),
            lambda: pool.recentre_due(*FLAT, now="soon"),
            # now before the centre booking: negative age,
            # refused rather than clamped.
            lambda: pool.recentre_due(*FLAT, now=NOW - 1),
            # Half a fees guard, either half.
            lambda: pool.recentre_due(
                *FLAT, now=NOW + HOUR, fees_accrued_cents=1),
            lambda: pool.recentre_due(
                *FLAT, now=NOW + HOUR, keeper_cost_cents=1),
            lambda: pool.recentre_due(
                *FLAT, now=NOW + HOUR, fees_accrued_cents=True,
                keeper_cost_cents=1),
            # Oracle rate must be strict positive ints.
            lambda: pool.recentre_due(0, FLAT[1],
                                      now=NOW + HOUR),
            lambda: pool.recentre_due(FLAT[0], -1,
                                      now=NOW + HOUR),
            lambda: pool.recentre_due(True, FLAT[1],
                                      now=NOW + HOUR),
            # Breaker flag must be a strict bool.
            lambda: pool.recentre_due(*FLAT, now=NOW + HOUR,
                                      breaker_active="yes"),
            lambda: pool.recentre_due(*FLAT, now=NOW + HOUR,
                                      breaker_active=1),
        )
        for attempt in attempts:
            with self.assertRaises(bound_amm.BoundAmmError):
                attempt()
        self.assertEqual(snapshot(pool), before)

    def test_unopened_pool_refuses(self):
        pool = bound()
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.recentre_due(*FLAT, now=NOW)
        self.assertEqual(pool.journal, [])

    def test_judgement_mutates_and_journals_nothing(self):
        pool = opened()
        refused = pool.recentre(
            signed(selection(stress=True, breaker=True)),
            stress_fired=True, breaker_active=None, now=NOW)
        self.assertFalse(refused.applied)
        before = snapshot(pool)
        for oracle_rate, age, kw in (
                (FLAT, HOUR, {}),
                (UP25, HOUR, {}),
                (UP37_5, 60, {}),
                (FLAT, DAY, {}),
                (FLAT, 60, {"breaker_active": True})):
            self.judge(pool, oracle_rate, age=age, **kw)
        self.assertEqual(snapshot(pool), before)
        self.assertEqual(pool.oracle_rate, CENTRE)
        self.assertEqual(pool.cl_reserves,
                         {"EUR": EUR_CENTS, "USD": USD_CENTS})

    def test_hard_deviation_applies_inside_interval(self):
        # The advisory judgement itself gates nothing, and
        # partial cadence enforcement (DECISIONS.md
        # section 15) refuses only below-hard ordinary
        # re-centrings inside the interval: this round is
        # about +185 bps, past the 37.5 bp hard threshold
        # at the 50 bp genesis half-width, so it books at
        # centre age 0 even though a flat rate is not due.
        pool = opened()
        self.assertFalse(self.judge(pool, FLAT, age=60).due)
        moved = signed(
            twap_end=NOW - 60,
            btc_eur_spot_prices={"coinbase": 81_820.0,
                                 "kraken": 81_800.0,
                                 "bitstamp": 81_810.0},
            eur_usd_prices={"ecb": 1.1055, "kraken": 1.1000,
                            "bitstamp": 1.1001})
        result = pool.recentre(moved, stress_fired=False,
                               breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)


class ComposedRecentreDueTest(unittest.TestCase):
    def keeper(self, with_pool=True, open_pool=True):
        keeper = composed.ComposedKeeper(
            engine.Engine(), bound() if with_pool else None)
        if open_pool:
            result = keeper.open_pool(
                signed(), stress_fired=False,
                breaker_active=False, now=NOW, **TERMS)
            assert result.applied, result.failures
        return keeper

    def test_mirror_judges_and_journals_nothing(self):
        keeper = self.keeper()
        before = copy.deepcopy(keeper.journal)
        j = keeper.pool_recentre_due(
            UP25[0], UP25[1], now=NOW + HOUR)
        self.assertTrue(j.due)
        self.assertEqual(j.reason, "trigger")
        self.assertEqual(j.deviation_bps, Fraction(25))
        j = keeper.pool_recentre_due(
            FLAT[0], FLAT[1], now=NOW + HOUR)
        self.assertFalse(j.due)
        self.assertEqual(j.reason, "not_due")
        self.assertEqual(keeper.journal, before)

    def test_mirror_malformed_raises_composed_error(self):
        keeper = self.keeper()
        before = copy.deepcopy(keeper.journal)
        for attempt in (
                lambda: keeper.pool_recentre_due(
                    *FLAT, now=True),
                lambda: keeper.pool_recentre_due(
                    *FLAT, now=NOW - 1),
                lambda: keeper.pool_recentre_due(
                    0, FLAT[1], now=NOW + HOUR),
                lambda: keeper.pool_recentre_due(
                    *FLAT, now=NOW + HOUR,
                    fees_accrued_cents=1)):
            with self.assertRaises(composed.ComposedError):
                attempt()
        self.assertEqual(keeper.journal, before)

    def test_mirror_without_pool_refuses(self):
        keeper = self.keeper(with_pool=False, open_pool=False)
        with self.assertRaises(composed.ComposedError):
            keeper.pool_recentre_due(*FLAT, now=NOW)

    def test_mirror_unopened_pool_refuses(self):
        keeper = self.keeper(open_pool=False)
        with self.assertRaises(composed.ComposedError):
            keeper.pool_recentre_due(*FLAT, now=NOW)
        self.assertEqual(keeper.journal, [])


if __name__ == "__main__":
    unittest.main()
