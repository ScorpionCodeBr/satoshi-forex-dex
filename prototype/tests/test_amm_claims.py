# Offline tests for LP and insurance fee-claim payout at
# pool level in the SFD Phase 2 emulated hybrid AMM
# (amm.py): pro-rata LP accrual through the fee-per-share
# accumulator, settlement on deposit/withdraw,
# claim_lp_fees payout and refusals, the locked-genesis
# stranded portion, claim_insurance_fees payout of the
# outstanding insurance allocation and its refusals,
# interleaving of the two claims, conservation of the fee
# balance, and journal replay of claim entries.
#
# The default pool is the test_amm_lp.py pool scaled by
# 100 so swap fees are hundreds of cents, hand-checkable:
# oracle rate 1, CL and stableswap each
# 10,000,000/10,000,000 cents, genesis shares exactly
# 40,000,000. A 10,000,000/10,000,000 deposit mints
# 20,000,000 shares (total 60,000,000, alice:bob = 2:1).
# A 2,000,000-cent base-to-quote swap grosses 1,998,677,
# fee 999 USD cents, split 799 LP / 200 insurance; the
# following 2,000,000 quote-to-base swap grosses
# 2,001,322, fee 1,000 EUR cents, split 800 / 200.

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import amm  # noqa: E402


def pool(holder="alice"):
    # Keeper carve pinned to 0 in this suite: its
    # subject is LP/insurance claim mechanics with
    # hand-computed literals from before DECISIONS.md
    # section 14; the decided default carve (5% of the
    # LP slice) and the keeper bucket/bounty/claim are
    # covered with defaults in test_recentre_keeper.py.
    return amm.HybridAmm(
        "EUR", "USD", oracle_rate_num=1, oracle_rate_den=1,
        cl_base_cents=10_000_000, cl_quote_cents=10_000_000,
        cl_range_bps=100, ss_base_cents=10_000_000,
        ss_quote_cents=10_000_000, ss_amplification=100,
        genesis_lp_holder=holder,
        recentre_keeper_carve_percent=0)


def two_holder_pool():
    state = pool()
    state.deposit("bob", 10_000_000, 10_000_000)
    return state


def swap_both_ways(state):
    state.swap(amm.BASE_TO_QUOTE, 2_000_000)
    state.swap(amm.QUOTE_TO_BASE, 2_000_000)


class AmmClaimsTest(unittest.TestCase):
    def assert_conservation(self, state):
        # Per currency: fee balance = unallocated recentre
        # dust + insurance allocation - insurance paid
        # + protocol + LP allocation - LP paid. Dust is
        # fee balance minus cumulative swap fees plus both
        # paid amounts; everything else is the split/claim
        # views.
        for currency in ("EUR", "USD"):
            claims = state.fee_claim_balances[currency]
            dust = state.fee_balances[currency] \
                - state.swap_fee_balances[currency] \
                + claims["lp_paid"] \
                + claims["insurance_paid"]
            self.assertGreaterEqual(dust, 0, currency)
            split = state.fee_split_balances[currency]
            self.assertEqual(
                state.fee_balances[currency],
                dust + split["insurance"]
                - claims["insurance_paid"]
                + split["protocol"]
                + split["lp"] - claims["lp_paid"],
                currency)
            self.assertEqual(
                claims["lp_outstanding"],
                split["lp"] - claims["lp_paid"], currency)
            self.assertEqual(
                claims["insurance_outstanding"],
                split["insurance"]
                - claims["insurance_paid"], currency)
            self.assertEqual(
                state.insurance_claimable[currency],
                claims["insurance_outstanding"], currency)
            self.assertEqual(claims["protocol_outstanding"],
                             split["protocol"], currency)

    # -- accrual -----------------------------------------------------

    def test_accrual_pro_rata_between_two_holders(self):
        state = two_holder_pool()
        swap_both_ways(state)
        self.assertEqual(state.fee_split_balances, {
            "EUR": {"lp": 800, "insurance": 200, "protocol": 0},
            "USD": {"lp": 799, "insurance": 200, "protocol": 0}})
        # Alice holds 2/3 of the shares, bob 1/3, floored:
        # EUR 800 -> 533 + 266, USD 799 -> 532 + 266. The
        # missing cent per currency is accumulator dust,
        # still inside LP outstanding, never lost.
        self.assertEqual(state.lp_claimable("alice"),
                         {"EUR": 533, "USD": 532})
        self.assertEqual(state.lp_claimable("bob"),
                         {"EUR": 266, "USD": 266})
        self.assertEqual(
            state.fee_claim_balances["EUR"]["lp_outstanding"],
            800)
        self.assert_conservation(state)

    def test_late_depositor_earns_nothing_from_past_fees(self):
        state = pool()
        state.swap(amm.BASE_TO_QUOTE, 2_000_000)
        self.assertEqual(state.lp_claimable("alice"),
                         {"EUR": 0, "USD": 799})
        state.deposit("bob", 10_000_000, 10_000_000)
        self.assertEqual(state.lp_claimable("bob"),
                         {"EUR": 0, "USD": 0})
        self.assertEqual(state.lp_claimable("alice"),
                         {"EUR": 0, "USD": 799})
        # Only fees after the deposit accrue to bob.
        state.swap(amm.QUOTE_TO_BASE, 2_000_000)
        self.assertEqual(state.lp_claimable("bob")["EUR"], 266)
        self.assertEqual(state.lp_claimable("alice"),
                         {"EUR": 533, "USD": 799})

    def test_deposit_settles_on_old_shares_only(self):
        state = two_holder_pool()
        state.swap(amm.BASE_TO_QUOTE, 2_000_000)
        self.assertEqual(state.lp_claimable("bob")["USD"], 266)
        # Bob doubles his shares; the pre-deposit accrual
        # stays priced on the old 20,000,000 shares.
        minted = state.deposit("bob", 10_000_000, 10_000_000)
        self.assertGreater(minted, 0)
        self.assertEqual(state.lp_claimable("bob")["USD"], 266)
        state.swap(amm.QUOTE_TO_BASE, 2_000_000)
        # New EUR fees accrue on the enlarged balance: bob
        # now holds (20,000,000 + minted) of the total, so
        # his EUR claim is that fraction of the 800 LP
        # allocation, floored (within accumulator dust).
        expected = 800 * state.lp_shares("bob") \
            // state.total_shares
        self.assertIn(state.lp_claimable("bob")["EUR"],
                      (expected, expected - 1))
        self.assertEqual(state.lp_claimable("bob")["USD"], 266)

    def test_locked_genesis_portion_is_unclaimable(self):
        # Genesis locked (40,000,000 shares), bob deposits
        # 20,000,000 of 60,000,000 total: he accrues only
        # his third of the 799 LP allocation; the locked
        # two-thirds stays in the fee balance, stranded
        # like the locked shares.
        state = pool(holder=None)
        state.deposit("bob", 10_000_000, 10_000_000)
        state.swap(amm.BASE_TO_QUOTE, 2_000_000)
        self.assertEqual(state.lp_claimable("bob"),
                         {"EUR": 0, "USD": 266})
        self.assertLess(state.lp_claimable("bob")["USD"],
                        state.fee_split_balances["USD"]["lp"])
        self.assertEqual(state.claim_lp_fees("bob"), (0, 266))
        claims = state.fee_claim_balances["USD"]
        self.assertEqual(claims["lp_paid"], 266)
        self.assertEqual(claims["lp_outstanding"], 799 - 266)
        # What remains is insurance 200 + stranded LP 533.
        self.assertEqual(state.fee_balances["USD"], 733)
        self.assert_conservation(state)

    # -- claimable-total reporting -----------------------------------

    def assert_lp_reporting(self, state):
        # lp_outstanding == claimable by known holders +
        # unattributed remainder, per currency, and the
        # remainder is never negative.
        for currency in ("EUR", "USD"):
            self.assertEqual(
                state.fee_claim_balances[currency]
                ["lp_outstanding"],
                state.lp_claimable_total[currency]
                + state.lp_unattributed[currency], currency)
            self.assertGreaterEqual(
                state.lp_unattributed[currency], 0, currency)

    def test_lp_claimable_total_and_unattributed(self):
        # No fees yet: both views are zero, and reading
        # them mutates and journals nothing.
        state = two_holder_pool()
        journal_len = len(state.journal)
        self.assertEqual(state.lp_claimable_total,
                         {"EUR": 0, "USD": 0})
        self.assertEqual(state.lp_unattributed,
                         {"EUR": 0, "USD": 0})
        self.assertEqual(len(state.journal), journal_len)
        swap_both_ways(state)
        # Alice 533/532 + bob 266/266; the missing cent
        # per currency is accumulator dust, unattributed.
        self.assertEqual(state.lp_claimable_total,
                         {"EUR": 799, "USD": 798})
        self.assertEqual(state.lp_unattributed,
                         {"EUR": 1, "USD": 1})
        self.assert_lp_reporting(state)
        # A claim moves the payout out of both outstanding
        # and the total; the dust stays unattributed.
        state.claim_lp_fees("bob")
        self.assertEqual(state.lp_claimable_total,
                         {"EUR": 533, "USD": 532})
        self.assertEqual(state.lp_unattributed,
                         {"EUR": 1, "USD": 1})
        self.assert_lp_reporting(state)
        self.assert_conservation(state)

    def test_lp_claimable_total_includes_exited_holder(self):
        # Bob fully exits: he vanishes from lp_holders but
        # his settled claim is still claimable, so the
        # total must keep counting it -- summing
        # lp_claimable over lp_holders alone would
        # understate what is owed to known holders.
        state = two_holder_pool()
        swap_both_ways(state)
        state.withdraw("bob", state.lp_shares("bob"))
        self.assertNotIn("bob", state.lp_holders)
        self.assertEqual(state.lp_claimable("bob"),
                         {"EUR": 266, "USD": 266})
        self.assertEqual(state.lp_claimable_total,
                         {"EUR": 799, "USD": 798})
        self.assertEqual(state.lp_unattributed,
                         {"EUR": 1, "USD": 1})
        self.assert_lp_reporting(state)

    def test_lp_unattributed_is_locked_genesis_portion(self):
        # Locked genesis: only bob is known, so the
        # stranded two-thirds of the 799 LP allocation is
        # exactly the unattributed remainder, before and
        # after his claim.
        state = pool(holder=None)
        state.deposit("bob", 10_000_000, 10_000_000)
        state.swap(amm.BASE_TO_QUOTE, 2_000_000)
        self.assertEqual(state.lp_claimable_total,
                         {"EUR": 0, "USD": 266})
        self.assertEqual(state.lp_unattributed,
                         {"EUR": 0, "USD": 533})
        state.claim_lp_fees("bob")
        self.assertEqual(state.lp_claimable_total,
                         {"EUR": 0, "USD": 0})
        self.assertEqual(state.lp_unattributed,
                         {"EUR": 0, "USD": 533})
        self.assert_lp_reporting(state)
        self.assert_conservation(state)

    def test_lp_reporting_survives_journal_replay(self):
        state = two_holder_pool()
        swap_both_ways(state)
        state.withdraw("bob", state.lp_shares("bob"))
        state.claim_lp_fees("alice")
        loaded = amm.HybridAmm.from_dict(
            copy.deepcopy(state.to_dict()))
        self.assertEqual(loaded.lp_claimable_total,
                         state.lp_claimable_total)
        self.assertEqual(loaded.lp_unattributed,
                         state.lp_unattributed)
        self.assert_lp_reporting(loaded)

    # -- claim payout --------------------------------------------------

    def test_claim_pays_once_then_refuses_mutating_nothing(self):
        state = two_holder_pool()
        swap_both_ways(state)
        fees_before = state.fee_balances
        split_before = state.fee_split_balances
        self.assertEqual(state.claim_lp_fees("alice"),
                         (533, 532))
        # Fee balances drop by exactly the payout; the
        # cumulative split allocation is unchanged.
        self.assertEqual(state.fee_balances, {
            "EUR": fees_before["EUR"] - 533,
            "USD": fees_before["USD"] - 532})
        self.assertEqual(state.fee_split_balances, split_before)
        self.assertEqual(state.lp_claimable("alice"),
                         {"EUR": 0, "USD": 0})
        entry = state.journal[-1]
        self.assertEqual(entry["kind"], "claim_lp_fees")
        self.assertEqual(entry["holder"], "alice")
        self.assertEqual(entry["base_payout_cents"], 533)
        self.assertEqual(entry["quote_payout_cents"], 532)
        self.assertEqual(entry["holder_shares"], 40_000_000)
        self.assertEqual(entry["total_shares"], 60_000_000)
        self.assertEqual(entry["fee_base_cents"],
                         state.fee_balances["EUR"])
        self.assertEqual(entry["fee_quote_cents"],
                         state.fee_balances["USD"])
        snapshot = state.to_dict()
        with self.assertRaises(amm.AmmError):
            state.claim_lp_fees("alice")
        self.assertEqual(state.to_dict(), snapshot)
        self.assert_conservation(state)

    def test_unknown_and_zero_claims_refuse_atomically(self):
        state = two_holder_pool()
        # Known holders with no fees yet, and a stranger.
        snapshot = state.to_dict()
        journal_len = len(state.journal)
        for holder in ("alice", "bob", "mallory", "", 123, True):
            with self.assertRaises(amm.AmmError):
                state.claim_lp_fees(holder)
        for holder in ("mallory", "", 123, True):
            with self.assertRaises(amm.AmmError):
                state.lp_claimable(holder)
        # Known holders read as zero, not unknown.
        self.assertEqual(state.lp_claimable("alice"),
                         {"EUR": 0, "USD": 0})
        self.assertEqual(state.to_dict(), snapshot)
        self.assertEqual(len(state.journal), journal_len)
        # A refused deposit does not register the claimant.
        with self.assertRaises(amm.AmmError):
            state.deposit("mallory", 0, 0)
        with self.assertRaises(amm.AmmError):
            state.lp_claimable("mallory")

    def test_insurance_and_dust_untouched_by_lp_payout(self):
        # Small pool: a 100-cent swap then a recentre to
        # 1.10 leaves 1 cent of unallocated dust in the USD
        # fee balance (test_amm_lp.py pool scale).
        state = amm.HybridAmm(
            "EUR", "USD", oracle_rate_num=1, oracle_rate_den=1,
            cl_base_cents=100_000, cl_quote_cents=100_000,
            cl_range_bps=100, ss_base_cents=100_000,
            ss_quote_cents=100_000, ss_amplification=100,
            genesis_lp_holder="alice")
        state.swap(amm.BASE_TO_QUOTE, 100)
        entry = state.recentre(110, 100)
        self.assertEqual(entry["dust_fee_quote_cents"], 1)
        state.swap(amm.BASE_TO_QUOTE, 20_000)
        split = state.fee_split_balances["USD"]
        self.assertGreater(split["lp"], 0)
        self.assertGreater(split["insurance"], 0)
        # Alice is the sole holder: she claims the whole LP
        # allocation, and what stays is exactly the
        # insurance slice plus the 1 cent of dust.
        self.assertEqual(state.claim_lp_fees("alice"),
                         (0, split["lp"]))
        self.assertEqual(state.fee_balances["USD"],
                         split["insurance"] + 1)
        claims = state.fee_claim_balances["USD"]
        self.assertEqual(claims["lp_paid"], split["lp"])
        self.assertEqual(claims["lp_outstanding"], 0)
        self.assertEqual(claims["insurance_outstanding"],
                         split["insurance"])
        self.assert_conservation(state)

    def test_withdraw_all_retains_claim_and_claim_after_exit(self):
        state = two_holder_pool()
        state.swap(amm.BASE_TO_QUOTE, 2_000_000)
        self.assertEqual(state.lp_claimable("bob"),
                         {"EUR": 0, "USD": 266})
        state.withdraw("bob", state.lp_shares("bob"))
        self.assertEqual(state.lp_shares("bob"), 0)
        self.assertNotIn("bob", state.lp_holders)
        # The accrued claim survives the full exit and
        # later fees (alice alone now) do not add to it.
        self.assertEqual(state.lp_claimable("bob"),
                         {"EUR": 0, "USD": 266})
        state.swap(amm.QUOTE_TO_BASE, 2_000_000)
        self.assertEqual(state.lp_claimable("bob"),
                         {"EUR": 0, "USD": 266})
        self.assertEqual(state.claim_lp_fees("bob"), (0, 266))
        self.assertEqual(state.lp_claimable("bob"),
                         {"EUR": 0, "USD": 0})
        with self.assertRaises(amm.AmmError):
            state.claim_lp_fees("bob")
        self.assert_conservation(state)

    def test_partial_withdraw_settles_and_keeps_accruing(self):
        state = two_holder_pool()
        state.swap(amm.BASE_TO_QUOTE, 2_000_000)
        state.withdraw("bob", 10_000_000)
        # Settled claim is unchanged by the burn itself.
        self.assertEqual(state.lp_claimable("bob")["USD"], 266)
        state.swap(amm.QUOTE_TO_BASE, 2_000_000)
        # Bob now holds 10,000,000 of 50,000,000 shares:
        # a fifth of the 800 EUR LP allocation.
        self.assertEqual(state.lp_claimable("bob")["EUR"], 160)
        self.assertEqual(state.claim_lp_fees("bob"), (160, 266))
        self.assert_conservation(state)

    def test_claim_then_new_fees_accrue_again(self):
        state = pool()
        state.swap(amm.BASE_TO_QUOTE, 2_000_000)
        self.assertEqual(state.claim_lp_fees("alice"), (0, 799))
        state.swap(amm.QUOTE_TO_BASE, 2_000_000)
        self.assertEqual(state.lp_claimable("alice"),
                         {"EUR": 800, "USD": 0})
        self.assertEqual(state.claim_lp_fees("alice"), (800, 0))
        self.assertEqual(
            state.fee_claim_balances["USD"]["lp_paid"], 799)
        self.assertEqual(
            state.fee_claim_balances["EUR"]["lp_paid"], 800)
        self.assert_conservation(state)

    # -- journal replay ------------------------------------------------

    def exercised(self):
        state = two_holder_pool()
        swap_both_ways(state)
        state.claim_lp_fees("alice")
        state.withdraw("bob", state.lp_shares("bob"))
        state.claim_lp_fees("bob")
        state.swap(amm.BASE_TO_QUOTE, 1_000_000)
        return state

    def test_journal_round_trip_preserves_claims(self):
        state = self.exercised()
        loaded = amm.HybridAmm.from_dict(state.to_dict())
        self.assertEqual(loaded.to_dict(), state.to_dict())
        self.assertEqual(loaded.lp_claimable("alice"),
                         state.lp_claimable("alice"))
        self.assertEqual(loaded.lp_claimable("bob"),
                         state.lp_claimable("bob"))
        self.assertEqual(loaded.fee_claim_balances,
                         state.fee_claim_balances)
        self.assertEqual(loaded.fee_balances,
                         state.fee_balances)

    def rechain(self, data):
        prev = amm.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = amm._entry_hash(entry)
            prev = entry["entry_hash"]
        return data

    def test_forged_claim_payout_fails_load_even_rechained(self):
        data = self.exercised().to_dict()
        claim = next(e for e in data["journal"]
                     if e["kind"] == "claim_lp_fees")
        claim["quote_payout_cents"] += 1
        claim["fee_quote_cents"] -= 1
        with self.assertRaises(amm.AmmError):
            amm.HybridAmm.from_dict(self.rechain(data))

    def test_forged_claim_holder_fails_load_even_rechained(self):
        data = self.exercised().to_dict()
        claim = next(e for e in data["journal"]
                     if e["kind"] == "claim_lp_fees")
        claim["holder"] = "bob"
        with self.assertRaises(amm.AmmError):
            amm.HybridAmm.from_dict(self.rechain(data))

    def test_old_journal_without_claims_loads_unchanged(self):
        # A journal with no claim entries (the pre-claim
        # writer shape for every entry kind it contains)
        # loads exactly, and its holders can then claim.
        state = two_holder_pool()
        swap_both_ways(state)
        state.withdraw("bob", 5_000_000)
        state.recentre(110, 100)
        data = state.to_dict()
        self.assertNotIn("claim_lp_fees",
                         [e["kind"] for e in data["journal"]])
        loaded = amm.HybridAmm.from_dict(copy.deepcopy(data))
        self.assertEqual(loaded.to_dict(), data)
        self.assertEqual(loaded.lp_claimable("alice"),
                         state.lp_claimable("alice"))
        self.assertEqual(loaded.claim_lp_fees("alice"),
                         state.claim_lp_fees("alice"))


class AmmInsuranceClaimsTest(unittest.TestCase):
    # Same fixture arithmetic as above: swaps both ways
    # leave fees EUR 1,000 / USD 999, split LP 800/799 and
    # insurance 200/200, protocol 0. Conservation and
    # rechaining reuse the LP-claims helpers without
    # re-running that class's tests.

    def assert_conservation(self, state):
        AmmClaimsTest.assert_conservation(self, state)

    def rechain(self, data):
        return AmmClaimsTest.rechain(self, data)

    def test_claim_pays_outstanding_both_directions(self):
        state = two_holder_pool()
        swap_both_ways(state)
        self.assertEqual(state.insurance_claimable,
                         {"EUR": 200, "USD": 200})
        fees_before = state.fee_balances
        split_before = state.fee_split_balances
        lp_before = {h: state.lp_claimable(h)
                     for h in ("alice", "bob")}
        self.assertEqual(state.claim_insurance_fees(),
                         (200, 200))
        # Fee balances drop by exactly the payout; the
        # cumulative split and every LP claim are
        # untouched.
        self.assertEqual(state.fee_balances, {
            "EUR": fees_before["EUR"] - 200,
            "USD": fees_before["USD"] - 200})
        self.assertEqual(state.fee_split_balances,
                         split_before)
        self.assertEqual(
            {h: state.lp_claimable(h) for h in ("alice", "bob")},
            lp_before)
        self.assertEqual(state.insurance_claimable,
                         {"EUR": 0, "USD": 0})
        self.assertEqual(state.fee_claim_balances, {
            "EUR": {"lp_paid": 0, "lp_outstanding": 800,
                    "insurance_paid": 200,
                    "insurance_outstanding": 0,
                    "protocol_outstanding": 0,
                    "recentre_keeper_allocation": 0,
                    "recentre_keeper_bucket": 0,
                    "recentre_keeper_claimable": 0,
                    "recentre_keeper_paid": 0},
            "USD": {"lp_paid": 0, "lp_outstanding": 799,
                    "insurance_paid": 200,
                    "insurance_outstanding": 0,
                    "protocol_outstanding": 0,
                    "recentre_keeper_allocation": 0,
                    "recentre_keeper_bucket": 0,
                    "recentre_keeper_claimable": 0,
                    "recentre_keeper_paid": 0}})
        entry = state.journal[-1]
        self.assertEqual(entry["kind"],
                         "claim_insurance_fees")
        self.assertEqual(entry["base_payout_cents"], 200)
        self.assertEqual(entry["quote_payout_cents"], 200)
        self.assertEqual(
            entry["base_insurance_allocation_cents"], 200)
        self.assertEqual(
            entry["quote_insurance_allocation_cents"], 200)
        self.assertEqual(entry["fee_base_cents"],
                         state.fee_balances["EUR"])
        self.assertEqual(entry["fee_quote_cents"],
                         state.fee_balances["USD"])
        self.assert_conservation(state)

    def test_zero_and_second_claim_refuse_atomically(self):
        state = two_holder_pool()
        snapshot = state.to_dict()
        with self.assertRaises(amm.AmmError):
            state.claim_insurance_fees()
        self.assertEqual(state.to_dict(), snapshot)
        swap_both_ways(state)
        state.claim_insurance_fees()
        snapshot = state.to_dict()
        journal_len = len(state.journal)
        with self.assertRaises(amm.AmmError):
            state.claim_insurance_fees()
        self.assertEqual(state.to_dict(), snapshot)
        self.assertEqual(len(state.journal), journal_len)
        self.assert_conservation(state)

    def test_claim_then_more_swaps_pays_only_increment(self):
        state = pool()
        state.swap(amm.BASE_TO_QUOTE, 2_000_000)
        self.assertEqual(state.claim_insurance_fees(),
                         (0, 200))
        state.swap(amm.QUOTE_TO_BASE, 2_000_000)
        state.swap(amm.BASE_TO_QUOTE, 1_000_000)
        # Expected payout recomputed from the cumulative
        # allocation minus what was already paid.
        expected = {
            currency: state.fee_split_balances[currency]
            ["insurance"]
            - state.fee_claim_balances[currency]
            ["insurance_paid"]
            for currency in ("EUR", "USD")}
        self.assertEqual(expected["EUR"], 200)
        self.assertGreater(expected["USD"], 0)
        self.assertEqual(state.insurance_claimable, expected)
        self.assertEqual(state.claim_insurance_fees(),
                         (expected["EUR"], expected["USD"]))
        self.assertEqual(state.insurance_claimable,
                         {"EUR": 0, "USD": 0})
        entry = state.journal[-1]
        self.assertEqual(
            entry["quote_insurance_allocation_cents"],
            state.fee_split_balances["USD"]["insurance"])
        self.assert_conservation(state)

    def test_one_cent_fee_rounding_remainder_to_insurance(self):
        # Split rounding: insurance takes the remainder, so
        # a 1-cent cumulative fee allocates LP 0 /
        # insurance 1 and the claim pays that cent; no
        # threshold is invented.
        self.assertEqual(amm.split_fee_amount(1),
                         {"lp": 0, "insurance": 1,
                          "protocol": 0})
        state = pool()
        quoted = state.quote(amm.BASE_TO_QUOTE, 2_100)
        self.assertEqual(quoted.fee_cents, 1)
        state.swap(amm.BASE_TO_QUOTE, 2_100)
        self.assertEqual(state.insurance_claimable,
                         {"EUR": 0, "USD": 1})
        self.assertEqual(state.lp_claimable("alice"),
                         {"EUR": 0, "USD": 0})
        self.assertEqual(state.claim_insurance_fees(), (0, 1))
        self.assertEqual(state.fee_balances,
                         {"EUR": 0, "USD": 0})
        with self.assertRaises(amm.AmmError):
            state.claim_insurance_fees()
        self.assert_conservation(state)

    def test_lp_and_insurance_claims_interleaved(self):
        state = two_holder_pool()
        swap_both_ways(state)
        self.assertEqual(state.claim_lp_fees("alice"),
                         (533, 532))
        # Insurance outstanding is untouched by the LP
        # payout, and bob's claim by the insurance payout.
        self.assertEqual(state.insurance_claimable,
                         {"EUR": 200, "USD": 200})
        self.assertEqual(state.claim_insurance_fees(),
                         (200, 200))
        self.assertEqual(state.lp_claimable("bob"),
                         {"EUR": 266, "USD": 266})
        self.assertEqual(state.claim_lp_fees("bob"),
                         (266, 266))
        # What stays per currency is the 1 cent of
        # accumulator dust inside LP outstanding.
        self.assertEqual(state.fee_balances,
                         {"EUR": 1, "USD": 1})
        self.assertEqual(
            state.fee_claim_balances["EUR"]["lp_outstanding"],
            1)
        self.assertEqual(
            state.fee_claim_balances["USD"]["lp_outstanding"],
            1)
        self.assert_conservation(state)

    def test_recentre_dust_and_lp_slice_untouched(self):
        # Same small pool as the LP dust test: 1 cent of
        # unallocated recentre dust in the USD fee balance.
        state = amm.HybridAmm(
            "EUR", "USD", oracle_rate_num=1, oracle_rate_den=1,
            cl_base_cents=100_000, cl_quote_cents=100_000,
            cl_range_bps=100, ss_base_cents=100_000,
            ss_quote_cents=100_000, ss_amplification=100,
            genesis_lp_holder="alice")
        state.swap(amm.BASE_TO_QUOTE, 100)
        entry = state.recentre(110, 100)
        self.assertEqual(entry["dust_fee_quote_cents"], 1)
        state.swap(amm.BASE_TO_QUOTE, 20_000)
        split = state.fee_split_balances["USD"]
        self.assertGreater(split["insurance"], 0)
        self.assertEqual(state.claim_insurance_fees(),
                         (0, split["insurance"]))
        # What stays is exactly the LP slice plus the dust.
        self.assertEqual(state.fee_balances["USD"],
                         split["lp"] + 1)
        self.assertEqual(state.lp_claimable("alice")["USD"],
                         split["lp"])
        claims = state.fee_claim_balances["USD"]
        self.assertEqual(claims["insurance_paid"],
                         split["insurance"])
        self.assertEqual(claims["insurance_outstanding"], 0)
        self.assert_conservation(state)

    def exercised(self):
        state = two_holder_pool()
        swap_both_ways(state)
        state.claim_insurance_fees()
        state.claim_lp_fees("alice")
        state.swap(amm.BASE_TO_QUOTE, 1_000_000)
        state.claim_insurance_fees()
        return state

    def test_journal_round_trip_preserves_insurance_paid(self):
        state = self.exercised()
        loaded = amm.HybridAmm.from_dict(state.to_dict())
        self.assertEqual(loaded.to_dict(), state.to_dict())
        self.assertEqual(loaded.fee_claim_balances,
                         state.fee_claim_balances)
        self.assertEqual(loaded.insurance_claimable,
                         state.insurance_claimable)
        self.assertEqual(loaded.fee_balances,
                         state.fee_balances)
        self.assert_conservation(loaded)

    def test_forged_insurance_payout_fails_even_rechained(self):
        for field, delta in (
                ("base_payout_cents", 1),
                ("quote_payout_cents", 1),
                ("base_insurance_allocation_cents", 1),
                ("quote_insurance_allocation_cents", -1),
                ("fee_base_cents", -1),
                ("fee_quote_cents", -1)):
            data = self.exercised().to_dict()
            claim = next(
                e for e in data["journal"]
                if e["kind"] == "claim_insurance_fees")
            claim[field] += delta
            with self.assertRaises(amm.AmmError, msg=field):
                amm.HybridAmm.from_dict(self.rechain(data))

    def test_old_journal_without_insurance_claim_loads(self):
        # A journal with swaps and an LP claim but no
        # insurance claim (the previous writer shape for
        # every entry kind it contains) loads exactly, and
        # the insurance slice is then claimable.
        state = two_holder_pool()
        swap_both_ways(state)
        state.claim_lp_fees("alice")
        data = state.to_dict()
        self.assertNotIn(
            "claim_insurance_fees",
            [e["kind"] for e in data["journal"]])
        loaded = amm.HybridAmm.from_dict(copy.deepcopy(data))
        self.assertEqual(loaded.to_dict(), data)
        self.assertEqual(loaded.insurance_claimable,
                         {"EUR": 200, "USD": 200})
        self.assertEqual(loaded.claim_insurance_fees(),
                         state.claim_insurance_fees())
        self.assertEqual(loaded.to_dict(), state.to_dict())


if __name__ == "__main__":
    unittest.main()
