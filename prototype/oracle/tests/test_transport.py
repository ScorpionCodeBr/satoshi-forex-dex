import copy
import hashlib
import json
import unittest

from prototype.oracle import frost, transport
from prototype.oracle.bip340 import (
    _bytes_from_int, pubkey_from_secret, schnorr_sign, schnorr_verify)

SECRETS = {i: hashlib.sha256(f"sfd-operator-{i}".encode()).digest()
           for i in range(1, 8)}
ROSTER = transport.Roster(
    {i: pubkey_from_secret(s) for i, s in SECRETS.items()})
SESSION = transport.session_id(ROSTER, "frost-sign", b"oracle-set-1")


def sender(i, session=SESSION):
    return transport.Sender(ROSTER, session, i, SECRETS[i])


def inbox(i, session=SESSION):
    return transport.Inbox(ROSTER, session, i, SECRETS[i])


class TransportTest(unittest.TestCase):
    def test_chacha20_rfc8439_block_vector(self):
        block = transport._chacha20_block(
            bytes(range(32)), 1,
            bytes.fromhex("000000090000004a00000000"))
        self.assertEqual(
            block.hex(),
            "10f1e7e4d13b5915500fdd1fa32071c4"
            "c7d1f4c733c068030422aa9ac3d46c4e"
            "d2826446079faa0914c2d705d98b02a2"
            "b5129cd1de164eb9cbd083e8a2503c4e")

    def test_broadcast_and_direct_round_trip_with_duplicate(self):
        box = inbox(2)
        env = sender(1).send("dkg_commitment", transport.BROADCAST,
                             b"commitments", phase=1)
        got = box.receive(env)
        self.assertEqual(got["status"], "accepted")
        self.assertEqual(got["payload"], b"commitments")
        self.assertEqual(got["sender"], 1)
        # Identical redelivery by the relay is idempotent.
        self.assertEqual(box.receive(copy.deepcopy(env))["status"],
                         "duplicate")

    def test_out_of_order_and_gaps_accepted(self):
        s = sender(1)
        envs = [s.send("sign_share", 2, bytes([n])) for n in (1, 2, 3)]
        box = inbox(2)
        for env in (envs[2], envs[0], envs[1]):
            self.assertEqual(box.receive(env)["status"], "accepted")

    def test_confidential_share_encrypted_to_one_recipient(self):
        share = (123456789).to_bytes(32, "big")
        env = sender(1).send("dkg_share", 2, share, phase=2)
        # The relay sees neither the share nor a plaintext spelling.
        self.assertNotIn(share.hex(), json.dumps(env))
        self.assertEqual(inbox(2).receive(env)["payload"], share)
        # Another operator cannot take delivery of it.
        with self.assertRaises(transport.TransportError):
            inbox(3).receive(copy.deepcopy(env))

    def test_confidential_rules_enforced_both_sides(self):
        s = sender(1)
        with self.assertRaises(transport.TransportError):
            s.send("dkg_share", transport.BROADCAST, b"x" * 32)
        with self.assertRaises(transport.TransportError):
            s.send("dkg_commitment", 2, b"shown to one operator only")
        # A sender that hand-crafts a plaintext dkg_share and signs
        # it still fails the inbox kind/flag gate.
        env = s.send("dkg_share", 2, b"y" * 32)
        env["confidential"] = False
        env["ephemeral"] = env["nonce"] = env["mac"] = None
        env["payload"] = (b"y" * 32).hex()
        env["sig"] = schnorr_sign(
            SECRETS[1],
            hashlib.sha256(transport._header_bytes(env)).digest()).hex()
        with self.assertRaises(transport.TransportError):
            inbox(2).receive(env)

    def test_reshare_kinds_require_authenticated_transport(self):
        # DECISIONS.md section 6: resharing runs over this
        # transport or not at all. Subshares are confidential
        # (one recipient, encrypted), commitments/complaints/
        # responses are broadcast (same bytes to every
        # operator, so the complaint round is public).
        subshare = (987654321).to_bytes(32, "big")
        env = sender(1).send("reshare_share", 2, subshare, phase=2)
        self.assertNotIn(subshare.hex(), json.dumps(env))
        self.assertEqual(inbox(2).receive(env)["payload"], subshare)
        with self.assertRaises(transport.TransportError):
            inbox(3).receive(copy.deepcopy(env))
        s = sender(1)
        with self.assertRaises(transport.TransportError):
            s.send("reshare_share", transport.BROADCAST, subshare)
        for kind in ("reshare_commitment", "reshare_complaint",
                     "reshare_response"):
            with self.assertRaises(transport.TransportError):
                s.send(kind, 2, b"shown to one operator only")
            ok = sender(1).send(kind, transport.BROADCAST, b"c")
            self.assertEqual(inbox(2).receive(ok)["payload"], b"c")
        # MITM substitution: relay rewrites the subshare
        # envelope payload -- signature/MAC refuse it, so the
        # victim cannot be made to accept an attacker share.
        forged = copy.deepcopy(env)
        forged["payload"] = (b"\x00" * 32).hex()
        with self.assertRaises(transport.TransportError):
            inbox(2).receive(forged)
        # Hand-crafted plaintext reshare_share, even signed by
        # the real sender, fails the inbox kind/flag gate.
        plain = sender(1).send("reshare_share", 2, subshare)
        plain["confidential"] = False
        plain["ephemeral"] = plain["nonce"] = plain["mac"] = None
        plain["payload"] = subshare.hex()
        plain["sig"] = schnorr_sign(
            SECRETS[1],
            hashlib.sha256(transport._header_bytes(plain)).digest()
            ).hex()
        with self.assertRaises(transport.TransportError):
            inbox(2).receive(plain)

    def test_bad_mac_refused_before_decryption(self):
        env = sender(1).send("dkg_share", 2, b"z" * 32)
        env["mac"] = "00" * 32
        env["sig"] = schnorr_sign(
            SECRETS[1],
            hashlib.sha256(transport._header_bytes(env)).digest()).hex()
        with self.assertRaises(transport.TransportError):
            inbox(2).receive(env)

    def test_forgery_tamper_and_retargeting_refused(self):
        env = sender(1).send("sign_share", 2, b"share")
        for mutate in (
                lambda e: e.update(payload=b"forged".hex()),
                lambda e: e.update(sender=3),
                lambda e: e.update(recipient=3),
                lambda e: e.update(phase=9),
                lambda e: e.update(extra="field"),
                lambda e: e.update(seq=0)):
            forged = copy.deepcopy(env)
            mutate(forged)
            with self.assertRaises(transport.TransportError):
                inbox(2).receive(forged)
        # An operator cannot even construct a sender for another id.
        with self.assertRaises(transport.TransportError):
            transport.Sender(ROSTER, SESSION, 3, SECRETS[1])

    def test_replay_across_session_and_roster_refused(self):
        env = sender(1).send("sign_share", 2, b"share")
        other_session = transport.session_id(
            ROSTER, "frost-sign", b"oracle-set-2")
        with self.assertRaises(transport.TransportError):
            inbox(2, session=other_session).receive(copy.deepcopy(env))
        other_roster = transport.Roster(
            {i: pubkey_from_secret(
                hashlib.sha256(f"other-{i}".encode()).digest())
             for i in range(1, 8)})
        self.assertNotEqual(other_roster.roster_id, ROSTER.roster_id)
        with self.assertRaises(transport.TransportError):
            transport.Inbox(other_roster, SESSION, 2,
                            hashlib.sha256(b"other-2").digest()
                            ).receive(copy.deepcopy(env))

    def test_equivocation_recorded_as_evidence(self):
        box = inbox(2)
        first = sender(1).send("dkg_commitment", transport.BROADCAST,
                               b"commitments-A", phase=1)
        # A forked sender state reuses seq 1 / the genesis prev for
        # different bytes: exactly what a Byzantine dealer showing
        # two commitment sets looks like on the wire.
        second = sender(1).send("dkg_commitment", transport.BROADCAST,
                                b"commitments-B", phase=1)
        box.receive(first)
        with self.assertRaises(transport.EquivocationError):
            box.receive(second)
        self.assertEqual(len(box.equivocations), 1)
        self.assertEqual(box.equivocations[0]["sender"], 1)
        self.assertNotEqual(box.equivocations[0]["first"],
                            box.equivocations[0]["second"])

    def test_frost_signing_over_transport(self):
        # End to end: five operators broadcast nonce commitments,
        # collect each other's through their inboxes, send signature
        # shares to the coordinator (operator 7), who aggregates.
        # Sender identity in the envelope is what binds each share
        # to the roster id whose verification share checks it.
        shares = frost.dkg(5, 7)
        msg = b"SFD phase2 round over transport"
        signer_ids = [1, 2, 3, 4, 5]
        sessions = {i: frost.SigningSession(shares[i])
                    for i in signer_ids}
        senders = {i: sender(i) for i in range(1, 8)}
        boxes = {i: inbox(i) for i in range(1, 8)}

        def encode_point(p):
            return bytes([2 | (p[1] & 1)]) + _bytes_from_int(p[0])

        def decode_point(b):
            from prototype.oracle.bip340 import _P, _int_from_bytes, \
                _lift_x
            point = _lift_x(_int_from_bytes(b[1:]))
            if (point[1] & 1) != (b[0] & 1):
                point = (point[0], (-point[1]) % _P)
            return point

        relay = []
        for i in signer_ids:
            d_point, e_point = sessions[i].commitment
            relay.append(senders[i].send(
                "sign_commitment", transport.BROADCAST,
                encode_point(d_point) + encode_point(e_point),
                phase=1))
        commitments = {}
        for env in relay:
            for i in signer_ids + [7]:
                if i == env["sender"]:
                    continue
                got = boxes[i].receive(copy.deepcopy(env))
                if i == 7:
                    commitments[got["sender"]] = (
                        decode_point(got["payload"][:33]),
                        decode_point(got["payload"][33:]))
        for i in signer_ids:
            d_point, e_point = sessions[i].commitment
            commitments[i] = (d_point, e_point)
        z = {}
        for i in signer_ids:
            share_z = sessions[i].sign_share(msg, commitments)
            env = senders[i].send("sign_share", 7,
                                  _bytes_from_int(share_z), phase=2)
            got = boxes[7].receive(env)
            z[got["sender"]] = int.from_bytes(got["payload"], "big")
            self.assertTrue(frost.verify_signature_share(
                got["sender"], z[got["sender"]], msg, commitments,
                shares[got["sender"]].verification_share,
                shares[1].group_pubkey))
        sig = frost.aggregate(msg, commitments, z,
                              shares[1].group_pubkey)
        self.assertTrue(schnorr_verify(
            shares[1].group_pubkey, hashlib.sha256(msg).digest(), sig))


if __name__ == "__main__":
    unittest.main()
