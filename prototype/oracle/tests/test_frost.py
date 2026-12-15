import hashlib
import unittest

from prototype.oracle import frost
from prototype.oracle.bip340 import schnorr_verify

MSG = b"SFD phase2 round: EUR/USD 1.0850 stress tier"


def sign_with(shares, signer_ids, msg=MSG, small_nonces=False):
    # Small deterministic nonces only keep the pure-Python complaint
    # tests fast; the signing math exercised is identical.
    sessions = {
        i: frost.SigningSession(
            shares[i],
            nonces=(1000 + i, 2000 + i) if small_nonces else None)
        for i in signer_ids}
    commitments = {i: s.commitment for i, s in sessions.items()}
    group_pubkey = shares[signer_ids[0]].group_pubkey
    z = {}
    for i, s in sessions.items():
        z[i] = s.sign_share(msg, commitments)
        assert frost.verify_signature_share(
            i, z[i], msg, commitments,
            shares[i].verification_share, group_pubkey)
    return frost.aggregate(msg, commitments, z, group_pubkey), group_pubkey


class FrostTest(unittest.TestCase):
    def test_normal_tier_5_of_7_any_five_sign(self):
        shares = frost.dkg(5, 7)
        sig, pub = sign_with(shares, [1, 2, 3, 4, 5])
        self.assertTrue(schnorr_verify(pub, hashlib.sha256(MSG).digest(), sig))
        sig2, _ = sign_with(shares, [3, 4, 5, 6, 7])
        self.assertTrue(schnorr_verify(pub, hashlib.sha256(MSG).digest(), sig2))

    def test_stress_tier_6_of_7_distinct_key(self):
        normal = frost.dkg(5, 7)
        stress = frost.dkg(6, 7)
        self.assertNotEqual(normal[1].group_pubkey,
                            stress[1].group_pubkey)
        sig, pub = sign_with(stress, [1, 2, 3, 4, 5, 6])
        self.assertTrue(schnorr_verify(pub, hashlib.sha256(MSG).digest(), sig))
        # A stress-tier aggregate proves nothing under the normal key.
        self.assertFalse(
            schnorr_verify(normal[1].group_pubkey, hashlib.sha256(MSG).digest(), sig))

    def test_below_threshold_cannot_forge(self):
        shares = frost.dkg(5, 7)
        sessions = {i: frost.SigningSession(shares[i])
                    for i in [1, 2, 3, 4]}
        commitments = {i: s.commitment for i, s in sessions.items()}
        z = {i: s.sign_share(MSG, commitments)
             for i, s in sessions.items()}
        with self.assertRaises(frost.FrostError):
            frost.aggregate(MSG, commitments, z, shares[1].group_pubkey)

    def test_tampered_share_is_identified(self):
        shares = frost.dkg(5, 7)
        ids = [1, 2, 3, 4, 5]
        sessions = {i: frost.SigningSession(shares[i]) for i in ids}
        commitments = {i: s.commitment for i, s in sessions.items()}
        z = {i: s.sign_share(MSG, commitments)
             for i, s in sessions.items()}
        z[3] = (z[3] + 1) % frost._N
        self.assertFalse(frost.verify_signature_share(
            3, z[3], MSG, commitments,
            shares[3].verification_share, shares[1].group_pubkey))
        with self.assertRaises(frost.FrostError):
            frost.aggregate(MSG, commitments, z, shares[1].group_pubkey)

    def test_nonce_reuse_refused(self):
        shares = frost.dkg(5, 7)
        session = frost.SigningSession(shares[1])
        commitments = {1: session.commitment}
        session.sign_share(MSG, commitments)
        with self.assertRaises(frost.FrostError):
            session.sign_share(b"another message", commitments)

    def test_bad_threshold_refused(self):
        with self.assertRaises(frost.FrostError):
            frost.dkg(8, 7)
        with self.assertRaises(frost.FrostError):
            frost.dkg(1, 7)


def deterministic_coeffs(threshold=5, participants=7):
    # Small coefficients keep the pure-Python point arithmetic fast
    # while every dealer still deals a distinct polynomial.
    return {d: [1000 * d + 100 * j + 17 for j in range(threshold)]
            for d in range(1, participants + 1)}


def correct_share(coeffs, dealer, recipient):
    return sum(c * recipient ** j
               for j, c in enumerate(coeffs[dealer])) % frost._N


def expected_group_pubkey(coeffs, qualified):
    point = None
    for dealer in qualified:
        point = frost._point_add(
            point, frost._point_mul(coeffs[dealer][0]))
    return point[0].to_bytes(32, "big")  # x-only, flip-independent


class DkgComplaintTest(unittest.TestCase):
    def assert_signs(self, shares, signer_ids):
        sig, pub = sign_with(shares, signer_ids, small_nonces=True)
        self.assertTrue(
            schnorr_verify(pub, hashlib.sha256(MSG).digest(), sig))

    def test_bad_share_repaired_by_dealer_broadcast(self):
        coeffs = deterministic_coeffs()
        bad = (correct_share(coeffs, 2, 5) + 1) % frost._N
        shares, transcript = frost.dkg_with_transcript(
            5, 7, dealer_coeffs=coeffs, sent_shares={(2, 5): bad})
        self.assertEqual(transcript["qualified"], [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(transcript["disqualified"], {})
        self.assertEqual(transcript["complaints"], [{
            "complainer": 5, "dealer": 2,
            "outcome": "repaired_by_dealer_broadcast"}])
        self.assertEqual(
            shares[1].group_pubkey,
            expected_group_pubkey(coeffs, range(1, 8)))
        # Signer 5 signs with the repaired share.
        self.assert_signs(shares, [1, 2, 3, 4, 5])

    def test_bad_share_invalid_response_disqualifies_dealer(self):
        coeffs = deterministic_coeffs()
        bad = (correct_share(coeffs, 2, 5) + 1) % frost._N
        shares, transcript = frost.dkg_with_transcript(
            5, 7, dealer_coeffs=coeffs, sent_shares={(2, 5): bad},
            dealer_responses={(2, 5): bad})
        self.assertEqual(transcript["qualified"], [1, 3, 4, 5, 6, 7])
        self.assertIn("invalid complaint response",
                      transcript["disqualified"][2])
        self.assertEqual(transcript["complaints"], [{
            "complainer": 5, "dealer": 2,
            "outcome": "dealer_disqualified_invalid_response"}])
        self.assertEqual(
            shares[1].group_pubkey,
            expected_group_pubkey(coeffs, [1, 3, 4, 5, 6, 7]))
        # Any five still sign, including disqualified dealer 2 as a
        # participant holding shares from the qualified dealers.
        self.assert_signs(shares, [2, 3, 4, 5, 6])

    def test_bad_share_no_response_disqualifies_dealer(self):
        coeffs = deterministic_coeffs()
        bad = (correct_share(coeffs, 2, 5) + 1) % frost._N
        shares, transcript = frost.dkg_with_transcript(
            5, 7, dealer_coeffs=coeffs, sent_shares={(2, 5): bad},
            dealer_responses={(2, 5): None})
        self.assertEqual(transcript["qualified"], [1, 3, 4, 5, 6, 7])
        self.assertIn("no complaint response",
                      transcript["disqualified"][2])
        self.assertEqual(transcript["complaints"][0]["outcome"],
                         "dealer_disqualified_no_response")
        self.assertEqual(
            shares[1].group_pubkey,
            expected_group_pubkey(coeffs, [1, 3, 4, 5, 6, 7]))

    def test_missing_share_repaired_by_broadcast(self):
        coeffs = deterministic_coeffs()
        shares, transcript = frost.dkg_with_transcript(
            5, 7, dealer_coeffs=coeffs, sent_shares={(3, 6): None})
        self.assertEqual(transcript["qualified"], [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(transcript["complaints"], [{
            "complainer": 6, "dealer": 3,
            "outcome": "repaired_by_dealer_broadcast"}])
        self.assertEqual(
            shares[1].group_pubkey,
            expected_group_pubkey(coeffs, range(1, 8)))
        self.assert_signs(shares, [2, 3, 4, 5, 6])

    def test_missing_share_no_response_disqualifies_dealer(self):
        coeffs = deterministic_coeffs()
        shares, transcript = frost.dkg_with_transcript(
            5, 7, dealer_coeffs=coeffs, sent_shares={(3, 6): None},
            dealer_responses={(3, 6): None})
        self.assertEqual(transcript["qualified"], [1, 2, 4, 5, 6, 7])
        self.assertEqual(transcript["complaints"][0]["outcome"],
                         "dealer_disqualified_no_response")
        self.assertEqual(
            shares[1].group_pubkey,
            expected_group_pubkey(coeffs, [1, 2, 4, 5, 6, 7]))

    def test_false_complaint_disqualifies_complainer_as_dealer(self):
        coeffs = deterministic_coeffs()
        shares, transcript = frost.dkg_with_transcript(
            5, 7, dealer_coeffs=coeffs, false_complaints={(4, 2)})
        # Dealer 2 stays qualified; complainer 4 loses only its own
        # dealt contribution and keeps the valid share it complained
        # about, so it can still sign.
        self.assertEqual(transcript["qualified"], [1, 2, 3, 5, 6, 7])
        self.assertIn("false complaint", transcript["disqualified"][4])
        self.assertEqual(transcript["complaints"], [{
            "complainer": 4, "dealer": 2,
            "outcome": "false_complaint_complainer_disqualified"}])
        self.assertEqual(
            shares[1].group_pubkey,
            expected_group_pubkey(coeffs, [1, 2, 3, 5, 6, 7]))
        self.assert_signs(shares, [1, 2, 3, 4, 5])

    def test_forged_proof_of_knowledge_disqualifies_dealer(self):
        coeffs = deterministic_coeffs()
        forged = (frost._point_mul(12345), 999)
        shares, transcript = frost.dkg_with_transcript(
            5, 7, dealer_coeffs=coeffs, pok_overrides={6: forged})
        self.assertEqual(transcript["qualified"], [1, 2, 3, 4, 5, 7])
        self.assertEqual(transcript["disqualified"][6],
                         "invalid proof of knowledge")
        self.assertEqual(transcript["complaints"], [])
        self.assertEqual(
            shares[1].group_pubkey,
            expected_group_pubkey(coeffs, [1, 2, 3, 4, 5, 7]))
        self.assert_signs(shares, [1, 2, 3, 4, 5])

    def test_copied_commitments_with_wrong_secret_proof_rejected(self):
        # Rogue-key shape: dealer 7 copies dealer 1's commitments
        # (whose a0 it does not know) and answers the proof of
        # knowledge with a different secret. The proof must fail and
        # dealer 7 must be excluded before any share is dealt.
        coeffs = deterministic_coeffs()
        copied = [frost._point_mul(c) for c in coeffs[1]]
        r_point = frost._point_mul(4242)
        challenge = frost._dkg_pok_challenge(7, 5, 7, copied[0], r_point)
        wrong_s = (4242 + challenge * 777) % frost._N
        shares, transcript = frost.dkg_with_transcript(
            5, 7, dealer_coeffs=coeffs,
            commitment_overrides={7: copied},
            pok_overrides={7: (r_point, wrong_s)})
        self.assertEqual(transcript["qualified"], [1, 2, 3, 4, 5, 6])
        self.assertEqual(transcript["disqualified"][7],
                         "invalid proof of knowledge")
        self.assertEqual(
            shares[1].group_pubkey,
            expected_group_pubkey(coeffs, [1, 2, 3, 4, 5, 6]))

    def test_identity_and_short_commitments_disqualify(self):
        coeffs = deterministic_coeffs()
        identity = [None] + [frost._point_mul(c) for c in coeffs[7][1:]]
        short = [frost._point_mul(c) for c in coeffs[6][:4]]
        shares, transcript = frost.dkg_with_transcript(
            5, 7, dealer_coeffs=coeffs,
            commitment_overrides={7: identity, 6: short})
        # QUAL = 5 = threshold exactly: the DKG still completes.
        self.assertEqual(transcript["qualified"], [1, 2, 3, 4, 5])
        self.assertEqual(transcript["disqualified"][7],
                         "identity constant-term commitment")
        self.assertEqual(transcript["disqualified"][6],
                         "wrong commitment count")
        self.assertEqual(
            shares[1].group_pubkey,
            expected_group_pubkey(coeffs, [1, 2, 3, 4, 5]))

    def test_too_many_disqualifications_aborts(self):
        forged = (frost._point_mul(12345), 999)
        # Stress 6-of-7 tolerates at most one disqualification.
        with self.assertRaises(frost.FrostError):
            frost.dkg_with_transcript(
                6, 7, dealer_coeffs=deterministic_coeffs(threshold=6),
                pok_overrides={6: forged, 7: forged})
        # Normal 5-of-7 aborts once three dealers are out.
        with self.assertRaises(frost.FrostError):
            frost.dkg_with_transcript(
                5, 7, dealer_coeffs=deterministic_coeffs(),
                pok_overrides={5: forged, 6: forged, 7: forged})

    def test_complaint_against_disqualified_dealer_is_moot(self):
        coeffs = deterministic_coeffs()
        bad5 = (correct_share(coeffs, 2, 5) + 1) % frost._N
        bad6 = (correct_share(coeffs, 2, 6) + 1) % frost._N
        shares, transcript = frost.dkg_with_transcript(
            5, 7, dealer_coeffs=coeffs,
            sent_shares={(2, 5): bad5, (2, 6): bad6},
            dealer_responses={(2, 5): bad5})
        # The first unresolved complaint disqualifies dealer 2; the
        # second is recorded once as moot and reveals no share.
        self.assertEqual(transcript["qualified"], [1, 3, 4, 5, 6, 7])
        self.assertEqual(
            [(c["complainer"], c["outcome"])
             for c in transcript["complaints"]],
            [(5, "dealer_disqualified_invalid_response"),
             (6, "dealer_already_disqualified")])

    def test_hook_keys_must_reference_real_ids(self):
        with self.assertRaises(frost.FrostError):
            frost.dkg(5, 7, sent_shares={(99, 1): 1})
        with self.assertRaises(frost.FrostError):
            frost.dkg(5, 7, false_complaints={(1, 99)})
        with self.assertRaises(frost.FrostError):
            frost.dkg(5, 7, pok_overrides={99: (None, 1)})
        with self.assertRaises(frost.FrostError):
            frost.dkg(5, 7, dealer_coeffs={99: [1, 2, 3, 4, 5]})


if __name__ == "__main__":
    unittest.main()
