# Offline tests for proactive share resharing integrated into
# the tier operator (tier_operator.py begin_reshare /
# reshare_* / finalize_reshare over reshare_transport.py):
# honest refresh then sign/attest under the new shares, group
# key unchanged, mixed old/new sharings fail, abort and restart
# leave the old sharing in force with the epoch consumed.

import copy
import os
import tempfile
import unittest

from prototype.oracle import (operator_state, reshare_transport,
                              threshold_dlc as td, tier_operator)
from prototype.oracle.tests.test_tier_operator import (
    HP_SATS, STEP, TERMS, USER_SATS, Harness, deterministic_coeffs)

ORACLE_SET_ID = "ab" * 32


def delta_coeffs(threshold):
    return {d: [0] + [10 * d + j + 3 for j in range(1, threshold)]
            for d in range(1, td.PARTICIPANTS + 1)}


def begin_all(h, epoch, oracle_set_id=ORACLE_SET_ID):
    deltas = delta_coeffs(h.threshold)
    for i, op in h.ops.items():
        op.begin_reshare(epoch=epoch, oracle_set_id=oracle_set_id,
                         coeffs=deltas[i])


def run_reshare_phases(h, commitment_hooks=None):
    """Drive the open resharing through all four phases.
    Returns the commitment envelopes (for replay checks)."""
    commitment_hooks = commitment_hooks or {}
    envs = {i: op.reshare_broadcast_commitment(
        **commitment_hooks.get(i, {})) for i, op in h.ops.items()}
    for env in envs.values():
        h.deliver_broadcast(env)
    for op in h.ops.values():
        op.reshare_close_commitment_phase()
    for op in h.ops.values():
        for recipient, env in op.reshare_send_shares():
            h.ops[recipient].receive(copy.deepcopy(env))
    for op in h.ops.values():
        for env in op.reshare_close_share_phase():
            h.deliver_broadcast(env)
    for op in h.ops.values():
        op.reshare_close_complaint_phase()
    for op in h.ops.values():
        for env in op.reshare_respond_to_complaints():
            h.deliver_broadcast(env)
    for op in h.ops.values():
        op.reshare_close_response_phase()
    return envs


def run_reshare(h, epoch, commitment_hooks=None):
    begin_all(h, epoch)
    envs = run_reshare_phases(h, commitment_hooks)
    transcripts = {i: op.finalize_reshare()
                   for i, op in h.ops.items()}
    return transcripts, envs


def persistent_harness(tmp):
    h = Harness()
    paths = {i: os.path.join(tmp, f"op{i}.json") for i in h.ops}
    key_coeffs = deterministic_coeffs(
        h.threshold, td.PARTICIPANTS, 10_000)
    h.ops = {
        i: tier_operator.TierOperator(
            h.roster, i, h.secrets[i], "normal",
            key_coeffs=key_coeffs[i], state_path=paths[i])
        for i in h.ops}
    return h, paths


def crash_restore(h, paths, i):
    h.ops[i].close()
    h.ops[i] = tier_operator.TierOperator.restore(
        paths[i], h.secrets[i])
    return h.ops[i]


class HonestReshareTest(unittest.TestCase):
    def test_refresh_then_sign_attest_and_second_epoch(self):
        h = Harness()
        h.run_key_ceremony()
        tier_pubkey = h.ops[1].tier_pubkey
        old_secrets = {i: op._key_share._secret_share
                       for i, op in h.ops.items()}
        old_verification = dict(h.ops[1]._key_verification)
        self.assertEqual({op.sharing_epoch for op in h.ops.values()},
                         {0})

        begin_all(h, epoch=1)
        # Finalize before the phases close is a phase-order
        # mistake, not an abort: the run stays open.
        with self.assertRaises(
                reshare_transport.ReshareTransportError):
            h.ops[1].finalize_reshare()
        commitment_envs = run_reshare_phases(h)
        transcripts = {i: op.finalize_reshare()
                       for i, op in h.ops.items()}
        for i, op in h.ops.items():
            self.assertEqual(op.sharing_epoch, 1)
            self.assertEqual(op.tier_pubkey, tier_pubkey)
            self.assertNotEqual(op._key_share._secret_share,
                                old_secrets[i])
            self.assertEqual(transcripts[i]["epoch"], 1)
            self.assertEqual(transcripts[i]["oracle_set_id"],
                             ORACLE_SET_ID)
            self.assertEqual(transcripts[i]["group_pubkey"],
                             tier_pubkey[2:])
            self.assertEqual(transcripts[i]["qualified"],
                             list(range(1, td.PARTICIPANTS + 1)))
            # Finalize is idempotent, and the dead epoch's
            # envelopes replay into nothing.
            self.assertEqual(op.finalize_reshare(), transcripts[i])
        self.assertNotEqual(h.ops[1]._key_verification,
                            old_verification)
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].receive(copy.deepcopy(commitment_envs[2]))

        # The refreshed shares sign and attest a full event.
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

        # A second refresh, under a higher epoch, from the new
        # sharing; epoch 1 envelopes stay dead inside it.
        epoch1_secrets = {i: op._key_share._secret_share
                          for i, op in h.ops.items()}
        begin_all(h, epoch=2)
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].receive(copy.deepcopy(commitment_envs[2]))
        run_reshare_phases(h)
        for i, op in h.ops.items():
            transcript = op.finalize_reshare()
            self.assertEqual(transcript["epoch"], 2)
            self.assertEqual(op.sharing_epoch, 2)
            self.assertEqual(op.tier_pubkey, tier_pubkey)
            self.assertNotEqual(op._key_share._secret_share,
                                epoch1_secrets[i])

    def test_finalize_save_failure_rolls_back_and_retries(self):
        h = Harness()
        h.run_key_ceremony()
        old_secret = h.ops[1]._key_share._secret_share
        begin_all(h, epoch=1)
        run_reshare_phases(h)
        op = h.ops[1]
        real_save = op._save

        def failing_save():
            raise OSError("simulated durable-save failure")

        op._save = failing_save
        with self.assertRaises(OSError):
            op.finalize_reshare()
        # Nothing swapped: old sharing in force, run still open.
        self.assertEqual(op.sharing_epoch, 0)
        self.assertEqual(op._key_share._secret_share, old_secret)
        op._save = real_save
        transcript = op.finalize_reshare()
        self.assertEqual(transcript["epoch"], 1)
        self.assertEqual(op.sharing_epoch, 1)
        self.assertNotEqual(op._key_share._secret_share, old_secret)
        for other in h.ops.values():
            if other is not op:
                other.abort_reshare()


class GuardTest(unittest.TestCase):
    def test_refusals_and_epoch_consumption(self):
        h = Harness()
        # No finalized key yet, and no resharing open.
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].begin_reshare(epoch=1,
                                   oracle_set_id=ORACLE_SET_ID)
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].reshare_broadcast_commitment()
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].finalize_reshare()
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].abort_reshare()

        h.run_key_ceremony()
        # Caller-input refusals do not consume the epoch.
        for bad in ({"epoch": 0, "oracle_set_id": ORACLE_SET_ID},
                    {"epoch": True, "oracle_set_id": ORACLE_SET_ID},
                    {"epoch": 1, "oracle_set_id": "not-hex"},
                    {"epoch": 1, "oracle_set_id": ORACLE_SET_ID,
                     "coeffs": [1] * h.threshold}):
            with self.assertRaises(tier_operator.TierOperatorError):
                h.ops[1].begin_reshare(**bad)
        deltas = delta_coeffs(h.threshold)
        h.ops[1].begin_reshare(epoch=1, oracle_set_id=ORACLE_SET_ID,
                               coeffs=deltas[1])
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].begin_reshare(epoch=2,
                                   oracle_set_id=ORACLE_SET_ID)
        # An event cannot capture a sharing that is about to swap.
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].begin_event(**TERMS)
        h.ops[1].abort_reshare()
        self.assertEqual(h.ops[1].sharing_epoch, 0)
        # The aborted epoch is consumed, forever.
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].begin_reshare(epoch=1,
                                   oracle_set_id=ORACLE_SET_ID)
        h.ops[1].begin_reshare(epoch=2, oracle_set_id=ORACLE_SET_ID,
                               coeffs=deltas[1])
        h.ops[1].abort_reshare()

    def test_reshare_refused_while_event_active(self):
        h = Harness()
        h.run_key_ceremony()
        h.run_event()
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].begin_reshare(epoch=1,
                                   oracle_set_id=ORACLE_SET_ID)
        for op in h.ops.values():
            op.close_event(abandon=True)
        # Between events it opens again.
        begin_all(h, epoch=1)
        for op in h.ops.values():
            op.abort_reshare()


class AbortAndMixedTest(unittest.TestCase):
    def test_too_many_disqualifications_aborts_old_sharing_usable(self):
        h = Harness()
        h.run_key_ceremony()
        old_secrets = {i: op._key_share._secret_share
                       for i, op in h.ops.items()}
        # Three all-zero delta polynomials: dealers 5, 6, 7 are
        # disqualified publicly, leaving 4 qualified < threshold
        # 5, so the refresh must abort with the old sharing in
        # force (a smaller qualified set could be all-corrupt).
        hooks = {d: {"commitment_override": [None] * h.threshold}
                 for d in (5, 6, 7)}
        begin_all(h, epoch=1)
        run_reshare_phases(h, hooks)
        for i, op in h.ops.items():
            with self.assertRaises(
                    reshare_transport.ReshareTransportError):
                op.finalize_reshare()
            self.assertEqual(op.sharing_epoch, 0)
            self.assertEqual(op._key_share._secret_share,
                             old_secrets[i])
        # The epoch is consumed; the old shares still sign and
        # attest a full event.
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].begin_reshare(epoch=1,
                                   oracle_set_id=ORACLE_SET_ID)
        announcements, _ = h.run_event()
        h.sign_announcement([1, 2, 3, 4, 5])
        signed = h.ops[7].aggregate_announcement()
        self.assertEqual(td.verify_signed_announcement(signed), [])
        for op in h.ops.values():
            op.aggregate_announcement()
        h.attest([1, 2, 3, 4, 5])
        secret = h.ops[7].aggregate_attestation()
        self.assertTrue(td.verify_attestation(
            announcements[1], secret, step=STEP,
            user_sats=USER_SATS, hp_sats=HP_SATS))

    def test_mixed_old_new_sharing_fails_to_sign(self):
        h = Harness()
        h.run_key_ceremony()
        begin_all(h, epoch=1)
        run_reshare_phases(h)
        # Partial switch: 1-4 finalize the new sharing, 5-7
        # abort and keep the old one.
        for i in (1, 2, 3, 4):
            h.ops[i].finalize_reshare()
        for i in (5, 6, 7):
            h.ops[i].abort_reshare()
        self.assertEqual([h.ops[i].sharing_epoch for i in h.ops],
                         [1, 1, 1, 1, 0, 0, 0])
        # No routine resharing reunifies a mixed set: the two
        # sharings pin different verification shares, so their
        # sessions differ and envelopes cross-reject. Recovery
        # from a partial switch is an emergency re-DKG, not a
        # refresh.
        begin_all(h, epoch=2)
        env = h.ops[1].reshare_broadcast_commitment()
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[5].receive(copy.deepcopy(env))
        for op in h.ops.values():
            op.abort_reshare()
        # The event itself agrees (same group key, same nonce
        # ceremony), but a signer set mixing sharings cannot
        # aggregate a valid announcement signature.
        h.run_event()
        h.sign_announcement([1, 2, 3, 4, 5])
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].aggregate_announcement()
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[7].aggregate_announcement()


class PersistenceTest(unittest.TestCase):
    def test_restart_after_finalize_restores_new_sharing(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        h, paths = persistent_harness(tmp.name)
        h.run_key_ceremony()
        tier_pubkey = h.ops[1].tier_pubkey
        run_reshare(h, epoch=1)
        new_secrets = {i: op._key_share._secret_share
                       for i, op in h.ops.items()}
        for i in h.ops:
            op = crash_restore(h, paths, i)
            self.assertEqual(op.sharing_epoch, 1)
            self.assertEqual(op.tier_pubkey, tier_pubkey)
            self.assertEqual(op._key_share._secret_share,
                             new_secrets[i])
            with self.assertRaises(tier_operator.TierOperatorError):
                op.begin_reshare(epoch=1,
                                 oracle_set_id=ORACLE_SET_ID)
        # The restored sharing signs and attests.
        announcements, _ = h.run_event()
        h.sign_announcement([2, 3, 4, 5, 6])
        signed = h.ops[1].aggregate_announcement()
        self.assertEqual(td.verify_signed_announcement(signed), [])
        for op in h.ops.values():
            op.aggregate_announcement()
            op.close()

    def test_restart_mid_reshare_aborts_cleanly_epoch_consumed(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        h, paths = persistent_harness(tmp.name)
        h.run_key_ceremony()
        old_secret = h.ops[1]._key_share._secret_share
        begin_all(h, epoch=1)
        envs = {i: op.reshare_broadcast_commitment()
                for i, op in h.ops.items()}
        for env in envs.values():
            h.deliver_broadcast(env)
        # Crash operator 1 mid-refresh: the unfinished resharing
        # does not resume, the old sharing is in force, and the
        # epoch stays consumed.
        op1 = crash_restore(h, paths, 1)
        self.assertEqual(op1.sharing_epoch, 0)
        self.assertEqual(op1._key_share._secret_share, old_secret)
        with self.assertRaises(tier_operator.TierOperatorError):
            op1.receive(copy.deepcopy(envs[2]))
        with self.assertRaises(tier_operator.TierOperatorError):
            op1.begin_reshare(epoch=1, oracle_set_id=ORACLE_SET_ID)
        deltas = delta_coeffs(h.threshold)
        op1.begin_reshare(epoch=2, oracle_set_id=ORACLE_SET_ID,
                          coeffs=deltas[1])
        op1.abort_reshare()
        for i, op in h.ops.items():
            if i != 1:
                op.abort_reshare()
            op.close()

    def test_inconsistent_snapshot_fails_load_legacy_restores(self):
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

        # A pre-resharing (legacy-shape) snapshot restores as
        # the original DKG sharing.
        h.ops[1].close()
        original = rewrite_snapshot(
            1, lambda snap: (snap.pop("sharing_epoch"),
                             snap.pop("used_reshare_epochs")))
        op1 = tier_operator.TierOperator.restore(paths[1],
                                                 h.secrets[1])
        self.assertEqual(op1.sharing_epoch, 0)
        h.ops[1] = op1

        run_reshare(h, epoch=1)
        h.ops[1].close()
        # Sharing epoch disagreeing with the transcript, and a
        # used-epoch list that does not contain it, both fail
        # to load rather than restoring a mixed sharing.
        for mutate in (
                lambda snap: snap.update(sharing_epoch=99),
                lambda snap: snap.update(used_reshare_epochs=[]),
                lambda snap: snap["key"]["transcript"].update(
                    epoch=7)):
            saved = rewrite_snapshot(1, mutate)
            with self.assertRaises(tier_operator.TierOperatorError):
                tier_operator.TierOperator.restore(paths[1],
                                                   h.secrets[1])
            rewrite_snapshot(1, lambda snap: snap.update(saved))
        op1 = tier_operator.TierOperator.restore(paths[1],
                                                 h.secrets[1])
        self.assertEqual(op1.sharing_epoch, 1)
        h.ops[1] = op1
        for op in h.ops.values():
            op.close()


class StressReshareTest(unittest.TestCase):
    def test_stress_tier_refresh_keeps_group_key(self):
        h = Harness(tier="stress")
        h.run_key_ceremony()
        tier_pubkey = h.ops[1].tier_pubkey
        transcripts, _ = run_reshare(h, epoch=1)
        for i, op in h.ops.items():
            self.assertEqual(op.sharing_epoch, 1)
            self.assertEqual(op.tier_pubkey, tier_pubkey)
            self.assertEqual(transcripts[i]["qualified"],
                             list(range(1, td.PARTICIPANTS + 1)))
        announcements, _ = h.run_event()
        h.sign_announcement([1, 2, 3, 4, 5, 6])
        signed = h.ops[7].aggregate_announcement()
        self.assertEqual(td.verify_signed_announcement(signed), [])
        self.assertEqual(announcements[1]["oracle_pubkey"],
                         tier_pubkey)


if __name__ == "__main__":
    unittest.main()
