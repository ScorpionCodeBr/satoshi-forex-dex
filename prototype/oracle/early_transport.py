# Per-operator transport for early settlement: separate operator
# processes, persisted burn state, authenticated channels, atomic
# board publication of the reveal (the one named code item the
# wiring round left unbuilt; DECISIONS.md section 44, runbook in
# docs/early-settlement-runbook.md).
#
# What was missing, exactly. early_settlement.py proves the
# cryptography with one process holding every operator's shares,
# and every rehearsal said so. The runbook specified what a real
# transport must meet: burn state persisted before a share is
# released, a restarted operator refusing a second share under
# one nonce, authenticated channels for share exchange and board
# publication, reveal publication atomic with aggregation, clock
# discipline against checkpoint times. This module builds that
# for both early paths -- the cohort checkpoint (seven digit
# nonces) and the per-vault first-passage event (one nonce) --
# reusing the oracle's existing machinery and inventing no
# cryptography:
#
# - Envelopes are transport.py's: BIP-340 identity signatures
#   over a pinned roster, one session per event (roster, purpose
#   and the announcement hash), sequence/chain equivocation
#   evidence, and its ECDH + ChaCha20 + HMAC composition for
#   confidential kinds. The kind set there is closed, so this
#   session maps onto it by contract, not by name: observations
#   and proposals are signed plaintext broadcasts ("round_share"
#   / "round_commitment" -- a public price is not a secret), and
#   an attestation share travels as a confidential kind
#   ("dkg_share") encrypted to exactly one recipient. The
#   session binding is what makes that safe: an envelope of this
#   session verifies in no DKG, round or maturity session, and
#   the payload type is judged here before anything acts. A
#   named kind in transport.py would be tidier; it is an
#   integrator's call, not a parallel front's edit.
# - Sockets are socket_carrier.py's loopback nodes and frames;
#   state is operator_state.py's encrypted, locked, fsynced
#   StateFile; the board is bulletin_board.py's signed,
#   hash-chained, write-once slots, here in one file under a
#   lock so separate processes publish to the same board.
#
# The protocol, and why each step is shaped as it is:
#
# 1. An operator attests only its OWN observation. There is no
#    control channel that can command a bucket: the outcome an
#    operator observed comes from its local configuration (its
#    price source; in this emulation a stated outcome, labelled),
#    never from the wire. A rogue peer therefore cannot burn an
#    honest operator's nonce on a bucket that operator did not
#    see -- the worst it can do is be ignored. Observations are
#    signed broadcasts, one per operator; a second, different
#    observation from one identity is equivocation evidence and
#    is refused.
# 2. A designated proposer (the FROST coordinator role) that has
#    seen threshold-many identical observations, its own
#    included, broadcasts a proposal naming the outcome and the
#    signer set. An operator signs only a proposal that matches
#    its own observation, names it, carries threshold-many
#    signers, and whose every signer it has itself seen observe
#    that outcome. The proposer cannot invent agreement; it can
#    only name a set the signers can each verify. Proposals are
#    candidates, never a first-come throne (final adversarial
#    M4, 2026-12-18): a poison proposal -- unobserved outcome,
#    a set nobody verified -- is persisted as evidence and
#    blocks nothing, because selection happens among the
#    proposals this operator can itself verify, and a correct
#    proposal arriving after a poison one still burns. Only a
#    burn fixes the binding. Coordinator liveness is a real
#    limit, stated below.
# 3. The burn is durable before the share exists on any wire.
#    All of an event's nonce shares (seven digits, or the one
#    early nonce) burn in ONE state save: the outcome, the
#    signer set, the exact encrypted envelope for every other
#    signer and the sender chain are fsynced, the nonce secrets
#    are destroyed in the snapshot, and only then may the
#    envelopes be sent. A crash can lose a delivery, never
#    un-burn a nonce. A restarted operator re-sends the exact
#    stored envelopes and refuses -- by name, in its status --
#    a different outcome, a different signer set, or a local
#    observation that changed under it. The sender sequence and
#    chain are persisted with every envelope, so a restart
#    cannot equivocate against itself either.
# 4. Shares are encrypted pairwise to every signer, never
#    published and never plaintext: a network observer who
#    collected six plaintext shares would hold the reveal before
#    the board, and a share sent only to the proposer would make
#    the proposer's death the nonce's death. Any signer holding
#    the full set can aggregate; the proposer does so at once,
#    the others after a grace interval if the board is still
#    empty.
# 5. Aggregation and publication are one code path. The reveal
#    is verified share by share (early_settlement._aggregate,
#    identifiable abort), verified whole against the pinned
#    announcement, and its first and only destination is the
#    board, under the board lock, atomically renamed and
#    fsynced. No function returns an unpublished reveal to a
#    caller, a party or a peer. The board itself verifies
#    before it accepts (final adversarial H1, 2026-12-18, where
#    one rogue operator squatted a bare event slot with a fake
#    secret and killed the event forever): a BoardFile holds
#    PINNED announcements -- the operator pins its own from its
#    verified state, a keeper pins what it watches -- publish
#    refuses a reveal that does not attest the pinned
#    announcement's exact outcome, without touching any slot,
#    and the slot is bound to the event, the author and the
#    payload hash, so squatting the slot a valid reveal will
#    use requires already holding that reveal. Readers verify
#    again per entry: a malformed, unpinned, mis-slotted or
#    non-attesting signed entry is quarantined by name and
#    takes no other event down with it; only a broken signed
#    chain refuses the board whole. The identical verified
#    reveal already standing is success; a different verified
#    one is a threshold that revealed twice -- evidence,
#    refused, and never counted as this operator's success.
#    Pinning is the trust act, stated plainly: an announcement
#    is self-asserted crypto (its oracle key signs itself), so
#    a board that accepted caller-supplied announcements at
#    publish time would verify a rogue's reveal against the
#    rogue's own event. Whoever constructs the board pins from
#    material they already verified, exactly as the keeper
#    registers announcements.
#
# Clock discipline, both ends (M4): no observation before the
# checkpoint (or before a first-passage event's starts_at), and
# none dated after the event's deadline -- maturity plus one
# TWAP hour for a threshold event (the hour in which the last
# pre-maturity close is observed; after it the maturity event
# owns the vault and an early burn would only race its CETs),
# the next checkpoint for a checkpoint. No observation
# implausibly in the future is accepted from a peer, no new
# burn happens after the deadline either (a genuine passage
# signed in time and delivered late can still be published --
# the shares were burned inside the window, and the keeper
# judges the reveal), and an operator whose clock says the
# event has not happened stays silent; it does not attest
# early because peers did. The observed_at a peer signs is
# still its own claim: this bounds honest and careless clocks
# and a rogue's useful window, it does not prove when a price
# was seen.
#
# Restart keeps the evidence, not just the burn (M4): the
# inbox's seen/chain slots and chain equivocations, peer
# observations, every proposal candidate, peer shares and
# observation/share/proposal equivocation evidence are
# persisted in the same encrypted state, on the receive that
# learned them. A restart therefore forgets neither an
# equivocation nor a poison proposal, and a proposer cannot
# re-propose differently across it unnoticed.
#
# Honest limits, not dressed up:
#
# - Emulation on one machine: separate processes, separate
#   state files, real loopback sockets -- and one host, one
#   clock, caller-chosen observations. Independent operators, a
#   live network, peer discovery, spam and denial-of-service
#   defences, and a board anyone can read are post-v1.0 by
#   nature, not code this module pretends to be.
# - Provisioning is not the DKG ceremony. The functions below
#   split an event whose shares one process made (frost.dkg, as
#   every rehearsal did) into per-operator encrypted state;
#   after that split each process holds only its own share, but
#   the split itself saw them all. dkg_transport.py runs a real
#   DKG over authenticated envelopes for the tier keys; driving
#   the digit-nonce DKG batches (84 a day, runbook) through
#   these processes, with transcripts verified per digit and a
#   day's announcements signed only when the whole day verifies,
#   is the named remainder this slice does not claim.
# - Noise_XX stays the declared limit of docs/sol10-noise-xx.md:
#   no vetted library exists in this environment, and none is
#   hand-rolled here. Channels are authenticated by the existing
#   identity signatures and shares are encrypted by the existing
#   envelope composition, which is prototype-grade pure Python,
#   not constant-time, not forward-secret at the channel layer,
#   and metadata (who, when, how much) is visible on the wire.
# - One designated proposer per event. If it never proposes, the
#   event attests nothing -- safe, and a liveness failure.
#   Re-designating a proposer is safe only before any share
#   burns; a proposer that equivocates between signer sets can
#   waste a nonce (FROST is not robust against non-cooperation),
#   and the two signed proposals are the evidence. A fallback
#   proposer schedule is future work, not a claim.
# - Private reveal takes ONE signer, not six (corrected by the
#   final adversarial, M4; this header used to say six). Shares
#   are released pairwise to every signer, so once the six
#   shares exist any single signer holding the set can
#   aggregate privately and broadcast the CET before the board
#   sees it. No theft follows -- the outputs are fixed and the
#   outcome is the one the threshold signed -- but the timing
#   and CPFP head start is one operator's to take, in seconds.
#   Six colluding operators are the different, larger power:
#   attesting an outcome no price named. This transport makes
#   the honest path board-first and gives no private channel;
#   it does not repeal either fact. Snapshot rollback is
#   operator_state.py's stated limit, inherited unchanged.
# - The fund setup session (fund_l1.py) is NOT transported here.
#   Its members are vault holders, not this operator roster; its
#   package is thousands of draw buckets times tiers times
#   members of adaptor pre-signatures, past the envelope payload
#   cap many times over, so it needs a chunked manifest protocol
#   and per-member package recomputation, not this session with
#   a different label. Priced in the dated record, not faked
#   with a small demo.
#
# Design, motor and simulations, not a product: adoption zero,
# no live oracle, no real funds. Signet/test only; no mainnet.

import copy
import fcntl
import hashlib
import json
import os
import stat
import sys
import tempfile
import threading
import time

from . import bulletin_board, dkg_transport, early_settlement as es
from . import frost
from . import operator_state, socket_carrier, transport
from .bip340 import _N

PURPOSE = "sfd-early-operator-transport-v1"
BOARD_CONTEXT = "sfd-early-reveals-v1"
OBSERVATION_KIND = "round_share"        # signed broadcast
PROPOSAL_KIND = "round_commitment"      # signed broadcast
SHARE_KIND = "dkg_share"                # confidential, one recipient
MAX_CLOCK_SKEW_SECONDS = 300
# One hourly TWAP period after maturity: the window in which the
# last pre-maturity close is honestly observed. Past it the
# maturity event owns the vault (event_deadline).
THRESHOLD_GRACE_SECONDS = 3_600
DEFAULT_AGGREGATE_GRACE_SECONDS = 10.0

_PATHS = ("checkpoint", "threshold")


class EarlyTransportError(Exception):
    pass


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode()


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def event_time(path, announcement):
    """The moment before which nothing may be attested."""
    return (announcement["checkpoint"] if path == "checkpoint"
            else announcement["starts_at"])


def event_deadline(path, announcement):
    """The moment after which no observation is accepted and no
    new nonce burns (final adversarial M4: the clock had no
    upper bound, and an observation dated 30 days after maturity
    burned the early nonce against the maturity CETs).

    Threshold: maturity plus one TWAP hour, the hour in which
    the last pre-maturity hourly close is observed. Checkpoint:
    the next checkpoint, which owns the next bucket. Publishing
    shares already burned inside the window stays allowed --
    late delivery of a genuine passage is real, and the keeper
    verifies the reveal itself."""
    if path == "checkpoint":
        return announcement["checkpoint"] + es.CHECKPOINT_SECONDS
    return announcement["maturity"] + THRESHOLD_GRACE_SECONDS


def validate_outcome(path, announcement, outcome):
    """The exact outcome shape of the path, judged by the message
    builders themselves: a bucket past the pinned table or a step
    outside the trigger set has no message and no outcome here."""
    if path == "checkpoint":
        if not isinstance(outcome, dict) or set(outcome) != {"bucket"} \
                or not _is_int(outcome["bucket"]):
            raise EarlyTransportError(
                "checkpoint outcome is not exactly {bucket: int}")
        es.bucket_digits(outcome["bucket"])   # range, by the writer
        return {"bucket": outcome["bucket"]}
    if not isinstance(outcome, dict) or set(outcome) != {
            "step", "user_sats", "hp_sats"} or not all(
            _is_int(outcome[k]) for k in outcome):
        raise EarlyTransportError(
            "threshold outcome is not exactly "
            "{step, user_sats, hp_sats} of ints")
    es.early_message(announcement, outcome["step"],
                     outcome["user_sats"], outcome["hp_sats"])
    return dict(outcome)


def outcome_messages(path, announcement, outcome):
    """One outcome message per nonce, in nonce order."""
    if path == "checkpoint":
        return [es.digit_message(announcement, digit, value)
                for digit, value in enumerate(
                    es.bucket_digits(outcome["bucket"]))]
    return [es.early_message(announcement, outcome["step"],
                             outcome["user_sats"], outcome["hp_sats"])]


def _nonce_hexes(path, announcement):
    return (list(announcement["nonce_pubkeys"])
            if path == "checkpoint"
            else [announcement["nonce_pubkey"]])


def reveal_of(path, announcement, outcome, secrets):
    if path == "checkpoint":
        return {"event_id": announcement["event_id"],
                "bucket": outcome["bucket"],
                "digit_secrets": list(secrets)}
    return {"event_id": announcement["event_id"],
            "step": outcome["step"], "secret": secrets[0]}


def verify_reveal(path, announcement, outcome, reveal):
    if path == "checkpoint":
        if not isinstance(reveal, dict) \
                or reveal.get("bucket") != outcome.get("bucket"):
            return ["reveal bucket is not the outcome's bucket"]
        return es.verify_checkpoint_reveal(announcement, reveal)
    if not isinstance(reveal, dict) or set(reveal) != {
            "event_id", "step", "secret"} \
            or reveal.get("event_id") != announcement["event_id"] \
            or reveal.get("step") != outcome["step"] \
            or not es.verify_early_attestation(
                announcement, reveal.get("secret", ""),
                step=outcome["step"], user_sats=outcome["user_sats"],
                hp_sats=outcome["hp_sats"]):
        return ["reveal does not attest this event's exact outcome"]
    return []


def session_for(roster, announcement):
    return transport.session_id(
        roster, PURPOSE,
        announcement["event_id"].encode() + b"\x00"
        + hashlib.sha256(_canonical(announcement)).digest())


# --- the board file: one board, separate processes -----------------

def _atomic_write(path, data, mode=0o644):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=parent, prefix=".early-board-",
                               suffix=".tmp")
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        tmp = None
        dir_fd = os.open(parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass


class BoardFile:
    """bulletin_board.BulletinBoard in one file, under an exclusive
    lock, so operator processes publish to the same append-only
    board and a keeper reads a snapshot that is never half a
    write. Every load re-verifies the whole chain against the
    pinned roster; a tampered chain refuses whole, it is never
    repaired.

    The board judges reveals against PINNED announcements (H1).
    announcements: an iterable of (path, signed announcement or
    announcement) the constructor's caller already verified --
    pin() adds more. An event nobody pinned can neither publish
    nor be read as a reveal: pinning, not the publisher's say-so,
    is what an announcement is trusted by, because announcement
    crypto is self-asserted and a rogue can mint its own event
    under any event_id. Slots are bound to event, author and
    payload hash (_slot), so the slot a valid reveal will occupy
    cannot be squatted by anyone who does not already hold that
    exact reveal -- not through publish, which verifies first,
    and not by appending signed garbage to the file directly,
    which readers quarantine per entry.
    """

    def __init__(self, roster, path, context=BOARD_CONTEXT,
                 announcements=()):
        self.roster = roster
        self.path = os.fspath(path)
        self.context = context
        self._pinned = {}       # event_id -> (path, announcement)
        for event_path, announcement in announcements:
            self.pin(event_path, announcement)

    def pin(self, path, announcement):
        """Pin one announcement this board may judge reveals
        against. A signed announcement is verified whole; a bare
        announcement is shape-judged and trusted because the
        caller pinned it (the keeper registers bare announcements
        it verified signed at registration). Re-pinning the
        identical announcement is a no-op; a different one under
        one event_id refuses -- that is the rogue-event attack
        wearing a constructor."""
        if path not in _PATHS:
            raise EarlyTransportError(f"unknown path {path!r}")
        if isinstance(announcement, dict) \
                and "announcement" in announcement:
            failures = (es.verify_signed_checkpoint_announcement(
                            announcement)
                        if path == "checkpoint"
                        else es.verify_signed_early_announcement(
                            announcement))
            if failures:
                raise EarlyTransportError(
                    f"signed announcement does not verify: {failures}")
            announcement = announcement["announcement"]
        failures = (es.verify_checkpoint_announcement(announcement)
                    if path == "checkpoint"
                    else es.verify_early_announcement(announcement))
        if failures:
            raise EarlyTransportError(
                f"announcement to pin is unusable: {failures}")
        standing = self._pinned.get(announcement["event_id"])
        if standing is not None and standing != (path, announcement):
            raise EarlyTransportError(
                f"event {announcement['event_id']!r} is already "
                "pinned to a different announcement; refusing to "
                "re-pin it")
        self._pinned[announcement["event_id"]] = (
            path, copy.deepcopy(announcement))

    @staticmethod
    def _slot(event_id, author, payload):
        return ("reveal:"
                + hashlib.sha256(event_id.encode()).hexdigest()
                + f":{author}:"
                + hashlib.sha256(payload).hexdigest()[:32])

    def _locked(self):
        parent = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(parent, exist_ok=True)
        fd = os.open(self.path + ".lock",
                     os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        return fd

    def _load(self):
        if not os.path.lexists(self.path):
            return bulletin_board.BulletinBoard(self.roster,
                                                self.context)
        with open(self.path, "rb") as fh:
            raw = fh.read()
        try:
            snapshot = json.loads(raw.decode())
        except (UnicodeDecodeError, json.JSONDecodeError,
                RecursionError) as exc:
            raise EarlyTransportError(
                f"board file is not JSON ({exc}); refusing it whole"
            ) from None
        return bulletin_board.BulletinBoard.from_snapshot(
            self.roster, self.context, snapshot)

    def snapshot(self):
        fd = self._locked()
        try:
            return self._load().snapshot()
        finally:
            os.close(fd)

    def _judge_entry(self, entry):
        """(event_id, payload) for a verified reveal, or a refusal
        string. Every check is per entry, so one operator's
        garbage -- malformed, unpinned, mis-slotted, or a secret
        that attests nothing -- quarantines that entry alone."""
        raw = bytes.fromhex(entry["payload"])
        try:
            payload = json.loads(raw.decode())
        except (ValueError, UnicodeDecodeError, RecursionError):
            return "payload is not JSON"
        if not isinstance(payload, dict) or set(payload) != {
                "v", "path", "outcome", "reveal"} \
                or payload["v"] != 1 or isinstance(payload["v"], bool) \
                or payload["path"] not in _PATHS \
                or not isinstance(payload["reveal"], dict) \
                or not isinstance(payload["reveal"].get("event_id"),
                                  str):
            return "payload is not this writer's reveal shape"
        event_id = payload["reveal"]["event_id"]
        if entry["slot"] != self._slot(event_id, entry["author"],
                                       raw):
            return ("slot is not bound to this event, author and "
                    "payload (squatting or a legacy bare slot)")
        pinned = self._pinned.get(event_id)
        if pinned is None:
            return f"event {event_id!r} has no pinned announcement"
        path, announcement = pinned
        if payload["path"] != path:
            return (f"path {payload['path']!r} is not the pinned "
                    f"{path!r}")
        try:
            outcome = validate_outcome(path, announcement,
                                       payload["outcome"])
        except (EarlyTransportError, es.EarlySettlementError,
                KeyError, TypeError, ValueError) as exc:
            return f"outcome refused: {exc}"
        failures = verify_reveal(path, announcement, outcome,
                                 payload["reveal"])
        if failures:
            return f"reveal does not attest the pinned event: {failures}"
        return event_id, {**payload, "outcome": outcome}

    def _read(self, board):
        reveals, quarantined = {}, []
        for entry in board.entries():
            judged = self._judge_entry(entry)
            if isinstance(judged, str):
                quarantined.append({"slot": entry["slot"],
                                    "author": entry["author"],
                                    "seq": entry["seq"],
                                    "reason": judged})
                continue
            event_id, payload = judged
            standing = reveals.get(event_id)
            if standing is not None and standing != payload:
                # Two different reveals both verify: the threshold
                # attested twice. The first in the chain stands
                # for readers; the second is named evidence, never
                # a silent overwrite and never a reason to drop
                # every other event.
                quarantined.append({
                    "slot": entry["slot"], "author": entry["author"],
                    "seq": entry["seq"],
                    "reason": f"a second, different verified reveal "
                              f"for {event_id!r}; the threshold "
                              "attested twice"})
                continue
            reveals[event_id] = payload
        return reveals, quarantined

    def reveals(self):
        """{event_id: {v, path, outcome, reveal}} -- only reveals
        verified against a pinned announcement, from the verified
        chain. Bad entries are quarantined per entry (quarantined()
        names them); they no longer raise for all events forever,
        which was H1's second half. A broken signed chain still
        refuses the board whole, in _load."""
        fd = self._locked()
        try:
            return self._read(self._load())[0]
        finally:
            os.close(fd)

    def quarantined(self):
        """The entries reveals() refused, each with its reason:
        evidence with an author and a sequence, not silence."""
        fd = self._locked()
        try:
            return self._read(self._load())[1]
        finally:
            os.close(fd)

    def publish(self, author, path, outcome, reveal, identity_secret):
        """Verify, then append. The reveal must attest the PINNED
        announcement's exact outcome and the author must be in the
        roster (bulletin_board checks the secret against the
        roster key) before any slot exists: an invalid reveal is
        refused without burning anything, so the honest reveal
        that follows still publishes. The identical verified
        reveal already standing, whoever published it, is success
        and appends nothing; a different verified one is evidence
        of a threshold that revealed twice, refused by name."""
        if not _is_int(author) or author not in self.roster:
            raise EarlyTransportError(
                f"board author {author!r} is not in the roster")
        if not isinstance(reveal, dict) \
                or not isinstance(reveal.get("event_id"), str):
            raise EarlyTransportError("reveal names no event")
        event_id = reveal["event_id"]
        pinned = self._pinned.get(event_id)
        if pinned is None:
            raise EarlyTransportError(
                f"event {event_id!r} has no pinned announcement on "
                "this board; a reveal nobody pinned is not accepted "
                "on its publisher's word")
        pinned_path, announcement = pinned
        if path != pinned_path:
            raise EarlyTransportError(
                f"path {path!r} is not the pinned {pinned_path!r}")
        outcome = validate_outcome(path, announcement, outcome)
        failures = verify_reveal(path, announcement, outcome, reveal)
        if failures:
            raise EarlyTransportError(
                f"reveal for {event_id!r} does not attest the "
                f"pinned announcement ({failures}); refused "
                "without touching any slot")
        payload = _canonical({"v": 1, "path": path, "outcome": outcome,
                              "reveal": reveal})
        fd = self._locked()
        try:
            board = self._load()
            standing = self._read(board)[0].get(event_id)
            if standing is not None:
                if _canonical(standing) == payload:
                    return {"status": "already_published",
                            "entry": next(
                                e for e in board.entries()
                                if e["payload"] == payload.hex())}
                raise EarlyTransportError(
                    f"event {event_id!r} already holds a DIFFERENT "
                    "verified reveal; two reveals under one event's "
                    "nonces are evidence, never an overwrite")
            entry = board.post(author,
                               self._slot(event_id, author, payload),
                               payload, identity_secret)
            _atomic_write(self.path, _canonical(board.snapshot())
                          + b"\n")
            return {"status": "published", "entry": entry}
        finally:
            os.close(fd)


# --- provisioning: one event split into per-operator state ----------

def _share_state(share):
    return {"secret": dkg_transport._encode_scalar(share._secret_share),
            "group_pubkey": share.group_pubkey.hex(),
            "verification": dkg_transport._encode_point(
                share.verification_share)}


def _provision(path, event, signed, roster, identity_secrets,
               directory, nonce_names, verification):
    """Write each operator's encrypted state file and identity
    secret file. Emulation provisioning, labelled in the module
    header: the caller held every share; after this split no file
    holds another operator's."""
    announcement = signed["announcement"]
    failures = (es.verify_signed_checkpoint_announcement(signed)
                if path == "checkpoint"
                else es.verify_signed_early_announcement(signed))
    if failures:
        raise EarlyTransportError(f"unusable announcement: {failures}")
    if set(roster.pubkeys) != set(event.operators) \
            or set(identity_secrets) != set(event.operators):
        raise EarlyTransportError(
            "roster and identity secrets must name exactly the "
            "event's operators")
    os.makedirs(directory, mode=0o700, exist_ok=True)
    paths = {}
    for oid, operator in sorted(event.operators.items()):
        if operator._burned:
            raise EarlyTransportError(
                f"operator {oid} already attested; a burned event "
                "is never re-provisioned as fresh")
        snapshot = {
            "v": 1, "path": path, "operator_id": oid,
            "roster": {str(i): p.hex()
                       for i, p in sorted(roster.pubkeys.items())},
            "signed_announcement": copy.deepcopy(signed),
            "key_share": _share_state(operator._key),
            "verification_key": None,
            "nonces": [],
            "observation_envelope": None,
            "proposal_envelope": None,
            "burned": None,
            "sender": {"seq": 0, "prev": "00" * 32},
            # Evidence and liveness state (M4), filled by receive():
            # inbox slots, peer observations and shares, every
            # proposal candidate, equivocation evidence.
            "inbox": {"seen": [], "chain": [], "equivocations": []},
            "peer_observations": {},
            "proposal_candidates": [],
            "peer_shares": {},
            "equivocation_evidence": [],
        }
        snapshot["verification_key"] = {
            str(i): dkg_transport._encode_point(verification[i][0])
            for i in sorted(verification)}
        for index, name in enumerate(nonce_names):
            nonce = operator._nonces[name]
            snapshot["nonces"].append({
                "name": str(name),
                "secret": dkg_transport._encode_scalar(
                    nonce._secret_share),
                "group_pubkey": nonce.group_pubkey.hex(),
                "verification": {
                    str(i): dkg_transport._encode_point(
                        verification[i][1][index])
                    for i in sorted(verification)}})
        state_path = os.path.join(directory, f"operator-{oid}.state")
        secret_path = os.path.join(directory, f"operator-{oid}.identity")
        if os.path.lexists(state_path):
            raise EarlyTransportError(
                f"{state_path} exists; provisioning never overwrites "
                "operator state (that is how a burn is lost)")
        _atomic_write(secret_path,
                      bytes(identity_secrets[oid]).hex().encode() + b"\n",
                      mode=0o600)
        state = operator_state.StateFile(
            state_path, bytes(identity_secrets[oid]),
            header={"roster_id": roster.roster_id, "operator_id": oid,
                    "tier": "stress-early", "key_epoch": 0})
        try:
            state.save(snapshot)
        finally:
            state.close()
        paths[oid] = {"state_path": state_path,
                      "identity_secret_path": secret_path}
    return paths


def provision_checkpoint(event, signed, roster, identity_secrets,
                         directory):
    verification = {
        i: (event._verification[0][i][0],
            [event._verification[d][i][1]
             for d in range(es.DIGIT_COUNT)])
        for i in event.operators}
    return _provision("checkpoint", event, signed, roster,
                      identity_secrets, directory,
                      list(range(es.DIGIT_COUNT)), verification)


def provision_threshold(event, signed, roster, identity_secrets,
                        directory):
    verification = {i: (points[0], [points[1]])
                    for i, points in event._verification.items()}
    return _provision("threshold", event, signed, roster,
                      identity_secrets, directory, ["early"],
                      verification)


def load_identity_secret(path):
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode) \
            or stat.S_IMODE(info.st_mode) != 0o600:
        raise EarlyTransportError(
            "identity secret file is not a regular 0600 file; "
            "refusing to load an exposed identity")
    with open(path, "rb") as fh:
        raw = fh.read().strip()
    try:
        secret = bytes.fromhex(raw.decode())
    except (ValueError, UnicodeDecodeError):
        raise EarlyTransportError(
            "identity secret file is not hex") from None
    if len(secret) != 32:
        raise EarlyTransportError("identity secret is not 32 bytes")
    return secret


# --- one operator ---------------------------------------------------

class EarlyOperator:
    """One stress operator for one early event, over its own
    persisted state. Transport-agnostic at this layer: receive()
    judges envelopes, step() drives observation, proposal, the
    durable burn and board publication, outgoing() names what
    still has to reach whom. serve() below is the process."""

    def __init__(self, *, state_path, identity_secret, board,
                 proposer_id, observation=None,
                 aggregate_grace_seconds=DEFAULT_AGGREGATE_GRACE_SECONDS,
                 clock=time.time):
        self._lock = threading.RLock()
        self._clock = clock
        self.board = board
        self._grace = float(aggregate_grace_seconds)
        header = operator_state.read_header(state_path)
        self._state = operator_state.StateFile(
            state_path, bytes(identity_secret),
            header={k: header[k] for k in
                    ("roster_id", "operator_id", "tier", "key_epoch")})
        self._identity = bytes(identity_secret)
        try:
            self._snap = self._state.load()
            self._judge_snapshot(header)
        except BaseException:
            self._state.close()
            raise
        snap = self._snap
        self.operator_id = snap["operator_id"]
        self.path = snap["path"]
        self.roster = transport.Roster(
            {int(i): p for i, p in snap["roster"].items()})
        if self.roster.roster_id != header["roster_id"] \
                or board.roster.roster_id != self.roster.roster_id:
            self._state.close()
            raise EarlyTransportError(
                "state, header and board do not name one roster")
        self.announcement = snap["signed_announcement"]["announcement"]
        self.event_id = self.announcement["event_id"]
        try:
            # The board judges this event by the announcement in
            # this operator's verified state, nobody else's (H1).
            board.pin(self.path, snap["signed_announcement"])
        except BaseException:
            self._state.close()
            raise
        if proposer_id not in self.roster:
            self._state.close()
            raise EarlyTransportError("proposer is not in the roster")
        self.proposer_id = proposer_id
        session = session_for(self.roster, self.announcement)
        self._sender = transport.Sender(self.roster, session,
                                        self.operator_id, self._identity)
        # The chain is persisted with every envelope; restoring it
        # is what stops a restarted operator equivocating against
        # its own earlier envelopes.
        self._sender._seq = snap["sender"]["seq"]
        self._sender._prev = snap["sender"]["prev"]
        self._inbox = transport.Inbox(self.roster, session,
                                      self.operator_id, self._identity)
        self._observations = {}     # oid -> outcome
        self._proposal = None       # selected {outcome, signer_ids}
        self._candidates = []       # every proposal, evidence included
        self._evidence = []         # equivocations, persisted
        self._shares = {}           # oid -> [scalar, ...]
        self._share_binding = None  # (canonical outcome, signer tuple)
        self._complete_since = None
        self.refusals = []
        self.published = None
        self._fatal = None
        self._observation = None
        if observation is not None:
            self._observation = validate_outcome(
                self.path, self.announcement, observation)
        self._restore_standing()

    # -- state ----------------------------------------------------

    def _judge_snapshot(self, header):
        snap = self._snap
        if not isinstance(snap, dict) or snap.get("v") != 1 \
                or snap.get("path") not in _PATHS \
                or snap.get("operator_id") != header["operator_id"]:
            raise EarlyTransportError("operator state shape invalid")
        signed = snap["signed_announcement"]
        failures = (es.verify_signed_checkpoint_announcement(signed)
                    if snap["path"] == "checkpoint"
                    else es.verify_signed_early_announcement(signed))
        if failures:
            raise EarlyTransportError(
                f"persisted announcement does not verify: {failures}")
        announcement = signed["announcement"]
        if len(snap["nonces"]) != len(_nonce_hexes(snap["path"],
                                                   announcement)) \
                or "02" + snap["key_share"]["group_pubkey"] \
                != announcement["oracle_pubkey"] \
                or ["02" + n["group_pubkey"] for n in snap["nonces"]] \
                != _nonce_hexes(snap["path"], announcement):
            raise EarlyTransportError(
                "persisted shares do not match the announcement's "
                "pinned points")
        burned = snap["burned"]
        if burned is not None and any(
                n["secret"] is not None for n in snap["nonces"]):
            raise EarlyTransportError(
                "state claims a burn and still holds a nonce secret; "
                "refusing a state that could attest twice")

    def _restore_standing(self):
        snap = self._snap
        # State written before M4 carries none of the evidence
        # fields; absent is empty, never invented.
        snap.setdefault("inbox", {"seen": [], "chain": [],
                                  "equivocations": []})
        snap.setdefault("peer_observations", {})
        snap.setdefault("proposal_candidates", [])
        snap.setdefault("peer_shares", {})
        snap.setdefault("equivocation_evidence", [])
        self._inbox._seen = {(a, b): h for a, b, h in snap["inbox"]["seen"]}
        self._inbox._chain = {(a, b): h
                              for a, b, h in snap["inbox"]["chain"]}
        self._inbox.equivocations = copy.deepcopy(
            snap["inbox"]["equivocations"])
        self._observations = {int(i): o for i, o in
                              snap["peer_observations"].items()}
        self._candidates = copy.deepcopy(snap["proposal_candidates"])
        self._evidence = copy.deepcopy(snap["equivocation_evidence"])
        self._shares = {int(i): [int(x, 16) for x in shares]
                        for i, shares in snap["peer_shares"].items()}
        if snap["observation_envelope"] is not None:
            payload = json.loads(bytes.fromhex(
                snap["observation_envelope"]["payload"]).decode())
            standing = payload["outcome"]
            self._observations[self.operator_id] = standing
            if self._observation is not None \
                    and self._observation != standing:
                self._refuse(
                    f"local observation changed to {self._observation} "
                    f"after {standing} was signed and persisted; the "
                    "standing observation governs, the new one is "
                    "refused")
            self._observation = standing
        if snap["proposal_envelope"] is not None:
            payload = json.loads(bytes.fromhex(
                snap["proposal_envelope"]["payload"]).decode())
            own = {"outcome": payload["outcome"],
                   "signer_ids": payload["signer_ids"]}
            if own not in self._candidates:
                self._candidates.append(own)
        if snap["burned"] is not None:
            burned = snap["burned"]
            self._proposal = {"outcome": burned["outcome"],
                              "signer_ids": burned["signer_ids"]}
            self._share_binding = (_canonical(burned["outcome"]),
                                   tuple(burned["signer_ids"]))
            self._shares[self.operator_id] = [
                int(x, 16) for x in burned["own_shares"]]
        self._select_proposal()

    def _select_proposal(self):
        """The standing proposal is the one this operator can
        itself verify -- its own observation, itself named, every
        signer seen observing that outcome -- chosen
        deterministically among the candidates known. A poison
        candidate is simply never viable, so it blocks nothing
        (M4); a burn, once made, is the only binding and selection
        never revisits it. Two viable sets known to different
        operators at burn time can still waste a nonce: FROST
        non-robustness under an equivocating proposer, declared,
        with both signed proposals persisted as evidence."""
        if self._proposal is not None:
            return self._proposal
        viable = [c for c in self._candidates
                  if self.operator_id in c["signer_ids"]
                  and self._observations.get(self.operator_id)
                  == c["outcome"]
                  and all(self._observations.get(i) == c["outcome"]
                          for i in c["signer_ids"])]
        if viable:
            self._proposal = min(
                viable, key=lambda c: (c["signer_ids"],
                                       _canonical(c["outcome"])))
        return self._proposal

    def _record_evidence(self, entry):
        if entry not in self._evidence:
            self._evidence.append(entry)

    def _refuse(self, reason):
        if reason not in self.refusals:
            self.refusals.append(reason)
        return reason

    def _save(self):
        self._snap["sender"] = {"seq": self._sender._seq,
                                "prev": self._sender._prev}
        # Evidence and liveness state ride every save (M4), so the
        # receive that learned an equivocation, a candidate or a
        # share is the receive that persisted it.
        self._snap["inbox"] = {
            "seen": [[a, b, h] for (a, b), h in
                     sorted(self._inbox._seen.items())],
            "chain": [[a, b, h] for (a, b), h in
                      sorted(self._inbox._chain.items())],
            "equivocations": copy.deepcopy(self._inbox.equivocations)}
        self._snap["peer_observations"] = {
            str(i): o for i, o in self._observations.items()
            if i != self.operator_id}
        self._snap["proposal_candidates"] = copy.deepcopy(self._candidates)
        self._snap["peer_shares"] = {
            str(i): [dkg_transport._encode_scalar(x) for x in shares]
            for i, shares in self._shares.items()
            if i != self.operator_id}
        self._snap["equivocation_evidence"] = copy.deepcopy(self._evidence)
        try:
            self._state.save(self._snap)
        except Exception as exc:
            # Fail closed: material may have burned in memory that
            # disk does not know about. This operator sends nothing
            # further, ever, in this life.
            self._fatal = f"state save failed: {exc}"
            raise EarlyTransportError(self._fatal) from None

    def close(self):
        self._state.close()

    @property
    def burned(self):
        return self._snap["burned"] is not None

    def status(self):
        with self._lock:
            return {"operator_id": self.operator_id,
                    "event_id": self.event_id, "path": self.path,
                    "pid": os.getpid(), "burned": self.burned,
                    "observations_seen": sorted(self._observations),
                    "shares_seen": sorted(self._shares),
                    "proposal": copy.deepcopy(self._proposal),
                    "published": self.published,
                    "share_envelopes": (
                        {i: transport.envelope_hash(env)
                         for i, env in sorted(
                             self._snap["burned"]["envelopes"].items())}
                        if self.burned else {}),
                    "proposal_candidates": copy.deepcopy(self._candidates),
                    "equivocation_evidence": copy.deepcopy(self._evidence),
                    "inbox_equivocations": copy.deepcopy(
                        self._inbox.equivocations),
                    "refusals": list(self.refusals),
                    "fatal": self._fatal}

    # -- envelopes ------------------------------------------------

    def _envelope(self, kind, recipient, payload):
        return self._sender.send(kind, recipient, _canonical(payload))

    def outgoing(self):
        """[(recipient_id or None for every peer, envelope)] -- the
        exact persisted envelopes, re-sendable forever. Nothing is
        minted here, so a retry can never become a second share."""
        with self._lock:
            if self._fatal:
                return []
            out = []
            if self._snap["observation_envelope"] is not None:
                out.append((None, self._snap["observation_envelope"]))
            if self._snap["proposal_envelope"] is not None:
                out.append((None, self._snap["proposal_envelope"]))
            if self._snap["burned"] is not None:
                for recipient, env in sorted(
                        self._snap["burned"]["envelopes"].items(),
                        key=lambda kv: int(kv[0])):
                    out.append((int(recipient), env))
            return copy.deepcopy(out)

    def receive(self, env):
        with self._lock:
            if self._fatal:
                raise EarlyTransportError(self._fatal)
            try:
                result = self._inbox.receive(env)  # signature, session
            except transport.EquivocationError:
                self._save()    # the evidence outlives this process
                raise
            # A duplicate is re-judged, not skipped: the inbox
            # marks an envelope seen before this layer judges it,
            # so a share refused for outrunning its proposal must
            # be processable on redelivery. Every handler below is
            # idempotent for identical material and refuses
            # different material for one binding.
            sender, kind = result["sender"], result["kind"]
            try:
                try:
                    payload = json.loads(result["payload"].decode())
                except (ValueError, UnicodeDecodeError,
                        RecursionError):
                    raise EarlyTransportError(
                        "envelope payload is not JSON") from None
                handler = {OBSERVATION_KIND: self._on_observation,
                           PROPOSAL_KIND: self._on_proposal,
                           SHARE_KIND: self._on_share}.get(kind)
                if handler is None or not isinstance(payload, dict) \
                        or payload.get("v") != 1 \
                        or payload.get("event_id") != self.event_id:
                    raise EarlyTransportError(
                        f"kind {kind!r} or payload is not this "
                        "session's early-transport material")
                handler(sender, payload)
            finally:
                # Accepted or refused, what this receive learned --
                # inbox slots, a candidate, an equivocation -- is
                # durable before the answer leaves (M4).
                self._save()
            return {"status": "accepted", "kind": kind,
                    "sender": sender}

    def _check_signers(self, signer_ids):
        if not isinstance(signer_ids, list) \
                or signer_ids != sorted(set(signer_ids)) \
                or not all(_is_int(i) and i in self.roster
                           for i in signer_ids) \
                or len(signer_ids) < es.THRESHOLD:
            raise EarlyTransportError(
                f"signer set {signer_ids!r} is not a sorted "
                f"threshold set of this roster")
        return signer_ids

    def _on_observation(self, sender, payload):
        if set(payload) != {"v", "type", "event_id", "outcome",
                            "observed_at"} \
                or payload["type"] != "observation" \
                or not _is_int(payload["observed_at"]):
            raise EarlyTransportError("observation shape invalid")
        outcome = validate_outcome(self.path, self.announcement,
                                   payload["outcome"])
        when = event_time(self.path, self.announcement)
        if payload["observed_at"] < when:
            raise EarlyTransportError(
                f"operator {sender} observed before the event "
                f"({payload['observed_at']} < {when}); an early "
                "attestation is refused, not queued")
        if payload["observed_at"] > self._clock() \
                + MAX_CLOCK_SKEW_SECONDS:
            raise EarlyTransportError(
                f"operator {sender}'s clock is implausibly ahead; "
                "observation refused")
        deadline = event_deadline(self.path, self.announcement)
        if payload["observed_at"] > deadline:
            raise EarlyTransportError(
                f"operator {sender} observed at "
                f"{payload['observed_at']}, after this event's "
                f"deadline {deadline}; the maturity event owns the "
                "vault by then, and an early observation past the "
                "window is refused, not queued")
        standing = self._observations.get(sender)
        if standing is not None and standing != outcome:
            self._record_evidence(
                {"type": "observation", "sender": sender,
                 "first": standing, "second": outcome})
            raise EarlyTransportError(
                f"operator {sender} observed {standing} and then "
                f"{outcome}; equivocation, the second is refused")
        self._observations[sender] = outcome
        self._select_proposal()

    def _on_proposal(self, sender, payload):
        if set(payload) != {"v", "type", "event_id", "outcome",
                            "signer_ids"} \
                or payload["type"] != "proposal":
            raise EarlyTransportError("proposal shape invalid")
        if sender != self.proposer_id:
            raise EarlyTransportError(
                f"operator {sender} is not this event's proposer")
        outcome = validate_outcome(self.path, self.announcement,
                                   payload["outcome"])
        signer_ids = self._check_signers(payload["signer_ids"])
        if sender not in signer_ids:
            # The honest proposer proposes its own observation
            # with itself in the set (_maybe_propose); a set the
            # proposer will not sign is poison, never standing
            # (final adversarial, 2026-12-18).
            raise EarlyTransportError(
                "proposer is not in its own signer set; refusing "
                "a proposal its author will not sign")
        proposal = {"outcome": outcome, "signer_ids": signer_ids}
        if self.burned and self._proposal != proposal:
            # Recorded, never obeyed: after a burn this is the
            # second-reveal attempt itself.
            self._record_evidence(
                {"type": "proposal_after_burn", "sender": sender,
                 "standing": self._proposal, "second": proposal})
            self._refuse(
                f"proposal {proposal} differs from the standing "
                f"{self._proposal} and this operator's nonces are "
                "already burned; a second share under one nonce "
                "leaks the key share; refused")
            raise EarlyTransportError(self.refusals[-1])
        if proposal not in self._candidates:
            if self._candidates:
                # One proposer, two signed proposals: equivocation
                # evidence, persisted -- and still not a veto. The
                # viable candidate, whenever it arrived, is the one
                # selection can pick (M4's poison proposal stood
                # until restart and blocked the correct one).
                self._record_evidence(
                    {"type": "proposal", "sender": sender,
                     "candidates": copy.deepcopy(self._candidates),
                     "second": proposal})
            self._candidates.append(proposal)
        if self._observations.get(self.operator_id) is not None \
                and outcome != self._observations[self.operator_id]:
            self._refuse(
                f"proposal outcome {outcome} is not this operator's "
                f"own observation "
                f"{self._observations[self.operator_id]}; kept as "
                "evidence, never standing, no share, no burn")
        self._select_proposal()

    def _on_share(self, sender, payload):
        if set(payload) != {"v", "type", "event_id", "outcome",
                            "signer_ids", "shares"} \
                or payload["type"] != "attest_share":
            raise EarlyTransportError("share shape invalid")
        outcome = validate_outcome(self.path, self.announcement,
                                   payload["outcome"])
        signer_ids = self._check_signers(payload["signer_ids"])
        if sender not in signer_ids:
            raise EarlyTransportError(
                f"operator {sender} shared for a set it is not in")
        self._select_proposal()
        if self._proposal is None or self._proposal != {
                "outcome": outcome, "signer_ids": signer_ids}:
            raise EarlyTransportError(
                "share names no standing proposal; shares follow a "
                "verified proposal, never lead one")
        shares = payload["shares"]
        if not isinstance(shares, list) \
                or len(shares) != len(self._snap["nonces"]):
            raise EarlyTransportError(
                "share count is not this event's nonce count")
        values = []
        for share in shares:
            try:
                value = dkg_transport._decode_scalar(share)
            except ValueError:
                raise EarlyTransportError(
                    "share is not a canonical scalar") from None
            if not 1 <= value <= _N - 1:
                raise EarlyTransportError("share scalar out of range")
            values.append(value)
        standing = self._shares.get(sender)
        if standing is not None and standing != values:
            self._record_evidence(
                {"type": "share", "sender": sender,
                 "first": [dkg_transport._encode_scalar(x)
                           for x in standing],
                 "second": payload["shares"]})
            raise EarlyTransportError(
                f"operator {sender} sent two different shares for "
                "one binding; equivocation, the second is refused")
        self._shares[sender] = values
        self._share_binding = (_canonical(outcome), tuple(signer_ids))

    # -- the steps ------------------------------------------------

    def step(self):
        """Advance what can advance: observe, propose, burn and
        share, aggregate and publish. Returns the status. Sending
        is the caller's, from outgoing()."""
        with self._lock:
            if self._fatal:
                raise EarlyTransportError(self._fatal)
            now = self._clock()
            self._maybe_observe(now)
            self._maybe_propose()
            self._maybe_share(now)
            self._maybe_publish(now)
            return self.status()

    def _maybe_observe(self, now):
        if self._snap["observation_envelope"] is not None \
                or self._observation is None:
            return
        if now < event_time(self.path, self.announcement):
            return      # the event has not happened; silence
        deadline = event_deadline(self.path, self.announcement)
        if now > deadline:
            self._refuse(
                f"this event's deadline {deadline} has passed; no "
                "observation is signed after the window, however "
                "genuine the passage it would claim")
            return
        self._snap["observation_envelope"] = self._envelope(
            OBSERVATION_KIND, transport.BROADCAST,
            {"v": 1, "type": "observation", "event_id": self.event_id,
             "outcome": self._observation, "observed_at": int(now)})
        self._observations[self.operator_id] = self._observation
        self._save()

    def _maybe_propose(self):
        if self.operator_id != self.proposer_id \
                or self._snap["proposal_envelope"] is not None \
                or self._observation is None \
                or self.operator_id not in self._observations:
            return
        agreeing = sorted(oid for oid, outcome
                          in self._observations.items()
                          if outcome == self._observation)
        if len(agreeing) < es.THRESHOLD:
            return
        proposal = {"outcome": self._observation,
                    "signer_ids": agreeing}
        self._candidates.append(proposal)
        self._snap["proposal_envelope"] = self._envelope(
            PROPOSAL_KIND, transport.BROADCAST,
            {"v": 1, "type": "proposal", "event_id": self.event_id,
             **proposal})
        self._select_proposal()
        self._save()

    def _maybe_share(self, now):
        self._select_proposal()
        if self.burned or self._proposal is None:
            return
        deadline = event_deadline(self.path, self.announcement)
        if now > deadline:
            # Observations signed in time, agreement completed too
            # late: a new burn now would race the maturity CETs
            # with a nonce the window already closed (M4).
            self._refuse(
                f"this event's deadline {deadline} has passed; no "
                "new nonce burns after the window")
            return
        outcome = self._proposal["outcome"]
        signer_ids = self._proposal["signer_ids"]
        if self.operator_id not in signer_ids:
            return
        if self._observations.get(self.operator_id) != outcome:
            self._refuse(
                f"proposal outcome {outcome} is not this operator's "
                f"own observation "
                f"{self._observations.get(self.operator_id)}; no "
                "share, no burn")
            return
        unseen = [i for i in signer_ids
                  if self._observations.get(i) != outcome]
        if unseen:
            return      # agreement not yet verified here; wait
        self._burn_and_share(outcome, signer_ids)

    def _burn_and_share(self, outcome, signer_ids):
        announcement = self.announcement
        messages = outcome_messages(self.path, announcement, outcome)
        nonce_hexes = _nonce_hexes(self.path, announcement)
        key_secret = int(self._snap["key_share"]["secret"], 16)
        lam = frost._lagrange_at_zero(signer_ids, self.operator_id)
        values = []
        for nonce, nonce_hex, message in zip(
                self._snap["nonces"], nonce_hexes, messages, strict=True):
            if nonce["secret"] is None:
                raise EarlyTransportError(
                    "nonce secret already destroyed without a burn "
                    "record; refusing")
            if "02" + nonce["group_pubkey"] != nonce_hex:
                raise EarlyTransportError(
                    "nonce share does not match the announcement's "
                    "pinned point")
            e = es._challenge(nonce_hex, announcement["oracle_pubkey"],
                              message)
            z = lam * (int(nonce["secret"], 16) + e * key_secret) % _N
            if z == 0:
                raise EarlyTransportError("attestation share is zero")
            values.append(z)
        payload = {"v": 1, "type": "attest_share",
                   "event_id": self.event_id, "outcome": outcome,
                   "signer_ids": signer_ids,
                   "shares": [dkg_transport._encode_scalar(z)
                              for z in values]}
        envelopes = {str(i): self._envelope(SHARE_KIND, i, payload)
                     for i in signer_ids if i != self.operator_id}
        # The burn, whole, in one durable save -- before any of
        # these envelopes can be sent.
        for nonce in self._snap["nonces"]:
            nonce["secret"] = None
        self._snap["burned"] = {
            "outcome": outcome, "signer_ids": signer_ids,
            "own_shares": payload["shares"], "envelopes": envelopes,
            "burned_at": int(self._clock())}
        self._save()
        self._shares[self.operator_id] = values
        self._share_binding = (_canonical(outcome), tuple(signer_ids))

    def _maybe_publish(self, now):
        if self.published is not None or self._proposal is None:
            return
        signer_ids = self._proposal["signer_ids"]
        if not set(signer_ids) <= set(self._shares):
            self._complete_since = None
            return
        if self._complete_since is None:
            self._complete_since = now
        if self.operator_id != self.proposer_id \
                and now - self._complete_since < self._grace:
            return      # the proposer publishes; then anyone may
        outcome = self._proposal["outcome"]
        announcement = self.announcement
        messages = outcome_messages(self.path, announcement, outcome)
        secrets = []
        for index, (nonce, nonce_hex, message) in enumerate(zip(
                self._snap["nonces"],
                _nonce_hexes(self.path, announcement), messages, strict=True)):
            verification = {
                i: (dkg_transport._decode_point(
                        self._snap["verification_key"][str(i)]),
                    dkg_transport._decode_point(
                        nonce["verification"][str(i)]))
                for i in signer_ids}
            try:
                secrets.append(es._aggregate(
                    {i: self._shares[i][index] for i in signer_ids},
                    nonce_hex, announcement["oracle_pubkey"], message,
                    verification))
            except es.EarlySettlementError as exc:
                # Identifiable abort: named, nothing published, and
                # not retried into a different set -- the nonces of
                # the honest signers are burned for this binding.
                self._refuse(f"aggregation refused: {exc}")
                self.published = "aggregation_refused"
                return
        reveal = reveal_of(self.path, announcement, outcome, secrets)
        failures = verify_reveal(self.path, announcement, outcome,
                                 reveal)
        if failures:
            self._refuse(f"aggregated reveal does not verify: "
                         f"{failures}")
            self.published = "aggregation_refused"
            return
        # Atomic with aggregation: the board is the reveal's first
        # and only destination.
        self.published = self._publish_aggregated(outcome, reveal)

    def _publish_aggregated(self, outcome, reveal):
        """Publish one verified aggregate, counting only success
        as success (H1: any standing slot used to read as
        already_on_board, fake secret included). The board's
        reveals are verified against the pinned announcement, so
        a standing reveal is real -- but a DIFFERENT real reveal
        is a threshold that attested twice, and a board refusal
        is a refusal: both are recorded by name and neither exits
        as this operator's reveal on board."""
        standing = self.board.reveals().get(self.event_id)
        if standing is not None:
            if standing["outcome"] == outcome \
                    and standing["reveal"] == reveal:
                return "already_on_board"
            self._refuse(
                f"the board already holds a different verified "
                f"reveal for {self.event_id!r} "
                f"({standing['outcome']} against this operator's "
                f"{outcome}); evidence of a threshold that "
                "attested twice, not this operator's success")
            return "board_refused"
        try:
            result = self.board.publish(self.operator_id, self.path,
                                        outcome, reveal,
                                        self._identity)
        except EarlyTransportError as exc:
            self._refuse(f"board refused the reveal: {exc}")
            return "board_refused"
        return result["status"]


# --- the operator process -------------------------------------------

def run_operator(config):
    identity = load_identity_secret(config["identity_secret_path"])
    header = operator_state.read_header(config["state_path"])
    probe = operator_state.StateFile(
        config["state_path"], identity,
        header={k: header[k] for k in
                ("roster_id", "operator_id", "tier", "key_epoch")})
    try:
        roster = transport.Roster(
            {int(i): p for i, p in probe.load()["roster"].items()})
    finally:
        probe.close()
    board = BoardFile(roster, config["board_path"])
    # Emulation clock, labelled: a rehearsal whose event sits in
    # another year shifts its operators together instead of
    # asking the protocol to ignore its own deadline. Absent is
    # the real clock; a deployment has no business setting it.
    offset = float(config.get("clock_offset_seconds", 0))
    operator = EarlyOperator(
        state_path=config["state_path"], identity_secret=identity,
        board=board, proposer_id=config["proposer_id"],
        observation=config.get("observation"),
        aggregate_grace_seconds=config.get(
            "aggregate_grace_seconds",
            DEFAULT_AGGREGATE_GRACE_SECONDS),
        clock=lambda: time.time() + offset)
    peers = {int(i): tuple(address)
             for i, address in config["peers"].items()
             if int(i) != operator.operator_id}
    node = socket_carrier.SocketCarrierNode(
        operator, host=config["bind"][0], port=config["bind"][1])
    answered = {}       # envelope hash -> {peer: ack status}
    deadline = time.monotonic() + float(config.get("timeout_seconds",
                                                    120))
    outcome = "deadline"
    try:
        while time.monotonic() < deadline:
            operator.step()
            for recipient, env in operator.outgoing():
                targets = ([recipient] if recipient is not None
                           else sorted(peers))
                seen = answered.setdefault(
                    transport.envelope_hash(env), {})
                for peer in targets:
                    if peer in seen or peer not in peers:
                        continue
                    try:
                        ack = socket_carrier.send_envelope(
                            env, peers[peer], timeout=2.0)
                        # A refusal can be order, not verdict (a
                        # share that outran the proposal to this
                        # peer); only acceptance ends delivery.
                        if ack.get("status") in ("accepted",
                                                 "duplicate"):
                            seen[peer] = ack["status"]
                    except socket_carrier.SocketCarrierError:
                        pass    # absence; retried, never invented
            status = operator.status()
            status["address"] = list(node.address)
            status["deliveries"] = {
                h[:12]: {str(p): s for p, s in sorted(v.items())}
                for h, v in answered.items()}
            if config.get("status_path"):
                _atomic_write(config["status_path"],
                              _canonical(status) + b"\n")
            if status["published"] in ("aggregation_refused",
                                       "board_refused"):
                # Judged first: a different verified reveal standing
                # on the board is this operator's refusal, never its
                # reveal_on_board (H1).
                outcome = status["published"]
                break
            if operator.event_id in board.reveals():
                # Verified against the pinned announcement by the
                # board itself; a fake or malformed entry is
                # quarantined there and never reaches this line.
                outcome = "reveal_on_board"
                # One last delivery pass happened above; peers that
                # missed a share can read the board, which is the
                # point of publishing there first.
                break
            time.sleep(float(config.get("poll_seconds", 0.1)))
    finally:
        status = operator.status()
        status["exit"] = outcome
        if config.get("status_path"):
            _atomic_write(config["status_path"],
                          _canonical(status) + b"\n")
        node.close()
        operator.close()
    return outcome


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1:
        print("usage: python -m prototype.oracle.early_transport "
              "CONFIG.json", file=sys.stderr)
        return 2
    with open(argv[0], "rb") as fh:
        config = json.loads(fh.read().decode())
    outcome = run_operator(config)
    print(outcome)
    return 0 if outcome == "reveal_on_board" else 1


if __name__ == "__main__":
    raise SystemExit(main())
