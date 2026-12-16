import copy
import hashlib
import json
import unittest

from prototype.oracle import bulletin_board, dkg_transport, transport
from prototype.oracle.bip340 import pubkey_from_secret


def make_roster(participants=3):
    secrets = {
        i: hashlib.sha256(f"sfd-board-operator-{i}".encode()).digest()
        for i in range(1, participants + 1)}
    roster = transport.Roster(
        {i: pubkey_from_secret(s) for i, s in secrets.items()})
    return roster, secrets


class BulletinBoardTest(unittest.TestCase):
    def setUp(self):
        self.roster, self.secrets = make_roster()
        self.context = transport.session_id(
            self.roster, "dkg", b"board-test-tier")
        self.board = bulletin_board.BulletinBoard(
            self.roster, self.context)

    def post(self, author=1, slot="dkg_commitment:1",
              payload=b"commitment-a", board=None):
        board = board if board is not None else self.board
        return board.post(author, slot, payload,
                          self.secrets[author])

    def test_honest_posts_chain_and_snapshot_round_trip(self):
        first = self.post()
        second = self.post(2, "dkg_commitment:2", b"commitment-b")
        third = self.post(3, "dkg_commitment:3", b"commitment-c")
        self.assertEqual([1, 2, 3],
                         [first["seq"], second["seq"], third["seq"]])
        self.assertEqual(self.board.board_id, first["prev"])
        self.assertEqual(bulletin_board.entry_hash(first),
                         second["prev"])
        self.assertEqual(bulletin_board.entry_hash(third),
                         self.board.head)
        # Portable snapshot: plain JSON data, re-verified from
        # the pinned roster alone on import.
        snapshot = json.loads(json.dumps(self.board.snapshot()))
        restored = bulletin_board.verify_snapshot(
            self.roster, self.context, snapshot)
        self.assertEqual(3, len(restored))
        self.assertEqual(self.board.head, restored.head)
        self.assertEqual(second, restored.get("dkg_commitment:2"))
        self.assertIsNone(restored.get("dkg_commitment:9"))

    def test_idempotent_repost_appends_nothing(self):
        first = self.post()
        again = self.post()
        self.assertEqual(first, again)
        self.assertEqual(1, len(self.board))

    def test_slot_conflict_refused_with_verifiable_evidence(self):
        self.post()
        with self.assertRaises(
                bulletin_board.SlotConflictError) as caught:
            self.post(payload=b"commitment-DIFFERENT")
        self.assertEqual(1, len(self.board))
        evidence = caught.exception.evidence
        # Verifiable from the pinned roster alone, by a party
        # who never saw the board.
        self.assertTrue(bulletin_board.verify_equivocation(
            self.roster, self.context,
            json.loads(json.dumps(evidence))))
        # Tampered evidence does not verify.
        forged = copy.deepcopy(evidence)
        forged["second"]["payload"] = b"commitment-a".hex()
        with self.assertRaises(bulletin_board.BulletinBoardError):
            bulletin_board.verify_equivocation(
                self.roster, self.context, forged)
        # Evidence replayed into another context does not verify.
        with self.assertRaises(bulletin_board.BulletinBoardError):
            bulletin_board.verify_equivocation(
                self.roster, "another-session", evidence)

    def test_slot_squatting_refused_but_not_equivocation(self):
        self.post()
        with self.assertRaises(
                bulletin_board.SlotConflictError) as caught:
            self.post(2, "dkg_commitment:1", b"squatted")
        self.assertEqual(1, len(self.board))
        with self.assertRaises(bulletin_board.BulletinBoardError):
            bulletin_board.verify_equivocation(
                self.roster, self.context,
                caught.exception.evidence)

    def test_post_rejects_wrong_secret_and_foreign_author(self):
        with self.assertRaises(bulletin_board.BulletinBoardError):
            self.board.post(1, "slot", b"x", self.secrets[2])
        with self.assertRaises(bulletin_board.BulletinBoardError):
            self.board.post(9, "slot", b"x", self.secrets[1])
        self.assertEqual(0, len(self.board))

    def test_snapshot_forgery_tamper_reorder_drop_all_fail(self):
        self.post()
        self.post(2, "dkg_commitment:2", b"commitment-b")
        self.post(3, "dkg_commitment:3", b"commitment-c")
        good = self.board.snapshot()

        def fails(snapshot, roster=None, context=None):
            with self.assertRaises(
                    bulletin_board.BulletinBoardError):
                bulletin_board.verify_snapshot(
                    roster or self.roster,
                    context or self.context, snapshot)

        forged = copy.deepcopy(good)
        sig = bytearray(bytes.fromhex(forged["entries"][0]["sig"]))
        sig[0] ^= 1
        forged["entries"][0]["sig"] = bytes(sig).hex()
        fails(forged)

        tampered = copy.deepcopy(good)
        tampered["entries"][1]["payload"] = b"commitment-X".hex()
        fails(tampered)

        reordered = copy.deepcopy(good)
        reordered["entries"][1], reordered["entries"][2] = \
            reordered["entries"][2], reordered["entries"][1]
        fails(reordered)

        dropped = copy.deepcopy(good)
        del dropped["entries"][1]
        fails(dropped)

        duplicated_slot = copy.deepcopy(good)
        duplicated_slot["entries"].append(
            copy.deepcopy(good["entries"][0]))
        fails(duplicated_slot)

        extra_field = copy.deepcopy(good)
        extra_field["entries"][0]["note"] = "trust me"
        fails(extra_field)

        fails(good, context="another-session")
        other_roster, _ = make_roster(4)
        fails(good, roster=other_roster)

    def test_forked_snapshots_detected_at_divergent_seq(self):
        self.post()
        prefix = self.board.snapshot()
        fork = bulletin_board.verify_snapshot(
            self.roster, self.context, prefix)
        self.post(2, "dkg_commitment:2", b"commitment-b")
        self.post(2, "dkg_commitment:2", b"commitment-B-fork",
                  board=fork)
        view = bulletin_board.check_common_view(
            self.roster, self.context,
            self.board.snapshot(), fork.snapshot())
        self.assertFalse(view["compatible"])
        self.assertEqual(2, view["divergent_seq"])
        self.assertEqual(1, view["common_prefix"])

    def test_prefix_and_identical_snapshots_compatible(self):
        self.post()
        prefix = self.board.snapshot()
        self.post(2, "dkg_commitment:2", b"commitment-b")
        full = self.board.snapshot()
        for a, b in ((prefix, full), (full, prefix), (full, full)):
            view = bulletin_board.check_common_view(
                self.roster, self.context, a, b)
            self.assertTrue(view["compatible"])
            self.assertIsNone(view["divergent_seq"])


class DkgBoardIntegrationTest(unittest.TestCase):
    """Commitment round on the board, threshold 2 of 3."""

    def setUp(self):
        self.roster, self.secrets = make_roster()
        self.session = transport.session_id(
            self.roster, "dkg", b"board-test-tier")
        self.board = bulletin_board.BulletinBoard(
            self.roster, self.session)
        self.coeffs = {i: [1000 * i + 17, 100 * i + 3]
                       for i in (1, 2, 3)}

    def operator(self, i, board="shared", coeffs=None):
        if board == "shared":
            board = self.board
        return dkg_transport.DkgOperator(
            self.roster, self.session, i, self.secrets[i], 2,
            coeffs=coeffs or self.coeffs[i], board=board)

    def test_board_must_bind_this_roster_and_session(self):
        foreign = bulletin_board.BulletinBoard(
            self.roster, "another-session")
        with self.assertRaises(dkg_transport.DkgTransportError):
            self.operator(1, board=foreign)

    def test_honest_board_round_finalizes(self):
        ops = {i: self.operator(i) for i in (1, 2, 3)}
        envs = {i: op.broadcast_commitment()
                for i, op in ops.items()}
        self.assertEqual(3, len(self.board))
        for i, env in envs.items():
            for j, op in ops.items():
                if j != i:
                    self.assertEqual(
                        "accepted", op.receive(copy.deepcopy(env))
                        ["status"])
        for op in ops.values():
            op.close_commitment_phase()
            self.assertEqual({}, op.disqualified)
        for i, op in ops.items():
            for recipient, env in op.send_shares():
                self.assertEqual(
                    "accepted",
                    ops[recipient].receive(env)["status"])
        for op in ops.values():
            self.assertEqual([], op.close_share_phase())
            op.close_complaint_phase()
            self.assertEqual([], op.respond_to_complaints())
            op.close_response_phase()
        pubkeys = {op.finalize()[1]["group_pubkey"]
                   for op in ops.values()}
        self.assertEqual(1, len(pubkeys))

    def test_split_view_caught_by_board_not_by_addressed_all(self):
        # Without a board: dealer 1 shows commitment A to
        # operator 2 and a different commitment B to operator
        # 3. Each subset accepts; nobody holds both envelopes,
        # so nobody can disqualify the dealer -- the split
        # view transport.py states as its limit.
        plain = {i: self.operator(i, board=None) for i in (1, 2, 3)}
        env_a = plain[1].broadcast_commitment()
        alt_dealer = self.operator(
            1, board=None, coeffs=[777001, 555])
        env_b = alt_dealer.broadcast_commitment()
        self.assertEqual("accepted",
                         plain[2].receive(copy.deepcopy(env_a))
                         ["status"])
        self.assertEqual("accepted",
                         plain[3].receive(copy.deepcopy(env_b))
                         ["status"])
        self.assertNotIn(1, plain[2].disqualified)
        self.assertNotIn(1, plain[3].disqualified)

        # With the board: the dealer posts A before delivery,
        # so operator 3 -- who still only ever receives B --
        # catches the equivocation against the board entry.
        ops = {i: self.operator(i) for i in (1, 2, 3)}
        board_env_a = ops[1].broadcast_commitment()
        self.assertEqual("accepted",
                         ops[2].receive(copy.deepcopy(board_env_a))
                         ["status"])
        self.assertEqual("equivocation",
                         ops[3].receive(copy.deepcopy(env_b))
                         ["status"])
        self.assertIn(1, ops[3].disqualified)
        self.assertEqual(1, len(ops[3].equivocations))
        self.assertIn("board_entry", ops[3].equivocations[0])
        self.assertNotIn(1, ops[2].disqualified)

    def test_conflicting_preposted_entry_aborts_broadcast(self):
        # The dealer already signed a different commitment
        # into its slot; its own broadcast now aborts on that
        # evidence instead of sending an unposted envelope.
        self.board.post(1, dkg_transport.commitment_slot(1),
                        b"pre-posted-other-commitment",
                        self.secrets[1])
        dealer = self.operator(1)
        with self.assertRaises(dkg_transport.DkgTransportError):
            dealer.broadcast_commitment()
        self.assertIn(1, dealer.disqualified)
        evidence = dealer.equivocations[0]["board_evidence"]
        self.assertTrue(bulletin_board.verify_equivocation(
            self.roster, self.session, evidence))

    def test_unposted_commitment_not_recorded_then_missing(self):
        recipient = self.operator(2)
        recipient.broadcast_commitment()
        off_board_dealer = self.operator(1, board=None)
        env = off_board_dealer.broadcast_commitment()
        self.assertEqual("unposted",
                         recipient.receive(copy.deepcopy(env))
                         ["status"])
        recipient.close_commitment_phase()
        self.assertEqual("missing commitment",
                         recipient.disqualified[1])


if __name__ == "__main__":
    unittest.main()
