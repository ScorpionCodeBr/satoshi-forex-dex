# Per-operator early transport: separate processes over loopback
# sockets, burn state that survives SIGKILL, authenticated and
# encrypted shares, atomic board publication, rogue and forged
# material refused by name.
#
# Fixture honesty: one event per path is made once (frost.dkg is
# pure Python and slow) and re-provisioned into a fresh directory
# per scenario. That reuses test nonces across isolated scenarios,
# which production must never do -- provisioning refuses an
# existing state file and a burned event object, and each scenario
# here has its own state and board. The harness holding identity
# secrets to sign rogue or peer envelopes is likewise test
# machinery, labelled where it happens.
import copy
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from prototype.oracle import cohort_attestation as cohort
from prototype.oracle import early_settlement as es
from prototype.oracle import early_transport as et
from prototype.oracle import socket_carrier, transport
from prototype.oracle.bip340 import pubkey_from_secret

ROOT = Path(__file__).resolve().parents[3]
CREATED, STARTS, MATURITY = 1_700_000_000, 1_700_003_600, 1_700_604_800
CHECKPOINT = es.checkpoints_for_vault(CREATED, MATURITY)[0]
# Inside the event window. These scenarios used to run on the
# real clock, years past their 2023 maturity -- which is how the
# missing clock ceiling (final adversarial M4) went unnoticed.
NOW = STARTS + 3_600
SIGNERS = [1, 2, 3, 4, 5, 6]
OUTCOME = {"step": 20, "user_sats": 185_185, "hp_sats": 37_037}
OTHER = {"step": 19, "user_sats": 186_000, "hp_sats": 36_222}
IDENTITIES = {i: bytes([i * 7]) * 32 for i in range(1, 8)}
ROSTER = transport.Roster({i: pubkey_from_secret(s)
                           for i, s in IDENTITIES.items()})


def free_ports(count):
    sockets = []
    for _ in range(count):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        sockets.append(sock)
    ports = [s.getsockname()[1] for s in sockets]
    for sock in sockets:
        sock.close()
    return ports


class Net:
    """In-process delivery of the exact persisted envelopes."""

    def __init__(self, ops):
        self.ops = ops
        self.delivered = set()
        self.refused = []

    def pump(self, step_ids=None):
        for oid, op in self.ops.items():
            if step_ids is None or oid in step_ids:
                op.step()
        for oid, op in self.ops.items():
            for recipient, env in op.outgoing():
                targets = ([recipient] if recipient is not None
                           else [j for j in self.ops if j != oid])
                for peer in targets:
                    key = (transport.envelope_hash(env), peer)
                    if key in self.delivered or peer not in self.ops:
                        continue
                    self.delivered.add(key)
                    try:
                        self.ops[peer].receive(env)
                    except Exception as exc:    # recorded, judged
                        self.refused.append((oid, peer, str(exc)))

    def run(self, rounds=8):
        for _ in range(rounds):
            self.pump()


class EarlyTransportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.event = es.EarlyThresholdEvent(
            event_id="v-early-1", vault_id_hex="11" * 32,
            currency="USD", starts_at=STARTS, maturity=MATURITY,
            now=CREATED)
        cls.signed = cls.event.sign_announcement(SIGNERS)

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="early-transport-")
        self.paths = et.provision_threshold(
            self.event, self.signed, ROSTER, IDENTITIES, self.dir)
        self.board = et.BoardFile(
            ROSTER, os.path.join(self.dir, "board.json"))
        self.opened = []

    def tearDown(self):
        for op in self.opened:
            op.close()

    def open(self, oid, observation=OUTCOME, **kw):
        op = et.EarlyOperator(
            state_path=self.paths[oid]["state_path"],
            identity_secret=IDENTITIES[oid], board=self.board,
            proposer_id=kw.pop("proposer_id", 1),
            observation=observation,
            aggregate_grace_seconds=kw.pop("grace", 0),
            clock=kw.pop("clock", lambda: NOW), **kw)
        self.opened.append(op)
        return op

    def harness_sender(self, oid, session=None):
        """The test signing as an operator it did not open."""
        return transport.Sender(
            ROSTER,
            session or et.session_for(ROSTER,
                                      self.event.announcement),
            oid, IDENTITIES[oid])

    def harness_observation(self, sender, outcome=OUTCOME,
                            observed_at=None):
        return sender.send(
            et.OBSERVATION_KIND, transport.BROADCAST,
            et._canonical({"v": 1, "type": "observation",
                           "event_id": "v-early-1", "outcome": outcome,
                           "observed_at": NOW if observed_at is None
                           else observed_at}))

    def valid_reveal(self, outcome=OUTCOME):
        """A reveal that really attests, from a deep copy of the
        harness event -- a threshold ignoring its burn, which is
        exactly the rogue a second valid reveal requires."""
        event = copy.deepcopy(self.event)
        shares = {i: event.attestation_share(
            i, step=outcome["step"], user_sats=outcome["user_sats"],
            hp_sats=outcome["hp_sats"], signer_ids=SIGNERS)
            for i in SIGNERS}
        return {"event_id": "v-early-1", "step": outcome["step"],
                "secret": event.aggregate(
                    shares, step=outcome["step"],
                    user_sats=outcome["user_sats"],
                    hp_sats=outcome["hp_sats"])}

    def harness_proposal(self, sender, outcome=OUTCOME,
                         signer_ids=SIGNERS):
        return sender.send(
            et.PROPOSAL_KIND, transport.BROADCAST,
            et._canonical({"v": 1, "type": "proposal",
                           "event_id": "v-early-1", "outcome": outcome,
                           "signer_ids": signer_ids}))

    # -- the honest protocol --------------------------------------

    def test_six_operators_reveal_to_the_board_seventh_absent(self):
        ops = {i: self.open(i) for i in SIGNERS}   # 7 never opens
        Net(ops).run()
        reveals = self.board.reveals()
        self.assertEqual(sorted(reveals), ["v-early-1"])
        reveal = reveals["v-early-1"]["reveal"]
        self.assertTrue(es.verify_early_attestation(
            self.event.announcement, reveal["secret"], step=20,
            user_sats=OUTCOME["user_sats"], hp_sats=OUTCOME["hp_sats"]))
        self.assertTrue(all(op.burned for op in ops.values()))
        # Shares travelled encrypted to one recipient each: the
        # wire bytes carry no share scalar.
        for op in ops.values():
            own = op._snap["burned"]["own_shares"]
            for recipient, env in op.outgoing():
                if env["kind"] == et.SHARE_KIND:
                    self.assertTrue(env["confidential"])
                    self.assertIsNotNone(recipient)
                    for share in own:
                        self.assertNotIn(share, env["payload"])
        # One board entry, whoever aggregated; the slot is write-once.
        self.assertEqual(len(self.board.snapshot()["entries"]), 1)

    def test_any_signer_publishes_when_the_proposer_stops(self):
        ops = {i: self.open(i) for i in SIGNERS}
        net = Net(ops)
        net.pump()                      # observations
        net.pump()                      # proposal + proposer share
        net.pump(step_ids=[2, 3, 4, 5, 6])   # proposer now silent
        net.pump(step_ids=[3])
        self.assertEqual(ops[3].published, "published")
        self.assertIn("v-early-1", self.board.reveals())

    def test_clock_discipline_silence_before_the_event(self):
        op = self.open(2, clock=lambda: STARTS - 1)
        op.step()
        self.assertEqual(op.outgoing(), [])
        sender = self.harness_sender(3)
        with self.assertRaises(et.EarlyTransportError) as caught:
            op.receive(self.harness_observation(
                sender, observed_at=STARTS - 10))
        self.assertIn("before the event", str(caught.exception))

    def test_operator_never_burns_on_an_outcome_it_did_not_see(self):
        op = self.open(2, observation=OUTCOME)
        op.step()
        senders = {i: self.harness_sender(i) for i in (1, 3, 4, 5, 6)}
        for sender in senders.values():
            op.receive(self.harness_observation(sender, OTHER))
        op.receive(self.harness_proposal(senders[1], OTHER))
        op.step()
        self.assertFalse(op.burned)
        self.assertTrue(any("own observation" in r
                            for r in op.refusals))

    # -- rogue and forged -----------------------------------------

    def test_rogue_share_is_an_identifiable_abort_nothing_published(self):
        ops = {i: self.open(i) for i in (1, 2, 3, 4, 5)}
        rogue = self.harness_sender(6)      # real identity, bad share
        net = Net(ops)
        net.pump()
        for op in ops.values():
            op.receive(self.harness_observation(rogue))
        net.run(3)                          # proposal, honest shares
        bad = {"v": 1, "type": "attest_share", "event_id": "v-early-1",
               "outcome": OUTCOME, "signer_ids": SIGNERS,
               "shares": ["00" * 31 + "2a"]}
        for oid, op in ops.items():
            op.receive(rogue.send(et.SHARE_KIND, oid,
                                  et._canonical(bad)))
        ops[1].step()
        self.assertEqual(self.board.reveals(), {})
        self.assertTrue(any("signer 6" in r for r in ops[1].refusals),
                        ops[1].refusals)

    def test_forged_foreign_and_equivocating_material_refuses(self):
        op = self.open(2)
        op.step()
        sender = self.harness_sender(3)
        env = self.harness_observation(sender)
        forged = dict(env, payload="00" * 8)    # signature now lies
        with self.assertRaises(transport.TransportError):
            op.receive(forged)
        foreign = self.harness_sender(
            3, session=transport.session_id(ROSTER, "another",
                                            b"event"))
        with self.assertRaises(transport.TransportError):
            op.receive(self.harness_observation(foreign))
        op.receive(env)
        with self.assertRaises(et.EarlyTransportError) as caught:
            op.receive(self.harness_observation(sender, OTHER))
        self.assertIn("equivocation", str(caught.exception))
        not_proposer = self.harness_sender(4)
        with self.assertRaises(et.EarlyTransportError):
            op.receive(self.harness_proposal(not_proposer))
        # An in-band step has no outcome here at all.
        with self.assertRaises(Exception):
            et.validate_outcome("threshold", self.event.announcement,
                                {"step": 100, "user_sats": 1,
                                 "hp_sats": 1})

    def test_restart_keeps_the_burn_and_the_exact_envelopes(self):
        ops = {i: self.open(i) for i in SIGNERS}
        Net(ops).run(3)
        self.assertTrue(ops[2].burned)
        standing = ops[2].status()["share_envelopes"]
        ops[2].close()
        self.opened.remove(ops[2])
        again = self.open(2, observation=OTHER)   # changed its mind
        again.step()
        self.assertTrue(again.burned)
        self.assertEqual(again.status()["share_envelopes"], standing)
        self.assertTrue(any("standing observation governs" in r
                            for r in again.refusals))
        proposer = self.harness_sender(1)
        # A fresh chain from the harness would equivocate at the
        # inbox; judge the proposal rule itself instead.
        with self.assertRaises(et.EarlyTransportError):
            again._on_proposal(1, {"v": 1, "type": "proposal",
                                   "event_id": "v-early-1",
                                   "outcome": OTHER,
                                   "signer_ids": SIGNERS})
        self.assertTrue(any("already burned" in r
                            for r in again.refusals))
        del proposer

    def test_board_write_once_conflict_and_tamper_refuse(self):
        self.board.pin("threshold", self.signed)
        fake = {"event_id": "v-early-1", "step": 20,
                "secret": "11" * 32}
        with self.assertRaises(et.EarlyTransportError) as caught:
            self.board.publish(7, "threshold", OUTCOME, fake,
                               IDENTITIES[7])
        self.assertIn("without touching any slot",
                      str(caught.exception))
        self.assertEqual(self.board.snapshot()["entries"], [])
        reveal = self.valid_reveal()
        first = self.board.publish(1, "threshold", OUTCOME, reveal,
                                   IDENTITIES[1])
        self.assertEqual(first["status"], "published")
        same = self.board.publish(2, "threshold", OUTCOME, reveal,
                                  IDENTITIES[2])
        self.assertEqual(same["status"], "already_published")
        with self.assertRaises(et.EarlyTransportError) as caught:
            self.board.publish(2, "threshold", OTHER,
                               self.valid_reveal(OTHER), IDENTITIES[2])
        self.assertIn("DIFFERENT", str(caught.exception))
        path = Path(self.dir) / "board.json"
        path.write_text(path.read_text().replace('"author":1',
                                                 '"author":2'))
        with self.assertRaises(Exception):
            self.board.reveals()    # a broken chain, whole

    def test_clock_ceiling_observation_and_burn(self):
        # M4: past maturity plus one TWAP hour, nothing is observed
        # and no new nonce burns, however complete the agreement.
        deadline = et.event_deadline("threshold",
                                     self.event.announcement)
        self.assertEqual(deadline, MATURITY + 3_600)
        self.assertEqual(et.event_deadline(
            "checkpoint", {"checkpoint": CHECKPOINT}),
            CHECKPOINT + es.CHECKPOINT_SECONDS)
        late = self.open(3, clock=lambda: deadline + 1)
        late.step()
        self.assertEqual(late.outgoing(), [])
        self.assertTrue(any("deadline" in r for r in late.refusals))
        with self.assertRaises(et.EarlyTransportError) as caught:
            late.receive(self.harness_observation(
                self.harness_sender(4), observed_at=deadline + 1))
        self.assertIn("after this event's deadline",
                      str(caught.exception))
        cell = [NOW]
        op = self.open(2, clock=lambda: cell[0])
        op.step()
        senders = {i: self.harness_sender(i) for i in (1, 3, 4, 5, 6)}
        for sender in senders.values():
            op.receive(self.harness_observation(sender))
        op.receive(self.harness_proposal(senders[1]))
        cell[0] = deadline + 1      # agreement completed too late
        op.step()
        self.assertFalse(op.burned)
        self.assertTrue(any("no new nonce burns" in r
                            for r in op.refusals))

    def test_poison_proposal_and_evidence_survive_restart(self):
        # M4 residual: a poison proposal including the proposer
        # used to stand until restart, and restart forgot the
        # inbox, the proposals and the equivocation.
        op = self.open(2)
        op.step()
        senders = {i: self.harness_sender(i) for i in (1, 3, 4, 5, 6)}
        for sender in senders.values():
            op.receive(self.harness_observation(sender))
        op.receive(self.harness_proposal(
            senders[1], OUTCOME, [1, 3, 4, 5, 6, 7]))  # 7 unseen
        op.step()
        self.assertFalse(op.burned)     # poison is never viable
        with self.assertRaises(et.EarlyTransportError):
            op.receive(self.harness_observation(senders[3], OTHER))
        op.close()
        self.opened.remove(op)
        again = self.open(2)
        status = again.status()
        self.assertEqual(len(status["proposal_candidates"]), 1)
        self.assertEqual(status["observations_seen"], [1, 2, 3, 4, 5, 6])
        self.assertTrue(any(e["type"] == "observation"
                            for e in status["equivocation_evidence"]))
        # The inbox survived too: a fresh chain from operator 3
        # equivocates against the persisted slot, by name.
        with self.assertRaises(transport.EquivocationError):
            again.receive(self.harness_observation(
                self.harness_sender(3), OTHER))
        self.assertTrue(again.status()["inbox_equivocations"])
        # And the correct proposal, after the poison and the
        # restart, still burns.
        again.receive(self.harness_proposal(senders[1]))
        again.step()
        self.assertTrue(again.burned)
        self.assertEqual(again.status()["proposal"]["signer_ids"],
                         SIGNERS)
        self.assertTrue(any(e["type"] == "proposal" for e in
                            again.status()["equivocation_evidence"]))

    def test_board_refusal_is_not_success(self):
        op = self.open(2)           # pins the announcement
        other = self.valid_reveal(OTHER)
        self.board.publish(1, "threshold", OTHER, other, IDENTITIES[1])
        self.assertEqual(op._publish_aggregated(OTHER, other),
                         "already_on_board")
        self.assertEqual(
            op._publish_aggregated(OUTCOME, self.valid_reveal()),
            "board_refused")
        self.assertTrue(any("attested twice" in r
                            for r in op.refusals))

    # -- real processes -------------------------------------------

    def write_config(self, oid, paths, ports, board_path, observation,
                     directory, timeout=90, now=NOW):
        config = {
            "state_path": paths[oid]["state_path"],
            "identity_secret_path": paths[oid]["identity_secret_path"],
            "board_path": board_path, "proposer_id": 1,
            "observation": observation,
            "bind": ["127.0.0.1", ports[oid]],
            "peers": {str(i): ["127.0.0.1", p]
                      for i, p in ports.items()},
            "status_path": os.path.join(directory,
                                        f"status-{oid}.json"),
            "timeout_seconds": timeout, "poll_seconds": 0.05,
            # The rehearsal's event sits in 2023; shift every
            # operator into its window together (M4's deadline is
            # real, and a process on the real clock now refuses).
            "clock_offset_seconds": now - time.time(),
            "aggregate_grace_seconds": 3}
        path = os.path.join(directory, f"config-{oid}.json")
        Path(path).write_text(json.dumps(config))
        return path, config

    def spawn(self, config_path):
        return subprocess.Popen(
            [sys.executable, "-m", "prototype.oracle.early_transport",
             config_path], cwd=ROOT,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def test_killed_process_refuses_a_second_reveal_after_restart(self):
        ports = dict(zip(range(1, 8), free_ports(7)))
        board_path = os.path.join(self.dir, "board.json")
        config_path, config = self.write_config(
            2, self.paths, ports, board_path, OUTCOME, self.dir)
        proc = self.spawn(config_path)
        senders = {i: self.harness_sender(i) for i in (1, 3, 4, 5, 6)}
        try:
            address = ("127.0.0.1", ports[2])
            self.wait_status(config["status_path"], lambda s: True)
            deadline = time.time() + 30
            sent = False
            while time.time() < deadline and not sent:
                try:
                    for sender in senders.values():
                        socket_carrier.send_envelope(
                            self.harness_observation(sender), address,
                            timeout=2)
                    socket_carrier.send_envelope(
                        self.harness_proposal(senders[1]), address,
                        timeout=2)
                    sent = True
                except socket_carrier.SocketCarrierError:
                    time.sleep(0.1)     # node not bound yet; the
                    # senders above are rebuilt so no sequence is
                    # consumed by a delivery that never happened
                    senders = {i: self.harness_sender(i)
                               for i in (1, 3, 4, 5, 6)}
            self.assertTrue(sent)
            status = self.wait_status(config["status_path"],
                                      lambda s: s["burned"])
            standing = status["share_envelopes"]
            self.assertTrue(standing)
            proc.send_signal(signal.SIGKILL)    # no cleanup, no flush
            proc.wait(timeout=10)
            proc.stdout.close()
            # Restart with a different local observation.
            config["observation"] = OTHER
            Path(config_path).write_text(json.dumps(config))
            proc = self.spawn(config_path)
            status = self.wait_status(
                config["status_path"],
                lambda s: any("standing observation" in r
                              for r in s["refusals"]))
            self.assertTrue(status["burned"])
            self.assertEqual(status["share_envelopes"], standing)
            ack = socket_carrier.send_envelope(
                self.harness_proposal(senders[1], OTHER), address,
                timeout=5)
            self.assertEqual(ack["status"], "refused")
            status = self.wait_status(
                config["status_path"],
                lambda s: any("already burned" in r
                              for r in s["refusals"]))
            self.assertEqual(status["share_envelopes"], standing)
            self.assertEqual(self.board.reveals(), {})
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=10)
            proc.stdout.close()

    def wait_status(self, path, predicate, timeout=30):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            try:
                last = json.loads(Path(path).read_text())
            except (OSError, ValueError):
                last = None
            if last and predicate(last):
                return last
            time.sleep(0.05)
        self.fail(f"status never satisfied the predicate: {last}")


class CheckpointProcessesTest(EarlyTransportTest):
    """The cohort checkpoint, six real processes, and the keeper
    consuming what they published."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.checkpoint = es.CohortCheckpointEvent(
            currency="USD", checkpoint=CHECKPOINT, now=CREATED - 86_400)
        cls.checkpoint_signed = cls.checkpoint.sign_announcement(SIGNERS)

    # The parent scenarios run in their own class; here only the
    # checkpoint process scenario is new.
    test_six_operators_reveal_to_the_board_seventh_absent = None
    test_any_signer_publishes_when_the_proposer_stops = None
    test_clock_discipline_silence_before_the_event = None
    test_operator_never_burns_on_an_outcome_it_did_not_see = None
    test_rogue_share_is_an_identifiable_abort_nothing_published = None
    test_forged_foreign_and_equivocating_material_refuses = None
    test_restart_keeps_the_burn_and_the_exact_envelopes = None
    test_board_write_once_conflict_and_tamper_refuse = None
    test_killed_process_refuses_a_second_reveal_after_restart = None
    test_clock_ceiling_observation_and_burn = None
    test_poison_proposal_and_evidence_survive_restart = None
    test_board_refusal_is_not_success = None

    def test_six_processes_checkpoint_and_the_keeper_settles(self):
        from prototype import early_board_keeper as ebk
        from prototype import early_keeper as ek
        directory = tempfile.mkdtemp(prefix="early-checkpoint-")
        paths = et.provision_checkpoint(
            self.checkpoint, self.checkpoint_signed, ROSTER,
            IDENTITIES, directory)
        bucket = cohort.bucket_for_price(5_400_000)   # about -40%
        ports = dict(zip(range(1, 8), free_ports(7)))
        board_path = os.path.join(directory, "board.json")
        procs = {}
        try:
            for oid in SIGNERS:         # operator 7 is down
                config_path, _ = self.write_config(
                    oid, paths, ports, board_path, {"bucket": bucket},
                    directory, timeout=180, now=CHECKPOINT + 600)
                procs[oid] = self.spawn(config_path)
            self.assertEqual(len({p.pid for p in procs.values()}), 6)
            for oid, proc in procs.items():
                out, _ = proc.communicate(timeout=240)
                self.assertEqual(proc.returncode, 0,
                                 f"operator {oid}: {out}")
                self.assertIn("reveal_on_board", out)
        finally:
            for proc in procs.values():
                if proc.poll() is None:
                    proc.kill()
        board = et.BoardFile(
            ROSTER, board_path,
            announcements=[("checkpoint", self.checkpoint_signed)])
        reveals = board.reveals()
        self.assertEqual(sorted(reveals),
                         [self.checkpoint.announcement["event_id"]])
        payload = reveals[self.checkpoint.announcement["event_id"]]
        self.assertEqual(payload["reveal"]["bucket"], bucket)
        self.assertEqual(es.verify_checkpoint_reveal(
            self.checkpoint.announcement, payload["reveal"]), [])
        statuses = [json.loads(Path(
            directory, f"status-{i}.json").read_text()) for i in SIGNERS]
        self.assertTrue(all(s["burned"] for s in statuses))
        self.assertEqual(len({s["pid"] for s in statuses}), 6)
        # The keeper consumes the board: no reveal is handed to it.
        plan = es.cohort_early_plan(self.checkpoint.announcement,
                                    9_000_000, 10_000, "2x")

        class Actions:
            def __init__(self):
                self.calls = []

            def broadcast_early_cet(self, registration, completion):
                self.calls.append(completion)
                return {"txid": "cd" * 32,
                        "outputs_sats":
                            completion["expected_outputs_sats"]}

        actions = Actions()
        keeper = ek.EarlyKeeper(actions)
        keeper.register_cohort(
            "c1", checkpoints=[(self.checkpoint_signed, plan)],
            fee_sats=200, total_sats=222_222, maturity=MATURITY,
            p0_cents=9_000_000)
        poller = ebk.BoardPoller(board, keeper, actions)
        poller.watch("c1", "checkpoint",
                     [self.checkpoint.announcement["event_id"]])
        records = poller.poll_once(now=CHECKPOINT + 60)
        self.assertEqual([r["action"] for r in records],
                         ["early_settlement"])
        self.assertEqual(len(actions.calls), 1)
        self.assertEqual(poller.poll_once(now=CHECKPOINT + 120), [])


if __name__ == "__main__":
    unittest.main()
