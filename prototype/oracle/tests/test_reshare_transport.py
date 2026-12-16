import copy
import hashlib
import unittest

from prototype.oracle import frost, reshare_transport, transport
from prototype.oracle.bip340 import pubkey_from_secret, schnorr_verify
from prototype.oracle.dkg_transport import _decode_point

MSG = b"SFD phase2 resharing over transport"
ORACLE_SET_ID = "ab" * 32

# Deterministic starting sharings, cached per shape: the
# refresh operator never mutates the old KeyShare, so tests
# can share one starting sharing per (threshold, participants)
# instead of re-running a DKG for every adversarial case.
_OLD_SHARES = {}


def old_shares(threshold, participants):
    key = (threshold, participants)
    if key not in _OLD_SHARES:
        # Small coefficients keep the pure-Python point
        # arithmetic fast while every dealer still deals a
        # distinct polynomial (same pattern as the DKG tests).
        coeffs = {d: [1000 * d + 100 * j + 17
                      for j in range(threshold)]
                  for d in range(1, participants + 1)}
        shares, transcript = frost.dkg_with_transcript(
            threshold, participants, dealer_coeffs=coeffs)
        assert transcript["qualified"] == list(
            range(1, participants + 1))
        _OLD_SHARES[key] = shares
    return _OLD_SHARES[key]


def delta_coeffs(threshold, participants):
    # Zero constant term, small distinct coefficients.
    return {d: [0] + [10 * d + j + 3
                      for j in range(1, threshold)]
            for d in range(1, participants + 1)}


def delta_share(coeffs, dealer, recipient):
    return sum(c * recipient ** j
               for j, c in enumerate(coeffs[dealer])) % frost._N


class Harness:
    """Operators plus a relay that delivers envelopes as told.

    Broadcast delivery goes to every operator except the
    sender unless `to` restricts it; nothing is delivered
    unless a stage method or the test delivers it, so each
    operator's view is exactly the envelopes it received.
    """

    def __init__(self, threshold=3, participants=5, tier="test-tier",
                 epoch=1, oracle_set_id=ORACLE_SET_ID,
                 starting_shares=None):
        self.threshold = threshold
        self.participants = participants
        self.tier = tier
        self.epoch = epoch
        self.oracle_set_id = oracle_set_id
        self.old = starting_shares or old_shares(threshold,
                                                 participants)
        self.group_pubkey = self.old[1].group_pubkey
        self.old_verification = {
            i: self.old[i].verification_share
            for i in range(1, participants + 1)}
        self.deltas = delta_coeffs(threshold, participants)
        self.secrets = {
            i: hashlib.sha256(f"sfd-operator-{i}".encode()).digest()
            for i in range(1, participants + 1)}
        self.roster = transport.Roster(
            {i: pubkey_from_secret(s)
             for i, s in self.secrets.items()})
        self.session = reshare_transport.reshare_session_id(
            self.roster, tier=tier, oracle_set_id=oracle_set_id,
            epoch=epoch, group_pubkey=self.group_pubkey,
            threshold=threshold,
            old_verification_shares=self.old_verification)
        self.ops = {
            i: self.make_operator(i)
            for i in range(1, participants + 1)}

    def make_operator(self, i, **overrides):
        params = {
            "tier": self.tier,
            "oracle_set_id": self.oracle_set_id,
            "epoch": self.epoch,
            "old_verification_shares": self.old_verification,
            "coeffs": self.deltas[i],
        }
        params.update(overrides)
        session = params.pop("session", None)
        if session is None:
            session = reshare_transport.reshare_session_id(
                self.roster, tier=params["tier"],
                oracle_set_id=params["oracle_set_id"],
                epoch=params["epoch"],
                group_pubkey=self.group_pubkey,
                threshold=self.threshold,
                old_verification_shares=params[
                    "old_verification_shares"])
        return reshare_transport.ReshareOperator(
            self.roster, session, i, self.secrets[i],
            self.threshold, self.old[i], **params)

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


def assert_refreshed(test, harness, results, qualified):
    # Same group key for everyone, qualified set agreed, and
    # each new secret is exactly old + qualified deltas.
    for i, (share, transcript) in results.items():
        test.assertEqual(share.group_pubkey, harness.group_pubkey)
        test.assertEqual(transcript["group_pubkey"],
                         harness.group_pubkey.hex())
        test.assertEqual(transcript["qualified"], qualified)
        test.assertEqual(transcript["epoch"], harness.epoch)
        expected = (harness.old[i]._secret_share + sum(
            delta_share(harness.deltas, d, i)
            for d in qualified)) % frost._N
        test.assertEqual(share._secret_share, expected)
        test.assertNotEqual(share._secret_share,
                            harness.old[i]._secret_share)
        # Verification share updated correspondingly and the
        # transcript's public set matches every issued share.
        test.assertEqual(frost._point_mul(share._secret_share),
                         share.verification_share)
        test.assertNotEqual(share.verification_share,
                            harness.old[i].verification_share)
        for j, (other, _t) in results.items():
            test.assertEqual(
                _decode_point(transcript["verification_shares"][str(j)]),
                other.verification_share)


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


def assert_signs(test, shares, signer_ids):
    sig, pub = sign_with(shares, signer_ids)
    test.assertTrue(
        schnorr_verify(pub, hashlib.sha256(MSG).digest(), sig))


class ReshareTransportTest(unittest.TestCase):
    def test_honest_refresh_5_of_7_keeps_group_key_and_signs(self):
        h = Harness(threshold=5, participants=7, tier="normal")
        results = h.run()
        assert_refreshed(self, h, results, [1, 2, 3, 4, 5, 6, 7])
        for _share, transcript in results.values():
            self.assertEqual(transcript["disqualified"], {})
            self.assertEqual(transcript["complaints"], [])
            self.assertEqual(transcript["tier"], "normal")
        shares = {i: results[i][0] for i in results}
        assert_signs(self, shares, [2, 3, 4, 5, 6])
        assert_signs(self, shares, [1, 3, 5, 6, 7])
        # Isolation: after finalize the operator object has
        # dropped its old share, delta polynomial and received
        # subshares (hygiene only; deletion of the caller's
        # old KeyShare cannot be proven).
        self.assertIsNone(h.ops[1]._old_share)
        self.assertEqual(h.ops[1]._coeffs, [])
        self.assertEqual(h.ops[1]._received, {})

    def test_honest_refresh_6_of_7_stress_signs(self):
        h = Harness(threshold=6, participants=7, tier="stress")
        results = h.run()
        assert_refreshed(self, h, results, [1, 2, 3, 4, 5, 6, 7])
        shares = {i: results[i][0] for i in results}
        assert_signs(self, shares, [1, 2, 3, 4, 5, 6])
        assert_signs(self, shares, [2, 3, 4, 5, 6, 7])

    def test_old_and_new_share_mix_does_not_sign(self):
        h = Harness()
        results = h.run()
        assert_refreshed(self, h, results, [1, 2, 3, 4, 5])
        mixed = {i: results[i][0] for i in results}
        mixed[3] = h.old[3]  # one stale share in a threshold set
        sessions = {i: frost.SigningSession(
            mixed[i], nonces=(1000 + i, 2000 + i)) for i in (1, 2, 3)}
        commitments = {i: s.commitment for i, s in sessions.items()}
        z = {i: s.sign_share(MSG, commitments)
             for i, s in sessions.items()}
        # Identifiable abort: the stale share fails against
        # the new epoch's verification share...
        self.assertFalse(frost.verify_signature_share(
            3, z[3], MSG, commitments,
            results[3][0].verification_share, h.group_pubkey))
        # ...and the mixed aggregate does not verify.
        with self.assertRaises(frost.FrostError):
            frost.aggregate(MSG, commitments, z, h.group_pubkey)

    def test_second_epoch_refreshes_again_same_group_key(self):
        first = Harness(epoch=1)
        results = first.run()
        assert_refreshed(self, first, results, [1, 2, 3, 4, 5])
        new_shares = {i: results[i][0] for i in results}
        second = Harness(epoch=2, starting_shares=new_shares)
        # The starting verification set can be pinned in
        # transcript shape (string keys, compressed hex).
        second.ops = {
            i: second.make_operator(
                i, old_verification_shares=
                results[1][1]["verification_shares"])
            for i in second.ops}
        results2 = second.run()
        assert_refreshed(self, second, results2, [1, 2, 3, 4, 5])
        shares = {i: results2[i][0] for i in results2}
        assert_signs(self, shares, [1, 3, 5])
        self.assertEqual(shares[1].group_pubkey,
                         first.group_pubkey)

    def test_bad_subshare_repaired_by_dealer_broadcast(self):
        h = Harness()
        bad = (delta_share(h.deltas, 2, 4) + 1) % frost._N
        results = h.run(share_hooks={2: {"share_overrides": {4: bad}}})
        assert_refreshed(self, h, results, [1, 2, 3, 4, 5])
        for _share, transcript in results.values():
            self.assertEqual(transcript["complaints"], [{
                "complainer": 4, "dealer": 2,
                "outcome": "repaired_by_dealer_broadcast"}])
        shares = {i: results[i][0] for i in results}
        assert_signs(self, shares, [1, 3, 4])

    def test_missing_subshare_repaired_by_broadcast(self):
        h = Harness()
        results = h.run(share_hooks={2: {"omit": {4}}})
        assert_refreshed(self, h, results, [1, 2, 3, 4, 5])
        self.assertEqual(results[1][1]["complaints"], [{
            "complainer": 4, "dealer": 2,
            "outcome": "repaired_by_dealer_broadcast"}])

    def test_misdirected_subshare_complaints_hit_reveal_bound(self):
        # Dealer 2 addresses operator 4's subshare to operator
        # 3 and sends operator 3 nothing of its own. Operator 3
        # complains with None (never broadcasting operator 4's
        # subshare) and operator 4 complains missing. Repairing
        # both by broadcast would make two distinct subshares
        # public, which at threshold 3 reconstructs dealer 2's
        # delta polynomial, so its contribution is excluded
        # under the reveal bound instead (a single repaired
        # complaint, as in the tests above, stays qualified).
        h = Harness()
        results = h.run(share_hooks={
            2: {"omit": {3}, "misdirect": {4: 3}}})
        assert_refreshed(self, h, results, [1, 3, 4, 5])
        outcomes = {(c["complainer"], c["dealer"]): c["outcome"]
                    for c in results[1][1]["complaints"]}
        self.assertEqual(outcomes, {
            (3, 2): "dealer_disqualified_excess_reveals",
            (4, 2): "dealer_disqualified_excess_reveals"})

    def test_unrepaired_complaint_disqualifies_dealer(self):
        # Invalid response and absent response both exclude
        # the dealer's whole delta; the group key does not
        # move and the dealer still signs as a participant.
        for response_hooks, outcome in (
                ({2: {"response_overrides": {4: 424242}}},
                 "dealer_disqualified_invalid_response"),
                ({2: {"omit": {4}}},
                 "dealer_disqualified_no_response")):
            with self.subTest(outcome=outcome):
                h = Harness()
                bad = (delta_share(h.deltas, 2, 4) + 1) % frost._N
                results = h.run(
                    share_hooks={2: {"share_overrides": {4: bad}}},
                    response_hooks=response_hooks)
                assert_refreshed(self, h, results, [1, 3, 4, 5])
                for _share, transcript in results.values():
                    self.assertEqual(transcript["complaints"], [{
                        "complainer": 4, "dealer": 2,
                        "outcome": outcome}])
                shares = {i: results[i][0] for i in results}
                assert_signs(self, shares, [2, 3, 4])

    def test_false_complaint_disqualifies_complainer_as_dealer(self):
        h = Harness()
        valid = delta_share(h.deltas, 2, 4)
        results = h.run(complaint_hooks={
            4: {"complaint_overrides": {2: valid}}})
        # Dealer 2 stays qualified; complainer 4 loses only
        # its own dealt delta and keeps the valid subshare it
        # complained about, so it can still sign.
        assert_refreshed(self, h, results, [1, 2, 3, 5])
        for _share, transcript in results.values():
            self.assertIn("false complaint",
                          transcript["disqualified"][4])
            self.assertEqual(transcript["complaints"][0]["outcome"],
                             "false_complaint_complainer_"
                             "disqualified")
        shares = {i: results[i][0] for i in results}
        assert_signs(self, shares, [1, 3, 4])

    def test_nonzero_constant_term_commitment_disqualifies(self):
        # The group-key-move attempt: C0 is a real point
        # instead of the explicit identity (None).
        h = Harness()
        override = [frost._point_mul(999)] + [
            frost._point_mul(c) for c in h.deltas[5][1:]]
        results = h.run(commitment_hooks={
            5: {"commitment_override": override}})
        assert_refreshed(self, h, results, [1, 2, 3, 4])
        for _share, transcript in results.values():
            self.assertIn("non-zero constant-term commitment",
                          transcript["disqualified"][5])
        shares = {i: results[i][0] for i in results}
        assert_signs(self, shares, [3, 4, 5])

    def test_wrong_count_and_all_zero_commitments_disqualify(self):
        h = Harness()
        short = [None, frost._point_mul(h.deltas[5][1])]
        results = h.run(commitment_hooks={
            4: {"commitment_override": [None, None, None]},
            5: {"commitment_override": short}})
        # QUAL = 3 = threshold exactly: the refresh completes.
        assert_refreshed(self, h, results, [1, 2, 3])
        for _share, transcript in results.values():
            self.assertEqual(transcript["disqualified"][4],
                             "all-zero refresh polynomial")
            self.assertEqual(transcript["disqualified"][5],
                             "wrong commitment count")

    def test_constructor_refuses_group_key_moving_polynomial(self):
        h = Harness()
        with self.assertRaises(
                reshare_transport.ReshareTransportError):
            h.make_operator(1, coeffs=[7, 11, 13])  # a0 != 0
        with self.assertRaises(
                reshare_transport.ReshareTransportError):
            h.make_operator(1, coeffs=[0, 0, 0])  # no contribution
        with self.assertRaises(
                reshare_transport.ReshareTransportError):
            h.make_operator(1, coeffs=[0, 11])  # wrong degree

    def test_excess_reveals_exclude_dealer_delta(self):
        # Threshold 3: two repaired complaints against dealer
        # 2 make two distinct subshares public, and two points
        # plus the known zero constant reconstruct its delta
        # polynomial. The contribution is excluded even though
        # the dealer repaired both honestly.
        h = Harness()
        results = h.run(share_hooks={2: {"omit": {3, 4}}})
        assert_refreshed(self, h, results, [1, 3, 4, 5])
        for _share, transcript in results.values():
            self.assertIn("threshold-1 subshares",
                          transcript["disqualified"][2])
            outcomes = {(c["complainer"], c["dealer"]): c["outcome"]
                        for c in transcript["complaints"]}
            self.assertEqual(outcomes, {
                (3, 2): "dealer_disqualified_excess_reveals",
                (4, 2): "dealer_disqualified_excess_reveals"})
        shares = {i: results[i][0] for i in results}
        assert_signs(self, shares, [1, 3, 4])

    def test_stress_tier_tolerates_one_disqualification(self):
        h = Harness(threshold=6, participants=7, tier="stress")
        bad = (delta_share(h.deltas, 2, 4) + 1) % frost._N
        results = h.run(
            share_hooks={2: {"share_overrides": {4: bad}}},
            response_hooks={2: {"omit": {4}}})
        # QUAL = 6 = threshold: still completes, key unmoved.
        assert_refreshed(self, h, results, [1, 3, 4, 5, 6, 7])
        shares = {i: results[i][0] for i in results}
        assert_signs(self, shares, [2, 3, 4, 5, 6, 7])

    def test_abort_below_threshold_qualified(self):
        # Stress 6-of-7 with two disqualifications: QUAL = 5
        # could be all-corrupt knowing the delta, so the
        # refresh aborts and no new share is issued.
        h = Harness(threshold=6, participants=7, tier="stress")
        override = lambda d: [frost._point_mul(999)] + [  # noqa: E731
            frost._point_mul(c) for c in h.deltas[d][1:]]
        h.commitments({6: {"commitment_override": override(6)},
                       7: {"commitment_override": override(7)}})
        h.shares()
        h.complaints()
        h.responses()
        with self.assertRaises(
                reshare_transport.ReshareTransportError) as caught:
            h.ops[1].finalize()
        self.assertIn("old sharing stays in force",
                      str(caught.exception))

    def test_replay_across_epoch_tier_and_oracle_set_refused(self):
        h = Harness(epoch=1)
        env = h.ops[1].broadcast_commitment()
        # Same roster and shares, another epoch / tier /
        # oracle set: the session differs and replay fails.
        for overrides in ({"epoch": 2},
                          {"tier": "stress"},
                          {"oracle_set_id": "cd" * 32}):
            with self.subTest(overrides=overrides):
                other = h.make_operator(2, **overrides)
                with self.assertRaises(transport.TransportError):
                    other.receive(copy.deepcopy(env))
        # A session minted for another context is refused at
        # construction, before any envelope moves.
        with self.assertRaises(
                reshare_transport.ReshareTransportError):
            h.make_operator(2, epoch=2, session=h.session)
        # The group key is part of the binding too.
        other_group = old_shares(5, 7)[1].group_pubkey
        self.assertNotEqual(
            reshare_transport.reshare_session_id(
                h.roster, tier=h.tier,
                oracle_set_id=h.oracle_set_id, epoch=h.epoch,
                group_pubkey=other_group, threshold=h.threshold,
                old_verification_shares=h.old_verification),
            h.session)
        # Identical redelivery in the right session is an
        # idempotent duplicate.
        self.assertEqual(h.ops[2].receive(copy.deepcopy(env))
                         ["status"], "accepted")
        self.assertEqual(h.ops[2].receive(copy.deepcopy(env))
                         ["status"], "duplicate")

    def test_no_plaintext_or_broadcast_subshare_path(self):
        h = Harness()
        h.commitments()
        sent = h.ops[2].send_shares()
        share_env = dict(sent)[4]
        # Addressed to exactly one recipient: another
        # operator's inbox refuses it, the right one accepts.
        with self.assertRaises(transport.TransportError):
            h.ops[3].receive(copy.deepcopy(share_env))
        self.assertEqual(h.ops[4].receive(copy.deepcopy(share_env))
                         ["status"], "accepted")
        # The transport kind rules refuse every other shape:
        # broadcast subshare, single-recipient commitment /
        # complaint / response.
        sender = h.ops[1]._sender
        with self.assertRaises(transport.TransportError):
            sender.send("reshare_share", transport.BROADCAST, b"x")
        for kind in ("reshare_commitment", "reshare_complaint",
                     "reshare_response"):
            with self.assertRaises(transport.TransportError):
                sender.send(kind, 2, b"shown to one operator only")

    def test_equivocating_commitments_disqualify_on_evidence(self):
        h = Harness()
        envs = {i: op.broadcast_commitment()
                for i, op in h.ops.items()}
        # A forked dealer-2 state (same identity, other delta
        # polynomial) broadcasts different commitments: same
        # seq/chain slot, different signed bytes.
        fork = h.make_operator(2, coeffs=[0, 777, 888])
        fork_env = fork.broadcast_commitment()
        for i in (1, 3):
            h.ops[i].receive(copy.deepcopy(envs[2]))
        for i in (4, 5):
            h.ops[i].receive(copy.deepcopy(fork_env))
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
        for i in (1, 3, 4, 5):
            h.deliver_broadcast(envs[i])
        for op in h.ops.values():
            op.close_commitment_phase()
        h.shares()
        h.complaints()
        h.responses()
        results = h.finalize_all([1, 3, 4, 5])
        assert_refreshed(self, h, results, [1, 3, 4, 5])

    def test_silent_recipient_cannot_finalize(self):
        # Operator 4 got a bad subshare and never complains:
        # the others finalize with dealer 2 qualified, but
        # operator 4 holds no valid subshare from dealer 2 and
        # must raise instead of deriving a share that would
        # not verify; it keeps using its old share.
        h = Harness()
        bad = (delta_share(h.deltas, 2, 4) + 1) % frost._N
        h.commitments()
        h.shares({2: {"share_overrides": {4: bad}}})
        h.complaints({4: {"omit_complaints": {2}}})
        h.responses()
        results = h.finalize_all([1, 2, 3, 5])
        assert_refreshed(self, h, results, [1, 2, 3, 4, 5])
        with self.assertRaises(
                reshare_transport.ReshareTransportError):
            h.ops[4].finalize()


if __name__ == "__main__":
    unittest.main()
