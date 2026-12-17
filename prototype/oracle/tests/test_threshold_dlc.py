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
        payouts = [(100_000, 50_000)] * td.OUTCOME_COUNT
        grids = {t: td.adaptor_grid(ann, payouts)
                 for t, ann in self.anns.items()}
        for grid in grids.values():
            self.assertEqual(len(grid), 303)
            self.assertEqual(len(set(grid)), 303)
        # The pre-tail 301-row table refuses under a tail
        # announcement: its tails would never be pre-signed.
        with self.assertRaises(td.ThresholdDlcError):
            td.adaptor_grid(self.anns["normal"],
                            payouts[:td.GRID_STEPS])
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

    def test_rust_oracle_set_pinned_vector(self):
        # Cross-language vector pinned in the Rust crate
        # (sfd-vault/src/oracle_set.rs): tier keys/nonces are the
        # even-y pubkeys of secrets 3/4 (normal) and 5/7 (stress)
        # for the prototype SATUSD vault. The Rust oracle_set_id
        # (canonical JSON, Python ensure_ascii escaping) and both
        # step-100 adaptor points must stay byte-identical to
        # these, or the v2 round and the vault terms would pin
        # different announcements.
        def ann(tier, threshold, oracle_pubkey, nonce_pubkey):
            return {
                "version": 2,
                "kind": "sfd_threshold_oracle_announcement",
                "tier": tier, "threshold": threshold,
                "participants": 7,
                "event_id": "sfd-phase2-vector-1",
                "vault_id": "7cf6424a526ddd91dde3df85f61046fcc2a19d59"
                            "be3bbfd7c70c54444db327e1",
                "currency": "USD", "maturity": 1_700_604_800,
                "announced_at": 1_700_000_000,
                "oracle_pubkey": oracle_pubkey,
                "nonce_pubkey": nonce_pubkey,
                "grid": {"steps": 301, "step_bps": 50,
                         "range_min_bps": 5000,
                         "range_max_bps": 20000,
                         "tail_outcomes": 2},
            }

        anns = {
            "normal": ann(
                "normal", 5,
                "02f9308a019258c31049344f85f89d5229b531c845836f99b"
                "08601f113bce036f9",
                "02e493dbf1c10d80f3581e4904930b1404cc6c13900ee075"
                "8474fa94abe8c4cd13"),
            "stress": ann(
                "stress", 6,
                "022f8bde4d1a07209355b4a7250a5c5128e88b84bddc619ab"
                "7cba8d569b240efe4",
                "025cbdf0646e5db4eaa398f365f2ea7a0e3d419b7e0330e39"
                "ce92bddedcac4f9bc"),
        }
        self.assertEqual(td.verify_oracle_set(anns), [])
        # Tail descriptor: the set id moved from the pre-tail
        # 11fa9ac6... (a pre-tail announcement is a different
        # event and fails closed); the step-100 points below
        # did NOT move -- grid outcome messages are unchanged.
        self.assertEqual(
            td.oracle_set_id(anns),
            "54c696a460c58890c7e0c935f819609a777e217942a33d523baf"
            "987f023e5672")
        # Step 100 is par on the prototype SATUSD vault.
        self.assertEqual(
            td.outcome_adaptor_point(
                anns["normal"], step=100, user_sats=111_111,
                hp_sats=111_111),
            "03222c177add590abf308be34b390ac28fe78645837e82c8f9c"
            "8d181d3d7a96748")
        self.assertEqual(
            td.outcome_adaptor_point(
                anns["stress"], step=100, user_sats=111_111,
                hp_sats=111_111),
            "0285e694baae2ef561d37b8fea125944c586739801e8254d308"
            "c7b4d9fa7dab33c")
        # Tail points, same vault (total 222,222): 301 = whole
        # vault / 0 under sentinel bps 0, 302 = the cap split
        # 55,556 / 166,666 under 4294967295. Cross-language pins.
        self.assertEqual(
            td.outcome_adaptor_point(
                anns["normal"], step=301, user_sats=222_222,
                hp_sats=0),
            "02b13ebbc966c0ec27c92a6ea375841486b03b688cc9deaa41e"
            "cddc060cccddc9a")
        self.assertEqual(
            td.outcome_adaptor_point(
                anns["normal"], step=302, user_sats=55_556,
                hp_sats=166_666),
            "03ba3d31ccc97739a7c2c3c9ace6d838a64d104fae4a78736dc"
            "5cf9a690312e58c")
        self.assertEqual(
            td.outcome_adaptor_point(
                anns["stress"], step=301, user_sats=222_222,
                hp_sats=0),
            "02cddfa566491dd2cbf570eef14c39c39c5d32a3bc6cc45251e"
            "b638932a82d770d")
        self.assertEqual(
            td.outcome_adaptor_point(
                anns["stress"], step=302, user_sats=55_556,
                hp_sats=166_666),
            "02d073c966e7a3c42e94425fd952428122f337e26c5430896eb"
            "7bb2bcc9e7cbf8e")


class SignedAnnouncementTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = make_set()
        cls.signed = td.sign_oracle_set(
            cls.events, {"normal": [1, 2, 3, 4, 5],
                         "stress": [2, 3, 4, 5, 6, 7]})

    def test_below_threshold_and_bad_ids_refused(self):
        with self.assertRaisesRegex(td.ThresholdDlcError, "below"):
            td.sign_announcement(self.events["stress"],
                                 [1, 2, 3, 4, 5])
        with self.assertRaises(td.ThresholdDlcError):
            td.sign_announcement(self.events["normal"],
                                 [1, 2, 3, 4, 4])
        with self.assertRaises(td.ThresholdDlcError):
            td.sign_announcement(self.events["normal"],
                                 [1, 2, 3, 4, 8])
        with self.assertRaises(td.ThresholdDlcError):
            td.sign_oracle_set(self.events, {"normal": [1, 2, 3, 4, 5]})

    def test_forged_r_collision_refused(self):
        # A signature whose R is the pinned event nonce would leak
        # the tier key against the attestation; refused by name
        # before any verification outcome matters.
        forged = copy.deepcopy(self.signed["normal"])
        nonce_x = forged["announcement"]["nonce_pubkey"][2:]
        forged["announcement_signature"] = nonce_x + "01" * 32
        failures = td.verify_signed_announcement(forged)
        self.assertTrue(any("equals the pinned nonce_pubkey" in f
                            for f in failures))

    def test_tampered_or_swapped_signed_set_refused(self):
        tampered = copy.deepcopy(self.signed)
        tampered["normal"]["announcement"]["maturity"] += 1
        self.assertTrue(any("does not verify" in f for f in
                            td.verify_signed_oracle_set(tampered)))
        swapped_sig = copy.deepcopy(self.signed)
        swapped_sig["normal"]["announcement_signature"], \
            swapped_sig["stress"]["announcement_signature"] = \
            swapped_sig["stress"]["announcement_signature"], \
            swapped_sig["normal"]["announcement_signature"]
        self.assertTrue(td.verify_signed_oracle_set(swapped_sig))
        swapped_ann = copy.deepcopy(self.signed)
        swapped_ann["normal"]["announcement"] = copy.deepcopy(
            self.signed["stress"]["announcement"])
        self.assertTrue(td.verify_signed_oracle_set(swapped_ann))
        # Unsigned announcement and a claimed signer list (which an
        # aggregate cannot prove) are both refused by shape.
        self.assertTrue(td.verify_signed_announcement(
            self.signed["normal"]["announcement"]))
        claimed = copy.deepcopy(self.signed["normal"])
        claimed["signer_ids"] = [1, 2, 3, 4, 5]
        self.assertTrue(td.verify_signed_announcement(claimed))
        truncated = copy.deepcopy(self.signed["normal"])
        truncated["announcement_signature"] = \
            truncated["announcement_signature"][:-2]
        self.assertTrue(td.verify_signed_announcement(truncated))

    def test_z_signed_set_verifies_and_nonce_stays_unburned(self):
        # Named to run last: it attests, which burns normal shares.
        self.assertEqual(td.verify_signed_oracle_set(self.signed), [])
        for tier in ("normal", "stress"):
            self.assertEqual(
                td.verify_signed_announcement(self.signed[tier]), [])
            self.assertEqual(
                self.signed[tier]["announcement"],
                self.events[tier].announcement)
        # Signing pinned the same announcements oracle_set_id does.
        anns = {t: s["announcement"] for t, s in self.signed.items()}
        self.assertEqual(td.oracle_set_id(anns),
                         td.oracle_set_id(
                             {t: ev.announcement
                              for t, ev in self.events.items()}))
        # The announcement signature is not an attestation: its R
        # is a fresh signing nonce, not the pinned event nonce.
        for tier in ("normal", "stress"):
            sig = bytes.fromhex(
                self.signed[tier]["announcement_signature"])
            nonce_x = bytes.fromhex(
                anns[tier]["nonce_pubkey"])[1:]
            self.assertNotEqual(sig[:32], nonce_x)
            self.assertFalse(td.verify_attestation(
                anns[tier], sig[32:].hex(), step=STEP,
                user_sats=USER_SATS, hp_sats=HP_SATS))
        # Nobody burned an event nonce share to sign, so the one
        # attestation still works afterwards.
        self.assertFalse(any(
            p.burned for ev in self.events.values()
            for p in ev.participants.values()))
        event = self.events["normal"]
        signer_ids = [1, 2, 3, 4, 5]
        shares = {
            i: event.participants[i].attestation_share(
                event.announcement, step=STEP, user_sats=USER_SATS,
                hp_sats=HP_SATS, signer_ids=signer_ids)
            for i in signer_ids
        }
        secret = td.aggregate_attestation(
            event.announcement, shares, step=STEP,
            user_sats=USER_SATS, hp_sats=HP_SATS,
            verification_shares=event.verification_shares())
        self.assertTrue(td.verify_attestation(
            event.announcement, secret, step=STEP,
            user_sats=USER_SATS, hp_sats=HP_SATS))
        # And announcement signing is closed once attestation began.
        with self.assertRaisesRegex(td.ThresholdDlcError, "closed"):
            td.sign_announcement(event, signer_ids)


if __name__ == "__main__":
    unittest.main()
