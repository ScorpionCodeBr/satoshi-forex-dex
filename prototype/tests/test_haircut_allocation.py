# Offline tests for the per-holder pro-rata haircut
# allocation (insurance.allocate_haircut_sats /
# InsuranceKeeper.haircut_allocation_sats, mirrored by
# composed.ComposedKeeper.haircut_allocation_sats;
# DECISIONS.md section 18): largest-remainder exact-sum
# allocation of one draw's uncovered sats over the
# event-time holder snapshot, reporting only -- nothing
# moves, nothing journals, nobody is debited.
#
# Expected allocations below are hand-computed literals
# (arithmetic in the comments), not re-derived by
# replicating the implementation's sort. The one property
# test checks the invariants (exact sum, every holder
# within < 1 sat of the exact Fraction share) instead.

import copy
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import composed  # noqa: E402
import engine  # noqa: E402
import insurance  # noqa: E402

allocate = insurance.allocate_haircut_sats

# Base vector, hand-computed. U = 100,003 sats, supply
# 100,000,000 cents. Exact shares U * balance / supply:
#   whale 50,000,000 -> 50,001.5      floor 50,001 rem 50,000,000
#   mid   30,000,000 -> 30,000.9      floor 30,000 rem 90,000,000
#   small 19,999,900 -> 20,000.499997 floor 20,000 rem 49,999,700
#   tiny         100 ->      0.100003 floor      0 rem 10,000,300
# Floors sum to 100,001, residual 2 sats to the largest
# remainders: mid (90,000,000), then whale (50,000,000,
# just ahead of small's 49,999,700).
BASE_SNAPSHOT = {"whale": 50_000_000, "mid": 30_000_000,
                 "small": 19_999_900, "tiny": 100}
BASE_SUPPLY = 100_000_000
BASE_EXPECTED = {"mid": 30_001, "small": 20_000,
                 "tiny": 0, "whale": 50_002}


def _rechain(journal, module):
    prev = module.GENESIS_PREV_HASH
    for seq, entry in enumerate(journal):
        entry["seq"] = seq
        entry["prev_hash"] = prev
        entry["entry_hash"] = module._entry_hash(entry)
        prev = entry["entry_hash"]


def keeper_with_uncovered(amount=500):
    """Fresh keeper with a legacy (pre-section-19) draw
    journal entry whose whole shortfall is uncovered:
    the asserted-amount shape loads only as history now,
    and the allocation bound is this test's subject."""
    keeper = insurance.InsuranceKeeper(engine.Engine())
    data = keeper.to_dict()
    data["journal"].append({
        "kind": "draw", "currency": "USD",
        "shortfall_sats": amount, "covered_sats": 0,
        "uncovered_sats": amount, "fund_balance_after": 0,
        "draws_after": 1})
    _rechain(data["journal"], insurance)
    loaded = insurance.InsuranceKeeper.from_dict(data)
    assert loaded.uncovered_sats("USD") == amount
    return loaded


def composed_with_uncovered(amount=500):
    """Composed mirror of keeper_with_uncovered: legacy
    draw entries in both journals, rechained."""
    keeper = composed.ComposedKeeper(engine.Engine())
    data = keeper.to_dict()
    data["insurance"]["journal"].append({
        "kind": "draw", "currency": "USD",
        "shortfall_sats": amount, "covered_sats": 0,
        "uncovered_sats": amount, "fund_balance_after": 0,
        "draws_after": 1})
    _rechain(data["insurance"]["journal"], insurance)
    data["journal"].append({
        "kind": "draw", "currency": "USD",
        "shortfall_sats": amount, "covered_sats": 0,
        "uncovered_sats": amount,
        "insurance_len_before": 0, "insurance_len_after": 1,
        "autoroll_len_before": 0, "autoroll_len_after": 0})
    _rechain(data["journal"], composed)
    loaded = composed.ComposedKeeper.from_dict(data)
    assert loaded.uncovered_sats("USD") == amount
    return loaded


class AllocateHaircutSatsTest(unittest.TestCase):
    def test_base_vector_hand_literal(self):
        result = allocate(100_003, dict(BASE_SNAPSHOT),
                          BASE_SUPPLY, 0)
        self.assertEqual(result, BASE_EXPECTED)
        self.assertEqual(sum(result.values()), 100_003)
        # Fresh dict sorted by holder id.
        self.assertEqual(list(result), sorted(BASE_EXPECTED))

    def test_insertion_order_independent(self):
        reversed_snapshot = dict(
            reversed(list(BASE_SNAPSHOT.items())))
        self.assertEqual(
            allocate(100_003, reversed_snapshot,
                     BASE_SUPPLY, 7),
            BASE_EXPECTED)

    def test_remainder_tie_breaks_by_larger_balance(self):
        # U = 5, supply 100: x exact 1.5 (floor 1, rem 50),
        # y exact 3.5 (floor 3, rem 50). Residual 1, tied
        # remainders, so the larger balance (y) gets it.
        self.assertEqual(
            allocate(5, {"x": 30, "y": 70}, 100, 0),
            {"x": 1, "y": 4})
        self.assertEqual(
            allocate(5, {"y": 70, "x": 30}, 100, 3),
            {"x": 1, "y": 4})

    def test_full_tie_breaks_by_draw_seq_hash(self):
        # alice/bob 50/50 of supply 100, U = 1: floors 0/0,
        # remainders 50/50, balances equal, residual 1.
        # SHA256("0\0alice") = 52255789... < SHA256("0\0bob")
        # = b9c11420..., so alice gets the sat at draw_seq 0;
        # at draw_seq 1 the hashes are b5ae40c8... (alice)
        # and 1d1d28ed... (bob), so bob gets it -- the seed
        # flips the winner, no holder class is favored.
        snapshot = {"alice": 50, "bob": 50}
        self.assertEqual(allocate(1, snapshot, 100, 0),
                         {"alice": 1, "bob": 0})
        self.assertEqual(allocate(1, snapshot, 100, 1),
                         {"alice": 0, "bob": 1})
        # Deterministic across insertion orders.
        flipped = {"bob": 50, "alice": 50}
        self.assertEqual(allocate(1, flipped, 100, 0),
                         {"alice": 1, "bob": 0})
        self.assertEqual(allocate(1, flipped, 100, 1),
                         {"alice": 0, "bob": 1})

    def test_zero_uncovered(self):
        self.assertEqual(
            allocate(0, dict(BASE_SNAPSHOT), BASE_SUPPLY, 0),
            {"mid": 0, "small": 0, "tiny": 0, "whale": 0})
        self.assertEqual(allocate(0, {}, 0, 0), {})

    def test_exact_sum_and_within_one_sat_property(self):
        balances = {"h%d" % i: b for i, b in enumerate(
            [1, 2, 3, 7, 11, 101, 1_000, 999_983])}
        supply = sum(balances.values())
        for uncovered in (1, 7, 12_345, 1_000_000):
            result = allocate(uncovered, balances, supply, 42)
            self.assertEqual(sum(result.values()), uncovered)
            for holder_id, balance in balances.items():
                exact = Fraction(uncovered * balance, supply)
                self.assertLess(
                    abs(result[holder_id] - exact), 1)

    def test_snapshot_not_mutated_and_result_fresh(self):
        snapshot = dict(BASE_SNAPSHOT)
        before = copy.deepcopy(snapshot)
        result = allocate(100_003, snapshot, BASE_SUPPLY, 0)
        self.assertEqual(snapshot, before)
        result["whale"] = -1
        self.assertEqual(
            allocate(100_003, snapshot, BASE_SUPPLY, 0),
            BASE_EXPECTED)
        self.assertEqual(snapshot, before)

    def test_validation_refuses_whole(self):
        good = dict(BASE_SNAPSHOT)
        bad_calls = [
            # Malformed uncovered amount.
            (True, good, BASE_SUPPLY, 0),
            (-1, good, BASE_SUPPLY, 0),
            (1.5, good, BASE_SUPPLY, 0),
            ("5", good, BASE_SUPPLY, 0),
            (None, good, BASE_SUPPLY, 0),
            # Malformed supply at draw.
            (5, good, True, 0),
            (5, good, -1, 0),
            (5, good, 1.5, 0),
            (5, good, None, 0),
            # Malformed draw_seq.
            (5, good, BASE_SUPPLY, True),
            (5, good, BASE_SUPPLY, -1),
            (5, good, BASE_SUPPLY, 1.5),
            (5, good, BASE_SUPPLY, "0"),
            (5, good, BASE_SUPPLY, None),
            # Snapshot not a dict.
            (5, [("a", 100)], 100, 0),
            (5, None, 0, 0),
            # Malformed holder ids.
            (5, {"": 100}, 100, 0),
            (5, {"   ": 100}, 100, 0),
            (5, {None: 100}, 100, 0),
            (5, {7: 100}, 100, 0),
            # Malformed balances: zero refused, bool refused.
            (5, {"a": 0, "b": 100}, 100, 0),
            (5, {"a": -1, "b": 101}, 100, 0),
            (5, {"a": 1.5, "b": 98.5}, 100, 0),
            (5, {"a": True, "b": 99}, 100, 0),
            # Empty snapshot with uncovered > 0.
            (5, {}, 0, 0),
            # Snapshot must sum to supply exactly, no rescale.
            (5, good, BASE_SUPPLY - 1, 0),
            (5, good, BASE_SUPPLY + 1, 0),
            (0, {}, 100, 0),
            (0, good, BASE_SUPPLY - 1, 0),
        ]
        for args in bad_calls:
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(args)):
                allocate(*args)


class KeeperHaircutAllocationTest(unittest.TestCase):
    def test_keeper_allocation_and_journal_unchanged(self):
        keeper = keeper_with_uncovered(500)
        journal_len = len(keeper.journal)
        balances_before = keeper.balances("USD")
        # 500 sats over 60/40 of supply 100: exact 300/200.
        self.assertEqual(
            keeper.haircut_allocation_sats(
                "USD", 500, {"a": 60, "b": 40}, 100, 0),
            {"a": 300, "b": 200})
        self.assertEqual(
            keeper.haircut_allocation_sats(
                "USD", 0, {"a": 60, "b": 40}, 100, 0),
            {"a": 0, "b": 0})
        # Reporting only: nothing journaled, nothing moved.
        self.assertEqual(len(keeper.journal), journal_len)
        self.assertEqual(keeper.balances("USD"),
                         balances_before)

    def test_keeper_refusals_journal_nothing(self):
        keeper = keeper_with_uncovered(500)
        journal_len = len(keeper.journal)
        snapshot = {"a": 60, "b": 40}
        bad_calls = [
            # Over the cumulative uncovered total (500):
            # allocating more would retro-assign haircuts
            # this currency never recorded.
            ("USD", 501, snapshot, 100, 0),
            ("USD", True, snapshot, 100, 0),
            ("USD", -1, snapshot, 100, 0),
            ("USD", 1.5, snapshot, 100, 0),
            # Unknown currency.
            ("GBP", 1, snapshot, 100, 0),
            (None, 1, snapshot, 100, 0),
            # Malformed snapshot / draw_seq delegate.
            ("USD", 5, {"a": 0, "b": 100}, 100, 0),
            ("USD", 5, snapshot, 99, 0),
            ("USD", 5, snapshot, 100, -1),
        ]
        for args in bad_calls:
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(args)):
                keeper.haircut_allocation_sats(*args)
        self.assertEqual(len(keeper.journal), journal_len)
        self.assertEqual(keeper.uncovered_sats("USD"), 500)

    def test_keeper_no_draws_yet(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        self.assertEqual(
            keeper.haircut_allocation_sats(
                "USD", 0, {"a": 100}, 100, 0),
            {"a": 0})
        with self.assertRaises(insurance.InsuranceError):
            keeper.haircut_allocation_sats(
                "USD", 1, {"a": 100}, 100, 0)
        self.assertEqual(len(keeper.journal), 0)


class ComposedHaircutAllocationTest(unittest.TestCase):
    def test_composed_mirror_and_error_conversion(self):
        keeper = composed_with_uncovered(500)
        journal_len = len(keeper.journal)
        self.assertEqual(
            keeper.haircut_allocation_sats(
                "USD", 500, {"a": 60, "b": 40}, 100, 0),
            {"a": 300, "b": 200})
        bad_calls = [
            ("USD", 501, {"a": 60, "b": 40}, 100, 0),
            ("GBP", 1, {"a": 100}, 100, 0),
            ("USD", 5, {"a": 0, "b": 100}, 100, 0),
            ("USD", 5, {"a": 60, "b": 40}, 99, 0),
            ("USD", 5, {"a": 60, "b": 40}, 100, True),
        ]
        for args in bad_calls:
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(args)):
                keeper.haircut_allocation_sats(*args)
        self.assertEqual(len(keeper.journal), journal_len)


if __name__ == "__main__":
    unittest.main()
