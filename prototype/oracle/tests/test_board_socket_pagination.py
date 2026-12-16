# Loopback tests for paginated board snapshot fetch
# (board_socket.py): a board whose snapshot outgrows one
# frame syncs page by page pinned to the announced head and
# entry count, mixed/forked/withheld pages fail the whole
# fetch with the local board unchanged, and a single entry
# larger than a frame is refused by name. Page/frame caps
# are shrunk by patching board_socket.MAX_FRAME instead of
# building a >256 KiB board; the wire cap itself is untouched.

import copy
import json
import socket
import threading
import unittest
from unittest import mock

from prototype.oracle import board_socket, bulletin_board, \
    socket_carrier, transport
from prototype.oracle.tests.test_bulletin_board import make_roster


def frame_len(obj):
    return len(json.dumps(
        obj, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False).encode("utf-8"))


class BoardSocketPaginationTest(unittest.TestCase):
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

    def fill_peer(self, sizes):
        for index, size in enumerate(sizes, 1):
            self.post(self.peer, 1, f"slot:{index}",
                      b"x" * size)
        return self.serve(self.peer)

    def page(self, board, start, entries, total=None, head=None):
        return {"v": 1, "status": "board_snapshot_page",
                "roster": self.roster.roster_id,
                "context": self.context,
                "head": board.head if head is None else head,
                "entries": len(board) if total is None else total,
                "start": start, "page": entries}

    def announce(self, board, total=None):
        return {"v": 1, "status": "snapshot_too_large",
                "entries": len(board) if total is None else total,
                "head": board.head,
                "max_frame": socket_carrier.MAX_FRAME}

    def scripted_server(self, responses):
        """Serve canned responses, one per request frame, on
        one connection; record the requests received."""
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(5)
        self.addCleanup(listener.close)
        requests = []

        def serve():
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            with conn:
                for response in responses:
                    try:
                        request = socket_carrier.read_frame(
                            conn, timeout=5)
                    except socket_carrier.SocketCarrierError:
                        return
                    if request is None:
                        return
                    requests.append(request)
                    if response is None:    # close mid-fetch
                        return
                    conn.sendall(
                        socket_carrier.encode_frame(response))

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        return listener.getsockname()[:2], requests

    def test_oversized_board_syncs_page_by_page(self):
        # Five ~819-byte entries: the snapshot response is
        # ~4.3 KiB, a 1200-byte cap fits exactly one entry
        # per page, so the fetch must page five times.
        node = self.fill_peer([200] * 5)
        with mock.patch.object(board_socket, "MAX_FRAME", 1200):
            fetched = board_socket.fetch_snapshot(node.address)
            self.assertEqual(self.peer.snapshot(), fetched)
            verified = bulletin_board.verify_snapshot(
                self.roster, self.context, fetched)
            self.assertEqual(self.peer.head, verified.head)
            report = board_socket.sync_board_from(
                self.local, node.address)
        self.assertEqual("fast_forwarded", report["status"])
        self.assertEqual(5, report["added"])
        self.assertEqual(self.peer.head, self.local.head)
        self.assertEqual(self.peer.entries(),
                         self.local.entries())
        pages = [entry for entry in node.log
                 if entry["status"] == "board_snapshot_page"]
        self.assertEqual([0, 1, 2, 3, 4, 0, 1, 2, 3, 4],
                         [entry["start"] for entry in pages])
        self.assertTrue(all(entry["entries"] == 1
                            for entry in pages))

    def test_pages_pack_by_actual_entry_sizes(self):
        # Varied payload sizes under a 1600-byte cap: small
        # entries share a page, a large one rides alone, and
        # every raw page frame stays within the cap.
        node = self.fill_peer([13, 200, 10, 300, 10])
        entries = self.peer.entries()
        with mock.patch.object(board_socket, "MAX_FRAME", 1600):
            with socket.create_connection(
                    node.address, timeout=2) as conn:
                conn.sendall(socket_carrier.encode_frame(
                    {"v": 1, "request": "board_snapshot"}))
                announced = socket_carrier.read_frame(
                    conn, timeout=2)
                self.assertEqual("snapshot_too_large",
                                 announced["status"])
                self.assertEqual(5, announced["entries"])
                self.assertEqual(self.peer.head,
                                 announced["head"])
                gathered, starts = [], []
                while len(gathered) < announced["entries"]:
                    conn.sendall(socket_carrier.encode_frame({
                        "v": 1,
                        "request": "board_snapshot_page",
                        "head": announced["head"],
                        "entries": announced["entries"],
                        "start": len(gathered)}))
                    response = socket_carrier.read_frame(
                        conn, timeout=2)
                    self.assertLessEqual(frame_len(response),
                                         1600)
                    self.assertEqual(
                        "board_snapshot_page",
                        response["status"])
                    starts.append(response["start"])
                    gathered.extend(response["page"])
            self.assertEqual(entries, gathered)
            # Entries 1+2 share a page; 3, 4 and 5 ride alone
            # because the next entry would not fit beside
            # them at its actual serialized size.
            self.assertEqual([0, 2, 3, 4], starts)
            report = board_socket.sync_board_from(
                self.local, node.address)
        self.assertEqual("fast_forwarded", report["status"])
        self.assertEqual(self.peer.head, self.local.head)

    def test_small_board_still_uses_one_frame_path(self):
        node = self.fill_peer([13, 13])
        fetched = board_socket.fetch_snapshot(node.address)
        self.assertEqual(self.peer.snapshot(), fetched)
        report = board_socket.sync_board_from(
            self.local, node.address)
        self.assertEqual("fast_forwarded", report["status"])
        self.assertEqual(
            [{"status": "ok", "entries": 2}] * 2, node.log)

    def test_append_during_fetch_serves_announced_prefix(self):
        node = self.fill_peer([200, 200, 200])
        announced_snapshot = self.peer.snapshot()
        announced_head = self.peer.head
        with mock.patch.object(board_socket, "MAX_FRAME", 1200):
            with socket.create_connection(
                    node.address, timeout=2) as conn:
                conn.sendall(socket_carrier.encode_frame(
                    {"v": 1, "request": "board_snapshot"}))
                announced = socket_carrier.read_frame(
                    conn, timeout=2)
                self.assertEqual(3, announced["entries"])
                # Honest append after the announcement: the
                # pinned fetch still returns exactly the
                # announced three entries, never a mix of the
                # old and new states.
                self.post(self.peer, 2, "slot:4", b"y" * 200)
                gathered = []
                while len(gathered) < announced["entries"]:
                    conn.sendall(socket_carrier.encode_frame({
                        "v": 1,
                        "request": "board_snapshot_page",
                        "head": announced["head"],
                        "entries": announced["entries"],
                        "start": len(gathered)}))
                    response = socket_carrier.read_frame(
                        conn, timeout=2)
                    self.assertEqual(announced_head,
                                     response["head"])
                    gathered.extend(response["page"])
                self.assertEqual(
                    announced_snapshot["entries"], gathered)
                # The same head with a different total, or a
                # total past the board, names no prefix of
                # this board: refused, not served as a mix.
                for total, head in ((4, announced_head),
                                    (3, self.peer.head),
                                    (99, announced_head)):
                    conn.sendall(socket_carrier.encode_frame({
                        "v": 1,
                        "request": "board_snapshot_page",
                        "head": head, "entries": total,
                        "start": 0}))
                    self.assertEqual(
                        {"v": 1, "status": "refused",
                         "error": "board_changed"},
                        socket_carrier.read_frame(
                            conn, timeout=2))
            # A fresh fetch sees the newer head whole.
            report = board_socket.sync_board_from(
                self.local, node.address)
        self.assertEqual(4, report["peer_entries"])
        self.assertEqual(self.peer.head, self.local.head)

    def test_bad_page_requests_refused_board_unchanged(self):
        node = self.fill_peer([200, 200])
        before = self.peer.snapshot()
        head = self.peer.head
        bad = [
            # Write-shaped and malformed page requests.
            {"v": 1, "request": "board_snapshot_page",
             "head": head, "entries": 2, "start": 0,
             "slot": "x", "payload": "00"},
            {"v": True, "request": "board_snapshot_page",
             "head": head, "entries": 2, "start": 0},
            {"v": 1.0, "request": "board_snapshot_page",
             "head": head, "entries": 2, "start": 0},
            {"v": 1, "request": "board_snapshot_page",
             "head": head, "entries": True, "start": 0},
            {"v": 1, "request": "board_snapshot_page",
             "head": head, "entries": 2, "start": 0.0},
            {"v": 1, "request": "board_snapshot_page",
             "head": head, "entries": 2, "start": -1},
            {"v": 1, "request": "board_snapshot_page",
             "head": "not-a-hash", "entries": 2, "start": 0},
            {"v": 1, "request": "board_snapshot_page",
             "head": head.upper(), "entries": 2, "start": 0},
            {"v": 1, "request": "board_snapshot_page",
             "head": head, "entries": 2},
        ]
        for request in bad:
            with self.subTest(request=request):
                with socket.create_connection(
                        node.address, timeout=2) as conn:
                    conn.sendall(
                        socket_carrier.encode_frame(request))
                    self.assertEqual(
                        {"v": 1, "status": "refused",
                         "error": "bad_request"},
                        socket_carrier.read_frame(
                            conn, timeout=2))
        # Well-formed but out of range: start at/past the
        # announced total of a non-empty board.
        for start in (2, 3):
            with socket.create_connection(
                    node.address, timeout=2) as conn:
                conn.sendall(socket_carrier.encode_frame({
                    "v": 1, "request": "board_snapshot_page",
                    "head": head, "entries": 2, "start": start}))
                self.assertEqual(
                    {"v": 1, "status": "refused",
                     "error": "page_out_of_range"},
                    socket_carrier.read_frame(conn, timeout=2))
        self.assertEqual(before, self.peer.snapshot())

    def test_single_oversized_entry_fails_by_name(self):
        node = self.fill_peer([200, 200])
        before = self.local.snapshot()
        # A 64-byte cap fits no whole entry in a page.
        with mock.patch.object(board_socket, "MAX_FRAME", 64):
            with socket.create_connection(
                    node.address, timeout=2) as conn:
                conn.sendall(socket_carrier.encode_frame({
                    "v": 1, "request": "board_snapshot_page",
                    "head": self.peer.head, "entries": 2,
                    "start": 0}))
                self.assertEqual(
                    {"v": 1, "status": "refused",
                     "error": "entry_too_large"},
                    socket_carrier.read_frame(conn, timeout=2))
            with self.assertRaises(
                    board_socket.BoardSocketError) as caught:
                board_socket.fetch_snapshot(node.address)
            self.assertIn("entry_too_large",
                          str(caught.exception))
            with self.assertRaises(
                    board_socket.BoardSocketError):
                board_socket.sync_board_from(
                    self.local, node.address)
        self.assertEqual(before, self.local.snapshot())
        # Cap restored: the same node syncs normally.
        report = board_socket.sync_board_from(
            self.local, node.address)
        self.assertEqual("fast_forwarded", report["status"])

    def test_mixed_or_malformed_pages_fail_whole_fetch(self):
        self.fill_peer([13, 13, 13])
        entries = self.peer.entries()
        fork = bulletin_board.BulletinBoard(
            self.roster, self.context)
        self.post(fork, 1, "slot:1", b"forked-first-entry")
        self.post(fork, 1, "slot:2", b"forked-second-entry")
        fork_entries = fork.entries()
        announce = self.announce(self.peer)
        first = self.page(self.peer, 0, entries[:1])
        cases = {
            # Page 2 comes from a fork: its prev does not
            # chain to page 1, however the head is labelled.
            "fork page": [announce, first,
                          self.page(self.peer, 1,
                                    fork_entries[1:2])],
            # Duplicate/overlapping range: start repeats.
            "duplicate page": [announce, first,
                               self.page(self.peer, 0,
                                         entries[:1])],
            # Missing range: start jumps ahead.
            "skipped page": [announce, first,
                             self.page(self.peer, 2,
                                       entries[2:])],
            # Head or total changes mid-fetch.
            "head changes": [announce, first,
                             self.page(self.peer, 1, entries[1:2],
                                       head=fork.head)],
            "total changes": [announce, first,
                              self.page(self.peer, 1, entries[1:2],
                                        total=4)],
            # Roster/context changes mid-fetch.
            "context changes": [announce, first, {
                **self.page(self.peer, 1, entries[1:2]),
                "context": "another-session"}],
            # Empty page: no progress, never retried forever.
            "empty page": [announce,
                           self.page(self.peer, 0, [])],
            # Page overruns the announced total.
            "overrun": [announce,
                        self.page(self.peer, 0,
                                  entries + entries[:1])],
            # Malformed page shapes.
            "extra field": [announce, {**first, "extra": 1}],
            "bool version": [announce, {**first, "v": True}],
            "page not a list": [announce,
                                {**first, "page": {"seq": 1}}],
            "entry seq wrong": [announce, self.page(
                self.peer, 0,
                [{**entries[0], "seq": 7}])],
            "entry not an object": [announce,
                                    self.page(self.peer, 0, [7])],
            # Withheld page: refusal, then a closed socket.
            "refused page": [announce, first,
                             {"v": 1, "status": "refused",
                              "error": "board_changed"}],
            "closed mid-fetch": [announce, first, None],
            # Pages chain but end away from the announced
            # head: entry 3 is swapped for a chained forgery
            # label -- prev links, head does not.
            "wrong final head": [announce, self.page(
                self.peer, 0,
                entries[:2] + [{**entries[2],
                                "payload": "00"}])],
        }
        for name, responses in cases.items():
            with self.subTest(case=name):
                before = self.local.snapshot()
                address, _ = self.scripted_server(
                    copy.deepcopy(responses))
                with self.assertRaises(
                        board_socket.BoardSocketError):
                    board_socket.sync_board_from(
                        self.local, address, timeout=2)
                self.assertEqual(before, self.local.snapshot())

    def test_absurd_announced_total_refused_before_paging(self):
        self.fill_peer([13])
        address, requests = self.scripted_server(
            [self.announce(self.peer, total=10 ** 9)])
        with self.assertRaises(board_socket.BoardSocketError):
            board_socket.fetch_snapshot(address, timeout=2)
        # Only the announcement was read; no page was asked.
        self.assertEqual(1, len(requests))

    def test_empty_board_announcement_pages_to_empty(self):
        # An honest node never needs this (the empty snapshot
        # fits one frame), but a peer announcing an empty
        # board still reassembles to the empty snapshot.
        address, _ = self.scripted_server([
            self.announce(self.peer, total=0),
            self.page(self.peer, 0, [], total=0,
                      head=self.peer.board_id),
        ])
        fetched = board_socket.fetch_snapshot(address, timeout=2)
        self.assertEqual(self.peer.snapshot(), fetched)
        report = board_socket.sync_board_from(
            self.local, self.scripted_server([
                self.announce(self.peer, total=0),
                self.page(self.peer, 0, [], total=0,
                          head=self.peer.board_id),
            ])[0], timeout=2)
        self.assertEqual("already_current", report["status"])


if __name__ == "__main__":
    unittest.main()
