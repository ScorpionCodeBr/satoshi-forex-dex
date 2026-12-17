# Per-operator cohort DKG and share exchange (slice A15, the
# last named hole of sub-item 4; DECISIONS.md sections 31 and
# 33). threshold_cohort.py proved the cohort share math with one
# process holding all seven shares, and cohort_transport.py
# floods the signed announcements and reveals -- but between
# those two, the cohort DKG and the attestation-share exchange
# themselves were still one object. This module closes that gap
# with the mechanism already in force for the per-vault tiers,
# not a new protocol:
#
# - The DKG is dkg_transport.DkgOperator, the same dealerless
#   Joint-Feldman DKG tier_operator.py runs: every operator
#   deals its own polynomial, Feldman commitments plus a Schnorr
#   proof of knowledge of the constant term (no rogue-key
#   cancellation), private shares encrypted per recipient,
#   public complaint round, dealer-broadcast repair or
#   disqualification, fewer than `threshold` qualified dealers
#   aborts. There is no trusted dealer and no dealer who
#   distributes and deletes: no object here ever holds another
#   operator's polynomial, key share or cohort-nonce share, and
#   the group secret exists in no object at all. It is
#   Joint-Feldman, not full GJKR -- a rushing dealer can still
#   selectively abort, so the group key is not claimed uniform
#   (frost.py and dkg_transport.py state the bound).
# - The tier-key ceremony derives its session exactly as
#   tier_operator.py does (purpose "tier-key-dkg", tier and key
#   epoch), because it is the same long-term tier key; one
#   ceremony per epoch, whichever object runs it. The cohort
#   nonce is a second, fresh DKG per cohort, its session bound
#   to the cohort terms (tier, key epoch, pinned tier pubkey,
#   currency, maturity, announced_at) and to nothing about any
#   vault -- the terms cannot name one.
# - Announcement signing and the attestation-share exchange run
#   over transport.py's authenticated envelopes with
#   tier_operator.py's rules: signer sets validated (distinct
#   roster ids, at least the tier threshold) before any session
#   opens or any share burns, exact payload fields, per-share
#   verification against the DKG transcripts' verification
#   shares before aggregation (identifiable abort, the bad
#   signer named), conflicting payloads from one sender poison
#   that sender in the session, replay across tier/cohort/
#   attempt refused at routing, an identical redelivery an
#   idempotent duplicate.
#
# One deliberate difference from the per-vault attestation, and
# why. tier_operator.py binds the outcome into the attestation
# session, so a share for another outcome is an unknown session
# and is refused unread. A cohort nonce attests exactly one
# public bucket ever, and the double reveal is the catastrophic
# case (two valid shares from one signer under one nonce leak
# that signer's key share; two tier reveals leak the tier key,
# which is why cohort_transport.py excludes the tier on reveal
# equivocation). So this session binds the announcement only
# and the payload names bucket and signer set: a share for
# another bucket or signer set is refused by name and kept as
# signed evidence, judged cryptographically (a valid second
# share is proof of double reveal, an invalid one is a signed
# attempt), and the sender is poisoned either way. That costs
# no liveness an honest session had: the Lagrange coefficients
# fix the signer set before anyone reveals, so every signer in
# the set is needed and a poisoned signer blocks exactly what
# withholding would have blocked.
#
# Threshold and liveness, precisely. Below threshold nothing
# opens and nothing burns. An operator that is down before the
# signer set is agreed simply is not in it -- five of seven
# (six stress) attest without it, and it can still aggregate
# later as an observer. A signer who goes down after the set is
# fixed and shares have burned cannot be substituted: the
# burned shares are coefficients of that set, and a second
# reveal under one cohort nonce is the leak above. Agreeing the
# bucket and the signer set is the caller's consensus problem
# (liveness.py / consensus_qc.py for the price; this module
# takes the agreed pair and refuses everything else).
#
# Honest limits. Emulation, labelled: tests run seven logical
# operators in one physical process over caller-delivered
# envelopes, which proves the protocol state separation and the
# cryptography, not real operator independence -- one host, one
# memory space, no sockets, discovery, spam limits or clock
# skew. Boardless: broadcast is transport's addressed-to-all,
# so DKG finalization assumes broadcasts reach every honest
# operator before the phase deadlines, and equivocation
# evidence disqualifies or poisons only for operators who
# actually receive both envelopes (tier_operator.py's optional
# bulletin board is not wired here). In-memory: no encrypted
# state file, no burn-before-reveal durability, no resharing or
# roster rotation -- a restart loses this operator's shares and
# its used-cohort memory, so it cannot resume a cohort and must
# never be reconstructed under the same identity for one; the
# durable operator is tier_operator.py and folding cohorts into
# it is the named remainder, not a claim here. One active cohort
# at a time per operator object. Privacy, precisely: nothing on
# this wire names a vault, entry, notional or party; chain
# amounts and timing stay public. Non-singling-out by the
# oracle, not anonymity.
#
# Test only. No mainnet keys, no real funds, no live oracle.

import copy
import hashlib
import json

from . import (cohort_attestation as cohort, dkg_transport, frost,
               threshold_cohort as tc, threshold_dlc as td,
               tier_operator, transport)
from .bip340 import _N

PHASE_SIGN_COMMITMENT = tier_operator.PHASE_SIGN_COMMITMENT
PHASE_ANNOUNCEMENT_SHARE = tier_operator.PHASE_ANNOUNCEMENT_SHARE
PHASE_ATTEST_SHARE = tier_operator.PHASE_ATTEST_SHARE


class CohortOperatorError(Exception):
    pass


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode()


class CohortOperator:
    """One operator's state for one tier's cohorts.

    Holds only its own identity secret, its own tier-key share
    (after the key ceremony) and, per cohort, its own cohort-
    nonce share. Everything else arrives as transport envelopes
    through `receive`, routed by session: key DKG, cohort-nonce
    DKG, announcement signing, or attestation. An envelope for
    any other session -- another tier, cohort or attempt -- is
    refused, so replay across those boundaries fails here even
    before the transport's own session check."""

    def __init__(self, roster, operator_id, identity_secret, tier,
                 *, key_epoch=1, key_coeffs=None):
        if tier not in td.TIER_THRESHOLDS:
            raise CohortOperatorError(f"unknown tier {tier!r}")
        if sorted(roster.pubkeys) != list(
                range(1, td.PARTICIPANTS + 1)):
            raise CohortOperatorError(
                f"roster ids must be exactly 1..{td.PARTICIPANTS}")
        if operator_id not in roster:
            raise CohortOperatorError("operator is not in the roster")
        if not isinstance(key_epoch, int) \
                or isinstance(key_epoch, bool) or key_epoch < 1:
            raise CohortOperatorError(
                "key_epoch must be a positive int")
        self.roster = roster
        self.operator_id = operator_id
        self.tier = tier
        self.threshold = td.TIER_THRESHOLDS[tier]
        self.key_epoch = key_epoch
        self._identity_secret = identity_secret
        # The tier-key ceremony tier_operator.py already defines,
        # session for session: same long-term key, not a cohort
        # key beside it.
        key_session = transport.session_id(
            roster, "tier-key-dkg",
            _canonical({"tier": tier, "key_epoch": key_epoch}))
        self._key_dkg = dkg_transport.DkgOperator(
            roster, key_session, operator_id, identity_secret,
            self.threshold, coeffs=key_coeffs)
        self._key_share = None
        self._key_transcript = None
        self._key_verification = None
        self._cohort = None
        self._used_event_ids = set()
        self.equivocations = []

    # -- tier-key ceremony (dkg_transport, tier_operator shape) --

    def _require_key_ceremony(self):
        if self._key_share is not None:
            raise CohortOperatorError(
                "tier key already finalized for this epoch; "
                "refusing to re-run its ceremony")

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
        This operator's key share never leaves the object."""
        if self._key_share is not None:
            return copy.deepcopy(self._key_transcript)
        share, transcript = self._key_dkg.finalize()
        self._key_verification = \
            tier_operator._decode_verification_shares(
                transcript, share)
        self._key_share = share
        self._key_transcript = transcript
        return copy.deepcopy(transcript)

    @property
    def tier_pubkey(self):
        if self._key_share is None:
            raise CohortOperatorError("tier key not finalized yet")
        return td._even_compressed(self._key_share.group_pubkey)

    # -- one cohort: fresh nonce DKG ------------------------------

    def begin_cohort(self, *, currency, maturity, announced_at,
                     nonce_coeffs=None):
        """Start one cohort: fresh cohort-nonce DKG.

        The terms are the agreement: every operator must begin
        with identical terms or their nonce sessions (and then
        announcements) diverge visibly. The event id is derived
        from (currency, maturity) and used at most once by this
        operator -- a second nonce ceremony under one cohort name
        would invite replay between them and a second signed
        pair for one cohort. Off-schedule terms refuse before
        any DKG state exists."""
        if self._key_share is None:
            raise CohortOperatorError(
                "finalize the tier key before beginning a cohort")
        if self._cohort is not None:
            raise CohortOperatorError(
                "a cohort is already active; close it first")
        failures = []
        tc._check_schedule(currency, maturity, announced_at,
                           failures)
        if failures:
            raise CohortOperatorError(
                f"off-schedule cohort: {failures}")
        event_id = tc.cohort_event_id(currency, maturity)
        if event_id in self._used_event_ids:
            raise CohortOperatorError(
                f"cohort {event_id!r} already used by this "
                "operator; refusing a second nonce ceremony "
                "under one cohort name")
        terms = {
            "tier": self.tier, "key_epoch": self.key_epoch,
            "oracle_pubkey": self.tier_pubkey,
            "event_id": event_id, "currency": currency,
            "maturity": maturity, "announced_at": announced_at,
        }
        nonce_session = transport.session_id(
            self.roster, "cohort-nonce-dkg", _canonical(terms))
        nonce_dkg = dkg_transport.DkgOperator(
            self.roster, nonce_session, self.operator_id,
            self._identity_secret, self.threshold,
            coeffs=nonce_coeffs)
        self._used_event_ids.add(event_id)
        self._cohort = {
            "terms": terms, "nonce_dkg": nonce_dkg,
            "nonce_share": None, "nonce_transcript": None,
            "announcement": None, "announcement_hash": None,
            "participant": None, "verification_shares": None,
            "signing": None, "used_attempts": set(),
            "signed_announcement": None, "attestation": None,
            "attestation_secret": None,
        }

    def _require_cohort(self):
        if self._cohort is None:
            raise CohortOperatorError("no cohort active")
        return self._cohort

    def _require_cohort_dkg(self):
        event = self._require_cohort()
        if event["announcement"] is not None:
            raise CohortOperatorError(
                "cohort nonce already finalized; refusing to "
                "re-run its DKG")
        return event["nonce_dkg"]

    def cohort_broadcast_commitment(self, **hooks):
        return self._require_cohort_dkg().broadcast_commitment(
            **hooks)

    def cohort_close_commitment_phase(self):
        self._require_cohort_dkg().close_commitment_phase()

    def cohort_send_shares(self, **hooks):
        return self._require_cohort_dkg().send_shares(**hooks)

    def cohort_close_share_phase(self, **hooks):
        return self._require_cohort_dkg().close_share_phase(**hooks)

    def cohort_close_complaint_phase(self):
        self._require_cohort_dkg().close_complaint_phase()

    def cohort_respond_to_complaints(self, **hooks):
        return self._require_cohort_dkg().respond_to_complaints(
            **hooks)

    def cohort_close_response_phase(self):
        self._require_cohort_dkg().close_response_phase()

    def finalize_cohort(self):
        """Finalize the nonce DKG and build the announcement
        locally from this operator's two group keys. Operators
        agree iff their announcements are equal; the announcement
        names event, currency, maturity and grid, never a vault."""
        event = self._require_cohort()
        if event["announcement"] is not None:
            return copy.deepcopy(event["announcement"])
        share, transcript = event["nonce_dkg"].finalize()
        if share.group_pubkey == self._key_share.group_pubkey:
            raise CohortOperatorError("cohort nonce equals tier key")
        nonce_verification = \
            tier_operator._decode_verification_shares(
                transcript, share)
        terms = event["terms"]
        announcement = {
            "version": tc.ANNOUNCEMENT_VERSION,
            "kind": "sfd_threshold_cohort_announcement",
            "tier": self.tier, "threshold": self.threshold,
            "participants": td.PARTICIPANTS,
            "event_id": terms["event_id"],
            "currency": terms["currency"],
            "maturity": terms["maturity"],
            "announced_at": terms["announced_at"],
            "oracle_pubkey": self.tier_pubkey,
            "nonce_pubkey": td._even_compressed(share.group_pubkey),
            "grid": dict(cohort.GRID_DESCRIPTOR),
        }
        failures = tc.verify_announcement(announcement)
        if failures:
            raise CohortOperatorError(
                f"locally built announcement unusable: {failures}")
        event["nonce_share"] = share
        event["nonce_transcript"] = transcript
        event["announcement"] = announcement
        event["announcement_hash"] = hashlib.sha256(
            tc.announcement_signing_bytes(announcement)).hexdigest()
        event["participant"] = tc.CohortParticipant(
            self.tier, self._key_share, share)
        event["verification_shares"] = {
            i: (self._key_verification[i], nonce_verification[i])
            for i in range(1, td.PARTICIPANTS + 1)}
        return copy.deepcopy(announcement)

    @property
    def announcement(self):
        event = self._require_cohort()
        if event["announcement"] is None:
            raise CohortOperatorError("cohort not finalized yet")
        return copy.deepcopy(event["announcement"])

    @property
    def signed_announcement(self):
        event = self._require_cohort()
        if event["signed_announcement"] is None:
            raise CohortOperatorError(
                "announcement not signed yet")
        return copy.deepcopy(event["signed_announcement"])

    @property
    def burned(self):
        event = self._require_cohort()
        return bool(event["participant"]
                    and event["participant"].burned)

    def close_cohort(self, *, abandon=False):
        """End the active cohort so the next can begin. Refuses
        to silently drop a cohort whose attestation was never
        aggregated; the cohort nonce is never reused either way
        and its event id stays used."""
        event = self._require_cohort()
        if event["attestation_secret"] is None and not abandon:
            raise CohortOperatorError(
                "attestation not aggregated; pass abandon=True "
                "to close the cohort without it")
        self._cohort = None

    def _validate_signer_ids(self, signer_ids):
        signer_ids = list(signer_ids)
        if len(set(signer_ids)) != len(signer_ids) or any(
                not isinstance(i, int) or isinstance(i, bool)
                or i not in self.roster for i in signer_ids):
            raise CohortOperatorError(
                "signer ids must be distinct roster ids")
        if len(signer_ids) < self.threshold:
            raise CohortOperatorError(
                f"{len(signer_ids)} signers below the {self.tier} "
                f"threshold {self.threshold}; refusing before any "
                "session opens or share burns")
        return sorted(signer_ids)

    # -- announcement signing over transport ----------------------

    def open_announcement_signing(self, signer_ids, *, attempt=1):
        """Open one announcement-signing attempt. Returns this
        operator's broadcast nonce-commitment envelope if it is
        a signer, else None (observer/aggregator). Fresh signing
        nonces only; the cohort nonce share is never touched."""
        event = self._require_cohort()
        if event["announcement"] is None:
            raise CohortOperatorError("finalize the cohort first")
        if event["signed_announcement"] is not None:
            raise CohortOperatorError(
                "announcement already signed; a second signing "
                "session certifies nothing")
        if event["participant"].burned:
            raise CohortOperatorError(
                "this operator already attested; announcement "
                "signing is closed for this cohort")
        if event["signing"] is not None:
            raise CohortOperatorError(
                "an announcement-signing attempt is already "
                "open; abort it before retrying")
        if not isinstance(attempt, int) \
                or isinstance(attempt, bool) or attempt < 1:
            raise CohortOperatorError(
                "attempt must be a positive int")
        if attempt in event["used_attempts"]:
            raise CohortOperatorError(
                f"signing attempt {attempt} already used; retry "
                "under a new attempt number so dead shares "
                "replay into nothing")
        signer_ids = self._validate_signer_ids(signer_ids)
        channel = tier_operator._Channel(
            self, "cohort-announcement-signing", _canonical({
                "announcement_hash": event["announcement_hash"],
                "signer_ids": signer_ids, "attempt": attempt}))
        event["used_attempts"].add(attempt)
        signing = {"channel": channel, "signer_ids": signer_ids,
                   "attempt": attempt, "commitments": {},
                   "shares": {}, "poisoned": {}, "session": None,
                   "share_sent": False}
        event["signing"] = signing
        if self.operator_id not in signer_ids:
            return None
        session = frost.SigningSession(self._key_share)
        signing["session"] = session
        signing["commitments"][self.operator_id] = session.commitment
        payload = _canonical({
            "v": 1,
            "announcement_hash": event["announcement_hash"],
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
        Requires every signer's commitment first.
        `share_override` is a dishonest-signer test hook."""
        event = self._require_cohort()
        signing = event["signing"]
        if signing is None or signing["session"] is None:
            raise CohortOperatorError(
                "no open announcement-signing attempt as signer")
        if signing["share_sent"]:
            raise CohortOperatorError(
                "announcement share already sent for this attempt")
        missing = [i for i in signing["signer_ids"]
                   if i not in signing["commitments"]]
        if missing:
            raise CohortOperatorError(
                f"commitments still missing from signers {missing}")
        signing["share_sent"] = True
        z = signing["session"].sign_share(
            tc.announcement_signing_bytes(event["announcement"]),
            signing["commitments"])
        if share_override is not None:
            z = share_override
        signing["shares"][self.operator_id] = z
        payload = _canonical({
            "v": 1,
            "announcement_hash": event["announcement_hash"],
            "signer": self.operator_id,
            "z": dkg_transport._encode_scalar(z)})
        return signing["channel"].sender.send(
            "announcement_share", transport.BROADCAST, payload,
            phase=PHASE_ANNOUNCEMENT_SHARE)

    def abort_announcement_signing(self):
        event = self._require_cohort()
        if event["signed_announcement"] is not None:
            raise CohortOperatorError("announcement already signed")
        if event["signing"] is None:
            raise CohortOperatorError(
                "no announcement-signing attempt open")
        event["signing"] = None

    def aggregate_announcement(self):
        """Aggregate the signed announcement from received shares.
        Per-share verification first (identifiable abort), then
        threshold_cohort's full signed-announcement check, which
        also refuses an R colliding with a pinned point."""
        event = self._require_cohort()
        if event["signed_announcement"] is not None:
            return copy.deepcopy(event["signed_announcement"])
        signing = event["signing"]
        if signing is None:
            raise CohortOperatorError(
                "no announcement-signing attempt open")
        if signing["poisoned"]:
            raise CohortOperatorError(
                "announcement signing poisoned by conflicting "
                f"payloads from {sorted(signing['poisoned'])}; "
                "abort and retry under a new attempt")
        missing = [i for i in signing["signer_ids"]
                   if i not in signing["shares"]]
        if missing:
            raise CohortOperatorError(
                f"announcement shares still missing from {missing}")
        message = tc.announcement_signing_bytes(
            event["announcement"])
        for i in signing["signer_ids"]:
            if not frost.verify_signature_share(
                    i, signing["shares"][i], message,
                    signing["commitments"], self._key_verification[i],
                    self._key_share.group_pubkey):
                raise CohortOperatorError(
                    f"announcement signature share from signer {i} "
                    "does not verify; identifiable abort, nothing "
                    "aggregated")
        signature = frost.aggregate(
            message, signing["commitments"], signing["shares"],
            self._key_share.group_pubkey)
        signed = {"announcement": copy.deepcopy(event["announcement"]),
                  "announcement_signature": signature.hex()}
        failures = tc.verify_signed_announcement(signed)
        if failures:
            raise CohortOperatorError(
                f"signed announcement does not verify: {failures}")
        event["signed_announcement"] = signed
        event["signing"] = None
        return copy.deepcopy(signed)

    # -- the one attestation ---------------------------------------

    def open_attestation(self, *, bucket, signer_ids,
                         share_override=None):
        """Open the cohort's one attestation session for the
        agreed (bucket, signer set). Returns this operator's
        broadcast attestation-share envelope if it is a signer
        (burning its cohort-nonce share), else None.

        The announcement must already be signed locally. Below
        threshold, or for a bucket the grid cannot name, this
        refuses before the burn, so a later full set can still
        attest. Re-opening the identical binding re-issues the
        identical envelope; another bucket or signer set refuses
        -- one cohort, one bucket, one signer set, ever.
        `share_override` is a dishonest-signer test hook (the
        real share still burns)."""
        event = self._require_cohort()
        if event["announcement"] is None:
            raise CohortOperatorError("finalize the cohort first")
        if event["signed_announcement"] is None:
            raise CohortOperatorError(
                "announcement not signed yet; refusing to attest "
                "(cohort nonce share not burned)")
        signer_ids = self._validate_signer_ids(signer_ids)
        try:
            tc._message(event["announcement"], bucket)
        except Exception as exc:
            raise CohortOperatorError(str(exc)) from None
        if event["attestation"] is not None:
            attestation = event["attestation"]
            if (attestation["bucket"],
                    attestation["signer_ids"]) != (bucket,
                                                   signer_ids):
                raise CohortOperatorError(
                    "the attestation session for this cohort is "
                    "already open for another bucket/signer set; "
                    "one cohort, one bucket, one signer set")
            return copy.deepcopy(attestation["own_envelope"])
        if self.operator_id in signer_ids and \
                event["nonce_share"]._secret_share == 0:
            raise CohortOperatorError(
                "cohort nonce share already burned/destroyed; "
                "refusing a second reveal")
        channel = tier_operator._Channel(
            self, "cohort-attestation", _canonical({
                "announcement_hash": event["announcement_hash"]}))
        attestation = {
            "channel": channel, "signer_ids": signer_ids,
            "bucket": bucket, "shares": {}, "poisoned": {},
            "evidence": [], "own_envelope": None,
        }
        event["attestation"] = attestation
        if self.operator_id not in signer_ids:
            return None
        z = event["participant"].cohort_share(
            event["announcement"], bucket=bucket,
            signer_ids=signer_ids)
        if share_override is not None:
            z = share_override
        attestation["shares"][self.operator_id] = z
        payload = _canonical({
            "v": 1,
            "announcement_hash": event["announcement_hash"],
            "signer": self.operator_id, "bucket": bucket,
            "signer_ids": signer_ids,
            "z": dkg_transport._encode_scalar(z)})
        envelope = channel.sender.send(
            "attest_share", transport.BROADCAST, payload,
            phase=PHASE_ATTEST_SHARE)
        attestation["own_envelope"] = copy.deepcopy(envelope)
        return envelope

    @property
    def attestation_evidence(self):
        """Signed-evidence records this operator holds against
        attestation senders: refused shares, by name and reason,
        with the envelope hash anyone can check the signature
        over. Empty is the honest run."""
        event = self._require_cohort()
        if event["attestation"] is None:
            return []
        return copy.deepcopy(event["attestation"]["evidence"])

    def aggregate_attestation(self):
        """Aggregate the cohort secret from received shares, or
        nothing. Every stored share was verified on arrival and
        threshold_cohort re-verifies the set; a poisoned sender
        or a missing signer aggregates nothing. Idempotent."""
        event = self._require_cohort()
        if event["attestation_secret"] is not None:
            return event["attestation_secret"]
        attestation = event["attestation"]
        if attestation is None:
            raise CohortOperatorError("no attestation session open")
        if attestation["poisoned"]:
            raise CohortOperatorError(
                "attestation poisoned by "
                + "; ".join(f"operator {i}: {r}" for i, r in
                            sorted(attestation["poisoned"].items()))
                + "; nothing aggregated")
        missing = [i for i in attestation["signer_ids"]
                   if i not in attestation["shares"]]
        if missing:
            raise CohortOperatorError(
                f"attestation shares still missing from {missing}; "
                "below the agreed set nothing aggregates")
        try:
            secret = tc.aggregate_attestation(
                event["announcement"], attestation["shares"],
                bucket=attestation["bucket"],
                verification_shares=event["verification_shares"])
        except tc.ThresholdCohortError as exc:
            raise CohortOperatorError(str(exc)) from None
        event["attestation_secret"] = secret
        return secret

    def reveal(self, announcements):
        """This tier's wire reveal against the pinned pair, in
        threshold_cohort.make_reveal's exact format -- what
        cohort_transport.py floods and the driver accepts. The
        pinned announcement for this tier must be the one this
        operator DKG'd and signed, byte for byte."""
        event = self._require_cohort()
        if not isinstance(announcements, dict) \
                or announcements.get(self.tier) \
                != event["announcement"]:
            raise CohortOperatorError(
                "pinned announcement for this tier is not the "
                "cohort this operator attested")
        secret = self.aggregate_attestation()
        return tc.make_reveal(announcements, self.tier,
                              event["attestation"]["bucket"], secret)

    # -- receiving --------------------------------------------------

    def receive(self, env):
        """Route one envelope to the session it belongs to.
        TransportError propagates for unverifiable envelopes;
        CohortOperatorError for a session that is none of this
        operator's live sessions (replay across tiers, cohorts
        or attempts)."""
        if not isinstance(env, dict) \
                or not isinstance(env.get("session"), str):
            raise CohortOperatorError("envelope carries no session")
        session = env["session"]
        if session == self._key_dkg.session \
                and self._key_share is None:
            return self._key_dkg.receive(env)
        event = self._cohort
        if event is not None:
            if session == event["nonce_dkg"].session \
                    and event["announcement"] is None:
                return event["nonce_dkg"].receive(env)
            if event["signing"] is not None and session == \
                    event["signing"]["channel"].session:
                return self._receive_signing(env)
            if event["attestation"] is not None and session == \
                    event["attestation"]["channel"].session:
                return self._receive_attestation(env)
        raise CohortOperatorError(
            "envelope session is not one of this operator's live "
            "sessions (replay across tier/cohort/attempt refused)")

    def _channel_receive(self, channel, env, poisoned):
        try:
            return channel.inbox.receive(env)
        except transport.EquivocationError:
            evidence = dict(channel.inbox.equivocations[-1])
            evidence["kind"] = env.get("kind")
            self.equivocations.append(evidence)
            poisoned[evidence["sender"]] = \
                "transport equivocation evidence"
            return {"status": "equivocation",
                    "kind": evidence["kind"],
                    "sender": evidence["sender"], "payload": None}

    def _record_sign_commitment(self, sender, payload):
        event, signing = self._cohort, self._cohort["signing"]
        obj = tier_operator._parse_payload(
            payload, {"v", "announcement_hash", "signer", "hiding",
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
            signing["poisoned"][sender] = "malformed sign commitment"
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
        event, signing = self._cohort, self._cohort["signing"]
        obj = tier_operator._parse_payload(
            payload, {"v", "announcement_hash", "signer", "z"})
        z = None
        if obj is not None and obj["signer"] == sender and \
                obj["announcement_hash"] == \
                event["announcement_hash"]:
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
        signing = self._cohort["signing"]
        got = self._channel_receive(
            signing["channel"], env, signing["poisoned"])
        if got["status"] in ("duplicate", "equivocation"):
            return {"status": got["status"], "kind": got["kind"],
                    "sender": got["sender"]}
        kind, sender = got["kind"], got["sender"]
        expected = {"sign_commitment": PHASE_SIGN_COMMITMENT,
                    "announcement_share": PHASE_ANNOUNCEMENT_SHARE}
        if kind not in expected or got["phase"] != expected[kind] \
                or sender not in signing["signer_ids"]:
            return {"status": "ignored", "kind": kind,
                    "sender": sender}
        record = (self._record_sign_commitment
                  if kind == "sign_commitment"
                  else self._record_announcement_share)
        return {"status": record(sender, got["payload"]),
                "kind": kind, "sender": sender}

    def _share_verifies(self, sender, z, bucket, signer_ids):
        """Cryptographic judgement of one claimed share, for the
        agreed binding or against an equivocator's own claim."""
        event = self._cohort
        if not isinstance(bucket, int) or isinstance(bucket, bool) \
                or bucket < 0 or not isinstance(signer_ids, list) \
                or sender not in signer_ids \
                or len(set(signer_ids)) != len(signer_ids) \
                or any(not isinstance(i, int)
                       or isinstance(i, bool)
                       or i not in self.roster for i in signer_ids) \
                or len(signer_ids) < self.threshold:
            return False
        try:
            return tc.verify_attestation_share(
                event["announcement"], sender, z, bucket=bucket,
                signer_ids=signer_ids,
                verification_shares=event["verification_shares"])
        except Exception:
            return False   # a bucket the grid cannot name

    def _record_attestation_share(self, sender, payload, env_hash):
        event = self._cohort
        attestation = event["attestation"]

        def refuse(reason, **named):
            attestation["poisoned"].setdefault(sender, reason)
            attestation["evidence"].append(
                {"sender": sender, "reason": reason,
                 "envelope_hash": env_hash, **named})
            return "conflict"

        obj = tier_operator._parse_payload(
            payload, {"v", "announcement_hash", "signer", "bucket",
                      "signer_ids", "z"})
        if obj is None or obj["signer"] != sender or \
                obj["announcement_hash"] != \
                event["announcement_hash"]:
            return refuse("malformed or foreign-announcement "
                          "attestation share")
        try:
            z = dkg_transport._decode_scalar(obj["z"])
        except ValueError:
            z = None
        if z is None or not 1 <= z < _N:
            return refuse("malformed attestation scalar")
        if obj["bucket"] != attestation["bucket"] \
                or obj["signer_ids"] != attestation["signer_ids"]:
            # The double-reveal case this session shape exists
            # for: judge the claim on its own terms, so the
            # evidence says whether a real second share leaked
            # or only a signed attempt arrived.
            valid = self._share_verifies(
                sender, z, obj["bucket"], obj["signer_ids"])
            prior = sender in attestation["shares"]
            return refuse(
                ("equivocation: a second attestation share for "
                 "another bucket/signer set under one cohort "
                 "nonce" if prior else
                 "attestation share for another bucket/signer "
                 "set than the agreed one")
                + ("; the share verifies, so this signer's key "
                   "share is leaked by the pair" if valid and prior
                   else "; the share verifies on its own terms"
                   if valid else "; the share does not verify"),
                bucket=obj["bucket"]
                if isinstance(obj["bucket"], int) else None,
                agreed_bucket=attestation["bucket"],
                share_verifies=valid)
        if not self._share_verifies(sender, z, obj["bucket"],
                                    obj["signer_ids"]):
            return refuse(
                "attestation share does not verify against the "
                "DKG verification shares; identifiable abort",
                bucket=obj["bucket"], share_verifies=False)
        prior = attestation["shares"].get(sender)
        if prior is not None:
            # One verified z per signer per binding exists, so a
            # different one cannot reach here; identical is a
            # redelivery under a new sequence number.
            return "duplicate" if prior == z else refuse(
                "conflicting attestation shares")
        attestation["shares"][sender] = z
        return "accepted"

    def _receive_attestation(self, env):
        attestation = self._cohort["attestation"]
        got = self._channel_receive(
            attestation["channel"], env, attestation["poisoned"])
        if got["status"] in ("duplicate", "equivocation"):
            return {"status": got["status"], "kind": got["kind"],
                    "sender": got["sender"]}
        kind, sender = got["kind"], got["sender"]
        if kind != "attest_share" \
                or got["phase"] != PHASE_ATTEST_SHARE:
            return {"status": "ignored", "kind": kind,
                    "sender": sender}
        if sender not in attestation["signer_ids"]:
            # Not obeyed and not poisoning the agreed set -- a
            # bystander cannot block a cohort it is not signing --
            # but a signed share from outside the set is still
            # evidence worth keeping by name.
            attestation["evidence"].append(
                {"sender": sender,
                 "reason": "attestation share from an operator "
                           "outside the agreed signer set",
                 "envelope_hash": transport.envelope_hash(env)})
            return {"status": "ignored", "kind": kind,
                    "sender": sender}
        return {"status": self._record_attestation_share(
                    sender, got["payload"],
                    transport.envelope_hash(env)),
                "kind": kind, "sender": sender}
