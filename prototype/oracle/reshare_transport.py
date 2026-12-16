# Proactive share resharing (refresh) for a FROST tier over the
# authenticated transport envelopes.
#
# DECISIONS.md section 6 decided the order: authenticated
# transport first, share resharing only over it, because a
# resharing subshare is exactly as secret as a DKG share and an
# unauthenticated channel lets a man in the middle substitute
# subshares/commitments so a victim accepts a share of an
# attacker-chosen polynomial instead of the pinned group key.
# This module is the resharing protocol over those kinds:
# same threshold, same participants, same group public key,
# fresh secret shares. Each operator deals a zero-constant
# polynomial (a0 = 0) of degree threshold-1; every recipient
# adds the qualified dealers' subshares to its old share:
#
#     new_share_i = old_share_i + sum_d delta_d(i)
#
# The constant terms sum to zero, so the group secret and the
# pinned group public key do not move; what changes is every
# individual share, so a share leaked before the refresh no
# longer combines with refreshed shares. Verification shares
# update in public the same way (old verification point plus
# the qualified dealers' commitment evaluations), which keeps
# per-signer share verification (identifiable abort) working
# in the new epoch from broadcasts alone.
#
# Rounds mirror the DKG over transport (dkg_transport.py),
# on per-operator state -- each ReshareOperator holds only
# its own old share, its own delta polynomial, its identity
# secret and the subshares addressed to it:
#
# - phase 1: broadcast Feldman commitments for the delta
#   polynomial (`reshare_commitment`). The constant-term
#   commitment C0 must be the identity, encoded explicitly
#   as None; a non-identity C0 is a public attempt to move
#   the group key and disqualifies the dealer on the spot,
#   as do a wrong commitment count, an invalid point, a
#   malformed/context-mismatched broadcast, or an all-zero
#   polynomial (publicly no contribution at all). There is
#   no proof of knowledge: the constant term is fixed at
#   zero, so there is no rogue-key cancellation to block,
#   and a dealer that copies another dealer's commitments
#   cannot answer complaints with subshares it does not
#   know, which the complaint round bounds.
# - phase 2: one confidential subshare per recipient
#   (`reshare_share`, encrypted to exactly that recipient
#   by the transport; plaintext or broadcast subshares are
#   refused by the transport kind rules, and there is no
#   other subshare path in this module).
# - phase 3: broadcast complaints carrying the received
#   subshare, or None for a missing/malformed/misdirected
#   one (`reshare_complaint`).
# - phase 4: broadcast dealer responses carrying the correct
#   subshare for the complainer (`reshare_response`).
#
# Complaint discipline mirrors the DKG: a complaint whose
# carried subshare verifies is provably false and
# disqualifies the complainer as dealer (it keeps using that
# valid subshare and stays a participant); otherwise the
# dealer must broadcast the correct subshare, and an invalid
# or absent broadcast disqualifies the dealer and excludes
# its whole delta contribution. One bound differs from the
# DKG, deliberately: a delta polynomial has a known zero
# constant term, so threshold-1 revealed subshares at
# distinct positions reconstruct it (in the DKG, with an
# unknown constant term, the bound is threshold). If the
# complaint round would make threshold-1 or more distinct
# subshares of one dealer public -- valid subshares carried
# by false complaints plus repaired subshares broadcast in
# responses -- that dealer's contribution is excluded
# instead of letting its delta become public knowledge.
# Safety over liveness: a dealer facing that many complaints
# is disqualified even if it repaired every one honestly.
#
# The qualified dealer set must hold at least `threshold`
# dealers or the refresh aborts and the old sharing stays in
# force. Below that, the qualified set could be all-corrupt
# under the fewer-than-threshold-corrupt assumption, and
# corrupt dealers know their own delta polynomials, so the
# whole delta would be known to them and any old share they
# had leaked could be updated to the new epoch -- the
# refresh would defeat itself. At or above threshold, at
# least one qualified dealer is honest and its delta
# randomness is unknown to corrupt dealers. The stress tier
# (6-of-7) therefore tolerates at most one disqualification,
# exactly as in the DKG; the normal tier (5-of-7) at most
# two. A disqualified dealer stays a participant and signer
# with a refreshed share; only its dealt delta is excluded.
#
# Session binding: `reshare_session_id` derives the transport
# session from the roster plus an explicit context -- tier,
# oracle_set_id, refresh epoch, group public key, threshold
# and the pinned old verification shares -- and the operator
# refuses a session that does not match its context, so an
# envelope replayed from another tier, oracle set, epoch,
# group key or starting sharing fails transport verification
# instead of being processed. Payloads repeat the context
# fields and are parsed strictly. The epoch is supplied by
# the caller, must increase monotonically, and must never be
# reused for the same tier/group: a reused epoch replays the
# previous run's envelopes into the new one. An aborted
# refresh also consumes its epoch; a retry is a new epoch
# with fresh delta polynomials.
#
# With a caller-supplied bulletin board (bulletin_board.py,
# context = this resharing session, which already binds
# roster, tier, oracle set, epoch, group key, threshold and
# the pinned old verification shares), the three broadcast
# rounds -- commitments, complaints and responses --
# additionally remove the common-view assumption, mirroring
# the DKG wiring in dkg_transport.py: the sender posts its
# payload to the board, in the write-once slot naming the
# round and the operators it binds (`reshare_commitment:`,
# `reshare_complaint:`, `reshare_response:` -- namespaced so
# a resharing slot can never collide with a DKG slot, even
# on a board a caller reuses across both), before the
# envelope is sent, and a recipient accepts a broadcast
# envelope only when it matches the board entry for that
# slot. A conflicting pre-posted entry, or an envelope that
# differs from the board entry, disqualifies the sender on
# signed evidence every board holder can check, not only an
# operator who received both envelopes (the board payload
# stands as the first-seen broadcast, recorded through the
# unchanged record path, so a board-posted non-identity C0
# still disqualifies as a group-key-move attempt, a false
# complaint still disqualifies its complainer, and revealed
# subshares still count toward the threshold-1 bound
# above); a slot squatted by another operator disqualifies
# the squatter and the broadcast is not sent; an envelope
# with no board entry is not recorded (the caller syncs
# the board before delivering envelopes --
# post-before-delivery is the contract), so the broadcast
# is missing at its phase deadline, with the deadline
# meaning it already had: a missing commitment disqualifies
# the dealer, a missing complaint owes no repair, a missing
# response leaves the complaint unrepaired. Complaint and
# response payloads are broadcast-public by design (the
# received subshare or None; the correct subshare), so
# posting them reveals nothing the envelope would not; the
# private `reshare_share` round is never posted. Phase
# deadlines still govern: a board-matched complaint
# arriving after `close_complaint_phase` is late and
# excluded exactly as before, and a response arriving after
# `close_response_phase` repairs nothing. Without a board,
# behavior is exactly the addressed-to-all semantics
# above.
#
# Honest limits: deletion of old shares cannot be proven.
# Finalize returns a new KeyShare and drops this operator
# object's references to the old share, its delta polynomial
# and received subshares as in-process hygiene, but copies
# elsewhere (the caller's old KeyShare, backups, memory)
# are outside this module's reach, and Python memory is not
# securely erased. Callers must delete old shares and switch
# epochs together: a threshold set mixing old and new shares
# does not produce a valid aggregate, so a partial switch is
# a liveness failure, not a silent wrong key. A coalition of
# threshold-1 recipients pooling the subshares addressed to
# them can reconstruct each dealer's zero polynomial
# (threshold-1 points plus the known zero constant), so the
# delta is not secret from a maximal coalition; refresh
# invalidates old shares against everyone who does not know
# the delta, and suspected compromise still needs an
# emergency re-DKG / tier-key rotation and re-pin, never a
# routine resharing over a suspect channel (DECISIONS.md
# section 6). Identity-key rotation/revocation remains a
# separate undefined limit of the transport. Broadcast is
# addressed-to-all, not Byzantine agreement: a relay that
# drops a broadcast to a subset makes views diverge rather
# than silently agreeing, without a board equivocation
# evidence disqualifies only for operators who receive both
# envelopes, and absence at a phase deadline is a deadline
# rule, not proof of who lied. With a board, a board that
# withholds or forks is detectable only by comparing
# snapshots between operators (bulletin_board.py states
# those limits); withholding is absence at the deadline,
# never proof. In-process/emulated carrier and board only:
# no sockets, no relay, no liveness, no consensus or
# invented deadlines, prototype-grade pure-Python crypto,
# and a real replicated board is a post-v1.0 deployment
# limit, never a v1.0 gate.
#
# Test only. No mainnet keys, no real funds, no real value.

from . import bulletin_board, frost, transport
from .bip340 import _N, _lift_x
from .dkg_transport import (
    _canonical,
    _decode_point,
    _decode_scalar,
    _encode_point,
    _encode_scalar,
    _is_id,
    _parse_payload,
)

PHASE_COMMITMENT = 1
PHASE_SHARE = 2
PHASE_COMPLAINT = 3
PHASE_RESPONSE = 4

_KIND_PHASE = {
    "reshare_commitment": PHASE_COMMITMENT,
    "reshare_share": PHASE_SHARE,
    "reshare_complaint": PHASE_COMPLAINT,
    "reshare_response": PHASE_RESPONSE,
}

_CONTEXT_FIELDS = {"tier", "oracle_set_id", "epoch", "group_pubkey"}


class ReshareTransportError(frost.FrostError):
    pass


def _slot_id(value):
    # Roster ids are ints 1..participants by construction;
    # refusing anything else keeps a slot name an unambiguous
    # encoding of the ids it binds (no separator injection
    # through a string id, no bool aliasing 1). Local copy of
    # dkg_transport's check so the refusal is a
    # ReshareTransportError, not a DkgTransportError.
    if not isinstance(value, int) or isinstance(value, bool) \
            or value < 1:
        raise ReshareTransportError(
            f"bulletin-board slot id is not a roster id: {value!r}")
    return value


def reshare_commitment_slot(dealer):
    """Write-once bulletin-board slot for one dealer's delta
    commitment.

    The board context is the resharing session, which
    already binds roster, tier, oracle set, epoch, group
    key and the pinned old verification shares, so the slot
    only names the round and the dealer whose identity key
    must sign it. The `reshare_` prefix namespaces it away
    from the DKG slots (`dkg_commitment:` and friends), so
    the two protocols' slots cannot collide even on a board
    a caller reuses across both.
    """
    return f"reshare_commitment:{_slot_id(dealer)}"


def reshare_complaint_slot(complainer, dealer):
    """Write-once bulletin-board slot for one complaint.

    Names the complainer, whose identity key must sign the
    entry, and the dealer complained about, so one complainer
    holds exactly one standing complaint per dealer.
    """
    return (f"reshare_complaint:{_slot_id(complainer)}"
            f":{_slot_id(dealer)}")


def reshare_response_slot(dealer, complainer):
    """Write-once bulletin-board slot for one dealer response.

    Names the dealer, whose identity key must sign the entry,
    and the complainer being repaired, so one dealer holds
    exactly one standing response per complainer.
    """
    return (f"reshare_response:{_slot_id(dealer)}"
            f":{_slot_id(complainer)}")


def _validate_context(tier, oracle_set_id, epoch, group_pubkey):
    if not isinstance(tier, str) or not tier or len(tier) > 64:
        raise ReshareTransportError("tier must be a non-empty string")
    if not isinstance(oracle_set_id, str) \
            or len(oracle_set_id) != 64 \
            or any(c not in "0123456789abcdef"
                   for c in oracle_set_id):
        raise ReshareTransportError(
            "oracle_set_id is not canonical lowercase 64-hex")
    if not isinstance(epoch, int) or isinstance(epoch, bool) \
            or not 1 <= epoch <= 0x7FFFFFFF:
        raise ReshareTransportError("epoch must be a positive int")
    if isinstance(group_pubkey, str):
        if len(group_pubkey) != 64 or any(
                c not in "0123456789abcdef" for c in group_pubkey):
            raise ReshareTransportError(
                "group_pubkey is not canonical lowercase 64-hex")
        group_pubkey = bytes.fromhex(group_pubkey)
    if not isinstance(group_pubkey, (bytes, bytearray)) \
            or len(group_pubkey) != 32:
        raise ReshareTransportError(
            "group_pubkey must be 32 bytes (or 64-hex)")
    group_pubkey = bytes(group_pubkey)
    if _lift_x(int.from_bytes(group_pubkey, "big")) is None:
        raise ReshareTransportError(
            "group_pubkey is not a curve x-coordinate")
    return group_pubkey


def _normalize_verification_shares(value, participants):
    """{id: point-or-compressed-hex-or-None} for exactly 1..n.

    Accepts the DKG/reshare transcript shape (string keys,
    compressed-point hex values) and the in-process shape
    (int keys, point tuples), so the pinned public starting
    sharing can come from either without re-encoding by hand.
    """
    if not isinstance(value, dict):
        raise ReshareTransportError(
            "old_verification_shares must be a dict")
    clean = {}
    for key, point in value.items():
        if isinstance(key, str) and key.isdigit():
            key = int(key)
        if not _is_id(key, participants) or key in clean:
            raise ReshareTransportError(
                f"old_verification_shares key {key!r} is bad "
                "or duplicated")
        if point is None or isinstance(point, str):
            try:
                point = _decode_point(point)
            except ValueError:
                raise ReshareTransportError(
                    "old verification share is not a valid "
                    "compressed point") from None
        elif not frost._on_curve(point):
            raise ReshareTransportError(
                "old verification share is not on curve")
        clean[key] = point
    if sorted(clean) != list(range(1, participants + 1)):
        raise ReshareTransportError(
            "old_verification_shares must cover exactly "
            "1..participants")
    return clean


def reshare_session_id(roster, *, tier, oracle_set_id, epoch,
                       group_pubkey, threshold,
                       old_verification_shares):
    """Transport session for one refresh run.

    Binds the roster (inside transport.session_id) and the
    explicit context: tier, oracle_set_id, epoch, group
    public key, threshold and the pinned old verification
    shares, so envelopes from another tier, oracle set,
    epoch, group key or starting sharing replay-fail.
    """
    participants = len(roster.pubkeys)
    if not isinstance(threshold, int) \
            or isinstance(threshold, bool) \
            or not 1 < threshold <= participants:
        raise ReshareTransportError(
            "need 1 < threshold <= participants")
    group_pubkey = _validate_context(
        tier, oracle_set_id, epoch, group_pubkey)
    verification = _normalize_verification_shares(
        old_verification_shares, participants)
    context = _canonical({
        "tier": tier,
        "oracle_set_id": oracle_set_id,
        "epoch": epoch,
        "group_pubkey": group_pubkey.hex(),
        "threshold": threshold,
        "participants": participants,
        "old_verification_shares": {
            str(i): _encode_point(verification[i])
            for i in range(1, participants + 1)},
    })
    return transport.session_id(roster, "reshare", context)


class ReshareOperator:
    """One operator's resharing state for one refresh epoch.

    Holds only its own old KeyShare, its own delta polynomial
    (`coeffs`, sampled with a zero constant term when not
    given; the parameter exists for deterministic tests and
    must itself have a zero constant term and a non-zero
    contribution -- a dishonest dealer is modelled through
    the broadcast/share/complaint/response hooks, not by
    handing this object a polynomial that would move the
    group key), its identity secret inside the transport
    sender/inbox, and subshares addressed to it.
    `old_verification_shares` is the pinned public starting
    sharing (from the DKG or previous refresh transcript);
    every operator must pin the same set, which the session
    binding enforces. Roster ids must be exactly
    1..participants, the frost.py identifier shape.
    """

    def __init__(self, roster, session, operator_id, identity_secret,
                 threshold, old_share, *, tier, oracle_set_id, epoch,
                 old_verification_shares, coeffs=None, board=None):
        participants = len(roster.pubkeys)
        if sorted(roster.pubkeys) != list(range(1, participants + 1)):
            raise ReshareTransportError(
                "roster ids must be exactly 1..participants")
        if not isinstance(threshold, int) \
                or isinstance(threshold, bool) \
                or not 1 < threshold <= participants:
            raise ReshareTransportError(
                "need 1 < threshold <= participants")
        if not _is_id(operator_id, participants):
            raise ReshareTransportError("operator id out of range")
        group_pubkey = _validate_context(
            tier, oracle_set_id, epoch,
            getattr(old_share, "group_pubkey", None))
        if getattr(old_share, "identifier", None) != operator_id:
            raise ReshareTransportError(
                "old share identifier does not match operator id")
        secret = getattr(old_share, "_secret_share", None)
        if not isinstance(secret, int) or isinstance(secret, bool) \
                or not 0 <= secret < _N:
            raise ReshareTransportError("old share secret out of range")
        verification = _normalize_verification_shares(
            old_verification_shares, participants)
        if old_share.verification_share != verification[operator_id]:
            raise ReshareTransportError(
                "old share verification point does not match the "
                "pinned old verification shares")
        if frost._point_mul(secret) != old_share.verification_share:
            raise ReshareTransportError(
                "old share secret does not match its verification "
                "point; refusing to refresh an inconsistent share")
        expected_session = reshare_session_id(
            roster, tier=tier, oracle_set_id=oracle_set_id,
            epoch=epoch, group_pubkey=group_pubkey,
            threshold=threshold,
            old_verification_shares=verification)
        if session != expected_session:
            raise ReshareTransportError(
                "session does not bind this tier/oracle set/epoch/"
                "group key/starting sharing; refusing to run a "
                "refresh in a session minted for another context")
        if coeffs is None:
            coeffs = [0] + [frost._random_scalar()
                            for _ in range(threshold - 1)]
        coeffs = list(coeffs)
        if len(coeffs) != threshold or any(
                not isinstance(c, int) or isinstance(c, bool)
                for c in coeffs):
            raise ReshareTransportError(
                "delta coefficients must be threshold many ints")
        coeffs = [c % _N for c in coeffs]
        if coeffs[0] != 0:
            raise ReshareTransportError(
                "delta polynomial constant term must be zero; a "
                "non-zero constant term would move the group key")
        if not any(coeffs[1:]):
            raise ReshareTransportError(
                "delta polynomial is all zero; it contributes "
                "nothing to the refresh")
        self.roster = roster
        self.session = session
        self.operator_id = operator_id
        self.threshold = threshold
        self.participants = participants
        self.tier = tier
        self.oracle_set_id = oracle_set_id
        self.epoch = epoch
        self.group_pubkey = group_pubkey
        self._old_share = old_share
        self._old_verification = verification
        self._coeffs = coeffs
        if board is not None:
            if not isinstance(board, bulletin_board.BulletinBoard) \
                    or board.roster.roster_id != roster.roster_id \
                    or board.context != session:
                raise ReshareTransportError(
                    "bulletin board must be bound to this roster "
                    "and session (board context is the resharing "
                    "session id)")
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
        # Public-evidence state, from broadcasts actually
        # received (plus this operator's own, recorded locally).
        self._commitments = {}       # dealer -> [points] or None
        self._commitment_hash = {}   # dealer -> envelope hash
        self._broadcast_hash = {}    # slot -> payload hash
        self._broadcast_env = {}     # slot -> envelope hash
        self._disqualified = {}      # dealer -> first reason
        self._complaints = {}        # (complainer, dealer) -> record
        self._responses = {}         # (dealer, complainer) -> share/None
        self.equivocations = []      # signed-evidence records
        # Private state: subshares addressed to this operator only.
        self._received = {}          # dealer -> subshare int or None
        self._received_bad = set()   # dealers whose subshare was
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

    def _context_fields(self):
        return {
            "tier": self.tier,
            "oracle_set_id": self.oracle_set_id,
            "epoch": self.epoch,
            "group_pubkey": self.group_pubkey.hex(),
        }

    def _context_matches(self, obj):
        return all(obj.get(k) == v
                   for k, v in self._context_fields().items())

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
        # Complainers whose carried subshare verifies: provably
        # false complaints, mirroring the DKG. Complaints
        # against an already-disqualified dealer are moot and
        # do not count here.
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

    def broadcast_commitment(self, *, commitment_override=None):
        """Broadcast Feldman commitments for the delta polynomial.

        `commitment_override` is a test hook for a dishonest
        dealer (for example a non-identity C0 attempting to
        move the group key, a wrong count, or an all-zero
        polynomial), mirroring the DKG hook. Returns the
        envelope for the relay to deliver to every other
        operator; this operator records its own broadcast
        locally through the same validation path, so a
        dishonest override disqualifies it in its own view too.
        With a bulletin board the payload is posted to its
        write-once slot before the envelope is sent; a
        conflicting pre-posted entry aborts the broadcast
        (evidence recorded, equivocator or squatter
        disqualified) and raises, so no unposted commitment
        is ever sent.
        """
        if self._commitment_sent or self._commitment_closed:
            raise ReshareTransportError("commitment phase already done")
        self._commitment_sent = True
        if commitment_override is not None:
            points = list(commitment_override)
        else:
            points = [frost._point_mul(c) for c in self._coeffs]
        payload = _canonical({
            "v": 1, "threshold": self.threshold,
            "participants": self.participants,
            **self._context_fields(),
            "commitments": [_encode_point(p) for p in points],
        })
        if self._board is not None:
            error = self._post_to_board(
                "reshare_commitment",
                reshare_commitment_slot(self.operator_id),
                payload, "dealer")
            if error is not None:
                raise ReshareTransportError(error)
        env = self._sender.send("reshare_commitment",
                                transport.BROADCAST, payload,
                                phase=PHASE_COMMITMENT)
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
        # _record_* path exactly as before, deadlines and
        # resharing rules included, so a late complaint stays
        # late, a late response still repairs nothing, a
        # board-posted non-identity C0 still disqualifies,
        # and revealed subshares still count toward the
        # threshold-1 bound at finalization.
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
        slot = ("reshare_commitment", dealer)
        digest = transport.envelope_hash(
            {"payload": payload.hex(), "sender": dealer})
        prior = self._broadcast_hash.get(slot)
        if prior is not None:
            if prior != digest:
                self.equivocations.append({
                    "sender": dealer, "kind": "reshare_commitment",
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
                      "commitments"} | _CONTEXT_FIELDS)
        if obj is None or obj["threshold"] != self.threshold \
                or obj["participants"] != self.participants \
                or not self._context_matches(obj) \
                or not isinstance(obj["commitments"], list):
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
        if points[0] is not None:
            # The one resharing-specific public failure: any
            # non-identity constant-term commitment, however
            # well-formed, would shift the group secret.
            self._disqualify(
                dealer, "non-zero constant-term commitment "
                        "(would move the group key)")
            return "accepted"
        if all(p is None for p in points):
            self._disqualify(dealer, "all-zero refresh polynomial")
        return "accepted"

    def close_commitment_phase(self):
        """Deadline: a dealer with no commitment broadcast seen
        by now is disqualified in this operator's view. Absence
        is not proof (the relay may have dropped it); a late
        commitment does not resurrect the dealer here."""
        if not self._commitment_sent:
            raise ReshareTransportError(
                "broadcast own commitment before closing phase 1")
        self._commitment_closed = True
        for dealer in range(1, self.participants + 1):
            if dealer not in self._commitments:
                self._disqualify(dealer, "missing commitment")

    # -- phase 2: confidential subshares ------------------------------

    def send_shares(self, *, share_overrides=None, omit=(),
                    misdirect=None):
        """Send one confidential subshare envelope per recipient.

        Hooks model a dishonest dealer: `share_overrides` maps
        recipient -> the subshare actually sent, `omit`
        recipients get nothing, `misdirect` maps intended
        recipient -> the operator the envelope is actually
        addressed to (the payload still names the intended
        recipient, so the operator who opens it can tell it
        is not theirs and complains with None, never
        broadcasting another recipient's subshare). A dealer
        disqualified in its own view deals nothing. There is
        deliberately no plaintext/broadcast subshare path:
        the transport refuses `reshare_share` addressed to
        broadcast. Returns [(recipient, envelope), ...]."""
        if not self._commitment_closed:
            raise ReshareTransportError("close phase 1 before dealing")
        if self._shares_sent:
            raise ReshareTransportError("shares already sent")
        self._shares_sent = True
        share_overrides = share_overrides or {}
        misdirect = misdirect or {}
        omit = set(omit)
        for hook, name in ((share_overrides, "share_overrides"),
                           (misdirect, "misdirect")):
            for recipient in hook:
                if not _is_id(recipient, self.participants) \
                        or recipient == self.operator_id:
                    raise ReshareTransportError(
                        f"{name} hook references bad id {recipient!r}")
        for recipient in omit:
            if not _is_id(recipient, self.participants) \
                    or recipient == self.operator_id:
                raise ReshareTransportError(
                    f"omit hook references bad id {recipient!r}")
        for intended, actual in misdirect.items():
            if not _is_id(actual, self.participants) \
                    or actual == self.operator_id:
                raise ReshareTransportError(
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
                **self._context_fields(),
                "share": _encode_scalar(share)})
            actual = misdirect.get(recipient, recipient)
            env = self._sender.send("reshare_share", actual, payload,
                                    phase=PHASE_SHARE)
            out.append((actual, env))
        return out

    def _record_share(self, dealer, payload):
        if dealer in self._received:
            # First subshare counts; a second, different one is
            # visible only to this recipient, so it cannot
            # disqualify the dealer for anyone else -- the
            # complaint round on the first subshare is the bound.
            return "ignored"
        obj = _parse_payload(
            payload, {"v", "dealer", "recipient", "share"}
            | _CONTEXT_FIELDS)
        share = None
        if obj is not None and obj["dealer"] == dealer \
                and obj["recipient"] == self.operator_id \
                and self._context_matches(obj):
            try:
                share = _decode_scalar(obj["share"])
            except ValueError:
                share = None
        if share is None:
            # Malformed, context-mismatched or addressed to
            # someone else: complain with None rather than
            # broadcasting a subshare that may belong to
            # another recipient.
            self._received[dealer] = None
            self._received_bad.add(dealer)
        else:
            self._received[dealer] = share
        return "accepted"

    # -- phase 3: complaints -------------------------------------------

    def close_share_phase(self, *, complaint_overrides=None,
                          omit_complaints=()):
        """Deadline for subshares; issue this operator's complaints.

        One broadcast complaint per standing dealer whose
        subshare is missing, malformed/misdirected (carried
        subshare None) or fails Feldman verification (carried
        subshare is the received one). Hooks model a dishonest
        complainer: `complaint_overrides` maps dealer -> the
        subshare carried (a valid one is a provably false
        complaint, a forged invalid one forces the dealer to
        repair by broadcast), `omit_complaints` dealers are
        not complained about. Returns the complaint envelopes
        for the relay. With a bulletin board, each complaint
        is posted to its write-once slot before its envelope
        is sent; a complaint whose slot already holds a
        conflicting entry is aborted (evidence recorded,
        equivocator or squatter disqualified) and skipped,
        never sent unposted, while the rest of the batch
        still goes out."""
        if not self._commitment_closed:
            raise ReshareTransportError("close phase 1 before phase 2")
        if self._share_closed:
            raise ReshareTransportError("share phase already closed")
        self._share_closed = True
        complaint_overrides = complaint_overrides or {}
        omit_complaints = set(omit_complaints)
        for dealer in list(complaint_overrides) + list(omit_complaints):
            if not _is_id(dealer, self.participants) \
                    or dealer == self.operator_id:
                raise ReshareTransportError(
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
                continue  # nothing to complain about; see the DKG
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
                **self._context_fields(),
                "share": None if carried is None
                else _encode_scalar(carried)})
            if self._board is not None and self._post_to_board(
                    "reshare_complaint",
                    reshare_complaint_slot(self.operator_id, dealer),
                    payload, "complainer") is not None:
                continue  # aborted broadcast; see _post_to_board
            env = self._sender.send("reshare_complaint",
                                    transport.BROADCAST, payload,
                                    phase=PHASE_COMPLAINT)
            self._record_complaint(self.operator_id, payload,
                                   transport.envelope_hash(env))
            out.append(env)
        return out

    def _record_complaint(self, complainer, payload, env_hash):
        obj = _parse_payload(
            payload, {"v", "dealer", "share"} | _CONTEXT_FIELDS)
        if obj is None or not _is_id(obj["dealer"], self.participants) \
                or obj["dealer"] == complainer \
                or not self._context_matches(obj):
            return "ignored"
        dealer = obj["dealer"]
        if obj["share"] is None:
            share = None
        else:
            try:
                share = _decode_scalar(obj["share"])
            except ValueError:
                return "ignored"
        slot = ("reshare_complaint", complainer, dealer)
        digest = transport.envelope_hash(
            {"payload": payload.hex(), "sender": complainer})
        prior = self._broadcast_hash.get(slot)
        if prior is not None:
            if prior != digest:
                self.equivocations.append({
                    "sender": complainer, "kind": "reshare_complaint",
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
            raise ReshareTransportError("close phase 2 before phase 3")
        self._complaint_closed = True

    # -- phase 4: dealer responses --------------------------------------

    def respond_to_complaints(self, *, response_overrides=None,
                              omit=()):
        """Broadcast the correct subshare for each complaint
        against this operator that is not provably false.
        Hooks model a dishonest dealer: `response_overrides`
        maps complainer -> the subshare broadcast, `omit`
        complainers get no response. A dealer already
        disqualified (including as a false complainer) owes
        no response; its contribution is already excluded.
        Returns the response envelopes. With a bulletin
        board, each response is posted to its write-once slot
        before its envelope is sent; a response whose slot
        already holds a conflicting entry is aborted
        (evidence recorded, equivocator or squatter
        disqualified) and skipped, never sent unposted, while
        the rest of the batch still goes out -- the complaint
        it would have repaired stays unrepaired in every view
        that never sees a standing response."""
        if not self._complaint_closed:
            raise ReshareTransportError("close phase 3 before phase 4")
        if self._responses_sent:
            raise ReshareTransportError("responses already sent")
        self._responses_sent = True
        response_overrides = response_overrides or {}
        omit = set(omit)
        for complainer in list(response_overrides) + list(omit):
            if not _is_id(complainer, self.participants) \
                    or complainer == self.operator_id:
                raise ReshareTransportError(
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
                **self._context_fields(),
                "share": _encode_scalar(share)})
            if self._board is not None and self._post_to_board(
                    "reshare_response",
                    reshare_response_slot(self.operator_id,
                                          complainer),
                    payload, "dealer") is not None:
                continue  # aborted broadcast; see _post_to_board
            env = self._sender.send("reshare_response",
                                    transport.BROADCAST, payload,
                                    phase=PHASE_RESPONSE)
            self._record_response(self.operator_id, payload,
                                  transport.envelope_hash(env))
            out.append(env)
        return out

    def _record_response(self, dealer, payload, env_hash):
        obj = _parse_payload(
            payload, {"v", "complainer", "share"} | _CONTEXT_FIELDS)
        if obj is None \
                or not _is_id(obj["complainer"], self.participants) \
                or obj["complainer"] == dealer \
                or not self._context_matches(obj):
            return "ignored"
        complainer = obj["complainer"]
        try:
            share = _decode_scalar(obj["share"])
        except ValueError:
            share = None  # invalid response, recorded as such
        slot = ("reshare_response", dealer, complainer)
        digest = transport.envelope_hash(
            {"payload": payload.hex(), "sender": dealer})
        prior = self._broadcast_hash.get(slot)
        if prior is not None:
            if prior != digest:
                self.equivocations.append({
                    "sender": dealer, "kind": "reshare_response",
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
            raise ReshareTransportError("close phase 3 before phase 4")
        self._response_closed = True

    # -- receiving --------------------------------------------------------

    def _complaint_dealer(self, complainer, payload):
        # The dealer a complaint payload names, or None when
        # the payload is malformed in the way _record_complaint
        # ignores -- including a context mismatch, which the
        # DKG payloads do not carry -- in which case there is
        # no slot to gate on and the no-board ignored path
        # decides, exactly as without a board.
        obj = _parse_payload(
            payload, {"v", "dealer", "share"} | _CONTEXT_FIELDS)
        if obj is None or not _is_id(obj["dealer"],
                                     self.participants) \
                or obj["dealer"] == complainer \
                or not self._context_matches(obj):
            return None
        return obj["dealer"]

    def _response_complainer(self, dealer, payload):
        obj = _parse_payload(
            payload, {"v", "complainer", "share"}
            | _CONTEXT_FIELDS)
        if obj is None \
                or not _is_id(obj["complainer"], self.participants) \
                or obj["complainer"] == dealer \
                or not self._context_matches(obj):
            return None
        return obj["complainer"]

    def _record_board_complaint(self, complainer, dealer, payload,
                                env_hash):
        # The standing board payload is recorded as the
        # first-seen complaint only when it names this slot's
        # dealer (in this context); a payload naming another
        # dealer was posted into the wrong slot and must not
        # be recorded under a slot whose board entry was
        # never checked.
        if self._complaint_dealer(complainer, payload) == dealer:
            self._record_complaint(complainer, payload, env_hash)

    def _record_board_response(self, dealer, complainer, payload,
                               env_hash):
        if self._response_complainer(dealer, payload) == complainer:
            self._record_response(dealer, payload, env_hash)

    def receive(self, env):
        """Take delivery of one envelope through the inbox.

        Returns {"status": ..., "kind": ..., "sender": ...}
        with status accepted/duplicate/ignored/equivocation
        (plus unposted in bulletin-board mode: a broadcast
        envelope with no matching board entry yet).
        TransportError propagates for anything unverifiable
        (forgery, tampering, replay across tiers/oracle
        sets/epochs/group keys, envelope addressed to another
        operator) and changes no resharing state; the missing
        message is then a phase-deadline matter. A transport
        equivocation is signed evidence: it disqualifies the
        sender as dealer here and is recorded in
        `self.equivocations`."""
        if self._final is not None:
            raise ReshareTransportError("resharing already finalized")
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
        if kind == "reshare_commitment":
            if self._board is not None:
                gated = self._check_board(
                    kind, sender, reshare_commitment_slot(sender),
                    ("reshare_commitment", sender), got["payload"],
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
        elif kind == "reshare_share":
            # Private subshares are never board-posted.
            status = self._record_share(sender, got["payload"])
        elif kind == "reshare_complaint":
            if self._board is not None:
                dealer = self._complaint_dealer(
                    sender, got["payload"])
                if dealer is not None:
                    gated = self._check_board(
                        kind, sender,
                        reshare_complaint_slot(sender, dealer),
                        ("reshare_complaint", sender, dealer),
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
                        reshare_response_slot(sender, complainer),
                        ("reshare_response", sender, complainer),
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
        """Compute (new KeyShare, transcript) from received messages.

        Mirrors the DKG complaint resolution, with the
        resharing reveal bound from the header: false
        complaints disqualify the complainer, unrepaired
        complaints disqualify the dealer, a complaint round
        that would make threshold-1 distinct subshares of
        one dealer public excludes that dealer's delta, and
        fewer than `threshold` qualified dealers aborts with
        the old sharing left in force (no new share is
        issued). On success the new secret share is the old
        share plus the qualified dealers' subshares, the new
        verification point is the old verification point plus
        their commitment evaluations, and the group public
        key is asserted unchanged. An operator that holds no
        valid subshare from a qualified dealer (and did not
        get one repaired) cannot finalize: it raises rather
        than deriving a share that would not verify. The
        caller must delete the old share and switch epochs
        together with the other operators; deletion cannot
        be proven here (see the header)."""
        if not self._response_closed:
            raise ReshareTransportError("close phase 4 before finalize")
        if self._final is not None:
            return self._final
        ids = list(range(1, self.participants + 1))
        disqualified = dict(self._disqualified)
        complaints = [dict(r) for r in self._complaints.values()]

        def disqualify(dealer, reason):
            disqualified.setdefault(dealer, reason)

        # Complaints against a dealer already disqualified on
        # public evidence are moot, as in the DKG; late
        # complaints missed the deadline in this view.
        for record in complaints:
            if record["late"]:
                record["outcome"] = "ignored_late_complaint"
            elif record["dealer"] in self._disqualified:
                record["outcome"] = \
                    "ignored_dealer_already_disqualified"
        # Phase 1: provably false complaints. Each one also
        # makes the complainer's valid subshare public, which
        # counts toward that dealer's reveal bound below.
        revealed = {d: set() for d in ids}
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
                revealed[record["dealer"]].add(record["complainer"])
        # Reveal bound: genuine complaints the dealer repaired
        # with a valid broadcast also make that complainer's
        # subshare public. If the distinct public positions
        # for one dealer reach threshold-1, its zero-constant
        # delta polynomial is reconstructible by anyone, so
        # the contribution is excluded instead. (For
        # threshold 2 that is a single revealed subshare:
        # one point plus the known zero constant fixes the
        # line, so a repaired complaint can never save a
        # dealer there.)
        for dealer in ids:
            if dealer in disqualified:
                continue
            positions = set(revealed[dealer])
            for record in complaints:
                if record["outcome"] is not None \
                        or record["dealer"] != dealer:
                    continue
                broadcast = self._responses.get(
                    (dealer, record["complainer"]))
                if broadcast is not None and self._share_verifies(
                        dealer, record["complainer"], broadcast):
                    positions.add(record["complainer"])
            if len(positions) >= self.threshold - 1:
                disqualify(
                    dealer,
                    "complaint round revealed threshold-1 "
                    "subshares; delta polynomial would be "
                    "reconstructible")
                for record in complaints:
                    if record["outcome"] is None \
                            and record["dealer"] == dealer:
                        record["outcome"] = \
                            "dealer_disqualified_excess_reveals"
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
            raise ReshareTransportError(
                f"resharing aborted: only {len(qualified)} "
                f"qualified dealers (< threshold "
                f"{self.threshold}); a smaller qualified set "
                "could be all-corrupt and know the whole "
                "delta, so the old sharing stays in force; "
                "disqualified: "
                + ", ".join(f"{d} ({disqualified[d]})"
                            for d in ids if d in disqualified))
        # New secret share: old share plus qualified subshares.
        secret = self._old_share._secret_share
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
                raise ReshareTransportError(
                    f"no valid subshare held from qualified "
                    f"dealer {dealer}; this operator cannot "
                    "finalize (missing/invalid subshare was "
                    "not repaired) and must keep using its old "
                    "share until a later epoch succeeds")
            secret = (secret + share) % _N
        # New verification shares, from broadcasts alone: old
        # verification point plus qualified commitment
        # evaluations. Sum commitments per coefficient first
        # (C_j = sum over qualified dealers; C_0 stays the
        # identity, which is the group key not moving), then
        # evaluate that one polynomial of points at each id.
        coeff_points = []
        for j in range(self.threshold):
            point = None
            for dealer in qualified:
                point = frost._point_add(
                    point, self._commitments[dealer][j])
            coeff_points.append(point)
        if coeff_points[0] is not None:
            raise ReshareTransportError(
                "qualified constant-term commitments do not sum "
                "to the identity; the group key would move")
        verification_shares = {}
        for i in ids:
            point = self._old_verification[i]
            for j, c_point in enumerate(coeff_points):
                if c_point is not None:
                    point = frost._point_add(
                        point, frost._point_mul(pow(i, j, _N),
                                                 c_point))
            verification_shares[i] = point
        verification = verification_shares[self.operator_id]
        if frost._point_mul(secret) != verification:
            raise ReshareTransportError(
                "resharing internal check failed for participant "
                f"{self.operator_id}: new secret share does not "
                "match its updated verification point")
        # The group key is the pinned one by construction
        # (every qualified C0 is the identity); assert it on
        # the issued KeyShare rather than trusting that.
        group_point = _lift_x(int.from_bytes(self.group_pubkey, "big"))
        key_share = frost.KeyShare(self.operator_id, secret,
                                   group_point, verification)
        if key_share.group_pubkey != self.group_pubkey:
            raise ReshareTransportError(
                "resharing would change the group public key; "
                "refusing to issue the new share")
        transcript = {
            "threshold": self.threshold,
            "participants": self.participants,
            "operator": self.operator_id,
            "tier": self.tier,
            "oracle_set_id": self.oracle_set_id,
            "epoch": self.epoch,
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
            "group_pubkey": self.group_pubkey.hex(),
            "verification_shares": {
                str(i): _encode_point(verification_shares[i])
                for i in ids},
        }
        self._final = (key_share, transcript)
        # In-process hygiene only (see the header): drop this
        # object's references to the old share, the delta
        # polynomial and received subshares. The caller's old
        # KeyShare and any other copies remain the caller's
        # to delete; deletion cannot be proven here.
        self._old_share = None
        self._coeffs = []
        self._received = {}
        self._received_bad = set()
        return self._final
