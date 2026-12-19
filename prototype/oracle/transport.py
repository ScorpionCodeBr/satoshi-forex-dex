# Authenticated operator transport for the Phase 2 threshold oracle.
#
# RFC 9591 assumes FROST runs over authenticated channels (that is
# what makes identifiable abort mean anything) and the DKG needs,
# per pair of operators, an authenticated AND confidential channel
# for private shares, plus a broadcast channel for commitments,
# complaints and complaint responses. Until now every Phase 2
# object moved inside one process, so none of those assumptions
# existed in code. This module is the envelope layer that provides
# them over an untrusted relay (files, a message bus, a socket --
# the carrier is deliberately not specified here):
#
# - A pinned roster maps operator ids to BIP340 identity keys.
#   `roster_id` hashes the whole roster, so a substituted identity
#   key changes every session derived from it.
# - A session binds one protocol run: `session_id` derives from
#   the roster, a purpose string and caller context (for example
#   the oracle_set_id), so an envelope replayed into another tier,
#   event or roster fails verification instead of being processed.
# - Every envelope is signed by the sender's identity key over
#   domain-separated canonical JSON covering roster, session,
#   kind, phase, sender, recipient, sequence number, previous-
#   envelope hash and payload. A relay can delay, duplicate,
#   reorder or drop envelopes; it cannot forge, retarget or alter
#   one, and a share cannot be attributed to an operator who did
#   not send it.
# - Sequence numbers are global per sender and each envelope
#   chains to the hash of the sender's previous one. The inbox
#   treats an identical redelivery as an idempotent duplicate,
#   and the same (sender, seq) -- or the same chain predecessor --
#   carrying different bytes as equivocation: it records both
#   envelope hashes as evidence and refuses the second. Gaps are
#   normal (a private envelope to another operator consumes a
#   sequence number this inbox never sees), so ordering semantics
#   belong to the protocol layer, not the transport.
# - Confidential kinds (DKG private shares) must be encrypted to
#   exactly one recipient and are refused in plaintext or as
#   broadcast. Encryption is ephemeral secp256k1 ECDH against the
#   recipient identity key, HKDF-style tagged-hash key derivation
#   bound to the envelope header, ChaCha20 (RFC 8439) and
#   encrypt-then-MAC HMAC-SHA256 verified before decryption.
#   Broadcast kinds (DKG commitments, complaints, responses) are
#   public by protocol design and are refused addressed to a
#   single recipient, so a dealer cannot show different
#   commitments to different operators through this layer.
#
# Resharing readiness (DECISIONS.md section 6, decided
# 2026-12-15): share resharing/rotation comes AFTER this
# authenticated transport, never before it. A resharing
# subshare is exactly as secret as a DKG share -- threshold
# many intercepted subshares for one recipient rebuild that
# recipient's new share, and threshold many new shares
# rebuild the tier secret -- and an unauthenticated channel
# also lets a man in the middle substitute subshares and
# commitments so a victim accepts a share of an
# attacker-chosen polynomial (split view) instead of the
# pinned group key. The kinds below therefore exist in the
# transport contract for the resharing protocol
# (reshare_transport.py), which runs over them and only
# them: `reshare_share` is confidential (encrypted to
# exactly one recipient, refused plaintext or broadcast)
# and `reshare_commitment` / `reshare_complaint` /
# `reshare_response` are broadcast (refused addressed to
# one recipient, so a dealer cannot show different
# commitments to different operators, and every operator
# sees the same complaint round). A resharing path that
# bypasses these kinds does not load here.
#
# Honest limits: this is an envelope layer, not a network -- no
# sockets, no relay, no liveness, no defence against a relay that
# simply drops everything (that is an availability failure the
# protocol must time out on, and FROST is not robust against
# non-cooperation anyway). Identity keys are long-term and pinned
# by the roster; rotation is roster_rotation.py's certificate
# (adopted between sessions by tier_operator.py), and revocation
# is not defined.
# Encryption is prototype-grade composition of standard parts in
# pure Python (not constant-time), not an audited Noise/TLS stack;
# production should replace the carrier with one while keeping
# the envelope binding. Broadcast here means "addressed to all",
# not Byzantine agreement: two operators can still receive
# different broadcasts from a Byzantine sender, but the sequence/
# chain equivocation evidence above is what a complaint round
# would present. The stress tier remains a booking rule, not an
# L1 lock; transport does not change that.
#
# Test only. No mainnet keys, no real funds, no real value.

import hashlib
import hmac
import json
import os
import struct

from .bip340 import (
    _N,
    _P,
    _bytes_from_int,
    _has_even_y,
    _int_from_bytes,
    _lift_x,
    _point_mul,
    _tagged_hash,
    pubkey_from_secret,
    schnorr_sign,
    schnorr_verify,
)

MAX_PAYLOAD = 64 * 1024
BROADCAST = 0

# Kinds whose payload is secret: a DKG/resharing private share
# (or broadcast) would hand the dealer's polynomial to everyone.
CONFIDENTIAL_KINDS = frozenset({"dkg_share", "reshare_share"})
# Kinds the protocol requires to be public: commitments and the
# complaint round only work if every operator sees the same bytes.
BROADCAST_KINDS = frozenset(
    {"dkg_commitment", "dkg_complaint", "dkg_response",
     "reshare_commitment", "reshare_complaint",
     "reshare_response"})
# Kinds that may go to one coordinator/operator or to all.
DIRECT_KINDS = frozenset(
    {"sign_commitment", "sign_share", "attest_share",
     "announcement_share", "round_commitment", "round_share"})
ALL_KINDS = CONFIDENTIAL_KINDS | BROADCAST_KINDS | DIRECT_KINDS

_FIELDS = frozenset({
    "v", "roster", "session", "kind", "phase", "sender",
    "recipient", "seq", "prev", "confidential", "payload",
    "ephemeral", "nonce", "mac", "sig",
})


class TransportError(Exception):
    pass


class EquivocationError(TransportError):
    """Same sender, same seq/chain slot, different signed bytes."""


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode()


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _hex_bytes(v, length=None):
    if not isinstance(v, str):
        return None
    try:
        b = bytes.fromhex(v)
    except ValueError:
        return None
    if b.hex() != v:  # reject uppercase/whitespace spellings
        return None
    if length is not None and len(b) != length:
        return None
    return b


# --- ChaCha20 (RFC 8439), pure Python -------------------------------

def _rotl32(v, c):
    return ((v << c) | (v >> (32 - c))) & 0xFFFFFFFF


def _quarter_round(x, a, b, c, d):
    x[a] = (x[a] + x[b]) & 0xFFFFFFFF
    x[d] = _rotl32(x[d] ^ x[a], 16)
    x[c] = (x[c] + x[d]) & 0xFFFFFFFF
    x[b] = _rotl32(x[b] ^ x[c], 12)
    x[a] = (x[a] + x[b]) & 0xFFFFFFFF
    x[d] = _rotl32(x[d] ^ x[a], 8)
    x[c] = (x[c] + x[d]) & 0xFFFFFFFF
    x[b] = _rotl32(x[b] ^ x[c], 7)


def _chacha20_block(key, counter, nonce):
    consts = [0x61707865, 0x3320646E, 0x79622D32, 0x6B206574]
    state = (consts + list(struct.unpack("<8I", key))
             + [counter] + list(struct.unpack("<3I", nonce)))
    work = list(state)
    for _ in range(10):
        _quarter_round(work, 0, 4, 8, 12)
        _quarter_round(work, 1, 5, 9, 13)
        _quarter_round(work, 2, 6, 10, 14)
        _quarter_round(work, 3, 7, 11, 15)
        _quarter_round(work, 0, 5, 10, 15)
        _quarter_round(work, 1, 6, 11, 12)
        _quarter_round(work, 2, 7, 8, 13)
        _quarter_round(work, 3, 4, 9, 14)
    return struct.pack(
        "<16I", *[((w + s) & 0xFFFFFFFF)
                  for w, s in zip(work, state, strict=True)])


def _chacha20(key, nonce, data, counter=1):
    out = bytearray()
    for off in range(0, len(data), 64):
        block = _chacha20_block(key, counter, nonce)
        counter += 1
        chunk = data[off:off + 64]
        out.extend(a ^ b for a, b in zip(chunk, block, strict=False))
    return bytes(out)


# --- Roster and session ---------------------------------------------

class Roster:
    """Pinned operator id -> BIP340 identity pubkey (32 bytes)."""

    def __init__(self, pubkeys):
        if not isinstance(pubkeys, dict) or len(pubkeys) < 2:
            raise TransportError("roster needs at least two operators")
        clean = {}
        for oid, pub in pubkeys.items():
            if not _is_int(oid) or not 1 <= oid <= 0xFFFF:
                raise TransportError(f"bad operator id {oid!r}")
            if isinstance(pub, str):
                pub = _hex_bytes(pub, 32)
            if not isinstance(pub, (bytes, bytearray)) or len(pub) != 32:
                raise TransportError(
                    f"identity key for operator {oid} is not 32 bytes")
            pub = bytes(pub)
            if _lift_x(_int_from_bytes(pub)) is None:
                raise TransportError(
                    f"identity key for operator {oid} is not on curve")
            clean[oid] = pub
        if len(set(clean.values())) != len(clean):
            raise TransportError(
                "two operators share one identity key; attribution "
                "would be ambiguous")
        self.pubkeys = clean
        self.roster_id = _tagged_hash(
            "SFD-TRANSPORT-ROSTER",
            _canonical({str(k): v.hex()
                        for k, v in sorted(clean.items())})).hex()

    def __contains__(self, oid):
        return oid in self.pubkeys


def session_id(roster, purpose, context=b""):
    """Bind one protocol run to this roster, purpose and context."""
    if not isinstance(purpose, str) or not purpose:
        raise TransportError("session purpose must be a non-empty string")
    if not isinstance(context, (bytes, bytearray)):
        raise TransportError("session context must be bytes")
    return _tagged_hash(
        "SFD-TRANSPORT-SESSION",
        bytes.fromhex(roster.roster_id)
        + len(purpose.encode()).to_bytes(2, "big")
        + purpose.encode() + bytes(context)).hex()


def _header_bytes(env):
    # Everything the MAC and signature bind, in canonical form.
    return _canonical({k: env[k] for k in sorted(_FIELDS - {"sig"})})


def envelope_hash(env):
    return hashlib.sha256(
        b"SFD-TRANSPORT-ENVELOPE" + _canonical(env)).hexdigest()


def _aad(env):
    return _tagged_hash(
        "SFD-TRANSPORT-AAD",
        _canonical({k: env[k] for k in
                    ("roster", "session", "kind", "phase", "sender",
                     "recipient", "seq", "prev")}))


def _derive_keys(shared_point, aad):
    material = (bytes([2 | (shared_point[1] & 1)])
                + _bytes_from_int(shared_point[0]) + aad)
    enc_key = _tagged_hash("SFD-TRANSPORT-ENC", material)
    mac_key = _tagged_hash("SFD-TRANSPORT-MAC", material)
    return enc_key, mac_key


def _even_secret(secret_bytes):
    """Secret matching the even-Y lift of its x-only pubkey."""
    d = _int_from_bytes(secret_bytes)
    if not 1 <= d < _N:
        raise TransportError("identity secret out of range")
    point = _point_mul(d)
    return d if _has_even_y(point) else _N - d


class Sender:
    """One operator's sending side for one session."""

    def __init__(self, roster, session, operator_id, identity_secret):
        if operator_id not in roster:
            raise TransportError("sender is not in the roster")
        if len(identity_secret) != 32:
            raise TransportError("identity secret must be 32 bytes")
        if pubkey_from_secret(identity_secret) != \
                roster.pubkeys[operator_id]:
            raise TransportError(
                "identity secret does not match the roster key for "
                f"operator {operator_id}")
        self.roster = roster
        self.session = session
        self.operator_id = operator_id
        self._secret = bytes(identity_secret)
        self._seq = 0
        self._prev = "00" * 32

    def send(self, kind, recipient, payload, *, phase=0):
        if kind not in ALL_KINDS:
            raise TransportError(f"unknown envelope kind {kind!r}")
        if not _is_int(phase) or not 0 <= phase <= 0xFFFF:
            raise TransportError("phase out of range")
        if not isinstance(payload, (bytes, bytearray)):
            raise TransportError("payload must be bytes")
        payload = bytes(payload)
        if len(payload) > MAX_PAYLOAD:
            raise TransportError("payload exceeds transport cap")
        if kind in CONFIDENTIAL_KINDS and recipient == BROADCAST:
            raise TransportError(
                f"{kind} is confidential and cannot be broadcast")
        if kind in BROADCAST_KINDS and recipient != BROADCAST:
            raise TransportError(
                f"{kind} must be broadcast to all operators")
        if recipient != BROADCAST:
            if recipient not in self.roster:
                raise TransportError("recipient is not in the roster")
            if recipient == self.operator_id:
                raise TransportError("cannot send to self")
        self._seq += 1
        env = {
            "v": 1,
            "roster": self.roster.roster_id,
            "session": self.session,
            "kind": kind,
            "phase": phase,
            "sender": self.operator_id,
            "recipient": recipient,
            "seq": self._seq,
            "prev": self._prev,
            "confidential": kind in CONFIDENTIAL_KINDS,
            "payload": payload.hex(),
            "ephemeral": None,
            "nonce": None,
            "mac": None,
            "sig": None,
        }
        if env["confidential"]:
            self._encrypt(env, payload)
        env["sig"] = schnorr_sign(
            self._secret,
            hashlib.sha256(_header_bytes(env)).digest()).hex()
        self._prev = envelope_hash(env)
        return env

    def _encrypt(self, env, payload):
        recipient_point = _lift_x(_int_from_bytes(
            self.roster.pubkeys[env["recipient"]]))
        while True:
            eph_secret = os.urandom(32)
            d = _int_from_bytes(eph_secret)
            if 1 <= d < _N:
                break
        eph_point = _point_mul(d)
        shared = _point_mul(d, recipient_point)
        enc_key, mac_key = _derive_keys(shared, _aad(env))
        nonce = os.urandom(12)
        ciphertext = _chacha20(enc_key, nonce, payload)
        env["ephemeral"] = (bytes([2 | (eph_point[1] & 1)])
                            + _bytes_from_int(eph_point[0])).hex()
        env["nonce"] = nonce.hex()
        env["payload"] = ciphertext.hex()
        env["mac"] = hmac.new(
            mac_key,
            _aad(env) + bytes.fromhex(env["ephemeral"]) + nonce
            + ciphertext,
            hashlib.sha256).hexdigest()


class Inbox:
    """One operator's receiving side for one session.

    `receive` returns {"status": "accepted"|"duplicate", "kind",
    "phase", "sender", "payload"} with the payload decrypted when
    confidential. Anything unverifiable raises TransportError and
    changes no state, except equivocation, which is recorded in
    `self.equivocations` as evidence before raising.
    """

    def __init__(self, roster, session, operator_id, identity_secret):
        if operator_id not in roster:
            raise TransportError("inbox operator is not in the roster")
        if len(identity_secret) != 32 or \
                pubkey_from_secret(identity_secret) != \
                roster.pubkeys[operator_id]:
            raise TransportError(
                "identity secret does not match the roster key")
        self.roster = roster
        self.session = session
        self.operator_id = operator_id
        self._secret = bytes(identity_secret)
        self._seen = {}        # (sender, seq) -> envelope hash
        self._chain = {}       # (sender, prev) -> envelope hash
        self.equivocations = []

    def receive(self, env):
        payload = self._validate(env)
        digest = envelope_hash(env)
        slot = (env["sender"], env["seq"])
        chain_slot = (env["sender"], env["prev"])
        for seen, key in ((self._seen, slot), (self._chain, chain_slot)):
            prior = seen.get(key)
            if prior is not None and prior != digest:
                self.equivocations.append({
                    "sender": env["sender"], "seq": env["seq"],
                    "first": prior, "second": digest})
                raise EquivocationError(
                    f"operator {env['sender']} equivocated at seq "
                    f"{env['seq']}: two different signed envelopes "
                    "for one slot")
        if slot in self._seen:
            return {"status": "duplicate", "kind": env["kind"],
                    "phase": env["phase"], "sender": env["sender"],
                    "payload": payload}
        self._seen[slot] = digest
        self._chain[chain_slot] = digest
        return {"status": "accepted", "kind": env["kind"],
                "phase": env["phase"], "sender": env["sender"],
                "payload": payload}

    def _validate(self, env):
        if not isinstance(env, dict) or set(env) != _FIELDS:
            raise TransportError("envelope field set mismatch")
        if env["v"] != 1 or isinstance(env["v"], bool):
            raise TransportError("unsupported envelope version")
        if env["roster"] != self.roster.roster_id:
            raise TransportError("envelope is for another roster")
        if env["session"] != self.session:
            raise TransportError(
                "envelope is for another session (replay across "
                "tiers/events refused)")
        kind = env["kind"]
        if kind not in ALL_KINDS:
            raise TransportError(f"unknown envelope kind {kind!r}")
        for name in ("phase", "sender", "recipient", "seq"):
            if not _is_int(env[name]):
                raise TransportError(f"{name} is not an integer")
        if not 0 <= env["phase"] <= 0xFFFF:
            raise TransportError("phase out of range")
        if env["sender"] not in self.roster:
            raise TransportError("sender is not in the roster")
        if env["sender"] == self.operator_id:
            raise TransportError("envelope claims to be from self")
        if env["recipient"] not in (BROADCAST, self.operator_id):
            raise TransportError(
                "envelope is addressed to another operator")
        if env["seq"] < 1:
            raise TransportError("sequence number out of range")
        if _hex_bytes(env["prev"], 32) is None:
            raise TransportError("prev hash malformed")
        if kind in BROADCAST_KINDS and env["recipient"] != BROADCAST:
            raise TransportError(f"{kind} must be broadcast")
        confidential = kind in CONFIDENTIAL_KINDS
        if env["confidential"] is not confidential:
            raise TransportError(
                "confidential flag does not match envelope kind")
        payload = _hex_bytes(env["payload"])
        if payload is None or len(payload) > MAX_PAYLOAD:
            raise TransportError("payload malformed or over cap")
        sig = _hex_bytes(env["sig"], 64)
        if sig is None:
            raise TransportError("signature malformed")
        if not schnorr_verify(
                self.roster.pubkeys[env["sender"]],
                hashlib.sha256(_header_bytes(env)).digest(), sig):
            raise TransportError(
                "signature does not verify under the roster key "
                f"for operator {env['sender']}")
        if not confidential:
            if any(env[k] is not None
                   for k in ("ephemeral", "nonce", "mac")):
                raise TransportError(
                    "plaintext envelope carries encryption fields")
            return payload
        return self._decrypt(env, payload)

    def _decrypt(self, env, ciphertext):
        ephemeral = _hex_bytes(env["ephemeral"], 33)
        nonce = _hex_bytes(env["nonce"], 12)
        mac = _hex_bytes(env["mac"], 32)
        if ephemeral is None or nonce is None or mac is None:
            raise TransportError("confidential envelope fields malformed")
        if ephemeral[0] not in (2, 3):
            raise TransportError("ephemeral point prefix invalid")
        eph_point = _lift_x(_int_from_bytes(ephemeral[1:]))
        if eph_point is None:
            raise TransportError("ephemeral point not on curve")
        if (eph_point[1] & 1) != (ephemeral[0] & 1):
            eph_point = (eph_point[0], (-eph_point[1]) % _P)
        shared = _point_mul(_even_secret(self._secret), eph_point)
        if shared is None:
            raise TransportError("ECDH shared point is identity")
        enc_key, mac_key = _derive_keys(shared, _aad(env))
        expect = hmac.new(
            mac_key, _aad(env) + ephemeral + nonce + ciphertext,
            hashlib.sha256).digest()
        if not hmac.compare_digest(expect, mac):
            raise TransportError(
                "confidential payload MAC failed (tampered or not "
                "encrypted to this operator)")
        return _chacha20(enc_key, nonce, ciphertext)
