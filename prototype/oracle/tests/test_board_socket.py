# Loopback tests for board snapshot fetch (board_socket.py):
# a lagging board view fast-forwards from a peer over real TCP
# bytes, forks and wrong-context views are refused with the
# local board unchanged, and no request shape can write.

import socket
import struct
import threading
import unittest
from unittest import mock

from prototype.oracle import board_socket, bulletin_board, \
    socket_carrier, transport
from prototype.oracle.tests.test_bulletin_board import make_roster


class BoardSocketTest(unittest.TestCase):
    def setUp(self):
        self.roster, self.secrets = make_roster()
        self.context = transport.session_id(
            self.roster, "dkg", b"board-test-tier")
        self.local = bulletin_board.BulletinBoard(
            self.roster, self.context)
        self.peer = bulletin_board.BulletinBoard(
            self.roster, self.context)

    def post(self, board, author, slot, payload):
        return board.post(author, slot, payload,
                          self.secrets[author])

    def serve(self, board):
        node = board_socket.BoardSnapshotNode(board)
        self.addCleanup(node.close)
        return node

    def peer_ahead(self):
        # Shared prefix of one, peer two entries ahead.
        self.post(self.local, 1, "dkg_commitment:1",
                  b"commitment-a")
        self.peer = bulletin_board.verify_snapshot(
            self.roster, self.context, self.local.snapshot())
        self.post(self.peer, 2, "dkg_commitment:2",
                  b"commitment-b")
        self.post(self.peer, 3, "dkg_commitment:3",
                  b"commitment-c")
        return self.serve(self.peer)

    def test_fast_forward_over_real_socket(self):
        node = self.peer_ahead()
        fetched = board_socket.fetch_snapshot(node.address)
        self.assertEqual(self.peer.snapshot(), fetched)
        report = board_socket.sync_board_from(
            self.local, node.address)
        self.assertEqual("fast_forwarded", report["status"])
        self.assertEqual(2, report["added"])
        self.assertEqual(1, report["entries_before"])
        self.assertEqual(3, report["entries_after"])
        self.assertEqual(3, report["peer_entries"])
        self.assertEqual(self.peer.head, report["head"])
        self.assertEqual(self.peer.head, self.local.head)
        self.assertEqual(self.peer.entries(),
                         self.local.entries())
        self.assertIn({"status": "ok", "entries": 3}, node.log)

    def test_already_current_second_sync_idempotent(self):
        node = self.peer_ahead()
        board_socket.sync_board_from(self.local, node.address)
        before = self.local.snapshot()
        report = board_socket.sync_board_from(
            self.local, node.address)
        self.assertEqual("already_current", report["status"])
        self.assertEqual(0, report["added"])
        self.assertEqual(before, self.local.snapshot())

    def test_peer_behind_never_rolls_back(self):
        self.post(self.local, 1, "dkg_commitment:1",
                  b"commitment-a")
        behind = bulletin_board.verify_snapshot(
            self.roster, self.context, self.local.snapshot())
        self.post(self.local, 2, "dkg_commitment:2",
                  b"commitment-b")
        before = self.local.snapshot()
        node = self.serve(behind)
        report = board_socket.sync_board_from(
            self.local, node.address)
        self.assertEqual("peer_behind", report["status"])
        self.assertEqual(0, report["added"])
        self.assertEqual(1, report["peer_entries"])
        self.assertEqual(before, self.local.snapshot())

    def test_forked_peer_refused_with_evidence_then_honest(self):
        self.post(self.local, 1, "dkg_commitment:1",
                  b"commitment-a")
        fork = bulletin_board.verify_snapshot(
            self.roster, self.context, self.local.snapshot())
        self.post(self.local, 2, "dkg_commitment:2",
                  b"commitment-b")
        self.post(fork, 2, "dkg_commitment:2",
                  b"commitment-B-fork")
        before = self.local.snapshot()
        node = self.serve(fork)
        with self.assertRaises(
                bulletin_board.ForkError) as caught:
            board_socket.sync_board_from(self.local, node.address)
        self.assertEqual(before, self.local.snapshot())
        evidence = caught.exception.evidence
        self.assertEqual(2, evidence["divergent_seq"])
        self.assertTrue(bulletin_board.verify_fork(
            self.roster, self.context, evidence))
        # The refused fork did not poison sync: an honest
        # extension of the local view still fast-forwards.
        honest = bulletin_board.verify_snapshot(
            self.roster, self.context, before)
        self.post(honest, 3, "dkg_commitment:3",
                  b"commitment-c")
        report = board_socket.sync_board_from(
            self.local, self.serve(honest).address)
        self.assertEqual("fast_forwarded", report["status"])
        self.assertEqual(1, report["added"])

    def test_wrong_context_board_refused_local_unchanged(self):
        self.post(self.local, 1, "dkg_commitment:1",
                  b"commitment-a")
        before = self.local.snapshot()
        foreign = bulletin_board.BulletinBoard(
            self.roster, "another-session")
        self.post(foreign, 1, "dkg_commitment:1",
                  b"commitment-a")
        self.post(foreign, 2, "dkg_commitment:2",
                  b"commitment-b")
        node = self.serve(foreign)
        with self.assertRaises(
                bulletin_board.BulletinBoardError):
            board_socket.sync_board_from(self.local, node.address)
        self.assertEqual(before, self.local.snapshot())

    def test_wrong_requests_refused_board_unchanged(self):
        node = self.peer_ahead()
        before = self.peer.snapshot()
        bad_requests = [
            {"v": 1, "request": "post", "slot": "x",
             "payload": "00"},
            {"v": 1, "request": "board_snapshot", "extra": 1},
            {"v": 1},
            {"request": "board_snapshot"},
            {"v": 2, "request": "board_snapshot"},
            {"v": True, "request": "board_snapshot"},
            {"v": 1, "request": "BOARD_SNAPSHOT"},
            {},
        ]
        for bad in bad_requests:
            with self.subTest(request=bad):
                with socket.create_connection(
                        node.address, timeout=2) as conn:
                    conn.sendall(socket_carrier.encode_frame(bad))
                    response = socket_carrier.read_frame(
                        conn, timeout=2)
                self.assertEqual(
                    {"v": 1, "status": "refused",
                     "error": "bad_request"}, response)
        # Garbage framing closes its connection, no answer.
        for garbage in (b"\x00\x00\x00\x05hello",
                        struct.pack(">I", socket_carrier.MAX_FRAME
                                    + 1)):
            with socket.create_connection(
                    node.address, timeout=2) as conn:
                conn.sendall(garbage)
                self.assertEqual(b"", conn.recv(1))
        self.assertEqual(before, self.peer.snapshot())
        # The node still serves an honest request afterwards.
        self.assertEqual(
            before, board_socket.fetch_snapshot(node.address))

    def test_snapshot_too_large_named_not_truncated(self):
        node = self.peer_ahead()
        before = self.local.snapshot()
        # Shrink this module's cap instead of building a
        # >256 KiB board; the wire cap itself is untouched.
        with mock.patch.object(board_socket, "MAX_FRAME", 64):
            with socket.create_connection(
                    node.address, timeout=2) as conn:
                conn.sendall(socket_carrier.encode_frame(
                    {"v": 1, "request": "board_snapshot"}))
                response = socket_carrier.read_frame(
                    conn, timeout=2)
            self.assertEqual(
                {"v": 1, "status": "snapshot_too_large",
                 "entries": 3, "head": self.peer.head,
                 "max_frame": 64}, response)
            with self.assertRaises(
                    board_socket.BoardSocketError):
                board_socket.fetch_snapshot(node.address)
            with self.assertRaises(
                    board_socket.BoardSocketError):
                board_socket.sync_board_from(
                    self.local, node.address)
        self.assertEqual(before, self.local.snapshot())
        # Cap restored: the same node syncs normally.
        report = board_socket.sync_board_from(
            self.local, node.address)
        self.assertEqual("fast_forwarded", report["status"])

    def test_unreachable_peer_raises_local_unchanged(self):
        self.post(self.local, 1, "dkg_commitment:1",
                  b"commitment-a")
        before = self.local.snapshot()
        node = board_socket.BoardSnapshotNode(self.peer)
        address = node.address
        node.close()    # nothing listens there now
        with self.assertRaises(board_socket.BoardSocketError):
            board_socket.fetch_snapshot(address, timeout=2)
        with self.assertRaises(board_socket.BoardSocketError):
            board_socket.sync_board_from(
                self.local, address, timeout=2)
        self.assertEqual(before, self.local.snapshot())

    def test_garbage_response_refused(self):
        bad_responses = [
            {"v": 1, "status": "ok"},                      # no snapshot
            {"v": 1, "status": "ok", "snapshot": {},
             "extra": 1},
            {"v": 1, "status": "ok", "snapshot": [1, 2]},
            {"v": 2, "status": "ok", "snapshot": {}},
            {"v": True, "status": "ok", "snapshot": {}},
            {"v": 1, "status": "surprise"},
            {"v": 1, "status": "snapshot_too_large",
             "entries": "3", "head": "x", "max_frame": 64},
            {"v": 1, "status": "refused", "error": 7},
        ]
        for bad in bad_responses:
            with self.subTest(response=bad):
                address = self.fake_server(bad)
                with self.assertRaises(
                        board_socket.BoardSocketError):
                    board_socket.fetch_snapshot(
                        address, timeout=2)

    def fake_server(self, response):
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        self.addCleanup(listener.close)

        def serve_once():
            conn, _ = listener.accept()
            with conn:
                socket_carrier.read_frame(conn, timeout=2)
                conn.sendall(
                    socket_carrier.encode_frame(response))

        threading.Thread(target=serve_once, daemon=True).start()
        return listener.getsockname()[:2]

    def test_non_loopback_bind_refused(self):
        for host in ("192.0.2.1", "0.0.0.0",
                     "example.invalid"):
            with self.subTest(host=host):
                with self.assertRaises(
                        board_socket.BoardSocketError):
                    board_socket.BoardSnapshotNode(
                        self.peer, host=host)
        with self.assertRaises(board_socket.BoardSocketError):
            board_socket.BoardSnapshotNode(object())

    def test_context_manager_and_live_board(self):
        # Entries posted after the node starts are served by
        # later fetches; the node holds no stale copy.
        with board_socket.BoardSnapshotNode(self.peer) as node:
            self.assertEqual(
                0, len(board_socket.fetch_snapshot(
                    node.address)["entries"]))
            self.post(self.peer, 1, "dkg_commitment:1",
                      b"commitment-a")
            report = board_socket.sync_board_from(
                self.local, node.address)
            self.assertEqual("fast_forwarded", report["status"])
            self.assertEqual(self.peer.head, self.local.head)


if __name__ == "__main__":
    unittest.main()
