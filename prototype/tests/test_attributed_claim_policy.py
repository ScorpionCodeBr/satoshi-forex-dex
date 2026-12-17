# Offline tests for the attributed-claim authorization/
# cadence policy judge (attributed_claim_policy.py,
# DECISIONS.md section 17): permissionless unpaid trigger,
# authentication binding identity to payout destination
# on the rollup (not the trigger), advisory cadence due
# at 100,000 sats (sats claims) or 5,000 quote cents of
# value at the booked centre (re-centring keeper cents),
# or at a maximum unclaimed age -- 30 days, except a
# 365-day reminder for the unallocated-LP holder -- zero
# never due, no enforcement gate. The bound/composed
# wiring (recentre_keeper_claim_due /
# pool_recentre_keeper_claim_due, keeper_claim_due,
# hp_claim_due, unallocated_insurance_claim_due,
# unallocated_lp_claim_due_for, a claim below the
# threshold still applying) is covered here too.
#
# Every expected value below is a hand-computed literal:
# 30 days is 30 * 86,400 = 2,592,000 seconds and 365 days
# is 31,536,000; at rate 3/2 quote cents per base cent,
# 2,000 base cents are worth exactly 3,000 quote cents;
# at rate 1/3, 2 base cents are worth 2/3 of a quote cent
# and 3 base cents exactly 1. Wiring fixtures: a SATUSD
# 100.00 vault at BTC $90,000 has collateral per side
# 10,000 * 100,000,000 // 9,000,000 = 111,111 sats, so
# the 1 bp roll fee is 11 sats, the fund takes 5 and the
# keeper remainder is 6; 30 days of stability at
# 500 bps/yr on that side is 456 sats payable, of which
# the fund takes floor(20%) = 91 and the hedge provider
# 365. A SATEUR 10,000.00 mint at BTC/EUR 83,333.33 has
# collateral per side 12,001,110 sats and a 10 bp mint
# fee of 12,001 sats; the fund takes floor(half) =
# 6,000, the unallocated half is 6,001, split LP
# floor(80%) = 4,800 / insurance remainder 1,201, and
# the sole genesis holder's claimable is 4,799 (the
# fee-per-share index floors 1 sat into the residual).
# The bound pool fixture is test_recentre_keeper.py's:
# a 10,000,000 base-to-quote swap fees 5,397 USD cents,
# LP 4,317, carve 215, so a due re-centring pays the
# 200 quote-cent cap to the keeper and leaves 15.
#
# Rounds are built and signed exactly as in
# test_composed_lp.py / test_recentre_keeper.py.

import copy
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0,
                str(Path(__file__).resolve().parent.parent
                    / "oracle"))

import amm  # noqa: E402
import attestation_v2  # noqa: E402
import attributed_claim_policy as policy  # noqa: E402
import bound_amm  # noqa: E402
import composed  # noqa: E402
import engine  # noqa: E402
import lifecycle  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

NOW = 1_796_990_000
ORACLE_SET_ID = "ab" * 32
TIER_SECRETS = {"normal": (11).to_bytes(32, "big"),
                "stress": (13).to_bytes(32, "big")}
TIER_PUBKEYS = {t: pubkey_from_secret(s)
                for t, s in TIER_SECRETS.items()}
USER_KEY = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5")
HP_KEY = bytes.fromhex(
    "02f9308a019258c31049344f85a89d5229b531c845836f99b08601f113bce036f9")

USD = 100
BASE = 90_000 * USD
DAY = 86_400
EUR_CENTS = 46_296_296
USD_CENTS = 50_000_000
TERMS = dict(cl_base_cents=EUR_CENTS, cl_quote_cents=USD_CENTS,
             cl_range_bps=10, ss_base_cents=EUR_CENTS,
             ss_quote_cents=USD_CENTS, ss_amplification=100)
BOUND_TERMS = dict(TERMS, cl_range_bps=50)


def signed(price_cents=BASE, tier="normal", twap_end=NOW,
           now=NOW, ecb_date="2026-12-10", amm_rate=False,
           **overrides):
    """A calm signed round attesting exactly price_cents."""
    selection = stress_twap.select_attested_price(
        price_cents, price_cents, price_cents, None,
        price_cents)
    if amm_rate:  # amm_rate: 5-minute TWAP (whitepaper s.5)
        # Real 300s selector over a flat per-minute grid window
        # at the hourly attested price; selections are
        # spec-shaped and refuse a forged window (see
        # oracle/tests/test_attestation_v2.py amm_selection).
        price = selection.attested_price_cents
        end = twap_end - (twap_end % 60)
        selection = stress_twap.select_amm_rate(
            [(end - 300 + 60 * i, price) for i in range(6)])
        # Sign the selection's own window: the builder refuses
        # an amm_rate price under any other twap_end.
        twap_end = selection.twap_end
    kwargs = dict(
        selection=selection, twap_end=twap_end,
        btc_usd_spot_prices={"coinbase": 90_010.0,
                             "kraken": 89_990.0,
                             "bitstamp": 90_000.0},
        btc_eur_spot_prices={"coinbase": 83_340.0,
                             "kraken": 83_330.0,
                             "bitstamp": 83_333.33},
        eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                        "bitstamp": 1.0801},
        ecb_date=ecb_date, threshold_tier=tier,
        oracle_set_id=ORACLE_SET_ID, now=now)
    kwargs.update(overrides)
    rnd, halts = attestation_v2.build_round_v2(**kwargs)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS[tier])


def signed_at(epoch, offset=60):
    ecb_date = datetime.datetime.fromtimestamp(
        epoch, datetime.timezone.utc).date().isoformat()
    return signed(twap_end=epoch - offset, now=epoch,
                  ecb_date=ecb_date)


def round_at(epoch, median=1.1001):
    """amm_rate round booked at epoch attesting the given
    EUR/USD median (test_recentre_keeper.py fixture)."""
    overrides = dict(twap_end=epoch - 60, now=epoch,
                     ecb_date=datetime.datetime.fromtimestamp(
                         epoch, datetime.timezone.utc
                     ).date().isoformat())
    if median == 1.1001:
        overrides.update(
            btc_eur_spot_prices={"coinbase": 81_820.0,
                                 "kraken": 81_800.0,
                                 "bitstamp": 81_810.0},
            eur_usd_prices={"ecb": 1.1055, "kraken": 1.1000,
                            "bitstamp": 1.1001})
    return signed(amm_rate=True, **overrides)


class SatsJudgeTest(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(policy.SATS_CLAIM_THRESHOLD_SATS,
                         100_000)
        self.assertEqual(
            policy
            .RECENTRE_KEEPER_CLAIM_THRESHOLD_QUOTE_CENTS,
            5_000)
        self.assertEqual(policy.MAX_UNCLAIMED_AGE_SECONDS,
                         2_592_000)
        self.assertEqual(
            policy.UNALLOCATED_LP_MAX_UNCLAIMED_AGE_SECONDS,
            31_536_000)

    def test_zero_never_due_however_old(self):
        judgement = policy.judge_sats_claim(0)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "zero")
        self.assertEqual(judgement.claimable, 0)
        judgement = policy.judge_sats_claim(
            0, unclaimed_age_seconds=10 * 31_536_000)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "zero")

    def test_threshold_boundary_exact(self):
        judgement = policy.judge_sats_claim(99_999)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        self.assertEqual(judgement.claimable, 99_999)
        self.assertEqual(judgement.threshold, 100_000)
        self.assertEqual(
            judgement.max_unclaimed_age_seconds, 2_592_000)
        judgement = policy.judge_sats_claim(100_000)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "threshold")
        self.assertEqual(judgement.claimable, 100_000)
        judgement = policy.judge_sats_claim(250_000)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "threshold")

    def test_max_age_boundary_exact(self):
        judgement = policy.judge_sats_claim(
            1, unclaimed_age_seconds=2_591_999)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        judgement = policy.judge_sats_claim(
            1, unclaimed_age_seconds=2_592_000)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "max_age")
        self.assertEqual(judgement.claimable, 1)
        # No age asserted: a small claimable is not due.
        judgement = policy.judge_sats_claim(1)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        # Both conditions: the amount rule is primary.
        judgement = policy.judge_sats_claim(
            100_000, unclaimed_age_seconds=2_592_000)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "threshold")

    def test_unallocated_lp_year_reminder(self):
        year = policy.UNALLOCATED_LP_MAX_UNCLAIMED_AGE_SECONDS
        # 30 days does not make a holder claim due.
        judgement = policy.judge_sats_claim(
            1, unclaimed_age_seconds=2_592_000,
            max_unclaimed_age_seconds=year)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        self.assertEqual(
            judgement.max_unclaimed_age_seconds, 31_536_000)
        judgement = policy.judge_sats_claim(
            1, unclaimed_age_seconds=31_535_999,
            max_unclaimed_age_seconds=year)
        self.assertFalse(judgement.due)
        judgement = policy.judge_sats_claim(
            1, unclaimed_age_seconds=31_536_000,
            max_unclaimed_age_seconds=year)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "max_age")

    def test_malformed_refuses_whole(self):
        for bad in (True, False, 100_000.0, "100000", -1,
                    None):
            with self.assertRaises(
                    policy.AttributedClaimPolicyError,
                    msg=repr(bad)):
                policy.judge_sats_claim(bad)
        for bad_age in (True, 2_592_000.0, "30d", -1):
            with self.assertRaises(
                    policy.AttributedClaimPolicyError,
                    msg=repr(bad_age)):
                policy.judge_sats_claim(
                    1, unclaimed_age_seconds=bad_age)
        for bad_max in (True, 2_592_000.0, 0, -1, None):
            with self.assertRaises(
                    policy.AttributedClaimPolicyError,
                    msg=repr(bad_max)):
                policy.judge_sats_claim(
                    1, max_unclaimed_age_seconds=bad_max)


class RecentreKeeperJudgeTest(unittest.TestCase):
    def test_zero_never_due_however_old(self):
        judgement = policy.judge_recentre_keeper_claim(
            0, 0, 1, 1, unclaimed_age_seconds=10 * 2_592_000)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "zero")
        self.assertEqual(judgement.claimable, 0)
        self.assertEqual(judgement.threshold, 5_000)

    def test_threshold_boundary_exact(self):
        judgement = policy.judge_recentre_keeper_claim(
            0, 4_999, 1, 1)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        self.assertEqual(judgement.claimable, 4_999)
        judgement = policy.judge_recentre_keeper_claim(
            0, 5_000, 1, 1)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "threshold")
        self.assertEqual(judgement.claimable, 5_000)

    def test_base_leg_valued_at_centre_rate(self):
        # Rate 3/2: 2,000 base cents = 3,000 quote cents.
        # 3,000 + 1,999 = 4,999, not due; + 2,000 = 5,000.
        judgement = policy.judge_recentre_keeper_claim(
            2_000, 1_999, 3, 2)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.claimable, 4_999)
        judgement = policy.judge_recentre_keeper_claim(
            2_000, 2_000, 3, 2)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "threshold")
        self.assertEqual(judgement.claimable, 5_000)

    def test_fractional_value_judged_exactly(self):
        # Rate 1/3: 4,999 quote + 2 base = 4,999 2/3,
        # below the threshold, reported floored; + 3 base
        # is exactly 5,000, due.
        judgement = policy.judge_recentre_keeper_claim(
            2, 4_999, 1, 3)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        self.assertEqual(judgement.claimable, 4_999)
        judgement = policy.judge_recentre_keeper_claim(
            3, 4_999, 1, 3)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "threshold")
        self.assertEqual(judgement.claimable, 5_000)
        # A positive fraction alone is not zero: 1 base
        # cent at 1/3 floors to 0 but is claimable, and
        # the age rule can make it due.
        judgement = policy.judge_recentre_keeper_claim(
            1, 0, 1, 3)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        self.assertEqual(judgement.claimable, 0)
        judgement = policy.judge_recentre_keeper_claim(
            1, 0, 1, 3, unclaimed_age_seconds=2_592_000)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "max_age")

    def test_max_age_boundary_exact(self):
        judgement = policy.judge_recentre_keeper_claim(
            0, 1, 1, 1, unclaimed_age_seconds=2_591_999)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        judgement = policy.judge_recentre_keeper_claim(
            0, 1, 1, 1, unclaimed_age_seconds=2_592_000)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "max_age")
        self.assertEqual(
            judgement.max_unclaimed_age_seconds, 2_592_000)

    def test_malformed_refuses_whole(self):
        for args in ((True, 0, 1, 1), (0, -1, 1, 1),
                     (0, 5_000.0, 1, 1), (0, 0, 0, 1),
                     (0, 0, 1, 0), (0, 0, -1, 1),
                     (0, 0, True, 1), (0, 0, 1, 1.5)):
            with self.assertRaises(
                    policy.AttributedClaimPolicyError,
                    msg=repr(args)):
                policy.judge_recentre_keeper_claim(*args)
        for bad_age in (True, 2_592_000.0, -1):
            with self.assertRaises(
                    policy.AttributedClaimPolicyError,
                    msg=repr(bad_age)):
                policy.judge_recentre_keeper_claim(
                    0, 1, 1, 1,
                    unclaimed_age_seconds=bad_age)


def make_composed_with_mint():
    pool = bound_amm.BoundAmm(
        "pool-eur-usd", "EUR", "USD",
        oracle_set_id=ORACLE_SET_ID,
        tier_pubkeys=TIER_PUBKEYS)
    keeper = composed.ComposedKeeper(engine.Engine(), pool)
    opened = keeper.open_pool(
        signed(amm_rate=True), stress_fired=False,
        breaker_active=False, now=NOW,
        genesis_lp_holder="alice", **TERMS)
    assert opened.applied, opened.failures
    keeper.engine.open_vault(
        "in-vault", currency="EUR", mint_cents=1_000_000,
        user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
        oracle_set_id=ORACLE_SET_ID,
        tier_pubkeys=TIER_PUBKEYS)
    minted = keeper.mint(
        "in-vault", signed(twap_end=NOW - 300),
        stress_fired=False, breaker_active=False, now=NOW)
    assert minted.applied, minted.failures
    return keeper


def make_keeper_hp():
    keeper = composed.ComposedKeeper(engine.Engine())
    for vault_id in ("v-roll", "v-redeem"):
        keeper.engine.open_vault(
            vault_id, currency="USD", mint_cents=10_000,
            user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
            oracle_set_id=ORACLE_SET_ID,
            tier_pubkeys=TIER_PUBKEYS)
        minted = keeper.mint(
            vault_id, signed(twap_end=NOW - 300),
            stress_fired=False, breaker_active=False, now=NOW)
        assert minted.applied, minted.failures
    maturity = NOW + lifecycle.MATURITY_SECONDS
    rolled = keeper.roll(
        "v-roll", "v-roll-2", signed_at(maturity),
        stress_fired=False, breaker_active=False,
        now=maturity, keeper_id="keeper-a")
    assert rolled.applied, rolled.failures
    at = NOW + 30 * DAY
    redeemed = keeper.redeem(
        "v-redeem", signed_at(at), stress_fired=False,
        breaker_active=False, now=at, rate_bps=500,
        hp_id="hp-a")
    assert redeemed.applied, redeemed.failures
    return keeper


class ComposedWiringTest(unittest.TestCase):
    def test_unallocated_claims_due_advisory_no_gate(self):
        keeper = make_composed_with_mint()
        # Fixture claimable (header): insurance 1,201 sats,
        # alice 4,799 sats, both below 100,000.
        before = keeper.to_dict()
        judgement = keeper.unallocated_insurance_claim_due(
            "EUR")
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        self.assertEqual(judgement.claimable, 1_201)
        self.assertEqual(judgement.threshold, 100_000)
        aged = keeper.unallocated_insurance_claim_due(
            "EUR", unclaimed_age_seconds=2_592_000)
        self.assertTrue(aged.due)
        self.assertEqual(aged.reason, "max_age")
        judgement = keeper.unallocated_lp_claim_due_for(
            "EUR", "alice")
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.claimable, 4_799)
        self.assertEqual(
            judgement.max_unclaimed_age_seconds, 31_536_000)
        # 30 days does not make the holder claim due; the
        # 365-day reminder does.
        judgement = keeper.unallocated_lp_claim_due_for(
            "EUR", "alice", unclaimed_age_seconds=2_592_000)
        self.assertFalse(judgement.due)
        judgement = keeper.unallocated_lp_claim_due_for(
            "EUR", "alice", unclaimed_age_seconds=31_536_000)
        self.assertTrue(judgement.due)
        self.assertEqual(judgement.reason, "max_age")
        # Judging journals and mutates nothing.
        self.assertEqual(keeper.to_dict(), before)
        # No enforcement gate: the below-threshold claims
        # still apply exactly as before section 17.
        entry = keeper.claim_unallocated_insurance("EUR")
        self.assertEqual(entry["amount_sats"], 1_201)
        judgement = keeper.unallocated_insurance_claim_due(
            "EUR", unclaimed_age_seconds=10 * 2_592_000)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "zero")
        entry = keeper.claim_unallocated_lp_for(
            "alice", "EUR")
        self.assertEqual(entry["amount_sats"], 4_799)

    def test_keeper_hp_due_advisory_no_gate(self):
        keeper = make_keeper_hp()
        # Fixture claimable (header): keeper 6 sats,
        # hedge provider 365 sats, both below 100,000.
        before = keeper.to_dict()
        judgement = keeper.keeper_claim_due(
            "USD", "keeper-a")
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        self.assertEqual(judgement.claimable, 6)
        aged = keeper.keeper_claim_due(
            "USD", "keeper-a",
            unclaimed_age_seconds=2_592_000)
        self.assertTrue(aged.due)
        self.assertEqual(aged.reason, "max_age")
        judgement = keeper.hp_claim_due("USD", "hp-a")
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.claimable, 365)
        aged = keeper.hp_claim_due(
            "USD", "hp-a", unclaimed_age_seconds=2_592_000)
        self.assertTrue(aged.due)
        self.assertEqual(aged.reason, "max_age")
        self.assertEqual(keeper.to_dict(), before)
        # Below-threshold claims still apply.
        entry = keeper.claim_keeper_fees("USD", "keeper-a")
        self.assertEqual(entry["amount_sats"], 6)
        entry = keeper.claim_hp_fees("USD", "hp-a")
        self.assertEqual(entry["amount_sats"], 365)
        judgement = keeper.keeper_claim_due(
            "USD", "keeper-a",
            unclaimed_age_seconds=10 * 2_592_000)
        self.assertEqual(judgement.reason, "zero")

    def test_none_unknown_malformed_refuse_whole(self):
        keeper = make_composed_with_mint()
        before = keeper.to_dict()
        calls = (
            # None identity: no payee, never the triggerer's.
            lambda: keeper.keeper_claim_due("EUR", None),
            lambda: keeper.hp_claim_due("EUR", None),
            lambda: keeper.unallocated_lp_claim_due_for(
                "EUR", None),
            lambda: keeper.pool_recentre_keeper_claim_due(
                None),
            # Unknown identity / holder / currency.
            lambda: keeper.keeper_claim_due("EUR", "nobody"),
            lambda: keeper.hp_claim_due("EUR", "nobody"),
            lambda: keeper.unallocated_lp_claim_due_for(
                "EUR", "nobody"),
            lambda: keeper.pool_recentre_keeper_claim_due(
                "nobody"),
            lambda: keeper.unallocated_insurance_claim_due(
                "JPY"),
            lambda: keeper.keeper_claim_due("JPY", "k"),
            # Malformed age.
            lambda: keeper.unallocated_insurance_claim_due(
                "EUR", unclaimed_age_seconds=True),
            lambda: keeper.unallocated_lp_claim_due_for(
                "EUR", "alice", unclaimed_age_seconds=-1),
            lambda: keeper.unallocated_insurance_claim_due(
                "EUR", unclaimed_age_seconds=2_592_000.0),
        )
        for call in calls:
            with self.assertRaises(composed.ComposedError):
                call()
            self.assertEqual(keeper.to_dict(), before)


class BoundWiringTest(unittest.TestCase):
    def make_pool_with_bounty(self):
        pool = bound_amm.BoundAmm(
            "pool-eur-usd", "EUR", "USD",
            oracle_set_id=ORACLE_SET_ID,
            tier_pubkeys=TIER_PUBKEYS)
        opened = pool.open(
            signed(amm_rate=True), stress_fired=False,
            breaker_active=False, now=NOW,
            genesis_lp_holder="alice", **BOUND_TERMS)
        assert opened.applied, opened.failures
        pool.swap(amm.BASE_TO_QUOTE, 10_000_000)
        result = pool.recentre(
            round_at(NOW + 60), stress_fired=False,
            breaker_active=False, now=NOW + 60,
            keeper_id="keeper-1")
        assert result.applied, result.failures
        return pool

    def test_recentre_keeper_claim_due_advisory_no_gate(self):
        pool = self.make_pool_with_bounty()
        # Fixture claimable (header): EUR 0 / USD 200, so
        # the value at the booked centre is exactly 200
        # quote cents, below the 5,000 threshold.
        self.assertEqual(
            pool.recentre_keeper_claimable("keeper-1"),
            {"EUR": 0, "USD": 200})
        before = pool.to_dict()
        judgement = pool.recentre_keeper_claim_due(
            "keeper-1")
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        self.assertEqual(judgement.claimable, 200)
        self.assertEqual(judgement.threshold, 5_000)
        aged = pool.recentre_keeper_claim_due(
            "keeper-1", unclaimed_age_seconds=2_592_000)
        self.assertTrue(aged.due)
        self.assertEqual(aged.reason, "max_age")
        for bad in (None, "nobody", "", 123, True):
            with self.assertRaises(bound_amm.BoundAmmError,
                                   msg=repr(bad)):
                pool.recentre_keeper_claim_due(bad)
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.recentre_keeper_claim_due(
                "keeper-1", unclaimed_age_seconds=True)
        # Judging journals and mutates nothing.
        self.assertEqual(pool.to_dict(), before)
        # No enforcement gate: the below-threshold claim
        # still applies exactly as before section 17.
        result = pool.claim_recentre_keeper_fees("keeper-1")
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents), (0, 200))
        judgement = pool.recentre_keeper_claim_due(
            "keeper-1",
            unclaimed_age_seconds=10 * 2_592_000)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "zero")
        loaded = bound_amm.BoundAmm.from_dict(
            copy.deepcopy(pool.to_dict()))
        self.assertEqual(loaded.to_dict(), pool.to_dict())


class _BadRepr:
    def __repr__(self):
        raise RuntimeError("hostile repr")


class AdversarialInputRegressionTest(unittest.TestCase):
    """Phase 3 preparation, twelfth part
    (scripts/verify_policy_properties.py): malformed values
    must refuse with this module's error, never leak a
    foreign exception from rendering the value, and a
    judgement is a spec-shaped value."""

    def test_hostile_repr_refuses_with_module_error(self):
        with self.assertRaises(policy.AttributedClaimPolicyError):
            policy.judge_sats_claim(_BadRepr())
        with self.assertRaises(policy.AttributedClaimPolicyError):
            policy.judge_recentre_keeper_claim(0, 0, _BadRepr(), 1)

    def test_huge_negative_int_refuses_with_module_error(self):
        # More than 4,300 digits: a bare repr in the message
        # leaked ValueError from the int-to-string limit.
        with self.assertRaises(policy.AttributedClaimPolicyError) \
                as ctx:
            policy.judge_sats_claim(-(10 ** 5000))
        self.assertLessEqual(len(str(ctx.exception)), 200)

    def test_huge_string_message_is_bounded(self):
        with self.assertRaises(policy.AttributedClaimPolicyError) \
                as ctx:
            policy.judge_sats_claim("x" * 100_000)
        self.assertLessEqual(len(str(ctx.exception)), 200)

    def test_forged_judgement_refuses(self):
        base = dict(due=True, reason="threshold",
                    claimable=100_000, threshold=100_000,
                    max_unclaimed_age_seconds=2_592_000)
        for patch in (dict(due=1), dict(reason="bogus"),
                      dict(due=False), dict(claimable=100_000.0),
                      dict(threshold=9_999),
                      dict(claimable=99_999)):
            with self.subTest(patch=patch):
                with self.assertRaises(
                        policy.AttributedClaimPolicyError):
                    policy.AttributedClaimJudgement(
                        **{**base, **patch})

    def test_huge_valid_claimable_repr_is_bounded(self):
        judgement = policy.judge_sats_claim(10 ** 100_000)
        self.assertTrue(judgement.due)
        self.assertLessEqual(len(repr(judgement)), 200)


if __name__ == "__main__":
    unittest.main()
