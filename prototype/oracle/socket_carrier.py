# Socket carrier for the Phase 2 threshold oracle: the signed
# envelopes of transport.py over real TCP bytes.
#
# carrier.py emulates the network on a virtual clock (delay,
# drop, duplicate, partition); until now no envelope ever crossed
# a real byte stream, so framing, partial reads, oversize frames
# and a peer that simply never answers were untested behaviour.
# This module is that carrier as code (the project's
# only-us-and-code rule: seven independent operators on a real
# network are a post-v1.0 deployment limit, never a v1.0 gate;
# loopback proves the byte-level contract):
#
# - One frame per envelope: a 4-byte big-endian length prefix and
#   that many bytes of canonical JSON (sorted keys, compact
#   separators). Frames are capped (MAX_FRAME, comfortably above
#   transport.MAX_PAYLOAD plus envelope overhead); an oversize
#   announcement closes the connection before the body is read,
#   so a peer cannot make an operator buffer unbounded bytes.
# - Strict decode: duplicate JSON keys, NaN/Infinity constants,
#   non-object top levels and trailing garbage are refused, never
#   repaired. A malformed frame closes its connection; the
#   operator behind it sees nothing.
# - Whole-frame deadlines: every read (header and body, client
#   ack included) runs against one monotonic deadline, so a
#   slow-drip peer cannot hold a connection open byte by byte.
#   Connections are capped per node; excess connections are
#   closed on accept, not queued unboundedly.
# - The carrier authenticates nothing itself and trusts nothing:
#   the envelope's own signature/session binding (transport.py)
#   is verified by the receiving operator exactly as in-process,
#   and the ack only reports what receive() returned
#   (accepted/duplicate/...) or that it refused, naming the
#   error type only -- error messages stay on the operator's
#   side of the wire. An ack is a carrier receipt, not protocol
#   acceptance beyond what receive() itself decided.
# - deliver() mirrors EmulatedCarrier.submit routing: broadcast
#   to every peer except the sender, directed to its one
#   recipient. A peer that is unreachable, times out or answers
#   garbage is reported per recipient; the other deliveries
#   still happen. No retransmission: absence at the phase
#   deadline is the protocol's disqualification evidence, and
#   silently retrying would hide it.
#
# Honest limits: loopback only (binding a non-loopback address
# is refused in code, not just untested), no TLS/Noise -- the
# envelope layer already encrypts confidential kinds to one
# recipient, but metadata (sender, kind, timing, sizes) is
# visible on the wire and a production carrier substitutes an
# audited secure channel under the same envelope binding; no
# peer discovery or address book (callers pass addresses); no
# clock synchronisation (phase deadlines remain each operator's
# own, as carrier.py records); one envelope per client
# connection (the node accepts many frames per connection, the
# client keeps it simple). The stress tier remains a booking
# rule, not an L1 lock; the carrier does not change that.
#
# Test only. No mainnet keys, no real funds, no real value.

import ipaddress
import json
import socket
import struct
import threading
import time

from . import transport

MAX_FRAME = 256 * 1024
_HEADER = struct.Struct(">I")
DEFAULT_TIMEOUT = 5.0
MAX_CONNECTIONS = 32


class SocketCarrierError(Exception):
    pass


def _strict_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise SocketCarrierError(f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def _reject_constant(name):
    raise SocketCarrierError(f"JSON constant {name} refused")


def encode_frame(obj):
    """Canonical-JSON frame bytes for one envelope/ack dict."""
    if not isinstance(obj, dict):
        raise SocketCarrierError("frame payload is not an object")
    try:
        body = json.dumps(
            obj, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise SocketCarrierError(
            f"frame payload is not JSON: {exc}") from exc
    if len(body) > MAX_FRAME:
        raise SocketCarrierError(
            f"frame of {len(body)} bytes exceeds {MAX_FRAME}")
    return _HEADER.pack(len(body)) + body


def decode_body(body):
    """Strict-decode one frame body back to a dict."""
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SocketCarrierError("frame body is not UTF-8") from exc
    try:
        obj = json.loads(
            text, object_pairs_hook=_strict_object,
            parse_constant=_reject_constant)
    except SocketCarrierError:
        raise
    except (ValueError, RecursionError) as exc:
        # Nesting deep enough to exhaust the parser fits inside
        # MAX_FRAME; it is a bad frame, not a dead thread (the
        # chainview.py boundary already refused it this way;
        # 2026-12-18 speed round propagated the class).
        raise SocketCarrierError(
            f"frame body is not strict JSON: {exc}") from exc
    if not isinstance(obj, dict):
        raise SocketCarrierError("frame payload is not an object")
    return obj


def _read_exactly(conn, count, deadline):
    chunks = []
    remaining = count
    while remaining:
        timeout = deadline - time.monotonic()
        if timeout <= 0:
            raise SocketCarrierError("frame deadline exceeded")
        conn.settimeout(timeout)
        try:
            chunk = conn.recv(remaining)
        except socket.timeout as exc:
            raise SocketCarrierError(
                "frame deadline exceeded") from exc
        except OSError as exc:
            raise SocketCarrierError(
                f"connection failed mid-frame: {exc}") from exc
        if not chunk:
            raise SocketCarrierError(
                "connection closed mid-frame")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_frame(conn, *, timeout=DEFAULT_TIMEOUT):
    """Read one whole frame under a single deadline. Returns
    None on a clean close between frames."""
    deadline = time.monotonic() + timeout
    # First header byte distinguishes clean close from truncation.
    conn.settimeout(timeout)
    try:
        first = conn.recv(1)
    except socket.timeout as exc:
        raise SocketCarrierError("frame deadline exceeded") from exc
    except OSError as exc:
        raise SocketCarrierError(
            f"connection failed: {exc}") from exc
    if not first:
        return None
    header = first + _read_exactly(conn, _HEADER.size - 1, deadline)
    (length,) = _HEADER.unpack(header)
    if length == 0 or length > MAX_FRAME:
        raise SocketCarrierError(
            f"announced frame length {length} refused")
    return decode_body(_read_exactly(conn, length, deadline))


def _send_all(conn, data, deadline):
    timeout = deadline - time.monotonic()
    if timeout <= 0:
        raise SocketCarrierError("frame deadline exceeded")
    conn.settimeout(timeout)
    try:
        conn.sendall(data)
    except OSError as exc:
        raise SocketCarrierError(f"send failed: {exc}") from exc


class SocketCarrierNode:
    """Serve one operator's receive() on a loopback TCP port.

    operator: object with receive(env) -> dict, as in carrier.py.
    host must be a loopback literal; port 0 picks an ephemeral
    port (read it back from .address)."""

    def __init__(self, operator, *, host="127.0.0.1", port=0,
                 frame_timeout=DEFAULT_TIMEOUT,
                 max_connections=MAX_CONNECTIONS):
        if not callable(getattr(operator, "receive", None)):
            raise SocketCarrierError("operator has no receive()")
        try:
            ip = ipaddress.ip_address(host)
        except ValueError as exc:
            raise SocketCarrierError(
                f"host {host!r} is not an IP literal") from exc
        if not ip.is_loopback:
            raise SocketCarrierError(
                "socket carrier binds loopback only; a real "
                "network deployment is post-v1.0")
        if frame_timeout <= 0 or max_connections <= 0:
            raise SocketCarrierError(
                "frame_timeout/max_connections must be > 0")
        self._operator = operator
        self._frame_timeout = frame_timeout
        self._slots = threading.BoundedSemaphore(max_connections)
        self._lock = threading.Lock()
        self.log = []       # one entry per frame outcome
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
            name="sfd-socket-carrier")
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
                name="sfd-socket-carrier-conn").start()

    def _record(self, entry):
        with self._lock:
            self.log.append(entry)

    def _serve(self, conn):
        try:
            while not self._stopping.is_set():
                try:
                    env = read_frame(
                        conn, timeout=self._frame_timeout)
                except SocketCarrierError as exc:
                    self._record({"status": "malformed",
                                  "error": str(exc)})
                    return      # framing untrusted: close
                if env is None:
                    return      # clean close between frames
                ack = self._deliver(env)
                try:
                    _send_all(conn, encode_frame(ack),
                              time.monotonic()
                              + self._frame_timeout)
                except SocketCarrierError:
                    return
        finally:
            self._slots.release()
            conn.close()

    def _deliver(self, env):
        try:
            result = self._operator.receive(env)
        except Exception as exc:    # refused; keep serving
            self._record({"status": "refused",
                          "kind": env.get("kind"),
                          "sender": env.get("sender"),
                          "error": type(exc).__name__})
            return {"status": "refused",
                    "error": type(exc).__name__}
        ack = {"status": "accepted"}
        if isinstance(result, dict):
            for key in ("status", "kind", "sender"):
                value = result.get(key)
                if isinstance(value, (str, int)) \
                        and not isinstance(value, bool):
                    ack[key] = value
        self._record(dict(ack))
        return ack


def send_envelope(env, address, *, timeout=DEFAULT_TIMEOUT):
    """Send one envelope to one node; return its ack dict.
    Raises SocketCarrierError on connect/timeout/malformed ack:
    the caller decides what absence means, as with a dropped
    delivery in the emulated carrier."""
    frame = encode_frame(env)
    deadline = time.monotonic() + timeout
    try:
        conn = socket.create_connection(address, timeout=timeout)
    except OSError as exc:
        raise SocketCarrierError(
            f"cannot connect to {address}: {exc}") from exc
    with conn:
        _send_all(conn, frame, deadline)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise SocketCarrierError("ack deadline exceeded")
        ack = read_frame(conn, timeout=remaining)
    if ack is None or not isinstance(ack.get("status"), str):
        raise SocketCarrierError("peer sent no valid ack")
    return ack


def deliver(env, peers, *, timeout=DEFAULT_TIMEOUT):
    """Route one envelope to {operator_id: address} peers,
    mirroring EmulatedCarrier.submit: broadcast to everyone
    except the sender, directed to its one recipient. Returns
    {operator_id: ack}; an unreachable/timing-out/garbage peer
    is reported as {"status": "unreachable", "error": ...} and
    never blocks the other deliveries. Bad routing raises."""
    if not isinstance(env, dict):
        raise SocketCarrierError("envelope is not a dict")
    sender, recipient = env.get("sender"), env.get("recipient")
    if sender not in peers:
        raise SocketCarrierError(f"unknown sender {sender!r}")
    if recipient == transport.BROADCAST:
        targets = [oid for oid in sorted(peers) if oid != sender]
    elif recipient in peers and recipient != sender:
        targets = [recipient]
    else:
        raise SocketCarrierError(f"bad recipient {recipient!r}")
    results = {}
    for oid in targets:
        try:
            results[oid] = send_envelope(
                env, peers[oid], timeout=timeout)
        except SocketCarrierError as exc:
            results[oid] = {"status": "unreachable",
                            "error": str(exc)}
    return results
