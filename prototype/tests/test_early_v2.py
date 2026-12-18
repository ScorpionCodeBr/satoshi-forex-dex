# Early settlement on geometric grid v2 (cycle 3;
# docs/early-v2-edge-council.md). The decided edge: the +-30%
# trigger is a property of the observed hourly price, so the
# early outcome set is the selector's image of the trigger
# prices. Exactly one edge of four carries a representative
# inside the line (2x step 73, 700,602 ppm, 6.02 bp of P0);
# these tests pin the hole and the clamp that excluding it
# would cost, the announcement's signed grid field, one split
# a price early and at maturity, and the roll builders judging
# the same zone. Rust parity: sfd-vault/src/early_settle.rs.
# Consensus: regtest/rehearse_grid_v2.py. Test keys only.

import copy
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import early_keeper  # noqa: E402
import grid_v2  # noqa: E402
import lifecycle  # noqa: E402
import wp5  # noqa: E402
from prototype.oracle import early_settlement as es  # noqa: E402
from prototype.oracle import threshold_dlc as td  # noqa: E402

CREATED = 1_700_000_000
MATURITY = CREATED + 604_800
STARTS = CREATED + 3_600
P0 = 9_000_000
TOTALS = {"2x": 222_222, "1.5x": 333_333}
SIGNERS = [1, 2, 3, 4, 5, 6]


def make_event(cls="2x", grid_version=2):
    return es.EarlyThresholdEvent(
        event_id="vault-early-v2", vault_id_hex="22" * 32,
        currency="USD", starts_at=STARTS, maturity=MATURITY,
        leverage_class=cls, now=CREATED - 60,
        grid_version=grid_version)


class EdgeTest(unittest.TestCase):
    def test_edges_counts_and_table_parity(self):
        self.assertEqual(es._TRIGGER_EDGES, lifecycle.TRIGGER_STEP_EDGES)
        self.assertEqual(len(es.trigger_steps("2x", 2)), 170)
        self.assertEqual(len(es.trigger_steps("1.5x", 2)), 200)
        self.assertEqual(len(es.trigger_steps("2x", 1)), 184)
        self.assertEqual(len(es.trigger_steps("1.5x", 1)), 196)
        for cls, (down, up) in (("2x", (73, 207)),
                                ("1.5x", (124, 228))):
            steps = es.trigger_steps(cls, 2)
            self.assertTrue({down, up, 301, 302} <= set(steps))
            self.assertNotIn(down + 1, steps)
            self.assertNotIn(up - 1, steps)
            for step in range(303):
                self.assertEqual(
                    lifecycle.is_trigger_step(step, cls, 2),
                    step in steps and step < 301, (cls, step))
        for bad in (0, 3, True, "2", 2.0):
            with self.assertRaises(es.EarlySettlementError):
                es.trigger_steps("2x", bad)

    def test_the_one_in_band_representative_counted(self):
        # Three v2 edges sit on the trigger side of their line;
        # 2x step 73 sits 602 ppm (6.02 bp of P0) inside it.
        ppm = grid_v2.GRID_V2_PPM
        self.assertEqual(ppm["2x"][73], 700_602)
        self.assertGreater(ppm["2x"][207], 1_300_000)
        self.assertLess(ppm["1.5x"][124], 700_000)
        self.assertGreater(ppm["1.5x"][228], 1_300_000)
        # The hole excluding it leaves: trigger prices above the
        # 72/73 midpoint (698,987 ppm) up to the line, 1,013 ppm
        # wide, name no announced outcome.
        self.assertEqual((ppm["2x"][72] + ppm["2x"][73]) // 2, 698_987)
        # Holder deviation at exactly 0.7x P0, bp of face: the
        # nearest CET (73) is inside the declared 23.2 bp v2
        # tolerance; the clamp to 72 is not, and pays the holder
        # systematically at the provider's expense.
        dev = lambda step: float(  # noqa: E731
            (Fraction(700_000, ppm["2x"][step]) - 1) * 10_000)
        self.assertAlmostEqual(dev(73), -8.59, places=2)
        self.assertAlmostEqual(dev(72), 37.68, places=2)
        # Worst early-zone deviation stays the grid's own: no
        # early price settles worse than the maturity tolerance.
        for cls, tolerance in (("2x", 23.2), ("1.5x", 30.0)):
            down, up = lifecycle.TRIGGER_STEP_EDGES[(cls, 2)]
            worst = Fraction(0)
            for step in list(range(down + 1)) + list(range(up, 301)):
                table = ppm[cls]
                lo = (Fraction(table[step - 1] + table[step], 2)
                      if step else Fraction(table[0]))
                hi = (Fraction(table[step] + table[step + 1], 2)
                      if step < 300 else Fraction(table[300]))
                if step <= down:
                    hi = min(hi, Fraction(700_000))
                else:
                    lo = max(lo, Fraction(1_300_000))
                for price in (lo, hi):
                    worst = max(worst, abs(price / table[step] - 1))
            self.assertLessEqual(float(worst * 10_000), tolerance, cls)

    def test_selector_image_exact_at_the_lines(self):
        # The extreme trigger cents name the edge steps; one cent
        # inside either line names nothing.
        self.assertEqual(es.early_step_for_price(P0, 6_300_000, "2x", 2), 73)
        self.assertIsNone(es.early_step_for_price(P0, 6_300_001, "2x", 2))
        self.assertEqual(
            es.early_step_for_price(P0, 11_700_000, "2x", 2), 207)
        self.assertIsNone(es.early_step_for_price(P0, 11_699_999, "2x", 2))
        self.assertEqual(
            es.early_step_for_price(P0, 6_300_000, "1.5x", 2), 124)
        self.assertEqual(
            es.early_step_for_price(P0, 11_700_000, "1.5x", 2), 228)
        # Tails keep the shared boundary cents.
        self.assertEqual(es.early_step_for_price(P0, 4_500_000, "2x", 2), 0)
        self.assertEqual(
            es.early_step_for_price(P0, 4_499_999, "2x", 2), 301)
        self.assertEqual(
            es.early_step_for_price(P0, 3_000_000, "1.5x", 2), 0)
        self.assertEqual(
            es.early_step_for_price(P0, 2_999_999, "1.5x", 2), 301)
        self.assertEqual(
            es.early_step_for_price(P0, 18_000_001, "1.5x", 2), 302)

    def test_edges_stable_for_every_p0_past_a_dollar(self):
        # Exhaustive where cent rounding could matter, analytic
        # beyond: the smallest midpoint-to-line gap of the four
        # edges is 996 ppm (1.5x down), past one cent of rounding
        # for any P0 over about 1,004 cents, and it only grows.
        ppm = grid_v2.GRID_V2_PPM
        gaps = [Fraction(ppm["2x"][73] + ppm["2x"][74], 2) - 700_000,
                1_300_000 - Fraction(ppm["2x"][206] + ppm["2x"][207], 2),
                Fraction(ppm["1.5x"][124] + ppm["1.5x"][125], 2) - 700_000,
                1_300_000
                - Fraction(ppm["1.5x"][227] + ppm["1.5x"][228], 2)]
        self.assertEqual(min(gaps), 996)
        for cls, (down, up) in (("2x", (73, 207)),
                                ("1.5x", (124, 228))):
            for p0 in list(range(101, 2_001)) + [P0, P0 + 1, 51_300_000]:
                dmax = p0 * 7_000 // 10_000
                umin = -(-p0 * 13_000 // 10_000)
                self.assertLessEqual(
                    es.early_step_for_price(p0, dmax, cls, 2), down,
                    (cls, p0))
                step = es.early_step_for_price(p0, umin, cls, 2)
                self.assertTrue(up <= step <= 300 or step == 302,
                                (cls, p0, step))

    def test_one_split_a_price_early_and_at_maturity(self):
        # Swept trigger prices: the early outcome is the maturity
        # outcome, step for step, and every row conserves.
        for cls in ("2x", "1.5x"):
            steps = set(es.trigger_steps(cls, 2))
            prices = (list(range(2_500_000, 6_300_001, 9_973))
                      + list(range(11_700_000, 19_000_001, 9_973))
                      + [6_300_000, 11_700_000, 3_000_000, 4_500_000])
            for price in prices:
                step = es.early_step_for_price(P0, price, cls, 2)
                self.assertIn(step, steps, (cls, price))
                self.assertEqual(step, lifecycle.outcome_for_price(
                    P0, 10_000, TOTALS[cls], price, cls, 2)["step"],
                    (cls, price))
            for step in steps:
                row = lifecycle.cet_payout(P0, 10_000, TOTALS[cls],
                                           step, cls, 2)
                self.assertEqual(row["user_sats"] + row["hp_sats"],
                                 TOTALS[cls], (cls, step))

    def test_roll_builders_judge_the_same_zone(self):
        self.assertTrue(lifecycle.is_trigger_step(73, "2x", 2))
        self.assertFalse(lifecycle.is_trigger_step(74, "2x", 2))
        self.assertFalse(lifecycle.is_trigger_step(73, "2x", 1))
        self.assertFalse(lifecycle.is_trigger_step(301, "2x", 2))
        for step, trigger in ((73, True), (74, False), (207, True)):
            record = {"p0_cents": P0, "mint_cents": 10_000,
                      "collateral_sats_per_side": 111_111,
                      "grid_version": 2, "maturity": MATURITY,
                      "cet_fee_sats": 200,
                      "payout": lifecycle.cet_payout(
                          P0, 10_000, 222_222, step, "2x", 2)}
            plan = wp5._roll_plan_record(record, 200)
            self.assertEqual(plan["trigger"], trigger, step)
            self.assertEqual(plan["due_at"],
                             None if trigger else MATURITY, step)


class AnnouncementTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.event = make_event()
        cls.signed = cls.event.sign_announcement(SIGNERS)

    def test_v2_announcement_signed_grid_field(self):
        ann = self.event.announcement
        self.assertEqual(ann["grid"], td.GRIDS_V2["2x"])
        self.assertEqual(es.announcement_grid_version(ann), 2)
        self.assertEqual(es.verify_early_announcement(ann), [])
        self.assertEqual(es.verify_signed_early_announcement(
            self.signed), [])
        # The legacy event carries no field and verifies as signed
        # before v2 existed.
        legacy = make_event(grid_version=1)
        self.assertNotIn("grid", legacy.announcement)
        self.assertEqual(es.announcement_grid_version(
            legacy.announcement), 1)
        self.assertEqual(es.verify_early_announcement(
            legacy.announcement), [])

    def test_hybrid_grids_refuse(self):
        ann = self.event.announcement
        for mutate in (
                lambda a: a.update(grid=td.GRIDS["2x"]),
                lambda a: a.update(grid=td.GRIDS_V2["1.5x"]),
                lambda a: a["grid"].update(grid_table_sha256="0" * 64),
                lambda a: a["grid"].update(grid_version=True),
                lambda a: a["grid"].update(grid_version=2.0),
                lambda a: a["grid"].update(step_bps=50),
                lambda a: a.update(grid="v2"),
                lambda a: a.update(extra=1)):
            bad = copy.deepcopy(ann)
            mutate(bad)
            self.assertTrue(es.verify_early_announcement(bad), bad)

    def test_first_passage_at_exactly_the_line(self):
        ann = self.event.announcement
        hit = es.first_passage(ann, P0, [
            (STARTS, P0), (STARTS + 3_600, 6_300_001),
            (STARTS + 7_200, 6_300_000), (STARTS + 10_800, 4_000_000)])
        self.assertEqual(hit, {"observed_at": STARTS + 7_200,
                               "price_cents": 6_300_000, "step": 73})

    def test_message_and_attestation_edge_only(self):
        ann = self.event.announcement
        row = lifecycle.cet_payout(P0, 10_000, 222_222, 73, "2x", 2)
        self.assertEqual((row["price_cents"], row["price_bps"],
                          row["user_sats"], row["hp_sats"]),
                         (6_305_418, 7_006, 158_594, 63_628))
        with self.assertRaises(es.EarlySettlementError):
            es.early_message(ann, 74, 1, 1)
        with self.assertRaises(es.EarlySettlementError):
            es.early_message(ann, 206, 1, 1)
        event = make_event()
        shares = {i: event.attestation_share(
            i, step=73, user_sats=row["user_sats"],
            hp_sats=row["hp_sats"], signer_ids=SIGNERS) for i in SIGNERS}
        reveal = event.aggregate(shares, step=73,
                                 user_sats=row["user_sats"],
                                 hp_sats=row["hp_sats"])
        self.assertTrue(es.verify_early_attestation(
            event.announcement, reveal, step=73,
            user_sats=row["user_sats"], hp_sats=row["hp_sats"]))
        neighbour = lifecycle.cet_payout(P0, 10_000, 222_222, 72,
                                         "2x", 2)
        self.assertFalse(es.verify_early_attestation(
            event.announcement, reveal, step=72,
            user_sats=neighbour["user_sats"],
            hp_sats=neighbour["hp_sats"]))

    def test_keeper_registers_v2_rows_only(self):
        class Actions:
            def broadcast_early_cet(self, registration, completion):
                raise AssertionError("no broadcast in this test")

        rows = [lifecycle.cet_payout(P0, 10_000, 222_222, step,
                                     "2x", 2)
                for step in es.trigger_steps("2x", 2)]
        keeper = early_keeper.EarlyKeeper(Actions())
        keeper.register_threshold(
            "v2-vault", signed_announcement=self.signed, rows=rows,
            fee_sats=200, total_sats=222_222)
        v1_rows = [lifecycle.cet_payout(P0, 10_000, 222_222, step,
                                        "2x", 1)
                   for step in es.trigger_steps("2x", 1)]
        with self.assertRaises(early_keeper.EarlyKeeperError):
            early_keeper.EarlyKeeper(Actions()).register_threshold(
                "v2-vault", signed_announcement=self.signed,
                rows=v1_rows, fee_sats=200, total_sats=222_222)

    def test_cohort_buckets_carry_no_per_vault_grid(self):
        # Confirmed, not assumed: the checkpoint announcement has
        # no vault and no grid field, and the plan is built from
        # the pinned absolute bucket table -- there is no per-vault
        # grid version for a cohort vault to carry.
        self.assertNotIn("grid", es.CHECKPOINT_ANNOUNCEMENT_FIELDS)
        self.assertNotIn("vault_id", es.CHECKPOINT_ANNOUNCEMENT_FIELDS)
        self.assertNotIn("grid_version",
                         es.cohort_early_plan.__code__.co_varnames)


if __name__ == "__main__":
    unittest.main()
