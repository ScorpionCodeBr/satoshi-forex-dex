import copy
import hashlib
import json
import unittest

from prototype.oracle import bulletin_board, dkg_transport, transport
from prototype.oracle.bip340 import pubkey_from_secret, schnorr_sign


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


class BulletinBoardSyncTest(unittest.TestCase):
    """Snapshot-exchange sync: fast-forward, no-op, fork."""

    def setUp(self):
        self.roster, self.secrets = make_roster()
        self.context = transport.session_id(
            self.roster, "dkg", b"board-test-tier")
        self.board = bulletin_board.BulletinBoard(
            self.roster, self.context)

    def post(self, board, author, slot, payload):
        return board.post(author, slot, payload,
                          self.secrets[author])

    def peer_from(self, snapshot=None):
        # A second operator's view, re-verified from the
        # roster exactly as an imported snapshot would be.
        return bulletin_board.verify_snapshot(
            self.roster, self.context,
            snapshot if snapshot is not None
            else self.board.snapshot())

    def assert_unchanged(self, before):
        self.assertEqual(before, self.board.snapshot())

    def test_fast_forward_then_board_usable(self):
        self.post(self.board, 1, "dkg_commitment:1",
                  b"commitment-a")
        peer = self.peer_from()
        self.post(peer, 2, "dkg_commitment:2", b"commitment-b")
        third = self.post(peer, 3, "dkg_commitment:3",
                          b"commitment-c")
        # The snapshot crosses as plain JSON data, as it
        # would between operators.
        report = self.board.sync_from(
            json.loads(json.dumps(peer.snapshot())))
        self.assertEqual("fast_forwarded", report["status"])
        self.assertEqual(2, report["added"])
        self.assertEqual(1, report["entries_before"])
        self.assertEqual(3, report["entries_after"])
        self.assertEqual(3, report["peer_entries"])
        self.assertEqual(peer.head, report["head"])
        self.assertEqual(peer.head, self.board.head)
        self.assertEqual(third, self.board.get("dkg_commitment:3"))
        # The synced board keeps working: the next post
        # continues the chain at the next sequence.
        fourth = self.post(self.board, 1, "dkg_complaint:1:2",
                           b"complaint")
        self.assertEqual(4, fourth["seq"])
        self.assertEqual(peer.head, fourth["prev"])
        restored = bulletin_board.verify_snapshot(
            self.roster, self.context, self.board.snapshot())
        self.assertEqual(self.board.head, restored.head)

    def test_fast_forward_from_empty_board(self):
        peer = bulletin_board.BulletinBoard(
            self.roster, self.context)
        self.post(peer, 1, "dkg_commitment:1", b"commitment-a")
        self.post(peer, 2, "dkg_commitment:2", b"commitment-b")
        report = self.board.sync_from(peer.snapshot())
        self.assertEqual("fast_forwarded", report["status"])
        self.assertEqual(2, report["added"])
        self.assertEqual(peer.head, self.board.head)

    def test_identical_snapshot_is_idempotent_no_op(self):
        self.post(self.board, 1, "dkg_commitment:1",
                  b"commitment-a")
        before = self.board.snapshot()
        for _ in range(2):
            report = self.board.sync_from(
                json.loads(json.dumps(before)))
            self.assertEqual("already_current", report["status"])
            self.assertEqual(0, report["added"])
            self.assert_unchanged(before)

    def test_peer_behind_never_rolls_back(self):
        self.post(self.board, 1, "dkg_commitment:1",
                  b"commitment-a")
        prefix = self.board.snapshot()
        self.post(self.board, 2, "dkg_commitment:2",
                  b"commitment-b")
        before = self.board.snapshot()
        report = self.board.sync_from(prefix)
        self.assertEqual("peer_behind", report["status"])
        self.assertEqual(0, report["added"])
        self.assertEqual(1, report["peer_entries"])
        self.assertEqual(2, report["entries_after"])
        self.assert_unchanged(before)
        # An empty peer view is behind too, not a reset.
        empty = bulletin_board.BulletinBoard(
            self.roster, self.context)
        report = self.board.sync_from(empty.snapshot())
        self.assertEqual("peer_behind", report["status"])
        self.assert_unchanged(before)

    def test_fork_refused_with_verifiable_evidence(self):
        self.post(self.board, 1, "dkg_commitment:1",
                  b"commitment-a")
        peer = self.peer_from()
        local_second = self.post(
            self.board, 2, "dkg_commitment:2", b"commitment-b")
        peer_second = self.post(
            peer, 2, "dkg_commitment:2", b"commitment-B-fork")
        before = self.board.snapshot()
        with self.assertRaises(
                bulletin_board.ForkError) as caught:
            self.board.sync_from(peer.snapshot())
        self.assert_unchanged(before)
        evidence = caught.exception.evidence
        self.assertEqual(2, evidence["divergent_seq"])
        self.assertEqual(1, evidence["common_prefix"])
        self.assertEqual(local_second, evidence["local"])
        self.assertEqual(peer_second, evidence["peer"])
        # Verifiable from the pinned roster alone, by a party
        # who never saw either board.
        self.assertTrue(bulletin_board.verify_fork(
            self.roster, self.context,
            json.loads(json.dumps(evidence))))
        # check_common_view carries the same divergent pair.
        view = bulletin_board.check_common_view(
            self.roster, self.context, before, peer.snapshot())
        self.assertFalse(view["compatible"])
        self.assertEqual(local_second, view["entry_a"])
        self.assertEqual(peer_second, view["entry_b"])
        # Tampered evidence and evidence replayed into
        # another context do not verify; neither does a pair
        # of identical entries dressed up as a fork.
        forged = copy.deepcopy(evidence)
        forged["peer"]["payload"] = b"commitment-b".hex()
        with self.assertRaises(bulletin_board.BulletinBoardError):
            bulletin_board.verify_fork(
                self.roster, self.context, forged)
        with self.assertRaises(bulletin_board.BulletinBoardError):
            bulletin_board.verify_fork(
                self.roster, "another-session", evidence)
        agreement = copy.deepcopy(evidence)
        agreement["peer"] = copy.deepcopy(agreement["local"])
        with self.assertRaises(bulletin_board.BulletinBoardError):
            bulletin_board.verify_fork(
                self.roster, self.context, agreement)
        # The refused fork did not poison sync: an honest
        # extension of the local view still fast-forwards.
        honest = self.peer_from(before)
        self.post(honest, 3, "dkg_commitment:3",
                  b"commitment-c")
        report = self.board.sync_from(honest.snapshot())
        self.assertEqual("fast_forwarded", report["status"])
        self.assertEqual(1, report["added"])

    def test_forged_suffix_entry_refused_atomically(self):
        self.post(self.board, 1, "dkg_commitment:1",
                  b"commitment-a")
        peer = self.peer_from()
        self.post(peer, 2, "dkg_commitment:2", b"commitment-b")
        self.post(peer, 3, "dkg_commitment:3", b"commitment-c")
        before = self.board.snapshot()
        snapshot = peer.snapshot()
        sig = bytearray(
            bytes.fromhex(snapshot["entries"][2]["sig"]))
        sig[0] ^= 1
        snapshot["entries"][2]["sig"] = bytes(sig).hex()
        with self.assertRaises(bulletin_board.BulletinBoardError):
            self.board.sync_from(snapshot)
        # Nothing partially applied: not even the honest
        # first suffix entry landed.
        self.assert_unchanged(before)
        self.assertIsNone(self.board.get("dkg_commitment:2"))

    def test_tampered_and_dropped_suffix_refused_atomically(self):
        self.post(self.board, 1, "dkg_commitment:1",
                  b"commitment-a")
        peer = self.peer_from()
        self.post(peer, 2, "dkg_commitment:2", b"commitment-b")
        self.post(peer, 3, "dkg_commitment:3", b"commitment-c")
        before = self.board.snapshot()

        tampered = peer.snapshot()
        tampered["entries"][1]["payload"] = b"commitment-X".hex()
        with self.assertRaises(bulletin_board.BulletinBoardError):
            self.board.sync_from(tampered)
        self.assert_unchanged(before)

        dropped = peer.snapshot()
        del dropped["entries"][1]
        with self.assertRaises(bulletin_board.BulletinBoardError):
            self.board.sync_from(dropped)
        self.assert_unchanged(before)

    def test_wrong_roster_or_context_refused_before_change(self):
        self.post(self.board, 1, "dkg_commitment:1",
                  b"commitment-a")
        before = self.board.snapshot()

        other_context = bulletin_board.BulletinBoard(
            self.roster, "another-session")
        self.post(other_context, 1, "dkg_commitment:1",
                  b"commitment-a")
        self.post(other_context, 2, "dkg_commitment:2",
                  b"commitment-b")
        with self.assertRaises(bulletin_board.BulletinBoardError):
            self.board.sync_from(other_context.snapshot())
        self.assert_unchanged(before)

        other_roster, other_secrets = make_roster(4)
        foreign = bulletin_board.BulletinBoard(
            other_roster, self.context)
        foreign.post(1, "dkg_commitment:1", b"commitment-a",
                     other_secrets[1])
        with self.assertRaises(bulletin_board.BulletinBoardError):
            self.board.sync_from(foreign.snapshot())
        self.assert_unchanged(before)

    def test_suffix_slot_collision_refused_atomically(self):
        # A crafted but validly signed suffix entry reusing a
        # local write-once slot. The prefix property makes
        # this unreachable through an honest peer -- the
        # snapshot's own slot uniqueness already refuses it,
        # since the reused slot stands in its prefix -- and
        # sync must refuse it whole either way.
        first = self.post(self.board, 1, "dkg_commitment:1",
                          b"commitment-a")
        before = self.board.snapshot()
        crafted = {
            "v": 1,
            "roster": self.roster.roster_id,
            "context": self.context,
            "seq": 2,
            "author": 1,
            "slot": "dkg_commitment:1",
            "payload": b"commitment-DIFFERENT".hex(),
            "prev": bulletin_board.entry_hash(first),
            "sig": None,
        }
        crafted["sig"] = schnorr_sign(
            self.secrets[1],
            bulletin_board._entry_digest(crafted)).hex()
        snapshot = self.board.snapshot()
        snapshot["entries"].append(crafted)
        with self.assertRaises(bulletin_board.BulletinBoardError):
            self.board.sync_from(snapshot)
        self.assert_unchanged(before)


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

    # -- complaint/response rounds on the board -------------------

    def board_ops(self):
        return {i: self.operator(i) for i in (1, 2, 3)}

    def correct_share(self, dealer, recipient):
        coeffs = self.coeffs[dealer]
        return coeffs[0] + coeffs[1] * recipient

    def deliver(self, ops, env, to=None):
        return {i: op.receive(copy.deepcopy(env))["status"]
                for i, op in ops.items()
                if i != env["sender"]
                and (to is None or i in to)}

    def commit_and_share(self, ops, share_hooks=None):
        share_hooks = share_hooks or {}
        envs = {i: op.broadcast_commitment()
                for i, op in ops.items()}
        for env in envs.values():
            self.assertEqual(
                {i: "accepted" for i in ops if i != env["sender"]},
                self.deliver(ops, env))
        for op in ops.values():
            op.close_commitment_phase()
        for i, op in ops.items():
            for recipient, env in op.send_shares(
                    **share_hooks.get(i, {})):
                self.assertEqual(
                    "accepted",
                    ops[recipient].receive(copy.deepcopy(env))
                    ["status"])
        return envs

    def bad_share_hooks(self, dealer=2, recipient=3):
        bad = self.correct_share(dealer, recipient) + 1
        return bad, {dealer: {"share_overrides": {recipient: bad}}}

    def fork_operator(self, i, commitments=None):
        # A second state for the same identity, off the board:
        # the split-view sender. Its commitment envelope is
        # never delivered; only the later broadcast is. Given
        # the other operators' commitment envelopes it sees
        # them before closing phase 1, so its own complaint
        # round still issues (and its sender sequence advances
        # past the envelopes the main state already sent).
        fork = self.operator(i, board=None)
        fork.broadcast_commitment()
        if commitments:
            for j, env in commitments.items():
                if j != i:
                    fork.receive(copy.deepcopy(env))
        fork.close_commitment_phase()
        return fork

    def test_slot_names_are_unambiguous(self):
        self.assertEqual("dkg_complaint:3:2",
                         dkg_transport.complaint_slot(3, 2))
        self.assertEqual("dkg_response:2:3",
                         dkg_transport.response_slot(2, 3))
        self.assertNotEqual(dkg_transport.complaint_slot(1, 23),
                            dkg_transport.complaint_slot(12, 3))
        for bad in ("1:2", "3", True, 0, -1, 1.5, None):
            with self.assertRaises(
                    dkg_transport.DkgTransportError):
                dkg_transport.complaint_slot(bad, 2)
            with self.assertRaises(
                    dkg_transport.DkgTransportError):
                dkg_transport.response_slot(2, bad)

    def test_board_complaint_and_response_repair_finalizes(self):
        ops = self.board_ops()
        bad, hooks = self.bad_share_hooks()
        self.commit_and_share(ops, hooks)
        self.assertEqual([], ops[1].close_share_phase())
        self.assertEqual([], ops[2].close_share_phase())
        complaints = ops[3].close_share_phase()
        self.assertEqual(1, len(complaints))
        entry = self.board.get(dkg_transport.complaint_slot(3, 2))
        self.assertEqual(3, entry["author"])
        self.assertEqual(complaints[0]["payload"], entry["payload"])
        self.assertEqual({1: "accepted", 2: "accepted"},
                         self.deliver(ops, complaints[0]))
        for op in ops.values():
            op.close_complaint_phase()
        self.assertEqual([], ops[1].respond_to_complaints())
        responses = ops[2].respond_to_complaints()
        self.assertEqual(1, len(responses))
        self.assertEqual([], ops[3].respond_to_complaints())
        entry = self.board.get(dkg_transport.response_slot(2, 3))
        self.assertEqual(2, entry["author"])
        self.assertEqual(responses[0]["payload"], entry["payload"])
        self.assertEqual({1: "accepted", 3: "accepted"},
                         self.deliver(ops, responses[0]))
        for op in ops.values():
            op.close_response_phase()
        # Exactly the broadcast rounds are posted; the private
        # share round never reaches the board.
        self.assertEqual(
            {"dkg_commitment:1", "dkg_commitment:2",
             "dkg_commitment:3", "dkg_complaint:3:2",
             "dkg_response:2:3"},
            {e["slot"] for e in self.board.entries()})
        results = {i: op.finalize() for i, op in ops.items()}
        self.assertEqual(
            1, len({t["group_pubkey"] for _s, t in results.values()}))
        for _share, transcript in results.values():
            self.assertEqual([1, 2, 3], transcript["qualified"])
            self.assertEqual(
                [{"complainer": 3, "dealer": 2,
                  "outcome": "repaired_by_dealer_broadcast"}],
                transcript["complaints"])

    def test_identical_preposted_complaint_repost_idempotent(self):
        ops = self.board_ops()
        bad, hooks = self.bad_share_hooks()
        payload = json.dumps(
            {"v": 1, "dealer": 2,
             "share": bad.to_bytes(32, "big").hex()},
            sort_keys=True, separators=(",", ":")).encode()
        self.board.post(3, dkg_transport.complaint_slot(3, 2),
                        payload, self.secrets[3])
        self.commit_and_share(ops, hooks)
        before = len(self.board)
        complaints = ops[3].close_share_phase()
        self.assertEqual(1, len(complaints))
        self.assertEqual(before, len(self.board))
        self.assertEqual(payload.hex(), complaints[0]["payload"])
        self.assertEqual({1: "accepted", 2: "accepted"},
                         self.deliver(ops, complaints[0]))

    def test_split_view_complaint_caught_by_board(self):
        bad, hooks = self.bad_share_hooks()
        valid = self.correct_share(2, 3)
        # Without a board: complainer 3 shows the genuine
        # complaint (bad share) to operator 1 and a false one
        # (valid share) to dealer 2. Both accept; views differ
        # and nobody holds both envelopes.
        plain = {i: self.operator(i, board=None) for i in (1, 2, 3)}
        self.commit_and_share(plain, hooks)
        genuine = plain[3].close_share_phase()[0]
        fork = self.fork_operator(3)
        false = fork.close_share_phase(
            complaint_overrides={2: valid},
            omit_complaints={1})[0]
        self.assertEqual({1: "accepted"},
                         self.deliver(plain, genuine, to={1}))
        self.assertEqual({2: "accepted"},
                         self.deliver(plain, false, to={2}))
        self.assertNotIn(3, plain[1].disqualified)
        self.assertNotIn(3, plain[2].disqualified)
        self.assertEqual(bad, plain[1]._complaints[(3, 2)]["share"])
        self.assertEqual(valid,
                         plain[2]._complaints[(3, 2)]["share"])
        self.assertEqual({3}, plain[2]._false_complainers())
        self.assertEqual(set(), plain[1]._false_complainers())

        # With the board: the genuine complaint is posted
        # before delivery, so dealer 2 -- who still only ever
        # receives the false envelope -- catches the
        # equivocation, the board complaint stands as the
        # first-seen one, and the dealer still owes the repair.
        ops = self.board_ops()
        self.commit_and_share(ops, hooks)
        ops[1].close_share_phase()
        ops[2].close_share_phase()
        genuine = ops[3].close_share_phase()[0]
        self.assertEqual({1: "accepted"},
                         self.deliver(ops, genuine, to={1}))
        self.assertEqual({2: "equivocation"},
                         self.deliver(ops, false, to={2}))
        self.assertIn(3, ops[2].disqualified)
        self.assertNotIn(3, ops[1].disqualified)
        self.assertEqual(bad, ops[2]._complaints[(3, 2)]["share"])
        self.assertIn("board_entry", ops[2].equivocations[-1])
        for op in ops.values():
            op.close_complaint_phase()
        responses = ops[2].respond_to_complaints()
        self.assertEqual(1, len(responses))
        self.deliver(ops, responses[0])
        for op in ops.values():
            op.close_response_phase()
        self.assertEqual([1, 2, 3], ops[1].finalize()[1]["qualified"])
        self.assertEqual([1, 2], ops[2].finalize()[1]["qualified"])

    def test_split_view_response_caught_by_board(self):
        # Dealer 2 repairs correctly on the board (delivered
        # to operator 1 only) and shows complainer 3 a
        # different, invalid response off the board. The
        # complainer catches it against the board entry; the
        # dealer is disqualified, so the divergent response
        # does not save it -- no repaired outcome.
        ops = self.board_ops()
        _bad, hooks = self.bad_share_hooks()
        commitments = self.commit_and_share(ops, hooks)
        ops[1].close_share_phase()
        ops[2].close_share_phase()
        complaint = ops[3].close_share_phase()[0]
        self.deliver(ops, complaint)
        for op in ops.values():
            op.close_complaint_phase()
        response = ops[2].respond_to_complaints()[0]
        self.assertEqual({1: "accepted"},
                         self.deliver(ops, response, to={1}))
        fork = self.fork_operator(2, commitments)
        fork.close_share_phase()
        fork.receive(copy.deepcopy(complaint))
        fork.close_complaint_phase()
        divergent = fork.respond_to_complaints(
            response_overrides={
                3: self.correct_share(2, 3) + 9})[0]
        self.assertEqual({3: "equivocation"},
                         self.deliver(ops, divergent, to={3}))
        self.assertIn(2, ops[3].disqualified)
        self.assertNotIn(2, ops[1].disqualified)
        for op in ops.values():
            op.close_response_phase()
        transcript = ops[3].finalize()[1]
        self.assertEqual([1, 3], transcript["qualified"])
        self.assertEqual(
            "ignored_dealer_already_disqualified",
            transcript["complaints"][0]["outcome"])
        self.assertEqual([1, 2, 3], ops[1].finalize()[1]["qualified"])

    def test_unposted_complaint_not_recorded(self):
        ops = self.board_ops()
        _bad, hooks = self.bad_share_hooks()
        commitments = self.commit_and_share(ops, hooks)
        ops[1].close_share_phase()
        ops[2].close_share_phase()
        # The complainer itself stays silent on the board; an
        # off-board complaint envelope is not recorded, so no
        # repair is owed in the recipient's view.
        self.assertEqual([], ops[3].close_share_phase(
            omit_complaints={2}))
        fork = self.fork_operator(3, commitments)
        # Complaints against dealers 1 then 2; the dealer-2
        # envelope is the unposted one delivered below.
        unposted = fork.close_share_phase()[1]
        self.assertEqual({1: "unposted"},
                         self.deliver(ops, unposted, to={1}))
        self.assertEqual({}, ops[1]._complaints)
        self.assertNotIn(2, ops[1].disqualified)
        self.assertNotIn(3, ops[1].disqualified)
        for op in ops.values():
            op.close_complaint_phase()
            self.assertEqual([], op.respond_to_complaints())
            op.close_response_phase()
        transcript = ops[1].finalize()[1]
        self.assertEqual([1, 2, 3], transcript["qualified"])
        self.assertEqual([], transcript["complaints"])

    def test_unposted_response_does_not_repair(self):
        ops = self.board_ops()
        _bad, hooks = self.bad_share_hooks()
        commitments = self.commit_and_share(ops, hooks)
        ops[1].close_share_phase()
        ops[2].close_share_phase()
        complaint = ops[3].close_share_phase()[0]
        self.deliver(ops, complaint)
        for op in ops.values():
            op.close_complaint_phase()
        # The correct repair, but only as an off-board
        # envelope: not recorded, so the complaint is
        # unrepaired at the deadline and the dealer falls.
        fork = self.fork_operator(2, commitments)
        fork.close_share_phase()
        fork.receive(copy.deepcopy(complaint))
        fork.close_complaint_phase()
        unposted = fork.respond_to_complaints()[0]
        self.assertEqual({1: "unposted", 3: "unposted"},
                         self.deliver(ops, unposted))
        self.assertEqual({}, ops[1]._responses)
        self.assertEqual({}, ops[3]._responses)
        for op in ops.values():
            op.close_response_phase()
        for i in (1, 3):
            transcript = ops[i].finalize()[1]
            self.assertEqual([1, 3], transcript["qualified"])
            self.assertEqual(
                "dealer_disqualified_no_response",
                transcript["complaints"][0]["outcome"])

    def test_conflicting_preposted_complaint_aborts_broadcast(self):
        for author in (3, 1):  # own signature, then squatting
            with self.subTest(author=author):
                self.setUp()
                ops = self.board_ops()
                _bad, hooks = self.bad_share_hooks()
                self.board.post(
                    author, dkg_transport.complaint_slot(3, 2),
                    b"pre-posted-other-complaint",
                    self.secrets[author])
                self.commit_and_share(ops, hooks)
                ops[1].close_share_phase()
                ops[2].close_share_phase()
                # Aborted: no envelope is sent unposted.
                self.assertEqual([], ops[3].close_share_phase())
                self.assertEqual(
                    b"pre-posted-other-complaint".hex(),
                    self.board.get(
                        dkg_transport.complaint_slot(3, 2))
                    ["payload"])
                if author == 3:
                    self.assertIn(3, ops[3].disqualified)
                    evidence = ops[3].equivocations[-1][
                        "board_evidence"]
                    self.assertTrue(
                        bulletin_board.verify_equivocation(
                            self.roster, self.session, evidence))
                else:
                    self.assertIn(1, ops[3].disqualified)
                    self.assertNotIn(3, ops[3].disqualified)
                    with self.assertRaises(
                            bulletin_board.BulletinBoardError):
                        bulletin_board.verify_equivocation(
                            self.roster, self.session,
                            ops[3].equivocations[-1]["board_evidence"])

    def test_conflicting_preposted_response_aborts_broadcast(self):
        for author in (2, 1):  # own signature, then squatting
            with self.subTest(author=author):
                self.setUp()
                ops = self.board_ops()
                _bad, hooks = self.bad_share_hooks()
                self.commit_and_share(ops, hooks)
                ops[1].close_share_phase()
                ops[2].close_share_phase()
                complaint = ops[3].close_share_phase()[0]
                self.deliver(ops, complaint)
                for op in ops.values():
                    op.close_complaint_phase()
                self.board.post(
                    author, dkg_transport.response_slot(2, 3),
                    b"pre-posted-other-response",
                    self.secrets[author])
                # Aborted: no envelope is sent unposted, and
                # the complaint stays unrepaired for everyone.
                self.assertEqual([], ops[2].respond_to_complaints())
                if author == 2:
                    self.assertIn(2, ops[2].disqualified)
                    evidence = ops[2].equivocations[-1][
                        "board_evidence"]
                    self.assertTrue(
                        bulletin_board.verify_equivocation(
                            self.roster, self.session, evidence))
                else:
                    self.assertIn(1, ops[2].disqualified)
                    self.assertNotIn(2, ops[2].disqualified)
                for op in ops.values():
                    op.close_response_phase()
                transcript = ops[1].finalize()[1]
                self.assertEqual([1, 3], transcript["qualified"])
                self.assertEqual(
                    "dealer_disqualified_no_response",
                    transcript["complaints"][0]["outcome"])

    def test_conflicted_broadcast_does_not_take_batch_down(self):
        # Complaint batch: complainer 3 owes complaints
        # against dealers 1 and 2; the dealer-1 slot is
        # squatted, the dealer-2 complaint still goes out.
        ops = self.board_ops()
        hooks = {1: {"share_overrides":
                     {3: self.correct_share(1, 3) + 1}},
                 2: {"share_overrides":
                     {3: self.correct_share(2, 3) + 1}}}
        self.board.post(2, dkg_transport.complaint_slot(3, 1),
                        b"squatted", self.secrets[2])
        self.commit_and_share(ops, hooks)
        ops[1].close_share_phase()
        ops[2].close_share_phase()
        complaints = ops[3].close_share_phase()
        self.assertEqual(1, len(complaints))
        self.assertIsNotNone(
            self.board.get(dkg_transport.complaint_slot(3, 2)))
        self.assertEqual({1: "accepted", 2: "accepted"},
                         self.deliver(ops, complaints[0]))

        # Response batch: dealer 2 owes repairs to complainers
        # 1 and 3; the complainer-1 slot is squatted, the
        # complainer-3 repair still goes out (the dealer
        # still falls for the unrepaired complaint).
        self.setUp()
        ops = self.board_ops()
        hooks = {2: {"share_overrides": {
            1: self.correct_share(2, 1) + 1,
            3: self.correct_share(2, 3) + 1}}}
        self.commit_and_share(ops, hooks)
        first = ops[1].close_share_phase()[0]
        ops[2].close_share_phase()
        second = ops[3].close_share_phase()[0]
        self.deliver(ops, first)
        self.deliver(ops, second)
        for op in ops.values():
            op.close_complaint_phase()
        self.board.post(3, dkg_transport.response_slot(2, 1),
                        b"squatted", self.secrets[3])
        responses = ops[2].respond_to_complaints()
        self.assertEqual(1, len(responses))
        self.assertIsNotNone(
            self.board.get(dkg_transport.response_slot(2, 3)))
        self.assertEqual({1: "accepted", 3: "accepted"},
                         self.deliver(ops, responses[0]))

    def test_false_complaint_over_board_disqualifies_complainer(self):
        ops = self.board_ops()
        self.commit_and_share(ops)
        ops[1].close_share_phase()
        ops[2].close_share_phase()
        complaint = ops[3].close_share_phase(
            complaint_overrides={2: self.correct_share(2, 3)})[0]
        self.assertIsNotNone(
            self.board.get(dkg_transport.complaint_slot(3, 2)))
        self.deliver(ops, complaint)
        for op in ops.values():
            op.close_complaint_phase()
        # Provably false: no repair is owed, board or not.
        self.assertEqual([], ops[2].respond_to_complaints())
        for op in ops.values():
            op.close_response_phase()
        transcript = ops[1].finalize()[1]
        self.assertEqual([1, 2], transcript["qualified"])
        self.assertIn("false complaint", transcript["disqualified"][3])
        self.assertEqual(
            "false_complaint_complainer_disqualified",
            transcript["complaints"][0]["outcome"])

    def test_late_board_complaint_stays_late(self):
        ops = self.board_ops()
        _bad, hooks = self.bad_share_hooks()
        self.commit_and_share(ops, hooks)
        ops[1].close_share_phase()
        ops[2].close_share_phase()
        complaint = ops[3].close_share_phase()[0]
        self.deliver(ops, complaint, to={2})
        for op in ops.values():
            op.close_complaint_phase()
        # Board-matched but past operator 1's deadline: late,
        # excluded, not resurrected by the board entry.
        self.assertEqual({1: "accepted"},
                         self.deliver(ops, complaint, to={1}))
        self.assertTrue(ops[1]._complaints[(3, 2)]["late"])
        response = ops[2].respond_to_complaints()[0]
        self.deliver(ops, response)
        for op in ops.values():
            op.close_response_phase()
        transcript = ops[1].finalize()[1]
        self.assertEqual([1, 2, 3], transcript["qualified"])
        self.assertEqual("ignored_late_complaint",
                         transcript["complaints"][0]["outcome"])

    def test_late_board_response_repairs_nothing(self):
        ops = self.board_ops()
        _bad, hooks = self.bad_share_hooks()
        commitments = self.commit_and_share(ops, hooks)
        ops[1].close_share_phase()
        ops[2].close_share_phase()
        complaint = ops[3].close_share_phase()[0]
        self.deliver(ops, complaint)
        for op in ops.values():
            op.close_complaint_phase()
        response = ops[2].respond_to_complaints()[0]
        self.deliver(ops, response, to={1})
        # Past operator 3's response deadline: board-matched
        # but recorded as no repair, exactly as off the board.
        ops[3].close_response_phase()
        self.assertEqual({3: "accepted"},
                         self.deliver(ops, response, to={3}))
        self.assertNotIn((2, 3), ops[3]._responses)
        ops[1].close_response_phase()
        ops[2].close_response_phase()
        transcript = ops[3].finalize()[1]
        self.assertEqual([1, 3], transcript["qualified"])
        self.assertEqual("dealer_disqualified_no_response",
                         transcript["complaints"][0]["outcome"])
        self.assertEqual([1, 2, 3], ops[1].finalize()[1]["qualified"])


if __name__ == "__main__":
    unittest.main()
