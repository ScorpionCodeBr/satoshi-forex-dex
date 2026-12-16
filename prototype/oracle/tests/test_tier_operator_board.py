# Offline tests for the bulletin board wired into the tier
# operator (tier_operator.py board_factory over
# bulletin_board.py): key ceremony, event-nonce DKG and
# resharing over one shared board per session, unposted and
# divergent commitments at tier level, factory refusals that
# consume nothing, and the dead/inert reconstructions (restore,
# roster rotation) that never ask the factory for a board.

import copy
import hashlib
import os
import tempfile
import unittest

from prototype.oracle import (bulletin_board, threshold_dlc as td,
                              tier_operator, transport)
from prototype.oracle.bip340 import pubkey_from_secret
from prototype.oracle.tests.test_tier_operator import (
    TERMS, Harness, deterministic_coeffs)
from prototype.oracle.tests.test_tier_operator_reshare import (
    ORACLE_SET_ID, begin_all, run_reshare_phases)
from prototype.oracle.tests.test_tier_operator_rotation import rotate


class SharedBoards:
    """One shared board per session, as a caller would sync.

    Every operator gets the same factory, so every operator
    is handed the same board object for a session (the
    post-before-delivery contract). `mode` forces the failure
    shapes a factory can produce; `calls` records every ask
    as (roster, session_id) so tests can prove exactly one
    call per live ceremony and none for dead reconstructions.
    """

    def __init__(self):
        self.boards = {}   # session_id -> BulletinBoard
        self.calls = []    # (roster, session_id), in order
        self.mode = "shared"

    def factory(self, roster, session):
        self.calls.append((roster, session))
        if self.mode == "raise":
            raise RuntimeError("board factory unavailable (test)")
        if self.mode == "none":
            return None
        if self.mode == "not_a_board":
            return "not-a-board"
        if self.mode == "wrong_context":
            return bulletin_board.BulletinBoard(
                roster, session + "-wrong")
        return self.boards.setdefault(
            session, bulletin_board.BulletinBoard(roster, session))

    def sessions(self):
        return [session for _roster, session in self.calls]


class BoardHarness(Harness):
    """Seven tier operators sharing one board per session.

    `private_board_ops` instead get their own unsynced board
    per session -- a board view that lacks the entries the
    shared board holds. `state_dir` gives every operator a
    durable state file there.
    """

    def __init__(self, tier="normal", state_dir=None,
                 private_board_ops=()):
        self.tier = tier
        self.threshold = td.TIER_THRESHOLDS[tier]
        self.secrets = {
            i: hashlib.sha256(f"sfd-operator-{i}".encode()).digest()
            for i in range(1, td.PARTICIPANTS + 1)}
        self.roster = transport.Roster(
            {i: pubkey_from_secret(s)
             for i, s in self.secrets.items()})
        self.boards = SharedBoards()
        self.private_boards = {i: SharedBoards()
                               for i in private_board_ops}
        self.paths = ({i: os.path.join(state_dir, f"op{i}.json")
                       for i in self.secrets}
                      if state_dir is not None else {})
        key_coeffs = deterministic_coeffs(
            self.threshold, td.PARTICIPANTS, 10_000)
        self.ops = {
            i: tier_operator.TierOperator(
                self.roster, i, self.secrets[i], tier,
                key_coeffs=key_coeffs[i],
                state_path=self.paths.get(i),
                board_factory=(
                    self.private_boards[i].factory
                    if i in self.private_boards
                    else self.boards.factory))
            for i in range(1, td.PARTICIPANTS + 1)}


def commitment_slots(board):
    return {entry["slot"] for entry in board.entries()}


class BoardCeremonyTest(unittest.TestCase):
    def test_key_and_event_ceremonies_over_board(self):
        h = BoardHarness()
        transcripts = h.run_key_ceremony()
        self.assertEqual(
            len({t["group_pubkey"] for t in transcripts.values()}), 1)
        self.assertEqual(len({op.tier_pubkey for op in h.ops.values()}),
                         1)
        # Exactly one factory call per operator for the key
        # ceremony, all for the one key session on the pinned
        # roster, and the board holds every dealer's posted
        # commitment.
        key_sessions = h.boards.sessions()
        self.assertEqual(len(key_sessions), td.PARTICIPANTS)
        self.assertEqual(len(set(key_sessions)), 1)
        self.assertEqual(
            {roster.roster_id for roster, _s in h.boards.calls},
            {h.roster.roster_id})
        key_board = h.boards.boards[key_sessions[0]]
        self.assertEqual(
            commitment_slots(key_board),
            {f"dkg_commitment:{i}"
             for i in range(1, td.PARTICIPANTS + 1)})
        for entry in key_board.entries():
            self.assertEqual(entry["slot"],
                             f"dkg_commitment:{entry['author']}")

        # A factory that raises, then one returning a board
        # bound to the wrong context, refuse begin_event
        # without consuming the event_id: the same event
        # begins once the factory is fixed.
        h.boards.mode = "raise"
        with self.assertRaises(
                tier_operator.TierOperatorError) as ctx:
            h.ops[1].begin_event(**TERMS)
        # Wrapped, not masked: the factory's own exception
        # stays chained for the caller.
        self.assertIsInstance(ctx.exception.__cause__, RuntimeError)
        h.boards.mode = "wrong_context"
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].begin_event(**TERMS)
        self.assertNotIn(TERMS["event_id"],
                         h.ops[1]._used_event_ids)
        self.assertIsNone(h.ops[1]._event)

        h.boards.mode = "shared"
        announcements, _ = h.run_event()
        self.assertEqual(
            len({td.oracle_set_id({"normal": a})
                 for a in announcements.values()}), 1)
        for announcement in announcements.values():
            self.assertEqual(announcement, announcements[1])
        # The two refused asks plus one call per operator for
        # the event-nonce session, a different session (hence
        # a different board) from the key ceremony's.
        event_sessions = h.boards.sessions()[td.PARTICIPANTS:]
        self.assertEqual(len(event_sessions), td.PARTICIPANTS + 2)
        self.assertEqual(len(set(event_sessions)), 1)
        self.assertNotEqual(event_sessions[0], key_sessions[0])
        event_board = h.boards.boards[event_sessions[0]]
        self.assertEqual(
            commitment_slots(event_board),
            {f"dkg_commitment:{i}"
             for i in range(1, td.PARTICIPANTS + 1)})

    def test_resharing_over_board_group_key_unmoved(self):
        h = BoardHarness()
        h.run_key_ceremony()
        tier_pubkey = h.ops[1].tier_pubkey
        # Wrong-context and non-board factory returns refuse
        # begin_reshare without consuming the epoch.
        for mode in ("wrong_context", "not_a_board"):
            h.boards.mode = mode
            with self.assertRaises(tier_operator.TierOperatorError):
                h.ops[1].begin_reshare(
                    epoch=1, oracle_set_id=ORACLE_SET_ID)
            self.assertIsNone(h.ops[1]._reshare)
            self.assertNotIn(1, h.ops[1]._used_reshare_epochs)
            self.assertEqual(h.ops[1].sharing_epoch, 0)
        h.boards.mode = "shared"
        begin_all(h, epoch=1)
        run_reshare_phases(h)
        transcripts = {i: op.finalize_reshare()
                       for i, op in h.ops.items()}
        for op in h.ops.values():
            self.assertEqual(op.sharing_epoch, 1)
            self.assertEqual(op.tier_pubkey, tier_pubkey)
        self.assertEqual(
            len({t["group_pubkey"] for t in transcripts.values()}), 1)
        # Two refused asks plus one call per operator, all
        # for the one resharing session; its board holds the
        # posted delta commitments under reshare_ slots.
        reshare_sessions = h.boards.sessions()[td.PARTICIPANTS:]
        self.assertEqual(len(reshare_sessions), td.PARTICIPANTS + 2)
        self.assertEqual(len(set(reshare_sessions)), 1)
        reshare_board = h.boards.boards[reshare_sessions[0]]
        self.assertEqual(
            commitment_slots(reshare_board),
            {f"reshare_commitment:{i}"
             for i in range(1, td.PARTICIPANTS + 1)})


class BoardRefusalAtTierLevelTest(unittest.TestCase):
    def test_unposted_and_divergent_commitment(self):
        # Operator 1's board view is never synced with the
        # shared board; the other six share one.
        h = BoardHarness(private_board_ops={1})
        envs = {i: op.key_broadcast_commitment()
                for i, op in h.ops.items()}
        # The genuine commitment is accepted where the board
        # entry stands.
        self.assertEqual(
            "accepted",
            h.ops[3].receive(copy.deepcopy(envs[7]))["status"])
        # A divergent commitment envelope from dealer 7 (a
        # second, boardless state for the same identity, same
        # session, different polynomial) is equivocation for
        # every board holder, and the board payload stands as
        # the first-seen commitment.
        fork = tier_operator.TierOperator(
            h.roster, 7, h.secrets[7], "normal",
            key_coeffs=[999_001 + 100 * j
                        for j in range(h.threshold)])
        fork_env = fork.key_broadcast_commitment()
        self.assertNotEqual(fork_env["payload"], envs[7]["payload"])
        self.assertEqual(
            "equivocation",
            h.ops[2].receive(copy.deepcopy(fork_env))["status"])
        self.assertIn(7, h.ops[2]._key_dkg.disqualified)
        self.assertEqual(h.ops[2]._key_dkg._commitments[7],
                         h.ops[3]._key_dkg._commitments[7])
        # The genuine envelope is unposted in operator 1's
        # unsynced view: not recorded, not yet disqualifying;
        # at the phase deadline it is simply missing.
        self.assertEqual(
            "unposted",
            h.ops[1].receive(copy.deepcopy(envs[7]))["status"])
        self.assertNotIn(7, h.ops[1]._key_dkg._commitments)
        self.assertNotIn(7, h.ops[1]._key_dkg.disqualified)
        h.ops[1].key_close_commitment_phase()
        self.assertEqual("missing commitment",
                         h.ops[1]._key_dkg.disqualified[7])

    def test_non_callable_factory_refused(self):
        h = Harness()
        for bad in ("board", 123, object()):
            with self.assertRaises(tier_operator.TierOperatorError):
                tier_operator.TierOperator(
                    h.roster, 1, h.secrets[1], "normal",
                    board_factory=bad)
        # Restore validates before touching the state file.
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(tier_operator.TierOperatorError):
                tier_operator.TierOperator.restore(
                    os.path.join(tmp, "missing.json"), h.secrets[1],
                    board_factory="board")

    def test_factory_failure_in_init_creates_no_state_file(self):
        h = Harness()
        boards = SharedBoards()
        with tempfile.TemporaryDirectory() as tmp:
            for mode in ("raise", "wrong_context", "not_a_board"):
                boards.mode = mode
                path = os.path.join(tmp, f"op-{mode}.json")
                with self.assertRaises(
                        tier_operator.TierOperatorError) as ctx:
                    tier_operator.TierOperator(
                        h.roster, 1, h.secrets[1], "normal",
                        state_path=path,
                        board_factory=boards.factory)
                if mode == "raise":
                    self.assertIsInstance(ctx.exception.__cause__,
                                          RuntimeError)
                # The ceremony never began: no state file, and
                # no lock sidecar either.
                self.assertFalse(os.path.lexists(path))
                self.assertFalse(os.path.lexists(path + ".lock"))
            # The same path succeeds once the factory is fixed.
            boards.mode = "shared"
            path = os.path.join(tmp, "op-raise.json")
            op = tier_operator.TierOperator(
                h.roster, 1, h.secrets[1], "normal",
                state_path=path, board_factory=boards.factory)
            self.assertTrue(os.path.lexists(path))
            op.close()
        # A factory returning None runs the ceremony
        # boardless, exactly like no factory at all.
        boards = SharedBoards()
        boards.mode = "none"
        op = tier_operator.TierOperator(
            h.roster, 1, h.secrets[1], "normal",
            board_factory=boards.factory)
        env = op.key_broadcast_commitment()
        self.assertEqual(env["kind"], "dkg_commitment")
        self.assertEqual(boards.boards, {})


class BoardRestoreRotationTest(unittest.TestCase):
    def test_restore_and_rotation_never_ask_factory(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        h = BoardHarness(state_dir=tmp.name)
        try:
            h.run_key_ceremony()
            tier_pubkey = h.ops[1].tier_pubkey
            h.boards.calls.clear()
            # Roster rotation rebuilds an inert key DKG: the
            # factory is not asked, because no ceremony runs.
            cert, _secret = rotate(h, 3, 1, "op3-board")
            self.assertEqual(h.boards.calls, [])
            self.assertEqual(
                {op.roster_epoch for op in h.ops.values()}, {1})
            # Restore likewise: the rebuilt key DKG is dead,
            # so the factory is stored, not called.
            h.ops[1].close()
            h.ops[1] = tier_operator.TierOperator.restore(
                h.paths[1], h.secrets[1],
                board_factory=h.boards.factory)
            self.assertEqual(h.boards.calls, [])
            self.assertEqual(h.ops[1].roster_epoch, 1)
            self.assertEqual(h.ops[1].tier_pubkey, tier_pubkey)
            # The next live ceremony asks exactly once per
            # operator, with the successor roster, and the
            # event finalizes over that roster's board with
            # identical announcements.
            announcements, _ = h.run_event()
            for announcement in announcements.values():
                self.assertEqual(announcement, announcements[1])
            self.assertEqual(announcements[1]["oracle_pubkey"],
                             tier_pubkey)
            self.assertEqual(len(h.boards.calls), td.PARTICIPANTS)
            self.assertEqual(
                {roster.roster_id for roster, _s in h.boards.calls},
                {cert.roster_id})
            self.assertEqual(len(set(h.boards.sessions())), 1)
            event_board = h.boards.boards[h.boards.sessions()[0]]
            self.assertEqual(event_board.roster.roster_id,
                             cert.roster_id)
            self.assertEqual(
                commitment_slots(event_board),
                {f"dkg_commitment:{i}"
                 for i in range(1, td.PARTICIPANTS + 1)})
        finally:
            for op in h.ops.values():
                op.close()


if __name__ == "__main__":
    unittest.main()
