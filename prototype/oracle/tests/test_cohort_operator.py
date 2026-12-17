# A15 per-operator cohort DKG and share exchange
# (cohort_operator.py): seven logical operators per tier, no
# object holding another's share, real Joint-Feldman DKGs, real
# FROST and attestation cryptography over the authenticated
# transport envelopes -- no mocked signatures anywhere. One
# physical process and caller-delivered envelopes: emulation of
# the protocol separation, not proof of operator independence.
# Deterministic dealer coefficients (each operator still gets
# only its own) keep pure-Python DKGs fast and make the
# in-process equivalence check exact.

import copy
import hashlib
import json
import unittest

from prototype.oracle import (cohort_attestation as cohort,
                              cohort_operator as co,
                              cohort_transport, dkg_transport, frost,
                              threshold_cohort as tc,
                              threshold_dlc as td, transport)
from prototype.oracle.bip340 import _N, pubkey_from_secret

NOW = 1_799_000_000
MATURITY = tc.agenda("USD", NOW)[3]["maturity"]
BUCKET = cohort.bucket_for_price(9_450_000)
TERMS = {"currency": "USD", "maturity": MATURITY,
         "announced_at": NOW}


def coeffs(threshold, salt):
    return {d: [salt + 1000 * d + 100 * j + 17
                for j in range(threshold)] for d in range(1, 8)}


class Tier:
    """Seven cohort operators of one tier plus a dumb relay."""

    def __init__(self, tier="normal", key_salt=10_000):
        self.tier = tier
        self.threshold = td.TIER_THRESHOLDS[tier]
        secrets = {i: hashlib.sha256(
            f"sfd-cohort-operator-{i}".encode()).digest()
            for i in range(1, 8)}
        self.roster = transport.Roster(
            {i: pubkey_from_secret(s) for i, s in secrets.items()})
        self.key_coeffs = coeffs(self.threshold, key_salt)
        self.ops = {i: co.CohortOperator(
            self.roster, i, secrets[i], tier,
            key_coeffs=self.key_coeffs[i]) for i in range(1, 8)}

    def deliver(self, env, to=None):
        out = {}
        for i, op in self.ops.items():
            if i == env["sender"] or (to is not None and i not in to):
                continue
            out[i] = op.receive(copy.deepcopy(env))
        return out

    def _dkg(self, prefix, **hooks):
        ops = self.ops
        for env in [getattr(op, f"{prefix}_broadcast_commitment")(
                **hooks.get("commitment", {}).get(i, {}))
                for i, op in ops.items()]:
            self.deliver(env)
        for op in ops.values():
            getattr(op, f"{prefix}_close_commitment_phase")()
        for i, op in ops.items():
            for recipient, env in getattr(
                    op, f"{prefix}_send_shares")(
                    **hooks.get("shares", {}).get(i, {})):
                ops[recipient].receive(copy.deepcopy(env))
        for op in ops.values():
            for env in getattr(op, f"{prefix}_close_share_phase")():
                self.deliver(env)
        for op in ops.values():
            getattr(op, f"{prefix}_close_complaint_phase")()
        for i, op in ops.items():
            for env in getattr(
                    op, f"{prefix}_respond_to_complaints")(
                    **hooks.get("responses", {}).get(i, {})):
                self.deliver(env)
        for op in ops.values():
            getattr(op, f"{prefix}_close_response_phase")()

    def key_ceremony(self, **hooks):
        self._dkg("key", **hooks)
        return {i: op.finalize_key() for i, op in self.ops.items()}

    def run_cohort(self, nonce_salt=20_000, terms=None, **hooks):
        self.nonce_coeffs = coeffs(self.threshold, nonce_salt)
        for i, op in self.ops.items():
            op.begin_cohort(nonce_coeffs=self.nonce_coeffs[i],
                            **(terms or TERMS))
        self._dkg("cohort", **hooks)
        return {i: op.finalize_cohort()
                for i, op in self.ops.items()}

    def sign(self, signer_ids, attempt=1):
        envs = [op.open_announcement_signing(signer_ids,
                                             attempt=attempt)
                for op in self.ops.values()]
        for env in envs:
            if env:
                self.deliver(env)
        for i in signer_ids:
            self.deliver(self.ops[i].announcement_share_envelope())
        return {i: op.aggregate_announcement()
                for i, op in self.ops.items()}

    def attest(self, signer_ids, bucket=BUCKET, skip=()):
        envs = {}
        for i, op in self.ops.items():
            env = op.open_attestation(bucket=bucket,
                                      signer_ids=signer_ids)
            if env:
                envs[i] = env
        for i, env in envs.items():
            if i not in skip:
                self.deliver(env)
        return envs

    def ready(self, signer_ids=None, **kw):
        self.key_ceremony()
        announcements = self.run_cohort(**kw)
        signer_ids = signer_ids or list(
            range(1, self.threshold + 1))
        signed = self.sign(signer_ids)
        return announcements, signed


def dishonest_share(op, bucket, signer_ids):
    """The z a malicious operator computes from its OWN shares,
    burn rules ignored -- what a patched client can really do."""
    event = op._cohort
    e = td._outcome_challenge(
        event["announcement"],
        tc._message(event["announcement"], bucket))
    lam = frost._lagrange_at_zero(sorted(signer_ids),
                                  op.operator_id)
    return lam * (event["nonce_share"]._secret_share
                  + e * op._key_share._secret_share) % _N


def craft_share(op, bucket, signer_ids, z):
    """A signed attest_share envelope from op's own channel."""
    event = op._cohort
    payload = json.dumps({
        "v": 1, "announcement_hash": event["announcement_hash"],
        "signer": op.operator_id, "bucket": bucket,
        "signer_ids": list(signer_ids),
        "z": dkg_transport._encode_scalar(z)},
        sort_keys=True, separators=(",", ":")).encode()
    return event["attestation"]["channel"].sender.send(
        "attest_share", transport.BROADCAST, payload,
        phase=co.PHASE_ATTEST_SHARE)


class EndToEndTest(unittest.TestCase):
    def test_two_tiers_separate_operators_to_flooded_reveal(self):
        tiers, signed_pair, announcements = {}, {}, {}
        for tier, key_salt, nonce_salt in (
                ("normal", 10_000, 20_000),
                ("stress", 30_000, 40_000)):
            t = Tier(tier, key_salt)
            anns, signed = t.ready(nonce_salt=nonce_salt)
            # Every operator derived the same announcement from
            # broadcasts alone, and it cannot name a vault.
            self.assertEqual(len({json.dumps(a, sort_keys=True)
                                  for a in anns.values()}), 1)
            self.assertNotIn("vault", json.dumps(anns[1]))
            tiers[tier], signed_pair[tier] = t, signed[1]
            announcements[tier] = anns[1]
            for s in signed.values():
                self.assertEqual(tc.verify_signed_announcement(s), [])
        pinned = {tier: tiers[tier].ops[1].tier_pubkey
                  for tier in tiers}
        self.assertEqual(
            tc.verify_signed_cohort_set(signed_pair, pinned), [])
        reveals = {}
        for tier, t in tiers.items():
            signers = list(range(1, t.threshold + 1))
            t.attest(signers)
            secrets = {op.aggregate_attestation()
                       for op in t.ops.values()}
            self.assertEqual(len(secrets), 1)   # observers too
            reveals[tier] = t.ops[7].reveal(announcements)
            self.assertEqual(
                tc.verify_cohort_reveal(reveals[tier],
                                        announcements), [])
            self.assertEqual(reveals[tier]["cohort_set_id"],
                             tc.cohort_set_id(announcements))
        # The section 31 flood accepts exactly this material.
        result = cohort_transport.run_cohort_session(
            "USD", MATURITY, pinned,
            seeded_announcements={1: list(signed_pair.values())},
            seeded_reveals={2: list(reveals.values())})
        for view in result["views"].values():
            self.assertEqual(view["cohort_set_id"],
                             tc.cohort_set_id(announcements))
            self.assertEqual(
                {t: r["bucket"] for t, r in
                 view["accepted_reveals"].items()},
                {"normal": BUCKET, "stress": BUCKET})

    def test_no_object_holds_another_operators_share(self):
        t = Tier()
        t.ready()
        key_secrets = {i: op._key_share._secret_share
                       for i, op in t.ops.items()}
        nonce_secrets = {
            i: op._cohort["nonce_share"]._secret_share
            for i, op in t.ops.items()}
        self.assertEqual(len(set(key_secrets.values())), 7)
        def held_ints(obj, seen=None):
            seen = set() if seen is None else seen
            if id(obj) in seen:
                return set()
            seen.add(id(obj))
            if isinstance(obj, bool):
                return set()
            if isinstance(obj, int):
                return {obj}
            if isinstance(obj, dict):
                out = set()
                for k, v in obj.items():
                    out |= held_ints(k, seen) | held_ints(v, seen)
                return out
            if isinstance(obj, (list, tuple, set, frozenset)):
                out = set()
                for v in obj:
                    out |= held_ints(v, seen)
                return out
            if hasattr(obj, "__dict__"):
                return held_ints(vars(obj), seen)
            return set()

        for i, op in t.ops.items():
            held = held_ints(op)
            self.assertIn(key_secrets[i], held)   # the scan works
            for j in range(1, 8):
                if j != i:
                    self.assertNotIn(key_secrets[j], held)
                    self.assertNotIn(nonce_secrets[j], held)
            self.assertEqual(op._key_share.identifier, i)
            self.assertEqual(op._cohort["nonce_share"].identifier, i)

    def test_aggregate_identical_to_in_process_path(self):
        t = Tier()
        anns, _ = t.ready()
        signers = [1, 2, 3, 4, 5]
        t.attest(signers)
        distributed = t.ops[1].aggregate_attestation()
        # Test-only reconstruction: the same dealer coefficients
        # through frost.dkg in one process, threshold_cohort's
        # own participants and aggregation.
        key = frost.dkg(5, 7, dealer_coeffs=t.key_coeffs)
        nonce = frost.dkg(5, 7, dealer_coeffs=t.nonce_coeffs)
        self.assertEqual(td._even_compressed(key[1].group_pubkey),
                         anns[1]["oracle_pubkey"])
        self.assertEqual(td._even_compressed(nonce[1].group_pubkey),
                         anns[1]["nonce_pubkey"])
        shares = {i: tc.CohortParticipant(
            "normal", key[i], nonce[i]).cohort_share(
                anns[1], bucket=BUCKET, signer_ids=signers)
            for i in signers}
        self.assertEqual(
            tc.aggregate_attestation(anns[1], shares, bucket=BUCKET),
            distributed)


class DkgAdversarialTest(unittest.TestCase):
    def test_bad_dealer_share_repaired_or_disqualified(self):
        # Dealer 7 sends operator 1 a wrong private share, then
        # refuses the complaint repair: disqualified everywhere,
        # the other six still finalize one key (5-of-7).
        t = Tier()
        transcripts = t.key_ceremony(
            shares={7: {"share_overrides": {1: 999_999}}},
            responses={7: {"omit": (1,)}})
        for tr in transcripts.values():
            self.assertIn(7, tr["disqualified"])
            self.assertEqual(tr["qualified"], [1, 2, 3, 4, 5, 6])
        self.assertEqual(len({op.tier_pubkey
                              for op in t.ops.values()}), 1)
        # And the tier still serves a cohort end to end.
        t.run_cohort()
        t.sign([1, 2, 3, 4, 5])
        t.attest([1, 2, 3, 4, 5])
        self.assertTrue(tc.verify_attestation(
            t.ops[1].announcement, t.ops[1].aggregate_attestation(),
            bucket=BUCKET))

    def test_cohort_reuse_and_off_schedule_refused(self):
        t = Tier()
        t.key_ceremony()
        with self.assertRaises(co.CohortOperatorError):
            t.ops[1].begin_cohort(currency="USD",
                                  maturity=MATURITY + 1,
                                  announced_at=NOW)
        t.run_cohort()
        t.ops[1].close_cohort(abandon=True)
        with self.assertRaisesRegex(co.CohortOperatorError,
                                    "already used"):
            t.ops[1].begin_cohort(**TERMS)


class AttestationAdversarialTest(unittest.TestCase):
    def test_below_threshold_nothing_opens_or_burns(self):
        t = Tier("stress", 30_000)
        t.ready(nonce_salt=40_000)
        with self.assertRaisesRegex(co.CohortOperatorError,
                                    "below the stress threshold"):
            t.ops[1].open_attestation(bucket=BUCKET,
                                      signer_ids=[1, 2, 3, 4, 5])
        self.assertFalse(t.ops[1].burned)
        t.attest([1, 2, 3, 4, 5, 6])       # full set still works
        self.assertTrue(t.ops[1].aggregate_attestation())

    def test_missing_signer_aggregates_nothing_offline_excluded(self):
        t = Tier()
        t.ready()
        # Operators 6 and 7 down before the set is agreed: not in
        # it, and 5-of-7 closes without them ever opening.
        signers = [1, 2, 3, 4, 5]
        envs = {i: t.ops[i].open_attestation(
            bucket=BUCKET, signer_ids=signers) for i in signers}
        for i, env in envs.items():
            if i != 5:
                t.deliver(env, to=signers)
        with self.assertRaisesRegex(co.CohortOperatorError,
                                    "missing from \\[5\\]"):
            t.ops[1].aggregate_attestation()
        t.deliver(envs[5], to=signers)
        self.assertTrue(t.ops[1].aggregate_attestation())
        self.assertFalse(t.ops[6].burned)

    def test_false_share_refused_by_name(self):
        t = Tier()
        t.ready()
        signers = [1, 2, 3, 4, 5]
        envs = {}
        for i, op in t.ops.items():
            envs[i] = op.open_attestation(
                bucket=BUCKET, signer_ids=signers,
                share_override=123_456 if i == 3 else None)
        results = {}
        for i in signers:
            results[i] = t.deliver(envs[i])
        self.assertEqual(results[3][1]["status"], "conflict")
        evidence = t.ops[1].attestation_evidence
        self.assertEqual(evidence[0]["sender"], 3)
        self.assertIn("does not verify", evidence[0]["reason"])
        with self.assertRaisesRegex(co.CohortOperatorError,
                                    "operator 3"):
            t.ops[1].aggregate_attestation()

    def test_other_bucket_and_equivocation_evidence(self):
        t = Tier()
        t.ready()
        signers = [1, 2, 3, 4, 5]
        # Operator 2's patched client pre-computes a REAL second
        # share for another bucket before its honest burn.
        second = dishonest_share(t.ops[2], BUCKET + 1, signers)
        envs = t.attest(signers)
        evil = craft_share(t.ops[2], BUCKET + 1, signers, second)
        got = t.ops[1].receive(copy.deepcopy(evil))
        self.assertEqual(got["status"], "conflict")
        evidence = t.ops[1].attestation_evidence[-1]
        self.assertEqual(evidence["sender"], 2)
        self.assertTrue(evidence["share_verifies"])
        self.assertIn("equivocation", evidence["reason"])
        self.assertIn("leaked", evidence["reason"])
        self.assertEqual(evidence["bucket"], BUCKET + 1)
        self.assertEqual(evidence["agreed_bucket"], BUCKET)
        with self.assertRaises(co.CohortOperatorError):
            t.ops[1].aggregate_attestation()
        # An operator who never saw the second share is not
        # silently poisoned (boardless bound, stated): it
        # aggregates the agreed bucket.
        self.assertTrue(t.ops[4].aggregate_attestation())
        self.assertTrue(envs)

    def test_other_cohort_replay_and_duplicate(self):
        t = Tier()
        t.ready()
        signers = [1, 2, 3, 4, 5]
        envs = t.attest(signers)
        # Identical redelivery: idempotent duplicate.
        self.assertEqual(
            t.ops[1].receive(copy.deepcopy(envs[2]))["status"],
            "duplicate")
        secret = t.ops[1].aggregate_attestation()
        # Next cohort: last cohort's signed share replays into
        # no live session, by name.
        for op in t.ops.values():
            op.aggregate_attestation()
            op.close_cohort()
        terms = {"currency": "USD", "maturity": MATURITY + 86_400,
                 "announced_at": NOW}
        t.run_cohort(nonce_salt=50_000, terms=terms)
        t.sign(signers)
        t.attest(signers, bucket=BUCKET, skip=signers)
        with self.assertRaisesRegex(co.CohortOperatorError,
                                    "replay across"):
            t.ops[1].receive(copy.deepcopy(envs[2]))
        self.assertTrue(secret)

    def test_bystander_share_ignored_with_evidence(self):
        t = Tier()
        t.ready()
        signers = [1, 2, 3, 4, 5]
        outsider = dishonest_share(t.ops[6], BUCKET,
                                   [1, 2, 3, 4, 6])
        t.attest(signers)
        evil = craft_share(t.ops[6], BUCKET, [1, 2, 3, 4, 6],
                           outsider)
        self.assertEqual(t.ops[1].receive(evil)["status"], "ignored")
        self.assertIn("outside the agreed signer set",
                      t.ops[1].attestation_evidence[-1]["reason"])
        self.assertTrue(t.ops[1].aggregate_attestation())

    def test_second_binding_and_unsigned_attestation_refused(self):
        t = Tier()
        t.key_ceremony()
        t.run_cohort()
        with self.assertRaisesRegex(co.CohortOperatorError,
                                    "not signed yet"):
            t.ops[1].open_attestation(bucket=BUCKET,
                                      signer_ids=[1, 2, 3, 4, 5])
        self.assertFalse(t.ops[1].burned)
        t.sign([1, 2, 3, 4, 5])
        t.attest([1, 2, 3, 4, 5])
        with self.assertRaisesRegex(co.CohortOperatorError,
                                    "one cohort, one bucket"):
            t.ops[1].open_attestation(bucket=BUCKET + 1,
                                      signer_ids=[1, 2, 3, 4, 5])
        # Identical re-open re-issues the identical envelope.
        again = t.ops[1].open_attestation(
            bucket=BUCKET, signer_ids=[1, 2, 3, 4, 5])
        self.assertEqual(t.ops[2].receive(again)["status"],
                         "duplicate")

    def test_forged_envelope_refused_by_transport(self):
        t = Tier()
        t.ready()
        envs = t.attest([1, 2, 3, 4, 5], skip=[2])
        forged = copy.deepcopy(envs[2])
        forged["payload"] = (b'{"v":1}').hex()
        with self.assertRaises(transport.TransportError):
            t.ops[1].receive(forged)


if __name__ == "__main__":
    unittest.main()
