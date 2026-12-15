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
# not Byzantine agreement (all inherited from transport.py /
# dkg_transport.py, including absence being unprovable and
# Joint-Feldman selective-abort bias). Operator state is
# in-memory only: nothing here persists a key share, a burned
# nonce or a used event id across process restarts, and a
# restarted operator that re-ran a ceremony or re-attested an
# event would break the one-shot discipline -- persistence
# with burn-before-reveal ordering is required before any
# real deployment and is not claimed here. The stress tier
# remains a booking rule, not an L1 lock. Identity keys are
# long-term with no rotation defined.
#
# Test only. No mainnet keys, no real funds, no real value.

import copy
import hashlib
import json

from . import dkg_transport, frost, threshold_dlc as td, transport
from .bip340 import _N

PHASE_SIGN_COMMITMENT = 1
PHASE_ANNOUNCEMENT_SHARE = 2
PHASE_ATTEST_SHARE = 1


class TierOperatorError(Exception):
    pass


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode()


def _parse_payload(payload, fields):
    try:
        obj = json.loads(payload.decode())
    except (UnicodeDecodeError, json.JSONDecodeError):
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
    key DKG, event-nonce DKG, announcement signing, or
    attestation. An envelope for any other session -- another
    tier, event, attempt or roster -- is refused, so replay
    across those boundaries fails here even before the
    transport's own session check.
    """

    def __init__(self, roster, operator_id, identity_secret, tier,
                 *, key_epoch=1, key_coeffs=None):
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
        self.roster = roster
        self.operator_id = operator_id
        self.tier = tier
        self.threshold = td.TIER_THRESHOLDS[tier]
        self.key_epoch = key_epoch
        self._identity_secret = bytes(identity_secret)
        key_session = transport.session_id(
            roster, "tier-key-dkg",
            _canonical({"tier": tier, "key_epoch": key_epoch}))
        self._key_dkg = dkg_transport.DkgOperator(
            roster, key_session, operator_id, identity_secret,
            self.threshold, coeffs=key_coeffs)
        self._key_share = None
        self._key_transcript = None
        self._key_verification = None
        self._event = None
        self._used_event_ids = set()
        self.equivocations = []

    # -- key ceremony (once per tier/key epoch) --------------------

    def key_broadcast_commitment(self, **hooks):
        return self._key_dkg.broadcast_commitment(**hooks)

    def key_close_commitment_phase(self):
        self._key_dkg.close_commitment_phase()

    def key_send_shares(self, **hooks):
        return self._key_dkg.send_shares(**hooks)

    def key_close_share_phase(self, **hooks):
        return self._key_dkg.close_share_phase(**hooks)

    def key_close_complaint_phase(self):
        self._key_dkg.close_complaint_phase()

    def key_respond_to_complaints(self, **hooks):
        return self._key_dkg.respond_to_complaints(**hooks)

    def key_close_response_phase(self):
        self._key_dkg.close_response_phase()

    def finalize_key(self):
        """Finalize the tier-key DKG; returns the transcript.
        The key share is then reused for every event this
        operator serves under this key epoch."""
        share, transcript = self._key_dkg.finalize()
        if self._key_share is None:
            self._key_verification = _decode_verification_shares(
                transcript, share)
            self._key_share = share
            self._key_transcript = transcript
        return copy.deepcopy(transcript)

    @property
    def tier_pubkey(self):
        """Even-y compressed tier pubkey hex, after finalize_key."""
        if self._key_share is None:
            raise TierOperatorError("tier key not finalized yet")
        return td._even_compressed(self._key_share.group_pubkey)

    # -- event lifecycle ---------------------------------------------

    def begin_event(self, *, event_id, vault_id_hex, currency,
                    maturity, announced_at, nonce_coeffs=None):
        """Start one settlement event: fresh event-nonce DKG.

        The terms are the agreement: every operator must begin
        with identical terms or their nonce sessions (and then
        announcements) diverge visibly. An event_id is used at
        most once by this operator, ever -- re-running an event
        would put a second nonce ceremony under one event name
        and invite replay between them."""
        if self._key_share is None:
            raise TierOperatorError(
                "finalize the tier key before beginning an event")
        if self._event is not None:
            raise TierOperatorError(
                "an event is already active; close it first")
        if not isinstance(event_id, str) or not event_id:
            raise TierOperatorError("event_id must be non-empty")
        if event_id in self._used_event_ids:
            raise TierOperatorError(
                f"event_id {event_id!r} already used by this "
                "operator; refusing a second nonce ceremony "
                "under one event name")
        if currency not in ("USD", "EUR"):
            raise TierOperatorError(f"unknown currency {currency!r}")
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
        nonce_session = transport.session_id(
            self.roster, "event-nonce-dkg", _canonical(terms))
        self._used_event_ids.add(event_id)
        self._event = {
            "terms": terms,
            "nonce_dkg": dkg_transport.DkgOperator(
                self.roster, nonce_session, self.operator_id,
                self._identity_secret, self.threshold,
                coeffs=nonce_coeffs),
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

    def _require_event(self):
        if self._event is None:
            raise TierOperatorError("no active event")
        return self._event

    def event_broadcast_commitment(self, **hooks):
        return self._require_event()["nonce_dkg"] \
            .broadcast_commitment(**hooks)

    def event_close_commitment_phase(self):
        self._require_event()["nonce_dkg"].close_commitment_phase()

    def event_send_shares(self, **hooks):
        return self._require_event()["nonce_dkg"].send_shares(**hooks)

    def event_close_share_phase(self, **hooks):
        return self._require_event()["nonce_dkg"] \
            .close_share_phase(**hooks)

    def event_close_complaint_phase(self):
        self._require_event()["nonce_dkg"].close_complaint_phase()

    def event_respond_to_complaints(self, **hooks):
        return self._require_event()["nonce_dkg"] \
            .respond_to_complaints(**hooks)

    def event_close_response_phase(self):
        self._require_event()["nonce_dkg"].close_response_phase()

    def finalize_event(self):
        """Finalize the nonce DKG and build the announcement
        locally from this operator's two group keys. Returns
        the announcement; operators agree iff theirs are equal."""
        event = self._require_event()
        share, transcript = event["nonce_dkg"].finalize()
        if event["announcement"] is not None:
            return copy.deepcopy(event["announcement"])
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
            "grid": {"steps": td.GRID_STEPS,
                     "step_bps": td.GRID_STEP_BPS,
                     "range_min_bps": td.RANGE_MIN_BPS,
                     "range_max_bps": td.RANGE_MAX_BPS},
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
        event = self._require_event()
        if event["attestation_secret"] is None and not abandon:
            raise TierOperatorError(
                "attestation not aggregated; pass abandon=True to "
                "close the event without it")
        self._event = None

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
        a signer, else None (observer/aggregator)."""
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
        event["used_attempts"].add(attempt)
        channel = _Channel(self, "announcement-signing", _canonical({
            "announcement_hash": event["announcement_hash"],
            "signer_ids": signer_ids, "attempt": attempt}))
        signing = {
            "channel": channel, "signer_ids": signer_ids,
            "attempt": attempt, "commitments": {}, "shares": {},
            "poisoned": {}, "session": None, "share_sent": False,
        }
        event["signing"] = signing
        if self.operator_id not in signer_ids:
            return None
        session = frost.SigningSession(self._key_share)
        signing["session"] = session
        signing["commitments"][self.operator_id] = session.commitment
        payload = _canonical({
            "v": 1, "announcement_hash": event["announcement_hash"],
            "signer": self.operator_id,
            "hiding": dkg_transport._encode_point(
                session.commitment[0]),
            "binding": dkg_transport._encode_point(
                session.commitment[1])})
        return channel.sender.send(
            "sign_commitment", transport.BROADCAST, payload,
            phase=PHASE_SIGN_COMMITMENT)

    def announcement_share_envelope(self, *, share_override=None):
        """Broadcast this signer's announcement signature share.
        Requires every signer's commitment first: the binding
        factors commit to the whole commitment list, so a share
        computed early would verify against nothing.
        `share_override` is a dishonest-signer test hook."""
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
        return signing["channel"].sender.send(
            "announcement_share", transport.BROADCAST, payload,
            phase=PHASE_ANNOUNCEMENT_SHARE)

    def abort_announcement_signing(self):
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
        event["signing"] = None
        return copy.deepcopy(signed)

    # -- attestation over transport ------------------------------------

    def open_attestation(self, *, step, user_sats, hp_sats,
                         signer_ids, share_override=None):
        """Open the event's one attestation session. Returns this
        operator's broadcast attestation-share envelope if it is
        a signer (burning its nonce share), else None. The
        announcement must already be signed locally, and the
        signer set/outcome are bound into the session before
        anyone reveals, so shares for another outcome or set
        replay into nothing."""
        event = self._require_event()
        if event["announcement"] is None:
            raise TierOperatorError("finalize the event first")
        if event["signed_announcement"] is None:
            raise TierOperatorError(
                "announcement not signed yet; refusing to attest "
                "(nonce share not burned)")
        if event["attestation"] is not None:
            raise TierOperatorError(
                "the attestation session for this event is already "
                "open; one event, one outcome, one signer set")
        signer_ids = self._validate_signer_ids(signer_ids)
        try:
            td._outcome_message(event["announcement"], step,
                                user_sats, hp_sats)
        except td.ThresholdDlcError as exc:
            raise TierOperatorError(str(exc)) from None
        channel = _Channel(self, "attestation", _canonical({
            "announcement_hash": event["announcement_hash"],
            "step": step, "user_sats": user_sats,
            "hp_sats": hp_sats, "signer_ids": signer_ids}))
        attestation = {
            "channel": channel, "signer_ids": signer_ids,
            "step": step, "user_sats": user_sats, "hp_sats": hp_sats,
            "shares": {}, "poisoned": {},
        }
        event["attestation"] = attestation
        if self.operator_id not in signer_ids:
            return None
        z = event["participant"].attestation_share(
            event["announcement"], step=step, user_sats=user_sats,
            hp_sats=hp_sats, signer_ids=signer_ids)
        if share_override is not None:
            z = share_override
        attestation["shares"][self.operator_id] = z
        payload = _canonical({
            "v": 1, "announcement_hash": event["announcement_hash"],
            "signer": self.operator_id, "step": step,
            "user_sats": user_sats, "hp_sats": hp_sats,
            "signer_ids": signer_ids,
            "z": dkg_transport._encode_scalar(z)})
        return channel.sender.send(
            "attest_share", transport.BROADCAST, payload,
            phase=PHASE_ATTEST_SHARE)

    def aggregate_attestation(self):
        """Aggregate the attestation secret from received shares,
        with per-share verification. Idempotent."""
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
        return secret

    # -- receiving --------------------------------------------------------

    def receive(self, env):
        """Route one envelope to the session it belongs to.

        Returns {"status": ..., "kind": ..., "sender": ...} with
        status accepted/duplicate/ignored/conflict/equivocation.
        TransportError propagates for unverifiable envelopes;
        TierOperatorError for an envelope whose session is none
        of this operator's live sessions (replay across tiers,
        events, attempts or outcomes)."""
        if not isinstance(env, dict) \
                or not isinstance(env.get("session"), str):
            raise TierOperatorError("envelope carries no session")
        session = env["session"]
        if session == self._key_dkg.session:
            return self._key_dkg.receive(env)
        event = self._event
        if event is not None:
            if session == event["nonce_dkg"].session:
                return event["nonce_dkg"].receive(env)
            if event["signing"] is not None and session == \
                    event["signing"]["channel"].session:
                return self._receive_signing(env)
            if event["attestation"] is not None and session == \
                    event["attestation"]["channel"].session:
                return self._receive_attestation(env)
        raise TierOperatorError(
            "envelope session is not one of this operator's live "
            "sessions (replay across tier/event/attempt/outcome "
            "refused)")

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

    def _receive_signing(self, env):
        event = self._event
        signing = event["signing"]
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
            obj = _parse_payload(
                got["payload"],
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
                return {"status": "conflict", "kind": kind,
                        "sender": sender}
            prior = signing["commitments"].get(sender)
            if prior is not None:
                if prior != commitment:
                    signing["poisoned"][sender] = \
                        "conflicting sign commitments"
                    return {"status": "conflict", "kind": kind,
                            "sender": sender}
                return {"status": "duplicate", "kind": kind,
                        "sender": sender}
            signing["commitments"][sender] = commitment
            return {"status": "accepted", "kind": kind, "sender": sender}
        obj = _parse_payload(
            got["payload"],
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
            return {"status": "conflict", "kind": kind,
                    "sender": sender}
        prior = signing["shares"].get(sender)
        if prior is not None:
            if prior != z:
                signing["poisoned"][sender] = \
                    "conflicting announcement shares"
                return {"status": "conflict", "kind": kind,
                        "sender": sender}
            return {"status": "duplicate", "kind": kind,
                    "sender": sender}
        signing["shares"][sender] = z
        return {"status": "accepted", "kind": kind, "sender": sender}

    def _receive_attestation(self, env):
        event = self._event
        attestation = event["attestation"]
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
        obj = _parse_payload(
            got["payload"],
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
            return {"status": "conflict", "kind": kind,
                    "sender": sender}
        prior = attestation["shares"].get(sender)
        if prior is not None:
            if prior != z:
                attestation["poisoned"][sender] = \
                    "conflicting attestation shares"
                return {"status": "conflict", "kind": kind,
                        "sender": sender}
            return {"status": "duplicate", "kind": kind,
                    "sender": sender}
        attestation["shares"][sender] = z
        return {"status": "accepted", "kind": kind, "sender": sender}
