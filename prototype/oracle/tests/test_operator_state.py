# Offline tests for operator-state persistence
# (operator_state.py + tier_operator.py state_path/restore):
# encrypted atomic snapshots, burn-before-reveal, and restart
# behaviour -- burned one-shot state stays burned, unfinished
# ceremonies/attempts die instead of resuming.

import copy
import hashlib
import json
import os
import tempfile
import unittest

from prototype.oracle import operator_state, threshold_dlc as td
from prototype.oracle import tier_operator
from prototype.oracle.tests.test_tier_operator import (
    HP_SATS, STEP, TERMS, USER_SATS, Harness, deterministic_coeffs)

HEADER = {"roster_id": "ab" * 32, "operator_id": 1,
          "tier": "normal", "key_epoch": 1}
IDENTITY = hashlib.sha256(b"sfd-operator-state-test").digest()


class StateFileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "op1.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_roundtrip_encrypted_and_locked(self):
        state = operator_state.StateFile(
            self.path, IDENTITY, header=HEADER)
        snapshot = {"v": 1, "secret_share": "deadbeef" * 8}
        state.save(snapshot)
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        with open(self.path, "rb") as fh:
            raw = fh.read()
        self.assertNotIn(b"deadbeef", raw)
        self.assertEqual(state.load(), snapshot)
        # One live operator per state file.
        with self.assertRaises(operator_state.OperatorStateError):
            operator_state.StateFile(
                self.path, IDENTITY, header=HEADER)
        state.close()
        again = operator_state.StateFile(
            self.path, IDENTITY, header=HEADER)
        self.assertEqual(again.load(), snapshot)
        again.close()

    def test_tamper_wrong_identity_mode_and_symlink_refused(self):
        state = operator_state.StateFile(
            self.path, IDENTITY, header=HEADER)
        state.save({"v": 1})
        state.close()
        with open(self.path, "rb") as fh:
            original = fh.read()

        wrong = operator_state.StateFile(
            self.path, hashlib.sha256(b"other").digest(),
            header=HEADER)
        with self.assertRaises(operator_state.OperatorStateError):
            wrong.load()
        wrong.close()

        header = json.loads(original)
        header["tier"] = "stress"  # relabelled header
        with open(self.path, "wb") as fh:
            fh.write(json.dumps(header).encode())
        relabelled = operator_state.StateFile(
            self.path, IDENTITY, header=HEADER)
        with self.assertRaises(operator_state.OperatorStateError):
            relabelled.load()
        relabelled.close()

        header = json.loads(original)
        ciphertext = bytearray(bytes.fromhex(header["ciphertext"]))
        ciphertext[0] ^= 1
        header["ciphertext"] = ciphertext.hex()
        with open(self.path, "wb") as fh:
            fh.write(json.dumps(header).encode())
        tampered = operator_state.StateFile(
            self.path, IDENTITY, header=HEADER)
        with self.assertRaises(operator_state.OperatorStateError):
            tampered.load()
        tampered.close()

        with open(self.path, "wb") as fh:
            fh.write(original)
        os.chmod(self.path, 0o644)
        with self.assertRaises(operator_state.OperatorStateError):
            operator_state.read_header(self.path)
        os.chmod(self.path, 0o600)
        link = os.path.join(self.tmp.name, "link.json")
        os.symlink(self.path, link)
        with self.assertRaises(operator_state.OperatorStateError):
            operator_state.read_header(link)


class PersistentTierOperatorTest(unittest.TestCase):
    def test_restart_keeps_burns_and_kills_unfinished_sessions(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        h = Harness()
        paths = {i: os.path.join(tmp.name, f"op{i}.json")
                 for i in h.ops}
        key_coeffs = deterministic_coeffs(
            h.threshold, td.PARTICIPANTS, 10_000)
        h.ops = {
            i: tier_operator.TierOperator(
                h.roster, i, h.secrets[i], "normal",
                key_coeffs=key_coeffs[i], state_path=paths[i])
            for i in h.ops}

        def crash_restore(i):
            h.ops[i].close()
            h.ops[i] = tier_operator.TierOperator.restore(
                paths[i], h.secrets[i])
            return h.ops[i]

        # A second live operator over one state file, and a
        # fresh constructor over an existing file, both refuse.
        with self.assertRaises(operator_state.OperatorStateError):
            tier_operator.TierOperator.restore(
                paths[1], h.secrets[1])

        h.run_key_ceremony()
        tier_pubkey = h.ops[1].tier_pubkey
        op1 = crash_restore(1)
        self.assertEqual(op1.tier_pubkey, tier_pubkey)
        self.assertEqual(op1.finalize_key()["group_pubkey"],
                         tier_pubkey[2:])  # x-only vs compressed
        with self.assertRaises(tier_operator.TierOperatorError):
            op1.key_broadcast_commitment()

        announcements, _ = h.run_event()
        ann = announcements[1]

        # Crash a signer mid-attempt: the attempt stays used,
        # its nonces die with the process, retry is attempt 2.
        commitment_envs = {}
        for i, op in h.ops.items():
            env = op.open_announcement_signing(
                [1, 2, 3, 4, 5], attempt=1)
            if env is not None:
                commitment_envs[i] = env
        for env in commitment_envs.values():
            h.deliver_broadcast(env)
        crash_restore(3)
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[3].open_announcement_signing(
                [1, 2, 3, 4, 5], attempt=1)
        for i, op in h.ops.items():
            if i != 3:
                op.abort_announcement_signing()
        h.sign_announcement([1, 2, 3, 4, 5], attempt=2)
        for op in h.ops.values():
            signed = op.aggregate_announcement()
        self.assertEqual(td.verify_signed_announcement(signed), [])

        # Attest, then crash a signer after its reveal: the
        # burn survives, the identical envelope is re-issued,
        # a different outcome is refused, and aggregation
        # works after peers re-deliver their envelopes.
        envs = h.attest([1, 2, 3, 4, 5])
        op1 = crash_restore(1)
        self.assertTrue(op1.burned)
        reissued = op1.open_attestation(
            step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
            signer_ids=[1, 2, 3, 4, 5])
        self.assertEqual(reissued, envs[1])
        with self.assertRaises(tier_operator.TierOperatorError):
            op1.open_attestation(
                step=STEP + 1, user_sats=USER_SATS,
                hp_sats=HP_SATS, signer_ids=[1, 2, 3, 4, 5])
        for i in (2, 3, 4, 5):
            op1.receive(copy.deepcopy(envs[i]))
        secret = op1.aggregate_attestation()
        self.assertTrue(td.verify_attestation(
            ann, secret, step=STEP, user_sats=USER_SATS,
            hp_sats=HP_SATS))
        for op in h.ops.values():
            self.assertEqual(op.aggregate_attestation(), secret)
            op.close_event()

        # Wrong identity cannot restore; the right one can, and
        # the used event_id stays used across the restart.
        h.ops[4].close()
        with self.assertRaises(operator_state.OperatorStateError):
            tier_operator.TierOperator.restore(
                paths[4], hashlib.sha256(b"wrong").digest())
        with self.assertRaises(tier_operator.TierOperatorError):
            tier_operator.TierOperator(
                h.roster, 4, h.secrets[4], "normal",
                state_path=paths[4])
        op4 = tier_operator.TierOperator.restore(
            paths[4], h.secrets[4])
        h.ops[4] = op4
        with self.assertRaises(tier_operator.TierOperatorError):
            op4.begin_event(**TERMS)

        # Crash during the next event's nonce DKG: the event
        # comes back dead (not resumable), its id stays used.
        terms2 = dict(TERMS, event_id="sfd-test-2027-01-22",
                      maturity=TERMS["maturity"] + 2_678_400)
        nonce_coeffs = deterministic_coeffs(
            h.threshold, td.PARTICIPANTS, 30_000)
        for i, op in h.ops.items():
            op.begin_event(nonce_coeffs=nonce_coeffs[i], **terms2)
        op2 = crash_restore(2)
        with self.assertRaises(tier_operator.TierOperatorError):
            op2.event_broadcast_commitment()
        with self.assertRaises(tier_operator.TierOperatorError):
            op2.finalize_event()
        op2.close_event(abandon=True)
        with self.assertRaises(tier_operator.TierOperatorError):
            op2.begin_event(**terms2)
        for op in h.ops.values():
            op.close()


if __name__ == "__main__":
    unittest.main()
