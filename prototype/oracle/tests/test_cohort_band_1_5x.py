# A15 sub-item 5, Python half: the 1.5x cohort band [P0/3, 2.0x]
# (slices B10/A15, DECISIONS.md sections 21/33). Before this,
# vault_cet_plan had no class parameter at all -- the 2x band was
# hard-coded, so a 1.5x vault run through it silently pre-signed
# no CET for the cushion it was bought for (the Rust half refused
# 1.5x by name; the Python half did not even refuse).
#
# The vectors below are explicit on purpose: the Rust transaction
# layer is removing its 1.5x refusal in a parallel front, and the
# coordinator checks these exact rows across languages. Entry
# prices and mints are the terms.rs prototypes (SATUSD 9,000,000 /
# 10,000, SATEUR 8,333,333 / 10,000, SATBRL 51,300,000 /
# 1,000,000), declared examples, not market data. Band test is on
# the bucket representative: 3 * rep >= P0 and rep <= 2 * P0.

import copy
import unittest

from prototype.oracle import cohort_attestation as cohort

# (currency, P0, mint, C, HP, total, CETs, first row, last row)
VECTORS_1_5X = [
    ("USD", 9_000_000, 10_000, 111_111, 222_222, 333_333, 360,
     {"bucket": 2990, "price_cents": 3_003_371,
      "user_sats": 332_959, "hp_sats": 374},
     {"bucket": 3349, "price_cents": 17_998_040,
      "user_sats": 55_562, "hp_sats": 277_771}),
    ("EUR", 8_333_333, 10_000, 120_000, 240_000, 360_000, 359,
     {"bucket": 2975, "price_cents": 2_786_879,
      "user_sats": 358_824, "hp_sats": 1_176},
     {"bucket": 3333, "price_cents": 16_617_597,
      "user_sats": 60_177, "hp_sats": 299_823}),
    ("BRL", 51_300_000, 1_000_000, 1_949_317, 3_898_634, 5_847_951,
     359,
     {"bucket": 3339, "price_cents": 17_122_398,
      "user_sats": 5_840_303, "hp_sats": 7_648},
     {"bucket": 3697, "price_cents": 102_097_403,
      "user_sats": 979_457, "hp_sats": 4_868_494}),
]


class Band1_5xTest(unittest.TestCase):
    def test_cross_language_vectors(self):
        for (currency, p0, mint, user_c, hp_c, total, count,
             first, last) in VECTORS_1_5X:
            with self.subTest(currency=currency):
                terms, plan = cohort.cohort_plan_for_terms(
                    p0, mint, "1.5x")
                self.assertEqual(terms["user_collateral_sats"], user_c)
                self.assertEqual(terms["hp_collateral_sats"], hp_c)
                self.assertEqual(terms["total_sats"], total)
                self.assertEqual(hp_c, 2 * user_c)      # HP 2C
                self.assertEqual(total, 3 * user_c)     # total 3C
                # Whole table since the cohort-tail council; the
                # band is still `count` rows at these exact edges.
                self.assertEqual(len(plan), cohort.MAX_BUCKET + 1)
                self.assertEqual(last["bucket"] - first["bucket"] + 1,
                                 count)
                self.assertEqual(plan[first["bucket"]], first)
                self.assertEqual(plan[last["bucket"]], last)
                for row in plan:
                    self.assertEqual(row["user_sats"] + row["hp_sats"],
                                     total)
                self.assertEqual(plan[first["bucket"] - 1]["user_sats"],
                                 total)
                # The band edges are the class edges, exactly.
                self.assertLess(3 * cohort.bucket_representative_cents(
                    first["bucket"] - 1), p0)
                self.assertGreater(cohort.bucket_representative_cents(
                    last["bucket"] + 1), 2 * p0)

    def test_2x_plan_unchanged_by_the_class_parameter(self):
        # The legacy call and the explicit 2x call are one plan;
        # its band rows are the published 278-row USD band.
        legacy = cohort.vault_cet_plan(9_000_000, 10_000, 222_222)
        terms, plan = cohort.cohort_plan_for_terms(
            9_000_000, 10_000, "2x")
        self.assertEqual(legacy, plan)
        self.assertEqual(len(plan), cohort.MAX_BUCKET + 1)
        self.assertEqual(plan[3072], {"bucket": 3072,
                                   "price_cents": 4_520_912,
                                   "user_sats": 221_194,
                                   "hp_sats": 1_028})
        self.assertEqual(terms["total_sats"], 222_222)

    def test_the_cushion_is_covered_and_pays(self):
        # -60% and -66% buckets: real splits at 1.5x, the clamped
        # whole total at 2x -- exactly the rows the hard-coded 2x
        # band used to drop without a word.
        _, plan15 = cohort.cohort_plan_for_terms(9_000_000, 10_000,
                                                 "1.5x")
        _, plan2 = cohort.cohort_plan_for_terms(9_000_000, 10_000,
                                                "2x")
        rows15 = {r["bucket"]: r for r in plan15}
        for price, bucket, user, hp in (
                (3_600_000, 3026, 278_236, 55_097),
                (3_060_000, 2994, 326_382, 6_951)):
            self.assertEqual(cohort.bucket_for_price(price), bucket)
            self.assertEqual(rows15[bucket]["user_sats"], user)
            self.assertEqual(rows15[bucket]["hp_sats"], hp)
            self.assertEqual(plan2[bucket]["user_sats"], 222_222)
        # At -60% the holder row is the whole peg claim at the
        # representative (round-half-up M/rep), unclamped: the
        # 3C total covers it, where 2C could not.
        row = rows15[3026]
        self.assertLess(row["user_sats"], 333_333)
        self.assertGreater(row["user_sats"], 222_222)

    def test_verifier_refuses_the_silent_failures(self):
        p0, mint = 9_000_000, 10_000
        _, plan = cohort.cohort_plan_for_terms(p0, mint, "1.5x")
        # The pre-council behaviour, as a regression: the band
        # alone, tails missing, labelled a plan.
        band_only = [r for r in plan if 2990 <= r["bucket"] <= 3349]
        failures = cohort.verify_vault_cet_plan(band_only, p0, mint,
                                                "1.5x")
        self.assertTrue(any("refund" in f for f in failures),
                        failures)
        # The right table over a 2C total: cushion rows with money
        # that was never locked.
        wrong_total = cohort.vault_cet_plan(p0, mint, 222_222, "1.5x")
        self.assertTrue(any("conserve" in f for f in
                            cohort.verify_vault_cet_plan(
                                wrong_total, p0, mint, "1.5x")))
        # A missing table-top row, and a tail paying the refund.
        self.assertTrue(cohort.verify_vault_cet_plan(
            plan[:-1], p0, mint, "1.5x"))
        refund_tail = copy.deepcopy(plan)
        refund_tail[2969]["user_sats"] = 111_111
        refund_tail[2969]["hp_sats"] = 222_222
        self.assertTrue(any("clamped" in f for f in
                            cohort.verify_vault_cet_plan(
                                refund_tail, p0, mint, "1.5x")))
        # A satoshi moved between the sides.
        moved = copy.deepcopy(plan)
        moved[10]["user_sats"] += 1
        moved[10]["hp_sats"] -= 1
        self.assertTrue(cohort.verify_vault_cet_plan(
            moved, p0, mint, "1.5x"))

    def test_unknown_class_and_dust_mint_refuse(self):
        for cls in ("1.5", "3x", None, 15):
            with self.assertRaises(cohort.CohortError):
                cohort.vault_cet_plan(9_000_000, 10_000, 333_333, cls)
        with self.assertRaises(cohort.CohortError):
            cohort.cohort_plan_for_terms(9_000_000_000, 1, "1.5x")


if __name__ == "__main__":
    unittest.main()
