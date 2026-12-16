# Board snapshot fetch over the socket carrier: a lagging
# operator pulls a peer's bulletin-board view over real TCP
# bytes instead of the caller carrying snapshots by hand.
#
# bulletin_board.py gives the view synchronization step
# (`BulletinBoard.sync_from`: re-verify every incoming entry
# from the pinned roster, fast-forward only on an exact
# prefix, refuse a fork with signed evidence) but left the
# snapshot exchange itself to the caller, and
# socket_carrier.py proved the byte-level contract for signed
# envelopes without ever carrying a board view. This module
# joins the two, read-only:
#
# - `BoardSnapshotNode` serves ONE BulletinBoard on a loopback
#   TCP port, reusing socket_carrier's framing, whole-frame
#   deadlines, loopback-only bind and connection cap. The
#   only request it answers is exactly
#   {"v": 1, "request": "board_snapshot"} (strict field set);
#   anything else -- a write-shaped request included -- gets
#   a refusal frame, and malformed framing closes its
#   connection. There is no write path at all: no request can
#   post, alter or roll back the served board, so a hostile
#   or confused peer cannot mutate another operator's view
#   through this node.
# - The response is {"v": 1, "status": "ok", "snapshot":
#   board.snapshot()} in one capped frame. If the encoded
#   snapshot would exceed MAX_FRAME the node answers
#   {"v": 1, "status": "snapshot_too_large", ...} naming the
#   entry count and head instead of truncating: a partial
#   snapshot would fail verification anyway, and silently
#   serving a prefix would look like a shorter honest view.
#   Chunked/paginated sync is a named honest limit below,
#   not implemented.
# - `fetch_snapshot` validates the response strictly (field
#   set, version, status) and raises BoardSocketError on a
#   too-large snapshot, a refusal, garbage, a timeout or an
#   unreachable peer -- absence the caller interprets, never
#   a repaired or partial snapshot. It authenticates nothing
#   itself: the snapshot's entries carry their own roster
#   signatures, checked by sync.
# - `sync_board_from` is fetch plus `board.sync_from`, so
#   everything bulletin_board.py guarantees carries over
#   unchanged: wrong roster/context refused before anything
#   changes, fast-forward only on an exact prefix, identical
#   and peer-behind views are no-ops that never roll back,
#   and a forked peer raises ForkError with verifiable
#   evidence and the local board unchanged. The wire adds
#   reach, not trust.
#
# Honest limits: loopback only (binding a non-loopback
# address is refused in code, as in socket_carrier.py), no
# TLS/Noise -- board payloads are public by design
# (broadcast-round material only, never a private share),
# but who fetched which board when is visible on the wire,
# and a production carrier substitutes an audited secure
# channel under the same snapshot verification. One frame
# caps the snapshot at MAX_FRAME with no pagination, so a
# board whose snapshot outgrows the cap cannot sync over
# this node at all until chunked sync exists. A peer can
# withhold its snapshot, serve a stale view (sync reports
# peer_behind / already_current, never rolls back) or serve
# a forked view -- the fork surfaces as signed evidence on
# sync, withholding stays absence with the protocol's
# existing meaning at a phase deadline. This is not
# replication, consensus or availability: no peer discovery,
# no freshness guarantee, no agreement on which view is
# canonical; a real replicated board operated by parties who
# do not trust each other is a post-v1.0 deployment limit,
# never a v1.0 gate.
#
# Test only. No mainnet keys, no real funds, no real value.

import ipaddress
import json
import socket
import threading
import time

from . import bulletin_board, socket_carrier
from .socket_carrier import _send_all, encode_frame, read_frame

# Imported by value so the size gate below is this module's
# own knob (tests shrink it instead of building a >256 KiB
# board); encode_frame/read_frame keep enforcing the
# carrier's cap on the wire itself.
MAX_FRAME = socket_carrier.MAX_FRAME
DEFAULT_TIMEOUT = socket_carrier.DEFAULT_TIMEOUT
MAX_CONNECTIONS = socket_carrier.MAX_CONNECTIONS

_REQUEST = {"v": 1, "request": "board_snapshot"}
_OK_FIELDS = frozenset({"v", "status", "snapshot"})
_TOO_LARGE_FIELDS = frozenset(
    {"v", "status", "entries", "head", "max_frame"})
_REFUSED_FIELDS = frozenset({"v", "status", "error"})


class BoardSocketError(socket_carrier.SocketCarrierError):
    pass


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


class BoardSnapshotNode:
    """Serve one BulletinBoard read-only on a loopback port.

    host must be a loopback literal; port 0 picks an
    ephemeral port (read it back from .address). The board
    stays the caller's: entries posted to it after the node
    starts are served by later fetches, and no request can
    change it."""

    def __init__(self, board, *, host="127.0.0.1", port=0,
                 frame_timeout=DEFAULT_TIMEOUT,
                 max_connections=MAX_CONNECTIONS):
        if not isinstance(board, bulletin_board.BulletinBoard):
            raise BoardSocketError(
                "served board must be a bulletin_board."
                "BulletinBoard")
        try:
            ip = ipaddress.ip_address(host)
        except ValueError as exc:
            raise BoardSocketError(
                f"host {host!r} is not an IP literal") from exc
        if not ip.is_loopback:
            raise BoardSocketError(
                "board snapshot node binds loopback only; a "
                "real network deployment is post-v1.0")
        if frame_timeout <= 0 or max_connections <= 0:
            raise BoardSocketError(
                "frame_timeout/max_connections must be > 0")
        self._board = board
        self._frame_timeout = frame_timeout
        self._slots = threading.BoundedSemaphore(max_connections)
        self._lock = threading.Lock()
        self.log = []       # one entry per request outcome
        self._listener = socket.socket(
            socket.AF_INET6 if ip.version == 6 else socket.AF_INET,
            socket.SOCK_STREAM)
        self._listener.setsockopt(
            socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind((host, port))
        self._listener.listen(max_connections)
        self._listener.settimeout(0.2)
        self.address = self._listener.getsockname()[:2]
        self._stopping = threading.Event()
        self._thread = threading.Thread(
            target=self._accept_loop, daemon=True,
            name="sfd-board-socket")
        self._thread.start()

    def close(self):
        self._stopping.set()
        self._thread.join(timeout=2)
        self._listener.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _accept_loop(self):
        while not self._stopping.is_set():
            try:
                conn, _ = self._listener.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            if not self._slots.acquire(blocking=False):
                conn.close()    # excess: closed, never queued
                continue
            threading.Thread(
                target=self._serve, args=(conn,), daemon=True,
                name="sfd-board-socket-conn").start()

    def _record(self, entry):
        with self._lock:
            self.log.append(entry)

    def _serve(self, conn):
        try:
            while not self._stopping.is_set():
                try:
                    request = read_frame(
                        conn, timeout=self._frame_timeout)
                except socket_carrier.SocketCarrierError as exc:
                    self._record({"status": "malformed",
                                  "error": str(exc)})
                    return      # framing untrusted: close
                if request is None:
                    return      # clean close between frames
                response = self._answer(request)
                try:
                    _send_all(conn, encode_frame(response),
                              time.monotonic()
                              + self._frame_timeout)
                except socket_carrier.SocketCarrierError:
                    return
        finally:
            self._slots.release()
            conn.close()

    def _answer(self, request):
        if request != _REQUEST \
                or not _is_int(request.get("v")):
            # Strict field set and values: read-only means
            # every other shape, write-shaped included, is
            # refused and the board is never touched.
            self._record({"status": "refused"})
            return {"v": 1, "status": "refused",
                    "error": "bad_request"}
        snapshot = self._board.snapshot()
        entries = snapshot["entries"]
        head = (bulletin_board.entry_hash(entries[-1])
                if entries else self._board.board_id)
        response = {"v": 1, "status": "ok",
                    "snapshot": snapshot}
        body = json.dumps(
            response, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(body) > MAX_FRAME:
            # Never truncate: a partial snapshot fails
            # verification, and a served prefix would look
            # like a shorter honest view. Name the size of
            # the problem instead; chunked sync is the
            # named limit that would lift this.
            self._record({"status": "snapshot_too_large",
                          "entries": len(entries)})
            return {"v": 1, "status": "snapshot_too_large",
                    "entries": len(entries), "head": head,
                    "max_frame": MAX_FRAME}
        self._record({"status": "ok", "entries": len(entries)})
        return response


def fetch_snapshot(address, *, timeout=DEFAULT_TIMEOUT):
    """Fetch one peer's board snapshot dict over loopback TCP.

    Strict response validation; raises BoardSocketError on a
    too-large snapshot, a refusal, garbage, a timeout or an
    unreachable peer. The returned snapshot is unverified
    data until board.sync_from (or verify_snapshot) checks
    every entry against the pinned roster."""
    if timeout <= 0:
        raise BoardSocketError("timeout must be > 0")
    deadline = time.monotonic() + timeout
    try:
        conn = socket.create_connection(address, timeout=timeout)
    except OSError as exc:
        raise BoardSocketError(
            f"cannot connect to {address}: {exc}") from exc
    with conn:
        try:
            _send_all(conn, encode_frame(dict(_REQUEST)), deadline)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise BoardSocketError("response deadline exceeded")
            response = read_frame(conn, timeout=remaining)
        except BoardSocketError:
            raise
        except socket_carrier.SocketCarrierError as exc:
            raise BoardSocketError(str(exc)) from exc
    if response is None:
        raise BoardSocketError("peer closed without a response")
    if not _is_int(response.get("v")) or response["v"] != 1:
        raise BoardSocketError(
            "board snapshot response version refused")
    status = response.get("status")
    if status == "ok":
        if set(response) != _OK_FIELDS \
                or not isinstance(response["snapshot"], dict):
            raise BoardSocketError(
                "board snapshot response field set mismatch")
        return response["snapshot"]
    if status == "snapshot_too_large":
        if set(response) != _TOO_LARGE_FIELDS \
                or not _is_int(response["entries"]) \
                or response["entries"] < 0 \
                or not isinstance(response["head"], str) \
                or not _is_int(response["max_frame"]) \
                or response["max_frame"] <= 0:
            raise BoardSocketError(
                "snapshot_too_large response field set mismatch")
        raise BoardSocketError(
            f"peer board snapshot of {response['entries']} "
            f"entries (head {response['head']}) exceeds the "
            f"{response['max_frame']}-byte frame cap; chunked "
            "sync is not implemented")
    if status == "refused":
        if set(response) != _REFUSED_FIELDS \
                or not isinstance(response["error"], str):
            raise BoardSocketError(
                "refusal response field set mismatch")
        raise BoardSocketError(
            f"peer refused the snapshot request: "
            f"{response['error']}")
    raise BoardSocketError(
        f"peer sent unknown snapshot status {status!r}")


def sync_board_from(board, address, *, timeout=DEFAULT_TIMEOUT):
    """Fetch a peer snapshot and fast-forward `board` from it.

    Returns board.sync_from's report dict. A forked peer
    raises bulletin_board.ForkError with verifiable evidence
    and the local board unchanged; a wrong-roster/context
    snapshot is refused by sync_from unchanged; an
    unreachable, garbage-speaking or too-large peer raises
    BoardSocketError before anything changes."""
    if not isinstance(board, bulletin_board.BulletinBoard):
        raise BoardSocketError(
            "board must be a bulletin_board.BulletinBoard")
    return board.sync_from(
        fetch_snapshot(address, timeout=timeout))
