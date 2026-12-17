# Cohort tails (docs/cohort-tail-council.md): the refund cliff
# the 2026-12-17 adversarial pass proved, as a regression.
#
# Before: a cohort vault pre-signed only its band buckets, so
# bucket 3071 (a hair under the 2x prototype floor) completed
# nothing and the refund paid the user 111,111 of 222,222 sats,
# where bucket 3072 paid 221,194 -- half the vault riding on one
# bucket edge, and a bribe of the whole counterparty share.
# After: every attestable bucket of the pinned table carries a
# CET, clamped below the floor (the whole total to the user) and
# above the cap (the cap split), and the attested bucket itself
# is clamped to the table so no price names a bucket no vault
# signed.
#
# Signet/test only. No mainnet keys, no real funds.

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cohort_attestation as cohort  # noqa: E402

P0 = 9_000_000
MINT = 10_000


def plan(cls):
    _, rows = cohort.cohort_plan_for_terms(P0, MINT, cls)
    return {r["bucket"]: r for r in rows}, rows


class CohortTailTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plans = {c: plan(c) for c in ("2x", "1.5x")}

    def test_every_attestable_bucket_settles_and_conserves(self):
        for cls, total in (("2x", 222_222), ("1.5x", 333_333)):
            rows_by_bucket, rows = self.plans[cls]
            self.assertEqual(len(rows), cohort.MAX_BUCKET + 1)
            self.assertEqual([r["bucket"] for r in rows],
                             list(range(cohort.MAX_BUCKET + 1)))
            for r in rows:
                self.assertEqual(r["user_sats"] + r["hp_sats"], total)
                self.assertGreaterEqual(r["user_sats"], 0)
                self.assertGreaterEqual(r["hp_sats"], 0)
            # Monotone: no bucket pays the user more than its
            # cheaper neighbour, so no edge is worth bribing for
            # more than one grid step.
            self.assertTrue(all(
                a["user_sats"] >= b["user_sats"]
                for a, b in zip(rows, rows[1:])))

    def test_floor_cliff_is_gone(self):
        # The adversarial numbers: -60% is bucket 3026 at 2x,
        # -70% bucket 2969 at 1.5x; both paid the refund before.
        rows, _ = self.plans["2x"]
        self.assertEqual(rows[3071]["user_sats"], 222_222)
        self.assertEqual(rows[3026]["user_sats"], 222_222)
        self.assertEqual(rows[0]["user_sats"], 222_222)
        self.assertEqual(rows[3072]["user_sats"], 221_194)  # band intact
        rows, _ = self.plans["1.5x"]
        self.assertEqual(rows[2989]["user_sats"], 333_333)
        self.assertEqual(rows[2969]["user_sats"], 333_333)
        self.assertEqual(rows[2990]["user_sats"], 332_959)

    def test_cap_tail_pays_the_cap_split_not_the_refund(self):
        for cls, cap in (("2x", (55_556, 166_666)),
                         ("1.5x", (55_556, 277_777))):
            rows, _ = self.plans[cls]
            self.assertEqual(rows[3349]["user_sats"], 55_562)  # band intact
            for k in (3350, 3400, cohort.MAX_BUCKET):
                self.assertEqual(
                    (rows[k]["user_sats"], rows[k]["hp_sats"]), cap)

    def test_no_edge_moves_more_than_a_grid_step(self):
        # The bribe bound, measured: the largest one-bucket jump
        # in the user's share, against the 111,111 / 222,222 sats
        # the refund cliff offered at the floor.
        for cls, total in (("2x", 222_222), ("1.5x", 333_333)):
            _, rows = self.plans[cls]
            jump = max(a["user_sats"] - b["user_sats"]
                       for a, b in zip(rows, rows[1:]))
            self.assertLess(jump, total // 100, f"{cls} jump {jump}")

    def test_attested_bucket_is_clamped_to_the_table(self):
        self.assertEqual(cohort.attested_bucket_for_price(1), 0)
        self.assertEqual(
            cohort.attested_bucket_for_price(10 ** 18),
            cohort.MAX_BUCKET)
        self.assertEqual(
            cohort.attested_bucket_for_price(9_450_000),
            cohort.bucket_for_price(9_450_000))
        # And the message layer cannot name a bucket past it.
        with self.assertRaises(cohort.CohortError):
            cohort.bucket_message("e", "USD", 1, cohort.MAX_BUCKET + 1)

    def test_verifier_refuses_a_band_only_or_tampered_plan(self):
        _, rows = self.plans["2x"]
        band_only = [r for r in rows if 3072 <= r["bucket"] <= 3349]
        self.assertTrue(cohort.verify_vault_cet_plan(
            band_only, P0, MINT, "2x"))
        tampered = copy.deepcopy(rows)
        tampered[3026]["user_sats"] -= 1
        tampered[3026]["hp_sats"] += 1
        self.assertTrue(cohort.verify_vault_cet_plan(
            tampered, P0, MINT, "2x"))


if __name__ == "__main__":
    unittest.main()
