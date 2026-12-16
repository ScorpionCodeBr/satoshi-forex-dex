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
#   only requests it answers are exactly
#   {"v": 1, "request": "board_snapshot"} and the paginated
#   page request below (strict field sets); anything else --
#   a write-shaped request included -- gets a refusal frame,
#   and malformed framing closes its connection. There is no
#   write path at all: no request can post, alter or roll
#   back the served board, so a hostile or confused peer
#   cannot mutate another operator's view through this node.
# - A snapshot that fits one capped frame is answered as
#   before: {"v": 1, "status": "ok", "snapshot":
#   board.snapshot()}. If the encoded snapshot would exceed
#   MAX_FRAME the node answers {"v": 1, "status":
#   "snapshot_too_large", ...} naming the entry count and
#   head instead of truncating: a partial snapshot would
#   fail verification anyway, and silently serving a prefix
#   would look like a shorter honest view. That announcement
#   is also the binding for pagination: the client then asks
#   for pages with {"v": 1, "request":
#   "board_snapshot_page", "head": <announced head>,
#   "entries": <announced total>, "start": <0-based index>},
#   and each answer {"v": 1, "status":
#   "board_snapshot_page", "roster": ..., "context": ...,
#   "head": ..., "entries": <total>, "start": ..., "page":
#   [entry, ...]} carries as many whole entries as fit one
#   frame, packed by their actual serialized sizes, never
#   splitting or truncating an entry. A single entry that
#   cannot fit one frame is refused by name
#   (`entry_too_large`), not looped on or cut down; under
#   the production caps that cannot happen (a payload capped
#   at transport.MAX_PAYLOAD hex-encodes well inside
#   MAX_FRAME), so the refusal guards a shrunken cap or a
#   future cap change, it is not a policy.
# - Pages are pinned to the announced head and total. The
#   node serves a page only when the first `entries`
#   entries of its board still end at exactly the announced
#   head, and it never serves past that prefix: entries
#   appended honestly while a fetch is in flight do not
#   change the result -- the fetch returns the announced
#   snapshot, and the next fetch sees the newer head -- while
#   a head/total that no longer names a prefix of the served
#   board (the board was replaced, or the request was never
#   announced) is refused `board_changed` and the client
#   fails the whole fetch and may retry from a fresh
#   announcement. A fetch therefore returns one board state,
#   never a mix of the state before and after an append.
# - `fetch_snapshot` validates every response strictly
#   (field set, version, status) and, for pages, binds them
#   together before returning anything: head and total must
#   match the announcement on every page, roster and context
#   must not change mid-fetch, each page must start exactly
#   where the previous ended (no duplicate, overlapping,
#   missing or out-of-range ranges, no empty page that makes
#   no progress), entries must carry contiguous sequence
#   numbers, the page's roster/context and a `prev` chain
#   linking each entry to its predecessor, and the final
#   entry must hash to the announced head. Any inconsistency
#   -- pages mixed from a fork, a withheld or refused page,
#   a peer closing mid-fetch, garbage, a timeout -- raises
#   BoardSocketError and no partial snapshot is returned.
#   The reassembled snapshot is then exactly the dict the
#   one-frame path returns, so `sync_from` re-verifies it
#   whole from the pinned roster before applying anything:
#   pagination adds reach, not trust, and no page is ever
#   applied on its own. Reassembly is bounded
#   (MAX_SNAPSHOT_BYTES of serialized entries, checked
#   against the announced total before the first page and
#   accumulated as pages arrive) and the caller's timeout
#   bounds the whole fetch, pages included, so a peer
#   announcing an absurd total or drip-feeding pages cannot
#   make a client buffer or wait unboundedly.
# - `sync_board_from` is fetch plus `board.sync_from`, so
#   everything bulletin_board.py guarantees carries over
#   unchanged: wrong roster/context refused before anything
#   changes, fast-forward only on an exact prefix, identical
#   and peer-behind views are no-ops that never roll back,
#   and a forked peer raises ForkError with verifiable
#   evidence and the local board unchanged, however many
#   pages its snapshot took. The wire adds reach, not trust.
#
# Honest limits: loopback only (binding a non-loopback
# address is refused in code, as in socket_carrier.py), no
# TLS/Noise -- board payloads are public by design
# (broadcast-round material only, never a private share),
# but who fetched which board when, and how large it is, is
# visible on the wire, and a production carrier substitutes
# an audited secure channel under the same snapshot
# verification. A peer can withhold its snapshot or any
# page of it (the fetch fails whole; absence keeps its
# existing meaning at a phase deadline), serve a stale
# pinned prefix or serve a forked view -- the fork surfaces
# as signed evidence on sync, withholding stays absence. A
# peer too old to answer page requests refuses them, and an
# oversized snapshot from it still cannot sync. This is not
# replication, consensus or availability: no peer discovery,
# no freshness guarantee, no agreement on which view is
# canonical; a real replicated board operated by parties who
# do not trust each other is a post-v1.0 deployment limit,
# never a v1.0 gate.
#
# Test only. No mainnet keys, no real funds, no real value.

import ipaddress
import json
import re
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
# Local reassembly bound: the most serialized entry bytes one
# fetch will buffer, however the peer pages them. A resource
# cap on this client, not a board-size policy -- a board past
# it fails the fetch whole instead of buffering unboundedly.
MAX_SNAPSHOT_BYTES = 64 * socket_carrier.MAX_FRAME

_REQUEST = {"v": 1, "request": "board_snapshot"}
_OK_FIELDS = frozenset({"v", "status", "snapshot"})
_TOO_LARGE_FIELDS = frozenset(
    {"v", "status", "entries", "head", "max_frame"})
_REFUSED_FIELDS = frozenset({"v", "status", "error"})
_PAGE_REQUEST_FIELDS = frozenset(
    {"v", "request", "head", "entries", "start"})
_PAGE_FIELDS = frozenset(
    {"v", "status", "roster", "context", "head", "entries",
     "start", "page"})
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")


class BoardSocketError(socket_carrier.SocketCarrierError):
    pass


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_hex64(value):
    return isinstance(value, str) and _HEX64.match(value)


def _body(obj):
    # The exact bytes encode_frame puts on the wire, so size
    # gates measure what would actually be sent.
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False).encode("utf-8")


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

    def _refuse(self, error):
        self._record({"status": "refused", "error": error})
        return {"v": 1, "status": "refused", "error": error}

    def _answer(self, request):
        if request == _REQUEST and _is_int(request.get("v")):
            return self._answer_snapshot()
        if request.get("request") == "board_snapshot_page":
            return self._answer_page(request)
        # Strict field set and values: read-only means every
        # other shape, write-shaped included, is refused and
        # the board is never touched.
        return self._refuse("bad_request")

    def _answer_snapshot(self):
        snapshot = self._board.snapshot()
        entries = snapshot["entries"]
        head = (bulletin_board.entry_hash(entries[-1])
                if entries else self._board.board_id)
        response = {"v": 1, "status": "ok",
                    "snapshot": snapshot}
        if len(_body(response)) > MAX_FRAME:
            # Never truncate: a partial snapshot fails
            # verification, and a served prefix would look
            # like a shorter honest view. Announce the entry
            # count and head instead; that pair is the
            # binding the paginated fetch then pins to.
            self._record({"status": "snapshot_too_large",
                          "entries": len(entries)})
            return {"v": 1, "status": "snapshot_too_large",
                    "entries": len(entries), "head": head,
                    "max_frame": MAX_FRAME}
        self._record({"status": "ok", "entries": len(entries)})
        return response

    def _answer_page(self, request):
        if set(request) != _PAGE_REQUEST_FIELDS \
                or not _is_int(request["v"]) \
                or request["v"] != 1 \
                or not _is_hex64(request["head"]) \
                or not _is_int(request["entries"]) \
                or request["entries"] < 0 \
                or not _is_int(request["start"]) \
                or request["start"] < 0:
            return self._refuse("bad_request")
        total = request["entries"]
        start = request["start"]
        snapshot = self._board.snapshot()
        entries = snapshot["entries"]
        # Pin to the announced prefix: the first `total`
        # entries must still end at the announced head.
        # Appends past it are invisible to this fetch; a
        # total/head naming no prefix of this board (board
        # replaced, or never announced) is refused, never
        # served as a mix of two states.
        if total > len(entries):
            return self._refuse("board_changed")
        prefix_head = (
            bulletin_board.entry_hash(entries[total - 1])
            if total else self._board.board_id)
        if prefix_head != request["head"]:
            return self._refuse("board_changed")
        if start > total or (start == total and total > 0):
            return self._refuse("page_out_of_range")
        response = {"v": 1, "status": "board_snapshot_page",
                    "roster": snapshot["roster"],
                    "context": snapshot["context"],
                    "head": request["head"],
                    "entries": total, "start": start,
                    "page": []}
        # Pack whole entries by actual serialized size: the
        # empty-page body already carries every fixed field
        # and the list brackets, each entry adds its own
        # canonical bytes plus a comma separator.
        cap = min(MAX_FRAME, socket_carrier.MAX_FRAME)
        size = len(_body(response))
        page = []
        for entry in entries[start:total]:
            entry_size = len(_body(entry)) + (1 if page else 0)
            if size + entry_size > cap:
                break
            page.append(entry)
            size += entry_size
        if not page and start < total:
            # One whole entry cannot fit one frame: refuse by
            # name rather than truncating it or answering an
            # empty page the client would retry forever.
            return self._refuse("entry_too_large")
        if size > cap:
            # Only reachable for the empty-board page under a
            # cap too small for its fixed fields.
            return self._refuse("page_too_large")
        response["page"] = page
        self._record({"status": "board_snapshot_page",
                      "start": start, "entries": len(page),
                      "total": total})
        return response


def _check_version(response):
    if not _is_int(response.get("v")) or response["v"] != 1:
        raise BoardSocketError(
            "board snapshot response version refused")


def _refusal(response):
    if set(response) != _REFUSED_FIELDS \
            or not isinstance(response["error"], str):
        raise BoardSocketError(
            "refusal response field set mismatch")
    return response["error"]


def _exchange(conn, request, deadline):
    _send_all(conn, encode_frame(request), deadline)
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise BoardSocketError("response deadline exceeded")
    response = read_frame(conn, timeout=remaining)
    if response is None:
        raise BoardSocketError("peer closed without a response")
    _check_version(response)
    return response


def _fetch_pages(conn, deadline, total, head, max_frame):
    """Reassemble the announced snapshot page by page.

    Every page is bound to the announcement (head, total)
    and to the pages before it (roster, context, exact start,
    contiguous sequence, prev chain, final head) before the
    snapshot dict is returned; any inconsistency raises and
    nothing partial escapes. Entry signatures are not checked
    here, exactly as on the one-frame path: sync_from
    re-verifies the reassembled snapshot whole."""
    if total > MAX_SNAPSHOT_BYTES:
        # Every entry serializes to far more than one byte,
        # so this total cannot reassemble inside the bound;
        # fail before asking for a single page.
        raise BoardSocketError(
            f"peer announced {total} board entries, past the "
            f"{MAX_SNAPSHOT_BYTES}-byte reassembly bound")
    entries = []
    roster = context = None
    buffered = 0
    while roster is None or len(entries) < total:
        start = len(entries)
        response = _exchange(conn, {
            "v": 1, "request": "board_snapshot_page",
            "head": head, "entries": total, "start": start,
        }, deadline)
        status = response.get("status")
        if status == "refused":
            error = _refusal(response)
            if error == "entry_too_large":
                raise BoardSocketError(
                    f"entry_too_large: the single board entry "
                    f"at sequence {start + 1} does not fit the "
                    f"peer's {max_frame}-byte frame cap; the "
                    "snapshot cannot be paged")
            raise BoardSocketError(
                f"peer refused the snapshot page request: "
                f"{error}")
        if status != "board_snapshot_page":
            raise BoardSocketError(
                f"peer sent unknown snapshot page status "
                f"{status!r}")
        if set(response) != _PAGE_FIELDS \
                or not _is_hex64(response["roster"]) \
                or not isinstance(response["context"], str) \
                or not response["context"] \
                or len(response["context"]) \
                > bulletin_board.MAX_CONTEXT \
                or response["head"] != head \
                or not _is_int(response["entries"]) \
                or response["entries"] != total \
                or not _is_int(response["start"]) \
                or response["start"] != start \
                or not isinstance(response["page"], list):
            raise BoardSocketError(
                "snapshot page does not match the announced "
                "head, entry count and requested start")
        try:
            page_bytes = len(_body(response))
        except ValueError as exc:
            raise BoardSocketError(
                "snapshot page is not canonical JSON") from exc
        if page_bytes > max_frame:
            raise BoardSocketError(
                "snapshot page exceeds the peer's announced "
                "frame cap")
        if roster is None:
            roster, context = response["roster"], \
                response["context"]
        elif response["roster"] != roster \
                or response["context"] != context:
            raise BoardSocketError(
                "snapshot page roster/context changed "
                "mid-fetch; refusing the mixed pages")
        page = response["page"]
        if not page and total > 0:
            raise BoardSocketError(
                "snapshot page made no progress; refusing to "
                "retry a withheld page forever")
        if len(page) > total - start:
            raise BoardSocketError(
                "snapshot page overruns the announced entry "
                "count")
        for entry in page:
            seq = len(entries) + 1
            if not isinstance(entry, dict) \
                    or not _is_int(entry.get("seq")) \
                    or entry["seq"] != seq \
                    or entry.get("roster") != roster \
                    or entry.get("context") != context \
                    or not _is_hex64(entry.get("prev")):
                raise BoardSocketError(
                    "snapshot page entry does not continue the "
                    "announced board at its sequence")
            if entries and entry["prev"] != \
                    bulletin_board.entry_hash(entries[-1]):
                raise BoardSocketError(
                    "snapshot page entry does not chain to "
                    "its predecessor; refusing pages mixed "
                    "from different board states")
            try:
                buffered += len(_body(entry)) + 1
            except ValueError as exc:
                raise BoardSocketError(
                    "snapshot page entry is not canonical "
                    "JSON") from exc
            if buffered > MAX_SNAPSHOT_BYTES:
                raise BoardSocketError(
                    "reassembled snapshot exceeds the "
                    f"{MAX_SNAPSHOT_BYTES}-byte reassembly "
                    "bound; refusing the whole fetch")
            entries.append(entry)
    if total and bulletin_board.entry_hash(entries[-1]) != head:
        raise BoardSocketError(
            "reassembled snapshot does not end at the "
            "announced head; refusing pages mixed from "
            "different board states")
    return {"v": 1, "roster": roster, "context": context,
            "entries": entries}


def fetch_snapshot(address, *, timeout=DEFAULT_TIMEOUT):
    """Fetch one peer's board snapshot dict over loopback TCP.

    A snapshot fitting one frame rides the original
    board_snapshot exchange; a larger one is announced by
    entry count and head and fetched in pages pinned to that
    announcement, reassembled whole before anything is
    returned. Strict response validation throughout; raises
    BoardSocketError on a refusal, inconsistent or withheld
    pages, garbage, a timeout (which bounds the whole fetch,
    pages included) or an unreachable peer. The returned
    snapshot is unverified data until board.sync_from (or
    verify_snapshot) checks every entry against the pinned
    roster."""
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
            response = _exchange(conn, dict(_REQUEST), deadline)
            status = response.get("status")
            if status == "ok":
                if set(response) != _OK_FIELDS \
                        or not isinstance(response["snapshot"],
                                          dict):
                    raise BoardSocketError(
                        "board snapshot response field set "
                        "mismatch")
                return response["snapshot"]
            if status == "snapshot_too_large":
                if set(response) != _TOO_LARGE_FIELDS \
                        or not _is_int(response["entries"]) \
                        or response["entries"] < 0 \
                        or not _is_hex64(response["head"]) \
                        or not _is_int(response["max_frame"]) \
                        or response["max_frame"] <= 0:
                    raise BoardSocketError(
                        "snapshot_too_large response field set "
                        "mismatch")
                return _fetch_pages(
                    conn, deadline, response["entries"],
                    response["head"], response["max_frame"])
            if status == "refused":
                raise BoardSocketError(
                    "peer refused the snapshot request: "
                    f"{_refusal(response)}")
            raise BoardSocketError(
                f"peer sent unknown snapshot status {status!r}")
        except BoardSocketError:
            raise
        except socket_carrier.SocketCarrierError as exc:
            raise BoardSocketError(str(exc)) from exc


def sync_board_from(board, address, *, timeout=DEFAULT_TIMEOUT):
    """Fetch a peer snapshot and fast-forward `board` from it.

    Returns board.sync_from's report dict. A forked peer
    raises bulletin_board.ForkError with verifiable evidence
    and the local board unchanged; a wrong-roster/context
    snapshot is refused by sync_from unchanged; an
    unreachable, garbage-speaking or page-withholding peer
    raises BoardSocketError before anything changes, however
    many pages arrived first -- pages are reassembled and
    re-verified whole, never applied one by one."""
    if not isinstance(board, bulletin_board.BulletinBoard):
        raise BoardSocketError(
            "board must be a bulletin_board.BulletinBoard")
    return board.sync_from(
        fetch_snapshot(address, timeout=timeout))
