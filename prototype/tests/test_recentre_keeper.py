# Offline tests for re-centring keeper pay
# (DECISIONS.md section 14): the LP pays through a
# pre-funded bucket carved from the LP slice of swap
# fees at accrual (genesis terms, default 5% of the LP
# slice with a 200 quote-cent bounty cap), paid only on
# a due re-centring to the keeper recorded at that
# recentre, eligibility judged in bound_amm.py from
# journaled inputs with recentre_policy.judge semantics
# and re-judged on replay, claimed whole in kind by
# claim_recentre_keeper_fees / claim_pool_recentre_
# keeper_fees (the router deliberately does not expose
# it). Legacy genesis/recentre journals load with
# carve 0 / keeper None / payout 0.
#
# Also partial cadence enforcement (DECISIONS.md
# section 15, option B): BoundAmm.recentre refuses
# pre-booking -- round unburned, nothing journaled --
# a breaker_hold re-centring, or an ordinary one inside
# the 30-minute minimum interval (1,800s, section 11)
# below the hard threshold min(50 bps, 75% of the
# half-width) -- 37.5 bps at the bound pool's 50 bp
# half-width. Everything else books: due reasons pay,
# not_due / deferred_fees at or past 1,800s apply
# paying 0. Boundary literals below are the section 11
# numbers themselves (1,799 / 1,800s, 3,600s breaker
# hour), never the judge's formulas restated.
#
# Expected values are hand-computed literals, never the
# implementation's formulas restated. Pool-level pool:
# rate 1, CL and stableswap each 10,000,000/10,000,000
# cents (test_amm_claims.py arithmetic): a 2,000,000
# base-to-quote swap fees 999 USD cents, split 799 LP /
# 200 insurance; the following 2,000,000 quote-to-base
# swap fees 1,000 EUR cents, split 800 / 200. The
# default carve is floor(5% of cumulative LP): USD
# floor(799*5/100) = 39, EUR floor(800*5/100) = 40, so
# the bucket is EUR 40 / USD 39 and the sole LP's net
# claimable is 760 / 760. Bound pool: genesis centre
# 9,100,000/8,425,146 at booked_at = NOW, half-width
# 50 bps (soft trigger 25, hard 37.5); a 10,000,000
# base-to-quote swap fees 5,397 USD cents, LP
# floor(5397*80/100) = 4,317, carve floor(4317*5/100)
# = 215 USD cents in the bucket, so a due bounty pays
# the 200 cap and leaves 15. Rounds at a later epoch
# attest EUR/USD medians 1.0801 (flat, deviation under
# 1 bp), 1.0830 (about +26 bps: soft trigger, not
# hard) and 1.1001 (about +185 bps: hard override).
# Composed pool (test_composed_lp.py terms): a
# 1,000,000 base-to-quote AMM swap fees 540 USD cents,
# LP 432, carve floor(432*5/100) = 21.
#
# Rounds are built and signed exactly as in
# test_bound_amm.py (attestation_v2.build_round_v2 +
# oracle.sign_round under the tier keys): no signing
# shortcut bypasses attestation_v2 validation.

import copy
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import amm  # noqa: E402
import attestation_v2  # noqa: E402
import bound_amm  # noqa: E402
import composed  # noqa: E402
import engine  # noqa: E402
import oracle  # noqa: E402
import router  # noqa: E402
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
EUR_CENTS = 46_296_296
USD_CENTS = 50_000_000
BOUND_TERMS = dict(
    cl_base_cents=EUR_CENTS, cl_quote_cents=USD_CENTS,
    cl_range_bps=50, ss_base_cents=EUR_CENTS,
    ss_quote_cents=USD_CENTS, ss_amplification=100)
COMPOSED_TERMS = dict(BOUND_TERMS, cl_range_bps=10)
HOUR = 3600
DAY = 86_400


def hourly_selection(stress=False, breaker=False):
    if stress and breaker:
        return stress_twap.select_attested_price(
            63_000 * USD, 44_100 * USD, 53_550 * USD, 4_646_250,
            76_500 * USD)
    if stress:
        return stress_twap.select_attested_price(
            BASE, 63_000 * USD, 76_500 * USD, 66_375 * USD, BASE)
    return stress_twap.select_attested_price(
        BASE, 92_000 * USD, 91_000 * USD, None,
        70_000 * USD if breaker else BASE)


def selection(stress=False, breaker=False):
    # Same attested price, produced by the real 300s
    # selector over a flat per-minute grid window;
    # selections are spec-shaped and refuse a forged
    # window. Stress/breaker stay the keeper's hourly
    # readings, passed explicitly by callers at booking.
    price = hourly_selection(stress, breaker).attested_price_cents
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


def ecb_date(epoch):
    return datetime.datetime.fromtimestamp(
        epoch, datetime.timezone.utc).date().isoformat()


def round_at(epoch, median=1.0801, stress=False,
             breaker=False):
    """amm_rate round booked at epoch attesting the
    given EUR/USD median (header deviations)."""
    overrides = dict(twap_end=epoch - 60, now=epoch,
                     ecb_date=ecb_date(epoch))
    if median == 1.1001:
        overrides.update(
            btc_eur_spot_prices={"coinbase": 81_820.0,
                                 "kraken": 81_800.0,
                                 "bitstamp": 81_810.0},
            eur_usd_prices={"ecb": 1.1055, "kraken": 1.1000,
                            "bitstamp": 1.1001})
    elif median != 1.0801:
        overrides["eur_usd_prices"] = {
            "ecb": median + 0.0055, "kraken": median - 0.0001,
            "bitstamp": median}
    return signed(selection(stress=stress, breaker=breaker),
                  tier="stress" if stress else "normal",
                  **overrides)


def rechain(entries, hash_fn):
    prev = "0" * 64
    for entry in entries:
        entry["prev_hash"] = prev
        entry["entry_hash"] = hash_fn(entry)
        prev = entry["entry_hash"]
    return entries


def strip_keeper_fields(journal):
    """Remove section 14 fields from genesis/pool_open
    and recentre/pool_recentre entries only, producing
    the legacy shapes (breaker_active on swap/deposit/
    pool_open entries is section 10 context and stays)."""
    for entry in journal:
        if entry["kind"] in ("genesis", "pool_open"):
            fields = ("recentre_keeper_carve_percent",
                      "recentre_keeper_bounty_cap_quote_cents")
        elif entry["kind"] == "pool_recentre":
            fields = ("keeper_id",)
        elif entry["kind"] == "recentre":
            fields = ("keeper_id", "keeper_due_reason",
                      "keeper_bounty_base_cents",
                      "keeper_bounty_quote_cents",
                      "keeper_bucket_base_cents",
                      "keeper_bucket_quote_cents",
                      "centre_age_seconds",
                      "centre_booked_during_breaker",
                      "breaker_active",
                      "fees_accrued_quote_cents",
                      "keeper_cost_quote_cents")
        else:
            continue
        for field in fields:
            entry.pop(field, None)


# -- pool level -------------------------------------------------------


def amm_pool(holder="alice", **terms):
    return amm.HybridAmm(
        "EUR", "USD", oracle_rate_num=1, oracle_rate_den=1,
        cl_base_cents=10_000_000, cl_quote_cents=10_000_000,
        cl_range_bps=100, ss_base_cents=10_000_000,
        ss_quote_cents=10_000_000, ss_amplification=100,
        genesis_lp_holder=holder, **terms)


def amm_pool_with_bucket(**terms):
    state = amm_pool(**terms)
    state.swap(amm.BASE_TO_QUOTE, 2_000_000)
    state.swap(amm.QUOTE_TO_BASE, 2_000_000)
    return state


class AmmKeeperTest(unittest.TestCase):
    def test_carve_accrual_exact_cents_default_terms(self):
        state = amm_pool()
        genesis = state.journal[0]
        self.assertEqual(
            genesis["recentre_keeper_carve_percent"], 5)
        self.assertEqual(
            genesis["recentre_keeper_bounty_cap_quote_cents"],
            200)
        self.assertEqual(state.recentre_keeper_carve_percent, 5)
        self.assertEqual(
            state.recentre_keeper_bounty_cap_quote_cents, 200)
        state.swap(amm.BASE_TO_QUOTE, 2_000_000)
        # Fee 999: LP 799, carve 39, LP net 760 (header).
        self.assertEqual(state.recentre_keeper_bucket,
                         {"EUR": 0, "USD": 39})
        self.assertEqual(state.recentre_keeper_allocation,
                         {"EUR": 0, "USD": 39})
        self.assertEqual(state.lp_claimable("alice"),
                         {"EUR": 0, "USD": 760})
        state.swap(amm.QUOTE_TO_BASE, 2_000_000)
        # Fee 1,000 EUR: LP 800, carve 40, net 760.
        self.assertEqual(state.recentre_keeper_bucket,
                         {"EUR": 40, "USD": 39})
        self.assertEqual(state.lp_claimable("alice"),
                         {"EUR": 760, "USD": 760})
        claims = state.fee_claim_balances
        self.assertEqual(claims["EUR"]["lp_outstanding"], 760)
        self.assertEqual(
            claims["EUR"]["recentre_keeper_allocation"], 40)
        self.assertEqual(
            claims["USD"]["recentre_keeper_bucket"], 39)

    def test_carve_cumulative_rounding(self):
        # Six 20,000-cent swaps each fee 9 USD cents
        # (gross 19,999/19,998/19,997). Cumulative LP
        # 7/14/21/28/36/43; cumulative carve
        # floor(LP*5/100) = 0/0/1/1/1/2. A per-swap carve
        # would floor to 0 every time and never carve.
        state = amm_pool()
        buckets = []
        claimable = []
        for _ in range(6):
            state.swap(amm.BASE_TO_QUOTE, 20_000)
            buckets.append(
                state.recentre_keeper_bucket["USD"])
            claimable.append(
                state.lp_claimable("alice")["USD"])
        self.assertEqual(buckets, [0, 0, 1, 1, 1, 2])
        # LP net = cumulative LP minus carve, sole holder.
        self.assertEqual(claimable, [7, 14, 20, 27, 35, 41])

    def test_bounty_cap_not_binding_pays_bucket_whole(self):
        state = amm_pool_with_bucket()
        entry = state.recentre(
            1, 1, keeper_id="keeper-1",
            keeper_due_reason="trigger")
        # Bucket value 79 quote cents, under the 200 cap:
        # paid whole, in kind, exactly.
        self.assertEqual(entry["keeper_bounty_base_cents"], 40)
        self.assertEqual(entry["keeper_bounty_quote_cents"], 39)
        self.assertEqual(entry["keeper_bucket_base_cents"], 0)
        self.assertEqual(entry["keeper_bucket_quote_cents"], 0)
        self.assertEqual(state.recentre_keeper_bucket,
                         {"EUR": 0, "USD": 0})
        self.assertEqual(
            state.recentre_keeper_claimable("keeper-1"),
            {"EUR": 40, "USD": 39})
        self.assertEqual(state.recentre_keeper_ids,
                         ("keeper-1",))

    def test_bounty_cap_binding_pro_rata_multi_currency(self):
        # Explicit genesis cap 50 against bucket EUR 40 /
        # USD 39 at rate 1 (value 79): pro-rata by value
        # share, floored -- base floor(50*40/79) = 25,
        # quote floor(50*39/79) = 24; paid value 49, the
        # flooring remainder and excess stay in bucket.
        state = amm_pool_with_bucket(
            recentre_keeper_bounty_cap_quote_cents=50)
        entry = state.recentre(
            1, 1, keeper_id="keeper-1",
            keeper_due_reason="hard_deviation")
        self.assertEqual(entry["keeper_bounty_base_cents"], 25)
        self.assertEqual(entry["keeper_bounty_quote_cents"], 24)
        self.assertEqual(state.recentre_keeper_bucket,
                         {"EUR": 15, "USD": 15})
        self.assertEqual(
            state.recentre_keeper_claimable("keeper-1"),
            {"EUR": 25, "USD": 24})

    def test_bounty_cap_binding_at_new_centre_rate(self):
        # Same bucket, cap 50, re-centring to rate 2: bucket
        # value at the new rate is 39 + 40*2 = 119 quote
        # cents; base floor(50*40/119) = 16, quote
        # floor(50*39/119) = 16; paid value 16*2+16 = 48.
        state = amm_pool_with_bucket(
            recentre_keeper_bounty_cap_quote_cents=50)
        entry = state.recentre(
            2, 1, keeper_id="keeper-1",
            keeper_due_reason="max_age")
        self.assertEqual(entry["keeper_bounty_base_cents"], 16)
        self.assertEqual(entry["keeper_bounty_quote_cents"], 16)
        self.assertEqual(state.recentre_keeper_bucket,
                         {"EUR": 24, "USD": 23})

    def test_due_reasons_pay_not_due_reasons_pay_zero(self):
        for reason in ("breaker_stress", "hard_deviation",
                       "trigger", "max_age"):
            state = amm_pool_with_bucket()
            entry = state.recentre(
                1, 1, keeper_id="k", keeper_due_reason=reason)
            self.assertEqual(
                (entry["keeper_bounty_base_cents"],
                 entry["keeper_bounty_quote_cents"]),
                (40, 39), reason)
        for reason in ("breaker_hold", "min_interval",
                       "deferred_fees", "not_due", None):
            state = amm_pool_with_bucket()
            rate_before = state.oracle_rate
            entry = state.recentre(
                2, 1, keeper_id="k", keeper_due_reason=reason)
            # The re-centring itself still applies; only
            # the payout is gated. Bucket preserved.
            self.assertEqual(state.oracle_rate, (2, 1), reason)
            self.assertNotEqual(rate_before, (2, 1))
            self.assertEqual(
                (entry["keeper_bounty_base_cents"],
                 entry["keeper_bounty_quote_cents"]),
                (0, 0), reason)
            self.assertEqual(state.recentre_keeper_bucket,
                             {"EUR": 40, "USD": 39}, reason)
            self.assertEqual(state.recentre_keeper_ids, (),
                             reason)

    def test_keeper_none_due_pays_zero_preserves_bucket(self):
        state = amm_pool_with_bucket()
        entry = state.recentre(
            1, 1, keeper_id=None, keeper_due_reason="trigger")
        self.assertIsNone(entry["keeper_id"])
        self.assertEqual(entry["keeper_bounty_base_cents"], 0)
        self.assertEqual(entry["keeper_bounty_quote_cents"], 0)
        self.assertEqual(state.recentre_keeper_bucket,
                         {"EUR": 40, "USD": 39})

    def test_zero_bucket_due_recentre_pays_zero_applies(self):
        state = amm_pool()
        entry = state.recentre(
            2, 1, keeper_id="k",
            keeper_due_reason="hard_deviation")
        self.assertEqual(state.oracle_rate, (2, 1))
        self.assertEqual(
            (entry["keeper_bounty_base_cents"],
             entry["keeper_bounty_quote_cents"]), (0, 0))
        self.assertEqual(state.recentre_keeper_ids, ())

    def test_malformed_keeper_or_reason_refuses_whole(self):
        for bad in ("", "   ", 123, True, b"k", ["k"]):
            state = amm_pool_with_bucket()
            before = state.to_dict()
            with self.assertRaises(amm.AmmError):
                state.recentre(
                    2, 1, keeper_id=bad,
                    keeper_due_reason="trigger")
            self.assertEqual(state.to_dict(), before, bad)
        state = amm_pool_with_bucket()
        before = state.to_dict()
        with self.assertRaises(amm.AmmError):
            state.recentre(2, 1, keeper_id="k",
                           keeper_due_reason="whenever")
        self.assertEqual(state.to_dict(), before)

    def test_claim_whole_bucket_then_second_refuses(self):
        state = amm_pool_with_bucket()
        state.recentre(1, 1, keeper_id="keeper-1",
                       keeper_due_reason="trigger")
        fees_before = state.fee_balances
        self.assertEqual(
            state.claim_recentre_keeper_fees("keeper-1"),
            (40, 39))
        # Fee balances drop by exactly the payout.
        self.assertEqual(state.fee_balances, {
            "EUR": fees_before["EUR"] - 40,
            "USD": fees_before["USD"] - 39})
        self.assertEqual(
            state.recentre_keeper_claimable("keeper-1"),
            {"EUR": 0, "USD": 0})
        self.assertEqual(state.recentre_keeper_paid,
                         {"EUR": 40, "USD": 39})
        before = state.to_dict()
        for bad_call in (
                lambda: state.claim_recentre_keeper_fees(
                    "keeper-1"),
                lambda: state.claim_recentre_keeper_fees(
                    "nobody"),
                lambda: state.claim_recentre_keeper_fees(None),
                lambda: state.claim_recentre_keeper_fees(""),
                lambda: state.claim_recentre_keeper_fees(123),
                lambda: state.claim_recentre_keeper_fees(True)):
            with self.assertRaises(amm.AmmError):
                bad_call()
            self.assertEqual(state.to_dict(), before)

    def test_conservation_identity(self):
        state = amm_pool_with_bucket()
        state.recentre(1, 1, keeper_id="k",
                       keeper_due_reason="trigger")
        state.claim_recentre_keeper_fees("k")
        state.claim_lp_fees("alice")
        state.claim_insurance_fees()
        for currency in ("EUR", "USD"):
            claims = state.fee_claim_balances[currency]
            # Keeper allocation decomposes exactly.
            self.assertEqual(
                claims["recentre_keeper_allocation"],
                claims["recentre_keeper_bucket"]
                + claims["recentre_keeper_claimable"]
                + claims["recentre_keeper_paid"], currency)
            # Fee balance: dust + outstanding slices +
            # keeper bucket/claimable. Dust is the
            # recentre rounding in the quote fee balance.
            dust = state.fee_balances[currency] \
                - state.swap_fee_balances[currency] \
                + claims["lp_paid"] \
                + claims["insurance_paid"] \
                + claims["recentre_keeper_paid"]
            self.assertGreaterEqual(dust, 0, currency)
            self.assertEqual(
                state.fee_balances[currency],
                dust + claims["lp_outstanding"]
                + claims["insurance_outstanding"]
                + claims["protocol_outstanding"]
                + claims["recentre_keeper_bucket"]
                + claims["recentre_keeper_claimable"],
                currency)
        loaded = amm.HybridAmm.from_dict(
            copy.deepcopy(state.to_dict()))
        self.assertEqual(loaded.to_dict(), state.to_dict())

    def test_legacy_genesis_carves_zero_forever(self):
        state = amm_pool(
            recentre_keeper_carve_percent=None,
            recentre_keeper_bounty_cap_quote_cents=None)
        genesis = state.journal[0]
        self.assertNotIn("recentre_keeper_carve_percent",
                         genesis)
        self.assertEqual(state.recentre_keeper_carve_percent, 0)
        state.swap(amm.BASE_TO_QUOTE, 2_000_000)
        state.swap(amm.QUOTE_TO_BASE, 2_000_000)
        self.assertEqual(state.recentre_keeper_bucket,
                         {"EUR": 0, "USD": 0})
        # The LP keeps the whole slice, as before section 14.
        self.assertEqual(state.lp_claimable("alice"),
                         {"EUR": 800, "USD": 799})
        entry = state.recentre(
            1, 1, keeper_id="k", keeper_due_reason="trigger")
        self.assertEqual(
            (entry["keeper_bounty_base_cents"],
             entry["keeper_bounty_quote_cents"]), (0, 0))
        loaded = amm.HybridAmm.from_dict(
            copy.deepcopy(state.to_dict()))
        self.assertEqual(loaded.to_dict(), state.to_dict())
        self.assertEqual(loaded.recentre_keeper_carve_percent, 0)

    def test_legacy_journal_shape_loads_unchanged(self):
        # A pre-section-14 journal: carve-0 pool whose
        # genesis/recentre entries carry no keeper fields.
        state = amm_pool(recentre_keeper_carve_percent=0,
                         recentre_keeper_bounty_cap_quote_cents=0)
        state.swap(amm.BASE_TO_QUOTE, 2_000_000)
        state.swap(amm.QUOTE_TO_BASE, 2_000_000)
        state.recentre(1, 1)
        data = copy.deepcopy(state.to_dict())
        strip_keeper_fields(data["journal"])
        rechain(data["journal"], amm._entry_hash)
        loaded = amm.HybridAmm.from_dict(data)
        self.assertEqual(loaded.to_dict(), data)
        self.assertEqual(loaded.recentre_keeper_bucket,
                         {"EUR": 0, "USD": 0})
        self.assertEqual(loaded.lp_claimable("alice"),
                         {"EUR": 800, "USD": 799})

    def test_forged_bounty_or_reason_fails_rechained(self):
        state = amm_pool_with_bucket()
        state.recentre(1, 1, keeper_id="k",
                       keeper_due_reason="trigger")
        for field, forged in (
                ("keeper_bounty_quote_cents", 38),
                ("keeper_bucket_quote_cents", 1),
                ("keeper_due_reason", "not_due")):
            data = copy.deepcopy(state.to_dict())
            data["journal"][-1][field] = forged
            rechain(data["journal"], amm._entry_hash)
            with self.assertRaises(amm.AmmError, msg=field):
                amm.HybridAmm.from_dict(data)

    def test_genesis_terms_validation(self):
        for terms in (
                dict(recentre_keeper_carve_percent=-1),
                dict(recentre_keeper_carve_percent=101),
                dict(recentre_keeper_carve_percent=True),
                dict(recentre_keeper_carve_percent=5.0),
                dict(recentre_keeper_bounty_cap_quote_cents=-1),
                dict(recentre_keeper_bounty_cap_quote_cents=True),
                dict(recentre_keeper_carve_percent=None),
                dict(recentre_keeper_bounty_cap_quote_cents=None)):
            with self.assertRaises(amm.AmmError, msg=str(terms)):
                amm_pool(**terms)


# -- bound layer --------------------------------------------------------


def bound_pool():
    return bound_amm.BoundAmm(
        "pool-eur-usd", "EUR", "USD",
        oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)


def opened_bound(**term_overrides):
    pool = bound_pool()
    result = pool.open(
        signed(), stress_fired=False, breaker_active=False,
        now=NOW, genesis_lp_holder="alice",
        **dict(BOUND_TERMS, **term_overrides))
    assert result.applied, result.failures
    return pool


def bound_with_bucket(**term_overrides):
    pool = opened_bound(**term_overrides)
    pool.swap(amm.BASE_TO_QUOTE, 10_000_000)
    assert pool.recentre_keeper_bucket == {"EUR": 0, "USD": 215}, \
        pool.recentre_keeper_bucket
    return pool


class BoundKeeperTest(unittest.TestCase):
    def test_soft_trigger_pays_cap_judged_from_journal(self):
        pool = bound_with_bucket()
        result = pool.recentre(
            round_at(NOW + HOUR, median=1.0830),
            stress_fired=False, breaker_active=False,
            now=NOW + HOUR, keeper_id="keeper-1")
        self.assertTrue(result.applied, result.failures)
        entry = result.entry
        self.assertEqual(entry["keeper_id"], "keeper-1")
        self.assertEqual(entry["keeper_due_reason"], "trigger")
        self.assertEqual(entry["centre_age_seconds"], HOUR)
        self.assertFalse(entry["centre_booked_during_breaker"])
        self.assertFalse(entry["breaker_active"])
        # Fees since the centre booking: the 5,397-cent
        # swap fee, valued in quote cents; cost is the cap.
        self.assertEqual(entry["fees_accrued_quote_cents"], 5397)
        self.assertEqual(entry["keeper_cost_quote_cents"], 200)
        self.assertEqual(entry["keeper_bounty_base_cents"], 0)
        self.assertEqual(entry["keeper_bounty_quote_cents"], 200)
        self.assertEqual(entry["keeper_bucket_quote_cents"], 15)
        self.assertEqual(pool.recentre_keeper_bucket,
                         {"EUR": 0, "USD": 15})
        self.assertEqual(
            pool.recentre_keeper_claimable("keeper-1"),
            {"EUR": 0, "USD": 200})
        loaded = bound_amm.BoundAmm.from_dict(
            copy.deepcopy(pool.to_dict()))
        self.assertEqual(loaded.to_dict(), pool.to_dict())

    def test_hard_deviation_pays_inside_min_interval(self):
        pool = bound_with_bucket()
        result = pool.recentre(
            round_at(NOW + 60, median=1.1001),
            stress_fired=False, breaker_active=False,
            now=NOW + 60, keeper_id="keeper-1")
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.entry["keeper_due_reason"],
                         "hard_deviation")
        self.assertEqual(
            result.entry["keeper_bounty_quote_cents"], 200)

    def test_max_age_pays_in_quiet_market(self):
        pool = bound_with_bucket()
        result = pool.recentre(
            round_at(NOW + DAY), stress_fired=False,
            breaker_active=False, now=NOW + DAY,
            keeper_id="keeper-1")
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.entry["keeper_due_reason"],
                         "max_age")
        self.assertEqual(
            result.entry["keeper_bounty_quote_cents"], 200)

    def test_breaker_stress_pays_then_breaker_hold_refused(self):
        pool = bound_with_bucket()
        # Stress re-centring during a breaker, no keeper
        # named: due, pays 0, bucket preserved as reserve.
        first = pool.recentre(
            round_at(NOW + 600, stress=True, breaker=True),
            stress_fired=True, breaker_active=True,
            now=NOW + 600)
        self.assertTrue(first.applied, first.failures)
        self.assertEqual(first.entry["keeper_due_reason"],
                         "breaker_stress")
        self.assertEqual(
            first.entry["keeper_bounty_quote_cents"], 0)
        self.assertEqual(pool.recentre_keeper_bucket,
                         {"EUR": 0, "USD": 215})
        # Centre booked during this breaker, 600s old, no
        # drift: breaker_hold. Partial enforcement
        # (section 15) refuses it pre-booking -- it would
        # only extend the section 10 one-hour unpause
        # window -- so nothing books or journals.
        before = pool.to_dict()
        with self.assertRaises(bound_amm.BoundAmmError) as ctx:
            pool.recentre(
                round_at(NOW + 1200, stress=True, breaker=True),
                stress_fired=True, breaker_active=True,
                now=NOW + 1200, keeper_id="keeper-1")
        self.assertIn("section 15", str(ctx.exception))
        self.assertIn("breaker_hold", str(ctx.exception))
        self.assertEqual(pool.to_dict(), before)
        # Drift to the soft trigger inside the hold window
        # (about +26 bps against the 25 bp trigger) is
        # breaker_stress again: applies and pays the cap.
        drifted = pool.recentre(
            round_at(NOW + 1200, median=1.0830, stress=True,
                     breaker=True),
            stress_fired=True, breaker_active=True,
            now=NOW + 1200, keeper_id="keeper-1")
        self.assertTrue(drifted.applied, drifted.failures)
        self.assertEqual(drifted.entry["keeper_due_reason"],
                         "breaker_stress")
        self.assertTrue(
            drifted.entry["centre_booked_during_breaker"])
        self.assertEqual(
            drifted.entry["keeper_bounty_quote_cents"], 200)
        self.assertEqual(pool.recentre_keeper_bucket,
                         {"EUR": 0, "USD": 15})
        loaded = bound_amm.BoundAmm.from_dict(
            copy.deepcopy(pool.to_dict()))
        self.assertEqual(loaded.to_dict(), pool.to_dict())

    def test_breaker_refresh_at_one_hour_applies(self):
        # A centre booked during a breaker is trusted for
        # the breaker's hour (3,600s); by centre age 3,600s
        # the derived breaker itself has cleared, so a flat
        # refresh applies as not_due paying 0, never a
        # refused breaker_hold and never a manufactured
        # breaker_stress bounty (audit P0-4).
        pool = bound_with_bucket()
        first = pool.recentre(
            round_at(NOW + 600, stress=True, breaker=True),
            stress_fired=True, breaker_active=True,
            now=NOW + 600)
        self.assertTrue(first.applied, first.failures)
        refreshed = pool.recentre(
            round_at(NOW + 600 + 3600, stress=True,
                     breaker=True),
            stress_fired=True, breaker_active=None,
            now=NOW + 600 + 3600, keeper_id="keeper-1")
        self.assertTrue(refreshed.applied, refreshed.failures)
        self.assertEqual(refreshed.entry["centre_age_seconds"],
                         3600)
        self.assertEqual(refreshed.entry["breaker_active"],
                         False)
        self.assertEqual(refreshed.entry["keeper_due_reason"],
                         "not_due")
        self.assertEqual(
            refreshed.entry["keeper_bounty_quote_cents"], 0)

    def test_breaker_stress_with_keeper_pays_from_reserve(self):
        # No swap fees during the breaker itself: the
        # pre-funded bucket pays to reopen the pool.
        pool = bound_with_bucket()
        result = pool.recentre(
            round_at(NOW + 600, stress=True, breaker=True),
            stress_fired=True, breaker_active=True,
            now=NOW + 600, keeper_id="keeper-1")
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.entry["keeper_due_reason"],
                         "breaker_stress")
        self.assertEqual(
            result.entry["keeper_bounty_quote_cents"], 200)
        self.assertEqual(pool.recentre_keeper_bucket,
                         {"EUR": 0, "USD": 15})

    def test_min_interval_refused_round_unburned_retry_pays(self):
        # Soft trigger (about +26 bps, below the 37.5 bp
        # hard threshold) at centre age 1,799s: inside
        # the 30-minute minimum interval, refused
        # pre-booking (section 15), round unburned.
        pool = bound_with_bucket()
        rnd = round_at(NOW + 1799, median=1.0830)
        before = pool.to_dict()
        with self.assertRaises(bound_amm.BoundAmmError) as ctx:
            pool.recentre(rnd, stress_fired=False,
                          breaker_active=False, now=NOW + 1799,
                          keeper_id="keeper-1")
        self.assertIn("section 15", str(ctx.exception))
        self.assertIn("min_interval", str(ctx.exception))
        self.assertEqual(pool.to_dict(), before)
        # The same round one second later, at exactly the
        # 1,800s interval, books: trigger, pays the cap.
        result = pool.recentre(rnd, stress_fired=False,
                               breaker_active=False,
                               now=NOW + 1800,
                               keeper_id="keeper-1")
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.entry["centre_age_seconds"],
                         1800)
        self.assertEqual(result.entry["keeper_due_reason"],
                         "trigger")
        self.assertEqual(
            result.entry["keeper_bounty_quote_cents"], 200)
        self.assertEqual(pool.recentre_keeper_bucket,
                         {"EUR": 0, "USD": 15})

    def test_not_due_inside_interval_refused_after_applies_zero(self):
        # Flat rate (deviation under 1 bp) inside the
        # interval is refused even though it is not_due,
        # not min_interval: the section 11 interval is
        # between ordinary re-centrings (section 15).
        pool = bound_with_bucket()
        before = pool.to_dict()
        with self.assertRaises(bound_amm.BoundAmmError) as ctx:
            pool.recentre(round_at(NOW + 60),
                          stress_fired=False,
                          breaker_active=False, now=NOW + 60,
                          keeper_id="keeper-1")
        self.assertIn("section 15", str(ctx.exception))
        self.assertIn("not_due", str(ctx.exception))
        self.assertEqual(pool.to_dict(), before)
        # At exactly 1,800s the same flat re-centring
        # applies paying 0: LP self-service preserved.
        journal_len = len(pool.journal)
        result = pool.recentre(
            round_at(NOW + 1800), stress_fired=False,
            breaker_active=False, now=NOW + 1800,
            keeper_id="keeper-1")
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(len(pool.journal), journal_len + 1)
        self.assertEqual(result.entry["centre_age_seconds"],
                         1800)
        self.assertEqual(result.entry["keeper_due_reason"],
                         "not_due")
        self.assertEqual(
            result.entry["keeper_bounty_quote_cents"], 0)
        self.assertEqual(pool.recentre_keeper_bucket,
                         {"EUR": 0, "USD": 215})

    def test_deferred_fees_and_zero_bucket_due_pay_zero(self):
        # Soft trigger with no fees since booking, at
        # exactly the 1,800s interval boundary: the
        # guard defers payout (fees 0 < cap 200) and
        # partial enforcement (section 15) does not
        # refuse it -- deferred_fees past the interval
        # applies paying 0.
        pool = opened_bound()
        result = pool.recentre(
            round_at(NOW + 1800, median=1.0830),
            stress_fired=False, breaker_active=False,
            now=NOW + 1800, keeper_id="keeper-1")
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.entry["keeper_due_reason"],
                         "deferred_fees")
        self.assertEqual(result.entry["fees_accrued_quote_cents"],
                         0)
        self.assertEqual(
            result.entry["keeper_bounty_quote_cents"], 0)
        # Hard deviation ignores the guard but an empty
        # bucket pays 0; the re-centring applies.
        pool = opened_bound()
        result = pool.recentre(
            round_at(NOW + 60, median=1.1001),
            stress_fired=False, breaker_active=False,
            now=NOW + 60, keeper_id="keeper-1")
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.entry["keeper_due_reason"],
                         "hard_deviation")
        self.assertEqual(
            result.entry["keeper_bounty_quote_cents"], 0)
        self.assertEqual(pool.recentre_keeper_ids, ())

    def test_keeper_none_due_pays_zero(self):
        pool = bound_with_bucket()
        result = pool.recentre(
            round_at(NOW + 60, median=1.1001),
            stress_fired=False, breaker_active=False,
            now=NOW + 60)
        self.assertTrue(result.applied, result.failures)
        self.assertIsNone(result.entry["keeper_id"])
        self.assertEqual(result.entry["keeper_due_reason"],
                         "hard_deviation")
        self.assertEqual(
            result.entry["keeper_bounty_quote_cents"], 0)
        self.assertEqual(pool.recentre_keeper_bucket,
                         {"EUR": 0, "USD": 215})

    def test_malformed_keeper_refuses_before_booking(self):
        for bad in ("", "   ", 123, True, b"k"):
            pool = bound_with_bucket()
            before = pool.to_dict()
            with self.assertRaises(bound_amm.BoundAmmError):
                pool.recentre(
                    round_at(NOW + HOUR, median=1.0830),
                    stress_fired=False, breaker_active=False,
                    now=NOW + HOUR, keeper_id=bad)
            # No journal growth, no booking burned.
            self.assertEqual(pool.to_dict(), before, bad)

    def test_claim_whole_bucket_then_second_refuses(self):
        pool = bound_with_bucket()
        pool.recentre(round_at(NOW + HOUR, median=1.0830),
                      stress_fired=False, breaker_active=False,
                      now=NOW + HOUR, keeper_id="keeper-1")
        fees_before = pool.fee_balances
        result = pool.claim_recentre_keeper_fees("keeper-1")
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents), (0, 200))
        self.assertEqual(result.entry["kind"],
                         "claim_recentre_keeper_fees")
        self.assertEqual(pool.fee_balances["USD"],
                         fees_before["USD"] - 200)
        self.assertEqual(pool.recentre_keeper_paid,
                         {"EUR": 0, "USD": 200})
        before = pool.to_dict()
        for bad in ("keeper-1", "nobody", None, "", 123, True):
            with self.assertRaises(bound_amm.BoundAmmError):
                pool.claim_recentre_keeper_fees(bad)
            self.assertEqual(pool.to_dict(), before, bad)
        loaded = bound_amm.BoundAmm.from_dict(
            copy.deepcopy(pool.to_dict()))
        self.assertEqual(loaded.to_dict(), pool.to_dict())

    def test_forged_reason_judging_payout_keeper_fail(self):
        pool = bound_with_bucket()
        pool.recentre(round_at(NOW + HOUR, median=1.0830),
                      stress_fired=False, breaker_active=False,
                      now=NOW + HOUR, keeper_id="keeper-1")
        for field, forged in (
                ("keeper_due_reason", "not_due"),
                ("fees_accrued_quote_cents", 0),
                ("centre_age_seconds", 60),
                ("keeper_bounty_quote_cents", 199),
                ("keeper_id", "someone-else")):
            data = copy.deepcopy(pool.to_dict())
            data["journal"][-1][field] = forged
            rechain(data["journal"], bound_amm._entry_hash)
            with self.assertRaises(bound_amm.BoundAmmError,
                                   msg=field):
                bound_amm.BoundAmm.from_dict(data)

    def test_forged_cadence_violating_entry_fails_load(self):
        # A current-shape entry a live recentre() would
        # have refused (section 15), constructed by
        # booking and applying directly -- the forged /
        # rechained journal replay must reject: flat
        # rate at centre age 60s, inside the interval.
        pool = bound_with_bucket()
        rnd = round_at(NOW + 60)
        booked = pool._book(rnd, stress_fired=False,
                            breaker_active=False, now=NOW + 60)
        self.assertTrue(booked.booked, booked.failures)
        pool._apply_recentre(
            booked.seq, booked.round_hash, rnd,
            pool._booking_context(booked.seq),
            keeper_id="keeper-1")
        self.assertEqual(pool.journal[-1]["keeper_due_reason"],
                         "not_due")
        with self.assertRaises(bound_amm.BoundAmmError) as ctx:
            bound_amm.BoundAmm.from_dict(
                copy.deepcopy(pool.to_dict()))
        self.assertIn("section 15", str(ctx.exception))
        # Same for a forged breaker_hold entry: centre
        # booked during a breaker, flat refresh 600s
        # later inside the breaker's hour.
        pool = bound_with_bucket()
        first = pool.recentre(
            round_at(NOW + 600, stress=True, breaker=True),
            stress_fired=True, breaker_active=True,
            now=NOW + 600)
        self.assertTrue(first.applied, first.failures)
        rnd = round_at(NOW + 1200, stress=True, breaker=True)
        booked = pool._book(rnd, stress_fired=True,
                            breaker_active=True, now=NOW + 1200)
        self.assertTrue(booked.booked, booked.failures)
        pool._apply_recentre(
            booked.seq, booked.round_hash, rnd,
            pool._booking_context(booked.seq),
            keeper_id="keeper-1")
        self.assertEqual(pool.journal[-1]["keeper_due_reason"],
                         "breaker_hold")
        with self.assertRaises(bound_amm.BoundAmmError) as ctx:
            bound_amm.BoundAmm.from_dict(
                copy.deepcopy(pool.to_dict()))
        self.assertIn("breaker_hold", str(ctx.exception))

    def test_malformed_context_and_unreadable_rate_fall_through(self):
        # The section 15 pre-judge runs only on a readable
        # rate with strict-int now and strict-bool
        # breaker_active; anything else keeps today's
        # booking-path error precedence.
        pool = bound_with_bucket()
        before = pool.to_dict()
        with self.assertRaises(bound_amm.BoundAmmError) as ctx:
            pool.recentre(round_at(NOW + 60),
                          stress_fired=False, breaker_active=1,
                          now=NOW + 60)
        self.assertIn("boolean or None", str(ctx.exception))
        self.assertNotIn("section 15", str(ctx.exception))
        self.assertEqual(pool.to_dict(), before)
        with self.assertRaises(bound_amm.BoundAmmError) as ctx:
            pool.recentre(round_at(NOW + 60),
                          stress_fired=False,
                          breaker_active=False, now=True)
        self.assertIn("non-negative integer",
                      str(ctx.exception))
        self.assertNotIn("section 15", str(ctx.exception))
        self.assertEqual(pool.to_dict(), before)
        # An unreadable round is left to the booking
        # judge, which records the rejection even inside
        # the interval.
        refused = pool.recentre({}, stress_fired=False,
                                breaker_active=False,
                                now=NOW + 60)
        self.assertFalse(refused.applied)
        self.assertTrue(refused.failures)
        # A readable but forged-signature flat round
        # inside the interval raises the cadence error
        # before its booking rejection is recorded: the
        # documented section 15 ordering limit.
        pool = bound_with_bucket()
        before = pool.to_dict()
        forged = round_at(NOW + 60)
        first = forged["signature"][0]
        forged["signature"] = ("0" if first != "0" else "1") \
            + forged["signature"][1:]
        with self.assertRaises(bound_amm.BoundAmmError) as ctx:
            pool.recentre(forged, stress_fired=False,
                          breaker_active=False, now=NOW + 60)
        self.assertIn("section 15", str(ctx.exception))
        self.assertEqual(pool.to_dict(), before)

    def test_legacy_bound_journal_loads_unchanged(self):
        # A pre-section-14 journal whose flat re-centring
        # sits inside the interval (centre age 60s):
        # legacy entries predate the judgement and are
        # exempt from section 15 replay enforcement,
        # loading keeper None / payout 0 as before.
        # Constructed in the legacy shape directly, as a
        # live recentre() now refuses this transition.
        pool = opened_bound(
            recentre_keeper_carve_percent=0,
            recentre_keeper_bounty_cap_quote_cents=0)
        pool.swap(amm.BASE_TO_QUOTE, 10_000_000)
        rnd = round_at(NOW + 60)
        booked = pool._book(rnd, stress_fired=False,
                            breaker_active=False, now=NOW + 60)
        self.assertTrue(booked.booked, booked.failures)
        pool._apply_recentre(
            booked.seq, booked.round_hash, rnd,
            pool._booking_context(booked.seq), legacy=True)
        data = copy.deepcopy(pool.to_dict())
        strip_keeper_fields(data["journal"])
        strip_keeper_fields(data["amm"]["journal"])
        rechain(data["journal"], bound_amm._entry_hash)
        rechain(data["amm"]["journal"], amm._entry_hash)
        loaded = bound_amm.BoundAmm.from_dict(data)
        self.assertEqual(loaded.to_dict(), data)
        self.assertEqual(loaded.recentre_keeper_carve_percent, 0)
        self.assertEqual(loaded.recentre_keeper_bucket,
                         {"EUR": 0, "USD": 0})


# -- composed layer -----------------------------------------------------


def make_keeper(holder="alice", mint_vault=False, **open_terms):
    pool = bound_pool()
    keeper = composed.ComposedKeeper(engine.Engine(), pool)
    opened = keeper.open_pool(
        signed(), stress_fired=False, breaker_active=False,
        now=NOW, genesis_lp_holder=holder,
        **dict(COMPOSED_TERMS, **open_terms))
    assert opened.applied, opened.failures
    if mint_vault:
        for vault_id, currency, mint_cents in (
                ("in-vault", "EUR", 1_000_000),
                ("out-vault", "USD", 1_070_000)):
            keeper.engine.open_vault(
                vault_id, currency=currency,
                mint_cents=mint_cents, user_pubkey=USER_KEY,
                hp_pubkey=HP_KEY, oracle_set_id=ORACLE_SET_ID,
                tier_pubkeys=TIER_PUBKEYS)
        minted = keeper.mint(
            "in-vault", signed(hourly_selection(),
                               twap_end=NOW - 300),
            stress_fired=False, breaker_active=False, now=NOW)
        assert minted.applied, minted.failures
    return keeper


def swap_kwargs(now):
    return dict(
        input_vault_id="in-vault", output_vault_id="out-vault",
        redeem_round=signed(hourly_selection(),
                            twap_end=now - 60, now=now,
                            ecb_date=ecb_date(now)),
        mint_round=signed(hourly_selection(),
                          twap_end=now - 120, now=now,
                          ecb_date=ecb_date(now)),
        stress_fired=False, breaker_active=False, now=now,
        rate_bps=500)


SWAP_AT = NOW + 30 * DAY


class ComposedKeeperTest(unittest.TestCase):
    def keeper_with_bounty(self):
        keeper = make_keeper(mint_vault=True)
        swapped = keeper.swap(amm.BASE_TO_QUOTE, 1_000_000,
                              **swap_kwargs(SWAP_AT))
        assert swapped.route == router.ROUTE_AMM, swapped
        # Fee 540 USD: LP 432, carve 21 (header).
        assert keeper.pool_recentre_keeper_bucket() == \
            {"EUR": 0, "USD": 21}, \
            keeper.pool_recentre_keeper_bucket()
        epoch = SWAP_AT + HOUR
        result = keeper.recentre_pool(
            round_at(epoch, median=1.1001), stress_fired=False,
            breaker_active=False, now=epoch,
            keeper_id="keeper-1")
        assert result.applied, result.failures
        return keeper

    def test_open_terms_and_bounty_and_claim(self):
        keeper = make_keeper(mint_vault=True)
        open_entry = keeper.journal[0]
        self.assertEqual(open_entry["kind"], "pool_open")
        self.assertEqual(
            open_entry["recentre_keeper_carve_percent"], 5)
        self.assertEqual(
            open_entry[
                "recentre_keeper_bounty_cap_quote_cents"], 200)
        self.assertEqual(
            keeper.pool_recentre_keeper_carve_percent(), 5)
        keeper = self.keeper_with_bounty()
        recentre_entry = keeper.journal[-1]
        self.assertEqual(recentre_entry["kind"], "pool_recentre")
        self.assertEqual(recentre_entry["keeper_id"], "keeper-1")
        # Bucket 21 under the cap: paid whole.
        self.assertEqual(
            keeper.pool_recentre_keeper_claimable("keeper-1"),
            {"EUR": 0, "USD": 21})
        self.assertEqual(keeper.pool_recentre_keeper_bucket(),
                         {"EUR": 0, "USD": 0})
        result = keeper.claim_pool_recentre_keeper_fees(
            "keeper-1")
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents), (0, 21))
        self.assertEqual(keeper.journal[-1]["kind"],
                         "pool_claim_recentre_keeper_fees")
        self.assertEqual(keeper.pool_recentre_keeper_paid(),
                         {"EUR": 0, "USD": 21})
        before = keeper.to_dict()
        for bad in ("keeper-1", "nobody", None, "", 123, True):
            with self.assertRaises(composed.ComposedError):
                keeper.claim_pool_recentre_keeper_fees(bad)
            self.assertEqual(keeper.to_dict(), before, bad)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_malformed_keeper_refuses_before_booking(self):
        keeper = make_keeper()
        before = keeper.to_dict()
        for bad in ("", "   ", 123, True):
            with self.assertRaises(composed.ComposedError):
                keeper.recentre_pool(
                    round_at(NOW + HOUR, median=1.0830),
                    stress_fired=False, breaker_active=False,
                    now=NOW + HOUR, keeper_id=bad)
            self.assertEqual(keeper.to_dict(), before, bad)

    def test_cadence_refusal_journals_nothing(self):
        # Partial enforcement (section 15) at the
        # composed path: a flat re-centring 60s after
        # genesis raises ComposedError, journals nothing
        # in either journal and burns no round; past the
        # 1,800s interval it applies paying 0.
        keeper = make_keeper()
        before = keeper.to_dict()
        with self.assertRaises(composed.ComposedError) as ctx:
            keeper.recentre_pool(
                round_at(NOW + 60), stress_fired=False,
                breaker_active=False, now=NOW + 60,
                keeper_id="keeper-1")
        self.assertIn("section 15", str(ctx.exception))
        self.assertEqual(keeper.to_dict(), before)
        result = keeper.recentre_pool(
            round_at(NOW + 1800), stress_fired=False,
            breaker_active=False, now=NOW + 1800,
            keeper_id="keeper-1")
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.entry["keeper_due_reason"],
                         "not_due")
        self.assertEqual(
            result.entry["keeper_bounty_quote_cents"], 0)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_forged_keeper_fails_composed_replay(self):
        keeper = self.keeper_with_bounty()
        # Forge the composed entry's keeper only.
        data = copy.deepcopy(keeper.to_dict())
        for entry in data["journal"]:
            if entry["kind"] == "pool_recentre":
                entry["keeper_id"] = "someone-else"
        rechain(data["journal"], composed._entry_hash)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # Forge bound + pool keeper consistently: the
        # composed entry still names the original keeper.
        data = copy.deepcopy(keeper.to_dict())
        bound_data = data["router"]["bound_amm"]
        for entry in bound_data["journal"]:
            if entry["kind"] == "recentre":
                entry["keeper_id"] = "someone-else"
        for entry in bound_data["amm"]["journal"]:
            if entry["kind"] == "recentre":
                entry["keeper_id"] = "someone-else"
        rechain(bound_data["journal"], bound_amm._entry_hash)
        rechain(bound_data["amm"]["journal"], amm._entry_hash)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_bypass_claim_fails_load(self):
        keeper = self.keeper_with_bounty()
        # Claim through a retained bound reference,
        # bypassing the composed journal: tiling fails.
        keeper._router.bound_amm.claim_recentre_keeper_fees(
            "keeper-1")
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))

    def test_legacy_composed_journal_loads_unchanged(self):
        keeper = make_keeper(
            recentre_keeper_carve_percent=0,
            recentre_keeper_bounty_cap_quote_cents=0)
        keeper.recentre_pool(
            round_at(NOW + HOUR), stress_fired=False,
            breaker_active=False, now=NOW + HOUR)
        data = copy.deepcopy(keeper.to_dict())
        bound_data = data["router"]["bound_amm"]
        for journal in (data["journal"], bound_data["journal"],
                        bound_data["amm"]["journal"]):
            strip_keeper_fields(journal)
        rechain(data["journal"], composed._entry_hash)
        rechain(bound_data["journal"], bound_amm._entry_hash)
        rechain(bound_data["amm"]["journal"], amm._entry_hash)
        loaded = composed.ComposedKeeper.from_dict(data)
        self.assertEqual(loaded.to_dict(), data)
        self.assertEqual(
            loaded.pool_recentre_keeper_carve_percent(), 0)
        self.assertEqual(loaded.pool_recentre_keeper_bucket(),
                         {"EUR": 0, "USD": 0})


if __name__ == "__main__":
    unittest.main()
