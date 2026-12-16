import copy
import hashlib
import json
import unittest

from prototype.oracle import (
    bulletin_board, dkg_transport, frost, reshare_transport, transport)
from prototype.oracle.bip340 import pubkey_from_secret
from prototype.oracle.tests.test_reshare_transport import (
    Harness, assert_refreshed, delta_share)


def board_harness(**kwargs):
    """Reshare harness (3-of-5) with every operator on one board.

    The board context is the resharing session, which already
    binds roster, tier, oracle set, epoch, group key and the
    pinned old verification shares.
    """
    harness = Harness(**kwargs)
    harness.board = bulletin_board.BulletinBoard(
        harness.roster, harness.session)
    harness.ops = {
        i: harness.make_operator(i, board=harness.board)
        for i in harness.ops}
    return harness


def fork_operator(harness, i, commitments=None, coeffs=None):
    # A second state for the same identity, off the board: the
    # split-view / unposted sender. Its commitment envelope is
    # never delivered; given the other operators' commitment
    # envelopes it sees them before closing phase 1, so its
    # later rounds still issue.
    overrides = {} if coeffs is None else {"coeffs": coeffs}
    fork = harness.make_operator(i, **overrides)
    fork.broadcast_commitment()
    if commitments:
        for j, env in commitments.items():
            if j != i:
                fork.receive(copy.deepcopy(env))
    fork.close_commitment_phase()
    return fork


def bad_share_hooks(harness, dealer=2, recipient=4):
    bad = (delta_share(harness.deltas, dealer, recipient) + 1) \
        % frost._N
    return bad, {dealer: {"share_overrides": {recipient: bad}}}


class ReshareBulletinTest(unittest.TestCase):
    def test_slot_names_namespaced_and_board_binding_refused(self):
        self.assertEqual("reshare_commitment:2",
                         reshare_transport.reshare_commitment_slot(2))
        self.assertEqual("reshare_complaint:4:2",
                         reshare_transport.reshare_complaint_slot(4, 2))
        self.assertEqual("reshare_response:2:4",
                         reshare_transport.reshare_response_slot(2, 4))
        # Namespaced away from the DKG slots, and unambiguous in
        # the ids they bind.
        self.assertNotEqual(
            reshare_transport.reshare_commitment_slot(2),
            dkg_transport.commitment_slot(2))
        self.assertNotEqual(
            reshare_transport.reshare_complaint_slot(1, 23),
            reshare_transport.reshare_complaint_slot(12, 3))
        for bad in ("1:2", "3", True, 0, -1, 1.5, None):
            with self.assertRaises(
                    reshare_transport.ReshareTransportError):
                reshare_transport.reshare_complaint_slot(bad, 2)
            with self.assertRaises(
                    reshare_transport.ReshareTransportError):
                reshare_transport.reshare_response_slot(2, bad)
        harness = board_harness()
        foreign_context = bulletin_board.BulletinBoard(
            harness.roster, "another-session")
        with self.assertRaises(
                reshare_transport.ReshareTransportError):
            harness.make_operator(1, board=foreign_context)
        other_secrets = {
            i: hashlib.sha256(f"other-{i}".encode()).digest()
            for i in range(1, 6)}
        other_roster = transport.Roster(
            {i: pubkey_from_secret(s)
             for i, s in other_secrets.items()})
        foreign_roster = bulletin_board.BulletinBoard(
            other_roster, harness.session)
        with self.assertRaises(
                reshare_transport.ReshareTransportError):
            harness.make_operator(1, board=foreign_roster)
        with self.assertRaises(
                reshare_transport.ReshareTransportError):
            harness.make_operator(1, board="not-a-board")

    def test_honest_board_reshare_same_group_key_no_private_shares(self):
        harness = board_harness()
        results = harness.run()
        assert_refreshed(self, harness, results, [1, 2, 3, 4, 5])
        for _share, transcript in results.values():
            self.assertEqual({}, transcript["disqualified"])
            self.assertEqual([], transcript["complaints"])
        # Exactly the commitment broadcasts are posted; the
        # private subshare round never reaches the board.
        self.assertEqual(
            {f"reshare_commitment:{i}" for i in range(1, 6)},
            {e["slot"] for e in harness.board.entries()})

    def test_board_complaint_and_response_repair_finalizes(self):
        harness = board_harness()
        _bad, hooks = bad_share_hooks(harness)
        results = harness.run(share_hooks=hooks)
        # One revealed subshare stays under the threshold-1
        # bound at threshold 3, so dealer 2 stays qualified.
        assert_refreshed(self, harness, results, [1, 2, 3, 4, 5])
        for _share, transcript in results.values():
            self.assertEqual([{
                "complainer": 4, "dealer": 2,
                "outcome": "repaired_by_dealer_broadcast"}],
                transcript["complaints"])
        self.assertEqual(
            {f"reshare_commitment:{i}" for i in range(1, 6)}
            | {"reshare_complaint:4:2", "reshare_response:2:4"},
            {e["slot"] for e in harness.board.entries()})
        complaint = harness.board.get("reshare_complaint:4:2")
        response = harness.board.get("reshare_response:2:4")
        self.assertEqual(4, complaint["author"])
        self.assertEqual(2, response["author"])

    def test_identical_preposted_complaint_repost_idempotent(self):
        harness = board_harness()
        bad, hooks = bad_share_hooks(harness)
        payload = json.dumps(
            {"v": 1, "dealer": 2, "tier": harness.tier,
             "oracle_set_id": harness.oracle_set_id,
             "epoch": harness.epoch,
             "group_pubkey": harness.group_pubkey.hex(),
             "share": bad.to_bytes(32, "big").hex()},
            sort_keys=True, separators=(",", ":")).encode()
        harness.board.post(
            4, reshare_transport.reshare_complaint_slot(4, 2),
            payload, harness.secrets[4])
        harness.commitments()
        harness.shares(hooks)
        for i in (1, 2, 3, 5):
            self.assertEqual([], harness.ops[i].close_share_phase())
        before = len(harness.board)
        complaints = harness.ops[4].close_share_phase()
        self.assertEqual(1, len(complaints))
        self.assertEqual(before, len(harness.board))
        self.assertEqual(payload.hex(), complaints[0]["payload"])
        self.assertEqual(
            {1: "accepted", 2: "accepted", 3: "accepted",
             5: "accepted"},
            {i: r["status"] for i, r in
             harness.deliver_broadcast(complaints[0]).items()})

    def test_split_view_divergent_commitment_caught_by_board(self):
        # Without a board: dealer 1 shows commitment A to
        # operator 2 and a different commitment B to operator
        # 3; each subset accepts and nobody can disqualify it.
        plain = Harness()
        env_a = plain.ops[1].broadcast_commitment()
        alt_dealer = plain.make_operator(1, coeffs=[0, 777, 888])
        env_b = alt_dealer.broadcast_commitment()
        self.assertEqual("accepted",
                         plain.ops[2].receive(copy.deepcopy(env_a))
                         ["status"])
        self.assertEqual("accepted",
                         plain.ops[3].receive(copy.deepcopy(env_b))
                         ["status"])
        self.assertNotIn(1, plain.ops[2].disqualified)
        self.assertNotIn(1, plain.ops[3].disqualified)

        # With the board: A is posted before delivery, so
        # operator 3 -- who still only ever receives B --
        # catches the equivocation, and the board payload
        # stands as the first-seen commitment.
        harness = board_harness()
        board_env_a = harness.ops[1].broadcast_commitment()
        self.assertEqual(
            "accepted",
            harness.ops[2].receive(copy.deepcopy(board_env_a))
            ["status"])
        self.assertEqual(
            "equivocation",
            harness.ops[3].receive(copy.deepcopy(env_b))["status"])
        self.assertIn(1, harness.ops[3].disqualified)
        self.assertNotIn(1, harness.ops[2].disqualified)
        self.assertIn("board_entry",
                      harness.ops[3].equivocations[-1])
        self.assertEqual(harness.ops[2]._commitments[1],
                         harness.ops[3]._commitments[1])

    def test_board_first_seen_nonidentity_c0_stands(self):
        # Dealer 5 posts a non-identity C0 (a group-key-move
        # attempt) and shows an honest commitment envelope to
        # operator 3. The board payload is recorded first-
        # seen through the unchanged record path, so the C0
        # on the board is what operator 3 holds, and the
        # dealer is disqualified either way it is seen.
        harness = board_harness()
        override = [frost._point_mul(999)] + [
            frost._point_mul(c) for c in harness.deltas[5][1:]]
        board_env = harness.ops[5].broadcast_commitment(
            commitment_override=override)
        self.assertEqual(
            "accepted",
            harness.ops[2].receive(copy.deepcopy(board_env))
            ["status"])
        self.assertIn("non-zero constant-term commitment",
                      harness.ops[2].disqualified[5])
        fork = harness.make_operator(5)
        honest_env = fork.broadcast_commitment()
        self.assertEqual(
            "equivocation",
            harness.ops[3].receive(copy.deepcopy(honest_env))
            ["status"])
        self.assertIn(5, harness.ops[3].disqualified)
        self.assertIsNotNone(harness.ops[3]._commitments[5][0])

    def test_unposted_complaint_owes_no_repair(self):
        harness = board_harness()
        _bad, hooks = bad_share_hooks(harness)
        commitments = harness.commitments()
        harness.shares(hooks)
        for i in (1, 2, 3, 5):
            self.assertEqual([], harness.ops[i].close_share_phase())
        # The complainer itself stays silent on the board; an
        # off-board complaint envelope is not recorded, so no
        # repair is owed in the recipient's view.
        self.assertEqual([], harness.ops[4].close_share_phase(
            omit_complaints={2}))
        fork = fork_operator(harness, 4, commitments)
        # Complaints against dealers 1 then 2; the dealer-2
        # envelope is the unposted one delivered below.
        unposted = fork.close_share_phase(omit_complaints={3, 5})[1]
        self.assertEqual(
            "unposted",
            harness.ops[1].receive(copy.deepcopy(unposted))
            ["status"])
        self.assertEqual({}, harness.ops[1]._complaints)
        self.assertNotIn(2, harness.ops[1].disqualified)
        self.assertNotIn(4, harness.ops[1].disqualified)
        for op in harness.ops.values():
            op.close_complaint_phase()
            self.assertEqual([], op.respond_to_complaints())
            op.close_response_phase()
        transcript = harness.ops[1].finalize()[1]
        self.assertEqual([1, 2, 3, 4, 5], transcript["qualified"])
        self.assertEqual([], transcript["complaints"])

    def test_unposted_response_leaves_dealer_disqualified(self):
        harness = board_harness()
        _bad, hooks = bad_share_hooks(harness)
        commitments = harness.commitments()
        harness.shares(hooks)
        for i in (1, 2, 3, 5):
            self.assertEqual([], harness.ops[i].close_share_phase())
        complaint = harness.ops[4].close_share_phase()[0]
        harness.deliver_broadcast(complaint)
        for op in harness.ops.values():
            op.close_complaint_phase()
        for i in (1, 3, 4, 5):
            self.assertEqual([], harness.ops[i].respond_to_complaints())
        self.assertEqual([], harness.ops[2].respond_to_complaints(
            omit={4}))
        # The correct repair, but only as an off-board
        # envelope: not recorded, so the complaint is
        # unrepaired at the deadline and the dealer falls.
        fork = fork_operator(harness, 2, commitments)
        fork.close_share_phase(omit_complaints={1, 3, 4, 5})
        fork.receive(copy.deepcopy(complaint))
        fork.close_complaint_phase()
        unposted = fork.respond_to_complaints()[0]
        for i in (3, 5):
            self.assertEqual(
                "unposted",
                harness.ops[i].receive(copy.deepcopy(unposted))
                ["status"])
            self.assertEqual({}, harness.ops[i]._responses)
        for op in harness.ops.values():
            op.close_response_phase()
        transcript = harness.ops[3].finalize()[1]
        self.assertEqual([1, 3, 4, 5], transcript["qualified"])
        self.assertEqual(
            "dealer_disqualified_no_response",
            transcript["complaints"][0]["outcome"])

    def test_squatted_slot_aborts_and_squatter_disqualified(self):
        harness = board_harness()
        _bad, hooks = bad_share_hooks(harness)
        commitments = harness.commitments()
        harness.shares(hooks)
        harness.board.post(
            1, reshare_transport.reshare_complaint_slot(4, 2),
            b"squatted", harness.secrets[1])
        for i in (1, 2, 3, 5):
            self.assertEqual([], harness.ops[i].close_share_phase())
        # Aborted: no complaint envelope is sent unposted, and
        # the squatter is disqualified in the complainer's
        # view on the signed board evidence (which, between
        # two authors, is squatting, not equivocation).
        self.assertEqual([], harness.ops[4].close_share_phase())
        self.assertIn("squatted", harness.ops[4].disqualified[1])
        self.assertNotIn(4, harness.ops[4].disqualified)
        with self.assertRaises(bulletin_board.BulletinBoardError):
            bulletin_board.verify_equivocation(
                harness.roster, harness.session,
                harness.ops[4].equivocations[-1]["board_evidence"])
        # A genuine complaint envelope shown to a recipient
        # whose board entry is the squatter's is ignored, not
        # recorded, and disqualifies the squatter there too.
        fork = fork_operator(harness, 4, commitments)
        genuine = fork.close_share_phase(omit_complaints={3, 5})[1]
        self.assertEqual(
            "ignored",
            harness.ops[3].receive(copy.deepcopy(genuine))["status"])
        self.assertEqual({}, harness.ops[3]._complaints)
        self.assertIn("squatted", harness.ops[3].disqualified[1])

    def test_own_prepost_equivocation_evidence_aborts_commitment(self):
        harness = board_harness()
        harness.board.post(
            1, reshare_transport.reshare_commitment_slot(1),
            b"pre-posted-other-commitment", harness.secrets[1])
        with self.assertRaises(
                reshare_transport.ReshareTransportError):
            harness.ops[1].broadcast_commitment()
        self.assertIn(1, harness.ops[1].disqualified)
        evidence = harness.ops[1].equivocations[-1]["board_evidence"]
        self.assertTrue(bulletin_board.verify_equivocation(
            harness.roster, harness.session, evidence))

    def test_conflicted_complaint_batch_still_issues_rest(self):
        # Complainer 4 owes complaints against dealers 1 and
        # 2; the dealer-1 slot is squatted by dealer 2. The
        # aborted broadcast must not take the batch down, and
        # complaints owed are judged at the deadline snapshot:
        # posting the first complaint disqualifies the
        # squatter (dealer 2) in complainer 4's view, which
        # must not cancel the complaint against dealer 2 that
        # other views still need answered.
        harness = board_harness()
        hooks = {
            1: {"share_overrides": {
                4: (delta_share(harness.deltas, 1, 4) + 1)
                % frost._N}},
            2: {"share_overrides": {
                4: (delta_share(harness.deltas, 2, 4) + 1)
                % frost._N}}}
        harness.board.post(
            2, reshare_transport.reshare_complaint_slot(4, 1),
            b"squatted", harness.secrets[2])
        harness.commitments()
        harness.shares(hooks)
        for i in (1, 2, 3, 5):
            self.assertEqual([], harness.ops[i].close_share_phase())
        complaints = harness.ops[4].close_share_phase()
        self.assertEqual(1, len(complaints))
        self.assertIn("squatted", harness.ops[4].disqualified[2])
        self.assertIsNotNone(
            harness.board.get("reshare_complaint:4:2"))
        self.assertEqual(
            {1: "accepted", 2: "accepted", 3: "accepted",
             5: "accepted"},
            {i: r["status"] for i, r in
             harness.deliver_broadcast(complaints[0]).items()})

    def test_false_complaint_over_board_disqualifies_complainer(self):
        harness = board_harness()
        valid = delta_share(harness.deltas, 2, 4)
        results = harness.run(complaint_hooks={
            4: {"complaint_overrides": {2: valid}}})
        # Dealer 2 stays qualified (one revealed subshare is
        # under the threshold-1 bound); complainer 4 loses
        # only its own dealt delta, and no repair was owed or
        # posted.
        assert_refreshed(self, harness, results, [1, 2, 3, 5])
        self.assertIsNotNone(
            harness.board.get("reshare_complaint:4:2"))
        self.assertIsNone(harness.board.get("reshare_response:2:4"))
        for _share, transcript in results.values():
            self.assertIn("false complaint",
                          transcript["disqualified"][4])
            self.assertEqual(
                "false_complaint_complainer_disqualified",
                transcript["complaints"][0]["outcome"])

    def test_excess_reveals_over_board_exclude_dealer(self):
        # Threshold 3: two board-posted repairs make two
        # distinct subshares of dealer 2 public, and two
        # points plus the known zero constant reconstruct its
        # delta polynomial. The contribution is excluded even
        # though every broadcast matched the board.
        harness = board_harness()
        results = harness.run(share_hooks={2: {"omit": {3, 4}}})
        assert_refreshed(self, harness, results, [1, 3, 4, 5])
        for slot in ("reshare_complaint:3:2", "reshare_complaint:4:2",
                     "reshare_response:2:3", "reshare_response:2:4"):
            self.assertIsNotNone(harness.board.get(slot))
        for _share, transcript in results.values():
            self.assertIn("threshold-1 subshares",
                          transcript["disqualified"][2])
            outcomes = {(c["complainer"], c["dealer"]): c["outcome"]
                        for c in transcript["complaints"]}
            self.assertEqual(outcomes, {
                (3, 2): "dealer_disqualified_excess_reveals",
                (4, 2): "dealer_disqualified_excess_reveals"})

    def test_late_board_broadcasts_keep_deadline_meaning(self):
        # Late complaint: board-matched but past operator 1's
        # deadline, so late, excluded, not resurrected by the
        # board entry.
        harness = board_harness()
        _bad, hooks = bad_share_hooks(harness)
        harness.commitments()
        harness.shares(hooks)
        for i in (1, 2, 3, 5):
            self.assertEqual([], harness.ops[i].close_share_phase())
        complaint = harness.ops[4].close_share_phase()[0]
        harness.deliver_broadcast(complaint, to={2})
        for op in harness.ops.values():
            op.close_complaint_phase()
        self.assertEqual(
            "accepted",
            harness.ops[1].receive(copy.deepcopy(complaint))
            ["status"])
        self.assertTrue(harness.ops[1]._complaints[(4, 2)]["late"])
        for i in (1, 3, 4, 5):
            self.assertEqual([], harness.ops[i].respond_to_complaints())
        response = harness.ops[2].respond_to_complaints()[0]
        harness.deliver_broadcast(response)
        for op in harness.ops.values():
            op.close_response_phase()
        transcript = harness.ops[1].finalize()[1]
        self.assertEqual([1, 2, 3, 4, 5], transcript["qualified"])
        self.assertEqual("ignored_late_complaint",
                         transcript["complaints"][0]["outcome"])

        # Late response: board-matched but past the
        # complainer's response deadline, so it repairs
        # nothing there, exactly as off the board.
        harness = board_harness()
        _bad, hooks = bad_share_hooks(harness)
        harness.commitments()
        harness.shares(hooks)
        for i in (1, 2, 3, 5):
            self.assertEqual([], harness.ops[i].close_share_phase())
        complaint = harness.ops[4].close_share_phase()[0]
        harness.deliver_broadcast(complaint)
        for op in harness.ops.values():
            op.close_complaint_phase()
        for i in (1, 3, 4, 5):
            self.assertEqual([], harness.ops[i].respond_to_complaints())
        response = harness.ops[2].respond_to_complaints()[0]
        harness.deliver_broadcast(response, to={1})
        harness.ops[4].close_response_phase()
        self.assertEqual(
            "accepted",
            harness.ops[4].receive(copy.deepcopy(response))
            ["status"])
        self.assertNotIn((2, 4), harness.ops[4]._responses)
        for i in (1, 2, 3, 5):
            harness.ops[i].close_response_phase()
        transcript = harness.ops[4].finalize()[1]
        self.assertEqual([1, 3, 4, 5], transcript["qualified"])
        self.assertEqual("dealer_disqualified_no_response",
                         transcript["complaints"][0]["outcome"])
        self.assertEqual([1, 2, 3, 4, 5],
                         harness.ops[1].finalize()[1]["qualified"])


if __name__ == "__main__":
    unittest.main()
