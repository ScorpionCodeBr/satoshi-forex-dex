# Offline tests for slice A10's remaining bit: the v2 price-round
# signing session in tier_operator.py over transport envelopes.
# Each operator object holds only its own DKG key share; rounds
# are built unsigned by attestation_v2.build_round_v2 (the
# producer half), signed by per-operator FROST sessions -- one
# round delivered as real loopback TCP bytes through
# socket_carrier.py -- and consumed by the real engine.
#
# Honest limits: one test process holds all operator objects
# (and their test identity secrets), so this proves the
# session, the transport binding and the refusals, not
# operator independence, a real network, or independent price
# verification by each operator (the unsigned round is
# caller-supplied). Loopback is labelled emulation. No real
# funds, no mainnet.

import copy
import hashlib
import itertools
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import attestation_v2  # noqa: E402
import engine  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402

from prototype.oracle import (socket_carrier as sc,  # noqa: E402
                              threshold_dlc as td, tier_operator,
                              transport)
from prototype.oracle.tests.test_tier_operator import (  # noqa: E402
    TERMS, Harness)
from prototype.oracle.tests.test_tier_operator_board import (  # noqa: E402
    BoardHarness)

NOW = 1_796_990_000
USD = 100
BASE = 90_000 * USD
TERMS_USD = dict(TERMS, currency="USD",
                 event_id="sfd-a10-transport-2026-12-22")
SPOTS = dict(
    btc_usd_spot_prices=dict(zip(oracle.BTC_SOURCES[1:],
                                 (90_010.0, 89_990.0, 90_000.0))),
    btc_eur_spot_prices=dict(zip(oracle.BTC_EUR_SOURCES,
                                 (83_340.0, 83_330.0, 83_333.33))),
    eur_usd_prices=dict(zip(oracle.EUR_SOURCES,
                            (1.0855, 1.0800, 1.0801))),
    ecb_date="2026-12-10")
USER_KEY = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5")
HP_KEY = bytes.fromhex(
    "02f9308a019258c31049344f85a89d5229b531c845836f99b08601f113bce036f9")
_attempts = itertools.count(1)


def calm():
    return stress_twap.select_attested_price(
        BASE, 92_000 * USD, 91_000 * USD, None, BASE)


def crash():
    return stress_twap.select_attested_price(
        63_000 * USD, 44_100 * USD, 53_550 * USD, 4_646_250,
        76_500 * USD)


def unsigned_round(tier, set_id, *, selection=None, twap_end=NOW):
    rnd, halts = attestation_v2.build_round_v2(
        selection=calm() if selection is None else selection,
        twap_end=twap_end, threshold_tier=tier,
        oracle_set_id=set_id, now=NOW, **SPOTS)
    assert not halts, halts
    return rnd


def abort_all(h):
    for op in h.ops.values():
        if op._round_signing is not None:
            op.abort_round_signing()


def open_all(h, rnd, signers, set_id, attempt):
    envs = {}
    for i, op in h.ops.items():
        env = op.open_round_signing(
            copy.deepcopy(rnd), signers, oracle_set_id=set_id,
            attempt=attempt)
        if env is not None:
            envs[i] = env
    return envs


def run_session(h, rnd, signers, set_id, *, attempt=None,
                share_overrides=None, deliver=None):
    """Open everywhere, deliver commitments then shares.
    `deliver(env)` defaults to in-process broadcast; the socket
    test passes loopback TCP delivery. Returns (attempt,
    commitment envs, share envs); aggregation is the caller's."""
    attempt = next(_attempts) if attempt is None else attempt
    deliver = h.deliver_broadcast if deliver is None else deliver
    commitments = open_all(h, rnd, signers, set_id, attempt)
    for env in commitments.values():
        deliver(env)
    shares = {}
    for i in signers:
        env = h.ops[i].round_share_envelope(
            share_override=(share_overrides or {}).get(i))
        shares[i] = env
        deliver(env)
    return attempt, commitments, shares


class TransportRoundTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.harnesses = {}
        anns = {}
        for tier, key_salt, nonce_salt in (
                ("normal", 10_000, 20_000),
                ("stress", 110_000, 120_000)):
            h = Harness(tier=tier, key_salt=key_salt)
            h.run_key_ceremony()
            announcements, _ = h.run_event(
                TERMS_USD, nonce_salt=nonce_salt)
            cls.harnesses[tier] = h
            anns[tier] = announcements[1]
        assert td.verify_oracle_set(anns) == []
        cls.set_id = td.oracle_set_id(anns)
        cls.pubkeys = {t: bytes.fromhex(a["oracle_pubkey"])[1:]
                       for t, a in anns.items()}

    def tearDown(self):
        for h in self.harnesses.values():
            abort_all(h)

    def opened_engine(self):
        eng = engine.Engine()
        eng.open_vault("vault-1", currency="USD", mint_cents=10_000,
                       user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
                       oracle_set_id=self.set_id,
                       tier_pubkeys=self.pubkeys)
        return eng

    def test_socket_round_mints_stress_round_redeems(self):
        h = self.harnesses["normal"]
        rnd = unsigned_round("normal", self.set_id)
        nodes = {i: sc.SocketCarrierNode(op)
                 for i, op in h.ops.items()}
        try:
            peers = {i: n.address for i, n in nodes.items()}

            def deliver(env):
                acks = sc.deliver(env, peers)
                self.assertEqual(
                    {a["status"] for a in acks.values()},
                    {"accepted"}, acks)

            run_session(h, rnd, [2, 3, 5, 6, 7], self.set_id,
                        deliver=deliver)
        finally:
            for n in nodes.values():
                n.close()
        # A non-signer aggregates; every operator gets the
        # identical signed round, and no event nonce burned.
        signed = h.ops[1].aggregate_round()
        for i, op in h.ops.items():
            if i != 1:
                self.assertEqual(op.aggregate_round(), signed)
            self.assertFalse(op.burned)
        verdict = attestation_v2.validate_round_v2(
            signed, self.pubkeys, purpose="mint",
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(verdict.ok, verdict.failures)
        self.assertEqual(verdict.tier, "normal")

        eng = self.opened_engine()
        minted = eng.mint("vault-1", signed, stress_fired=False,
                          breaker_active=False, now=NOW)
        self.assertTrue(minted.applied, minted.failures)
        self.assertEqual(eng.supply_cents("USD"), 10_000)
        total = minted.entry["total_sats"]

        stress_h = self.harnesses["stress"]
        run_session(stress_h,
                    unsigned_round("stress", self.set_id,
                                   selection=crash()),
                    [1, 2, 4, 5, 6, 7], self.set_id)
        stress = stress_h.ops[3].aggregate_round()
        abort_all(stress_h)
        self.assertEqual(stress["twap_window_seconds"], 900)
        paid = eng.redeem("vault-1", stress, stress_fired=True,
                          breaker_active=True, now=NOW)
        self.assertTrue(paid.applied, paid.failures)
        self.assertEqual(
            paid.entry["user_sats"] + paid.entry["hp_sats"], total)
        self.assertEqual(eng.supply_cents("USD"), 0)
        self.assertEqual(eng.vault("vault-1")["status"], "settled")

    def test_quorum_missing_share_and_wrong_operator(self):
        h = self.harnesses["normal"]
        rnd = unsigned_round("normal", self.set_id, twap_end=NOW - 60)
        # Below threshold: refused before any session opens.
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].open_round_signing(
                rnd, [1, 2, 3, 4], oracle_set_id=self.set_id,
                attempt=next(_attempts))
        self.assertIsNone(h.ops[1]._round_signing)
        stress_h = self.harnesses["stress"]
        with self.assertRaises(tier_operator.TierOperatorError):
            stress_h.ops[1].open_round_signing(
                unsigned_round("stress", self.set_id,
                               selection=crash(), twap_end=NOW - 60),
                [1, 2, 3, 4, 5], oracle_set_id=self.set_id,
                attempt=next(_attempts))

        signers = [2, 3, 5, 6, 7]
        commitments = open_all(h, rnd, signers, self.set_id,
                               next(_attempts))
        # Absent operators: no share is produced while any
        # signer's commitment is missing (fail-closed, the
        # attempt is not burned by asking).
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[2].round_share_envelope()
        self.assertIn("missing", str(ctx.exception))
        # A commitment tampered in transit fails transport
        # authentication and records nothing.
        tampered = copy.deepcopy(commitments[3])
        tampered["payload"] = ("0" if tampered["payload"][0] != "0"
                                else "1") + tampered["payload"][1:]
        with self.assertRaises(transport.TransportError):
            h.ops[4].receive(tampered)
        self.assertNotIn(3, h.ops[4]._round_signing["commitments"])
        for env in commitments.values():
            h.deliver_broadcast(env)
        # Wrong operator: non-signer 1 forges a share envelope
        # through its own session sender; ignored, not recorded.
        signing = h.ops[1]._round_signing
        payload = tier_operator._canonical({
            "v": 1,
            "unsigned_round_hash": signing["unsigned_round_hash"],
            "signer": 1,
            "z": tier_operator.dkg_transport._encode_scalar(777)})
        forged = signing["channel"].sender.send(
            "round_share", transport.BROADCAST, payload, phase=2)
        self.assertEqual(
            h.ops[4].receive(copy.deepcopy(forged))["status"],
            "ignored")
        # A withheld share: aggregation refuses and releases
        # nothing; delivering it later still completes, so the
        # refusal burned nothing.
        withheld = None
        for i in signers:
            env = h.ops[i].round_share_envelope()
            if i == 7:
                withheld = env
            else:
                h.deliver_broadcast(env)
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[4].aggregate_round()
        self.assertIn("missing", str(ctx.exception))
        h.deliver_broadcast(withheld)
        signed = h.ops[4].aggregate_round()
        self.assertTrue(attestation_v2.validate_round_v2(
            signed, self.pubkeys, purpose="settlement",
            stress_fired=False, breaker_active=False, now=NOW).ok)

    def test_tamper_divergence_and_shape_refusals(self):
        h = self.harnesses["normal"]
        rnd = unsigned_round("normal", self.set_id, twap_end=NOW - 120)
        for bad in (dict(rnd, signature="00" * 64),
                    dict(rnd, threshold_tier="stress"),
                    dict(rnd, oracle_set_id="ab" * 32),
                    dict(rnd, signer_count=5),
                    {k: v for k, v in rnd.items()
                     if k != "eur_usd_micro"}):
            with self.assertRaises(tier_operator.TierOperatorError):
                h.ops[1].open_round_signing(
                    bad, [1, 2, 3, 4, 5],
                    oracle_set_id=self.set_id,
                    attempt=next(_attempts))
            self.assertIsNone(h.ops[1]._round_signing)

        # Divergent rounds land in different sessions: operator
        # 2's commitment for a tampered price replays into
        # nothing at operator 1.
        attempt = next(_attempts)
        h.ops[1].open_round_signing(
            copy.deepcopy(rnd), [1, 2, 3, 4, 5],
            oracle_set_id=self.set_id, attempt=attempt)
        tampered = dict(rnd,
                        btc_usd_twap_cents=rnd["btc_usd_twap_cents"]
                        + 100 * USD)
        env2 = h.ops[2].open_round_signing(
            tampered, [1, 2, 3, 4, 5], oracle_set_id=self.set_id,
            attempt=attempt)
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].receive(copy.deepcopy(env2))
        abort_all(h)

        # Caller mutation after open changes nothing signed, and
        # a tampered signed round moves no engine state.
        mutable = copy.deepcopy(rnd)
        commitments = {}
        attempt = next(_attempts)
        for i, op in h.ops.items():
            env = op.open_round_signing(
                mutable, [1, 2, 3, 4, 5],
                oracle_set_id=self.set_id, attempt=attempt)
            if env is not None:
                commitments[i] = env
        mutable["btc_usd_twap_cents"] += 999 * USD
        for env in commitments.values():
            h.deliver_broadcast(env)
        for i in (1, 2, 3, 4, 5):
            h.deliver_broadcast(h.ops[i].round_share_envelope())
        signed = h.ops[6].aggregate_round()
        self.assertEqual(signed["btc_usd_twap_cents"],
                         rnd["btc_usd_twap_cents"])
        eng = self.opened_engine()
        before = (eng.supply_cents("USD"), eng.fees_sats,
                   eng.vault("vault-1")["status"], len(eng.journal))
        forged = dict(signed,
                      btc_usd_twap_cents=signed["btc_usd_twap_cents"]
                      + 100 * USD)
        result = eng.mint("vault-1", forged, stress_fired=False,
                          breaker_active=False, now=NOW)
        self.assertFalse(result.applied)
        self.assertEqual(
            (eng.supply_cents("USD"), eng.fees_sats,
             eng.vault("vault-1")["status"], len(eng.journal)),
            before)
        self.assertTrue(eng.mint(
            "vault-1", signed, stress_fired=False,
            breaker_active=False, now=NOW).applied)

    def test_bad_share_identified_conflict_poisons_retry(self):
        h = self.harnesses["normal"]
        rnd = unsigned_round("normal", self.set_id, twap_end=NOW - 180)
        attempt, _, dead_shares = run_session(
            h, rnd, [1, 2, 3, 4, 5], self.set_id,
            share_overrides={3: 12345})
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[7].aggregate_round()
        self.assertIn("signer 3", str(ctx.exception))
        abort_all(h)
        # The consumed attempt never re-runs; a new attempt
        # succeeds and the dead shares replay into nothing.
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[7].open_round_signing(
                copy.deepcopy(rnd), [1, 2, 3, 4, 5],
                oracle_set_id=self.set_id, attempt=attempt)
        run_session(h, rnd, [1, 2, 3, 4, 5], self.set_id)
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[7].receive(copy.deepcopy(dead_shares[1]))
        self.assertIn("signature", h.ops[7].aggregate_round())
        abort_all(h)

        # Conflicting commitment from one signer poisons the
        # session instead of picking a winner.
        rnd2 = unsigned_round("normal", self.set_id,
                              twap_end=NOW - 240)
        commitments = open_all(h, rnd2, [1, 2, 3, 4, 5],
                               self.set_id, next(_attempts))
        for env in commitments.values():
            h.deliver_broadcast(env)
        signing = h.ops[2]._round_signing
        payload = tier_operator._canonical({
            "v": 1,
            "unsigned_round_hash": signing["unsigned_round_hash"],
            "signer": 2,
            "hiding": tier_operator.dkg_transport._encode_point(
                tier_operator.frost._point_mul(4242)),
            "binding": tier_operator.dkg_transport._encode_point(
                tier_operator.frost._point_mul(4343))})
        env = signing["channel"].sender.send(
            "round_commitment", transport.BROADCAST, payload, phase=1)
        self.assertEqual(
            h.ops[7].receive(copy.deepcopy(env))["status"],
            "conflict")
        for i in (1, 2, 3, 4, 5):
            h.deliver_broadcast(h.ops[i].round_share_envelope())
        with self.assertRaises(tier_operator.TierOperatorError) as ctx:
            h.ops[7].aggregate_round()
        self.assertIn("poisoned", str(ctx.exception))


class BoardPersistenceRoundTest(unittest.TestCase):
    # Key ceremony only: the pinned oracle_set_id is an explicit
    # caller input, so no event is needed to prove the board
    # slots and the durable consumed attempt.
    SET_ID = hashlib.sha256(b"sfd a10 board test set").hexdigest()

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.h = BoardHarness(state_dir=cls.tmp.name)
        cls.h.run_key_ceremony()

    @classmethod
    def tearDownClass(cls):
        for op in cls.h.ops.values():
            op.close()
        cls.tmp.cleanup()

    def tearDown(self):
        abort_all(self.h)

    def test_board_slots_and_restart_consumes_attempt(self):
        h = self.h
        rnd = unsigned_round("normal", self.SET_ID)
        run_session(h, rnd, [1, 2, 3, 4, 5], self.SET_ID)
        session = h.ops[7]._round_signing["channel"].session
        slots = {e["slot"] for e in
                 h.boards.boards[session].entries()}
        self.assertEqual(
            slots,
            {f"round_commitment:{i}" for i in (1, 2, 3, 4, 5)}
            | {f"round_share:{i}" for i in (1, 2, 3, 4, 5)})
        self.assertIn("signature", h.ops[7].aggregate_round())
        abort_all(h)

        # An attempt opened before a restart stays consumed
        # after it; the retry is a new attempt that completes
        # with the restored operator.
        rnd2 = unsigned_round("normal", self.SET_ID,
                              twap_end=NOW - 60)
        attempt = next(_attempts)
        open_all(h, rnd2, [1, 2, 3, 4, 5], self.SET_ID, attempt)
        abort_all(h)
        h.ops[1].close()
        h.ops[1] = tier_operator.TierOperator.restore(
            h.paths[1], h.secrets[1],
            board_factory=h.boards.factory)
        with self.assertRaises(tier_operator.TierOperatorError):
            h.ops[1].open_round_signing(
                copy.deepcopy(rnd2), [1, 2, 3, 4, 5],
                oracle_set_id=self.SET_ID, attempt=attempt)
        run_session(h, rnd2, [1, 2, 3, 4, 5], self.SET_ID)
        signed = h.ops[7].aggregate_round()
        pubkeys = {"normal": bytes.fromhex(
            h.ops[1].tier_pubkey)[1:], "stress": USER_KEY[1:]}
        # Signature judged under the restored operator's tier
        # key (the dummy stress key only fills the pin shape;
        # validate requires exactly the claimed tier).
        verdict = attestation_v2.validate_round_v2(
            signed, pubkeys, purpose="settlement",
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(verdict.ok, verdict.failures)


if __name__ == "__main__":
    unittest.main()
