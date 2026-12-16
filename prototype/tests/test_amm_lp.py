# Offline tests for LP shares in the SFD Phase 2 emulated
# hybrid AMM (amm.py): genesis shares (named holder or
# locked), deposit allocation/minting, withdraw payout/burn,
# atomic refusals, fees never paid out, and a hash-chained
# journal whose deposit/withdraw amounts re-derive on load.
#
# The default pool is deliberately hand-checkable: oracle
# rate 1, CL and stableswap each 100,000/100,000 cents, so
# genesis value is 400,000 quote cents and genesis shares
# are exactly 400,000 (one share per quote cent of value).

import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import amm  # noqa: E402


def pool(holder="alice", cl=(100_000, 100_000),
         ss=(100_000, 100_000), range_bps=100, rate=(1, 1)):
    return amm.HybridAmm(
        "EUR", "USD", oracle_rate_num=rate[0],
        oracle_rate_den=rate[1], cl_base_cents=cl[0],
        cl_quote_cents=cl[1], cl_range_bps=range_bps,
        ss_base_cents=ss[0], ss_quote_cents=ss[1],
        ss_amplification=100, genesis_lp_holder=holder)


def value_quote_cents(state, base, quote):
    num, den = state.oracle_rate
    return Fraction(quote) + Fraction(base * num, den)


def pool_value(state):
    return value_quote_cents(
        state,
        state.cl_reserves["EUR"] + state.ss_reserves["EUR"],
        state.cl_reserves["USD"] + state.ss_reserves["USD"])


class AmmLpTest(unittest.TestCase):
    # -- genesis -----------------------------------------------------

    def test_genesis_holder_minted_floor_of_pool_value(self):
        # Rate 1.08, each sub-pool 46,296 EUR / 50,000 USD
        # cents: value = 100,000 + 92,592 * 1.08 = 199,999.36
        # quote cents, floored to 199,999 shares.
        state = pool(cl=(46_296, 50_000), ss=(46_296, 50_000),
                     rate=(108, 100))
        self.assertEqual(state.total_shares, 199_999)
        self.assertEqual(state.lp_shares("alice"), 199_999)
        self.assertEqual(state.locked_shares, 0)
        self.assertEqual(state.genesis_lp_holder, "alice")
        genesis = state.journal[0]
        self.assertEqual(genesis["genesis_lp_holder"], "alice")
        self.assertEqual(genesis["genesis_shares"], 199_999)

    def test_locked_genesis_counted_but_unowned(self):
        state = pool(holder=None)
        self.assertEqual(state.total_shares, 400_000)
        self.assertEqual(state.locked_shares, 400_000)
        self.assertEqual(state.lp_holders, {})
        self.assertEqual(state.lp_shares("anyone"), 0)
        self.assertIsNone(state.journal[0]["genesis_lp_holder"])
        # Priced fairly against the locked shares: a 20,000
        # quote-cent deposit mints 20,000 shares, and burning
        # them all returns exactly the deposit (no swaps yet),
        # leaving the locked genesis untouched.
        self.assertEqual(state.deposit("bob", 10_000, 10_000),
                         20_000)
        self.assertEqual(state.withdraw("bob", 20_000),
                         (10_000, 10_000))
        self.assertEqual(state.total_shares, 400_000)
        self.assertEqual(state.locked_shares, 400_000)
        self.assertEqual(state.lp_holders, {})

    def test_bad_genesis_holder_refused(self):
        for holder in ("", 123, True, 1.5):
            with self.assertRaises(amm.AmmError):
                pool(holder=holder)

    # -- deposit -------------------------------------------------------

    def test_deposit_mints_proportionally_and_allocates(self):
        # CL holds 75% of pool value, stableswap 25%: a
        # 10,000/10,000 deposit allocates 7,500/7,500 to CL
        # and 2,500/2,500 to stableswap, and mints
        # 800,000 * 20,000 / 800,000 = 20,000 shares.
        state = pool(cl=(300_000, 300_000), ss=(100_000, 100_000))
        self.assertEqual(state.deposit("bob", 10_000, 10_000),
                         20_000)
        self.assertEqual(state.cl_reserves,
                         {"EUR": 307_500, "USD": 307_500})
        self.assertEqual(state.ss_reserves,
                         {"EUR": 102_500, "USD": 102_500})
        self.assertEqual(state.lp_shares("bob"), 20_000)
        self.assertEqual(state.total_shares, 820_000)
        entry = state.journal[-1]
        self.assertEqual(entry["kind"], "deposit")
        self.assertEqual(entry["cl_base_deposit_cents"], 7_500)
        self.assertEqual(entry["ss_quote_deposit_cents"], 2_500)
        self.assertEqual(entry["shares_minted"], 20_000)

    def test_second_deposit_after_swap_priced_on_new_reserves(self):
        state = pool()
        self.assertEqual(state.deposit("bob", 10_000, 10_000),
                         20_000)
        state.swap(amm.BASE_TO_QUOTE, 20_000)
        total_before = state.total_shares
        value_before = pool_value(state)
        cl_before = dict(state.cl_reserves)
        ss_before = dict(state.ss_reserves)
        minted = state.deposit("carol", 5_000, 5_000)
        # Exact floor of total * deposit value / pool value,
        # recomputed from the pre-deposit reserves.
        expected = int(total_before
                       * value_quote_cents(state, 5_000, 5_000)
                       / value_before)
        self.assertEqual(minted, expected)
        self.assertEqual(state.lp_shares("carol"), minted)
        # Allocation legs sum to the deposit per currency:
        # value is never created or lost in the split.
        self.assertEqual(
            state.cl_reserves["EUR"] - cl_before["EUR"]
            + state.ss_reserves["EUR"] - ss_before["EUR"], 5_000)
        self.assertEqual(
            state.cl_reserves["USD"] - cl_before["USD"]
            + state.ss_reserves["USD"] - ss_before["USD"], 5_000)

    def test_one_sided_deposit_keeps_pool_quotable(self):
        # A one-sided deposit skews the CL position toward its
        # edge; the enlarged position must still be in range
        # (deposit validates it) and the pool still quotes.
        state = pool(range_bps=10)
        minted = state.deposit("bob", 50_000, 0)
        self.assertGreater(minted, 0)
        priced = state.quote(amm.BASE_TO_QUOTE, 1_000)
        self.assertGreater(priced.gross_out_cents, 0)

    def test_dust_deposit_refused_atomically(self):
        # Re-centring to rate 10 lifts pool value far above
        # one quote cent per share, so a 1-cent deposit would
        # mint zero shares and refuses whole.
        state = pool()
        state.recentre(10, 1)
        snapshot = state.to_dict()
        with self.assertRaises(amm.AmmError):
            state.deposit("bob", 0, 1)
        self.assertEqual(state.to_dict(), snapshot)

    def test_bad_deposit_inputs_refused_atomically(self):
        state = pool()
        snapshot = state.to_dict()
        for holder, base, quote in (
                ("", 100, 100), (123, 100, 100), (True, 100, 100),
                ("bob", True, 100), ("bob", 1.5, 100),
                ("bob", "100", 100), ("bob", -1, 100),
                ("bob", 100, -1), ("bob", 0, 0)):
            with self.assertRaises(amm.AmmError):
                state.deposit(holder, base, quote)
        self.assertEqual(state.to_dict(), snapshot)

    # -- withdraw ------------------------------------------------------

    def test_withdraw_pays_proportional_slice_and_burns(self):
        state = pool()
        state.deposit("bob", 10_000, 10_000)   # 20,000 shares
        # 10,000 of 420,000 shares: each sub-pool pays
        # floor(105,000 * 10,000 / 420,000) = 2,500 per side.
        self.assertEqual(state.withdraw("bob", 10_000),
                         (5_000, 5_000))
        self.assertEqual(state.lp_shares("bob"), 10_000)
        self.assertEqual(state.total_shares, 410_000)
        self.assertEqual(state.cl_reserves,
                         {"EUR": 102_500, "USD": 102_500})
        self.assertEqual(state.ss_reserves,
                         {"EUR": 102_500, "USD": 102_500})
        entry = state.journal[-1]
        self.assertEqual(entry["kind"], "withdraw")
        self.assertEqual(entry["base_payout_cents"], 5_000)
        self.assertEqual(entry["holder_shares"], 10_000)

    def test_withdraw_unknown_or_overdraw_refused_atomically(self):
        state = pool()
        state.deposit("bob", 10_000, 10_000)
        snapshot = state.to_dict()
        with self.assertRaises(amm.AmmError):
            state.withdraw("mallory", 1)
        with self.assertRaises(amm.AmmError):
            state.withdraw("bob", 20_001)
        self.assertEqual(state.to_dict(), snapshot)

    def test_last_lp_full_exit_refused(self):
        # Alice owns every share; withdrawing them all would
        # drain both stableswap sides -- pool closure is not
        # designed, so it refuses whole.
        state = pool()
        snapshot = state.to_dict()
        with self.assertRaises(amm.AmmError):
            state.withdraw("alice", state.total_shares)
        self.assertEqual(state.to_dict(), snapshot)

    def test_dust_withdraw_refused_atomically(self):
        # One share of 400,000 pays floor(100,000/400,000) = 0
        # from every reserve: refused rather than burned free.
        state = pool()
        snapshot = state.to_dict()
        with self.assertRaises(amm.AmmError):
            state.withdraw("alice", 1)
        self.assertEqual(state.to_dict(), snapshot)

    def test_bad_withdraw_inputs_refused_atomically(self):
        state = pool()
        snapshot = state.to_dict()
        for holder, shares in (("", 100), (123, 100),
                               ("alice", True), ("alice", 0),
                               ("alice", -5), ("alice", 1.5),
                               ("alice", "100")):
            with self.assertRaises(amm.AmmError):
                state.withdraw(holder, shares)
        self.assertEqual(state.to_dict(), snapshot)

    def test_fees_untouched_by_deposit_and_withdraw(self):
        # Fee split is the owner's open decision: fees stay
        # unallocated in the pool and withdraw never pays them.
        state = pool()
        state.swap(amm.BASE_TO_QUOTE, 20_000)
        fees = state.fee_balances
        self.assertGreater(fees["USD"], 0)
        state.deposit("bob", 10_000, 10_000)
        state.withdraw("bob", 10_000)
        self.assertEqual(state.fee_balances, fees)

    # -- journal replay --------------------------------------------------

    def exercised(self):
        state = pool()
        state.deposit("bob", 10_000, 10_000)
        state.swap(amm.BASE_TO_QUOTE, 20_000)
        state.withdraw("bob", 5_000)
        state.withdraw("alice", 10_000)
        state.recentre(110, 100)
        return state

    def test_journal_round_trip(self):
        state = self.exercised()
        loaded = amm.HybridAmm.from_dict(state.to_dict())
        self.assertEqual(loaded.to_dict(), state.to_dict())
        self.assertEqual(loaded.lp_holders, state.lp_holders)
        self.assertEqual(loaded.total_shares, state.total_shares)
        self.assertEqual(loaded.locked_shares, state.locked_shares)
        self.assertEqual(loaded.genesis_lp_holder, "alice")

    def rechain(self, data):
        # Recompute prev_hash/entry_hash over a tampered
        # journal, as a forger with the writer's algorithm
        # would (same helper as test_amm.py).
        prev = amm.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = amm._entry_hash(entry)
            prev = entry["entry_hash"]
        return data

    def test_forged_deposit_amount_fails_load_even_rechained(self):
        data = self.exercised().to_dict()
        data["journal"][1]["shares_minted"] += 1
        data["journal"][1]["holder_shares"] += 1
        with self.assertRaises(amm.AmmError):
            amm.HybridAmm.from_dict(self.rechain(data))

    def test_forged_withdraw_payout_fails_load_even_rechained(self):
        data = self.exercised().to_dict()
        withdraw = next(e for e in data["journal"]
                        if e["kind"] == "withdraw")
        withdraw["base_payout_cents"] += 1
        withdraw["cl_base_payout_cents"] += 1
        with self.assertRaises(amm.AmmError):
            amm.HybridAmm.from_dict(self.rechain(data))

    def test_forged_genesis_holder_fails_load_even_rechained(self):
        # Alice later withdraws genesis shares, so renaming
        # the genesis holder breaks replay of her withdrawal.
        data = self.exercised().to_dict()
        data["journal"][0]["genesis_lp_holder"] = "mallory"
        with self.assertRaises(amm.AmmError):
            amm.HybridAmm.from_dict(self.rechain(data))

    def test_old_journal_without_genesis_holder_field_refused(self):
        # Strict writer shape: a pre-LP journal missing the
        # genesis_lp_holder field does not load.
        data = self.exercised().to_dict()
        del data["journal"][0]["genesis_lp_holder"]
        with self.assertRaises(amm.AmmError):
            amm.HybridAmm.from_dict(self.rechain(data))


if __name__ == "__main__":
    unittest.main()
