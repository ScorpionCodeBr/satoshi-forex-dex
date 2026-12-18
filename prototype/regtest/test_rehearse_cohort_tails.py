# Offline locks for rehearse_cohort_tails.py (C8 remainder 1a).
#
# The rehearsal itself needs bitcoind, cargo and minutes of
# release pre-signing, so -- like every rehearsal in this
# directory -- it is not part of the normal suites and their
# declared counts. What can rot silently between runs is the
# arithmetic it pins: if the grid, the clamp or the dust rule
# moves, the rehearsal should fail here in seconds, not be
# discovered stale in front of a regtest node. These tests need
# no node and no Rust build; they judge the rehearsal's
# independent derivation and pinned legs against the production
# Python plan (prototype/oracle/cohort_attestation.py), which the
# rehearsal deliberately does not import for its own numbers.
#
# Run: python3 -m unittest prototype.regtest.test_rehearse_cohort_tails
# (from the repository root), or this file directly.
# Signet/test only. No mainnet keys, no real funds.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from prototype.oracle import cohort_attestation as cohort  # noqa: E402
from prototype.regtest import rehearse_cohort_tails as rehearsal  # noqa: E402


class CohortTailRehearsalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.independent = {c: rehearsal.independent_plan(c)
                           for c in rehearsal.CLASSES}
        cls.production = {}
        for cls_name in rehearsal.CLASSES:
            terms, plan = cohort.cohort_plan_for_terms(
                rehearsal.P0_CENTS, rehearsal.MINT_CENTS, cls_name)
            cls.production[cls_name] = (
                terms, {r["bucket"]: r for r in plan})

    def test_independent_plan_is_the_production_plan(self):
        # All 5,501 rows, both classes: the rehearsal may not
        # spend against a table of its own invention.
        for cls_name in rehearsal.CLASSES:
            _, total, rows = self.independent[cls_name]
            terms, production = self.production[cls_name]
            self.assertEqual(total, terms["total_sats"])
            self.assertEqual(len(rows), cohort.MAX_BUCKET + 1)
            for bucket, row in rows.items():
                p = production[bucket]
                self.assertEqual(
                    row, (p["price_cents"], p["user_sats"],
                          p["hp_sats"]), (cls_name, bucket))

    def test_pinned_legs_are_exact_rows_and_shapes(self):
        for leg in rehearsal.LEGS:
            _, total, rows = self.independent[leg["class"]]
            self.assertEqual(rows[leg["bucket"]], leg["row"],
                             leg["name"])
            self.assertEqual(
                rehearsal.expected_shape(total, leg["row"][1],
                                         leg["row"][2]),
                (leg["outputs"], leg["effective_fee"]), leg["name"])
            self.assertEqual(sum(leg["outputs"])
                             + leg["effective_fee"], total)
            self.assertTrue(all(o >= rehearsal.DUST
                                for o in leg["outputs"]))

    def test_legs_cover_both_tails_both_boundaries_both_tiers(self):
        legs = {leg["name"]: leg for leg in rehearsal.LEGS}
        _, total2, rows2 = self.independent["2x"]
        lower = legs["lower tail"]
        upper = legs["upper tail"]
        # Deep in the tails, not one bucket past the edge dressed
        # up as a tail: -60% and about 4x P0, twice the cap.
        self.assertLess(lower["row"][0] * 5, rehearsal.P0_CENTS * 2)
        self.assertEqual(lower["row"][1:], (total2, 0))
        self.assertGreater(upper["row"][0],
                           2 * 2 * rehearsal.P0_CENTS - 1_000_000)
        self.assertEqual(upper["row"][1:], rows2[5_500][1:])
        # Boundaries are the first band bucket of each class: the
        # bucket below each still clamps to the whole vault.
        for name, cls_name in (("floor boundary", "2x"),
                               ("1.5x floor boundary (dust)",
                                "1.5x")):
            leg = legs[name]
            _, total, rows = self.independent[cls_name]
            self.assertEqual(rows[leg["bucket"] - 1][1:], (total, 0))
            self.assertGreater(leg["row"][2], 0)
        self.assertEqual({leg["tier"] for leg in rehearsal.LEGS},
                         {"normal", "stress"})
        self.assertEqual({leg["class"] for leg in rehearsal.LEGS},
                         {"2x", "1.5x"})
        for leg in rehearsal.LEGS:
            self.assertEqual(len(leg["signers"]),
                             5 if leg["tier"] == "normal" else 6)

    def test_dust_leg_is_the_one_effective_fee_above_agreed(self):
        dust = [leg for leg in rehearsal.LEGS
                if leg["effective_fee"] != rehearsal.FEE]
        self.assertEqual(len(dust), 1)
        leg = dust[0]
        # Provider row 374 < 200 + 330, so no provider output and
        # the whole dust share is the fee; the user row is exact.
        self.assertEqual((leg["row"][2], leg["effective_fee"]),
                         (374, 374))
        self.assertEqual(leg["outputs"], (leg["row"][1],))

    def test_fee_shape_conserves_and_never_pays_dust(self):
        # Every bucket of both classes at the rehearsal's agreed
        # fee: outputs plus effective fee is the funding, no
        # output is dust, and the effective fee is the agreed fee
        # except where a dust provider share rides into it.
        for cls_name in rehearsal.CLASSES:
            _, total, rows = self.independent[cls_name]
            for bucket, (_, user, hp) in rows.items():
                outputs, fee = rehearsal.expected_shape(
                    total, user, hp)
                self.assertEqual(sum(outputs) + fee, total,
                                 (cls_name, bucket))
                self.assertTrue(all(o >= rehearsal.DUST
                                    for o in outputs))
                if hp >= rehearsal.FEE + rehearsal.DUST:
                    self.assertEqual((outputs, fee),
                                     ((user, hp - rehearsal.FEE),
                                      rehearsal.FEE))
                else:
                    self.assertEqual(len(outputs), 1)
                    self.assertEqual(fee, max(rehearsal.FEE, hp))

    def test_control_neighbour_same_row_different_message(self):
        # The negative control is only sharp while both buckets
        # pay identical outputs and name different outcome
        # messages: consensus then refuses the witness, not a
        # difference in what the transaction pays.
        leg = rehearsal.LEGS[0]
        _, total, rows = self.independent[leg["class"]]
        self.assertEqual(rows[leg["control_bucket"]][1:],
                         leg["row"][1:])
        maturity = rehearsal.FIRST_MATURITY
        event = f"sfd-cohort-USD-{maturity}"
        self.assertNotEqual(
            cohort.bucket_message(event, "USD", maturity,
                                  leg["bucket"]),
            cohort.bucket_message(event, "USD", maturity,
                                  leg["control_bucket"]))
        self.assertEqual(len(leg["control_signers"]), 6)


if __name__ == "__main__":
    unittest.main()
