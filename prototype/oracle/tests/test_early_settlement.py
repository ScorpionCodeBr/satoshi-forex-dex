# C8 remainder 2: unilateral early settlement, oracle layer.
# Load-bearing: the per-vault event names no in-band outcome and
# six stress shares reveal exactly one trigger step, once; a
# cohort checkpoint reveal completes exactly one plan row for a
# trigger bucket, the clamped tail for a tail bucket, and nothing
# at all in the band. Transaction-layer proof is in
# sfd-vault/src/early_settle.rs; consensus proof in
# regtest/rehearse_early_settlement.py.

import copy
import unittest

from prototype.oracle import cohort_attestation as cohort
from prototype.oracle import early_settlement as es

CREATED = 1_700_000_000
MATURITY = CREATED + 604_800
STARTS = CREATED + 3_600
P0 = 9_000_000
MINT = 10_000
SIGNERS = [1, 2, 3, 4, 5, 6]
CHECKPOINT = 1_700_006_400          # six-hourly UTC


def make_event(cls="2x"):
    return es.EarlyThresholdEvent(
        event_id="vault-early", vault_id_hex="11" * 32, currency="USD",
        starts_at=STARTS, maturity=MATURITY, leverage_class=cls,
        now=CREATED - 60)


class OutcomeSetTest(unittest.TestCase):
    def test_trigger_sets_exact_never_in_band(self):
        self.assertEqual(len(es.trigger_steps("2x")), 184)
        self.assertEqual(len(es.trigger_steps("1.5x")), 196)
        for cls, edges in (("2x", (40, 160)), ("1.5x", (66, 174))):
            steps = es.trigger_steps(cls)
            self.assertIn(edges[0], steps)
            self.assertIn(edges[1], steps)
            self.assertNotIn(edges[0] + 1, steps)
            self.assertNotIn(edges[1] - 1, steps)
            self.assertTrue({301, 302} <= set(steps))

    def test_price_map_trigger_tails_and_band(self):
        self.assertIsNone(es.early_step_for_price(P0, P0))
        self.assertIsNone(es.early_step_for_price(P0, int(P0 * 0.7001)))
        self.assertIsNone(es.early_step_for_price(P0, int(P0 * 1.2999)))
        self.assertEqual(es.early_step_for_price(P0, int(P0 * 0.7)), 40)
        self.assertEqual(es.early_step_for_price(P0, int(P0 * 1.3)), 160)
        self.assertEqual(es.early_step_for_price(P0, int(P0 * 0.6)), 20)
        self.assertEqual(es.early_step_for_price(P0, int(P0 * 0.5)), 0)
        self.assertEqual(es.early_step_for_price(P0, int(P0 * 0.5) - 1), 301)
        self.assertEqual(es.early_step_for_price(P0, P0 * 2), 300)
        self.assertEqual(es.early_step_for_price(P0, P0 * 2 + 1), 302)
        # 1.5x floor is P0/3: -51% is still a grid step, not a tail.
        self.assertEqual(
            es.early_step_for_price(P0, int(P0 * 0.49), "1.5x"), 28)
        self.assertEqual(es.early_step_for_price(P0, P0 // 4, "1.5x"), 301)

    def test_every_trigger_price_names_an_announced_outcome(self):
        # Sweep the whole life of both classes: a price past the
        # trigger always names a signed outcome, a price inside
        # names none. The cliff the tails closed at maturity must
        # not reappear early at a rounding edge.
        for cls in ("2x", "1.5x"):
            steps = set(es.trigger_steps(cls))
            for bps in range(500, 30_001, 7):
                price = P0 * bps // 10_000
                step = es.early_step_for_price(P0, price, cls)
                if 7_000 < bps < 13_000:
                    self.assertIsNone(step, (cls, bps))
                else:
                    self.assertIn(step, steps, (cls, bps))

    def test_checkpoints_are_standing_calendar(self):
        times = es.checkpoints_for_vault(CREATED, MATURITY)
        self.assertTrue(all(t % 21_600 == 0 for t in times))
        self.assertTrue(all(CREATED + 3_600 < t < MATURITY for t in times))
        self.assertEqual(len(times), 28)
        self.assertEqual(CHECKPOINT % 21_600, 0)


class ThresholdEventTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.event = make_event()
        cls.ann = cls.event.announcement

    def test_signed_announcement_and_tamper(self):
        signed = self.event.sign_announcement(SIGNERS)
        self.assertEqual(es.verify_signed_early_announcement(signed), [])
        for mutate in (
                lambda a: a.update(trigger_bps=2_000),
                lambda a: a.update(starts_at=STARTS - 3_600),
                lambda a: a.update(threshold=5, tier="normal"),
                lambda a: a.update(maturity=STARTS)):
            bad = copy.deepcopy(signed)
            mutate(bad["announcement"])
            self.assertTrue(es.verify_signed_early_announcement(bad))

    def test_first_passage_is_first_and_bounded(self):
        obs = [(STARTS - 3_600, int(P0 * 0.5)),      # before start
               (STARTS, P0),
               (STARTS + 3_600, int(P0 * 0.75)),
               (STARTS + 7_200, int(P0 * 0.68)),     # first trigger
               (STARTS + 10_800, int(P0 * 0.45))]    # worse, later
        hit = es.first_passage(self.ann, P0, obs)
        self.assertEqual(hit["observed_at"], STARTS + 7_200)
        self.assertEqual(hit["step"],
                         es.early_step_for_price(P0, int(P0 * 0.68)))
        self.assertIsNone(es.first_passage(
            self.ann, P0, [(MATURITY, int(P0 * 0.4))]))
        with self.assertRaises(es.EarlySettlementError):
            es.first_passage(self.ann, P0,
                             [(STARTS + 1, P0), (STARTS, P0)])

    def test_in_band_outcome_does_not_exist(self):
        with self.assertRaises(es.EarlySettlementError):
            es.early_adaptor_point(self.ann, step=100, user_sats=111_111,
                                   hp_sats=111_111)

    def test_six_shares_one_reveal_once(self):
        event = make_event()
        ann = event.announcement
        step, user, hp = 20, 185_185, 37_037
        # Five operators: refused before any burn.
        with self.assertRaises(es.EarlySettlementError):
            event.attestation_share(1, step=step, user_sats=user,
                                    hp_sats=hp, signer_ids=SIGNERS[:5])
        shares = {i: event.attestation_share(
            i, step=step, user_sats=user, hp_sats=hp, signer_ids=SIGNERS)
            for i in SIGNERS}
        # A forged share is an identifiable abort, not an aggregate.
        forged = {**shares, 2: (shares[2] + 1) % es._N}
        with self.assertRaises(es.EarlySettlementError):
            event.aggregate(forged, step=step, user_sats=user, hp_sats=hp)
        secret = event.aggregate(shares, step=step, user_sats=user,
                                 hp_sats=hp)
        self.assertTrue(es.verify_early_attestation(
            ann, secret, step=step, user_sats=user, hp_sats=hp))
        # The reveal completes no other step and no other split.
        self.assertFalse(es.verify_early_attestation(
            ann, secret, step=19, user_sats=user, hp_sats=hp))
        self.assertFalse(es.verify_early_attestation(
            ann, secret, step=step, user_sats=user + 1, hp_sats=hp - 1))
        # One-shot: a second share under this nonce refuses, so the
        # operators cannot attest a second, better-timed step.
        with self.assertRaises(es.EarlySettlementError):
            event.attestation_share(1, step=301, user_sats=222_222,
                                    hp_sats=0, signer_ids=SIGNERS)


class CohortCheckpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.event = es.CohortCheckpointEvent(
            currency="USD", checkpoint=CHECKPOINT, now=CREATED)
        cls.ann = cls.event.announcement

    def test_signed_and_vault_agnostic(self):
        signed = self.event.sign_announcement(SIGNERS)
        self.assertEqual(
            es.verify_signed_checkpoint_announcement(signed), [])
        bad = copy.deepcopy(signed)
        bad["announcement"]["vault_id"] = "11" * 32
        self.assertTrue(es.verify_signed_checkpoint_announcement(bad))
        off = copy.deepcopy(self.ann)
        off["checkpoint"] += 1
        self.assertTrue(es.verify_checkpoint_announcement(off))

    def test_plan_coverage_conservation_counts(self):
        for cls, count, total in (("2x", 171, 222_222),
                                  ("1.5x", 264, 333_333)):
            plan = es.cohort_early_plan(self.ann, P0, MINT, cls)
            self.assertEqual(len(plan), count, cls)
            self.assertEqual(len({r["adaptor_point"] for r in plan}),
                             count, "one reveal must complete one CET")
            for row in plan:
                self.assertEqual(row["user_sats"] + row["hp_sats"], total)
                self.assertEqual(row["locktime"], CHECKPOINT)
            # Every attestable bucket: exactly one row past the
            # trigger, none inside it. Intervals, not sampling.
            covered = {}
            for row in plan:
                for k in range(row["bucket_lo"],
                               min(row["bucket_hi"],
                                   cohort.MAX_BUCKET) + 1):
                    self.assertNotIn(k, covered, (cls, k))
                    covered[k] = row
            lo, hi = es._band_buckets(P0, cls)
            for k in range(lo, hi + 1):
                rep = cohort.bucket_representative_cents(k)
                trigger = (rep * 10_000 <= P0 * 7_000
                           or rep * 10_000 >= P0 * 13_000)
                self.assertEqual(k in covered, trigger, (cls, k))
                if trigger:
                    self.assertEqual(
                        (covered[k]["user_sats"], covered[k]["hp_sats"]),
                        cohort.clamped_settle_sats(total, MINT, rep, P0))
            self.assertTrue(all(k in covered for k in range(lo)))
            self.assertTrue(all(k in covered
                                for k in range(hi + 1,
                                               cohort.MAX_BUCKET + 1)))
            self.assertEqual(covered[0]["user_sats"], total)
            self.assertEqual(
                (covered[cohort.MAX_BUCKET]["user_sats"],
                 covered[cohort.MAX_BUCKET]["hp_sats"]),
                cohort.settle_sats(total, MINT, 2 * P0))

    def test_trigger_reveal_completes_exactly_one_row(self):
        plan = es.cohort_early_plan(self.ann, P0, MINT, "2x")
        bucket = cohort.attested_bucket_for_price(int(P0 * 0.6))
        reveal = self.event.attest_bucket(bucket, SIGNERS)
        self.assertEqual(es.verify_checkpoint_reveal(self.ann, reveal), [])
        done = [(r, es.completion_secret(r, reveal)) for r in plan]
        done = [(r, s) for r, s in done if s is not None]
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0][0]["bucket_lo"], bucket)
        # Tampered digit and a second attestation both refuse.
        bad = copy.deepcopy(reveal)
        bad["digit_secrets"][0] = bad["digit_secrets"][1]
        self.assertTrue(es.verify_checkpoint_reveal(self.ann, bad))
        with self.assertRaises(es.EarlySettlementError):
            self.event.attest_bucket(bucket + 1, SIGNERS)

    def test_tail_prefix_and_in_band_nothing(self):
        event = es.CohortCheckpointEvent(
            currency="USD", checkpoint=CHECKPOINT + 21_600, now=CREATED)
        plan = es.cohort_early_plan(event.announcement, P0, MINT, "2x")
        # In-band bucket: no row matches, whatever the secrets are.
        in_band = {"bucket": cohort.attested_bucket_for_price(P0),
                   "digit_secrets": ["01" * 32] * 7}
        self.assertTrue(all(es.completion_secret(r, in_band) is None
                            for r in plan))
        # A crash through the floor completes the clamped prefix.
        bucket = cohort.attested_bucket_for_price(int(P0 * 0.35))
        reveal = event.attest_bucket(bucket, SIGNERS)
        done = [(r, es.completion_secret(r, reveal)) for r in plan]
        done = [(r, s) for r, s in done if s is not None]
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0][0]["kind"], "below_floor")
        self.assertEqual(done[0][0]["user_sats"], 222_222)
        self.assertEqual(done[0][0]["hp_sats"], 0)


if __name__ == "__main__":
    unittest.main()
