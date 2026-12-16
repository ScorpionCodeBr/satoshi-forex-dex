# Offline tests for LP fee-claim payout at pool level in
# the SFD Phase 2 emulated hybrid AMM (amm.py): pro-rata
# accrual through the fee-per-share accumulator, settlement
# on deposit/withdraw, claim_lp_fees payout and refusals,
# the locked-genesis stranded portion, conservation of the
# fee balance, and journal replay of claim entries.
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
    return amm.HybridAmm(
        "EUR", "USD", oracle_rate_num=1, oracle_rate_den=1,
        cl_base_cents=10_000_000, cl_quote_cents=10_000_000,
        cl_range_bps=100, ss_base_cents=10_000_000,
        ss_quote_cents=10_000_000, ss_amplification=100,
        genesis_lp_holder=holder)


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
        # dust + insurance + protocol + LP allocation - LP
        # paid. Dust is fee balance minus cumulative swap
        # fees; everything else is the split/claim views.
        for currency in ("EUR", "USD"):
            dust = state.fee_balances[currency] \
                - state.swap_fee_balances[currency] \
                + state.fee_claim_balances[currency]["lp_paid"]
            self.assertGreaterEqual(dust, 0, currency)
            split = state.fee_split_balances[currency]
            claims = state.fee_claim_balances[currency]
            self.assertEqual(
                state.fee_balances[currency],
                dust + split["insurance"] + split["protocol"]
                + split["lp"] - claims["lp_paid"],
                currency)
            self.assertEqual(
                claims["lp_outstanding"],
                split["lp"] - claims["lp_paid"], currency)
            self.assertEqual(claims["insurance_outstanding"],
                             split["insurance"], currency)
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


if __name__ == "__main__":
    unittest.main()
