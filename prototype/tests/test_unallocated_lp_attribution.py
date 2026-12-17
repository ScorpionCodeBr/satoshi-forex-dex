# Offline tests for individual attribution of the LP
# slice of the unallocated mint/redeem half
# (DECISIONS.md section 13; composed.py header): a
# fee-per-share accumulator in sats credits each known
# pool holder at the mint/redeem event (direct and
# backstop legs), a late depositor earns zero of the
# past, an exited holder keeps the claim, locked
# genesis shares strand their portion, pre-pool and
# out-of-pair increments go to an exact unattributed
# bucket that only the collective claim sweeps, and a
# holder claim moves claimable to that holder's paid
# ledger (the caller receives no sats). Forged claim
# amounts/holders fail replay even rechained, and the
# legacy no-pool collective claim is unchanged.
#
# Rounds are built and signed exactly as in
# test_composed_lp.py. Expected amounts are
# hand-computed literals, derived in the comments from
# the recorded shares and fee slices -- never by
# replicating the accumulator formula as an oracle.
# Reference figures used below, each asserted where it
# first appears: the small pool's genesis shares are
# 3,998 (total value 1,850 EUR cents + 2,000 USD cents
# at the round's EUR/USD rate); a deposit of
# (1,850, 2,000) has exactly the genesis pool's value
# and mints exactly 3,998 shares; one USD 100.00 mint
# (10,000 cents) routes an unallocated half of 56 sats
# whose LP slice is 44 (floor 80% of 56), and a second
# identical mint takes the credited half to 112, whose
# LP allocation is 89 (floor 80% of 112), an increment
# of 45. A sole holder's pending is the increment
# minus 1 sat of index floor dust (the index increment
# floors at scale 10^18 and the holder's share product
# floors again), and two equal holders of a 44-sat
# increment get 21 each with 2 sats of dust
# unattributed, by the same floor arithmetic.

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
import insurance  # noqa: E402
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
RATE = 500
SMALL_TERMS = dict(cl_base_cents=925, cl_quote_cents=1_000,
                   cl_range_bps=10, ss_base_cents=925,
                   ss_quote_cents=1_000, ss_amplification=100)
# A deposit with exactly the genesis pool's value:
# mints exactly the genesis share count, 3,998.
EQUAL_DEPOSIT = (1_850, 2_000)
SWAP_AT = NOW + 30 * DAY


def signed(price_cents=BASE, tier="normal", twap_end=NOW, now=NOW,
           ecb_date="2026-12-10", amm_rate=False):
    selection = stress_twap.select_attested_price(
        price_cents, price_cents, price_cents, None, price_cents)
    if amm_rate:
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
    rnd, halts = attestation_v2.build_round_v2(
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
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS[tier])


def signed_at(epoch, offset=60):
    ecb_date = datetime.datetime.fromtimestamp(
        epoch, datetime.timezone.utc).date().isoformat()
    return signed(twap_end=epoch - offset, now=epoch,
                  ecb_date=ecb_date)


def make_keeper(holder="alice", open_pool=True, with_pool=True):
    pool = bound_amm.BoundAmm(
        "pool-eur-usd", "EUR", "USD",
        oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS) \
        if with_pool else None
    keeper = composed.ComposedKeeper(engine.Engine(), pool)
    if open_pool:
        opened = keeper.open_pool(
            signed(amm_rate=True), stress_fired=False,
            breaker_active=False, now=NOW,
            genesis_lp_holder=holder, **SMALL_TERMS)
        assert opened.applied, opened.failures
        assert keeper.pool_total_shares() == 3_998
    return keeper


def open_vault(keeper, vault_id, currency, mint_cents):
    keeper.engine.open_vault(
        vault_id, currency=currency, mint_cents=mint_cents,
        user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
        oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)


def mint_usd_100(keeper, vault_id="vault-1"):
    """Mint USD 100.00: unallocated half 56 sats, LP
    increment 44 first time, 45 the second (header)."""
    open_vault(keeper, vault_id, "USD", 10_000)
    result = keeper.mint(
        vault_id, signed(twap_end=NOW - 300),
        stress_fired=False, breaker_active=False, now=NOW)
    assert result.applied, result.failures
    assert result.entry["unallocated_sats"] == 56
    return result


def rechain(journal, module):
    prev = module.GENESIS_PREV_HASH
    for entry in journal:
        entry["prev_hash"] = prev
        entry["entry_hash"] = module._entry_hash(entry)
        prev = entry["entry_hash"]


class CoreAttributionTest(unittest.TestCase):
    """The derived accumulator alone, with fabricated
    share counts so every figure is a hand literal.
    credit_unallocated takes an unallocated half amount;
    100 sats of half is an 80-sat LP increment each
    time (credited 100/200/300, allocation 80/160/240).
    """

    def test_pro_rata_late_exit_and_dust(self):
        attr = composed._UnallocatedLpAttribution()
        attr.open_pool("EUR", "USD", "alice", 300)
        attr.deposit("bob", 100)
        attr.credit_unallocated("USD", 100)
        # 80 over 400 shares: alice 300/400, bob 100/400.
        self.assertEqual(attr.claimable("alice", "USD"), 60)
        self.assertEqual(attr.claimable("bob", "USD"), 20)
        self.assertEqual(attr.unattributed("USD"), 0)
        # Late depositor: zero of the past, by debt.
        attr.deposit("carol", 400)
        self.assertEqual(attr.claimable("carol", "USD"), 0)
        self.assertEqual(attr.claimable("alice", "USD"), 60)
        attr.credit_unallocated("USD", 100)
        # Second 80 over 800 shares: +30/+10/+40.
        self.assertEqual(attr.claimable("alice", "USD"), 90)
        self.assertEqual(attr.claimable("bob", "USD"), 30)
        self.assertEqual(attr.claimable("carol", "USD"), 40)
        # Full exit keeps the settled claim.
        attr.withdraw("bob", 100)
        self.assertEqual(attr.claimable("bob", "USD"), 30)
        attr.credit_unallocated("USD", 100)
        # Third 80 over 700 shares (alice 300, carol
        # 400): alice 90 + floor(300*80/700 - epsilon)
        # = 124, carol 40 + floor(400*80/700 - epsilon)
        # = 85, bob's settled 30 untouched; allocation
        # 240 = claimable 239 + 1 sat of index dust.
        self.assertEqual(attr.claimable("alice", "USD"), 124)
        self.assertEqual(attr.claimable("carol", "USD"), 85)
        self.assertEqual(attr.claimable("bob", "USD"), 30)
        self.assertEqual(attr.claimable_total("USD"), 239)
        self.assertEqual(attr.allocation("USD"), 240)
        self.assertEqual(attr.unattributed("USD"), 1)
        self.assertEqual(attr.collective_claimable("USD"), 0)
        self.assertEqual(attr.known_holders(),
                         ("alice", "bob", "carol"))
        # Claim moves claimable to paid; conservation:
        # 240 == paid 30 + claimable 209 + unattributed 1
        # + collective paid 0.
        self.assertEqual(
            attr.apply_claim_for("bob", "USD", 30), 30)
        self.assertEqual(attr.claimable("bob", "USD"), 0)
        self.assertEqual(attr.paid("bob", "USD"), 30)
        self.assertEqual(
            attr.allocation("USD"),
            attr.paid_total("USD")
            + attr.claimable_total("USD")
            + attr.unattributed("USD")
            + attr.collective_paid("USD"))

    def test_no_pool_and_out_of_pair_exact_bucket(self):
        attr = composed._UnallocatedLpAttribution()
        # No open pool: the whole increment is exact
        # unattributed, attributed to nobody.
        attr.credit_unallocated("EUR", 100)
        self.assertEqual(attr.allocation("EUR"), 80)
        self.assertEqual(attr.collective_claimable("EUR"), 80)
        self.assertEqual(attr.unattributed("EUR"), 80)
        self.assertEqual(attr.known_holders(), ())
        attr.open_pool("EUR", "USD", "alice", 300)
        # Out-of-pair currency: exact bucket, never the
        # EUR/USD pool; the known holder claims none.
        attr.credit_unallocated("GBP", 100)
        self.assertEqual(attr.collective_claimable("GBP"), 80)
        self.assertEqual(attr.unattributed("GBP"), 80)
        self.assertEqual(attr.claimable("alice", "GBP"), 0)
        # In-pair flow after opening attributes to the
        # sole holder (80 minus 1 sat of index dust);
        # the pre-pool bucket is not retro-attributed
        # (EUR allocation 160 = alice 79 + exact bucket
        # 80 + dust 1).
        attr.credit_unallocated("EUR", 100)
        self.assertEqual(attr.claimable("alice", "EUR"), 79)
        self.assertEqual(attr.unattributed("EUR"), 81)
        self.assertEqual(attr.collective_claimable("EUR"), 80)
        attr.apply_collective("EUR", 80)
        self.assertEqual(attr.collective_claimable("EUR"), 0)
        self.assertEqual(attr.unattributed("EUR"), 1)
        self.assertEqual(
            attr.allocation("EUR"),
            attr.paid_total("EUR")
            + attr.claimable_total("EUR")
            + attr.unattributed("EUR")
            + attr.collective_paid("EUR"))

    def test_unknown_and_malformed_holder_refuse(self):
        attr = composed._UnallocatedLpAttribution()
        attr.open_pool("EUR", "USD", "alice", 300)
        for holder in ("mallory", "", None, 123, True,
                       ["alice"]):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(holder)):
                attr.claimable(holder, "USD")
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(holder)):
                attr.paid(holder, "USD")
        self.assertEqual(attr.claimable("alice", "USD"), 0)


class ComposedAttributionTest(unittest.TestCase):

    def test_pro_rata_claim_and_replay(self):
        keeper = make_keeper(holder="alice")
        deposited = keeper.deposit_pool("bob", *EQUAL_DEPOSIT)
        self.assertEqual(deposited.shares_minted, 3_998)
        self.assertEqual(keeper.pool_total_shares(), 7_996)
        mint_usd_100(keeper)
        # 44-sat increment over two equal holders:
        # 21 each, 2 sats of index dust unattributed,
        # nothing in the exact collective bucket.
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "USD", "alice"), 21)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "USD", "bob"), 21)
        self.assertEqual(
            keeper.unallocated_lp_claimable_total_sats(
                "USD"), 42)
        self.assertEqual(
            keeper.unallocated_lp_unattributed_sats("USD"),
            2)
        self.assertEqual(
            keeper.unallocated_lp_collective_claimable_sats(
                "USD"), 0)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 44)
        self.assertEqual(keeper.unallocated_lp_holders(),
                         ("alice", "bob"))
        # The collective claim sweeps neither holder
        # claimable nor dust: it refuses, recording
        # nothing.
        before = keeper.to_dict()
        with self.assertRaises(composed.ComposedError):
            keeper.claim_unallocated_lp("USD")
        self.assertEqual(keeper.to_dict(), before)
        # Holder claim: whole claimable to her paid
        # ledger, caller receives no sats, journaled by
        # slice under the new kind.
        entry = keeper.claim_unallocated_lp_for("alice",
                                                "USD")
        self.assertEqual(entry["kind"],
                         "unallocated_lp_claim")
        self.assertEqual(entry["amount_sats"], 21)
        composed_entry = keeper.journal[-1]
        self.assertEqual(composed_entry["kind"],
                         "claim_unallocated_lp_for")
        self.assertEqual(composed_entry["holder"], "alice")
        self.assertEqual(composed_entry["currency"], "USD")
        self.assertEqual(composed_entry["amount_sats"], 21)
        self.assertEqual(
            composed_entry["holder_paid_after"], 21)
        self.assertEqual(composed_entry["lp_paid_after"],
                         21)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "USD", "alice"), 0)
        self.assertEqual(
            keeper.unallocated_lp_paid_sats_for(
                "USD", "alice"), 21)
        # Outstanding 23 == bob 21 + unattributed 2;
        # allocation 44 == paid 21 + outstanding 23.
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 23)
        self.assertEqual(
            keeper.unallocated_lp_paid_sats("USD"), 21)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(
            loaded.unallocated_lp_claimable_sats_for(
                "USD", "bob"), 21)
        self.assertEqual(
            loaded.unallocated_lp_paid_sats_for(
                "USD", "alice"), 21)
        self.assertEqual(
            loaded.unallocated_lp_unattributed_sats("USD"),
            2)

    def test_late_depositor_earns_zero_of_the_past(self):
        keeper = make_keeper(holder="alice")
        mint_usd_100(keeper, "vault-1")
        # Sole holder of the 44-sat increment: 43, with
        # 1 sat of index dust unattributed.
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "USD", "alice"), 43)
        self.assertEqual(
            keeper.unallocated_lp_unattributed_sats("USD"),
            1)
        keeper.deposit_pool("bob", *EQUAL_DEPOSIT)
        # Flash/late deposit captures none of the past.
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "USD", "bob"), 0)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "USD", "alice"), 43)
        mint_usd_100(keeper, "vault-2")
        # Second increment 45 over two equal holders:
        # alice 43 + 23 = 66 (her exact share of the
        # 89-sat allocation is 66.5, floored by the
        # index), bob 22, dust still 1; 66+22+1 = 89.
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "USD", "alice"), 66)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "USD", "bob"), 22)
        self.assertEqual(
            keeper.unallocated_lp_unattributed_sats("USD"),
            1)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 89)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(
            loaded.unallocated_lp_claimable_sats_for(
                "USD", "alice"), 66)
        self.assertEqual(
            loaded.unallocated_lp_claimable_sats_for(
                "USD", "bob"), 22)

    def test_exit_keeps_claim(self):
        keeper = make_keeper(holder="alice")
        keeper.deposit_pool("bob", *EQUAL_DEPOSIT)
        mint_usd_100(keeper)
        withdrawn = keeper.withdraw_pool("bob", 3_998)
        # Half the doubled reserves (CL 1,850/2,000 +
        # stableswap 1,850/2,000): payout 1,850/2,000,
        # fees never paid on withdraw.
        self.assertEqual(
            (withdrawn.base_payout_cents,
             withdrawn.quote_payout_cents), (1_850, 2_000))
        self.assertEqual(keeper.pool_lp_holders(),
                         {"alice": 3_998})
        self.assertEqual(keeper.unallocated_lp_holders(),
                         ("alice", "bob"))
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "USD", "bob"), 21)
        entry = keeper.claim_unallocated_lp_for("bob", "USD")
        self.assertEqual(entry["amount_sats"], 21)
        self.assertEqual(
            keeper.unallocated_lp_paid_sats_for(
                "USD", "bob"), 21)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(
            loaded.unallocated_lp_paid_sats_for(
                "USD", "bob"), 21)
        self.assertEqual(
            loaded.unallocated_lp_claimable_sats_for(
                "USD", "alice"), 21)

    def test_locked_genesis_portion_stranded(self):
        keeper = make_keeper(holder=None)
        keeper.deposit_pool("bob", *EQUAL_DEPOSIT)
        mint_usd_100(keeper)
        # Bob holds half the shares: 21 of 44. The
        # locked genesis half (22) plus 1 sat of dust
        # stays unattributed and stranded; the exact
        # collective bucket is empty, so the collective
        # claim refuses even though 23 are unattributed.
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "USD", "bob"), 21)
        self.assertEqual(
            keeper.unallocated_lp_unattributed_sats("USD"),
            23)
        self.assertEqual(
            keeper.unallocated_lp_collective_claimable_sats(
                "USD"), 0)
        before = keeper.to_dict()
        with self.assertRaises(composed.ComposedError):
            keeper.claim_unallocated_lp("USD")
        self.assertEqual(keeper.to_dict(), before)
        keeper.claim_unallocated_lp_for("bob", "USD")
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 23)
        self.assertEqual(
            keeper.unallocated_lp_unattributed_sats("USD"),
            23)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(
            loaded.unallocated_lp_unattributed_sats("USD"),
            23)

    def test_pre_pool_bucket_and_collective_restriction(self):
        keeper = make_keeper(open_pool=False)
        mint_usd_100(keeper, "vault-1")
        # No open pool: the whole 44-sat increment is the
        # exact bucket; nobody is a known holder yet.
        self.assertEqual(keeper.unallocated_lp_holders(), ())
        self.assertEqual(
            keeper.unallocated_lp_unattributed_sats("USD"),
            44)
        self.assertEqual(
            keeper.unallocated_lp_collective_claimable_sats(
                "USD"), 44)
        opened = keeper.open_pool(
            signed(amm_rate=True), stress_fired=False,
            breaker_active=False, now=NOW,
            genesis_lp_holder="alice", **SMALL_TERMS)
        self.assertTrue(opened.applied, opened.failures)
        mint_usd_100(keeper, "vault-2")
        # Second increment 45 attributes to sole holder
        # alice as 44 + 1 dust; the pre-pool 44 is never
        # retro-attributed. Allocation 89 = alice 44 +
        # unattributed 45 (exact 44 + dust 1).
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "USD", "alice"), 44)
        self.assertEqual(
            keeper.unallocated_lp_unattributed_sats("USD"),
            45)
        self.assertEqual(
            keeper.unallocated_lp_collective_claimable_sats(
                "USD"), 44)
        # Collective sweeps the exact bucket only.
        entry = keeper.claim_unallocated_lp("USD")
        self.assertEqual(entry["amount_sats"], 44)
        self.assertEqual(
            keeper.unallocated_lp_unattributed_sats("USD"),
            1)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 45)
        entry = keeper.claim_unallocated_lp_for("alice",
                                                "USD")
        self.assertEqual(entry["amount_sats"], 44)
        # Only the dust sat remains outstanding; paid
        # total 88 = collective 44 + alice 44.
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 1)
        self.assertEqual(
            keeper.unallocated_lp_paid_sats("USD"), 88)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(
            loaded.unallocated_lp_paid_sats_for(
                "USD", "alice"), 44)
        self.assertEqual(
            loaded.unallocated_lp_unattributed_sats("USD"),
            1)

    def test_no_pool_legacy_collective_unchanged(self):
        keeper = make_keeper(with_pool=False, open_pool=False)
        mint_usd_100(keeper)
        self.assertEqual(keeper.unallocated_lp_holders(), ())
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 44)
        self.assertEqual(
            keeper.unallocated_lp_unattributed_sats("USD"),
            44)
        # A journal with no claim entry loads unchanged,
        # attribution derived as all-unattributed.
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(
            loaded.unallocated_lp_collective_claimable_sats(
                "USD"), 44)
        with self.assertRaises(composed.ComposedError):
            keeper.claim_unallocated_lp_for("alice", "USD")
        entry = keeper.claim_unallocated_lp("USD")
        self.assertEqual(entry["amount_sats"], 44)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 0)
        self.assertEqual(
            keeper.unallocated_lp_paid_sats("USD"), 44)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        before = keeper.to_dict()
        with self.assertRaises(composed.ComposedError):
            keeper.claim_unallocated_lp("USD")
        self.assertEqual(keeper.to_dict(), before)

    def test_redeem_credits_attribution(self):
        keeper = make_keeper(holder="alice")
        mint_usd_100(keeper)
        redeemed = keeper.redeem(
            "vault-1", signed_at(NOW + 3_600),
            stress_fired=False, breaker_active=False,
            now=NOW + 3_600, rate_bps=RATE)
        self.assertTrue(redeemed.applied, redeemed.failures)
        # Redeem fee 111 sats, unallocated half 56: the
        # credited half reaches 112, allocation 89, so
        # the redeem increment is 45 and sole holder
        # alice's claimable is 89 - 1 dust = 88.
        self.assertEqual(redeemed.entry["fee_sats"], 111)
        self.assertEqual(
            redeemed.entry["unallocated_sats"], 56)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "USD", "alice"), 88)
        self.assertEqual(
            keeper.unallocated_lp_unattributed_sats("USD"),
            1)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 89)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(
            loaded.unallocated_lp_claimable_sats_for(
                "USD", "alice"), 88)

    def test_backstop_legs_credit_both_currencies(self):
        keeper = make_keeper(holder="alice")
        open_vault(keeper, "in-vault", "EUR", 1_000_000)
        open_vault(keeper, "out-vault", "USD", 1_070_000)
        minted = keeper.mint(
            "in-vault", signed(twap_end=NOW - 300),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(minted.applied, minted.failures)
        # EUR mint: unallocated 6,001, LP allocation
        # 4,800, sole holder alice 4,799 + 1 dust.
        self.assertEqual(minted.entry["unallocated_sats"],
                         6_001)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "EUR", "alice"), 4_799)
        kwargs = dict(
            input_vault_id="in-vault",
            output_vault_id="out-vault",
            redeem_round=signed_at(SWAP_AT, offset=60),
            mint_round=signed_at(SWAP_AT, offset=120),
            now=SWAP_AT, rate_bps=RATE)
        quoted = keeper.quote_swap(
            amm.BASE_TO_QUOTE, 1_000_000, **kwargs)
        self.assertEqual(quoted.chosen_route, "mint_redeem")
        # A quote attributes nothing (trial legs only).
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "EUR", "alice"), 4_799)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 0)
        result = keeper.swap(
            amm.BASE_TO_QUOTE, 1_000_000,
            stress_fired=False, breaker_active=False,
            **kwargs)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, "mint_redeem")
        # Redeem leg: EUR credited half 6,001 -> 12,002,
        # allocation 9,601, alice 9,600 + 1 dust. Mint
        # leg: USD credited half 5,944, allocation 4,755,
        # alice 4,754 + 1 dust. Both legs credited at
        # the event, in journal order.
        self.assertEqual(keeper.unallocated_credited_sats(
            "EUR"), 12_002)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "EUR", "alice"), 9_600)
        self.assertEqual(
            keeper.unallocated_lp_unattributed_sats("EUR"),
            1)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("EUR"),
            9_601)
        self.assertEqual(keeper.unallocated_credited_sats(
            "USD"), 5_944)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats_for(
                "USD", "alice"), 4_754)
        self.assertEqual(
            keeper.unallocated_lp_unattributed_sats("USD"),
            1)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"),
            4_755)
        entry = keeper.claim_unallocated_lp_for("alice",
                                                "USD")
        self.assertEqual(entry["amount_sats"], 4_754)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(
            loaded.unallocated_lp_claimable_sats_for(
                "EUR", "alice"), 9_600)
        self.assertEqual(
            loaded.unallocated_lp_paid_sats_for(
                "USD", "alice"), 4_754)

    def test_claim_refusals_mutate_and_record_nothing(self):
        keeper = make_keeper(holder="alice")
        keeper.deposit_pool("bob", *EQUAL_DEPOSIT)
        mint_usd_100(keeper)
        before = keeper.to_dict()
        # Zero claimable (alice has no EUR flow), unknown
        # and malformed holders, unknown currency.
        for holder, currency in (
                ("alice", "EUR"), ("mallory", "USD"),
                ("", "USD"), (None, "USD"), (123, "USD"),
                (True, "USD"), (["alice"], "USD"),
                ("alice", "GBP"), ("alice", None),
                ("alice", 123)):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr((holder,
                                             currency))):
                keeper.claim_unallocated_lp_for(holder,
                                                currency)
            self.assertEqual(keeper.to_dict(), before)
        for holder in ("mallory", "", None, 123, True):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(holder)):
                keeper.unallocated_lp_claimable_sats_for(
                    "USD", holder)
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(holder)):
                keeper.unallocated_lp_paid_sats_for(
                    "USD", holder)
        for currency in ("GBP", None, 123, True):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(currency)):
                keeper.unallocated_lp_claimable_total_sats(
                    currency)
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(currency)):
                keeper.unallocated_lp_unattributed_sats(
                    currency)
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(currency)):
                keeper.unallocated_lp_collective_claimable_sats(
                    currency)
        self.assertEqual(keeper.to_dict(), before)
        # A second claim with no new flow refuses whole.
        keeper.claim_unallocated_lp_for("alice", "USD")
        before = keeper.to_dict()
        with self.assertRaises(composed.ComposedError):
            keeper.claim_unallocated_lp_for("alice", "USD")
        self.assertEqual(keeper.to_dict(), before)

    def test_forged_claims_fail_load_even_rechained(self):
        keeper = make_keeper(holder="alice")
        keeper.deposit_pool("bob", *EQUAL_DEPOSIT)
        mint_usd_100(keeper)
        keeper.claim_unallocated_lp_for("alice", "USD")
        # Forged composed amount / paid balance / holder,
        # hashes recomputed: replay derives alice's
        # claimable as 21 and refuses.
        for field, value in (("amount_sats", 22),
                             ("holder_paid_after", 22),
                             ("holder", "mallory"),
                             ("currency", "EUR")):
            data = copy.deepcopy(keeper.to_dict())
            entry = next(
                e for e in data["journal"]
                if e["kind"] == "claim_unallocated_lp_for")
            entry[field] = value
            rechain(data["journal"], composed)
            with self.assertRaises(composed.ComposedError,
                                   msg=field):
                composed.ComposedKeeper.from_dict(data)
        # Forged insurance amount with consistent balances
        # and a matching forged composed entry, both
        # chains recomputed: the partial amount 22 is
        # inside the outstanding 44, so insurance alone
        # accepts it, but it is not alice's derived
        # claimable 21 and composed replay refuses.
        data = copy.deepcopy(keeper.to_dict())
        claim = next(
            e for e in data["insurance"]["journal"]
            if e["kind"] == "unallocated_lp_claim")
        claim["amount_sats"] += 1
        claim["unallocated_balance_after"] -= 1
        claim["lp_paid_after"] += 1
        rechain(data["insurance"]["journal"], insurance)
        entry = next(
            e for e in data["journal"]
            if e["kind"] == "claim_unallocated_lp_for")
        entry["amount_sats"] += 1
        entry["unallocated_balance_after"] -= 1
        entry["lp_paid_after"] += 1
        entry["holder_paid_after"] += 1
        rechain(data["journal"], composed)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_forged_collective_sweep_fails_load(self):
        keeper = make_keeper(open_pool=False)
        mint_usd_100(keeper, "vault-1")
        opened = keeper.open_pool(
            signed(amm_rate=True), stress_fired=False,
            breaker_active=False, now=NOW,
            genesis_lp_holder="alice", **SMALL_TERMS)
        self.assertTrue(opened.applied, opened.failures)
        mint_usd_100(keeper, "vault-2")
        keeper.claim_unallocated_lp("USD")
        # Forge the collective sweep from the exact
        # bucket 44 to 45 (eating alice's dust/holder
        # accrual) with consistent balances, both chains
        # recomputed: replay derives the bucket as 44.
        data = copy.deepcopy(keeper.to_dict())
        claim = next(
            e for e in data["insurance"]["journal"]
            if e["kind"] == "unallocated_lp_claim")
        claim["amount_sats"] += 1
        claim["unallocated_balance_after"] -= 1
        claim["lp_paid_after"] += 1
        rechain(data["insurance"]["journal"], insurance)
        entry = next(
            e for e in data["journal"]
            if e["kind"] == "claim_unallocated_lp")
        entry["amount_sats"] += 1
        entry["unallocated_balance_after"] -= 1
        entry["lp_paid_after"] += 1
        rechain(data["journal"], composed)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_bypass_partial_claim_fails_load(self):
        keeper = make_keeper(holder="alice")
        keeper.deposit_pool("bob", *EQUAL_DEPOSIT)
        mint_usd_100(keeper)
        # Claim directly on the insurance object, bypassing
        # the composed journal slice and attribution.
        keeper._insurance._claim_unallocated_lp_amount(
            "USD", 21)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))


class InsurancePartialClaimTest(unittest.TestCase):
    """insurance.py's internal partial claim: strict
    0 < amount <= claimable, same journal shape, legacy
    full amount valid, replay from the recorded amount.
    """

    def minted_insurance(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        keeper.engine.open_vault(
            "vault-1", currency="USD", mint_cents=10_000,
            user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
            oracle_set_id=ORACLE_SET_ID,
            tier_pubkeys=TIER_PUBKEYS)
        result = keeper.mint(
            "vault-1", signed(twap_end=NOW - 300),
            stress_fired=False, breaker_active=False, now=NOW)
        assert result.applied, result.failures
        assert keeper.unallocated_lp_claimable_sats(
            "USD") == 44
        return keeper

    def test_partial_claim_and_replay(self):
        keeper = self.minted_insurance()
        entry = keeper._claim_unallocated_lp_amount("USD", 21)
        self.assertEqual(entry["kind"],
                         "unallocated_lp_claim")
        self.assertEqual(entry["amount_sats"], 21)
        self.assertEqual(entry["lp_allocation_sats"], 44)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 23)
        self.assertEqual(
            keeper.unallocated_lp_paid_sats("USD"), 21)
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(
            loaded.unallocated_lp_paid_sats("USD"), 21)
        # The remainder claims in full through the
        # standalone legacy claim.
        entry = loaded.claim_unallocated_lp("USD")
        self.assertEqual(entry["amount_sats"], 23)
        self.assertEqual(
            loaded.unallocated_lp_claimable_sats("USD"), 0)

    def test_partial_claim_refusals(self):
        keeper = self.minted_insurance()
        before = keeper.to_dict()
        for amount in (0, -1, 45, True, "21", None, 21.0):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(amount)):
                keeper._claim_unallocated_lp_amount(
                    "USD", amount)
            self.assertEqual(keeper.to_dict(), before)
        with self.assertRaises(insurance.InsuranceError):
            keeper._claim_unallocated_lp_amount("GBP", 21)
        self.assertEqual(keeper.to_dict(), before)
        # Amount == claimable is the legacy full claim.
        entry = keeper._claim_unallocated_lp_amount("USD", 44)
        self.assertEqual(entry["amount_sats"], 44)


if __name__ == "__main__":
    unittest.main()
