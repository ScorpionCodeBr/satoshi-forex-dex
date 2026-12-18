# Offline locks for the threshold-tail regtest rehearsal (C8
# remainder 1, prototype/regtest/rehearse_threshold_tail_cets.py).
# The rehearsal itself needs bitcoind and the Rust example, so it is
# not part of this suite; what is locked here, with one real DKG
# oracle set and no chain, is everything the rehearsal relies on
# from the Python side: the sentinel outcome separation between a
# tail and its identical-payout boundary in BOTH tiers (the chain
# controls run the boundary secrets on the stress tier), full-share
# tail aggregates that verify for exactly one outcome of exactly
# one tier, and below-threshold material -- refused signer sets,
# refused share sets, and dropped-share sums of actual shares --
# never verifying as a tail attestation.
#
# One oracle set per class: four DKGs in pure Python are the slow
# part, and each tier can attest only one outcome per event nonce,
# so the normal tier attests tail 301 and the stress tier tail 302
# here. The other two tier/tail spends are the rehearsal's job.

import hashlib
import os
import unittest

from prototype.oracle import threshold_dlc as td

VAULT_ID_HEX = hashlib.sha256(
    b"sfd threshold tail attestation test vault").hexdigest()
TOTAL = 222_222
# step -> (user_sats, hp_sats) on the SATUSD 2x prototype vault.
ROWS = {0: (TOTAL, 0), 300: (55_556, 166_666),
        301: (TOTAL, 0), 302: (55_556, 166_666)}
ORDER_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
NORMAL_IDS = [2, 3, 5, 6, 7]
STRESS_IDS = [1, 2, 4, 5, 6, 7]


def dropped_share_secret(shares, drop_id):
    s = sum(z for i, z in shares.items() if i != drop_id) % ORDER_N
    return s.to_bytes(32, "big").hex()


class ThresholdTailAttestationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = td.make_oracle_set(
            event_id="sfd-c8-threshold-tail-library",
            vault_id_hex=VAULT_ID_HEX, currency="USD",
            maturity=1_700_604_800, now=1_700_000_000)
        cls.anns = {t: ev.announcement
                    for t, ev in cls.events.items()}
        # Below-threshold signer sets first, while nothing is
        # burned: the refusal must leave a later full set able to
        # attest, which the attestations below then prove.
        cls.below_signer_refusals = {}
        for tier, ids in (("normal", [2, 3, 5, 6]),
                          ("stress", [1, 2, 3, 4, 5])):
            step = 301 if tier == "normal" else 302
            try:
                cls.events[tier].participants[ids[0]].attestation_share(
                    cls.anns[tier], step=step,
                    user_sats=ROWS[step][0], hp_sats=ROWS[step][1],
                    signer_ids=ids)
                cls.below_signer_refusals[tier] = False
            except td.ThresholdDlcError:
                cls.below_signer_refusals[tier] = (
                    not cls.events[tier].participants[ids[0]].burned)
        cls.shares, cls.secrets = {}, {}
        for tier, ids, step in (("normal", NORMAL_IDS, 301),
                                ("stress", STRESS_IDS, 302)):
            user, hp = ROWS[step]
            shares = {
                i: cls.events[tier].participants[i].attestation_share(
                    cls.anns[tier], step=step, user_sats=user,
                    hp_sats=hp, signer_ids=ids)
                for i in ids
            }
            cls.shares[tier] = shares
            cls.secrets[tier] = td.aggregate_attestation(
                cls.anns[tier], shares, step=step, user_sats=user,
                hp_sats=hp,
                verification_shares=cls.events[tier]
                .verification_shares())

    def test_tail_descriptor_and_sentinels(self):
        self.assertEqual(td.verify_oracle_set(self.anns), [])
        for tier in ("normal", "stress"):
            self.assertEqual(self.anns[tier]["grid"]["tail_outcomes"], 2)
            self.assertEqual(self.anns[tier]["grid"]["steps"], 301)
        self.assertEqual(td.price_bps_for_step(301), 0)
        self.assertEqual(td.price_bps_for_step(302), 2**32 - 1)
        self.assertEqual(td.price_bps_for_step(0), 5_000)
        self.assertEqual(td.price_bps_for_step(300), 20_000)
        for user, hp in ROWS.values():
            self.assertEqual(user + hp, TOTAL)

    def test_tail_points_differ_from_boundary_points_both_tiers(self):
        # Identical payouts, different outcome messages: a boundary
        # reveal can never complete a tail adaptor, either tier.
        for tier in ("normal", "stress"):
            points = {
                step: td.outcome_adaptor_point(
                    self.anns[tier], step=step, user_sats=user,
                    hp_sats=hp)
                for step, (user, hp) in ROWS.items()
            }
            self.assertEqual(len(set(points.values())), 4, tier)
        # And the two tiers never share a tail point.
        for step in (301, 302):
            user, hp = ROWS[step]
            self.assertNotEqual(
                td.outcome_adaptor_point(self.anns["normal"], step=step,
                                         user_sats=user, hp_sats=hp),
                td.outcome_adaptor_point(self.anns["stress"], step=step,
                                         user_sats=user, hp_sats=hp))

    def test_full_share_tail_aggregates_verify_for_one_outcome(self):
        for tier, other, step, boundary in (
                ("normal", "stress", 301, 0),
                ("stress", "normal", 302, 300)):
            user, hp = ROWS[step]
            secret = self.secrets[tier]
            self.assertTrue(td.verify_attestation(
                self.anns[tier], secret, step=step, user_sats=user,
                hp_sats=hp), tier)
            # Not the identical-payout boundary, not the other tail,
            # not the other tier's same tail, not a shifted payout.
            self.assertFalse(td.verify_attestation(
                self.anns[tier], secret, step=boundary, user_sats=user,
                hp_sats=hp), tier)
            other_tail = 302 if step == 301 else 301
            self.assertFalse(td.verify_attestation(
                self.anns[tier], secret, step=other_tail,
                user_sats=ROWS[other_tail][0],
                hp_sats=ROWS[other_tail][1]), tier)
            self.assertFalse(td.verify_attestation(
                self.anns[other], secret, step=step, user_sats=user,
                hp_sats=hp), tier)
            self.assertFalse(td.verify_attestation(
                self.anns[tier], secret, step=step, user_sats=user - 1,
                hp_sats=hp + 1), tier)

    def test_below_threshold_material_never_attests_a_tail(self):
        self.assertEqual(self.below_signer_refusals,
                         {"normal": True, "stress": True})
        for tier, ids, step in (("normal", NORMAL_IDS, 301),
                                ("stress", STRESS_IDS, 302)):
            user, hp = ROWS[step]
            shares = self.shares[tier]
            # The aggregator refuses one share short, by name.
            with self.assertRaises(td.ThresholdDlcError):
                td.aggregate_attestation(
                    self.anns[tier],
                    {i: z for i, z in shares.items() if i != ids[-1]},
                    step=step, user_sats=user, hp_sats=hp)
            # And every dropped-share sum of the actual shares --
            # the material the regtest controls raw-adapt with --
            # fails verification for the tail.
            for drop_id in ids:
                self.assertFalse(td.verify_attestation(
                    self.anns[tier],
                    dropped_share_secret(shares, drop_id),
                    step=step, user_sats=user, hp_sats=hp),
                    f"{tier} without signer {drop_id}")

    def test_burned_tail_signer_refuses_a_second_outcome(self):
        # The event nonce is spent on the tail: no signer of it can
        # also share for the boundary under the same nonce.
        with self.assertRaises(td.ThresholdDlcError):
            self.events["normal"].participants[2].attestation_share(
                self.anns["normal"], step=0, user_sats=TOTAL, hp_sats=0,
                signer_ids=NORMAL_IDS)
        with self.assertRaises(td.ThresholdDlcError):
            self.events["stress"].participants[1].attestation_share(
                self.anns["stress"], step=300, user_sats=55_556,
                hp_sats=166_666, signer_ids=STRESS_IDS)

    def test_rehearsal_script_is_threshold_only(self):
        # A cheap guard against the rehearsal ever regressing to a
        # single-oracle shortcut: it must drive the external tier
        # bridge from real DKG shares and never the plain `cet`
        # command, whose test oracle holds its secret whole.
        path = os.path.join(
            os.path.dirname(os.path.dirname(
                os.path.dirname(os.path.abspath(__file__)))),
            "regtest", "rehearse_threshold_tail_cets.py")
        with open(path, encoding="utf-8") as fh:
            source = fh.read()
        self.assertIn("tier-cet-external", source)
        self.assertIn("make_oracle_set", source)
        self.assertIn("aggregate_attestation", source)
        self.assertNotIn('"cet",', source)
        self.assertNotIn("tier-cet\"", source)


if __name__ == "__main__":
    unittest.main()
