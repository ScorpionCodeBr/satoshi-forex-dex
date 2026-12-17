# A15 wiring: threshold tiers attesting a vault-agnostic cohort
# bucket. Load-bearing: five normal shares (six stress) aggregate
# to a secret that settles unrelated vaults the operators never
# saw, below threshold nothing aggregates or burns, and no shape
# here can carry a vault id. One cohort set per class: four DKGs
# in pure Python are the slow part.

import copy
import unittest

from prototype.oracle import cohort_attestation as cohort
from prototype.oracle import threshold_cohort as tc

NOW = 1_799_000_000
MATURITY = tc.agenda("USD", NOW)[3]["maturity"]
PRICE = 9_450_000
BUCKET = cohort.bucket_for_price(PRICE)


class ScheduleTest(unittest.TestCase):
    def test_daily_agenda_serves_weekly_vault_any_day(self):
        for now in (NOW, NOW + 3_600, NOW + 86_399):
            agenda = tc.agenda("BRL", now)
            self.assertEqual(len(agenda), 14)
            self.assertTrue(all(a["maturity"] % 86_400 == 0
                                for a in agenda))
            self.assertGreaterEqual(agenda[0]["maturity"] - now,
                                    8 * 86_400)
            # A 7-day vault funded at `now` finds a maturity
            # 7-8 days out on the agenda or the one announced
            # before it: daily spacing is the point.
            self.assertEqual(agenda[1]["maturity"]
                             - agenda[0]["maturity"], 86_400)

    def test_off_schedule_refused_before_dkg(self):
        for maturity, now in ((MATURITY + 1, NOW),
                              (MATURITY, MATURITY - 86_400)):
            with self.assertRaises(tc.ThresholdCohortError):
                tc.CohortTierEvent("normal", currency="USD",
                                   maturity=maturity, now=now)


class ThresholdCohortTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = tc.make_cohort_set(currency="USD",
                                        maturity=MATURITY, now=NOW)
        cls.anns = {t: e.announcement for t, e in cls.events.items()}

    def test_01_set_valid_signed_and_vault_free(self):
        self.assertEqual(tc.verify_cohort_set(self.anns), [])
        self.assertEqual(tc.cohort_set_id(self.anns),
                         tc.cohort_set_id(copy.deepcopy(self.anns)))
        for tier, ids in (("normal", [1, 2, 3, 4, 5]),
                          ("stress", [1, 2, 3, 4, 5, 6])):
            signed = tc.sign_announcement(self.events[tier], ids)
            self.assertEqual(tc.verify_signed_announcement(signed), [])
            self.assertNotIn("vault", str(signed).lower())
            riding = copy.deepcopy(signed)
            riding["announcement"]["vault_id"] = "00" * 32
            self.assertTrue(tc.verify_signed_announcement(riding))
        renamed = copy.deepcopy(self.anns["normal"])
        renamed["event_id"] = "sfd-cohort-USD-special"
        self.assertTrue(any("one cohort, one name" in f
                            for f in tc.verify_announcement(renamed)))

    def test_02_below_threshold_refuses_before_burn(self):
        ev = self.events["stress"]
        with self.assertRaises(tc.ThresholdCohortError):
            ev.participants[1].cohort_share(
                ev.announcement, bucket=BUCKET,
                signer_ids=[1, 2, 3, 4, 5])
        self.assertFalse(ev.participants[1].burned)
        with self.assertRaises(tc.ThresholdCohortError):
            tc.aggregate_attestation(ev.announcement,
                                     {i: i for i in range(1, 6)},
                                     bucket=BUCKET)

    def test_03_per_vault_path_refuses_cohort_announcement(self):
        ev = self.events["normal"]
        with self.assertRaises(tc.ThresholdCohortError):
            ev.participants[7].attestation_share(
                ev.announcement, step=0, user_sats=1, hp_sats=1,
                signer_ids=[1, 2, 3, 4, 7])
        self.assertFalse(ev.participants[7].burned)

    def test_05_one_threshold_reveal_settles_unrelated_vaults(self):
        secrets = {}
        for tier, ids in (("normal", [1, 2, 3, 4, 5]),
                          ("stress", [2, 3, 4, 5, 6, 7])):
            ev = self.events[tier]
            shares = {i: ev.participants[i].cohort_share(
                ev.announcement, bucket=BUCKET, signer_ids=ids)
                for i in ids}
            secrets[tier] = tc.aggregate_attestation(
                ev.announcement, shares, bucket=BUCKET,
                verification_shares=ev.verification_shares())
            self.assertTrue(tc.verify_attestation(
                ev.announcement, secrets[tier], bucket=BUCKET))
            for other in (BUCKET - 1, BUCKET + 1):
                self.assertFalse(tc.verify_attestation(
                    ev.announcement, secrets[tier], bucket=other))
            # Second share under one cohort nonce refuses.
            with self.assertRaises(tc.ThresholdCohortError):
                ev.participants[ids[0]].cohort_share(
                    ev.announcement, bucket=BUCKET + 1, signer_ids=ids)
        # Cross-tier secret completes nothing.
        self.assertFalse(tc.verify_attestation(
            self.anns["stress"], secrets["normal"], bucket=BUCKET))
        # Vaults the operators never saw: each plan holds the
        # attested bucket, splits conserve, and the tier point
        # each would encrypt under is the one the secret opens.
        for p0, mint, total in ((9_000_000, 10_000, 222_222),
                                (7_777_777, 50_000, 1_286_000),
                                (12_000_000, 1_000_000, 16_666_666)):
            plan = cohort.vault_cet_plan(p0, mint, total)
            row = [r for r in plan if r["bucket"] == BUCKET]
            self.assertEqual(len(row), 1, (p0, len(plan)))
            self.assertEqual(row[0]["user_sats"] + row[0]["hp_sats"],
                             total)
            self.assertEqual(row[0]["price_cents"],
                             cohort.bucket_representative_cents(BUCKET))
        # A vault whose band excludes the bucket settles it at
        # the clamp since the cohort-tail council, never the
        # refund: this entry is far below, so the cap split.
        far = cohort.vault_cet_plan(2_000_000, 10_000, 1_000_000)
        self.assertEqual(
            (far[BUCKET]["user_sats"], far[BUCKET]["hp_sats"]),
            cohort.settle_sats(1_000_000, 10_000, 4_000_000))

    def test_04_bad_share_identifiable_abort(self):
        # Fresh normal event would cost two DKGs; reuse shape:
        # a tampered share set against the stress announcement
        # fails per-share verification before aggregation.
        ev = self.events["stress"]
        ids = [1, 2, 3, 4, 5, 6]
        shares = {i: 12345 + i for i in ids}
        with self.assertRaises(tc.ThresholdCohortError) as ctx:
            tc.aggregate_attestation(
                ev.announcement, shares, bucket=BUCKET,
                verification_shares=ev.verification_shares())
        self.assertIn("identifiable abort", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
