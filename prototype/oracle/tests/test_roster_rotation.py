import copy
import hashlib
import unittest

from prototype.oracle import roster_rotation, transport
from prototype.oracle.bip340 import pubkey_from_secret, schnorr_sign
from prototype.oracle.roster_rotation import (
    RosterRotationError,
    RotationCertificate,
    create_rotation,
    verify_rotation_chain,
)

SECRETS = {i: hashlib.sha256(f"sfd-operator-{i}".encode()).digest()
           for i in range(1, 8)}
NEW_SECRETS = {
    i: hashlib.sha256(f"sfd-operator-{i}-rotated".encode()).digest()
    for i in range(1, 8)}
NEWER_SECRETS = {
    i: hashlib.sha256(f"sfd-operator-{i}-rotated-2".encode()).digest()
    for i in range(1, 8)}
GENESIS = transport.Roster(
    {i: pubkey_from_secret(s) for i, s in SECRETS.items()})


def rotate(roster=GENESIS, epoch=1, operator=1,
           old=None, new=None):
    return create_rotation(
        roster, epoch, operator,
        SECRETS[operator] if old is None else old,
        NEW_SECRETS[operator] if new is None else new)


def craft(predecessor, epoch, operator, old_secret, new_secret,
          successor, prev_roster_id=None):
    """A correctly dual-signed certificate over a caller-chosen
    successor mapping, for shapes create_rotation refuses to
    mint (two keys changed, membership change, aliasing)."""
    try:
        roster_id = transport.Roster(successor).roster_id
    except transport.TransportError:
        # Unbuildable successor (e.g. aliased keys): sign over a
        # placeholder id; strict load must refuse it anyway.
        roster_id = "00" * 32
    fields = {
        "v": 1,
        "prev_roster_id": prev_roster_id or predecessor.roster_id,
        "epoch": epoch,
        "operator_id": operator,
        "old_pubkey": pubkey_from_secret(old_secret).hex(),
        "new_pubkey": pubkey_from_secret(new_secret).hex(),
        "roster": {str(k): v.hex()
                   for k, v in sorted(successor.items())},
        "roster_id": roster_id,
        "sig_old": None,
        "sig_new": None,
    }
    fields["sig_old"] = schnorr_sign(
        old_secret, roster_rotation._digest(fields, "OLD")).hex()
    fields["sig_new"] = schnorr_sign(
        new_secret, roster_rotation._digest(fields, "NEW")).hex()
    return fields


class RosterRotationTest(unittest.TestCase):
    def test_single_rotation_happy_path(self):
        cert = rotate()
        successor = cert.verify_against(GENESIS)
        self.assertNotEqual(successor.roster_id, GENESIS.roster_id)
        self.assertEqual(cert.roster_id, successor.roster_id)
        self.assertEqual(cert.prev_roster_id, GENESIS.roster_id)
        self.assertEqual(successor.pubkeys[1],
                         pubkey_from_secret(NEW_SECRETS[1]))
        for oid in range(2, 8):
            self.assertEqual(successor.pubkeys[oid],
                             GENESIS.pubkeys[oid])
        # Round-trip through storage re-verifies on load.
        loaded = RotationCertificate.from_dict(
            copy.deepcopy(cert.to_dict()))
        self.assertEqual(
            loaded.verify_against(GENESIS).roster_id,
            successor.roster_id)

    def test_chained_rotations_two_operators_and_same_twice(self):
        first = rotate(epoch=1, operator=1)
        roster1 = first.verify_against(GENESIS)
        second = create_rotation(roster1, 2, 2, SECRETS[2],
                                 NEW_SECRETS[2])
        roster2 = second.verify_against(roster1)
        # Same operator again: old key is now the rotated key.
        third = create_rotation(roster2, 3, 1, NEW_SECRETS[1],
                                NEWER_SECRETS[1])
        final = verify_rotation_chain(
            GENESIS, [first.to_dict(), second, third.to_dict()])
        self.assertEqual(final.pubkeys[1],
                         pubkey_from_secret(NEWER_SECRETS[1]))
        self.assertEqual(final.pubkeys[2],
                         pubkey_from_secret(NEW_SECRETS[2]))
        self.assertEqual(final.roster_id,
                         third.verify_against(roster2).roster_id)

    def test_empty_chain_returns_genesis(self):
        self.assertIs(verify_rotation_chain(GENESIS, []), GENESIS)

    def test_old_roster_sessions_cross_reject_after_rotation(self):
        successor = rotate().verify_against(GENESIS)
        old_session = transport.session_id(GENESIS, "frost-sign",
                                           b"set-1")
        new_session = transport.session_id(successor, "frost-sign",
                                           b"set-1")
        self.assertNotEqual(old_session, new_session)
        env = transport.Sender(
            GENESIS, old_session, 2, SECRETS[2]).send(
                "sign_share", 3, b"share")
        # Operator 3 on the successor roster refuses the
        # old-roster envelope instead of interoperating.
        with self.assertRaises(transport.TransportError):
            transport.Inbox(successor, new_session, 3,
                            SECRETS[3]).receive(env)
        # The rotated operator's old secret no longer matches
        # its roster entry; the new secret does.
        with self.assertRaises(transport.TransportError):
            transport.Sender(successor, new_session, 1, SECRETS[1])
        transport.Sender(successor, new_session, 1, NEW_SECRETS[1])

    def test_forged_old_and_new_signatures_refused(self):
        cert = rotate().to_dict()
        # Old signature made by another operator's key.
        forged = copy.deepcopy(cert)
        forged["sig_old"] = schnorr_sign(
            SECRETS[2],
            roster_rotation._digest(forged, "OLD")).hex()
        with self.assertRaises(RosterRotationError):
            RotationCertificate.from_dict(forged)
        # New signature not by the new key: no proof of
        # possession, so the rotation onto that key fails.
        forged = copy.deepcopy(cert)
        forged["sig_new"] = schnorr_sign(
            SECRETS[1],
            roster_rotation._digest(forged, "NEW")).hex()
        with self.assertRaises(RosterRotationError):
            RotationCertificate.from_dict(forged)
        # Signatures swapped between roles fail too (role tags).
        forged = copy.deepcopy(cert)
        forged["sig_old"], forged["sig_new"] = \
            forged["sig_new"], forged["sig_old"]
        with self.assertRaises(RosterRotationError):
            RotationCertificate.from_dict(forged)

    def test_tampered_field_after_signing_refused(self):
        cert = rotate().to_dict()
        for field, value in (("epoch", 2), ("operator_id", 2),
                             ("prev_roster_id", "11" * 32)):
            tampered = copy.deepcopy(cert)
            tampered[field] = value
            with self.assertRaises(RosterRotationError, msg=field):
                RotationCertificate.from_dict(tampered)
        # Tampering a successor key breaks roster_id/signature.
        tampered = copy.deepcopy(cert)
        tampered["roster"]["3"] = pubkey_from_secret(
            NEW_SECRETS[3]).hex()
        with self.assertRaises(RosterRotationError):
            RotationCertificate.from_dict(tampered)
        # Stored roster_id is never trusted.
        tampered = copy.deepcopy(cert)
        tampered["roster_id"] = "22" * 32
        with self.assertRaises(RosterRotationError):
            RotationCertificate.from_dict(tampered)

    def test_successor_differing_in_two_keys_refused(self):
        successor = dict(GENESIS.pubkeys)
        successor[1] = pubkey_from_secret(NEW_SECRETS[1])
        successor[2] = pubkey_from_secret(NEW_SECRETS[2])
        fields = craft(GENESIS, 1, 1, SECRETS[1], NEW_SECRETS[1],
                       successor)
        cert = RotationCertificate.from_dict(fields)
        with self.assertRaises(RosterRotationError):
            cert.verify_against(GENESIS)

    def test_successor_changing_wrong_operator_refused(self):
        successor = dict(GENESIS.pubkeys)
        successor[2] = pubkey_from_secret(NEW_SECRETS[1])
        fields = craft(GENESIS, 1, 1, SECRETS[1], NEW_SECRETS[1],
                       successor)
        # Successor does not carry the new key at operator 1.
        with self.assertRaises(RosterRotationError):
            RotationCertificate.from_dict(fields)

    def test_added_or_removed_operator_refused(self):
        added = dict(GENESIS.pubkeys)
        added[1] = pubkey_from_secret(NEW_SECRETS[1])
        added[8] = pubkey_from_secret(NEW_SECRETS[2])
        cert = RotationCertificate.from_dict(
            craft(GENESIS, 1, 1, SECRETS[1], NEW_SECRETS[1],
                  added))
        with self.assertRaises(RosterRotationError):
            cert.verify_against(GENESIS)
        removed = dict(GENESIS.pubkeys)
        removed[1] = pubkey_from_secret(NEW_SECRETS[1])
        del removed[7]
        cert = RotationCertificate.from_dict(
            craft(GENESIS, 1, 1, SECRETS[1], NEW_SECRETS[1],
                  removed))
        with self.assertRaises(RosterRotationError):
            cert.verify_against(GENESIS)

    def test_new_equals_old_refused(self):
        with self.assertRaises(RosterRotationError):
            rotate(new=SECRETS[1])
        fields = craft(GENESIS, 1, 1, SECRETS[1], SECRETS[1],
                       dict(GENESIS.pubkeys))
        with self.assertRaises(RosterRotationError):
            RotationCertificate.from_dict(fields)

    def test_new_key_aliasing_another_operator_refused(self):
        # Rotating onto operator 2's existing key.
        with self.assertRaises(RosterRotationError):
            rotate(new=SECRETS[2])
        successor = dict(GENESIS.pubkeys)
        successor[1] = GENESIS.pubkeys[2]
        fields = craft(GENESIS, 1, 1, SECRETS[1], SECRETS[2],
                       successor)
        with self.assertRaises(RosterRotationError):
            RotationCertificate.from_dict(fields)

    def test_wrong_old_secret_refused_at_create(self):
        with self.assertRaises(RosterRotationError):
            rotate(old=SECRETS[2])
        with self.assertRaises(RosterRotationError):
            rotate(operator=9, old=SECRETS[1], new=NEW_SECRETS[1])

    def test_epoch_gap_replay_and_reorder_refused(self):
        first = rotate(epoch=1, operator=1)
        roster1 = first.verify_against(GENESIS)
        second = create_rotation(roster1, 2, 2, SECRETS[2],
                                 NEW_SECRETS[2])
        with self.assertRaises(RosterRotationError):
            verify_rotation_chain(GENESIS, [second])  # gap
        with self.assertRaises(RosterRotationError):
            verify_rotation_chain(GENESIS, [first, first])  # replay
        with self.assertRaises(RosterRotationError):
            verify_rotation_chain(GENESIS, [second, first])  # reorder
        # A first certificate minted at epoch 2 cannot open a chain.
        late = rotate(epoch=2, operator=1)
        with self.assertRaises(RosterRotationError):
            verify_rotation_chain(GENESIS, [late])

    def test_replay_against_later_roster_refused(self):
        first = rotate(epoch=1, operator=1)
        roster1 = first.verify_against(GENESIS)
        # Same certificate against its own successor: prev link
        # and old key both no longer match.
        with self.assertRaises(RosterRotationError):
            first.verify_against(roster1)
        # Certificate for a foreign genesis with same operator.
        foreign = transport.Roster(
            {i: pubkey_from_secret(NEW_SECRETS[i])
             for i in range(1, 8)})
        with self.assertRaises(RosterRotationError):
            first.verify_against(foreign)

    def test_prev_link_mismatch_refused(self):
        successor = dict(GENESIS.pubkeys)
        successor[1] = pubkey_from_secret(NEW_SECRETS[1])
        fields = craft(GENESIS, 1, 1, SECRETS[1], NEW_SECRETS[1],
                       successor, prev_roster_id="33" * 32)
        cert = RotationCertificate.from_dict(fields)
        with self.assertRaises(RosterRotationError):
            cert.verify_against(GENESIS)

    def test_strict_shape_rejections(self):
        cert = rotate().to_dict()
        cases = []
        extra = copy.deepcopy(cert)
        extra["note"] = "hi"
        cases.append(extra)
        missing = copy.deepcopy(cert)
        del missing["sig_new"]
        cases.append(missing)
        for field, value in (
                ("v", 2), ("v", True), ("epoch", 0),
                ("epoch", True), ("epoch", "1"),
                ("operator_id", True), ("operator_id", 0),
                ("old_pubkey", cert["old_pubkey"].upper()),
                ("new_pubkey", cert["new_pubkey"][:62]),
                ("sig_old", cert["sig_old"][:126]),
                ("prev_roster_id", "zz" * 32),
                ("roster", [1, 2])):
            bad = copy.deepcopy(cert)
            bad[field] = value
            cases.append(bad)
        bad_key = copy.deepcopy(cert)
        bad_key["roster"]["01"] = bad_key["roster"].pop("1")
        cases.append(bad_key)
        for bad in cases:
            with self.assertRaises(RosterRotationError):
                RotationCertificate.from_dict(bad)
        with self.assertRaises(RosterRotationError):
            RotationCertificate.from_dict([cert])
        with self.assertRaises(RosterRotationError):
            verify_rotation_chain(GENESIS, "not-a-list")
        with self.assertRaises(RosterRotationError):
            verify_rotation_chain(GENESIS, [42])

    def test_mutated_certificate_object_reverified(self):
        cert = rotate()
        cert._fields["epoch"] = 9
        with self.assertRaises(RosterRotationError):
            cert.verify_against(GENESIS)


if __name__ == "__main__":
    unittest.main()
