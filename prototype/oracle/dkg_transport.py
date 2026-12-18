# DKG rounds on per-operator state over the transport envelopes.
#
# frost.py runs the Joint-Feldman DKG (commitments + proof of
# knowledge, private shares, complaint round, repair or dealer
# disqualification, QUAL >= threshold or abort) inside one
# process, and transport.py provides the authenticated,
# confidential envelopes RFC 9591 assumes -- but until now only
# FROST signing was exercised over those envelopes, so the DKG
# itself still had one object that could see every polynomial.
# This module wires the DKG rounds onto per-operator state: each
# DkgOperator holds only its own polynomial, its own identity
# secret and the shares addressed to it, and everything else it
# learns arrives as a transport envelope through its inbox:
#
# - phase 1: broadcast Feldman commitments + Schnorr proof of
#   knowledge of the constant term (`dkg_commitment`);
# - phase 2: one confidential private share per recipient
#   (`dkg_share`, encrypted to that recipient by the transport);
# - phase 3: broadcast complaints carrying the received share, or
#   None for a missing/malformed/misdirected share
#   (`dkg_complaint`);
# - phase 4: broadcast dealer responses carrying the correct
#   share for the complainer (`dkg_response`).
#
# Phase closes are local deadlines: `close_commitment_phase`,
# `close_share_phase` (which issues this operator's complaints),
# `close_complaint_phase`, `close_response_phase`, then
# `finalize`, which computes the qualified set, the group key
# and this operator's own secret share from the messages this
# operator actually received, mirroring frost.py's rules exactly:
# invalid proof of knowledge / identity or invalid commitment /
# wrong commitment count disqualifies the dealer publicly; a
# complaint whose carried share verifies is provably false and
# disqualifies the complainer as dealer; otherwise the dealer
# must broadcast the correct share or be disqualified with its
# whole contribution excluded; fewer than `threshold` qualified
# dealers aborts. A disqualified dealer stays a participant and
# signer; only its dealt contribution is excluded, and shares
# from a disqualified dealer are ignored. Conflicting broadcasts
# from one sender (two different commitment/complaint/response
# payloads, or a transport-level equivocation: same seq/chain
# slot, different signed bytes) disqualify that sender as dealer
# on signed evidence any operator who sees both can check.
#
# With a caller-supplied bulletin board (bulletin_board.py,
# context = this session), the three broadcast rounds --
# commitments, complaints and responses -- additionally
# remove the common-view assumption: the sender posts its
# payload to the board, in the write-once slot naming the
# round and the operators it binds, before the envelope is
# sent, and a recipient accepts a broadcast envelope only
# when it matches the board entry for that slot. A
# conflicting pre-posted entry, or an envelope that differs
# from the board entry, disqualifies the sender on signed
# evidence every board holder can check, not only an
# operator who received both envelopes (the board payload
# stands as the first-seen broadcast, as in the
# two-envelope path); a slot squatted by another operator
# disqualifies the squatter and the broadcast is not sent;
# an envelope with no board entry is not recorded (the
# caller syncs the board before delivering envelopes --
# post-before-delivery is the contract), so the broadcast
# is missing at its phase deadline, with the deadline
# meaning it already had: a missing commitment disqualifies
# the dealer, a missing complaint owes no repair, a missing
# response leaves the complaint unrepaired. Complaint and
# response payloads are broadcast-public by design (the
# received share or None; the correct share), so posting
# them reveals nothing the envelope would not; the private
# `dkg_share` round is never posted. Phase deadlines still
# govern: a board-matched complaint arriving after
# `close_complaint_phase` is late and excluded exactly as
# before, and a response arriving after
# `close_response_phase` repairs nothing. Without a board,
# behaviour is exactly the addressed-to-all semantics
# below. Resharing broadcasts are board-posted the same way
# in reshare_transport.py, under `reshare_`-namespaced slots
# that cannot collide with the DKG slots here.
#
# Honest limits: absence cannot be proven. A missing commitment,
# share, complaint or response at a phase deadline is
# indistinguishable from a relay that dropped or delayed it, so
# missing-share repair and no-response disqualification are
# deadline rules, not proof of who lied; a complaint carrying an
# invalid share is likewise not proof the dealer sent it (the
# complainer can forge one), which is why the dealer's broadcast
# repair -- bounded revealed shares, as in frost.py -- is the
# bound. Broadcast here is transport's addressed-to-all, not
# Byzantine agreement or reliable broadcast: finalization
# agreement assumes every broadcast reaches every honest
# operator before its phase deadline, and a relay that drops a
# broadcast to a subset makes views diverge (different qualified
# sets, or an honest operator that cannot finalize) rather than
# silently agreeing on a wrong key; without a board,
# equivocation evidence only disqualifies for operators who
# actually receive both envelopes, and with one, a board
# that withholds or forks is detectable only by comparing
# snapshots between operators (bulletin_board.py states
# those limits). Joint-Feldman selective-abort key bias remains (not
# GJKR, group key not claimed uniform), identity keys are
# long-term with no rotation defined, and the transport crypto
# is prototype-grade pure Python over an unspecified carrier --
# no sockets, relay or liveness here either.
#
# Test only. No mainnet keys, no real funds, no real value.

import json

from . import bulletin_board, frost, transport
from .bip340 import _N, _P, _bytes_from_int, _has_even_y, _lift_x

PHASE_COMMITMENT = 1
PHASE_SHARE = 2
PHASE_COMPLAINT = 3
PHASE_RESPONSE = 4

_KIND_PHASE = {
    "dkg_commitment": PHASE_COMMITMENT,
    "dkg_share": PHASE_SHARE,
    "dkg_complaint": PHASE_COMPLAINT,
    "dkg_response": PHASE_RESPONSE,
}


class DkgTransportError(frost.FrostError):
    pass


def _slot_id(value):
    # Roster ids are ints 1..participants by construction;
    # refusing anything else keeps a slot name an unambiguous
    # encoding of the ids it binds (no separator injection
    # through a string id, no bool aliasing 1).
    if not isinstance(value, int) or isinstance(value, bool) \
            or value < 1:
        raise DkgTransportError(
            f"bulletin-board slot id is not a roster id: {value!r}")
    return value


def commitment_slot(dealer):
    """Write-once bulletin-board slot for one dealer's commitment.

    The board context is the DKG session, which already binds
    roster, purpose and tier/event, so the slot only names the
    round and the dealer whose identity key must sign it.
    """
    return f"dkg_commitment:{_slot_id(dealer)}"


def complaint_slot(complainer, dealer):
    """Write-once bulletin-board slot for one complaint.

    Names the complainer, whose identity key must sign the
    entry, and the dealer complained about, so one complainer
    holds exactly one standing complaint per dealer.
    """
    return (f"dkg_complaint:{_slot_id(complainer)}"
            f":{_slot_id(dealer)}")


def response_slot(dealer, complainer):
    """Write-once bulletin-board slot for one dealer response.

    Names the dealer, whose identity key must sign the entry,
    and the complainer being repaired, so one dealer holds
    exactly one standing response per complainer.
    """
    return (f"dkg_response:{_slot_id(dealer)}"
            f":{_slot_id(complainer)}")


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode()


def _encode_point(point):
    if point is None:
        return None
    return (bytes([2 | (point[1] & 1)])
            + _bytes_from_int(point[0])).hex()


def _decode_point(value):
    """Compressed point hex -> point, None -> identity.

    Raises ValueError for anything else: bad hex, bad prefix,
    x out of range, or an x with no curve point (the wire form
    of frost.py's off-curve commitment)."""
    if value is None:
        return None
    if not isinstance(value, str) or len(value) != 66:
        raise ValueError("point is not 33-byte hex")
    try:
        raw = bytes.fromhex(value)
    except ValueError:
        raise ValueError("point is not hex") from None
    if raw.hex() != value or raw[0] not in (2, 3):
        raise ValueError("point prefix/encoding invalid")
    x = int.from_bytes(raw[1:], "big")
    if x >= _P:
        raise ValueError("point x out of range")
    point = _lift_x(x)
    if point is None:
        raise ValueError("point not on curve")
    if (point[1] & 1) != (raw[0] & 1):
        point = (point[0], (-point[1]) % _P)
    return point


def _encode_scalar(value):
    if not isinstance(value, int) or isinstance(value, bool) \
            or not 0 <= value < 2 ** 256:
        raise DkgTransportError("scalar does not fit 32 bytes")
    return value.to_bytes(32, "big").hex()


def _decode_scalar(value):
    if not isinstance(value, str) or len(value) != 64:
        raise ValueError("scalar is not 32-byte hex")
    try:
        raw = bytes.fromhex(value)
    except ValueError:
        raise ValueError("scalar is not hex") from None
    if raw.hex() != value:
        raise ValueError("scalar encoding not canonical")
    return int.from_bytes(raw, "big")


def _parse_payload(payload, fields):
    try:
        obj = json.loads(payload.decode())
    except (UnicodeDecodeError, json.JSONDecodeError,
            RecursionError):  # deep nesting quarantines too
        return None
    if not isinstance(obj, dict) or set(obj) != fields \
            or obj.get("v") != 1 or isinstance(obj.get("v"), bool):
        return None
    return obj


def _is_id(value, participants):
    return isinstance(value, int) and not isinstance(value, bool) \
        and 1 <= value <= participants


class DkgOperator:
    """One operator's DKG state for one session.

    Holds only its own polynomial (`coeffs`, sampled when not
    given; the parameter exists for deterministic tests and
    equivalence checks), its identity secret inside the
    transport sender/inbox, and shares addressed to it. The
    session must bind this run (roster + purpose + context via
    transport.session_id, e.g. purpose "dkg" and a context
    naming the tier/event), so envelopes replayed from another
    tier or event fail transport verification. Roster ids must
    be exactly 1..participants, the frost.py identifier shape.
    """

    def __init__(self, roster, session, operator_id, identity_secret,
                 threshold, *, coeffs=None, board=None):
        participants = len(roster.pubkeys)
        if sorted(roster.pubkeys) != list(range(1, participants + 1)):
            raise DkgTransportError(
                "roster ids must be exactly 1..participants")
        if not (1 < threshold <= participants):
            raise DkgTransportError(
                "need 1 < threshold <= participants")
        if coeffs is None:
            coeffs = [frost._random_scalar()
                      for _ in range(threshold)]
        coeffs = list(coeffs)
        if any(not isinstance(c, int) or isinstance(c, bool)
               for c in coeffs):
            raise DkgTransportError("coefficient is not an int")
        self.roster = roster
        self.session = session
        self.operator_id = operator_id
        self.threshold = threshold
        self.participants = participants
        self._coeffs = [c % _N for c in coeffs]
        if board is not None:
            if not isinstance(board, bulletin_board.BulletinBoard) \
                    or board.roster.roster_id != roster.roster_id \
                    or board.context != session:
                raise DkgTransportError(
                    "bulletin board must be bound to this roster "
                    "and session (board context is the session id)")
        self._board = board
        # Retained only to sign this operator's own board
        # post; without a board the secret stays inside the
        # transport sender/inbox as before.
        self._identity_secret = (bytes(identity_secret)
                                 if board is not None else None)
        self._sender = transport.Sender(
            roster, session, operator_id, identity_secret)
        self._inbox = transport.Inbox(
            roster, session, operator_id, identity_secret)
        # Public-evidence state, from broadcasts actually received
        # (plus this operator's own, recorded locally).
        self._commitments = {}       # dealer -> [points] or None
        self._commitment_hash = {}   # dealer -> envelope hash
        self._broadcast_hash = {}    # slot -> payload hash
        self._broadcast_env = {}     # slot -> envelope hash
        self._disqualified = {}      # dealer -> first reason
        self._complaints = {}        # (complainer, dealer) -> record
        self._responses = {}         # (dealer, complainer) -> share/None
        self.equivocations = []      # signed-evidence records
        # Private state: shares addressed to this operator only.
        self._received = {}          # dealer -> share int or None
        self._received_bad = set()   # dealers whose share was
        #                              malformed/misdirected, so the
        #                              complaint carries None
        self._eval_cache = {}
        self._commitment_sent = False
        self._commitment_closed = False
        self._shares_sent = False
        self._share_closed = False
        self._complaint_closed = False
        self._responses_sent = False
        self._response_closed = False
        self._final = None

    # -- evidence helpers -------------------------------------------

    def _disqualify(self, dealer, reason):
        self._disqualified.setdefault(dealer, reason)

    @property
    def disqualified(self):
        return dict(self._disqualified)

    def _commitment_eval(self, dealer, i):
        if (dealer, i) not in self._eval_cache:
            expect = None
            for j, c_point in enumerate(self._commitments[dealer]):
                if c_point is not None:
                    expect = frost._point_add(
                        expect, frost._point_mul(pow(i, j, _N),
                                                 c_point))
            self._eval_cache[(dealer, i)] = expect
        return self._eval_cache[(dealer, i)]

    def _share_verifies(self, dealer, recipient, share):
        comm = self._commitments.get(dealer)
        return (comm is not None and len(comm) == self.threshold
                and isinstance(share, int)
                and not isinstance(share, bool)
                and 0 <= share < _N
                and frost._point_mul(share)
                == self._commitment_eval(dealer, recipient))

    def _false_complainers(self):
        # Complainers whose carried share verifies: provably
        # false complaints, mirroring frost.py phase 1. Complaints
        # against an already-disqualified dealer are moot and do
        # not count here (frost.py ignores them outright).
        out = set()
        for record in self._complaints.values():
            if record["late"]:
                continue
            dealer = record["dealer"]
            if dealer in self._disqualified:
                continue
            share = record["share"]
            if share is not None and self._share_verifies(
                    dealer, record["complainer"], share):
                out.add(record["complainer"])
        return out

    # -- phase 1: commitments ----------------------------------------

    def broadcast_commitment(self, *, commitment_override=None,
                             pok_override=None):
        """Broadcast Feldman commitments + proof of knowledge.

        Overrides are test hooks for a dishonest dealer, mirroring
        frost.py's commitment_overrides/pok_overrides. Returns
        the envelope for the relay to deliver to every other
        operator; this operator records its own broadcast
        locally through the same validation path."""
        if self._commitment_sent or self._commitment_closed:
            raise DkgTransportError("commitment phase already done")
        self._commitment_sent = True
        if commitment_override is not None:
            points = list(commitment_override)
        else:
            points = [frost._point_mul(c) for c in self._coeffs]
        encoded = [_encode_point(p) for p in points]
        # The proof is over the commitments as they decode from
        # the wire, so an off-curve override cannot smuggle a
        # different C0 past this operator's own validation.
        decoded = []
        for value in encoded:
            try:
                decoded.append(_decode_point(value))
            except ValueError:
                decoded.append(None)
        if pok_override is not None:
            r_point, s = pok_override
        elif self._coeffs and decoded and decoded[0] is not None:
            nonce = frost._random_scalar()
            r_point = frost._point_mul(nonce)
            challenge = frost._dkg_pok_challenge(
                self.operator_id, self.threshold, self.participants,
                decoded[0], r_point)
            s = (nonce + challenge * self._coeffs[0]) % _N
        else:
            r_point, s = None, 0
        payload = _canonical({
            "v": 1, "threshold": self.threshold,
            "participants": self.participants,
            "commitments": encoded,
            "pok": {"r": _encode_point(r_point),
                    "s": _encode_scalar(s)},
        })
        if self._board is not None:
            error = self._post_to_board(
                "dkg_commitment",
                commitment_slot(self.operator_id), payload, "dealer")
            if error is not None:
                raise DkgTransportError(error)
        env = self._sender.send("dkg_commitment", transport.BROADCAST,
                                payload, phase=PHASE_COMMITMENT)
        self._record_commitment(self.operator_id, payload,
                                transport.envelope_hash(env))
        return env

    def _post_to_board(self, kind, slot, payload, role):
        # Post before the envelope exists, so a recipient
        # holding this board view can judge the envelope
        # against the standing entry. Returns None on success
        # (including an identical re-post, which the board
        # makes idempotent). A conflicting pre-posted entry
        # aborts this broadcast and returns the error message:
        # signed by this operator, it is equivocation evidence
        # and disqualifies this operator here as it will for
        # every board holder; signed by another operator, it
        # is slot squatting -- the squatter is disqualified on
        # the same evidence and this operator still cannot
        # post, so the round proceeds without its broadcast
        # rather than with an unposted one. The single-
        # envelope commitment broadcast raises on the message;
        # the complaint/response batches skip only the aborted
        # broadcast, so one squatted slot cannot take the
        # rest of the batch down with it, and the evidence
        # stays in `self.equivocations` for the caller.
        noun = kind.split("_", 1)[1]
        try:
            self._board.post(self.operator_id, slot, payload,
                             self._identity_secret)
        except bulletin_board.SlotConflictError as exc:
            evidence = exc.evidence
            self.equivocations.append({
                "sender": evidence["first"]["author"],
                "kind": kind,
                "first": bulletin_board.entry_hash(
                    evidence["first"]),
                "second": bulletin_board.entry_hash(
                    evidence["second"]),
                "board_evidence": evidence})
            if evidence["first"]["author"] == self.operator_id:
                self._disqualify(
                    self.operator_id,
                    f"equivocating {noun} broadcasts "
                    "(bulletin board evidence)")
                return (f"{noun} slot already holds a different "
                        f"{noun} signed by this {role}; broadcast "
                        "aborted on bulletin-board equivocation "
                        "evidence")
            self._disqualify(
                evidence["first"]["author"],
                f"squatted another {role}'s {noun} slot "
                "(bulletin board evidence)")
            return (f"{noun} slot was squatted by another "
                    f"operator; broadcast aborted, no unposted "
                    f"{noun} is sent")
        return None

    def _check_board(self, kind, sender, slot, broadcast_slot,
                     payload, env_hash, record_board, role):
        # Board-mode acceptance gate for a received broadcast
        # envelope. Returns None when the envelope may be
        # recorded normally, else the receive() status to
        # report. Nothing here weakens the no-board checks:
        # a matching envelope still goes through its
        # _record_* path exactly as before, deadlines
        # included, so a late complaint stays late and a
        # late response still repairs nothing.
        noun = kind.split("_", 1)[1]
        entry = self._board.get(slot)
        if entry is None:
            # Post-before-delivery is the contract; an
            # unposted broadcast is not recorded, so it is
            # missing at the phase deadline. A redelivery
            # after the board syncs is an inbox duplicate and
            # does not resurrect it.
            return "unposted"
        if entry["author"] != sender:
            self.equivocations.append({
                "sender": entry["author"],
                "kind": kind,
                "first": bulletin_board.entry_hash(entry),
                "second": env_hash,
                "board_entry": entry})
            self._disqualify(
                entry["author"],
                f"squatted another {role}'s {noun} slot "
                "(bulletin board evidence)")
            return "ignored"
        if entry["payload"] != payload.hex():
            # The board entry stands as the first-seen
            # broadcast (mirroring the two-envelope
            # equivocation path); the differing envelope is
            # signed evidence against the sender for every
            # board holder, including one who never receives
            # the other version. Recording the board payload
            # goes through the same _record_* path, so its
            # deadline meaning is the arrival's: a complaint
            # first seen here after the complaint deadline is
            # recorded late and excluded, never resurrected.
            self.equivocations.append({
                "sender": sender, "kind": kind,
                "first": bulletin_board.entry_hash(entry),
                "second": env_hash,
                "board_entry": entry})
            self._disqualify(
                sender,
                f"{noun} envelope differs from bulletin "
                "board entry (equivocation evidence)")
            if broadcast_slot not in self._broadcast_hash:
                record_board(bytes.fromhex(entry["payload"]),
                             bulletin_board.entry_hash(entry))
            return "equivocation"
        return None

    def _record_commitment(self, dealer, payload, env_hash):
        slot = ("dkg_commitment", dealer)
        digest = transport.envelope_hash(
            {"payload": payload.hex(), "sender": dealer})
        prior = self._broadcast_hash.get(slot)
        if prior is not None:
            if prior != digest:
                self.equivocations.append({
                    "sender": dealer, "kind": "dkg_commitment",
                    "first": self._commitment_hash.get(dealer),
                    "second": env_hash})
                self._disqualify(
                    dealer, "equivocating commitment broadcasts")
                return "equivocation"
            return "duplicate"
        self._broadcast_hash[slot] = digest
        self._broadcast_env[slot] = env_hash
        self._commitment_hash[dealer] = env_hash
        obj = _parse_payload(
            payload, {"v", "threshold", "participants",
                       "commitments", "pok"})
        if obj is None or obj["threshold"] != self.threshold \
                or obj["participants"] != self.participants \
                or not isinstance(obj["commitments"], list) \
                or not isinstance(obj["pok"], dict) \
                or set(obj["pok"]) != {"r", "s"}:
            self._commitments[dealer] = None
            self._disqualify(dealer, "malformed commitment broadcast")
            return "accepted"
        encoded = obj["commitments"]
        if len(encoded) != self.threshold:
            self._commitments[dealer] = None
            self._disqualify(dealer, "wrong commitment count")
            return "accepted"
        try:
            points = [_decode_point(v) for v in encoded]
        except ValueError:
            self._commitments[dealer] = None
            self._disqualify(dealer, "invalid commitment point")
            return "accepted"
        self._commitments[dealer] = points
        if points[0] is None:
            self._disqualify(
                dealer, "identity constant-term commitment")
            return "accepted"
        try:
            r_point = _decode_point(obj["pok"]["r"])
            s = _decode_scalar(obj["pok"]["s"])
        except ValueError:
            r_point, s = None, -1
        pok_ok = (frost._on_curve(r_point) and 0 <= s < _N
                  and frost._point_mul(s) == frost._point_add(
                      r_point,
                      frost._point_mul(
                          frost._dkg_pok_challenge(
                              dealer, self.threshold,
                              self.participants, points[0], r_point),
                          points[0])))
        if not pok_ok:
            self._disqualify(dealer, "invalid proof of knowledge")
        return "accepted"

    def close_commitment_phase(self):
        """Deadline: a dealer with no commitment broadcast seen
        by now is disqualified in this operator's view. Absence
        is not proof (the relay may have dropped it); a late
        commitment does not resurrect the dealer here."""
        if not self._commitment_sent:
            raise DkgTransportError(
                "broadcast own commitment before closing phase 1")
        self._commitment_closed = True
        for dealer in range(1, self.participants + 1):
            if dealer not in self._commitments:
                self._disqualify(dealer, "missing commitment")

    # -- phase 2: private shares --------------------------------------

    def send_shares(self, *, share_overrides=None, omit=(),
                    misdirect=None):
        """Send one confidential share envelope per recipient.

        Hooks model a dishonest dealer: `share_overrides` maps
        recipient -> the share actually sent, `omit` recipients
        get nothing, `misdirect` maps intended recipient -> the
        operator the envelope is actually addressed to (the
        payload still names the intended recipient, so the
        operator who opens it can tell it is not theirs). A
        dealer disqualified in its own view deals nothing.
        Returns [(recipient, envelope), ...] for the relay."""
        if not self._commitment_closed:
            raise DkgTransportError("close phase 1 before dealing")
        if self._shares_sent:
            raise DkgTransportError("shares already sent")
        self._shares_sent = True
        share_overrides = share_overrides or {}
        misdirect = misdirect or {}
        omit = set(omit)
        for hook, name in ((share_overrides, "share_overrides"),
                           (misdirect, "misdirect")):
            for recipient in hook:
                if not _is_id(recipient, self.participants) \
                        or recipient == self.operator_id:
                    raise DkgTransportError(
                        f"{name} hook references bad id {recipient!r}")
        for recipient in omit:
            if not _is_id(recipient, self.participants) \
                    or recipient == self.operator_id:
                raise DkgTransportError(
                    f"omit hook references bad id {recipient!r}")
        for intended, actual in misdirect.items():
            if not _is_id(actual, self.participants) \
                    or actual == self.operator_id:
                raise DkgTransportError(
                    f"misdirect hook target {actual!r} is bad")
        if self.operator_id in self._disqualified:
            return []
        out = []
        for recipient in range(1, self.participants + 1):
            if recipient == self.operator_id or recipient in omit:
                continue
            share = share_overrides.get(
                recipient,
                frost._eval_poly(self._coeffs, recipient))
            payload = _canonical({
                "v": 1, "dealer": self.operator_id,
                "recipient": recipient,
                "share": _encode_scalar(share)})
            actual = misdirect.get(recipient, recipient)
            env = self._sender.send("dkg_share", actual, payload,
                                    phase=PHASE_SHARE)
            out.append((actual, env))
        return out

    def _record_share(self, dealer, payload):
        if dealer in self._received:
            # First share counts; a second, different share is
            # visible only to this recipient, so it cannot
            # disqualify the dealer for anyone else -- the
            # complaint round on the first share is the bound.
            return "ignored"
        obj = _parse_payload(payload,
                             {"v", "dealer", "recipient", "share"})
        share = None
        if obj is not None and obj["dealer"] == dealer \
                and obj["recipient"] == self.operator_id:
            try:
                share = _decode_scalar(obj["share"])
            except ValueError:
                share = None
        if share is None:
            # Malformed or addressed to someone else: complain
            # with None rather than broadcasting a share that
            # may belong to another recipient.
            self._received[dealer] = None
            self._received_bad.add(dealer)
        else:
            self._received[dealer] = share
        return "accepted"

    # -- phase 3: complaints -------------------------------------------

    def close_share_phase(self, *, complaint_overrides=None,
                          omit_complaints=()):
        """Deadline for shares; issue this operator's complaints.

        One broadcast complaint per standing dealer whose share
        is missing, malformed/misdirected (carried share None)
        or fails Feldman verification (carried share is the
        received one). Hooks model a dishonest complainer:
        `complaint_overrides` maps dealer -> the share carried
        (a valid share is a provably false complaint, a forged
        invalid one forces the dealer to repair by broadcast),
        `omit_complaints` dealers are not complained about.
        Returns the complaint envelopes for the relay. With a
        bulletin board, each complaint is posted to its
        write-once slot before its envelope is sent; a
        complaint whose slot already holds a conflicting entry
        is aborted (evidence recorded, equivocator or squatter
        disqualified) and skipped, never sent unposted, while
        the rest of the batch still goes out."""
        if not self._commitment_closed:
            raise DkgTransportError("close phase 1 before phase 2")
        if self._share_closed:
            raise DkgTransportError("share phase already closed")
        self._share_closed = True
        complaint_overrides = complaint_overrides or {}
        omit_complaints = set(omit_complaints)
        for dealer in list(complaint_overrides) + list(omit_complaints):
            if not _is_id(dealer, self.participants) \
                    or dealer == self.operator_id:
                raise DkgTransportError(
                    f"complaint hook references bad id {dealer!r}")
        out = []
        # Complaints owed are judged on the disqualifications
        # standing at the deadline: posting one complaint can
        # disqualify a slot squatter, and that must not cancel
        # a complaint against the squatter that other views --
        # which never saw the squatting evidence -- still need
        # answered. Without a board nothing disqualifies
        # during this loop, so the snapshot changes nothing.
        disqualified_at_close = set(self._disqualified)
        for dealer in range(1, self.participants + 1):
            if dealer == self.operator_id \
                    or dealer in omit_complaints:
                continue
            if dealer in complaint_overrides:
                carried = complaint_overrides[dealer]
            elif dealer in disqualified_at_close:
                continue  # nothing to complain about; see frost.py
            elif dealer not in self._received \
                    or dealer in self._received_bad:
                carried = None
            elif not self._share_verifies(
                    dealer, self.operator_id, self._received[dealer]):
                carried = self._received[dealer]
            else:
                continue
            payload = _canonical({
                "v": 1, "dealer": dealer,
                "share": None if carried is None
                else _encode_scalar(carried)})
            if self._board is not None and self._post_to_board(
                    "dkg_complaint",
                    complaint_slot(self.operator_id, dealer),
                    payload, "complainer") is not None:
                continue  # aborted broadcast; see _post_to_board
            env = self._sender.send("dkg_complaint",
                                    transport.BROADCAST, payload,
                                    phase=PHASE_COMPLAINT)
            self._record_complaint(self.operator_id, payload,
                                   transport.envelope_hash(env))
            out.append(env)
        return out

    def _record_complaint(self, complainer, payload, env_hash):
        obj = _parse_payload(payload, {"v", "dealer", "share"})
        if obj is None or not _is_id(obj["dealer"], self.participants) \
                or obj["dealer"] == complainer:
            return "ignored"
        dealer = obj["dealer"]
        if obj["share"] is None:
            share = None
        else:
            try:
                share = _decode_scalar(obj["share"])
            except ValueError:
                return "ignored"
        slot = ("dkg_complaint", complainer, dealer)
        digest = transport.envelope_hash(
            {"payload": payload.hex(), "sender": complainer})
        prior = self._broadcast_hash.get(slot)
        if prior is not None:
            if prior != digest:
                self.equivocations.append({
                    "sender": complainer, "kind": "dkg_complaint",
                    "first": self._broadcast_env.get(slot),
                    "second": env_hash})
                self._disqualify(
                    complainer, "equivocating complaint broadcasts")
                return "equivocation"
            return "duplicate"
        self._broadcast_hash[slot] = digest
        self._broadcast_env[slot] = env_hash
        self._complaints[(complainer, dealer)] = {
            "complainer": complainer, "dealer": dealer,
            "share": share, "late": self._complaint_closed,
            "outcome": None}
        return "accepted"

    def close_complaint_phase(self):
        """Deadline: complaints arriving after this are recorded
        as late and excluded from finalization in this view."""
        if not self._share_closed:
            raise DkgTransportError("close phase 2 before phase 3")
        self._complaint_closed = True

    # -- phase 4: dealer responses --------------------------------------

    def respond_to_complaints(self, *, response_overrides=None,
                              omit=()):
        """Broadcast the correct share for each complaint against
        this operator that is not provably false. Hooks model a
        dishonest dealer: `response_overrides` maps complainer
        -> the share broadcast, `omit` complainers get no
        response. A dealer already disqualified (including as a
        false complainer) owes no response; its contribution is
        already excluded. Returns the response envelopes. With
        a bulletin board, each response is posted to its
        write-once slot before its envelope is sent; a response
        whose slot already holds a conflicting entry is aborted
        (evidence recorded, equivocator or squatter
        disqualified) and skipped, never sent unposted, while
        the rest of the batch still goes out -- the complaint
        it would have repaired stays unrepaired in every view
        that never sees a standing response."""
        if not self._complaint_closed:
            raise DkgTransportError("close phase 3 before phase 4")
        if self._responses_sent:
            raise DkgTransportError("responses already sent")
        self._responses_sent = True
        response_overrides = response_overrides or {}
        omit = set(omit)
        for complainer in list(response_overrides) + list(omit):
            if not _is_id(complainer, self.participants) \
                    or complainer == self.operator_id:
                raise DkgTransportError(
                    f"response hook references bad id {complainer!r}")
        if self.operator_id in self._disqualified \
                or self.operator_id in self._false_complainers():
            return []
        out = []
        for (complainer, dealer), record in sorted(
                self._complaints.items()):
            if dealer != self.operator_id or record["late"] \
                    or complainer in omit:
                continue
            carried = record["share"]
            if carried is not None and self._share_verifies(
                    dealer, complainer, carried):
                continue  # provably false; no repair owed
            share = response_overrides.get(
                complainer,
                frost._eval_poly(self._coeffs, complainer))
            payload = _canonical({
                "v": 1, "complainer": complainer,
                "share": _encode_scalar(share)})
            if self._board is not None and self._post_to_board(
                    "dkg_response",
                    response_slot(self.operator_id, complainer),
                    payload, "dealer") is not None:
                continue  # aborted broadcast; see _post_to_board
            env = self._sender.send("dkg_response",
                                    transport.BROADCAST, payload,
                                    phase=PHASE_RESPONSE)
            self._record_response(self.operator_id, payload,
                                  transport.envelope_hash(env))
            out.append(env)
        return out

    def _record_response(self, dealer, payload, env_hash):
        obj = _parse_payload(payload, {"v", "complainer", "share"})
        if obj is None \
                or not _is_id(obj["complainer"], self.participants) \
                or obj["complainer"] == dealer:
            return "ignored"
        complainer = obj["complainer"]
        try:
            share = _decode_scalar(obj["share"])
        except ValueError:
            share = None  # invalid response, recorded as such
        slot = ("dkg_response", dealer, complainer)
        digest = transport.envelope_hash(
            {"payload": payload.hex(), "sender": dealer})
        prior = self._broadcast_hash.get(slot)
        if prior is not None:
            if prior != digest:
                self.equivocations.append({
                    "sender": dealer, "kind": "dkg_response",
                    "first": self._broadcast_env.get(slot),
                    "second": env_hash})
                self._disqualify(
                    dealer, "equivocating response broadcasts")
                return "equivocation"
            return "duplicate"
        self._broadcast_hash[slot] = digest
        self._broadcast_env[slot] = env_hash
        if not self._response_closed:
            self._responses[(dealer, complainer)] = share
        return "accepted"

    def close_response_phase(self):
        """Deadline: a complaint with no valid response seen by
        now disqualifies the dealer at finalization."""
        if not self._complaint_closed:
            raise DkgTransportError("close phase 3 before phase 4")
        self._response_closed = True

    # -- receiving --------------------------------------------------------

    def _complaint_dealer(self, complainer, payload):
        # The dealer a complaint payload names, or None when
        # the payload is malformed in the way _record_complaint
        # ignores -- in which case there is no slot to gate on
        # and the no-board ignored path decides.
        obj = _parse_payload(payload, {"v", "dealer", "share"})
        if obj is None or not _is_id(obj["dealer"], self.participants) \
                or obj["dealer"] == complainer:
            return None
        return obj["dealer"]

    def _response_complainer(self, dealer, payload):
        obj = _parse_payload(payload, {"v", "complainer", "share"})
        if obj is None \
                or not _is_id(obj["complainer"], self.participants) \
                or obj["complainer"] == dealer:
            return None
        return obj["complainer"]

    def _record_board_complaint(self, complainer, dealer, payload,
                                env_hash):
        # The standing board payload is recorded as the
        # first-seen complaint only when it names this slot's
        # dealer; a payload naming another dealer was posted
        # into the wrong slot and must not be recorded under
        # a slot whose board entry was never checked.
        if self._complaint_dealer(complainer, payload) == dealer:
            self._record_complaint(complainer, payload, env_hash)

    def _record_board_response(self, dealer, complainer, payload,
                               env_hash):
        if self._response_complainer(dealer, payload) == complainer:
            self._record_response(dealer, payload, env_hash)

    def receive(self, env):
        """Take delivery of one envelope through the inbox.

        Returns {"status": ..., "kind": ..., "sender": ...} with
        status accepted/duplicate/ignored/equivocation (plus
        unposted in bulletin-board mode: a broadcast envelope
        with no matching board entry yet).
        TransportError propagates for anything unverifiable
        (forgery, tampering, replay across sessions/tiers,
        envelope addressed to another operator) and changes no
        DKG state; the missing message is then a phase-deadline
        matter. A transport equivocation is signed evidence: it
        disqualifies the sender as dealer here and is recorded
        in `self.equivocations`."""
        if self._final is not None:
            raise DkgTransportError("DKG already finalized")
        try:
            got = self._inbox.receive(env)
        except transport.EquivocationError:
            evidence = dict(self._inbox.equivocations[-1])
            evidence["kind"] = env.get("kind")
            self.equivocations.append(evidence)
            self._disqualify(
                evidence["sender"],
                f"equivocating {evidence['kind']} envelopes "
                "(transport evidence)")
            return {"status": "equivocation",
                    "kind": evidence["kind"],
                    "sender": evidence["sender"]}
        kind, sender = got["kind"], got["sender"]
        if kind not in _KIND_PHASE \
                or got["phase"] != _KIND_PHASE[kind]:
            return {"status": "ignored", "kind": kind,
                    "sender": sender}
        if got["status"] == "duplicate":
            return {"status": "duplicate", "kind": kind,
                    "sender": sender}
        env_hash = transport.envelope_hash(env)
        if kind == "dkg_commitment":
            if self._board is not None:
                gated = self._check_board(
                    kind, sender, commitment_slot(sender),
                    ("dkg_commitment", sender), got["payload"],
                    env_hash,
                    lambda payload, board_hash:
                        self._record_commitment(
                            sender, payload, board_hash),
                    "dealer")
                if gated is not None:
                    return {"status": gated, "kind": kind,
                            "sender": sender}
            status = self._record_commitment(
                sender, got["payload"], env_hash)
        elif kind == "dkg_share":
            # Private shares are never board-posted.
            status = self._record_share(sender, got["payload"])
        elif kind == "dkg_complaint":
            if self._board is not None:
                dealer = self._complaint_dealer(
                    sender, got["payload"])
                if dealer is not None:
                    gated = self._check_board(
                        kind, sender,
                        complaint_slot(sender, dealer),
                        ("dkg_complaint", sender, dealer),
                        got["payload"], env_hash,
                        lambda payload, board_hash:
                            self._record_board_complaint(
                                sender, dealer, payload, board_hash),
                        "complainer")
                    if gated is not None:
                        return {"status": gated, "kind": kind,
                                "sender": sender}
            status = self._record_complaint(
                sender, got["payload"], env_hash)
        else:
            if self._board is not None:
                complainer = self._response_complainer(
                    sender, got["payload"])
                if complainer is not None:
                    gated = self._check_board(
                        kind, sender,
                        response_slot(sender, complainer),
                        ("dkg_response", sender, complainer),
                        got["payload"], env_hash,
                        lambda payload, board_hash:
                            self._record_board_response(
                                sender, complainer, payload,
                                board_hash),
                        "dealer")
                    if gated is not None:
                        return {"status": gated, "kind": kind,
                                "sender": sender}
            status = self._record_response(
                sender, got["payload"], env_hash)
        return {"status": status, "kind": kind, "sender": sender}

    # -- finalization ------------------------------------------------------

    def finalize(self):
        """Compute (KeyShare, transcript) from received messages.

        Mirrors frost.dkg_with_transcript: false complaints
        disqualify the complainer, unrepaired complaints
        disqualify the dealer, the group key and this operator's
        secret share sum qualified dealers only, and fewer than
        `threshold` qualified dealers aborts. An operator that
        holds no valid share from a qualified dealer (and did
        not get one repaired) cannot finalize: it raises rather
        than deriving a share that would not verify."""
        if not self._response_closed:
            raise DkgTransportError("close phase 4 before finalize")
        if self._final is not None:
            return self._final
        ids = list(range(1, self.participants + 1))
        disqualified = dict(self._disqualified)
        complaints = [dict(r) for r in self._complaints.values()]

        def disqualify(dealer, reason):
            disqualified.setdefault(dealer, reason)

        # Complaints against a dealer already disqualified on
        # public evidence are moot, as in frost.py; late
        # complaints missed the deadline in this view.
        for record in complaints:
            if record["late"]:
                record["outcome"] = "ignored_late_complaint"
            elif record["dealer"] in self._disqualified:
                record["outcome"] = \
                    "ignored_dealer_already_disqualified"
        # Phase 1: provably false complaints.
        for record in complaints:
            if record["outcome"] is not None:
                continue
            share = record["share"]
            if share is not None and self._share_verifies(
                    record["dealer"], record["complainer"], share):
                record["outcome"] = \
                    "false_complaint_complainer_disqualified"
                disqualify(record["complainer"],
                           "false complaint against dealer "
                           f"{record['dealer']}")
        # Phase 2: repair or dealer disqualification.
        repaired = {}
        for record in sorted(complaints,
                             key=lambda r: (r["dealer"],
                                            r["complainer"])):
            if record["outcome"] is not None:
                continue
            dealer, complainer = record["dealer"], record["complainer"]
            if dealer in disqualified:
                record["outcome"] = "dealer_already_disqualified"
                continue
            broadcast = self._responses.get((dealer, complainer))
            if (dealer, complainer) not in self._responses:
                record["outcome"] = "dealer_disqualified_no_response"
                disqualify(dealer, "no complaint response to "
                                   f"participant {complainer}")
            elif not self._share_verifies(dealer, complainer,
                                          broadcast):
                record["outcome"] = \
                    "dealer_disqualified_invalid_response"
                disqualify(dealer, "invalid complaint response to "
                                   f"participant {complainer}")
            else:
                repaired[(dealer, complainer)] = broadcast
                record["outcome"] = "repaired_by_dealer_broadcast"

        qualified = [d for d in ids if d not in disqualified]
        if len(qualified) < self.threshold:
            raise DkgTransportError(
                f"DKG aborted: only {len(qualified)} qualified "
                f"dealers (< threshold {self.threshold}); "
                "disqualified: "
                + ", ".join(f"{d} ({disqualified[d]})"
                            for d in ids if d in disqualified))
        group_point = None
        for dealer in qualified:
            group_point = frost._point_add(
                group_point, self._commitments[dealer][0])
        if group_point is None:
            raise DkgTransportError(
                "DKG aborted: qualified commitments cancel to "
                "the identity")
        flip = 1 if _has_even_y(group_point) else _N - 1
        if flip != 1:
            group_point = (group_point[0], (-group_point[1]) % _P)
        secret = 0
        for dealer in qualified:
            if dealer == self.operator_id:
                share = frost._eval_poly(self._coeffs,
                                         self.operator_id)
            elif (dealer, self.operator_id) in repaired:
                share = repaired[(dealer, self.operator_id)]
            else:
                share = self._received.get(dealer)
            if not self._share_verifies(dealer, self.operator_id,
                                        share):
                raise DkgTransportError(
                    f"no valid share held from qualified dealer "
                    f"{dealer}; this operator cannot finalize "
                    "(missing/invalid share was not repaired)")
            secret = (secret + share) % _N
        secret = secret * flip % _N
        verification = frost._point_mul(secret)
        expect = None
        for dealer in qualified:
            expect = frost._point_add(
                expect,
                self._commitment_eval(dealer, self.operator_id))
        if flip != 1 and expect is not None:
            expect = (expect[0], (-expect[1]) % _P)
        if verification != expect:
            raise DkgTransportError(
                "DKG internal check failed for participant "
                f"{self.operator_id}")
        key_share = frost.KeyShare(self.operator_id, secret,
                                   group_point, verification)
        # Every participant's verification share is public: it is
        # the qualified dealers' commitment evaluations at that
        # id, with the same even-y flip as the group key. Any
        # operator (or coordinator) can therefore check FROST /
        # attestation shares per signer -- identifiable abort --
        # from broadcasts alone, without trusting the signer to
        # state its own verification share.
        # Sum commitments per coefficient first (C_j = sum over
        # qualified dealers), then evaluate that one polynomial
        # of points at each id: identical points, far fewer
        # scalar multiplications than evaluating every dealer
        # at every id.
        coeff_points = []
        for j in range(self.threshold):
            point = None
            for dealer in qualified:
                point = frost._point_add(
                    point, self._commitments[dealer][j])
            coeff_points.append(point)
        verification_shares = {}
        for i in ids:
            point = None
            for j, c_point in enumerate(coeff_points):
                if c_point is not None:
                    point = frost._point_add(
                        point, frost._point_mul(pow(i, j, _N),
                                                 c_point))
            if flip != 1 and point is not None:
                point = (point[0], (-point[1]) % _P)
            verification_shares[str(i)] = _encode_point(point)
        transcript = {
            "threshold": self.threshold,
            "participants": self.participants,
            "operator": self.operator_id,
            "qualified": qualified,
            "disqualified": {d: disqualified[d] for d in ids
                             if d in disqualified},
            "complaints": [
                {"complainer": r["complainer"], "dealer": r["dealer"],
                 "outcome": r["outcome"]}
                for r in sorted(complaints,
                                key=lambda r: (r["complainer"],
                                               r["dealer"]))],
            "equivocations": list(self.equivocations),
            "group_pubkey": group_point[0].to_bytes(32, "big").hex(),
            "verification_shares": verification_shares,
        }
        self._final = (key_share, transcript)
        return self._final
