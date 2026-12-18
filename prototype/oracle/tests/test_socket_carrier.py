# Loopback tests for the socket carrier (socket_carrier.py):
# real TCP bytes under the same signed envelopes, framing and
# deadline fail-closed behaviour, and a real tier-operator DKG
# commitment round delivered over sockets instead of in-process.

import socket
import struct
import threading
import time
import unittest

from prototype.oracle import socket_carrier as sc
from prototype.oracle.tests.test_tier_operator import Harness


class RecordingOperator:
    def __init__(self, refuse=False):
        self.received = []
        self.refuse = refuse

    def receive(self, env):
        if self.refuse:
            raise ValueError("secret detail stays local")
        self.received.append(env)
        return {"status": "accepted", "kind": env.get("kind"),
                "sender": env.get("sender")}


def raw_send(address, data, *, read_ack=True):
    with socket.create_connection(address, timeout=2) as conn:
        conn.sendall(data)
        if not read_ack:
            return None
        return sc.read_frame(conn, timeout=2)


class FramingTest(unittest.TestCase):
    def test_frame_round_trip_and_strict_decode(self):
        env = {"sender": 1, "recipient": 0, "kind": "x",
               "payload": {"a": [1, 2]}}
        frame = sc.encode_frame(env)
        self.assertEqual(sc.decode_body(frame[4:]), env)
        for body in (b'{"a":1,"a":2}', b'{"a":NaN}',
                     b'[1,2]', b'{"a":1} trailing',
                     b'\xff\xfe'):
            with self.assertRaises(sc.SocketCarrierError):
                sc.decode_body(body)
        with self.assertRaises(sc.SocketCarrierError):
            sc.encode_frame({"big": "x" * sc.MAX_FRAME})
        with self.assertRaises(sc.SocketCarrierError):
            sc.encode_frame([1, 2])

    def test_non_loopback_bind_refused(self):
        with self.assertRaises(sc.SocketCarrierError):
            sc.SocketCarrierNode(RecordingOperator(),
                                 host="192.0.2.1")
        with self.assertRaises(sc.SocketCarrierError):
            sc.SocketCarrierNode(RecordingOperator(),
                                 host="example.invalid")


class NodeTest(unittest.TestCase):
    def setUp(self):
        self.op = RecordingOperator()
        self.node = sc.SocketCarrierNode(self.op)
        self.addCleanup(self.node.close)

    def test_send_and_ack(self):
        env = {"sender": 1, "recipient": 2, "kind": "ping"}
        ack = sc.send_envelope(env, self.node.address)
        self.assertEqual(ack["status"], "accepted")
        self.assertEqual(self.op.received, [env])

    def test_refusal_names_error_type_only(self):
        node = sc.SocketCarrierNode(RecordingOperator(refuse=True))
        self.addCleanup(node.close)
        ack = sc.send_envelope({"sender": 1, "recipient": 2},
                               node.address)
        self.assertEqual(ack, {"status": "refused",
                               "error": "ValueError"})

    def test_oversize_announcement_closes_before_body(self):
        with socket.create_connection(
                self.node.address, timeout=2) as conn:
            conn.sendall(struct.pack(">I", sc.MAX_FRAME + 1))
            self.assertEqual(conn.recv(1), b"")   # closed
        self.assertEqual(self.op.received, [])

    def test_garbage_frame_closes_and_operator_sees_nothing(self):
        body = b"not json"
        with socket.create_connection(
                self.node.address, timeout=2) as conn:
            conn.sendall(struct.pack(">I", len(body)) + body)
            self.assertEqual(conn.recv(1), b"")
        self.assertEqual(self.op.received, [])
        # The node still serves the next connection.
        ack = sc.send_envelope({"sender": 1, "recipient": 2},
                               self.node.address)
        self.assertEqual(ack["status"], "accepted")

    def test_slow_drip_hits_whole_frame_deadline(self):
        node = sc.SocketCarrierNode(self.op, frame_timeout=0.3)
        self.addCleanup(node.close)
        frame = sc.encode_frame({"sender": 1, "recipient": 2})
        with socket.create_connection(node.address,
                                      timeout=2) as conn:
            conn.sendall(frame[:6])     # header + 2 body bytes
            started = time.monotonic()
            self.assertEqual(conn.recv(1), b"")
            self.assertLess(time.monotonic() - started, 1.5)
        self.assertEqual(self.op.received, [])

    def test_many_frames_one_connection(self):
        with socket.create_connection(
                self.node.address, timeout=2) as conn:
            for seq in range(3):
                conn.sendall(sc.encode_frame(
                    {"sender": 1, "recipient": 2, "seq": seq}))
                ack = sc.read_frame(conn, timeout=2)
                self.assertEqual(ack["status"], "accepted")
        self.assertEqual([e["seq"] for e in self.op.received],
                         [0, 1, 2])


class DeliverTest(unittest.TestCase):
    def test_broadcast_directed_and_unreachable_peer(self):
        ops = {i: RecordingOperator() for i in (1, 2, 3)}
        nodes = {i: sc.SocketCarrierNode(op)
                 for i, op in ops.items()}
        for node in nodes.values():
            self.addCleanup(node.close)
        peers = {i: node.address for i, node in nodes.items()}
        # A dead peer: bound then closed, so connects refuse.
        dead = socket.socket()
        dead.bind(("127.0.0.1", 0))
        peers[4] = dead.getsockname()
        dead.close()

        results = sc.deliver(
            {"sender": 1, "recipient": 0, "kind": "b"}, peers)
        self.assertEqual(results[2]["status"], "accepted")
        self.assertEqual(results[3]["status"], "accepted")
        self.assertEqual(results[4]["status"], "unreachable")
        self.assertEqual(ops[1].received, [])   # never to sender

        results = sc.deliver(
            {"sender": 1, "recipient": 3, "kind": "d"}, peers)
        self.assertEqual(sorted(results), [3])
        self.assertEqual(len(ops[2].received), 1)

        for bad in ({"sender": 9, "recipient": 0},
                    {"sender": 1, "recipient": 1},
                    {"sender": 1, "recipient": 9}):
            with self.assertRaises(sc.SocketCarrierError):
                sc.deliver(bad, peers)

    def test_garbage_ack_raises(self):
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        self.addCleanup(listener.close)

        def serve():
            conn, _ = listener.accept()
            with conn:
                sc.read_frame(conn, timeout=2)
                conn.sendall(b"\x00\x00\x00\x02{}")

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        with self.assertRaises(sc.SocketCarrierError):
            sc.send_envelope({"sender": 1, "recipient": 2},
                             listener.getsockname(), timeout=2)
        thread.join(timeout=2)


class TierOperatorOverSocketsTest(unittest.TestCase):
    def test_dkg_commitments_and_tamper_refusal(self):
        h = Harness()
        nodes = {i: sc.SocketCarrierNode(op)
                 for i, op in h.ops.items()}
        for node in nodes.values():
            self.addCleanup(node.close)
        peers = {i: node.address for i, node in nodes.items()}

        envs = {i: op.key_broadcast_commitment()
                for i, op in h.ops.items()}
        for sender, env in envs.items():
            results = sc.deliver(env, peers)
            self.assertEqual(
                {oid: ack["status"]
                 for oid, ack in results.items()},
                {oid: "accepted" for oid in peers
                 if oid != sender})
        for op in h.ops.values():
            op.key_close_commitment_phase()   # nobody silent

        # A tampered copy of a real envelope is refused by the
        # operator's own verification, over the wire, and the
        # ack leaks no error message.
        tampered = dict(envs[1])
        payload = tampered["payload"]          # hex string
        tampered["payload"] = (
            "00" if payload[:2] != "00" else "ff") + payload[2:]
        ack = sc.send_envelope(tampered, peers[2])
        self.assertEqual(ack["status"], "refused")
        self.assertNotIn("message", ack)


class DeepNestingRefusalTest(unittest.TestCase):
    """2026-12-18 speed round: nesting deep enough to exhaust
    the JSON parser fits inside every frame/body cap here, so
    each boundary must refuse or quarantine it by its own
    contract -- never leak RecursionError (a dead socket
    thread, an unquarantined payload). chainview.py already
    refused it; this pins the whole class."""

    def test_every_json_boundary_refuses_deep_nesting(self):
        import os
        import tempfile
        from pathlib import Path

        from prototype.oracle import (dkg_transport, dlc,
                                      early_transport, oracle,
                                      operator_state, ptax_feed,
                                      tier_operator)
        deep = b"[" * 10_000 + b"]" * 10_000
        with self.assertRaises(sc.SocketCarrierError):
            sc.decode_body(b'{"x":' + deep + b"}")
        self.assertIsNone(
            dkg_transport._parse_payload(deep, {"v"}))
        self.assertIsNone(
            tier_operator._parse_payload(deep, {"v"}))
        for fn in (lambda: oracle.strict_json_loads(deep.decode()),
                   lambda: ptax_feed._strict_decimal_loads(
                       deep.decode()),
                   lambda: dlc._strict_json_loads(
                       deep.decode(), "registry")):
            with self.assertRaises(ValueError):
                fn()
        with tempfile.TemporaryDirectory() as tmp:
            board = early_transport.BoardFile.__new__(
                early_transport.BoardFile)
            board.path = str(Path(tmp) / "board.json")
            Path(board.path).write_bytes(deep)
            with self.assertRaises(
                    early_transport.EarlyTransportError):
                board._load()
            self.assertEqual(
                board._judge_entry({"payload": deep.hex()}),
                "payload is not JSON")
            state = Path(tmp) / "state.json"
            state.write_bytes(deep)
            os.chmod(state, 0o600)
            with self.assertRaises(
                    operator_state.OperatorStateError):
                operator_state.read_header(state)


if __name__ == "__main__":
    unittest.main()
