# A15: vault-agnostic cohort attestation (audit C6/M4). The load-
# bearing test is test_one_reveal_settles_many_unrelated_vaults:
# the oracle announces and attests without ever seeing a vault,
# and vaults with different entry prices and notionals all settle
# on the one revealed secret -- the leak and the selective-
# censorship power are gone at the message layer.

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cohort_attestation as cohort  # noqa: E402
import dlc  # noqa: E402


def secret(i):
    return i.to_bytes(32, "big")


def announcement(**overrides):
    kwargs = dict(event_id="usd-2027-01-01", currency="USD",
                  maturity=1_800_000_000, now=1_799_000_000)
    kwargs.update(overrides)
    return cohort.make_announcement(secret(3), secret(4), **kwargs)


class BucketGridTest(unittest.TestCase):
    def test_boundary_prices_decided_exactly(self):
        # Buckets below a few hundred cents are narrower than one
        # cent, so integer prices skip some entirely -- harmless
        # (no vault entry price lives there) and not tested as if
        # every bucket held a price.
        for k in (1000, 3072, 3349, 3692):
            lo = cohort.bucket_boundary(k)
            first = -(-lo.numerator // lo.denominator)  # ceil
            self.assertEqual(cohort.bucket_for_price(max(1, first)), k)
            if first > 1:
                self.assertEqual(cohort.bucket_for_price(first - 1),
                                 k - 1)

    def test_representative_within_quarter_percent_everywhere(self):
        for price in (1, 999, 4_500_000, 9_000_000, 12_345_678,
                      50_000_000, 999_999_999):
            rep = cohort.bucket_representative_cents(
                cohort.bucket_for_price(price))
            self.assertLessEqual(abs(rep - price) / price, 0.0026)

    def test_rejects_non_integer_and_non_positive(self):
        for bad in (0, -1, 9_000_000.0, True, "9000000"):
            with self.assertRaises(cohort.CohortError):
                cohort.bucket_for_price(bad)


class VaultPlanTest(unittest.TestCase):
    def test_plan_range_conservation_and_count(self):
        # The whole pinned table since the cohort-tail council
        # (docs/cohort-tail-council.md): one count for every
        # entry, the band at its representatives, tails clamped.
        for p0 in (9_000_000, 50_000_000, 12_345_678, 7_777_777):
            plan = cohort.vault_cet_plan(p0, 10_000, 222_222)
            self.assertEqual(len(plan), cohort.MAX_BUCKET + 1)
            self.assertEqual([row["bucket"] for row in plan],
                             list(range(cohort.MAX_BUCKET + 1)))
            for row in plan:
                self.assertEqual(row["user_sats"] + row["hp_sats"],
                                 222_222)

    def test_tails_settle_at_the_clamp_not_the_refund(self):
        plan = cohort.vault_cet_plan(9_000_000, 10_000, 222_222)
        rows = {row["bucket"]: row for row in plan}
        self.assertEqual(
            rows[cohort.bucket_for_price(4_000_000)]["user_sats"],
            222_222)
        self.assertEqual(
            rows[cohort.bucket_for_price(19_000_000)]["user_sats"],
            55_556)

class AnnouncementTest(unittest.TestCase):
    def test_valid_and_carries_no_vault(self):
        ann = announcement()
        self.assertEqual(cohort.verify_announcement(ann), [])
        self.assertNotIn("vault_id", ann)

    def test_vault_id_riding_along_refuses(self):
        ann = announcement()
        ann["vault_id"] = "00" * 32
        self.assertTrue(cohort.verify_announcement(ann))

    def test_tampering_refuses(self):
        for field, value in (("currency", "EUR"),
                             ("maturity", 1_800_000_001),
                             ("event_id", "other"),
                             ("grid", {"bucket_bps": 25,
                                       "base_cents": 1,
                                       "midpoint_bps": 25})):
            ann = announcement()
            ann[field] = value
            self.assertTrue(cohort.verify_announcement(ann), field)

    def test_maturity_must_follow_announcement(self):
        with self.assertRaises(cohort.CohortError):
            announcement(maturity=1_799_000_000)

    def test_message_domain_separated_from_per_vault(self):
        msg = cohort.bucket_message("usd-2027-01-01", "USD",
                                    1_800_000_000, 3210)
        per_vault = dlc.cet_message(b"\x00" * 32, 120, 11_000,
                                    101_010, 121_212)
        self.assertEqual(len(msg), 32)
        self.assertNotEqual(msg, per_vault)
        self.assertNotEqual(msg, cohort.bucket_message(
            "usd-2027-01-01", "EUR", 1_800_000_000, 3210))
        self.assertNotEqual(msg, cohort.bucket_message(
            "usd-2027-01-01", "USD", 1_800_000_000, 3211))


class AttestationTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.registry = str(Path(self.dir.name) / "used.json")
        self.ann = announcement()

    def tearDown(self):
        self.dir.cleanup()

    def test_one_reveal_settles_many_unrelated_vaults(self):
        # Vaults the oracle never saw: different entry prices,
        # notionals and totals, all maturing in this cohort.
        vaults = [(9_000_000, 10_000, 222_222),
                  (8_500_000, 50_000, 1_176_470),
                  (10_000_000, 1_000, 20_000),
                  (12_345_678, 25_000, 405_000)]
        plans = [cohort.vault_cet_plan(*v) for v in vaults]
        att = cohort.attest(self.ann, secret(3), secret(4),
                            price_cents=9_900_000,
                            registry_path=self.registry)
        settled = 0
        for plan in plans:
            rows = [r for r in plan if r["bucket"] == att["bucket"]]
            self.assertEqual(len(rows), 1)
            # The one secret completes exactly this bucket's point.
            self.assertTrue(cohort.verify_attestation(
                self.ann, rows[0]["bucket"], att["secret"]))
            settled += 1
        self.assertEqual(settled, len(vaults))
        self.assertFalse(cohort.verify_attestation(
            self.ann, att["bucket"] + 1, att["secret"]))
        self.assertFalse(cohort.verify_attestation(
            self.ann, att["bucket"] - 1, att["secret"]))

    def test_second_different_reveal_refuses_same_bucket_reissues(self):
        first = cohort.attest(self.ann, secret(3), secret(4),
                              price_cents=9_900_000,
                              registry_path=self.registry)
        again = cohort.attest(self.ann, secret(3), secret(4),
                              price_cents=9_910_000,
                              registry_path=self.registry)
        if cohort.bucket_for_price(9_910_000) == first["bucket"]:
            self.assertEqual(again["secret"], first["secret"])
        with self.assertRaises(dlc.NonceReuseError):
            cohort.attest(self.ann, secret(3), secret(4),
                          price_cents=12_000_000,
                          registry_path=self.registry)

    def test_wrong_keys_refuse_before_the_burn(self):
        with self.assertRaises(cohort.CohortError):
            cohort.attest(self.ann, secret(9), secret(4),
                          price_cents=9_900_000,
                          registry_path=self.registry)
        self.assertFalse(Path(self.registry).exists())

    def test_adaptor_points_distinct_per_bucket(self):
        points = {cohort.bucket_adaptor_point(self.ann, k)
                  for k in range(3205, 3215)}
        self.assertEqual(len(points), 10)

    def test_malformed_registry_refuses(self):
        Path(self.registry).write_text('{"used_nonce_pubkeys": [],'
                                       ' "used_nonce_pubkeys": {}}')
        with self.assertRaises(Exception):
            cohort.attest(self.ann, secret(3), secret(4),
                          price_cents=9_900_000,
                          registry_path=self.registry)


if __name__ == "__main__":
    unittest.main()
