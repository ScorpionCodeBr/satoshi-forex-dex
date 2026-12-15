import hashlib
import unittest

from prototype.oracle import frost
from prototype.oracle.bip340 import schnorr_verify

MSG = b"SFD phase2 round: EUR/USD 1.0850 stress tier"


def sign_with(shares, signer_ids, msg=MSG):
    sessions = {i: frost.SigningSession(shares[i]) for i in signer_ids}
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


if __name__ == "__main__":
    unittest.main()
