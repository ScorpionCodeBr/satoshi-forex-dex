# Offline tests for per-operator tier state over transport
# (tier_operator.py): key ceremony, per-event nonce DKG, signed
# announcement and attestation, with no object holding another
# operator's secret.

import copy
import hashlib
import unittest

from prototype.oracle import threshold_dlc as td, tier_operator, transport
from prototype.oracle.bip340 import pubkey_from_secret

VAULT_ID_HEX = hashlib.sha256(
    b"sfd tier operator test vault").hexdigest()
STEP, USER_SATS, HP_SATS = 120, 171_429, 68_571  # +10% row shape
TERMS = {
    "event_id": "sfd-test-2026-12-22",
    "vault_id_hex": VAULT_ID_HEX,
    "currency": "EUR",
    "maturity": 1_797_938_074,
    "announced_at": 1_765_000_000,
}


def deterministic_coeffs(threshold, participants, salt):
    return {d: [salt + 1000 * d + 100 * j + 17
                for j in range(threshold)]
            for d in range(1, participants + 1)}


class Harness:
    """Seven tier operators plus a relay that delivers as told."""

    def __init__(self, tier="normal", key_salt=10_000):
        self.tier = tier
        self.threshold = td.TIER_THRESHOLDS[tier]
        self.secrets = {
            i: hashlib.sha256(f"sfd-operator-{i}".encode()).digest()
            for i in range(1, td.PARTICIPANTS + 1)}
        self.roster = transport.Roster(
            {i: pubkey_from_secret(s)
             for i, s in self.secrets.items()})
        # key_salt must differ per tier in a two-tier test: the
        # deterministic coefficients' constant terms do not
        # depend on the threshold, so one salt would give both
        # tiers the same group key.
        key_coeffs = deterministic_coeffs(
            self.threshold, td.PARTICIPANTS, key_salt)
        self.ops = {
            i: tier_operator.TierOperator(
                self.roster, i, self.secrets[i], tier,
                key_coeffs=key_coeffs[i])
            for i in range(1, td.PARTICIPANTS + 1)}

    def deliver_broadcast(self, env, to=None):
        results = {}
        for i, op in self.ops.items():
            if i == env["sender"] or (to is not None and i not in to):
                continue
            results[i] = op.receive(copy.deepcopy(env))
        return results

    def _run_dkg(self, prefix, drop_commitment_to=None):
        ops = self.ops
        envs = {i: getattr(op, f"{prefix}_broadcast_commitment")()
                for i, op in ops.items()}
        for sender, env in envs.items():
            to = None
            if drop_commitment_to is not None \
                    and sender == drop_commitment_to[0]:
                to = [i for i in ops if i != drop_commitment_to[1]]
            self.deliver_broadcast(env, to=to)
        for op in ops.values():
            getattr(op, f"{prefix}_close_commitment_phase")()
        for op in ops.values():
            for recipient, env in getattr(
                    op, f"{prefix}_send_shares")():
                ops[recipient].receive(copy.deepcopy(env))
        for op in ops.values():
            for env in getattr(op, f"{prefix}_close_share_phase")():
                self.deliver_broadcast(env)
        for op in ops.values():
            getattr(op, f"{prefix}_close_complaint_phase")()
        for op in ops.values():
            for env in getattr(
                    op, f"{prefix}_respond_to_complaints")():
                self.deliver_broadcast(env)
        for op in ops.values():
            getattr(op, f"{prefix}_close_response_phase")()
        return envs

    def run_key_ceremony(self):
        self._run_dkg("key")
        return {i: op.finalize_key() for i, op in self.ops.items()}

    def run_event(self, terms=None, nonce_salt=20_000,
                  drop_commitment_to=None):
        terms = dict(TERMS if terms is None else terms)
        nonce_coeffs = deterministic_coeffs(
            self.threshold, td.PARTICIPANTS, nonce_salt)
        for i, op in self.ops.items():
            op.begin_event(nonce_coeffs=nonce_coeffs[i], **terms)
        commitment_envs = self._run_dkg(
            "event", drop_commitment_to=drop_commitment_to)
        announcements = {i: op.finalize_event()
                         for i, op in self.ops.items()}
        return announcements, commitment_envs

    def sign_announcement(self, signer_ids, attempt=1,
                          share_overrides=None):
        share_overrides = share_overrides or {}
        # Every operator opens the session before the relay
        # delivers anything into it.
        commitment_envs = {}
        for i, op in self.ops.items():
            env = op.open_announcement_signing(
                signer_ids, attempt=attempt)
            if env is not None:
                commitment_envs[i] = env
        for env in commitment_envs.values():
            self.deliver_broadcast(env)
        share_envs = {}
        for i in signer_ids:
            env = self.ops[i].announcement_share_envelope(
                share_override=share_overrides.get(i))
            share_envs[i] = env
            self.deliver_broadcast(env)
        return share_envs

    def attest(self, signer_ids, share_overrides=None):
        share_overrides = share_overrides or {}
        envs = {}
        for i, op in self.ops.items():
            env = op.open_attestation(
                step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
                signer_ids=signer_ids,
                share_override=share_overrides.get(i))
            if env is not None:
                envs[i] = env
        for env in envs.values():
            self.deliver_broadcast(env)
        return envs

    def ready(self):
        """Key ceremony + one event, announcements agreed."""
        self.run_key_ceremony()
        announcements, _ = self.run_event()
        return announcements


class EndToEndTest(unittest.TestCase):
    def test_full_lifecycle_and_key_reuse_across_events(self):
        h = Harness()
        transcripts = h.run_key_ceremony()
        self.assertEqual(
            len({t["group_pubkey"] for t in transcripts.values()}), 1)
        self.assertEqual(len({op.tier_pubkey for op in h.ops.values()}),
                         1)
        announcements, _ = h.run_event()
        self.assertEqual(
            len({td.oracle_set_id({"normal": a})
                 for a in announcements.values()}), 1)
        ann = announcements[1]
        self.assertEqual(td.verify_announcement(ann), [])

        # Five signers sign; a non-signer aggregates.
        h.sign_announcement([1, 2, 3, 4, 5])
        signed = h.ops[7].aggregate_announcement()
        self.assertEqual(td.verify_signed_announcement(signed), [])
        self.assertEqual(signed["announcement"], ann)
        for op in h.ops.values():
            self.assertEqual(op.aggregate_announcement(), signed)

        # A different five attest; a non-signer aggregates the
        # secret, which completes exactly this outcome's point.
        h.attest([3, 4, 5, 6, 7])
        secret = h.ops[1].aggregate_attestation()
        self.assertTrue(td.verify_attestation(
            ann, secret, step=STEP, user_sats=USER_SATS,
            hp_sats=HP_SATS))
        self.assertFalse(td.verify_attestation(
            ann, secret, step=STEP + 1, user_sats=USER_SATS,
            hp_sats=HP_SATS))
        for op in h.ops.values():
            self.assertEqual(op.aggregate_attestation(), secret)
            op.close_event()

        # Second event: same tier key, fresh event nonce.
        terms2 = dict(TERMS, event_id="sfd-test-2027-01-22",
                      maturity=TERMS["maturity"] + 2_678_400)
        announcements2, _ = h.run_event(terms2, nonce_salt=30_000)
        ann2 = announcements2[1]
        self.assertEqual(ann2["oracle_pubkey"], ann["oracle_pubkey"])
        self.assertNotEqual(ann2["nonce_pubkey"], ann["nonce_pubkey"])
        h.sign_announcement([2, 3, 4, 5, 6])
        self.assertEqual(
            td.verify_signed_announcement(
                h.ops[1].aggregate_announcement()), [])
        for op in h.ops.values():
            op.aggregate_announcement()
        h.attest([1, 2, 3, 4, 5])
        secret2 = h.ops[6].aggregate_attestation()
        self.assertTrue(td.verify_attestation(
            ann2, secret2, step=STEP, user_sats=USER_SATS,
            hp_sats=HP_SATS))
        self.assertNotEqual(secret2, secret)


class RefusalTest(unittest.TestCase):
    def test_attest_before_signed_and_below_threshold_no_burn(self):
        h = Harness()
        h.ready()
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].open_attestation(
                step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
                signer_ids=[1, 2, 3, 4, 5])
        self.assertFalse(h.ops[1].burned)
        h.sign_announcement([1, 2, 3, 4, 5])
        for op in h.ops.values():
            op.aggregate_announcement()
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].open_attestation(
                step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
                signer_ids=[1, 2, 3, 4])  # below normal threshold
        self.assertFalse(h.ops[1].burned)
        # The full set still attests: nothing was burned early.
        h.attest([1, 2, 3, 4, 5])
        self.assertTrue(h.ops[1].burned)
        secret = h.ops[7].aggregate_attestation()
        self.assertTrue(td.verify_attestation(
            h.ops[7].announcement, secret, step=STEP,
            user_sats=USER_SATS, hp_sats=HP_SATS))
        # One attestation session per event, ever.
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[7].open_attestation(
                step=STEP + 1, user_sats=USER_SATS, hp_sats=HP_SATS,
                signer_ids=[3, 4, 5, 6, 7])

    def test_bad_announcement_share_aborts_then_retry_succeeds(self):
        h = Harness()
        h.ready()
        share_envs = h.sign_announcement(
            [1, 2, 3, 4, 5], share_overrides={3: 12345})
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[7].aggregate_announcement()
        self.assertIn("signer 3", str(ctx.exception))
        for op in h.ops.values():
            op.abort_announcement_signing()
        # Dead attempt's shares replay into nothing.
        h.sign_announcement([1, 2, 3, 4, 5], attempt=2)
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[7].receive(copy.deepcopy(share_envs[1]))
        signed = h.ops[7].aggregate_announcement()
        self.assertEqual(td.verify_signed_announcement(signed), [])

    def test_bad_attestation_share_identified(self):
        h = Harness()
        h.ready()
        h.sign_announcement([1, 2, 3, 4, 5])
        for op in h.ops.values():
            op.aggregate_announcement()
        h.attest([1, 2, 3, 4, 5], share_overrides={4: 999})
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[7].aggregate_attestation()
        self.assertIn("signer 4", str(ctx.exception))

    def test_conflicting_commitment_poisons_signing(self):
        h = Harness()
        h.ready()
        commitment_envs = [op.open_announcement_signing([1, 2, 3, 4, 5])
                           for op in h.ops.values()]
        for env in commitment_envs:
            if env is not None:
                h.deliver_broadcast(env)
        # Signer 2 broadcasts a second, different commitment
        # through its own session sender (Byzantine signer).
        signing = h.ops[2]._event["signing"]
        payload = tier_operator._canonical({
            "v": 1,
            "announcement_hash": h.ops[2]._event["announcement_hash"],
            "signer": 2,
            "hiding": tier_operator.dkg_transport._encode_point(
                tier_operator.frost._point_mul(4242)),
            "binding": tier_operator.dkg_transport._encode_point(
                tier_operator.frost._point_mul(4343))})
        env = signing["channel"].sender.send(
            "sign_commitment", transport.BROADCAST, payload, phase=1)
        result = h.ops[7].receive(copy.deepcopy(env))
        self.assertEqual(result["status"], "conflict")
        for i in [1, 2, 3, 4, 5]:
            h.deliver_broadcast(
                h.ops[i].announcement_share_envelope())
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[7].aggregate_announcement()
        self.assertIn("poisoned", str(ctx.exception))

    def test_event_id_reuse_and_cross_event_replay_refused(self):
        h = Harness()
        h.run_key_ceremony()
        _, commitment_envs = h.run_event()
        for op in h.ops.values():
            op.close_event(abandon=True)
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].begin_event(**TERMS)  # same event_id again
        terms2 = dict(TERMS, event_id="sfd-test-2027-01-22",
                      maturity=TERMS["maturity"] + 2_678_400)
        nonce_coeffs = deterministic_coeffs(
            h.threshold, td.PARTICIPANTS, 30_000)
        for i, op in h.ops.items():
            op.begin_event(nonce_coeffs=nonce_coeffs[i], **terms2)
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].receive(copy.deepcopy(commitment_envs[2]))

    def test_dropped_commitment_diverges_announcement_visibly(self):
        h = Harness()
        h.run_key_ceremony()
        # Dealer 7's nonce commitment never reaches operator 1:
        # operator 1 disqualifies dealer 7, the rest do not, and
        # the announcements diverge instead of silently agreeing.
        announcements, _ = h.run_event(drop_commitment_to=(7, 1))
        self.assertNotEqual(announcements[1]["nonce_pubkey"],
                            announcements[2]["nonce_pubkey"])
        self.assertEqual(announcements[1]["oracle_pubkey"],
                         announcements[2]["oracle_pubkey"])
        envs = {}
        for i, op in h.ops.items():
            envs[i] = op.open_announcement_signing([1, 2, 3, 4, 5])
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[2].receive(copy.deepcopy(envs[1]))


class StressTierTest(unittest.TestCase):
    def test_stress_threshold_six(self):
        h = Harness(tier="stress")
        announcements = h.ready()
        ann = announcements[1]
        self.assertEqual(ann["threshold"], 6)
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].open_announcement_signing([1, 2, 3, 4, 5])
        h.sign_announcement([1, 2, 3, 4, 5, 6])
        signed = h.ops[7].aggregate_announcement()
        self.assertEqual(td.verify_signed_announcement(signed), [])
        for op in h.ops.values():
            op.aggregate_announcement()
        h.attest([2, 3, 4, 5, 6, 7])
        secret = h.ops[1].aggregate_attestation()
        self.assertTrue(td.verify_attestation(
            ann, secret, step=STEP, user_sats=USER_SATS,
            hp_sats=HP_SATS))


if __name__ == "__main__":
    unittest.main()
