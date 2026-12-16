# Offline tests for identity-key rotation integrated into
# the tier operator (tier_operator.py apply_roster_rotation
# over roster_rotation.py): honest rotation then sign/attest
# under the successor roster, between-events guards, mixed
# rosters cross-rejecting, and the durable chain (restart,
# retired secret no longer opening state, save-failure
# rollback, tampered/legacy snapshots).

import copy
import hashlib
import os
import tempfile
import unittest

from prototype.oracle import (operator_state, roster_rotation,
                              threshold_dlc as td, tier_operator)
from prototype.oracle.tests.test_tier_operator import (
    HP_SATS, STEP, TERMS, USER_SATS, Harness)
from prototype.oracle.tests.test_tier_operator_reshare import (
    begin_all, persistent_harness)


def new_secret(tag):
    return hashlib.sha256(f"sfd-rotated-{tag}".encode()).digest()


def rotate(h, operator_id, epoch, tag, apply_to=None):
    """Create a certificate rotating `operator_id` and apply
    it to every operator in `apply_to` (default: all). The
    rotated operator supplies its new secret; nobody else
    sees it. Returns (certificate, new_secret)."""
    secret = new_secret(tag)
    cert = roster_rotation.create_rotation(
        h.ops[operator_id].roster, epoch, operator_id,
        h.secrets[operator_id], secret)
    for i in (h.ops if apply_to is None else apply_to):
        h.ops[i].apply_roster_rotation(
            cert.to_dict(),
            new_identity_secret=(
                secret if i == operator_id else None))
    h.secrets[operator_id] = secret
    return cert, secret


class HonestRotationTest(unittest.TestCase):
    def test_rotate_then_sign_attest_and_rotate_again(self):
        h = Harness()
        key_envs = h._run_dkg("key")
        for op in h.ops.values():
            op.finalize_key()
        tier_pubkey = h.ops[1].tier_pubkey
        genesis_id = h.roster.roster_id
        self.assertEqual({op.roster_epoch for op in h.ops.values()},
                         {0})

        cert, _ = rotate(h, 3, 1, "op3")
        for op in h.ops.values():
            self.assertEqual(op.roster_epoch, 1)
            self.assertEqual(op.roster.roster_id, cert.roster_id)
            self.assertNotEqual(op.roster.roster_id, genesis_id)
            self.assertEqual(op.tier_pubkey, tier_pubkey)
        # An envelope signed under the genesis roster replays
        # into nothing after rotation.
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].receive(copy.deepcopy(key_envs[2]))

        # The successor roster signs and attests a full event;
        # the tier key itself never moved.
        announcements, _ = h.run_event()
        ann = announcements[1]
        self.assertEqual(ann["oracle_pubkey"], tier_pubkey)
        h.sign_announcement([1, 2, 3, 4, 5])
        signed = h.ops[7].aggregate_announcement()
        self.assertEqual(td.verify_signed_announcement(signed), [])
        for op in h.ops.values():
            op.aggregate_announcement()
        h.attest([3, 4, 5, 6, 7])
        secret = h.ops[1].aggregate_attestation()
        self.assertTrue(td.verify_attestation(
            ann, secret, step=STEP, user_sats=USER_SATS,
            hp_sats=HP_SATS))
        for op in h.ops.values():
            op.aggregate_attestation()
            op.close_event()

        # A second rotation, of a different operator, extends
        # the same chain at epoch 2; replaying epoch 1 is
        # refused everywhere.
        cert2, _ = rotate(h, 5, 2, "op5")
        self.assertEqual({op.roster_epoch for op in h.ops.values()},
                         {2})
        self.assertEqual(h.ops[1].roster.roster_id, cert2.roster_id)
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].apply_roster_rotation(cert.to_dict())


class GuardTest(unittest.TestCase):
    def test_refusals_change_nothing(self):
        h = Harness()
        secret3 = new_secret("op3")
        cert = roster_rotation.create_rotation(
            h.roster, 1, 3, h.secrets[3], secret3)
        # Before the tier key is finalized the roster is a
        # genesis pin, not a chain to extend.
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].apply_roster_rotation(cert.to_dict())
        h.run_key_ceremony()

        # Gap epoch, tampered certificate, foreign object.
        gap = roster_rotation.create_rotation(
            h.roster, 2, 3, h.secrets[3], secret3)
        tampered = cert.to_dict()
        tampered["epoch"] = 1
        tampered["sig_old"] = "00" * 64
        for bad in (gap.to_dict(), tampered, {"v": 1}, "cert"):
            with self.assertRaises(tier_operator.TierOperatorError):
                h.ops[1].apply_roster_rotation(bad)
        # Self-rotation without / with the wrong new secret,
        # and another operator's rotation carrying a secret.
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[3].apply_roster_rotation(cert.to_dict())
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[3].apply_roster_rotation(
                cert.to_dict(),
                new_identity_secret=new_secret("wrong"))
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].apply_roster_rotation(
                cert.to_dict(), new_identity_secret=secret3)
        for op in h.ops.values():
            self.assertEqual(op.roster_epoch, 0)
            self.assertEqual(op.roster.roster_id, h.roster.roster_id)

        # During an event and during a resharing: refused.
        h.run_event()
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].apply_roster_rotation(cert.to_dict())
        for op in h.ops.values():
            op.close_event(abandon=True)
        begin_all(h, epoch=1)
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].apply_roster_rotation(cert.to_dict())
        for op in h.ops.values():
            op.abort_reshare()
        # Between events it applies.
        rotate(h, 3, 1, "op3")
        self.assertEqual(h.ops[1].roster_epoch, 1)

    def test_mixed_rosters_cross_reject(self):
        h = Harness()
        h.run_key_ceremony()
        # Partial adoption: 1-4 rotate operator 3, 5-7 do not.
        rotate(h, 3, 1, "op3", apply_to=[1, 2, 3, 4])
        self.assertEqual([h.ops[i].roster_epoch for i in h.ops],
                         [1, 1, 1, 1, 0, 0, 0])
        # The next event's nonce ceremony cannot even start
        # across the roster boundary: sessions bind roster_id.
        nonce_coeffs = {i: [30_000 + 1000 * i + 100 * j + 17
                            for j in range(h.threshold)]
                        for i in h.ops}
        for i, op in h.ops.items():
            op.begin_event(nonce_coeffs=nonce_coeffs[i], **TERMS)
        env = h.ops[1].event_broadcast_commitment()
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[5].receive(copy.deepcopy(env))
        env = h.ops[5].event_broadcast_commitment()
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].receive(copy.deepcopy(env))


class PersistenceTest(unittest.TestCase):
    def test_restart_restores_chain_retired_secret_fails(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        h, paths = persistent_harness(tmp.name)
        h.run_key_ceremony()
        tier_pubkey = h.ops[1].tier_pubkey
        old_secret2 = h.secrets[2]
        cert, secret2 = rotate(h, 2, 1, "op2")
        for i in h.ops:
            h.ops[i].close()
        # The retired identity key no longer opens operator
        # 2's state: it was re-encrypted under the new secret
        # with the successor roster_id in the header.
        with self.assertRaises(operator_state.OperatorStateError):
            tier_operator.TierOperator.restore(paths[2], old_secret2)
        for i in h.ops:
            h.ops[i] = tier_operator.TierOperator.restore(
                paths[i], h.secrets[i])
            self.assertEqual(h.ops[i].roster_epoch, 1)
            self.assertEqual(h.ops[i].roster.roster_id,
                             cert.roster_id)
            self.assertEqual(h.ops[i].tier_pubkey, tier_pubkey)
        # The chain extends after restart, and the restored
        # roster signs an event.
        rotate(h, 6, 2, "op6")
        announcements, _ = h.run_event()
        h.sign_announcement([2, 3, 4, 5, 6])
        signed = h.ops[1].aggregate_announcement()
        self.assertEqual(td.verify_signed_announcement(signed), [])
        self.assertEqual(announcements[1]["oracle_pubkey"],
                         tier_pubkey)
        for op in h.ops.values():
            op.aggregate_announcement()
            op.close()

    def test_save_failure_rolls_back_whole_swap(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        h, paths = persistent_harness(tmp.name)
        h.run_key_ceremony()
        secret2 = new_secret("op2")
        cert = roster_rotation.create_rotation(
            h.roster, 1, 2, h.secrets[2], secret2)
        op = h.ops[2]
        real_save = op._save

        def failing_save():
            raise OSError("simulated durable-save failure")

        op._save = failing_save
        with self.assertRaises(OSError):
            op.apply_roster_rotation(
                cert.to_dict(), new_identity_secret=secret2)
        # Nothing swapped in memory, and the state file still
        # belongs to the old roster/secret binding.
        self.assertEqual(op.roster_epoch, 0)
        self.assertEqual(op.roster.roster_id, h.roster.roster_id)
        op._save = real_save
        op.close()
        restored = tier_operator.TierOperator.restore(
            paths[2], h.secrets[2])
        self.assertEqual(restored.roster_epoch, 0)
        h.ops[2] = restored
        # Retry succeeds once saves work again.
        rotate(h, 2, 1, "op2")
        self.assertEqual(h.ops[2].roster_epoch, 1)
        for other in h.ops.values():
            other.close()

    def test_tampered_chain_fails_load_legacy_restores(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        h, paths = persistent_harness(tmp.name)
        h.run_key_ceremony()

        def rewrite_snapshot(i, mutate):
            header = operator_state.read_header(paths[i])
            state = operator_state.StateFile(
                paths[i], h.secrets[i], header=header)
            try:
                snapshot = state.load()
                original = copy.deepcopy(snapshot)
                mutate(snapshot)
                state.save(snapshot)
            finally:
                state.close()
            return original

        # A pre-rotation (legacy-shape) snapshot restores with
        # its roster as genesis at epoch 0.
        h.ops[1].close()
        rewrite_snapshot(
            1, lambda snap: (snap.pop("genesis_roster"),
                             snap.pop("roster_epoch"),
                             snap.pop("roster_chain")))
        op1 = tier_operator.TierOperator.restore(paths[1],
                                                 h.secrets[1])
        self.assertEqual(op1.roster_epoch, 0)
        h.ops[1] = op1

        rotate(h, 3, 1, "op3")
        h.ops[1].close()
        # Chain epoch disagreeing with the stored epoch, a
        # dropped certificate and a substituted genesis all
        # fail to load rather than restoring a roster the
        # chain does not prove.
        for mutate in (
                lambda snap: snap.update(roster_epoch=0),
                lambda snap: snap.update(roster_chain=[]),
                lambda snap: snap["roster_chain"][0].update(
                    epoch=7),
                lambda snap: snap.update(
                    genesis_roster=snap["roster"])):
            saved = rewrite_snapshot(1, mutate)
            with self.assertRaises(tier_operator.TierOperatorError):
                tier_operator.TierOperator.restore(paths[1],
                                                   h.secrets[1])
            rewrite_snapshot(1, lambda snap: snap.update(saved))
        op1 = tier_operator.TierOperator.restore(paths[1],
                                                 h.secrets[1])
        self.assertEqual(op1.roster_epoch, 1)
        h.ops[1] = op1
        for op in h.ops.values():
            op.close()


if __name__ == "__main__":
    unittest.main()
