# Offline tests for threshold DLC attestation / per-tier CET grids
# (threshold_dlc.py). One oracle set is built per class: four DKGs
# (key + event nonce per tier) in pure Python are the slow part.

import copy
import hashlib
import unittest

from prototype.oracle import frost, threshold_dlc as td

VAULT_ID_HEX = hashlib.sha256(b"sfd threshold dlc test vault").hexdigest()
STEP, USER_SATS, HP_SATS = 120, 171_429, 68_571  # +10% row shape


def make_set():
    return td.make_oracle_set(
        event_id="sfd-test-2026-12-22", vault_id_hex=VAULT_ID_HEX,
        currency="EUR", maturity=1_797_938_074, now=1_765_000_000)


class OracleSetShapeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = make_set()
        cls.anns = {t: ev.announcement for t, ev in cls.events.items()}

    def test_set_valid_and_id_stable(self):
        self.assertEqual(td.verify_oracle_set(self.anns), [])
        self.assertEqual(td.oracle_set_id(self.anns),
                         td.oracle_set_id(copy.deepcopy(self.anns)))
        self.assertEqual(self.anns["normal"]["threshold"], 5)
        self.assertEqual(self.anns["stress"]["threshold"], 6)
        points = {self.anns[t][f] for t in self.anns
                  for f in ("oracle_pubkey", "nonce_pubkey")}
        self.assertEqual(len(points), 4)

    def test_tampered_set_refused(self):
        shared_nonce = copy.deepcopy(self.anns)
        shared_nonce["stress"]["nonce_pubkey"] = \
            shared_nonce["normal"]["nonce_pubkey"]
        self.assertTrue(any("distinct" in f for f in
                            td.verify_oracle_set(shared_nonce)))
        wrong_threshold = copy.deepcopy(self.anns)
        wrong_threshold["stress"]["threshold"] = 5
        self.assertTrue(td.verify_oracle_set(wrong_threshold))
        other_vault = copy.deepcopy(self.anns)
        other_vault["stress"]["vault_id"] = "00" * 32
        self.assertTrue(any("vault_id" in f for f in
                            td.verify_oracle_set(other_vault)))

    def test_per_tier_grids_distinct(self):
        payouts = [(100_000, 50_000)] * td.GRID_STEPS
        grids = {t: td.adaptor_grid(ann, payouts)
                 for t, ann in self.anns.items()}
        for grid in grids.values():
            self.assertEqual(len(grid), 301)
            self.assertEqual(len(set(grid)), 301)
        self.assertTrue(set(grids["normal"]).isdisjoint(grids["stress"]))
        with self.assertRaises(td.ThresholdDlcError):
            td.adaptor_grid(self.anns["normal"], payouts[:-1])


class ThresholdAttestationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = make_set()

    def attest(self, tier, signer_ids):
        event = self.events[tier]
        shares = {
            i: event.participants[i].attestation_share(
                event.announcement, step=STEP, user_sats=USER_SATS,
                hp_sats=HP_SATS, signer_ids=signer_ids)
            for i in signer_ids
        }
        return td.aggregate_attestation(
            event.announcement, shares, step=STEP, user_sats=USER_SATS,
            hp_sats=HP_SATS,
            verification_shares=event.verification_shares())

    def test_normal_five_attest_stress_six_attest_cross_tier_fails(self):
        normal_secret = self.attest("normal", [1, 2, 3, 4, 5])
        stress_secret = self.attest("stress", [2, 3, 4, 5, 6, 7])
        for tier, secret in (("normal", normal_secret),
                             ("stress", stress_secret)):
            self.assertTrue(td.verify_attestation(
                self.events[tier].announcement, secret, step=STEP,
                user_sats=USER_SATS, hp_sats=HP_SATS))
            # The same secret completes no other step's CET.
            self.assertFalse(td.verify_attestation(
                self.events[tier].announcement, secret, step=STEP + 1,
                user_sats=USER_SATS, hp_sats=HP_SATS))
        # Cross-tier: a normal attestation is not a stress one.
        self.assertFalse(td.verify_attestation(
            self.events["stress"].announcement, normal_secret,
            step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS))
        self.assertFalse(td.verify_attestation(
            self.events["normal"].announcement, stress_secret,
            step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS))

    def test_burned_signer_refuses_second_share(self):
        # Signer 1 attested in the test above if it ran first; use
        # a fresh set ordering guarantee instead: burn signer 6 of
        # the normal tier here, then demand a second share.
        event = self.events["normal"]
        signer = event.participants[6]
        if not signer.burned:
            signer.attestation_share(
                event.announcement, step=STEP, user_sats=USER_SATS,
                hp_sats=HP_SATS, signer_ids=[3, 4, 5, 6, 7])
        with self.assertRaises(td.ThresholdDlcError):
            signer.attestation_share(
                event.announcement, step=STEP + 1, user_sats=USER_SATS,
                hp_sats=HP_SATS, signer_ids=[3, 4, 5, 6, 7])

    def test_below_threshold_refused_before_burn(self):
        event = self.events["stress"]
        signer = event.participants[1]
        self.assertFalse(signer.burned)
        with self.assertRaises(td.ThresholdDlcError):
            signer.attestation_share(
                event.announcement, step=STEP, user_sats=USER_SATS,
                hp_sats=HP_SATS, signer_ids=[1, 2, 3, 4, 5])
        self.assertFalse(signer.burned)
        with self.assertRaises(td.ThresholdDlcError):
            td.aggregate_attestation(
                event.announcement, {i: 1 for i in range(1, 6)},
                step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS)

    def test_tampered_share_identified(self):
        # Fresh event so the shares are this test's own.
        event = td.TierEvent(
            "normal", event_id="tamper", vault_id_hex=VAULT_ID_HEX,
            currency="USD", maturity=1_797_938_074, now=1_765_000_000)
        signer_ids = [1, 2, 3, 4, 5]
        shares = {
            i: event.participants[i].attestation_share(
                event.announcement, step=STEP, user_sats=USER_SATS,
                hp_sats=HP_SATS, signer_ids=signer_ids)
            for i in signer_ids
        }
        tampered = dict(shares)
        tampered[3] = (tampered[3] + 1) % frost._N
        with self.assertRaisesRegex(td.ThresholdDlcError, "signer 3"):
            td.aggregate_attestation(
                event.announcement, tampered, step=STEP,
                user_sats=USER_SATS, hp_sats=HP_SATS,
                verification_shares=event.verification_shares())
        secret = td.aggregate_attestation(
            event.announcement, shares, step=STEP,
            user_sats=USER_SATS, hp_sats=HP_SATS,
            verification_shares=event.verification_shares())
        self.assertTrue(td.verify_attestation(
            event.announcement, secret, step=STEP,
            user_sats=USER_SATS, hp_sats=HP_SATS))

    def test_frost_round_signature_completes_no_cet(self):
        # The correction this module exists for: a FROST aggregate
        # over the outcome message has a message-dependent nonce,
        # not the announced event nonce, so its s is not the
        # attestation secret for the pre-signed grid.
        event = td.TierEvent(
            "normal", event_id="frost-vs-cet",
            vault_id_hex=VAULT_ID_HEX, currency="USD",
            maturity=1_797_938_074, now=1_765_000_000)
        message = td.cet_message(bytes.fromhex(VAULT_ID_HEX), STEP,
                                 td.RANGE_MIN_BPS
                                 + td.GRID_STEP_BPS * STEP,
                                 USER_SATS, HP_SATS)
        signer_ids = [1, 2, 3, 4, 5]
        sessions = {i: frost.SigningSession(event._key_shares[i])
                    for i in signer_ids}
        commitments = {i: s.commitment for i, s in sessions.items()}
        z = {i: s.sign_share(message, commitments)
             for i, s in sessions.items()}
        sig = frost.aggregate(message, commitments, z,
                              event._key_shares[1].group_pubkey)
        announced_nonce_x = bytes.fromhex(
            event.announcement["nonce_pubkey"])[1:]
        self.assertNotEqual(sig[:32], announced_nonce_x)
        self.assertFalse(td.verify_attestation(
            event.announcement, sig[32:].hex(), step=STEP,
            user_sats=USER_SATS, hp_sats=HP_SATS))


if __name__ == "__main__":
    unittest.main()
