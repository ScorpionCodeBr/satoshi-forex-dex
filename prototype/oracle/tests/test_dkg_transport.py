import copy
import hashlib
import unittest

from prototype.oracle import dkg_transport, frost, transport
from prototype.oracle.bip340 import pubkey_from_secret, schnorr_verify

MSG = b"SFD phase2 DKG over transport"


def deterministic_coeffs(threshold, participants):
    # Small coefficients keep the pure-Python point arithmetic
    # fast while every dealer still deals a distinct polynomial.
    return {d: [1000 * d + 100 * j + 17 for j in range(threshold)]
            for d in range(1, participants + 1)}


def correct_share(coeffs, dealer, recipient):
    return sum(c * recipient ** j
               for j, c in enumerate(coeffs[dealer])) % frost._N


def expected_group_pubkey(coeffs, qualified):
    point = None
    for dealer in qualified:
        point = frost._point_add(
            point, frost._point_mul(coeffs[dealer][0]))
    return point[0].to_bytes(32, "big")  # x-only, flip-independent


class Harness:
    """Operators plus a relay that delivers envelopes as told.

    Broadcast delivery goes to every operator except the sender
    unless `to` restricts it (a dropping relay); nothing is
    delivered unless a stage method or the test delivers it, so
    each operator's view is exactly the envelopes it received.
    """

    def __init__(self, threshold=3, participants=5,
                 context=b"normal-tier"):
        self.threshold = threshold
        self.participants = participants
        self.coeffs = deterministic_coeffs(threshold, participants)
        self.secrets = {
            i: hashlib.sha256(f"sfd-operator-{i}".encode()).digest()
            for i in range(1, participants + 1)}
        self.roster = transport.Roster(
            {i: pubkey_from_secret(s)
             for i, s in self.secrets.items()})
        self.session = transport.session_id(
            self.roster, "dkg", context)
        self.ops = {
            i: dkg_transport.DkgOperator(
                self.roster, self.session, i, self.secrets[i],
                threshold, coeffs=self.coeffs[i])
            for i in range(1, participants + 1)}

    def deliver_broadcast(self, env, to=None):
        results = {}
        for i, op in self.ops.items():
            if i == env["sender"] or (to is not None and i not in to):
                continue
            results[i] = op.receive(copy.deepcopy(env))
        return results

    def commitments(self, hooks=None):
        hooks = hooks or {}
        envs = {i: op.broadcast_commitment(**hooks.get(i, {}))
                for i, op in self.ops.items()}
        for env in envs.values():
            self.deliver_broadcast(env)
        for op in self.ops.values():
            op.close_commitment_phase()
        return envs

    def shares(self, hooks=None):
        hooks = hooks or {}
        sent = {}
        for i, op in self.ops.items():
            sent[i] = op.send_shares(**hooks.get(i, {}))
            for recipient, env in sent[i]:
                self.ops[recipient].receive(copy.deepcopy(env))
        return sent

    def complaints(self, hooks=None):
        hooks = hooks or {}
        envs = {}
        for i, op in self.ops.items():
            envs[i] = op.close_share_phase(**hooks.get(i, {}))
            for env in envs[i]:
                self.deliver_broadcast(env)
        for op in self.ops.values():
            op.close_complaint_phase()
        return envs

    def responses(self, hooks=None):
        hooks = hooks or {}
        envs = {}
        for i, op in self.ops.items():
            envs[i] = op.respond_to_complaints(**hooks.get(i, {}))
            for env in envs[i]:
                self.deliver_broadcast(env)
        for op in self.ops.values():
            op.close_response_phase()
        return envs

    def run(self, *, commitment_hooks=None, share_hooks=None,
            complaint_hooks=None, response_hooks=None):
        self.commitments(commitment_hooks)
        self.shares(share_hooks)
        self.complaints(complaint_hooks)
        self.responses(response_hooks)
        return self.finalize_all()

    def finalize_all(self, ids=None):
        ids = ids or sorted(self.ops)
        return {i: self.ops[i].finalize() for i in ids}


def assert_agree(test, results, coeffs, qualified):
    pubkeys = {share.group_pubkey for share, _ in results.values()}
    test.assertEqual(len(pubkeys), 1)
    test.assertEqual(
        pubkeys.pop(), expected_group_pubkey(coeffs, qualified))
    for _share, transcript in results.values():
        test.assertEqual(transcript["qualified"], qualified)


def sign_with(shares, signer_ids):
    sessions = {i: frost.SigningSession(shares[i],
                                        nonces=(1000 + i, 2000 + i))
                for i in signer_ids}
    commitments = {i: s.commitment for i, s in sessions.items()}
    group_pubkey = shares[signer_ids[0]].group_pubkey
    z = {i: s.sign_share(MSG, commitments)
         for i, s in sessions.items()}
    return frost.aggregate(MSG, commitments, z, group_pubkey), \
        group_pubkey


class DkgTransportTest(unittest.TestCase):
    def test_equivalence_with_in_process_dkg_and_signing(self):
        # Same polynomials through both DKGs: same group key and
        # same secret shares, then the transport shares sign.
        h = Harness(threshold=5, participants=7)
        results = h.run()
        assert_agree(self, results, h.coeffs, [1, 2, 3, 4, 5, 6, 7])
        in_process, transcript = frost.dkg_with_transcript(
            5, 7, dealer_coeffs=h.coeffs)
        self.assertEqual(transcript["qualified"],
                         [1, 2, 3, 4, 5, 6, 7])
        for i in range(1, 8):
            self.assertEqual(results[i][0].group_pubkey,
                             in_process[i].group_pubkey)
            self.assertEqual(results[i][0]._secret_share,
                             in_process[i]._secret_share)
        shares = {i: results[i][0] for i in results}
        sig, pub = sign_with(shares, [2, 3, 4, 5, 6])
        self.assertTrue(
            schnorr_verify(pub, hashlib.sha256(MSG).digest(), sig))
        # Isolation: operator 1 holds only its own polynomial and
        # the shares addressed to it, never dealer 2's share for
        # operator 3.
        self.assertEqual(h.ops[1]._coeffs, h.coeffs[1])
        self.assertEqual(sorted(h.ops[1]._received), [2, 3, 4, 5, 6, 7])
        self.assertNotIn(correct_share(h.coeffs, 2, 3),
                         h.ops[1]._received.values())

    def test_bad_share_repaired_by_dealer_broadcast(self):
        h = Harness()
        bad = (correct_share(h.coeffs, 2, 4) + 1) % frost._N
        results = h.run(share_hooks={2: {"share_overrides": {4: bad}}})
        assert_agree(self, results, h.coeffs, [1, 2, 3, 4, 5])
        for _share, transcript in results.values():
            self.assertEqual(transcript["complaints"], [{
                "complainer": 4, "dealer": 2,
                "outcome": "repaired_by_dealer_broadcast"}])
        shares = {i: results[i][0] for i in results}
        sig, pub = sign_with(shares, [1, 3, 4])
        self.assertTrue(
            schnorr_verify(pub, hashlib.sha256(MSG).digest(), sig))

    def test_bad_share_invalid_response_disqualifies_dealer(self):
        h = Harness()
        bad = (correct_share(h.coeffs, 2, 4) + 1) % frost._N
        results = h.run(
            share_hooks={2: {"share_overrides": {4: bad}}},
            response_hooks={2: {"response_overrides": {4: bad}}})
        assert_agree(self, results, h.coeffs, [1, 3, 4, 5])
        for _share, transcript in results.values():
            self.assertIn("invalid complaint response",
                          transcript["disqualified"][2])
        # Disqualified dealer 2 stays a participant and can sign
        # with shares from the qualified dealers.
        shares = {i: results[i][0] for i in results}
        sig, pub = sign_with(shares, [2, 3, 4])
        self.assertTrue(
            schnorr_verify(pub, hashlib.sha256(MSG).digest(), sig))

    def test_missing_share_no_response_disqualifies_dealer(self):
        # Absence at the deadline is the rule, not proof: the
        # relay dropping the share and the dealer never sending
        # it look identical to operator 4, and a dealer that
        # also does not repair by broadcast is disqualified.
        h = Harness()
        results = h.run(
            share_hooks={2: {"omit": {4}}},
            response_hooks={2: {"omit": {4}}})
        assert_agree(self, results, h.coeffs, [1, 3, 4, 5])
        for _share, transcript in results.values():
            self.assertEqual(transcript["complaints"], [{
                "complainer": 4, "dealer": 2,
                "outcome": "dealer_disqualified_no_response"}])

    def test_false_complaint_disqualifies_complainer(self):
        h = Harness()
        valid = correct_share(h.coeffs, 2, 4)
        results = h.run(complaint_hooks={
            4: {"complaint_overrides": {2: valid}}})
        assert_agree(self, results, h.coeffs, [1, 2, 3, 5])
        for _share, transcript in results.values():
            self.assertIn("false complaint",
                          transcript["disqualified"][4])
            self.assertEqual(transcript["complaints"][0]["outcome"],
                             "false_complaint_complainer_"
                             "disqualified")

    def test_forged_complaint_forces_repair_not_disqualification(self):
        # Operator 4 received a valid share but complains with a
        # forged invalid one. Nobody can prove what it received,
        # so the bound is the dealer's broadcast repair: dealer
        # 2 stays qualified and the revealed share is the one
        # operator 4 already held.
        h = Harness()
        forged = (correct_share(h.coeffs, 2, 4) + 7) % frost._N
        results = h.run(complaint_hooks={
            4: {"complaint_overrides": {2: forged}}})
        assert_agree(self, results, h.coeffs, [1, 2, 3, 4, 5])
        for _share, transcript in results.values():
            self.assertEqual(transcript["complaints"][0]["outcome"],
                             "repaired_by_dealer_broadcast")

    def test_invalid_pok_and_identity_commitment_disqualify(self):
        h = Harness()
        forged_pok = (frost._point_mul(12345), 999)
        identity = [None] + [frost._point_mul(c)
                             for c in h.coeffs[5][1:]]
        results = h.run(commitment_hooks={
            4: {"pok_override": forged_pok},
            5: {"commitment_override": identity}})
        # QUAL = 3 = threshold exactly: the DKG still completes,
        # and disqualified dealers dealt no shares anyone used.
        assert_agree(self, results, h.coeffs, [1, 2, 3])
        for _share, transcript in results.values():
            self.assertEqual(transcript["disqualified"][4],
                             "invalid proof of knowledge")
            self.assertEqual(transcript["disqualified"][5],
                             "identity constant-term commitment")

    def test_wrong_commitment_count_disqualifies(self):
        h = Harness()
        short = [frost._point_mul(c) for c in h.coeffs[5][:2]]
        results = h.run(commitment_hooks={
            5: {"commitment_override": short}})
        assert_agree(self, results, h.coeffs, [1, 2, 3, 4])
        for _share, transcript in results.values():
            self.assertEqual(transcript["disqualified"][5],
                             "wrong commitment count")

    def test_abort_below_threshold_qualified(self):
        h = Harness()
        forged_pok = (frost._point_mul(12345), 999)
        h.commitments({i: {"pok_override": forged_pok}
                       for i in (3, 4, 5)})
        h.shares()
        h.complaints()
        h.responses()
        with self.assertRaises(dkg_transport.DkgTransportError):
            h.ops[1].finalize()

    def test_tampered_share_envelope_is_missing_then_repaired(self):
        h = Harness()
        h.commitments()
        for i, op in h.ops.items():
            for recipient, env in op.send_shares():
                if i == 2 and recipient == 4:
                    env = copy.deepcopy(env)
                    env["payload"] = "00" * 32  # relay tampering
                    with self.assertRaises(transport.TransportError):
                        h.ops[4].receive(env)
                    continue
                h.ops[recipient].receive(copy.deepcopy(env))
        h.complaints()
        h.responses()
        results = h.finalize_all()
        assert_agree(self, results, h.coeffs, [1, 2, 3, 4, 5])
        self.assertEqual(results[1][1]["complaints"][0]["outcome"],
                         "repaired_by_dealer_broadcast")

    def test_share_to_wrong_recipient_complains_and_repairs(self):
        # Dealer 2 addresses operator 4's share to operator 3
        # and sends operator 3 nothing of its own. Operator 3
        # can tell from the payload it is not theirs and
        # complains with None (never broadcasting operator 4's
        # share); operator 4 complains missing; the dealer
        # repairs both by broadcast.
        h = Harness()
        results = h.run(share_hooks={
            2: {"omit": {3}, "misdirect": {4: 3}}})
        assert_agree(self, results, h.coeffs, [1, 2, 3, 4, 5])
        outcomes = {(c["complainer"], c["dealer"]): c["outcome"]
                    for c in results[1][1]["complaints"]}
        self.assertEqual(outcomes, {
            (3, 2): "repaired_by_dealer_broadcast",
            (4, 2): "repaired_by_dealer_broadcast"})

    def test_replay_across_tier_wrong_inbox_and_duplicate(self):
        h = Harness()
        envs = {i: op.broadcast_commitment()
                for i, op in h.ops.items()}
        # Identical redelivery is an idempotent duplicate.
        self.assertEqual(h.ops[2].receive(copy.deepcopy(envs[1]))
                         ["status"], "accepted")
        self.assertEqual(h.ops[2].receive(copy.deepcopy(envs[1]))
                         ["status"], "duplicate")
        # The same roster in another tier session: replay fails.
        stress = dkg_transport.DkgOperator(
            h.roster,
            transport.session_id(h.roster, "dkg", b"stress-tier"),
            2, h.secrets[2], h.threshold, coeffs=h.coeffs[2])
        with self.assertRaises(transport.TransportError):
            stress.receive(copy.deepcopy(envs[1]))
        for env in envs.values():
            h.deliver_broadcast(env)
        for op in h.ops.values():
            op.close_commitment_phase()
        # A confidential share replayed to another operator's
        # inbox is refused: it is addressed to exactly one.
        sent = h.ops[2].send_shares()
        share_env = dict(sent)[4]
        with self.assertRaises(transport.TransportError):
            h.ops[3].receive(copy.deepcopy(share_env))
        self.assertEqual(h.ops[4].receive(copy.deepcopy(share_env))
                         ["status"], "accepted")

    def test_equivocating_commitments_disqualify_on_evidence(self):
        h = Harness()
        envs = {i: op.broadcast_commitment()
                for i, op in h.ops.items()}
        # A forked dealer-2 state (same identity, other
        # polynomial) broadcasts different commitments: same
        # seq/chain slot, different signed bytes.
        fork = dkg_transport.DkgOperator(
            h.roster, h.session, 2, h.secrets[2], h.threshold,
            coeffs=[9999, 8888, 7777])
        fork_env = fork.broadcast_commitment()
        for i in (1, 3):
            h.ops[i].receive(copy.deepcopy(envs[2]))
        for i in (4, 5):
            h.ops[i].receive(copy.deepcopy(fork_env))
        # Cross-delivery gives every honest operator both signed
        # envelopes: equivocation evidence, dealer disqualified.
        for i in (4, 5):
            self.assertEqual(
                h.ops[i].receive(copy.deepcopy(envs[2]))["status"],
                "equivocation")
        for i in (1, 3):
            self.assertEqual(
                h.ops[i].receive(copy.deepcopy(fork_env))["status"],
                "equivocation")
        for i in (1, 3, 4, 5):
            self.assertIn("equivocating",
                          h.ops[i].disqualified[2])
            evidence = h.ops[i].equivocations[-1]
            self.assertNotEqual(evidence["first"],
                                evidence["second"])
        for i in (1, 3, 4, 5):
            h.deliver_broadcast(envs[i])
        for op in h.ops.values():
            op.close_commitment_phase()
        h.shares()
        h.complaints()
        h.responses()
        results = h.finalize_all([1, 3, 4, 5])
        assert_agree(self, results, h.coeffs, [1, 3, 4, 5])

    def test_dropped_complaint_diverges_views_honestly(self):
        # Broadcast is addressed-to-all, not reliable broadcast:
        # if the relay drops operator 4's complaint to dealer 2
        # only, dealer 2 never repairs, the operators who saw
        # the complaint disqualify it, and dealer 2's own view
        # still qualifies it. Views diverge; nobody silently
        # agrees on a wrong key. This is the stated limit.
        h = Harness()
        h.commitments()
        bad = (correct_share(h.coeffs, 2, 4) + 1) % frost._N
        h.shares({2: {"share_overrides": {4: bad}}})
        for i, op in h.ops.items():
            for env in op.close_share_phase():
                h.deliver_broadcast(env, to={1, 3, 5})
        for op in h.ops.values():
            op.close_complaint_phase()
        h.responses()
        honest = h.finalize_all([1, 3, 4, 5])
        assert_agree(self, honest, h.coeffs, [1, 3, 4, 5])
        dealer_share, dealer_transcript = h.ops[2].finalize()
        self.assertEqual(dealer_transcript["qualified"],
                         [1, 2, 3, 4, 5])
        self.assertNotEqual(dealer_share.group_pubkey,
                            honest[1][0].group_pubkey)

    def test_silent_recipient_cannot_finalize(self):
        # Operator 4 got a bad share and never complains: the
        # others finalize with dealer 2 qualified, but operator
        # 4 holds no valid share from dealer 2 and must raise
        # instead of deriving a share that would not verify.
        h = Harness()
        bad = (correct_share(h.coeffs, 2, 4) + 1) % frost._N
        h.commitments()
        h.shares({2: {"share_overrides": {4: bad}}})
        h.complaints({4: {"omit_complaints": {2}}})
        h.responses()
        results = h.finalize_all([1, 2, 3, 5])
        assert_agree(self, results, h.coeffs, [1, 2, 3, 4, 5])
        with self.assertRaises(dkg_transport.DkgTransportError):
            h.ops[4].finalize()


if __name__ == "__main__":
    unittest.main()
