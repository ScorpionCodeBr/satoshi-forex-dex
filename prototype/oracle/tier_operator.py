# Per-operator Phase 2 tier state, end to end over transport.
#
# threshold_dlc.py defines the tier construction (key DKG +
# fresh event-nonce DKG per tier, signed announcement, one
# attestation share per signer) but runs every participant in
# one process: a TierEvent object holds all seven key shares
# and all seven nonce shares. dkg_transport.py moved one DKG
# onto per-operator state, and transport.py carries the
# envelopes. This module wires the whole tier lifecycle onto
# that per-operator state, so no object ever holds another
# operator's secret:
#
# 1. Key ceremony (once per tier/key epoch): the tier-key DKG
#    over transport. The resulting key share is long-term and
#    reused across events, as the design intends; the session
#    context binds tier + key epoch.
# 2. Per event: a fresh event-nonce DKG over transport, its
#    session context binding the full event terms and this
#    operator's finalized tier pubkey -- operators whose key
#    ceremonies diverged land in different nonce sessions and
#    cannot silently produce one announcement. Each operator
#    then builds the announcement locally from its own two
#    finalized group keys; identical announcements are the
#    agreement check, and divergent views produce different
#    announcement hashes, hence different signing sessions.
# 3. Announcement signing: FROST over transport envelopes
#    (broadcast nonce commitments, broadcast signature shares),
#    session bound to the announcement hash, signer set and
#    attempt number. Any operator -- signer or not -- can
#    aggregate, per-share verification gives identifiable
#    abort, and the aggregate is checked with
#    threshold_dlc.verify_signed_announcement (including the
#    R-collision refusal) before it is stored. One attempt at
#    a time; a failed attempt is aborted explicitly and retried
#    under a new attempt number with fresh signing nonces, so
#    shares from a dead attempt replay into nothing.
# 4. Attestation: one session per event, bound to the signed
#    announcement's hash, the outcome (step + payout row) and
#    the signer set -- the Lagrange coefficients, and therefore
#    what each share means, are fixed before anyone reveals.
#    A signer reveals exactly one share (TierParticipant burns
#    the nonce share); attestation before the announcement is
#    signed locally is refused without burning. Shares are
#    broadcast, so any operator can aggregate the secret with
#    per-share verification against the DKG transcripts'
#    public verification shares; a coordinator cannot withhold
#    the aggregate, only the relay can withhold envelopes.
# 5. Proactive share resharing (between events only): the
#    finalized tier key's shares are refreshed for an explicit
#    new epoch via reshare_transport.py, bound to an explicit
#    oracle_set_id the caller supplies (one tier operator
#    cannot derive it: it commits both tiers' announcements).
#    The group pubkey does not move; finalize atomically swaps
#    the stored share, verification shares and transcript for
#    the new epoch's and drops the old share reference.
#    Resharing refuses while any event is active -- an event's
#    participant and verification shares capture the key
#    sharing at finalize_event, and its attestation share is
#    computed from the key share itself, so swapping shares
#    mid-event would strand that event in a mixed sharing --
#    and beginning an event refuses while a resharing is open,
#    for the same reason. Epochs are caller-supplied, must
#    increase over every epoch ever begun here, and an aborted
#    or restarted resharing consumes its epoch (retry is a new
#    epoch with fresh delta polynomials); no refresh cadence
#    or other policy is defined here.
# 6. Identity-key rotation (between events only): a
#    roster_rotation.py certificate, verified against the
#    pinned roster at exactly the next roster epoch, swaps
#    the roster this operator pins -- and, when the rotated
#    operator is this one, its identity secret, which the
#    caller supplies and which must match the certificate's
#    new key. Refused before the tier key is finalized
#    (before the ceremony the roster is still a genesis pin
#    to choose, not a chain to extend), while an event is
#    active and while a resharing is open, because every
#    live session binds the roster it began under. The swap
#    is one durable snapshot: genesis roster, the full
#    certificate chain and the roster epoch persist together
#    and are re-verified against each other on load, the
#    state-file header rebinds to the successor roster_id,
#    and a self-rotation re-encrypts the state under the new
#    identity secret, so the retired key no longer opens it.
#    A failed save rolls the whole swap back. Peers must
#    adopt the same chain head together: mixed rosters
#    cross-reject each other's envelopes, a liveness failure,
#    never a split view that signs.
#
# 7. v2 price-round signing (attestation_v2.py rounds, the
#    A10 transport session): FROST over the same envelopes as
#    announcement signing, with the tier key share only --
#    fresh signing nonces, the event nonce never touched.
#    The caller supplies the unsigned round and the pinned
#    oracle_set_id explicitly (one tier operator cannot
#    derive it, as in resharing); before any session opens
#    the operator refuses a pre-signed round, another tier's
#    or set's round, any field set but the v2 writer's
#    (with or without the BRL leg), non-canonical JSON, and
#    the cross-protocol shapes threshold_dlc.sign_tier_message
#    refuses. The round is copied at open, so caller mutation
#    after open changes neither the signed bytes nor the
#    session, which binds tier, key/sharing epoch, tier
#    pubkey, oracle_set_id, the unsigned round's hash, signer
#    set and attempt -- operators handed different rounds,
#    sets or sharings land in different sessions and
#    cross-reject, never co-sign one round by accident. One
#    round session at a time; its session id is durable
#    before any envelope leaves, so an abort or restart
#    consumes that attempt exactly as announcement attempts
#    are consumed (signing nonces are never persisted; retry
#    is a new attempt). Aggregation is per-share verified
#    (identifiable abort), the aggregate must verify under
#    the tier key, and its R must differ from the tier key
#    and from the event nonce active at open -- which is why
#    a round refuses while an event is unfinalized and an
#    event refuses to begin while a round is open. Resharing
#    and identity rotation likewise refuse while a round is
#    open, and a round refuses while a resharing is open.
#    What this does NOT prove: the operator does not fetch
#    feeds or re-derive the price -- the unsigned round is
#    caller-supplied, so independent price verification by
#    each operator, round cadence and who coordinates a
#    round stay outside this module; policy (purpose,
#    stress/breaker readings, freshness) is judged by
#    attestation_v2.validate_round_v2 at the consumer, as
#    before. A past event's nonce is not retained, so the
#    R check covers the tier key and the nonce active at
#    open, not every nonce ever announced.
#
# Bulletin board (bulletin_board.py): the optional
# `board_factory` wires the board into every live
# ceremony/session this operator runs -- the key DKG in
# `__init__`, the event-nonce DKG in `begin_event`, the
# resharing in `begin_reshare`, each announcement-signing
# attempt in `open_announcement_signing` and the
# attestation session in `open_attestation`. The factory
# is a caller callable
# `(roster, session_id) -> BulletinBoard | None`, called
# exactly once per live ceremony/session (signer or
# observer: an observer still needs the board to judge
# what it receives), with the roster pinned at that moment
# (so after a rotation it is asked for the successor
# roster's board) and the session id, which is the board
# context and already binds the announcement hash, signer
# set and attempt (signing) or the announcement hash,
# outcome and signer set (attestation). Returning None
# runs that ceremony/session boardless, with the
# addressed-to-all semantics above; the default
# `board_factory=None` is boardless throughout,
# byte-for-byte the old behavior. A returned board must be
# bound to that roster with context equal to the session
# id -- the binding dkg_transport.py and
# reshare_transport.py already validate -- or the opening
# refuses before anything is consumed: a failed factory
# call in `begin_event` does not consume the event_id, in
# `begin_reshare` it does not consume the epoch, in
# `open_announcement_signing` it does not consume the
# attempt, in `open_attestation` it records no binding and
# burns no nonce share, and in `__init__` it creates no
# state file, so a retry with a fixed factory succeeds.
# Dead and inert reconstructions never ask the factory for
# a board: the key DKG rebuilt on the restore path, a
# restored event's dead nonce DKG, and the inert key-DKG
# rebuild inside `apply_roster_rotation` run no ceremony,
# so they post nothing and judge nothing; `restore` only
# stores the factory for the next live opening. The one
# session that survives a restart is the attestation: its
# board is not persisted, so a restored attestation judges
# boardless until the caller re-opens the same binding
# (`open_attestation` re-issue), which asks the factory
# once to reattach a board and re-posts the identical
# reveal payload idempotently before returning the
# identical envelope; a factory refusal there withholds
# the re-issue and consumes nothing new. The caller
# contract is inherited from the board wiring below: every
# operator must be given the same board view (one shared
# board, or views the caller keeps synced) and the board
# must be synced before envelopes are delivered
# (post-before-delivery). Mixed board/boardless operators
# are a liveness failure, never a safety one: board
# holders reject the boardless operator's unposted
# broadcasts, and its broadcasts are missing at their phase
# deadlines (or, for signing/attestation, at aggregation)
# in every board holder's view. With a board, every
# broadcast round is posted before its envelope is
# delivered and accepted only when it matches the board
# entry, so a split-view sender is caught by every board
# holder: the DKG and resharing rounds (commitments,
# complaints, responses) in their modules, and here the
# announcement-signing rounds (slot
# `sign_commitment:<signer>`, then
# `announcement_share:<signer>`) and the attestation
# reveal (slot `attest_share:<signer>`), the integer
# signer id validated so slot names cannot collide or be
# separator-injected, and the session context keeping
# attempts, events, outcomes and signer sets apart. Only
# material already broadcast in plaintext to all operators
# is posted -- the public signing nonce commitments, the
# FROST announcement signature share and the attestation
# share z, whose reveal to all is the protocol step itself
# (below threshold it completes nothing; at threshold,
# aggregating the secret is the design) -- so posting the
# payload is the same disclosure as the envelope, never a
# wider one; the private share rounds (DKG/resharing
# shares, key and nonce shares) are never posted, and
# neither are rotation certificates. Acceptance mirrors
# the DKG: a missing entry is unposted and not recorded
# (missing at aggregation), another author's entry poisons
# the squatter and the envelope is ignored, and a divergent
# envelope is equivocation -- the sender is poisoned, the
# board payload is recorded as first-seen through the
# unchanged record path, and aggregation refuses. A
# conflicting pre-post aborts that one broadcast (own
# signature is equivocation evidence, another author's is
# squatting; the rest of the round is unaffected) with the
# same state consumption as the DKG commitment broadcast:
# the signing attempt / share / attestation binding stays
# consumed or burned, so a squatted attestation reveal is
# a liveness failure of that event, never a second reveal.
#
# Persistence (operator_state.py): with `state_path` set, the
# operator's one-shot state -- key share, used event ids and
# signing attempts, the finalized event nonce share and
# announcement, and the burned attestation binding with the
# exact envelope revealed -- is encrypted at rest under the
# identity secret and saved atomically (fsync before return)
# BEFORE the reveal it burns leaves the process. A restarted
# operator (`TierOperator.restore`) therefore cannot re-run a
# used event, reuse a signing attempt, or reveal a second
# attestation outcome under one event nonce; re-opening the
# same attestation binding re-issues the identical envelope.
# What is deliberately NOT persisted: unfinished DKG state,
# open announcement-signing nonces and an unfinished
# resharing (a restart kills that ceremony/attempt/refresh;
# retry under a fresh epoch/attempt with fresh nonces/delta
# polynomials, never resume -- for a resharing the old
# sharing stays in force and only the consumed epoch number
# is durable, recorded before any resharing envelope can
# leave, so the dead epoch can never be reused), and received
# envelopes (peers re-deliver broadcasts into fresh inboxes).
# A completed resharing persists as the new share,
# verification shares, transcript and sharing epoch together
# in one snapshot, so a restart restores exactly one sharing,
# never a mix; a snapshot whose sharing epoch, used epochs
# and transcript disagree fails to load. One live operator
# per state file is enforced by a lifetime flock; `close()`
# releases it and is terminal for the object.
#
# Conflicting protocol payloads from one signer inside a
# signing/attestation session (two different commitments, two
# different shares, a payload that disagrees with the session
# it was signed into, transport equivocation) poison that
# session with the sender named: aggregation refuses instead
# of picking a winner. That is a liveness failure the sender
# could equally cause by silence, never a safety one.
#
# Honest limits: still no carrier -- envelopes are returned to
# the caller for a relay that does not exist yet, phase closes
# are local deadlines, and broadcast remains addressed-to-all,
# not Byzantine agreement, except for the broadcast rounds a
# supplied board covers -- DKG, resharing,
# announcement-signing and attestation (all inherited from
# transport.py / dkg_transport.py, including absence being
# unprovable and Joint-Feldman selective-abort bias).
# The board itself is a one-process emulation: the caller
# syncs every operator's board view before delivering
# envelopes, withholding an entry stays possible as absence
# at the phase deadline (or at aggregation, for
# signing/attestation, which have no phase deadlines here),
# a forked board is detectable only by comparing snapshots
# between operators, and a real replicated board run by
# mutually distrusting operators is a post-v1.0 deployment
# limit (bulletin_board.py states those limits). Without a
# board, announcement-signing and attestation broadcasts stay
# addressed-to-all, so a split view there is caught only by
# an operator who receives both versions (and then poisons
# its session); with a board, a squatted signing slot kills
# that attempt (retry under a new attempt) and a squatted
# attestation slot kills that event's reveal for the
# squatted signer, whose binding stays burned.
# Without `state_path` the operator is in-memory only and a
# restart breaks the one-shot discipline; with it,
# persistence is prototype-grade (see operator_state.py:
# snapshot rollback to a backup copy
# revives unburned state -- including a pre-rotation roster
# and state encrypted under the retired identity key -- and
# needs an external anchor in real deployment). The stress
# tier remains a booking rule, not an L1 lock. Identity-key
# rotation inherits roster_rotation.py's limits: a
# compromised old key can rotate onto an attacker key
# (continuity, not legitimacy), a lost old key cannot rotate
# and no revocation path is defined, membership changes are
# refused, and certificate delivery to all operators is
# addressed-to-all, not agreement on the chain head.
# Resharing inherits
# reshare_transport.py's limits: old-share deletion cannot be
# proven (finalize drops this object's reference; backups and
# snapshot rollback copies are outside its reach), operators
# must switch epochs together -- a threshold set mixing old
# and new shares fails to sign/attest rather than producing
# a wrong key, which is a liveness failure, and no routine
# resharing reunifies a mixed set (the two sharings pin
# different verification shares, so their sessions differ and
# cross-reject) -- and suspected compromise, like a partial
# switch, still needs an emergency re-DKG / tier-key
# rotation, never a routine resharing.
#
# Test only. No mainnet keys, no real funds, no real value.

import copy
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import attestation_v2  # noqa: E402
import oracle as oracle_mod  # noqa: E402

from . import (bulletin_board, dkg_transport, frost,
               operator_state, reshare_transport,
               roster_rotation, threshold_dlc as td, transport)
from .bip340 import _N, _lift_x, pubkey_from_secret

PHASE_SIGN_COMMITMENT = 1
PHASE_ANNOUNCEMENT_SHARE = 2
PHASE_ATTEST_SHARE = 1
PHASE_ROUND_COMMITMENT = 1
PHASE_ROUND_SHARE = 2


class TierOperatorError(Exception):
    pass


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode()


def _check_board_factory(board_factory):
    if board_factory is not None and not callable(board_factory):
        raise TierOperatorError(
            "board_factory must be a callable "
            "(roster, session_id) -> BulletinBoard | None, "
            "or None for boardless ceremonies")
    return board_factory


def _board_from_factory(board_factory, roster, session):
    """Ask the caller's factory for one live ceremony's board.

    None (no factory, or the factory returning None) runs the
    ceremony boardless. A factory that raises, returns a
    non-board, or returns a board bound to another roster or
    context is refused as TierOperatorError before the
    ceremony records anything, so the caller can fix the
    factory and retry the same event_id/epoch/state path.
    The factory's own exception is wrapped, not masked: it
    stays chained as __cause__ for the caller to inspect.
    """
    if board_factory is None:
        return None
    try:
        board = board_factory(roster, session)
    except Exception as exc:
        raise TierOperatorError(
            f"board_factory raised {type(exc).__name__}: {exc}"
        ) from exc
    if board is None:
        return None
    board_roster = getattr(board, "roster", None)
    if not isinstance(board, bulletin_board.BulletinBoard) \
            or getattr(board_roster, "roster_id", None) \
            != roster.roster_id \
            or getattr(board, "context", None) != session:
        raise TierOperatorError(
            "board_factory must return None or a bulletin "
            "board bound to this roster and session (board "
            "context is the session id)")
    return board


# A restored attestation session whose board has not been
# re-asked for yet: distinct from None, which means the
# factory was asked and the session runs boardless. The
# board is never persisted (like every ceremony board), so
# restore leaves this sentinel and the first re-open of the
# same binding asks the factory once to reattach one.
_BOARD_UNASKED = object()


def _slot_id(value):
    # Roster ids are ints 1..participants by construction;
    # refusing anything else keeps a slot name an unambiguous
    # encoding of the signer it binds (no separator injection
    # through a string id, no bool aliasing 1), mirroring
    # dkg_transport._slot_id.
    if not isinstance(value, int) or isinstance(value, bool) \
            or value < 1:
        raise TierOperatorError(
            f"bulletin-board slot id is not a roster id: {value!r}")
    return value


def sign_commitment_slot(signer):
    """Write-once bulletin-board slot for one signer's
    announcement-signing nonce commitment.

    The board context is the signing session, which already
    binds roster, announcement hash, signer set and attempt,
    so the slot only names the round and the signer whose
    identity key must sign it; it cannot collide with the
    announcement-share or attestation slots, or with another
    attempt's, event's or signer set's board.
    """
    return f"sign_commitment:{_slot_id(signer)}"


def announcement_share_slot(signer):
    """Write-once bulletin-board slot for one signer's
    announcement signature share (same board context as
    `sign_commitment_slot`; the round prefix keeps the two
    signing rounds apart)."""
    return f"announcement_share:{_slot_id(signer)}"


def attest_share_slot(signer):
    """Write-once bulletin-board slot for one signer's
    attestation share reveal.

    The board context is the attestation session, which
    already binds roster, announcement hash, outcome (step
    + payout row) and signer set, so one signer holds
    exactly one standing reveal per event outcome.
    """
    return f"attest_share:{_slot_id(signer)}"


def round_commitment_slot(signer):
    """Write-once bulletin-board slot for one signer's v2
    round-signing nonce commitment (board context is the
    round session, binding round hash, signer set and
    attempt)."""
    return f"round_commitment:{_slot_id(signer)}"


def round_share_slot(signer):
    """Write-once bulletin-board slot for one signer's v2
    round signature share (same board context as
    `round_commitment_slot`)."""
    return f"round_share:{_slot_id(signer)}"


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


def _decode_verification_shares(transcript, own_share):
    encoded = transcript.get("verification_shares")
    if not isinstance(encoded, dict) \
            or set(encoded) != {str(i) for i in
                                range(1, td.PARTICIPANTS + 1)}:
        raise TierOperatorError(
            "DKG transcript carries no complete verification-share set")
    shares = {}
    for i in range(1, td.PARTICIPANTS + 1):
        try:
            point = dkg_transport._decode_point(encoded[str(i)])
        except ValueError:
            point = None
        if point is None:
            raise TierOperatorError(
                f"verification share for operator {i} is not a point")
        shares[i] = point
    if shares[own_share.identifier] != own_share.verification_share:
        raise TierOperatorError(
            "transcript verification share for self does not match "
            "the finalized share")
    return shares


def _share_snapshot(share):
    if share is None:
        return None
    return {
        # A burned event nonce share has secret 0 in memory
        # (destroyed at reveal); it is stored as None, never
        # as a usable scalar, and restores as destroyed.
        "secret_share": (None if share._secret_share == 0 else
                         dkg_transport._encode_scalar(
                             share._secret_share)),
        "group_pubkey": share.group_pubkey.hex(),
        "verification_share": dkg_transport._encode_point(
            share.verification_share),
    }


def _share_from_snapshot(saved, operator_id):
    if not isinstance(saved, dict) or not {
            "secret_share", "group_pubkey",
            "verification_share"} <= set(saved) <= {
            "secret_share", "group_pubkey",
            "verification_share", "transcript"}:
        raise TierOperatorError("saved share shape invalid")
    try:
        group_point = _lift_x(int.from_bytes(
            bytes.fromhex(saved["group_pubkey"]), "big")) \
            if isinstance(saved["group_pubkey"], str) \
            and len(saved["group_pubkey"]) == 64 else None
        verification = dkg_transport._decode_point(
            saved["verification_share"])
        secret = (0 if saved["secret_share"] is None else
                  dkg_transport._decode_scalar(
                      saved["secret_share"]))
    except (ValueError, TypeError):
        group_point = verification = None
        secret = -1
    if group_point is None or verification is None \
            or not 0 <= secret < _N \
            or (secret and frost._point_mul(secret) != verification):
        raise TierOperatorError(
            "saved share does not match its verification share")
    return frost.KeyShare(operator_id, secret, group_point,
                          verification)


def _transcript_snapshot(transcript):
    if transcript is None:
        return None
    # JSON round-trip normalizes int dict keys (disqualified)
    # to the strings the state file will carry.
    return json.loads(_canonical(transcript).decode())


def _transcript_from_snapshot(saved):
    if not isinstance(saved, dict):
        raise TierOperatorError("saved transcript invalid")
    transcript = copy.deepcopy(saved)
    disqualified = transcript.get("disqualified")
    if isinstance(disqualified, dict):
        transcript["disqualified"] = {
            int(k) if str(k).isdigit() else k: v
            for k, v in disqualified.items()}
    return transcript


def _roster_from_snapshot(snapshot, field="roster"):
    if not isinstance(snapshot, dict) \
            or not isinstance(snapshot.get(field), dict):
        raise TierOperatorError(f"state snapshot has no {field}")
    try:
        pubkeys = {int(k): bytes.fromhex(v)
                   for k, v in snapshot[field].items()}
        return transport.Roster(pubkeys)
    except (ValueError, TypeError, transport.TransportError) as exc:
        raise TierOperatorError(
            f"state snapshot {field} invalid: {exc}") from None


class _Channel:
    """One session's sender + inbox pair for this operator."""

    def __init__(self, operator, purpose, context):
        self.session = transport.session_id(
            operator.roster, purpose, context)
        self.sender = transport.Sender(
            operator.roster, self.session, operator.operator_id,
            operator._identity_secret)
        self.inbox = transport.Inbox(
            operator.roster, self.session, operator.operator_id,
            operator._identity_secret)


class TierOperator:
    """One operator's state for one tier (normal or stress).

    Holds only its own identity secret, its own tier-key share
    (after the key ceremony) and, per event, its own event
    nonce share. Everything else arrives as transport
    envelopes through `receive`, which routes by session:
    key DKG, resharing, event-nonce DKG, announcement
    signing, or attestation. An envelope for any other
    session -- another tier, event, attempt or roster -- is
    refused, so replay
    across those boundaries fails here even before the
    transport's own session check.

    `board_factory` optionally wires a bulletin board into
    the live ceremonies/sessions (key DKG here, event-nonce
    DKG in `begin_event`, resharing in `begin_reshare`,
    announcement signing in `open_announcement_signing`,
    attestation in `open_attestation`): a callable
    `(roster, session_id) -> BulletinBoard | None`, called
    exactly once per live ceremony/session with the roster
    pinned at that moment. Returning None runs that
    ceremony/session boardless; the caller must give every
    operator the same board view and sync it before
    delivering envelopes, or board holders reject the
    unposted broadcasts (a liveness failure). See the
    module header for the full contract.
    """

    def __init__(self, roster, operator_id, identity_secret, tier,
                 *, key_epoch=1, key_coeffs=None, state_path=None,
                 board_factory=None,
                 _snapshot=None, _state_file=None):
        if tier not in td.TIER_THRESHOLDS:
            raise TierOperatorError(f"unknown tier {tier!r}")
        if sorted(roster.pubkeys) != list(
                range(1, td.PARTICIPANTS + 1)):
            raise TierOperatorError(
                f"roster ids must be exactly 1..{td.PARTICIPANTS}")
        if operator_id not in roster:
            raise TierOperatorError("operator is not in the roster")
        if not isinstance(key_epoch, int) \
                or isinstance(key_epoch, bool) or key_epoch < 1:
            raise TierOperatorError("key_epoch must be a positive int")
        self._board_factory = _check_board_factory(board_factory)
        self.roster = roster
        self._genesis_roster = roster
        self._roster_epoch = 0
        self._roster_chain = []
        self.operator_id = operator_id
        self.tier = tier
        self.threshold = td.TIER_THRESHOLDS[tier]
        self.key_epoch = key_epoch
        self._identity_secret = bytes(identity_secret)
        key_session = transport.session_id(
            roster, "tier-key-dkg",
            _canonical({"tier": tier, "key_epoch": key_epoch}))
        # On the restore path the rebuilt key DKG is dead (its
        # ceremony state was not persisted), so the factory is
        # not asked for a board it would never post to; it is
        # only stored for the next live ceremony. A live key
        # ceremony asks exactly once, and a factory refusal
        # here precedes state-file creation below, so no state
        # file (or lock) is created for a ceremony that never
        # began.
        board = (None if _snapshot is not None else
                 _board_from_factory(self._board_factory, roster,
                                     key_session))
        self._key_dkg = dkg_transport.DkgOperator(
            roster, key_session, operator_id, identity_secret,
            self.threshold, coeffs=key_coeffs, board=board)
        self._key_share = None
        self._key_transcript = None
        self._key_verification = None
        self._reshare = None
        self._sharing_epoch = 0
        self._used_reshare_epochs = set()
        self._event = None
        self._used_event_ids = set()
        self._round_signing = None
        self._used_round_sessions = set()
        self.equivocations = []
        self._closed = False
        self._generation = 0
        self._key_ceremony_dead = False
        self._state_file = _state_file
        if state_path is not None and self._state_file is None:
            self._state_file = operator_state.StateFile(
                state_path, identity_secret, header={
                    "roster_id": roster.roster_id,
                    "operator_id": operator_id, "tier": tier,
                    "key_epoch": key_epoch})
        if self._state_file is not None:
            try:
                if _snapshot is None:
                    if self._state_file.exists:
                        raise TierOperatorError(
                            "state file already exists; use "
                            "TierOperator.restore so burned "
                            "one-shot state is not resurrected")
                    self._save()
                else:
                    self._apply_snapshot(_snapshot)
            except BaseException:
                self._state_file.close()
                self._state_file = None
                raise
        elif _snapshot is not None:
            raise TierOperatorError(
                "snapshot restore requires a state file")

    @classmethod
    def restore(cls, state_path, identity_secret, *,
                board_factory=None):
        """Restart an operator from its encrypted state file.

        The identity secret is supplied by the caller and never
        stored; it must match the roster key in the snapshot.
        Sessions whose secret state was not persisted (an
        unfinished key/event DKG, an open signing attempt) come
        back dead, not resumed; everything burned stays burned.
        `board_factory` is stored for the next live opening
        (`begin_event` / `begin_reshare` /
        `open_announcement_signing` / `open_attestation`); the
        dead ceremonies rebuilt here never ask it for a
        board, and a restored attestation asks it only when
        its binding is re-opened.
        """
        _check_board_factory(board_factory)
        header = operator_state.read_header(state_path)
        state_file = operator_state.StateFile(
            state_path, identity_secret, header=header)
        try:
            snapshot = state_file.load()
            roster = _roster_from_snapshot(snapshot)
            if roster.roster_id != header["roster_id"]:
                raise TierOperatorError(
                    "snapshot roster does not match the state "
                    "file header")
            return cls(roster, header["operator_id"],
                       identity_secret, header["tier"],
                       key_epoch=header["key_epoch"],
                       state_path=state_path,
                       board_factory=board_factory,
                       _snapshot=snapshot, _state_file=state_file)
        except BaseException:
            state_file.close()
            raise

    def close(self):
        """Release the state-file lock. Terminal: a closed
        operator reveals nothing further, so the lock cannot be
        handed to a restored operator while this object could
        still act. Simulates process exit for restart tests."""
        self._closed = True
        if self._state_file is not None:
            self._state_file.close()

    def _require_open(self):
        if self._closed:
            raise TierOperatorError("operator is closed")

    # -- persistence --------------------------------------------------

    def _save(self):
        """Durably persist the snapshot before any reveal it
        burns. No-op for an in-memory operator."""
        if self._state_file is None:
            return
        self._require_open()
        self._generation += 1
        try:
            self._state_file.save(self._snapshot())
        except BaseException:
            self._generation -= 1
            raise

    def _snapshot(self):
        event = None
        if self._event is not None:
            e = self._event
            attestation = None
            if e["attestation"] is not None:
                a = e["attestation"]
                attestation = {
                    "step": a["step"], "user_sats": a["user_sats"],
                    "hp_sats": a["hp_sats"],
                    "signer_ids": list(a["signer_ids"]),
                    "own_z": (None if a["own_z"] is None else
                              dkg_transport._encode_scalar(
                                  a["own_z"])),
                    "own_envelope": copy.deepcopy(
                        a["own_envelope"]),
                    "secret": e["attestation_secret"],
                }
            event = {
                "terms": copy.deepcopy(e["terms"]),
                "stage": ("finalized" if e["announcement"]
                          is not None else "nonce_dkg"),
                "nonce_share": _share_snapshot(e["nonce_share"]),
                "nonce_transcript": _transcript_snapshot(
                    e["nonce_transcript"]),
                "announcement": copy.deepcopy(e["announcement"]),
                "announcement_hash": e["announcement_hash"],
                "used_attempts": sorted(e["used_attempts"]),
                "signed_announcement": copy.deepcopy(
                    e["signed_announcement"]),
                "attestation": attestation,
            }
        return {
            "v": 1, "generation": self._generation,
            "roster": {str(i): pub.hex() for i, pub in
                       sorted(self.roster.pubkeys.items())},
            "genesis_roster": {
                str(i): pub.hex() for i, pub in
                sorted(self._genesis_roster.pubkeys.items())},
            "roster_epoch": self._roster_epoch,
            "roster_chain": copy.deepcopy(self._roster_chain),
            "operator_id": self.operator_id, "tier": self.tier,
            "key_epoch": self.key_epoch,
            "key": (None if self._key_share is None else {
                **_share_snapshot(self._key_share),
                "transcript": _transcript_snapshot(
                    self._key_transcript)}),
            "used_event_ids": sorted(self._used_event_ids),
            "used_round_sessions": sorted(
                self._used_round_sessions),
            "sharing_epoch": self._sharing_epoch,
            "used_reshare_epochs": sorted(
                self._used_reshare_epochs),
            "event": event,
        }

    def _apply_snapshot(self, snap):
        # Snapshots written before resharing integration carry
        # no sharing-epoch fields; they restore as the original
        # DKG sharing (epoch 0, no epoch used). Snapshots
        # written before roster-rotation integration carry no
        # genesis/epoch/chain fields; they restore with the
        # stored roster as genesis at epoch 0. A snapshot with
        # only some of a group of fields is malformed, not
        # legacy.
        base = {"v", "generation", "roster", "operator_id",
                "tier", "key_epoch", "key", "used_event_ids",
                "event"}
        resharing = {"sharing_epoch", "used_reshare_epochs"}
        rotation = {"genesis_roster", "roster_epoch",
                    "roster_chain"}
        rounds = {"used_round_sessions"}
        shapes = tuple(shape | extra for shape in (
            base, base | resharing, base | rotation,
            base | resharing | rotation)
            for extra in (set(), rounds))
        if not isinstance(snap, dict) \
                or set(snap) not in shapes or snap["v"] != 1:
            raise TierOperatorError("state snapshot shape invalid")
        legacy = "sharing_epoch" not in snap
        legacy_roster = "roster_chain" not in snap
        if snap["operator_id"] != self.operator_id \
                or snap["tier"] != self.tier \
                or snap["key_epoch"] != self.key_epoch \
                or snap["roster"] != {
                    str(i): pub.hex() for i, pub in
                    sorted(self.roster.pubkeys.items())}:
            raise TierOperatorError(
                "state snapshot identity does not match this "
                "operator")
        if not isinstance(snap["generation"], int) \
                or isinstance(snap["generation"], bool) \
                or snap["generation"] < 1:
            raise TierOperatorError("state generation invalid")
        self._generation = snap["generation"]
        if legacy_roster:
            self._genesis_roster = self.roster
            self._roster_epoch = 0
            self._roster_chain = []
        else:
            genesis = _roster_from_snapshot(snap, "genesis_roster")
            epoch = snap["roster_epoch"]
            chain = snap["roster_chain"]
            if sorted(genesis.pubkeys) != list(
                    range(1, td.PARTICIPANTS + 1)) \
                    or not isinstance(epoch, int) \
                    or isinstance(epoch, bool) \
                    or not isinstance(chain, list) \
                    or epoch != len(chain):
                raise TierOperatorError(
                    "saved roster epoch / chain invalid")
            try:
                head = roster_rotation.verify_rotation_chain(
                    genesis, copy.deepcopy(chain))
            except roster_rotation.RosterRotationError as exc:
                raise TierOperatorError(
                    f"saved roster chain does not verify: {exc}"
                ) from None
            if head.roster_id != self.roster.roster_id:
                raise TierOperatorError(
                    "saved roster chain head does not match the "
                    "saved roster")
            self._genesis_roster = genesis
            self._roster_epoch = epoch
            self._roster_chain = copy.deepcopy(chain)
        used = snap["used_event_ids"]
        if not isinstance(used, list) or any(
                not isinstance(x, str) or not x for x in used) \
                or len(set(used)) != len(used):
            raise TierOperatorError("used event ids invalid")
        self._used_event_ids = set(used)
        # Snapshots written before round signing carry no used
        # round sessions; they restore with none consumed.
        used_rounds = snap.get("used_round_sessions", [])
        if not isinstance(used_rounds, list) or any(
                not isinstance(x, str) or len(x) != 64 or any(
                    c not in "0123456789abcdef" for c in x)
                for x in used_rounds) \
                or used_rounds != sorted(set(used_rounds)):
            raise TierOperatorError(
                "saved used round sessions invalid")
        self._used_round_sessions = set(used_rounds)
        sharing_epoch = 0 if legacy else snap["sharing_epoch"]
        used_epochs = [] if legacy else snap["used_reshare_epochs"]
        if not isinstance(sharing_epoch, int) \
                or isinstance(sharing_epoch, bool) \
                or not 0 <= sharing_epoch <= 0x7FFFFFFF \
                or not isinstance(used_epochs, list) or any(
                    not isinstance(e, int) or isinstance(e, bool)
                    or not 1 <= e <= 0x7FFFFFFF
                    for e in used_epochs) \
                or used_epochs != sorted(set(used_epochs)) \
                or (sharing_epoch
                    and sharing_epoch not in used_epochs):
            raise TierOperatorError(
                "saved sharing epoch / used resharing epochs "
                "invalid")
        self._sharing_epoch = sharing_epoch
        self._used_reshare_epochs = set(used_epochs)
        if snap["key"] is None:
            if sharing_epoch or used_epochs:
                raise TierOperatorError(
                    "saved resharing epochs without a finalized "
                    "tier key")
            # The key ceremony may already have broadcast under
            # this epoch; its DKG state was not persisted, so
            # the epoch is dead rather than resumable.
            self._key_ceremony_dead = True
        else:
            share = _share_from_snapshot(
                snap["key"], self.operator_id)
            transcript = _transcript_from_snapshot(
                snap["key"].get("transcript"))
            if transcript.get("group_pubkey") != \
                    share.group_pubkey.hex() \
                    or transcript.get("threshold") != self.threshold \
                    or transcript.get("participants") != \
                    td.PARTICIPANTS \
                    or transcript.get("operator") != self.operator_id:
                raise TierOperatorError(
                    "key transcript group key mismatch")
            if sharing_epoch:
                # The stored transcript must be that epoch's
                # resharing transcript for this tier; anything
                # else would restore a share under a sharing
                # epoch its verification shares do not describe.
                oracle_set_id = transcript.get("oracle_set_id")
                if transcript.get("epoch") != sharing_epoch \
                        or transcript.get("tier") != self.tier \
                        or not isinstance(oracle_set_id, str) \
                        or len(oracle_set_id) != 64 or any(
                            c not in "0123456789abcdef"
                            for c in oracle_set_id):
                    raise TierOperatorError(
                        "saved sharing epoch does not match the "
                        "key transcript")
            elif "epoch" in transcript \
                    or "oracle_set_id" in transcript:
                raise TierOperatorError(
                    "saved key transcript is a resharing "
                    "transcript but the sharing epoch is 0")
            self._key_verification = _decode_verification_shares(
                transcript, share)
            self._key_share = share
            self._key_transcript = transcript
        if snap["event"] is not None:
            self._event = self._event_from_snapshot(snap["event"])

    def _event_from_snapshot(self, saved):
        if not isinstance(saved, dict) or set(saved) != {
                "terms", "stage", "nonce_share",
                "nonce_transcript", "announcement",
                "announcement_hash", "used_attempts",
                "signed_announcement", "attestation"}:
            raise TierOperatorError("saved event shape invalid")
        terms = saved["terms"]
        # Legacy terms carry no leverage_class (2x) and no
        # grid_version (v1); a 1.5x and/or grid-v2 event names
        # what it is, and nothing else may ride along. A present
        # grid_version is plain int 2 only (the writer never
        # emits an explicit 1).
        _base = {"tier", "key_epoch", "oracle_pubkey", "event_id",
                 "vault_id", "currency", "maturity", "announced_at"}
        if not isinstance(terms, dict) or set(terms) not in (
                _base, _base | {"leverage_class"},
                _base | {"grid_version"},
                _base | {"leverage_class", "grid_version"}) \
                or terms.get("leverage_class", "2x") not in td.GRIDS \
                or ("grid_version" in terms
                    and not (type(terms["grid_version"]) is int
                             and terms["grid_version"] == 2)) \
                or terms["tier"] != self.tier \
                or terms["key_epoch"] != self.key_epoch \
                or self._key_share is None \
                or terms["oracle_pubkey"] != self.tier_pubkey \
                or terms["event_id"] not in self._used_event_ids:
            raise TierOperatorError("saved event terms invalid")
        attempts = saved["used_attempts"]
        if not isinstance(attempts, list) or any(
                not isinstance(a, int) or isinstance(a, bool)
                or a < 1 for a in attempts) \
                or len(set(attempts)) != len(attempts):
            raise TierOperatorError("used attempts invalid")
        nonce_session = transport.session_id(
            self.roster, "event-nonce-dkg", _canonical(terms))
        event = {
            "terms": copy.deepcopy(terms),
            # Dead reconstruction: no board is asked for, as
            # this nonce DKG will never run again.
            "nonce_dkg": dkg_transport.DkgOperator(
                self.roster, nonce_session, self.operator_id,
                self._identity_secret, self.threshold),
            "dkg_dead": True,
            "nonce_share": None, "nonce_transcript": None,
            "announcement": None, "announcement_hash": None,
            "participant": None, "verification_shares": None,
            "signing": None, "used_attempts": set(attempts),
            "signed_announcement": None, "attestation": None,
            "attestation_secret": None,
        }
        if saved["stage"] == "nonce_dkg":
            if saved["nonce_share"] is not None \
                    or saved["announcement"] is not None \
                    or saved["signed_announcement"] is not None \
                    or saved["attestation"] is not None \
                    or attempts:
                raise TierOperatorError(
                    "unfinalized saved event carries finalized "
                    "state")
            return event
        if saved["stage"] != "finalized":
            raise TierOperatorError("saved event stage invalid")
        share = _share_from_snapshot(
            saved["nonce_share"], self.operator_id)
        transcript = _transcript_from_snapshot(
            saved["nonce_transcript"])
        if transcript.get("group_pubkey") != \
                share.group_pubkey.hex():
            raise TierOperatorError(
                "nonce transcript group key mismatch")
        nonce_verification = _decode_verification_shares(
            transcript, share)
        announcement = saved["announcement"]
        if td.verify_announcement(announcement) \
                or announcement["oracle_pubkey"] != \
                self.tier_pubkey \
                or announcement["nonce_pubkey"] != \
                td._even_compressed(share.group_pubkey) \
                or announcement["event_id"] != terms["event_id"] \
                or announcement["vault_id"] != terms["vault_id"]:
            raise TierOperatorError(
                "saved announcement does not match saved shares")
        announcement_hash = hashlib.sha256(
            td.announcement_signing_bytes(announcement)).hexdigest()
        if saved["announcement_hash"] != announcement_hash:
            raise TierOperatorError("saved announcement hash wrong")
        signed = saved["signed_announcement"]
        if signed is not None and (
                td.verify_signed_announcement(signed)
                or signed["announcement"] != announcement):
            raise TierOperatorError(
                "saved signed announcement does not verify")
        participant = td.TierParticipant(
            self.tier, self._key_share, share)
        event.update({
            "nonce_share": share, "nonce_transcript": transcript,
            "announcement": copy.deepcopy(announcement),
            "announcement_hash": announcement_hash,
            "participant": participant,
            "verification_shares": {
                i: (self._key_verification[i],
                    nonce_verification[i])
                for i in range(1, td.PARTICIPANTS + 1)},
            "signed_announcement": copy.deepcopy(signed),
        })
        saved_att = saved["attestation"]
        if saved_att is not None:
            event["attestation"] = self._attestation_from_snapshot(
                event, saved_att)
            event["attestation_secret"] = saved_att["secret"]
            if self.operator_id in saved_att["signer_ids"]:
                # The burn survives the restart; the nonce
                # secret itself is destroyed, as in-process.
                participant._burned = True
                share._secret_share = 0
            if event["attestation_secret"] is not None and not \
                    td.verify_attestation(
                        announcement,
                        event["attestation_secret"],
                        step=saved_att["step"],
                        user_sats=saved_att["user_sats"],
                        hp_sats=saved_att["hp_sats"]):
                raise TierOperatorError(
                    "saved attestation secret does not verify")
        return event

    def _attestation_from_snapshot(self, event, saved):
        if not isinstance(saved, dict) or set(saved) != {
                "step", "user_sats", "hp_sats", "signer_ids",
                "own_z", "own_envelope", "secret"} \
                or event["signed_announcement"] is None:
            raise TierOperatorError("saved attestation invalid")
        signer_ids = self._validate_signer_ids(saved["signer_ids"])
        try:
            td._outcome_message(event["announcement"],
                                saved["step"], saved["user_sats"],
                                saved["hp_sats"])
        except td.ThresholdDlcError as exc:
            raise TierOperatorError(str(exc)) from None
        channel = _Channel(self, "attestation", _canonical({
            "announcement_hash": event["announcement_hash"],
            "step": saved["step"], "user_sats": saved["user_sats"],
            "hp_sats": saved["hp_sats"],
            "signer_ids": signer_ids}))
        own_z = own_envelope = None
        shares = {}
        if self.operator_id in signer_ids:
            try:
                own_z = dkg_transport._decode_scalar(saved["own_z"])
            except (ValueError, TypeError):
                own_z = None
            own_envelope = saved["own_envelope"]
            if own_z is None or not 1 <= own_z < _N \
                    or not isinstance(own_envelope, dict) \
                    or own_envelope.get("session") != channel.session \
                    or own_envelope.get("sender") != \
                    self.operator_id \
                    or own_envelope.get("kind") != "attest_share":
                raise TierOperatorError(
                    "saved attestation reveal invalid")
            shares[self.operator_id] = own_z
        elif saved["own_z"] is not None \
                or saved["own_envelope"] is not None:
            raise TierOperatorError(
                "observer attestation carries a reveal")
        return {
            "channel": channel, "signer_ids": signer_ids,
            "step": saved["step"], "user_sats": saved["user_sats"],
            "hp_sats": saved["hp_sats"], "shares": shares,
            "poisoned": {}, "own_z": own_z,
            "own_envelope": copy.deepcopy(own_envelope),
            # The board is not persisted; restore never asks
            # the factory. The first re-open of this binding
            # asks once to reattach one (see open_attestation).
            "board": _BOARD_UNASKED,
        }

    # -- key ceremony (once per tier/key epoch) --------------------

    def _require_key_ceremony(self):
        self._require_open()
        if self._key_share is not None:
            raise TierOperatorError(
                "tier key already finalized for this epoch; "
                "refusing to re-run its ceremony")
        if self._key_ceremony_dead:
            raise TierOperatorError(
                "key ceremony state was not persisted across "
                "the restart; this epoch is dead -- start a "
                "new key epoch instead of resuming it")

    def key_broadcast_commitment(self, **hooks):
        self._require_key_ceremony()
        return self._key_dkg.broadcast_commitment(**hooks)

    def key_close_commitment_phase(self):
        self._require_key_ceremony()
        self._key_dkg.close_commitment_phase()

    def key_send_shares(self, **hooks):
        self._require_key_ceremony()
        return self._key_dkg.send_shares(**hooks)

    def key_close_share_phase(self, **hooks):
        self._require_key_ceremony()
        return self._key_dkg.close_share_phase(**hooks)

    def key_close_complaint_phase(self):
        self._require_key_ceremony()
        self._key_dkg.close_complaint_phase()

    def key_respond_to_complaints(self, **hooks):
        self._require_key_ceremony()
        return self._key_dkg.respond_to_complaints(**hooks)

    def key_close_response_phase(self):
        self._require_key_ceremony()
        self._key_dkg.close_response_phase()

    def finalize_key(self):
        """Finalize the tier-key DKG; returns the transcript.
        The key share is then reused for every event this
        operator serves under this key epoch."""
        self._require_open()
        if self._key_share is not None:
            return copy.deepcopy(self._key_transcript)
        if self._key_ceremony_dead:
            raise TierOperatorError(
                "key ceremony state was not persisted across "
                "the restart; this epoch is dead")
        share, transcript = self._key_dkg.finalize()
        self._key_verification = _decode_verification_shares(
            transcript, share)
        self._key_share = share
        self._key_transcript = transcript
        try:
            self._save()
        except BaseException:
            self._key_share = None
            self._key_transcript = None
            self._key_verification = None
            raise
        return copy.deepcopy(transcript)

    @property
    def tier_pubkey(self):
        """Even-y compressed tier pubkey hex, after finalize_key."""
        if self._key_share is None:
            raise TierOperatorError("tier key not finalized yet")
        return td._even_compressed(self._key_share.group_pubkey)

    # -- proactive share resharing (between events) ------------------

    @property
    def sharing_epoch(self):
        """Epoch of the sharing currently in force: 0 for the
        original key-ceremony sharing, else the last completed
        resharing epoch. An open or aborted resharing does not
        move it; the old sharing stays in force until
        finalize_reshare succeeds."""
        return self._sharing_epoch

    def begin_reshare(self, *, epoch, oracle_set_id, coeffs=None):
        """Begin refreshing the finalized tier key's shares.

        `epoch` and `oracle_set_id` are explicit caller inputs
        (no cadence or other policy is invented here): the epoch
        must exceed every resharing epoch ever begun by this
        operator -- a reused epoch would replay the previous
        run's envelopes into this one -- and the oracle set id
        binds the run to the pinned oracle set, which one tier
        operator cannot derive on its own. `coeffs` is the
        deterministic-test hook for the delta polynomial,
        mirroring key_coeffs/nonce_coeffs. The epoch is durable
        before any resharing envelope can leave this process,
        so an abort or restart consumes it; the old sharing
        stays in force until finalize_reshare. Refused before
        the key is finalized, while another resharing is open,
        and while any event is active (see the module header:
        an event captures the key sharing it began under).
        The board factory is asked once, for this resharing's
        session; a factory refusal is a caller-input refusal
        like the others and does not consume the epoch."""
        self._require_open()
        if self._key_share is None:
            raise TierOperatorError(
                "finalize the tier key before resharing its "
                "shares")
        if self._reshare is not None:
            raise TierOperatorError(
                "a resharing is already open; finalize or abort "
                "it before beginning another")
        if self._round_signing is not None:
            raise TierOperatorError(
                "a v2 round-signing session is open; aggregate "
                "or abort it before resharing, so it is not "
                "stranded in a mixed sharing")
        if self._event is not None:
            raise TierOperatorError(
                "an event is active; resharing between events "
                "only, so no event is stranded in a mixed "
                "sharing -- close the event first")
        if not isinstance(epoch, int) or isinstance(epoch, bool) \
                or not 1 <= epoch <= 0x7FFFFFFF:
            raise TierOperatorError(
                "resharing epoch must be a positive int")
        if epoch <= max(self._used_reshare_epochs,
                        default=self._sharing_epoch):
            raise TierOperatorError(
                f"resharing epoch {epoch} does not exceed every "
                "epoch already begun here; epochs are never "
                "reused, including after an abort or restart")
        try:
            session = reshare_transport.reshare_session_id(
                self.roster, tier=self.tier,
                oracle_set_id=oracle_set_id, epoch=epoch,
                group_pubkey=self._key_share.group_pubkey,
                threshold=self.threshold,
                old_verification_shares=self._key_verification)
            # A board refusal raises TierOperatorError here,
            # before the epoch is recorded below, so it is not
            # consumed by a run that never began.
            board = _board_from_factory(self._board_factory,
                                        self.roster, session)
            operator = reshare_transport.ReshareOperator(
                self.roster, session, self.operator_id,
                self._identity_secret, self.threshold,
                self._key_share, tier=self.tier,
                oracle_set_id=oracle_set_id, epoch=epoch,
                old_verification_shares=self._key_verification,
                coeffs=coeffs, board=board)
        except reshare_transport.ReshareTransportError as exc:
            # Caller-input refusal before anything is recorded:
            # the epoch is not consumed by a run that never
            # began.
            raise TierOperatorError(str(exc)) from None
        self._reshare = {"operator": operator, "epoch": epoch,
                         "response_closed": False}
        self._used_reshare_epochs.add(epoch)
        try:
            self._save()
        except BaseException:
            self._reshare = None
            self._used_reshare_epochs.discard(epoch)
            raise

    def _require_reshare(self):
        self._require_open()
        if self._reshare is None:
            raise TierOperatorError("no resharing open")
        return self._reshare["operator"]

    def reshare_broadcast_commitment(self, **hooks):
        return self._require_reshare().broadcast_commitment(**hooks)

    def reshare_close_commitment_phase(self):
        self._require_reshare().close_commitment_phase()

    def reshare_send_shares(self, **hooks):
        return self._require_reshare().send_shares(**hooks)

    def reshare_close_share_phase(self, **hooks):
        return self._require_reshare().close_share_phase(**hooks)

    def reshare_close_complaint_phase(self):
        self._require_reshare().close_complaint_phase()

    def reshare_respond_to_complaints(self, **hooks):
        return self._require_reshare().respond_to_complaints(
            **hooks)

    def reshare_close_response_phase(self):
        operator = self._require_reshare()
        operator.close_response_phase()
        self._reshare["response_closed"] = True

    def abort_reshare(self):
        """Abandon the open resharing locally. The old sharing
        stays in force and the epoch stays consumed (it may
        already have envelopes in flight); a retry is a new,
        higher epoch. Peers aborting at different times is a
        liveness matter, never a safety one: nobody switches
        shares until their own finalize succeeds."""
        self._require_reshare()
        self._reshare = None

    def finalize_reshare(self):
        """Finalize the open resharing; returns its transcript.

        On success the stored key share, verification shares,
        transcript and sharing epoch swap to the new sharing in
        one durable snapshot -- the group pubkey is asserted
        unchanged -- and this object's reference to the old
        share is dropped. If persisting that snapshot fails,
        the old sharing is restored in memory and the resharing
        stays open for a retry of this call. If the resharing
        itself aborts (fewer than threshold qualified dealers,
        or no valid subshare held from a qualified dealer), it
        closes with the old sharing still in force and its
        epoch consumed. Idempotent once a resharing has
        completed and none is open, mirroring finalize_key."""
        self._require_open()
        if self._reshare is None:
            if self._sharing_epoch:
                return copy.deepcopy(self._key_transcript)
            raise TierOperatorError("no resharing open")
        operator = self._reshare["operator"]
        epoch = self._reshare["epoch"]
        try:
            share, transcript = operator.finalize()
        except reshare_transport.ReshareTransportError:
            if self._reshare["response_closed"]:
                # A decided abort, not a phase-order mistake:
                # close the run, keep the old sharing.
                self._reshare = None
            raise
        if share.group_pubkey != self._key_share.group_pubkey \
                or transcript.get("group_pubkey") != \
                self._key_share.group_pubkey.hex() \
                or transcript.get("epoch") != epoch \
                or transcript.get("tier") != self.tier:
            raise TierOperatorError(
                "resharing transcript does not bind this tier, "
                "epoch and unchanged group key; refusing to "
                "swap shares")
        verification = _decode_verification_shares(
            transcript, share)
        old = (self._key_share, self._key_transcript,
               self._key_verification, self._sharing_epoch)
        self._key_share = share
        self._key_transcript = transcript
        self._key_verification = verification
        self._sharing_epoch = epoch
        try:
            self._save()
        except BaseException:
            (self._key_share, self._key_transcript,
             self._key_verification,
             self._sharing_epoch) = old
            raise
        self._reshare = None
        return copy.deepcopy(transcript)

    # -- identity-key rotation (between events) ----------------------

    @property
    def roster_epoch(self):
        """Epoch of the roster currently pinned: 0 for the
        genesis roster, else the last applied rotation
        certificate's epoch. A refused certificate does not
        move it."""
        return self._roster_epoch

    def apply_roster_rotation(self, certificate, *,
                              new_identity_secret=None):
        """Adopt one identity-key rotation certificate.

        `certificate` is a roster_rotation.RotationCertificate
        or its dict form, verified against the roster pinned
        here at exactly the next roster epoch -- a gap, a
        replay of an applied certificate, or a certificate
        for a foreign roster is refused with nothing changed.
        When the rotated operator is this one,
        `new_identity_secret` is required and must match the
        certificate's new key; when it is another operator,
        no secret may be supplied (this operator never holds
        another's identity secret). Between events only:
        refused before the tier key is finalized, while an
        event is active and while a resharing is open,
        because every live session binds the roster it began
        under. On success the roster (and, for a
        self-rotation, the identity secret) swaps in one
        durable snapshot with the certificate appended to the
        persisted chain; a failed save rolls the whole swap
        back, state-file binding included. Returns the new
        roster epoch. Peers must apply the same certificate
        before the next session: mixed rosters cross-reject.
        """
        self._require_open()
        if self._key_share is None:
            raise TierOperatorError(
                "finalize the tier key before rotating identity "
                "keys; before the ceremony the roster is a "
                "genesis pin to choose, not a chain to extend")
        if self._event is not None:
            raise TierOperatorError(
                "an event is active; identity rotation between "
                "events only, so no live session is stranded "
                "under a roster it did not begin with -- close "
                "the event first")
        if self._round_signing is not None:
            raise TierOperatorError(
                "a v2 round-signing session is open; aggregate "
                "or abort it before rotating identity keys, so "
                "it is not stranded under a roster it did not "
                "begin with")
        if self._reshare is not None:
            raise TierOperatorError(
                "a resharing is open; finalize or abort it "
                "before rotating identity keys, so the run is "
                "not stranded under a roster it did not begin "
                "with")
        try:
            if isinstance(certificate, dict):
                certificate = \
                    roster_rotation.RotationCertificate.from_dict(
                        certificate)
            if not isinstance(
                    certificate,
                    roster_rotation.RotationCertificate):
                raise roster_rotation.RosterRotationError(
                    "certificate is not a rotation certificate")
            if certificate.epoch != self._roster_epoch + 1:
                raise roster_rotation.RosterRotationError(
                    f"rotation epoch {certificate.epoch} is not "
                    f"the next roster epoch "
                    f"{self._roster_epoch + 1}; gaps and replays "
                    "are refused")
            successor = certificate.verify_against(self.roster)
        except roster_rotation.RosterRotationError as exc:
            raise TierOperatorError(str(exc)) from None
        if sorted(successor.pubkeys) != list(
                range(1, td.PARTICIPANTS + 1)):
            raise TierOperatorError(
                "successor roster ids are not exactly "
                f"1..{td.PARTICIPANTS}")
        secret = self._identity_secret
        if certificate.operator_id == self.operator_id:
            if not isinstance(new_identity_secret,
                              (bytes, bytearray)) \
                    or len(new_identity_secret) != 32:
                raise TierOperatorError(
                    "rotating this operator's identity key "
                    "requires new_identity_secret (32 bytes)")
            try:
                new_pubkey = pubkey_from_secret(
                    bytes(new_identity_secret))
            except ValueError:
                raise TierOperatorError(
                    "new identity secret out of range") from None
            if new_pubkey != successor.pubkeys[self.operator_id]:
                raise TierOperatorError(
                    "new identity secret does not match the "
                    "certificate's new key for this operator")
            secret = bytes(new_identity_secret)
        elif new_identity_secret is not None:
            raise TierOperatorError(
                "certificate rotates another operator; refusing "
                "to hold their identity secret")
        old = (self.roster, self._identity_secret,
               self._roster_epoch, self._roster_chain,
               self._key_dkg)
        self.roster = successor
        self._identity_secret = secret
        self._roster_epoch = certificate.epoch
        self._roster_chain = self._roster_chain + [
            certificate.to_dict()]
        # The finalized key ceremony is inert, but rebuild its
        # operator under the successor roster so no live
        # object still pins the retired roster/secret. The
        # rebuild is boardless and does not ask the board
        # factory: no ceremony runs here. The next live
        # ceremony asks it with the successor roster.
        key_session = transport.session_id(
            successor, "tier-key-dkg",
            _canonical({"tier": self.tier,
                        "key_epoch": self.key_epoch}))
        self._key_dkg = dkg_transport.DkgOperator(
            successor, key_session, self.operator_id, secret,
            self.threshold, coeffs=old[4]._coeffs)
        try:
            if self._state_file is not None:
                self._state_file.rebind(secret,
                                        successor.roster_id)
            self._save()
        except BaseException:
            (self.roster, self._identity_secret,
             self._roster_epoch, self._roster_chain,
             self._key_dkg) = old
            if self._state_file is not None:
                self._state_file.rebind(old[1],
                                        old[0].roster_id)
            raise
        return self._roster_epoch

    # -- event lifecycle ---------------------------------------------

    def begin_event(self, *, event_id, vault_id_hex, currency,
                    maturity, announced_at, nonce_coeffs=None,
                    leverage_class="2x", grid_version=1):
        """Start one settlement event: fresh event-nonce DKG.

        The terms are the agreement: every operator must begin
        with identical terms or their nonce sessions (and then
        announcements) diverge visibly. An event_id is used at
        most once by this operator, ever -- re-running an event
        would put a second nonce ceremony under one event name
        and invite replay between them. The board factory is
        asked once, for the nonce DKG's session; a factory
        refusal does not consume the event_id, so the same
        event can be begun again with a fixed factory."""
        self._require_open()
        if self._key_share is None:
            raise TierOperatorError(
                "finalize the tier key before beginning an event")
        if self._event is not None:
            raise TierOperatorError(
                "an event is already active; close it first")
        if self._round_signing is not None:
            raise TierOperatorError(
                "a v2 round-signing session is open; aggregate "
                "or abort it before beginning an event, so the "
                "round's R check cannot miss a nonce announced "
                "mid-session")
        if self._reshare is not None:
            raise TierOperatorError(
                "a resharing is open; finalize or abort it "
                "before beginning an event, so the event does "
                "not capture a sharing that is about to swap")
        if not isinstance(event_id, str) or not event_id:
            raise TierOperatorError("event_id must be non-empty")
        if event_id in self._used_event_ids:
            raise TierOperatorError(
                f"event_id {event_id!r} already used by this "
                "operator; refusing a second nonce ceremony "
                "under one event name")
        if currency not in ("USD", "EUR"):
            raise TierOperatorError(f"unknown currency {currency!r}")
        if leverage_class not in td.GRIDS:
            raise TierOperatorError(
                f"unknown leverage class {leverage_class!r}")
        try:
            td.grid_v2.require_grid_version(grid_version)
        except ValueError as exc:
            raise TierOperatorError(str(exc)) from exc
        try:
            vault_id = bytes.fromhex(vault_id_hex) \
                if isinstance(vault_id_hex, str) else b""
        except ValueError:
            vault_id = b""
        if len(vault_id) != 32 or vault_id.hex() != vault_id_hex:
            raise TierOperatorError(
                "vault_id_hex must be canonical 32-byte hex")
        for name, value in (("maturity", maturity),
                            ("announced_at", announced_at)):
            if not isinstance(value, int) or isinstance(value, bool) \
                    or value <= 0:
                raise TierOperatorError(f"{name} must be a positive int")
        if announced_at >= maturity:
            raise TierOperatorError(
                "announced_at must be before maturity")
        terms = {
            "tier": self.tier, "key_epoch": self.key_epoch,
            "oracle_pubkey": self.tier_pubkey,
            "event_id": event_id, "vault_id": vault_id_hex,
            "currency": currency, "maturity": maturity,
            "announced_at": announced_at,
        }
        if leverage_class != "2x":
            # Only a non-legacy class enters the terms (and so the
            # nonce session id): 2x sessions stay byte-identical,
            # and operators who disagree on class diverge visibly.
            terms["leverage_class"] = leverage_class
        if grid_version == 2:
            # Same rule: only v2 enters the terms, so v1 nonce
            # sessions stay byte-identical and a version
            # disagreement diverges visibly, never silently.
            terms["grid_version"] = 2
        nonce_session = transport.session_id(
            self.roster, "event-nonce-dkg", _canonical(terms))
        # Construct the nonce DKG (asking the board factory
        # exactly once) before recording the event_id, so a
        # factory refusal consumes nothing and the same
        # event_id can be retried.
        nonce_dkg = dkg_transport.DkgOperator(
            self.roster, nonce_session, self.operator_id,
            self._identity_secret, self.threshold,
            coeffs=nonce_coeffs,
            board=_board_from_factory(self._board_factory,
                                      self.roster, nonce_session))
        self._used_event_ids.add(event_id)
        self._event = {
            "terms": terms,
            "nonce_dkg": nonce_dkg,
            "dkg_dead": False,
            "nonce_share": None,
            "nonce_transcript": None,
            "announcement": None,
            "announcement_hash": None,
            "participant": None,
            "verification_shares": None,
            "signing": None,
            "used_attempts": set(),
            "signed_announcement": None,
            "attestation": None,
            "attestation_secret": None,
        }
        try:
            # The used event_id is durable before any nonce-DKG
            # envelope can leave this process.
            self._save()
        except BaseException:
            self._event = None
            self._used_event_ids.discard(event_id)
            raise

    def _require_event(self):
        if self._event is None:
            raise TierOperatorError("no active event")
        return self._event

    def _require_event_dkg(self):
        self._require_open()
        event = self._require_event()
        if event["announcement"] is not None:
            raise TierOperatorError(
                "event nonce already finalized; refusing to "
                "re-run its ceremony")
        if event["dkg_dead"]:
            raise TierOperatorError(
                "event nonce DKG state was not persisted "
                "across the restart; this event is dead -- "
                "close it with abandon=True and begin a new "
                "event_id")
        return event["nonce_dkg"]

    def event_broadcast_commitment(self, **hooks):
        return self._require_event_dkg().broadcast_commitment(
            **hooks)

    def event_close_commitment_phase(self):
        self._require_event_dkg().close_commitment_phase()

    def event_send_shares(self, **hooks):
        return self._require_event_dkg().send_shares(**hooks)

    def event_close_share_phase(self, **hooks):
        return self._require_event_dkg().close_share_phase(
            **hooks)

    def event_close_complaint_phase(self):
        self._require_event_dkg().close_complaint_phase()

    def event_respond_to_complaints(self, **hooks):
        return self._require_event_dkg().respond_to_complaints(
            **hooks)

    def event_close_response_phase(self):
        self._require_event_dkg().close_response_phase()

    def finalize_event(self):
        """Finalize the nonce DKG and build the announcement
        locally from this operator's two group keys. Returns
        the announcement; operators agree iff theirs are equal."""
        self._require_open()
        event = self._require_event()
        if event["announcement"] is not None:
            return copy.deepcopy(event["announcement"])
        if event["dkg_dead"]:
            raise TierOperatorError(
                "event nonce DKG state was not persisted "
                "across the restart; this event is dead")
        share, transcript = event["nonce_dkg"].finalize()
        if share.group_pubkey == self._key_share.group_pubkey:
            raise TierOperatorError("event nonce equals tier key")
        nonce_verification = _decode_verification_shares(
            transcript, share)
        terms = event["terms"]
        announcement = {
            "version": td.ANNOUNCEMENT_VERSION,
            "kind": "sfd_threshold_oracle_announcement",
            "tier": self.tier,
            "threshold": self.threshold,
            "participants": td.PARTICIPANTS,
            "event_id": terms["event_id"],
            "vault_id": terms["vault_id"],
            "currency": terms["currency"],
            "maturity": terms["maturity"],
            "announced_at": terms["announced_at"],
            "oracle_pubkey": self.tier_pubkey,
            "nonce_pubkey": td._even_compressed(share.group_pubkey),
            "grid": td.grid_descriptor(
                terms.get("leverage_class", "2x"),
                terms.get("grid_version", 1)),
        }
        failures = td.verify_announcement(announcement)
        if failures:
            raise TierOperatorError(
                f"locally built announcement unusable: {failures}")
        event["nonce_share"] = share
        event["nonce_transcript"] = transcript
        event["announcement"] = announcement
        event["announcement_hash"] = hashlib.sha256(
            td.announcement_signing_bytes(announcement)).hexdigest()
        event["participant"] = td.TierParticipant(
            self.tier, self._key_share, share)
        event["verification_shares"] = {
            i: (self._key_verification[i], nonce_verification[i])
            for i in range(1, td.PARTICIPANTS + 1)}
        try:
            self._save()
        except BaseException:
            event.update({
                "nonce_share": None, "nonce_transcript": None,
                "announcement": None, "announcement_hash": None,
                "participant": None, "verification_shares": None})
            raise
        return copy.deepcopy(announcement)

    @property
    def announcement(self):
        event = self._require_event()
        if event["announcement"] is None:
            raise TierOperatorError("event not finalized yet")
        return copy.deepcopy(event["announcement"])

    @property
    def signed_announcement(self):
        event = self._require_event()
        if event["signed_announcement"] is None:
            raise TierOperatorError("announcement not signed yet")
        return copy.deepcopy(event["signed_announcement"])

    @property
    def burned(self):
        event = self._require_event()
        return bool(event["participant"] and event["participant"].burned)

    def close_event(self, *, abandon=False):
        """End the active event so the next can begin. Refuses
        to silently drop an event whose attestation was never
        aggregated; `abandon=True` is the explicit operator
        decision (the event nonce is never reused either way,
        and its event_id stays used)."""
        self._require_open()
        event = self._require_event()
        if event["attestation_secret"] is None and not abandon:
            raise TierOperatorError(
                "attestation not aggregated; pass abandon=True to "
                "close the event without it")
        self._event = None
        try:
            self._save()
        except BaseException:
            self._event = event
            raise

    # -- bulletin board for signing/attestation broadcasts ----------
    #
    # Mirrors dkg_transport.py's _post_to_board/_check_board,
    # with this module's poisoning rule in place of dealer
    # disqualification: the named sender is poisoned in the
    # session, so aggregation refuses instead of picking a
    # winner.

    _BOARD_NOUNS = {
        "sign_commitment": "sign commitment",
        "announcement_share": "announcement share",
        "attest_share": "attestation share",
        "round_commitment": "round commitment",
        "round_share": "round share",
    }

    def _post_to_board(self, board, kind, slot, payload, poisoned):
        # Post before the envelope is delivered, so a
        # recipient holding this board view can judge the
        # envelope against the standing entry. Returns None on
        # success (including an identical re-post, which the
        # board makes idempotent). A conflicting pre-posted
        # entry aborts this broadcast and returns the error
        # message: signed by this operator, it is equivocation
        # evidence and poisons this operator here as it will
        # for every board holder; signed by another operator,
        # it is slot squatting -- the squatter is poisoned on
        # the same evidence and this operator still cannot
        # post, so the round proceeds without its broadcast
        # rather than with an unposted one. Only this
        # broadcast aborts; the rest of the round is
        # unaffected, and the evidence stays in
        # `self.equivocations` for the caller.
        noun = self._BOARD_NOUNS[kind]
        try:
            board.post(self.operator_id, slot, payload,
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
                poisoned[self.operator_id] = (
                    f"equivocating {noun} broadcasts "
                    "(bulletin board evidence)")
                return (f"{noun} slot already holds a different "
                        f"{noun} signed by this signer; broadcast "
                        "aborted on bulletin-board equivocation "
                        "evidence")
            poisoned[evidence["first"]["author"]] = (
                f"squatted another signer's {noun} slot "
                "(bulletin board evidence)")
            return (f"{noun} slot was squatted by another "
                    f"operator; broadcast aborted, no unposted "
                    f"{noun} is sent")
        return None

    def _check_board(self, board, kind, sender, slot, payload,
                     env_hash, poisoned, already_recorded,
                     record_board):
        # Board-mode acceptance gate for a received broadcast
        # envelope. Returns None when the envelope may be
        # recorded normally, else the receive() status to
        # report. Nothing here weakens the no-board checks: a
        # matching envelope still goes through its record path
        # exactly as before.
        noun = self._BOARD_NOUNS[kind]
        entry = board.get(slot)
        if entry is None:
            # Post-before-delivery is the contract; an
            # unposted broadcast is not recorded, so it is
            # missing at aggregation. A redelivery after the
            # board syncs is an inbox duplicate and does not
            # resurrect it.
            return "unposted"
        if entry["author"] != sender:
            self.equivocations.append({
                "sender": entry["author"],
                "kind": kind,
                "first": bulletin_board.entry_hash(entry),
                "second": env_hash,
                "board_entry": entry})
            poisoned[entry["author"]] = (
                f"squatted another signer's {noun} slot "
                "(bulletin board evidence)")
            return "ignored"
        if entry["payload"] != payload.hex():
            # The board entry stands as the first-seen
            # broadcast (mirroring the two-envelope conflict
            # path); the differing envelope is signed evidence
            # against the sender for every board holder,
            # including one who never receives the other
            # version. Recording the board payload goes
            # through the same record path, so a malformed or
            # session-disagreeing board payload poisons the
            # sender exactly as the envelope would have.
            self.equivocations.append({
                "sender": sender, "kind": kind,
                "first": bulletin_board.entry_hash(entry),
                "second": env_hash,
                "board_entry": entry})
            poisoned[sender] = (
                f"{noun} envelope differs from bulletin "
                "board entry (equivocation evidence)")
            if not already_recorded:
                record_board(bytes.fromhex(entry["payload"]))
            return "equivocation"
        return None

    # -- announcement signing over transport -------------------------

    def _validate_signer_ids(self, signer_ids):
        signer_ids = list(signer_ids)
        if len(set(signer_ids)) != len(signer_ids) or any(
                not isinstance(i, int) or isinstance(i, bool)
                or i not in self.roster for i in signer_ids):
            raise TierOperatorError(
                "signer ids must be distinct roster ids")
        if len(signer_ids) < self.threshold:
            raise TierOperatorError(
                f"{len(signer_ids)} signers below the {self.tier} "
                f"threshold {self.threshold}; refusing before any "
                "session opens or share burns")
        return sorted(signer_ids)

    def open_announcement_signing(self, signer_ids, *, attempt=1):
        """Open one announcement-signing attempt. Returns this
        operator's broadcast nonce-commitment envelope if it is
        a signer, else None (observer/aggregator). The board
        factory is asked once, for this attempt's session,
        before the attempt is consumed: a factory refusal
        leaves the attempt number unused, so the same attempt
        can be opened again with a fixed factory. With a
        board, a signer's commitment is posted before its
        envelope is returned; a conflicting pre-post aborts
        that broadcast (the attempt stays consumed and the
        session stays open, poisoned, for abort/retry under a
        new attempt, mirroring the DKG commitment broadcast)."""
        self._require_open()
        event = self._require_event()
        if event["announcement"] is None:
            raise TierOperatorError("finalize the event first")
        if event["signed_announcement"] is not None:
            raise TierOperatorError(
                "announcement already signed; a second signing "
                "session certifies nothing")
        if event["participant"].burned:
            raise TierOperatorError(
                "a participant share already attested; announcement "
                "signing is closed for this event")
        if event["signing"] is not None:
            raise TierOperatorError(
                "an announcement-signing attempt is already open; "
                "abort it before retrying")
        if not isinstance(attempt, int) or isinstance(attempt, bool) \
                or attempt < 1:
            raise TierOperatorError("attempt must be a positive int")
        if attempt in event["used_attempts"]:
            raise TierOperatorError(
                f"signing attempt {attempt} already used; retry "
                "under a new attempt number so dead shares replay "
                "into nothing")
        signer_ids = self._validate_signer_ids(signer_ids)
        channel = _Channel(self, "announcement-signing", _canonical({
            "announcement_hash": event["announcement_hash"],
            "signer_ids": signer_ids, "attempt": attempt}))
        # Ask the board factory exactly once, before the
        # attempt is recorded, so a factory refusal consumes
        # nothing and the same attempt can be retried.
        board = _board_from_factory(self._board_factory,
                                    self.roster, channel.session)
        event["used_attempts"].add(attempt)
        signing = {
            "channel": channel, "signer_ids": signer_ids,
            "attempt": attempt, "commitments": {}, "shares": {},
            "poisoned": {}, "session": None, "share_sent": False,
            "board": board,
        }
        event["signing"] = signing
        payload = None
        if self.operator_id in signer_ids:
            session = frost.SigningSession(self._key_share)
            signing["session"] = session
            signing["commitments"][self.operator_id] = \
                session.commitment
            payload = _canonical({
                "v": 1,
                "announcement_hash": event["announcement_hash"],
                "signer": self.operator_id,
                "hiding": dkg_transport._encode_point(
                    session.commitment[0]),
                "binding": dkg_transport._encode_point(
                    session.commitment[1])})
        try:
            # The used attempt is durable before the commitment
            # is posted or its envelope leaves; the signing
            # nonces themselves are not persisted, so a restart
            # kills this attempt and the retry uses a new
            # attempt with fresh nonces. Saving before posting
            # also means a failed save posts nothing, so the
            # same attempt can be retried cleanly.
            self._save()
        except BaseException:
            event["signing"] = None
            event["used_attempts"].discard(attempt)
            raise
        if payload is None:
            return None
        if board is not None:
            error = self._post_to_board(
                board, "sign_commitment",
                sign_commitment_slot(self.operator_id), payload,
                signing["poisoned"])
            if error is not None:
                # This broadcast only is aborted; the attempt
                # stays consumed and the session stays open
                # (poisoned) so the caller can abort it and
                # retry under a new attempt.
                raise TierOperatorError(error)
        return channel.sender.send(
            "sign_commitment", transport.BROADCAST, payload,
            phase=PHASE_SIGN_COMMITMENT)

    def announcement_share_envelope(self, *, share_override=None):
        """Broadcast this signer's announcement signature share.
        Requires every signer's commitment first: the binding
        factors commit to the whole commitment list, so a share
        computed early would verify against nothing.
        `share_override` is a dishonest-signer test hook. With
        a board, the share payload -- already broadcast in
        plaintext to all operators -- is posted before its
        envelope is returned; a conflicting pre-post aborts
        that broadcast with the share (and its signing nonces)
        consumed and the session poisoned."""
        self._require_open()
        event = self._require_event()
        signing = event["signing"]
        if signing is None or signing["session"] is None:
            raise TierOperatorError(
                "no open announcement-signing attempt as signer")
        if signing["share_sent"]:
            raise TierOperatorError(
                "announcement share already sent for this attempt")
        missing = [i for i in signing["signer_ids"]
                   if i not in signing["commitments"]]
        if missing:
            raise TierOperatorError(
                f"commitments still missing from signers {missing}")
        signing["share_sent"] = True
        z = signing["session"].sign_share(
            td.announcement_signing_bytes(event["announcement"]),
            signing["commitments"])
        if share_override is not None:
            z = share_override
        signing["shares"][self.operator_id] = z
        payload = _canonical({
            "v": 1, "announcement_hash": event["announcement_hash"],
            "signer": self.operator_id,
            "z": dkg_transport._encode_scalar(z)})
        if signing["board"] is not None:
            error = self._post_to_board(
                signing["board"], "announcement_share",
                announcement_share_slot(self.operator_id), payload,
                signing["poisoned"])
            if error is not None:
                raise TierOperatorError(error)
        return signing["channel"].sender.send(
            "announcement_share", transport.BROADCAST, payload,
            phase=PHASE_ANNOUNCEMENT_SHARE)

    def abort_announcement_signing(self):
        self._require_open()
        event = self._require_event()
        if event["signed_announcement"] is not None:
            raise TierOperatorError("announcement already signed")
        if event["signing"] is None:
            raise TierOperatorError("no announcement-signing attempt open")
        event["signing"] = None

    def aggregate_announcement(self):
        """Aggregate the signed announcement from received shares.
        Per-share verification first (identifiable abort), then
        the full signed-announcement check. Idempotent."""
        self._require_open()
        event = self._require_event()
        if event["signed_announcement"] is not None:
            return copy.deepcopy(event["signed_announcement"])
        signing = event["signing"]
        if signing is None:
            raise TierOperatorError("no announcement-signing attempt open")
        if signing["poisoned"]:
            raise TierOperatorError(
                "announcement signing poisoned by conflicting "
                f"payloads from {sorted(signing['poisoned'])}; "
                "abort and retry under a new attempt")
        missing = [i for i in signing["signer_ids"]
                   if i not in signing["shares"]]
        if missing:
            raise TierOperatorError(
                f"announcement shares still missing from {missing}")
        message = td.announcement_signing_bytes(event["announcement"])
        for i in signing["signer_ids"]:
            if not frost.verify_signature_share(
                    i, signing["shares"][i], message,
                    signing["commitments"], self._key_verification[i],
                    self._key_share.group_pubkey):
                raise TierOperatorError(
                    f"announcement signature share from signer {i} "
                    "does not verify; identifiable abort, nothing "
                    "aggregated")
        signature = frost.aggregate(
            message, signing["commitments"], signing["shares"],
            self._key_share.group_pubkey)
        signed = {"announcement": copy.deepcopy(event["announcement"]),
                  "announcement_signature": signature.hex()}
        failures = td.verify_signed_announcement(signed)
        if failures:
            raise TierOperatorError(
                f"signed announcement does not verify: {failures}")
        event["signed_announcement"] = signed
        try:
            self._save()
        except BaseException:
            event["signed_announcement"] = None
            raise
        event["signing"] = None
        return copy.deepcopy(signed)

    # -- v2 price-round signing over transport -----------------------

    def _unsigned_round_bytes(self, unsigned_round, oracle_set_id):
        """Validate one caller-supplied unsigned v2 round before
        any session opens; returns (copied round, canonical
        bytes). Shape only: price truth and policy context are
        not this operator's to judge (module header, item 7)."""
        if not isinstance(oracle_set_id, str) \
                or len(oracle_set_id) != 64 or any(
                    c not in "0123456789abcdef"
                    for c in oracle_set_id):
            raise TierOperatorError(
                "oracle_set_id must be canonical lowercase 64-hex")
        if not isinstance(unsigned_round, dict):
            raise TierOperatorError("round is not an object")
        if "signature" in unsigned_round:
            raise TierOperatorError(
                "round already carries a signature; refusing "
                "to re-sign")
        fields = tuple(shape - {"signature"} for shape in
                       attestation_v2.ROUND_V2_FIELD_SETS)
        if set(unsigned_round) not in fields:
            raise TierOperatorError(
                "round fields are not the v2 writer's (or that "
                "set plus 'brl_leg'), unsigned")
        if unsigned_round.get("version") != \
                attestation_v2.ATTESTATION_VERSION_V2 \
                or isinstance(unsigned_round.get("version"), bool) \
                or unsigned_round.get("kind") != "sfd_oracle_round":
            raise TierOperatorError("round is not a v2 oracle round")
        if unsigned_round.get("threshold_tier") != self.tier:
            raise TierOperatorError(
                f"round claims tier "
                f"{unsigned_round.get('threshold_tier')!r}, not "
                f"this operator's {self.tier!r}")
        if unsigned_round.get("oracle_set_id") != oracle_set_id:
            raise TierOperatorError(
                "round pins a different oracle_set_id than the "
                "one supplied for this session")
        rnd = copy.deepcopy(unsigned_round)
        try:
            message = oracle_mod.canonical_message(rnd)
        except (TypeError, ValueError) as exc:
            raise TierOperatorError(
                f"round does not canonicalize as strict JSON: {exc}"
            ) from None
        # The cross-protocol doors threshold_dlc.sign_tier_message
        # shuts, shut here too even though canonical v2 JSON is
        # neither shape: this session must never become a
        # signing oracle for another protocol's bytes.
        if message.startswith(td.ANNOUNCEMENT_SIGNING_DOMAIN) \
                or len(message) == 32:
            raise TierOperatorError(
                "round bytes are another protocol's shape; "
                "refusing to sign")
        return rnd, message

    def open_round_signing(self, unsigned_round, signer_ids, *,
                           oracle_set_id, attempt=1):
        """Open one v2 round-signing attempt. Returns this
        operator's broadcast nonce-commitment envelope if it is
        a signer, else None (observer/aggregator).

        `oracle_set_id` is the explicit pinned set this round
        must name. Every operator must be handed the identical
        unsigned round, set, signer set and attempt or their
        sessions diverge and cross-reject. The session id is
        durable before any envelope is posted or returned, so
        this attempt can never be re-run after an abort or
        restart; a board-factory refusal precedes that record
        and consumes nothing. With a board, a signer's
        commitment is posted before its envelope is returned;
        a conflicting pre-post aborts that broadcast with the
        attempt consumed and the session poisoned."""
        self._require_open()
        if self._key_share is None:
            raise TierOperatorError(
                "finalize the tier key before signing a round")
        if self._reshare is not None:
            raise TierOperatorError(
                "a resharing is open; finalize or abort it "
                "before signing a round, so the session does "
                "not capture a sharing about to swap")
        if self._round_signing is not None:
            raise TierOperatorError(
                "a v2 round-signing session is already open; "
                "aggregate or abort it first")
        if self._event is not None \
                and self._event["announcement"] is None:
            raise TierOperatorError(
                "an event is active but unfinalized; its nonce "
                "is not pinned yet, so a round's R check could "
                "miss it -- finalize or close the event first")
        if not isinstance(attempt, int) or isinstance(attempt, bool) \
                or attempt < 1:
            raise TierOperatorError("attempt must be a positive int")
        rnd, message = self._unsigned_round_bytes(
            unsigned_round, oracle_set_id)
        signer_ids = self._validate_signer_ids(signer_ids)
        round_hash = hashlib.sha256(message).hexdigest()
        channel = _Channel(self, "round-signing", _canonical({
            "tier": self.tier, "key_epoch": self.key_epoch,
            "sharing_epoch": self._sharing_epoch,
            "oracle_pubkey": self.tier_pubkey,
            "oracle_set_id": oracle_set_id,
            "unsigned_round_hash": round_hash,
            "signer_ids": signer_ids, "attempt": attempt}))
        if channel.session in self._used_round_sessions:
            raise TierOperatorError(
                "this round/signer-set/attempt session was "
                "already opened here; retry under a new attempt "
                "number so dead shares replay into nothing")
        board = _board_from_factory(self._board_factory,
                                    self.roster, channel.session)
        pinned_x = {self._key_share.group_pubkey}
        if self._event is not None:
            pinned_x.add(bytes.fromhex(
                self._event["announcement"]["nonce_pubkey"])[1:])
        signing = {
            "channel": channel, "signer_ids": signer_ids,
            "attempt": attempt, "round": rnd, "message": message,
            "unsigned_round_hash": round_hash,
            "pinned_x": pinned_x, "commitments": {}, "shares": {},
            "poisoned": {}, "session": None, "share_sent": False,
            "board": board,
        }
        self._used_round_sessions.add(channel.session)
        self._round_signing = signing
        payload = None
        if self.operator_id in signer_ids:
            session = frost.SigningSession(self._key_share)
            signing["session"] = session
            signing["commitments"][self.operator_id] = \
                session.commitment
            payload = _canonical({
                "v": 1, "unsigned_round_hash": round_hash,
                "signer": self.operator_id,
                "hiding": dkg_transport._encode_point(
                    session.commitment[0]),
                "binding": dkg_transport._encode_point(
                    session.commitment[1])})
        try:
            self._save()
        except BaseException:
            self._round_signing = None
            self._used_round_sessions.discard(channel.session)
            raise
        if payload is None:
            return None
        if board is not None:
            error = self._post_to_board(
                board, "round_commitment",
                round_commitment_slot(self.operator_id), payload,
                signing["poisoned"])
            if error is not None:
                raise TierOperatorError(error)
        return channel.sender.send(
            "round_commitment", transport.BROADCAST, payload,
            phase=PHASE_ROUND_COMMITMENT)

    def round_share_envelope(self, *, share_override=None):
        """Broadcast this signer's v2 round signature share.
        Requires every signer's commitment first, exactly as
        announcement signing. `share_override` is a
        dishonest-signer test hook."""
        self._require_open()
        signing = self._round_signing
        if signing is None or signing["session"] is None:
            raise TierOperatorError(
                "no open v2 round-signing session as signer")
        if signing["share_sent"]:
            raise TierOperatorError(
                "round share already sent for this attempt")
        missing = [i for i in signing["signer_ids"]
                   if i not in signing["commitments"]]
        if missing:
            raise TierOperatorError(
                f"commitments still missing from signers {missing}")
        signing["share_sent"] = True
        z = signing["session"].sign_share(
            signing["message"], signing["commitments"])
        if share_override is not None:
            z = share_override
        signing["shares"][self.operator_id] = z
        payload = _canonical({
            "v": 1,
            "unsigned_round_hash": signing["unsigned_round_hash"],
            "signer": self.operator_id,
            "z": dkg_transport._encode_scalar(z)})
        if signing["board"] is not None:
            error = self._post_to_board(
                signing["board"], "round_share",
                round_share_slot(self.operator_id), payload,
                signing["poisoned"])
            if error is not None:
                raise TierOperatorError(error)
        return signing["channel"].sender.send(
            "round_share", transport.BROADCAST, payload,
            phase=PHASE_ROUND_SHARE)

    def abort_round_signing(self):
        """Drop the open round session. Its attempt stays
        consumed, durably; retry is a new attempt."""
        self._require_open()
        if self._round_signing is None:
            raise TierOperatorError(
                "no v2 round-signing session open")
        self._round_signing = None

    def aggregate_round(self):
        """Aggregate the signed v2 round from received shares.

        Per-share verification first (identifiable abort), the
        FROST aggregate must verify under the tier key
        (frost.aggregate checks it), and R must differ from
        the pinned points captured at open. A refusal leaves
        the session open for an explicit abort and releases
        no round; success closes the session and returns the
        signed round dict the booking ledger / engine consume.
        Policy for a purpose is the consumer's verdict, not
        claimed here."""
        self._require_open()
        signing = self._round_signing
        if signing is None:
            raise TierOperatorError(
                "no v2 round-signing session open")
        if signing["poisoned"]:
            raise TierOperatorError(
                "round signing poisoned by conflicting "
                f"payloads from {sorted(signing['poisoned'])}; "
                "abort and retry under a new attempt")
        for label, recorded in (
                ("commitments", signing["commitments"]),
                ("shares", signing["shares"])):
            missing = [i for i in signing["signer_ids"]
                       if i not in recorded]
            if missing:
                raise TierOperatorError(
                    f"round {label} still missing from {missing}")
        message = signing["message"]
        for i in signing["signer_ids"]:
            if not frost.verify_signature_share(
                    i, signing["shares"][i], message,
                    signing["commitments"], self._key_verification[i],
                    self._key_share.group_pubkey):
                raise TierOperatorError(
                    f"round signature share from signer {i} does "
                    "not verify; identifiable abort, nothing "
                    "aggregated")
        signature = frost.aggregate(
            message, signing["commitments"], signing["shares"],
            self._key_share.group_pubkey)
        if signature[:32] in signing["pinned_x"]:
            raise TierOperatorError(
                "round signature R collides with a pinned "
                "point; refusing to release it, abort and retry "
                "under a new attempt")
        signed = {**copy.deepcopy(signing["round"]),
                  "signature": signature.hex()}
        self._round_signing = None
        return signed

    # -- attestation over transport ------------------------------------

    def open_attestation(self, *, step, user_sats, hp_sats,
                         signer_ids, share_override=None):
        """Open the event's one attestation session. Returns this
        operator's broadcast attestation-share envelope if it is
        a signer (burning its nonce share), else None. The
        announcement must already be signed locally, and the
        signer set/outcome are bound into the session before
        anyone reveals, so shares for another outcome or set
        replay into nothing. The board factory is asked once,
        for this session, before the binding is recorded or
        any nonce share burns: a factory refusal leaves the
        event unattested, so the same binding can be opened
        again with a fixed factory. With a board, a signer's
        reveal payload -- the attestation share z, already
        broadcast in plaintext to all operators by design --
        is posted before its envelope is returned (the durable
        burn is saved first, so a conflicting pre-post aborts
        the broadcast with the binding burned; the identical
        envelope stays stored, but every re-issue re-posts
        first and aborts the same way while the conflicting
        entry stands, so no unposted reveal is ever sent).
        Re-opening the same binding
        re-issues the identical envelope, re-posting the
        identical payload idempotently; after a restart the
        board is not persisted, so that first re-open asks the
        factory once to reattach one before re-issuing."""
        self._require_open()
        event = self._require_event()
        if event["announcement"] is None:
            raise TierOperatorError("finalize the event first")
        if event["signed_announcement"] is None:
            raise TierOperatorError(
                "announcement not signed yet; refusing to attest "
                "(nonce share not burned)")
        signer_ids = self._validate_signer_ids(signer_ids)
        try:
            td._outcome_message(event["announcement"], step,
                                user_sats, hp_sats)
        except td.ThresholdDlcError as exc:
            raise TierOperatorError(str(exc)) from None
        if event["attestation"] is not None:
            attestation = event["attestation"]
            if (attestation["step"], attestation["user_sats"],
                    attestation["hp_sats"],
                    attestation["signer_ids"]) != (
                    step, user_sats, hp_sats, signer_ids):
                raise TierOperatorError(
                    "the attestation session for this event is "
                    "already open for another outcome/signer "
                    "set; one event, one outcome, one signer set")
            # Re-issue of the identical reveal (e.g. the first
            # envelope was lost after the durable burn, or this
            # operator restarted): the same envelope bytes, and
            # only after the burn is durable again. A restored
            # session's board was not persisted and restore
            # never asks the factory, so this first re-open asks
            # once to reattach one; a factory refusal withholds
            # the re-issue, consumes nothing new (the binding
            # was already burned) and leaves the session
            # unasked, so a retry with a fixed factory
            # re-issues. An in-process re-issue asks nothing:
            # the session's board (or boardlessness) stands.
            if attestation["board"] is _BOARD_UNASKED:
                attestation["board"] = _board_from_factory(
                    self._board_factory, self.roster,
                    attestation["channel"].session)
            self._save()
            if attestation["board"] is not None \
                    and attestation["own_envelope"] is not None:
                # Idempotent re-post of the identical payload
                # before the identical envelope is delivered
                # again; a conflicting entry (posted while this
                # operator was down, before its own post ever
                # landed) aborts this delivery instead.
                error = self._post_to_board(
                    attestation["board"], "attest_share",
                    attest_share_slot(self.operator_id),
                    bytes.fromhex(
                        attestation["own_envelope"]["payload"]),
                    attestation["poisoned"])
                if error is not None:
                    raise TierOperatorError(error)
            return copy.deepcopy(attestation["own_envelope"])
        if self.operator_id in signer_ids and \
                event["nonce_share"]._secret_share == 0:
            raise TierOperatorError(
                "event nonce share already burned/destroyed; "
                "refusing a second reveal")
        channel = _Channel(self, "attestation", _canonical({
            "announcement_hash": event["announcement_hash"],
            "step": step, "user_sats": user_sats,
            "hp_sats": hp_sats, "signer_ids": signer_ids}))
        # Ask the board factory exactly once, before the
        # binding is recorded or the nonce share burns, so a
        # factory refusal consumes nothing and the same
        # binding can be retried.
        board = _board_from_factory(self._board_factory,
                                    self.roster, channel.session)
        attestation = {
            "channel": channel, "signer_ids": signer_ids,
            "step": step, "user_sats": user_sats,
            "hp_sats": hp_sats, "shares": {}, "poisoned": {},
            "own_z": None, "own_envelope": None, "board": board,
        }
        event["attestation"] = attestation
        envelope = None
        payload = None
        if self.operator_id in signer_ids:
            z = event["participant"].attestation_share(
                event["announcement"], step=step,
                user_sats=user_sats, hp_sats=hp_sats,
                signer_ids=signer_ids)
            if share_override is not None:
                z = share_override
            attestation["shares"][self.operator_id] = z
            attestation["own_z"] = z
            payload = _canonical({
                "v": 1,
                "announcement_hash": event["announcement_hash"],
                "signer": self.operator_id, "step": step,
                "user_sats": user_sats, "hp_sats": hp_sats,
                "signer_ids": signer_ids,
                "z": dkg_transport._encode_scalar(z)})
            envelope = channel.sender.send(
                "attest_share", transport.BROADCAST, payload,
                phase=PHASE_ATTEST_SHARE)
            attestation["own_envelope"] = copy.deepcopy(envelope)
        # Burn-before-reveal: the binding, the share and the
        # exact envelope are durable (fsynced) before the
        # payload is posted or the envelope returned. If the
        # save fails, nothing is posted or returned and the
        # same binding can be re-issued above; a different
        # outcome can never be revealed.
        self._save()
        if board is not None and payload is not None:
            error = self._post_to_board(
                board, "attest_share",
                attest_share_slot(self.operator_id), payload,
                attestation["poisoned"])
            if error is not None:
                # This broadcast only is aborted; the binding
                # stays burned and durable, and the identical
                # envelope stays stored, but a re-issue re-posts
                # first and aborts the same way while the
                # conflicting entry stands -- peers see the
                # squatter's/equivocator's standing entry and a
                # missing share, never an unposted reveal.
                raise TierOperatorError(error)
        return envelope

    def aggregate_attestation(self):
        """Aggregate the attestation secret from received shares,
        with per-share verification. Idempotent."""
        self._require_open()
        event = self._require_event()
        if event["attestation_secret"] is not None:
            return event["attestation_secret"]
        attestation = event["attestation"]
        if attestation is None:
            raise TierOperatorError("no attestation session open")
        if attestation["poisoned"]:
            raise TierOperatorError(
                "attestation poisoned by conflicting payloads "
                f"from {sorted(attestation['poisoned'])}")
        missing = [i for i in attestation["signer_ids"]
                   if i not in attestation["shares"]]
        if missing:
            raise TierOperatorError(
                f"attestation shares still missing from {missing}")
        try:
            secret = td.aggregate_attestation(
                event["announcement"], attestation["shares"],
                step=attestation["step"],
                user_sats=attestation["user_sats"],
                hp_sats=attestation["hp_sats"],
                verification_shares=event["verification_shares"])
        except td.ThresholdDlcError as exc:
            raise TierOperatorError(str(exc)) from None
        event["attestation_secret"] = secret
        try:
            self._save()
        except BaseException:
            event["attestation_secret"] = None
            raise
        return secret

    # -- receiving --------------------------------------------------------

    def receive(self, env):
        """Route one envelope to the session it belongs to.

        Returns {"status": ..., "kind": ..., "sender": ...} with
        status accepted/duplicate/ignored/conflict/equivocation
        (plus unposted for a broadcast with no matching board
        entry, in board mode).
        TransportError propagates for unverifiable envelopes;
        TierOperatorError for an envelope whose session is none
        of this operator's live sessions (replay across tiers,
        resharing epochs, events, attempts or outcomes)."""
        self._require_open()
        if not isinstance(env, dict) \
                or not isinstance(env.get("session"), str):
            raise TierOperatorError("envelope carries no session")
        session = env["session"]
        if session == self._key_dkg.session \
                and not self._key_ceremony_dead \
                and self._key_share is None:
            return self._key_dkg.receive(env)
        if self._reshare is not None and session == \
                self._reshare["operator"].session:
            return self._reshare["operator"].receive(env)
        if self._round_signing is not None and session == \
                self._round_signing["channel"].session:
            return self._receive_round(env)
        event = self._event
        if event is not None:
            if session == event["nonce_dkg"].session \
                    and not event["dkg_dead"] \
                    and event["announcement"] is None:
                return event["nonce_dkg"].receive(env)
            if event["signing"] is not None and session == \
                    event["signing"]["channel"].session:
                return self._receive_signing(env)
            if event["attestation"] is not None and session == \
                    event["attestation"]["channel"].session:
                return self._receive_attestation(env)
        raise TierOperatorError(
            "envelope session is not one of this operator's live "
            "sessions (replay across tier/resharing-epoch/event/"
            "attempt/outcome refused)")

    def _channel_receive(self, channel, env, poisoned):
        try:
            return channel.inbox.receive(env)
        except transport.EquivocationError:
            evidence = dict(channel.inbox.equivocations[-1])
            evidence["kind"] = env.get("kind")
            self.equivocations.append(evidence)
            poisoned[evidence["sender"]] = \
                "transport equivocation evidence"
            return {"status": "equivocation", "kind": evidence["kind"],
                    "sender": evidence["sender"], "payload": None}

    def _record_sign_commitment(self, sender, payload):
        event = self._event
        signing = event["signing"]
        obj = _parse_payload(
            payload,
            {"v", "announcement_hash", "signer", "hiding",
             "binding"})
        commitment = None
        if obj is not None and obj["signer"] == sender and \
                obj["announcement_hash"] == \
                event["announcement_hash"]:
            try:
                hiding = dkg_transport._decode_point(obj["hiding"])
                binding = dkg_transport._decode_point(obj["binding"])
            except ValueError:
                hiding = binding = None
            if hiding is not None and binding is not None:
                commitment = (hiding, binding)
        if commitment is None:
            signing["poisoned"][sender] = \
                "malformed sign commitment"
            return "conflict"
        prior = signing["commitments"].get(sender)
        if prior is not None:
            if prior != commitment:
                signing["poisoned"][sender] = \
                    "conflicting sign commitments"
                return "conflict"
            return "duplicate"
        signing["commitments"][sender] = commitment
        return "accepted"

    def _record_announcement_share(self, sender, payload):
        event = self._event
        signing = event["signing"]
        obj = _parse_payload(
            payload,
            {"v", "announcement_hash", "signer", "z"})
        z = None
        if obj is not None and obj["signer"] == sender and \
                obj["announcement_hash"] == event["announcement_hash"]:
            try:
                z = dkg_transport._decode_scalar(obj["z"])
            except ValueError:
                z = None
            if z is not None and not 1 <= z < _N:
                z = None
        if z is None:
            signing["poisoned"][sender] = \
                "malformed announcement share"
            return "conflict"
        prior = signing["shares"].get(sender)
        if prior is not None:
            if prior != z:
                signing["poisoned"][sender] = \
                    "conflicting announcement shares"
                return "conflict"
            return "duplicate"
        signing["shares"][sender] = z
        return "accepted"

    def _receive_signing(self, env):
        signing = self._event["signing"]
        got = self._channel_receive(
            signing["channel"], env, signing["poisoned"])
        if got["status"] in ("duplicate", "equivocation"):
            return {"status": got["status"], "kind": got["kind"],
                    "sender": got["sender"]}
        kind, sender = got["kind"], got["sender"]
        expected = {"sign_commitment": PHASE_SIGN_COMMITMENT,
                    "announcement_share": PHASE_ANNOUNCEMENT_SHARE}
        if kind not in expected or got["phase"] != expected[kind]:
            return {"status": "ignored", "kind": kind, "sender": sender}
        if sender not in signing["signer_ids"]:
            return {"status": "ignored", "kind": kind, "sender": sender}
        if kind == "sign_commitment":
            slot = sign_commitment_slot(sender)
            recorded = signing["commitments"]
            record = self._record_sign_commitment
        else:
            slot = announcement_share_slot(sender)
            recorded = signing["shares"]
            record = self._record_announcement_share
        if signing["board"] is not None:
            gated = self._check_board(
                signing["board"], kind, sender, slot,
                got["payload"], transport.envelope_hash(env),
                signing["poisoned"], sender in recorded,
                lambda payload: record(sender, payload))
            if gated is not None:
                return {"status": gated, "kind": kind,
                        "sender": sender}
        return {"status": record(sender, got["payload"]),
                "kind": kind, "sender": sender}

    def _record_attestation_share(self, sender, payload):
        event = self._event
        attestation = event["attestation"]
        obj = _parse_payload(
            payload,
            {"v", "announcement_hash", "signer", "step", "user_sats",
             "hp_sats", "signer_ids", "z"})
        z = None
        if obj is not None and obj["signer"] == sender \
                and obj["announcement_hash"] == \
                event["announcement_hash"] \
                and obj["step"] == attestation["step"] \
                and obj["user_sats"] == attestation["user_sats"] \
                and obj["hp_sats"] == attestation["hp_sats"] \
                and obj["signer_ids"] == attestation["signer_ids"]:
            try:
                z = dkg_transport._decode_scalar(obj["z"])
            except ValueError:
                z = None
            if z is not None and not 1 <= z < _N:
                z = None
        if z is None:
            attestation["poisoned"][sender] = \
                "malformed or session-disagreeing attestation share"
            return "conflict"
        prior = attestation["shares"].get(sender)
        if prior is not None:
            if prior != z:
                attestation["poisoned"][sender] = \
                    "conflicting attestation shares"
                return "conflict"
            return "duplicate"
        attestation["shares"][sender] = z
        return "accepted"

    def _receive_attestation(self, env):
        attestation = self._event["attestation"]
        got = self._channel_receive(
            attestation["channel"], env, attestation["poisoned"])
        if got["status"] in ("duplicate", "equivocation"):
            return {"status": got["status"], "kind": got["kind"],
                    "sender": got["sender"]}
        kind, sender = got["kind"], got["sender"]
        if kind != "attest_share" or got["phase"] != PHASE_ATTEST_SHARE:
            return {"status": "ignored", "kind": kind, "sender": sender}
        if sender not in attestation["signer_ids"]:
            return {"status": "ignored", "kind": kind, "sender": sender}
        # A restored session that has not re-opened its
        # binding yet holds _BOARD_UNASKED, not a board: it
        # judges boardless until the re-open reattaches one
        # (mixed board/boardless is a liveness failure).
        if isinstance(attestation["board"],
                      bulletin_board.BulletinBoard):
            gated = self._check_board(
                attestation["board"], kind, sender,
                attest_share_slot(sender), got["payload"],
                transport.envelope_hash(env),
                attestation["poisoned"],
                sender in attestation["shares"],
                lambda payload: self._record_attestation_share(
                    sender, payload))
            if gated is not None:
                return {"status": gated, "kind": kind,
                        "sender": sender}
        return {"status": self._record_attestation_share(
                    sender, got["payload"]),
                "kind": kind, "sender": sender}

    def _record_round_commitment(self, sender, payload):
        signing = self._round_signing
        obj = _parse_payload(
            payload,
            {"v", "unsigned_round_hash", "signer", "hiding",
             "binding"})
        commitment = None
        if obj is not None and obj["signer"] == sender and \
                obj["unsigned_round_hash"] == \
                signing["unsigned_round_hash"]:
            try:
                hiding = dkg_transport._decode_point(obj["hiding"])
                binding = dkg_transport._decode_point(obj["binding"])
            except ValueError:
                hiding = binding = None
            if hiding is not None and binding is not None:
                commitment = (hiding, binding)
        if commitment is None:
            signing["poisoned"][sender] = \
                "malformed round commitment"
            return "conflict"
        prior = signing["commitments"].get(sender)
        if prior is not None:
            if prior != commitment:
                signing["poisoned"][sender] = \
                    "conflicting round commitments"
                return "conflict"
            return "duplicate"
        signing["commitments"][sender] = commitment
        return "accepted"

    def _record_round_share(self, sender, payload):
        signing = self._round_signing
        obj = _parse_payload(
            payload,
            {"v", "unsigned_round_hash", "signer", "z"})
        z = None
        if obj is not None and obj["signer"] == sender and \
                obj["unsigned_round_hash"] == \
                signing["unsigned_round_hash"]:
            try:
                z = dkg_transport._decode_scalar(obj["z"])
            except ValueError:
                z = None
            if z is not None and not 1 <= z < _N:
                z = None
        if z is None:
            signing["poisoned"][sender] = "malformed round share"
            return "conflict"
        prior = signing["shares"].get(sender)
        if prior is not None:
            if prior != z:
                signing["poisoned"][sender] = \
                    "conflicting round shares"
                return "conflict"
            return "duplicate"
        signing["shares"][sender] = z
        return "accepted"

    def _receive_round(self, env):
        signing = self._round_signing
        got = self._channel_receive(
            signing["channel"], env, signing["poisoned"])
        if got["status"] in ("duplicate", "equivocation"):
            return {"status": got["status"], "kind": got["kind"],
                    "sender": got["sender"]}
        kind, sender = got["kind"], got["sender"]
        expected = {"round_commitment": PHASE_ROUND_COMMITMENT,
                    "round_share": PHASE_ROUND_SHARE}
        if kind not in expected or got["phase"] != expected[kind]:
            return {"status": "ignored", "kind": kind, "sender": sender}
        if sender not in signing["signer_ids"]:
            return {"status": "ignored", "kind": kind, "sender": sender}
        if kind == "round_commitment":
            slot = round_commitment_slot(sender)
            recorded = signing["commitments"]
            record = self._record_round_commitment
        else:
            slot = round_share_slot(sender)
            recorded = signing["shares"]
            record = self._record_round_share
        if signing["board"] is not None:
            gated = self._check_board(
                signing["board"], kind, sender, slot,
                got["payload"], transport.envelope_hash(env),
                signing["poisoned"], sender in recorded,
                lambda payload: record(sender, payload))
            if gated is not None:
                return {"status": gated, "kind": kind,
                        "sender": sender}
        return {"status": record(sender, got["payload"]),
                "kind": kind, "sender": sender}
