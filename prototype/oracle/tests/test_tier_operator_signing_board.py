# Offline tests for the bulletin board wired into the tier
# operator's announcement-signing and attestation broadcasts
# (tier_operator.py board_factory over bulletin_board.py):
# full signing + attestation over one shared board per
# session, unposted and divergent broadcasts, squatted and
# conflicting pre-posted slots aborting only that broadcast,
# factory refusals consuming no attempt/binding, the
# boardless (None) path, and restore never asking the
# factory (the first attestation re-open reattaches a board
# and re-posts the identical reveal idempotently).

import copy
import os
import tempfile
import unittest

from prototype.oracle import (bulletin_board, threshold_dlc as td,
                              tier_operator, transport)
from prototype.oracle.tests.test_tier_operator import (
    HP_SATS, STEP, USER_SATS)
from prototype.oracle.tests.test_tier_operator_board import BoardHarness

SIGNERS = [1, 2, 3, 4, 5]


def board_of(h, op):
    """The shared board for the session `op` currently runs."""
    event = op._event
    session = None
    if event["signing"] is not None:
        session = event["signing"]["channel"].session
    elif event["attestation"] is not None:
        session = event["attestation"]["channel"].session
    return h.boards.boards[session]


def open_signing(h, signer_ids=SIGNERS, attempt=1):
    envs = {}
    for i, op in h.ops.items():
        env = op.open_announcement_signing(signer_ids, attempt=attempt)
        if env is not None:
            envs[i] = env
    return envs


def deliver_all(h, envs):
    for env in envs.values():
        h.deliver_broadcast(env)


def share_all(h, signer_ids=SIGNERS):
    envs = {i: h.ops[i].announcement_share_envelope()
            for i in signer_ids}
    deliver_all(h, envs)
    return envs


def attest_envs(h, signer_ids=SIGNERS):
    envs = {}
    for i, op in h.ops.items():
        env = op.open_attestation(
            step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
            signer_ids=signer_ids)
        if env is not None:
            envs[i] = env
    return envs


class SigningAttestationBoardTest(unittest.TestCase):
    def test_full_signing_and_attestation_over_board(self):
        h = BoardHarness()
        announcements = h.ready()
        ann = announcements[1]
        h.boards.calls.clear()

        # Announcement signing over one shared board: one
        # factory call per operator (signers and observers),
        # all for the one signing session; commitment and
        # share slots hold exactly the envelope payloads --
        # material already broadcast in plaintext to all.
        commitment_envs = open_signing(h)
        self.assertEqual(len(h.boards.calls), td.PARTICIPANTS)
        self.assertEqual(len(set(h.boards.sessions())), 1)
        signing_board = board_of(h, h.ops[1])
        deliver_all(h, commitment_envs)
        share_envs = share_all(h)
        self.assertEqual(
            {e["slot"] for e in signing_board.entries()},
            {f"sign_commitment:{i}" for i in SIGNERS}
            | {f"announcement_share:{i}" for i in SIGNERS})
        for i in SIGNERS:
            for kind, env in (("sign_commitment", commitment_envs[i]),
                              ("announcement_share", share_envs[i])):
                entry = signing_board.get(f"{kind}:{i}")
                self.assertEqual(entry["author"], i)
                self.assertEqual(entry["payload"], env["payload"])
        signed = h.ops[7].aggregate_announcement()
        self.assertEqual(td.verify_signed_announcement(signed), [])
        for op in h.ops.values():
            self.assertEqual(op.aggregate_announcement(), signed)

        # Attestation over its own session board, a different
        # signer set: again one factory call per operator.
        h.boards.calls.clear()
        envs = attest_envs(h, [3, 4, 5, 6, 7])
        self.assertEqual(len(h.boards.calls), td.PARTICIPANTS)
        self.assertEqual(len(set(h.boards.sessions())), 1)
        attest_board = board_of(h, h.ops[1])
        self.assertIsNot(attest_board, signing_board)
        deliver_all(h, envs)
        self.assertEqual(
            {e["slot"] for e in attest_board.entries()},
            {f"attest_share:{i}" for i in [3, 4, 5, 6, 7]})
        for i, env in envs.items():
            entry = attest_board.get(f"attest_share:{i}")
            self.assertEqual(entry["author"], i)
            # The posted payload is the broadcast payload: the
            # attestation share z is revealed to all operators
            # by design, so posting discloses nothing wider.
            self.assertEqual(entry["payload"], env["payload"])
        secret = h.ops[1].aggregate_attestation()
        self.assertTrue(td.verify_attestation(
            ann, secret, step=STEP, user_sats=USER_SATS,
            hp_sats=HP_SATS))
        for op in h.ops.values():
            self.assertEqual(op.aggregate_attestation(), secret)

        # Re-issue of the identical reveal: same envelope
        # bytes, idempotent re-post (board does not grow), and
        # the factory is not asked again for this session.
        calls = len(h.boards.calls)
        entries = len(attest_board)
        reissued = h.ops[3].open_attestation(
            step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
            signer_ids=[3, 4, 5, 6, 7])
        self.assertEqual(reissued, envs[3])
        self.assertEqual(len(attest_board), entries)
        self.assertEqual(len(h.boards.calls), calls)

        # No private share material was ever posted: every
        # entry on every board is a broadcast round.
        for board in h.boards.boards.values():
            for entry in board.entries():
                self.assertFalse(
                    entry["slot"].startswith(
                        ("dkg_share", "reshare_share")),
                    entry["slot"])

    def test_unposted_commitment_and_divergent_share(self):
        h = BoardHarness()
        h.ready()
        # Signer 5 opens boardless (factory returns None for
        # its ask only): its commitment is never posted, so
        # board holders do not record it -- missing, not
        # poisoned -- while boardless signer 5 accepts theirs.
        envs = {}
        for i, op in h.ops.items():
            h.boards.mode = "none" if i == 5 else "shared"
            env = op.open_announcement_signing(SIGNERS, attempt=1)
            if env is not None:
                envs[i] = env
        h.boards.mode = "shared"
        for env in envs.values():
            results = h.deliver_broadcast(env)
            if env["sender"] == 5:
                self.assertEqual(
                    {r["status"] for r in results.values()},
                    {"unposted"})
        self.assertNotIn(5, h.ops[7]._event["signing"]["commitments"])
        self.assertEqual(h.ops[7]._event["signing"]["poisoned"], {})
        self.assertIn(1, h.ops[5]._event["signing"]["commitments"])
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[1].announcement_share_envelope()
        self.assertIn("missing from signers [5]", str(ctx.exception))
        for op in h.ops.values():
            op.abort_announcement_signing()

        # Retry under a new attempt, all on the board; then a
        # divergent announcement-share envelope from signer 3
        # (Byzantine second broadcast through its own sender)
        # is equivocation for the board holder who receives
        # it, with the board payload standing first-seen.
        deliver_all(h, open_signing(h, attempt=2))
        share_envs = share_all(h)
        genuine_z = h.ops[7]._event["signing"]["shares"][3]
        payload = tier_operator._canonical({
            "v": 1,
            "announcement_hash":
                h.ops[3]._event["announcement_hash"],
            "signer": 3,
            "z": tier_operator.dkg_transport._encode_scalar(777_777)})
        fork_env = h.ops[3]._event["signing"]["channel"].sender.send(
            "announcement_share", transport.BROADCAST, payload,
            phase=tier_operator.PHASE_ANNOUNCEMENT_SHARE)
        result = h.ops[7].receive(copy.deepcopy(fork_env))
        self.assertEqual(result["status"], "equivocation")
        self.assertEqual(h.ops[7]._event["signing"]["shares"][3],
                         genuine_z)
        self.assertIn(3, h.ops[7]._event["signing"]["poisoned"])
        self.assertEqual(h.ops[7].equivocations[-1]["kind"],
                         "announcement_share")
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[7].aggregate_announcement()
        self.assertIn("poisoned", str(ctx.exception))
        # Operators who never saw the fork aggregate normally.
        signed = h.ops[6].aggregate_announcement()
        self.assertEqual(td.verify_signed_announcement(signed), [])
        self.assertNotEqual(share_envs[3]["payload"],
                            fork_env["payload"])

    def test_unposted_and_divergent_attestation_share(self):
        h = BoardHarness()
        announcements = h.ready()
        h.sign_announcement(SIGNERS)
        for op in h.ops.values():
            op.aggregate_announcement()
        # Signer 5 attests boardless: its reveal is unposted
        # and not recorded by board holders, so aggregation
        # reports it missing (its own burn still happened).
        envs = {}
        for i, op in h.ops.items():
            h.boards.mode = "none" if i == 5 else "shared"
            env = op.open_attestation(
                step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
                signer_ids=SIGNERS)
            if env is not None:
                envs[i] = env
        h.boards.mode = "shared"
        self.assertTrue(h.ops[5].burned)
        for env in envs.values():
            results = h.deliver_broadcast(env)
            if env["sender"] == 5:
                self.assertEqual(
                    {r["status"] for r in results.values()},
                    {"unposted"})
        self.assertNotIn(5, h.ops[7]._event["attestation"]["shares"])
        self.assertEqual(h.ops[7]._event["attestation"]["poisoned"],
                         {})
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[7].aggregate_attestation()
        self.assertIn("missing from [5]", str(ctx.exception))

        # A divergent attestation envelope from signer 3 is
        # equivocation for a board holder; the board payload
        # (the genuine share) stands first-seen.
        genuine_z = h.ops[7]._event["attestation"]["shares"][3]
        payload = tier_operator._canonical({
            "v": 1,
            "announcement_hash":
                h.ops[3]._event["announcement_hash"],
            "signer": 3, "step": STEP, "user_sats": USER_SATS,
            "hp_sats": HP_SATS, "signer_ids": SIGNERS,
            "z": tier_operator.dkg_transport._encode_scalar(888_888)})
        fork_env = h.ops[3]._event["attestation"]["channel"] \
            .sender.send("attest_share", transport.BROADCAST, payload,
                         phase=tier_operator.PHASE_ATTEST_SHARE)
        result = h.ops[7].receive(copy.deepcopy(fork_env))
        self.assertEqual(result["status"], "equivocation")
        self.assertEqual(h.ops[7]._event["attestation"]["shares"][3],
                         genuine_z)
        self.assertIn(3, h.ops[7]._event["attestation"]["poisoned"])
        self.assertTrue(td.verify_attestation_share(
            announcements[1], 3, genuine_z, step=STEP,
            user_sats=USER_SATS, hp_sats=HP_SATS, signer_ids=SIGNERS,
            verification_shares=
            h.ops[7]._event["verification_shares"]))


class SquatterAndConflictTest(unittest.TestCase):
    def test_squatted_and_conflicting_preposts_abort_one_broadcast(self):
        h = BoardHarness()
        h.ready()

        # Attempt 1: operator 7 squats signer 2's commitment
        # slot. Signer 2's broadcast aborts (attempt consumed,
        # session open and poisoned with the squatter named);
        # every other operator opens normally.
        env1 = h.ops[1].open_announcement_signing(SIGNERS, attempt=1)
        board = board_of(h, h.ops[1])
        board.post(7, "sign_commitment:2", b"squatted",
                   h.secrets[7])
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[2].open_announcement_signing(SIGNERS, attempt=1)
        self.assertIn("squatted", str(ctx.exception))
        self.assertIn(1, h.ops[2]._event["used_attempts"])
        self.assertIn(7, h.ops[2]._event["signing"]["poisoned"])
        self.assertEqual(h.ops[2].equivocations[-1]["sender"], 7)
        envs = {1: env1}
        for i in (3, 4, 5, 6, 7):
            env = h.ops[i].open_announcement_signing(
                SIGNERS, attempt=1)
            if env is not None:
                envs[i] = env
        deliver_all(h, envs)
        self.assertNotIn(2, h.ops[6]._event["signing"]["commitments"])
        # A commitment envelope from signer 2 arriving anyway
        # (crafted through its session sender) is ignored by
        # board holders -- the standing entry is the
        # squatter's -- and poisons the squatter there.
        payload = tier_operator._canonical({
            "v": 1,
            "announcement_hash":
                h.ops[2]._event["announcement_hash"],
            "signer": 2,
            "hiding": tier_operator.dkg_transport._encode_point(
                tier_operator.frost._point_mul(4242)),
            "binding": tier_operator.dkg_transport._encode_point(
                tier_operator.frost._point_mul(4343))})
        crafted = h.ops[2]._event["signing"]["channel"].sender.send(
            "sign_commitment", transport.BROADCAST, payload,
            phase=tier_operator.PHASE_SIGN_COMMITMENT)
        result = h.ops[6].receive(copy.deepcopy(crafted))
        self.assertEqual(result["status"], "ignored")
        self.assertIn(7, h.ops[6]._event["signing"]["poisoned"])
        self.assertNotIn(2, h.ops[6]._event["signing"]["commitments"])
        for op in h.ops.values():
            op.abort_announcement_signing()

        # Attempt 2: a conflicting entry signed by signer 3
        # itself (a forked state pre-posted) aborts signer 3's
        # broadcast as equivocation; the rest still open.
        env1 = h.ops[1].open_announcement_signing(SIGNERS, attempt=2)
        board = board_of(h, h.ops[1])
        board.post(3, "sign_commitment:3", b"forked", h.secrets[3])
        h.ops[2].open_announcement_signing(SIGNERS, attempt=2)
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[3].open_announcement_signing(SIGNERS, attempt=2)
        self.assertIn("equivocation", str(ctx.exception))
        self.assertIn(3, h.ops[3]._event["signing"]["poisoned"])
        evidence = h.ops[3].equivocations[-1]["board_evidence"]
        self.assertTrue(bulletin_board.verify_equivocation(
            h.roster, board.context, evidence))
        for i in (4, 5, 6, 7):
            h.ops[i].open_announcement_signing(SIGNERS, attempt=2)
        for op in h.ops.values():
            op.abort_announcement_signing()

        # Attempt 3: commitments fine, but signer 4's share
        # slot is squatted; only signer 4's share broadcast
        # aborts, the other shares go out and are recorded.
        deliver_all(h, open_signing(h, attempt=3))
        board = board_of(h, h.ops[1])
        board.post(7, "announcement_share:4", b"squatted",
                   h.secrets[7])
        share_envs = {}
        for i in SIGNERS:
            if i == 4:
                with self.assertRaises(
                        tier_operator.TierOperatorError) as ctx:
                    h.ops[4].announcement_share_envelope()
                self.assertIn("squatted", str(ctx.exception))
                self.assertIn(
                    7, h.ops[4]._event["signing"]["poisoned"])
                continue
            share_envs[i] = h.ops[i].announcement_share_envelope()
        deliver_all(h, share_envs)
        self.assertNotIn(4, h.ops[6]._event["signing"]["shares"])
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[6].aggregate_announcement()
        self.assertIn("missing from [4]", str(ctx.exception))
        for op in h.ops.values():
            op.abort_announcement_signing()

        # Attempt 4 runs clean over a fresh session board.
        deliver_all(h, open_signing(h, attempt=4))
        share_all(h)
        signed = h.ops[7].aggregate_announcement()
        self.assertEqual(td.verify_signed_announcement(signed), [])
        for op in h.ops.values():
            op.aggregate_announcement()

        # Attestation: operator 7 squats signer 2's reveal
        # slot. Signer 2's broadcast aborts with its binding
        # burned; a re-issue re-posts first and aborts the
        # same way (no unposted reveal is ever sent), peers
        # see the squatter's standing entry and a missing
        # share, and the other reveals still go out.
        env1 = h.ops[1].open_attestation(
            step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
            signer_ids=SIGNERS)
        board = board_of(h, h.ops[1])
        board.post(7, "attest_share:2", b"squatted", h.secrets[7])
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[2].open_attestation(
                step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
                signer_ids=SIGNERS)
        self.assertIn("squatted", str(ctx.exception))
        self.assertTrue(h.ops[2].burned)
        self.assertIn(7, h.ops[2]._event["attestation"]["poisoned"])
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[2].open_attestation(
                step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
                signer_ids=SIGNERS)
        self.assertIn("squatted", str(ctx.exception))
        envs = {1: env1}
        for i in (3, 4, 5, 6, 7):
            env = h.ops[i].open_attestation(
                step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
                signer_ids=SIGNERS)
            if env is not None:
                envs[i] = env
        for i in (1, 3, 4, 5):
            h.deliver_broadcast(envs[i])
        self.assertNotIn(2, h.ops[3]._event["attestation"]["shares"])
        self.assertIn(1, h.ops[6]._event["attestation"]["shares"])
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[6].aggregate_attestation()
        self.assertIn("missing from [2]", str(ctx.exception))


class FactoryRefusalTest(unittest.TestCase):
    def test_factory_failure_consumes_no_attempt_or_binding(self):
        h = BoardHarness()
        h.ready()
        # Raising and wrong-context factories refuse the
        # signing opening before the attempt is consumed.
        h.boards.mode = "raise"
        with self.assertRaises(
                tier_operator.TierOperatorError) as ctx:
            h.ops[1].open_announcement_signing(SIGNERS, attempt=1)
        self.assertIsInstance(ctx.exception.__cause__, RuntimeError)
        h.boards.mode = "wrong_context"
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].open_announcement_signing(SIGNERS, attempt=1)
        self.assertNotIn(1, h.ops[1]._event["used_attempts"])
        self.assertIsNone(h.ops[1]._event["signing"])

        # A factory returning None runs the attempt boardless,
        # exactly like no factory at all: no board is created
        # for the session and the commitment envelope is the
        # plain addressed-to-all broadcast.
        h.boards.mode = "none"
        boards_before = set(h.boards.boards)
        env = h.ops[1].open_announcement_signing(SIGNERS, attempt=1)
        self.assertEqual(env["kind"], "sign_commitment")
        self.assertEqual(set(h.boards.boards), boards_before)
        self.assertIsNone(h.ops[1]._event["signing"]["board"])
        h.ops[1].abort_announcement_signing()

        # The same attempt number was consumed only by the
        # boardless opening above; attempt 2 over the board
        # signs and aggregates.
        h.boards.mode = "shared"
        deliver_all(h, open_signing(h, attempt=2))
        share_all(h)
        for op in h.ops.values():
            op.aggregate_announcement()

        # Factory refusals at attestation opening record no
        # binding and burn no nonce share.
        for mode in ("raise", "wrong_context", "not_a_board"):
            h.boards.mode = mode
            with self.assertRaises(tier_operator.TierOperatorError):
                h.ops[1].open_attestation(
                    step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
                    signer_ids=SIGNERS)
            self.assertIsNone(h.ops[1]._event["attestation"])
            self.assertFalse(h.ops[1].burned)
        h.boards.mode = "shared"
        envs = attest_envs(h)
        deliver_all(h, envs)
        secret = h.ops[7].aggregate_attestation()
        self.assertTrue(td.verify_attestation(
            h.ops[7].announcement, secret, step=STEP,
            user_sats=USER_SATS, hp_sats=HP_SATS))

    def test_slot_names_reject_separator_injection(self):
        for slot in (tier_operator.sign_commitment_slot,
                     tier_operator.announcement_share_slot,
                     tier_operator.attest_share_slot):
            self.assertTrue(slot(3).endswith(":3"))
            for bad in ("3", "3:4", True, 0, -1, None, 3.0):
                with self.assertRaises(
                        tier_operator.TierOperatorError):
                    slot(bad)
        # Rounds cannot collide with each other or with the
        # DKG/resharing slots.
        names = {tier_operator.sign_commitment_slot(1),
                 tier_operator.announcement_share_slot(1),
                 tier_operator.attest_share_slot(1)}
        self.assertEqual(len(names), 3)


class RestoreBoardTest(unittest.TestCase):
    def test_restore_never_asks_and_reopen_reattaches(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        h = BoardHarness(state_dir=tmp.name)
        try:
            h.ready()
            h.sign_announcement(SIGNERS)
            for op in h.ops.values():
                op.aggregate_announcement()
            envs = attest_envs(h)
            # Deliver everything except signer 2's reveal to
            # operator 1, and everything to operator 7.
            for i, env in envs.items():
                h.deliver_broadcast(
                    env, to=[j for j in h.ops
                             if not (i == 2 and j == 1)])
            secret = h.ops[7].aggregate_attestation()
            attest_board = board_of(h, h.ops[1])
            entries = len(attest_board)

            # Restore never asks the factory: the rebuilt
            # attestation session's board is not persisted.
            h.boards.calls.clear()
            h.ops[1].close()
            h.ops[1] = tier_operator.TierOperator.restore(
                h.paths[1], h.secrets[1],
                board_factory=h.boards.factory)
            self.assertEqual(h.boards.calls, [])
            self.assertTrue(h.ops[1].burned)

            # A factory refusal on the first re-open withholds
            # the re-issue and consumes nothing new; the
            # session stays unasked, so a fixed factory then
            # reattaches the board and re-issues the identical
            # envelope with an idempotent re-post.
            h.boards.mode = "raise"
            with self.assertRaises(
                    tier_operator.TierOperatorError) as ctx:
                h.ops[1].open_attestation(
                    step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
                    signer_ids=SIGNERS)
            self.assertIsInstance(ctx.exception.__cause__,
                                  RuntimeError)
            h.boards.mode = "shared"
            reissued = h.ops[1].open_attestation(
                step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
                signer_ids=SIGNERS)
            self.assertEqual(reissued, envs[1])
            self.assertEqual(len(attest_board), entries)
            # Two asks total for operator 1's re-open (the
            # refusal and the success), both for the one
            # attestation session.
            self.assertEqual(len(h.boards.calls), 2)
            self.assertEqual(len(set(h.boards.sessions())), 1)

            # With the board reattached, the peers' reveals
            # (received shares are not persisted, so they are
            # re-delivered into the fresh inbox) are judged
            # against it and accepted, and the restored
            # operator aggregates the same secret.
            for i in (2, 3, 4, 5):
                result = h.ops[1].receive(copy.deepcopy(envs[i]))
                self.assertEqual(result["status"], "accepted")
            self.assertEqual(h.ops[1].aggregate_attestation(), secret)
        finally:
            for op in h.ops.values():
                op.close()


if __name__ == "__main__":
    unittest.main()
