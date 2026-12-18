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
#    only name a set the signers can each verify. Coordinator
#    liveness is a real limit, stated below.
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
#    board's write-once slot for the event, under the board lock,
#    atomically renamed and fsynced. No function returns an
#    unpublished reveal to a caller, a party or a peer. A slot
#    already holding the identical reveal is success; a slot
#    holding a different one is evidence, refused, never
#    overwritten.
#
# Clock discipline: no observation before the checkpoint (or
# before a first-passage event's starts_at), no observation
# dated before the event or implausibly in the future accepted
# from a peer. An operator whose clock says the event has not
# happened stays silent; it does not attest early because peers
# did.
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
# - Six colluding operators can still reveal privately, exactly
#   as the design records: this transport makes the honest path
#   board-first and gives no private channel, it does not repeal
#   the trust model. Snapshot rollback is operator_state.py's
#   stated limit, inherited unchanged.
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
    pinned roster; a tampered file refuses, it is never repaired.
    """

    def __init__(self, roster, path, context=BOARD_CONTEXT):
        self.roster = roster
        self.path = os.fspath(path)
        self.context = context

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
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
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

    def reveals(self):
        """{event_id: {v, path, outcome, reveal}} from the verified
        chain. An entry whose payload is not this writer's shape
        refuses the read by name: a board carrying material nobody
        can judge is not silently skimmed."""
        fd = self._locked()
        try:
            board = self._load()
        finally:
            os.close(fd)
        out = {}
        for entry in board.entries():
            try:
                payload = json.loads(bytes.fromhex(
                    entry["payload"]).decode())
            except (ValueError, UnicodeDecodeError):
                payload = None
            if not isinstance(payload, dict) or set(payload) != {
                    "v", "path", "outcome", "reveal"} \
                    or payload["v"] != 1 \
                    or payload["path"] not in _PATHS \
                    or not isinstance(payload["reveal"], dict) \
                    or payload["reveal"].get("event_id") != entry["slot"]:
                raise EarlyTransportError(
                    f"board slot {entry['slot']!r} does not hold an "
                    "early reveal of this writer's shape")
            out[entry["slot"]] = payload
        return out

    def publish(self, author, path, outcome, reveal, identity_secret):
        """Append the reveal to its event's write-once slot, under
        the lock, durably. The identical reveal already standing
        (whoever published it) is success and appends nothing; a
        different one is evidence of a threshold that revealed
        twice, and is refused with both payloads named."""
        slot = reveal["event_id"]
        payload = _canonical({"v": 1, "path": path, "outcome": outcome,
                              "reveal": reveal})
        fd = self._locked()
        try:
            board = self._load()
            standing = board.get(slot)
            if standing is not None:
                if standing["payload"] == payload.hex():
                    return {"status": "already_published",
                            "entry": standing}
                raise EarlyTransportError(
                    f"board slot {slot!r} already holds a DIFFERENT "
                    f"reveal by operator {standing['author']}; two "
                    "reveals under one event's nonces are evidence, "
                    "never an overwrite")
            entry = board.post(author, slot, payload, identity_secret)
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
        self._proposal = None       # accepted {outcome, signer_ids}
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
            self._proposal = {"outcome": payload["outcome"],
                              "signer_ids": payload["signer_ids"]}
        if snap["burned"] is not None:
            burned = snap["burned"]
            self._proposal = {"outcome": burned["outcome"],
                              "signer_ids": burned["signer_ids"]}
            self._share_binding = (_canonical(burned["outcome"]),
                                   tuple(burned["signer_ids"]))
            self._shares[self.operator_id] = [
                int(s, 16) for s in burned["own_shares"]]

    def _refuse(self, reason):
        if reason not in self.refusals:
            self.refusals.append(reason)
        return reason

    def _save(self):
        self._snap["sender"] = {"seq": self._sender._seq,
                                "prev": self._sender._prev}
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
            result = self._inbox.receive(env)   # signature, session
            # A duplicate is re-judged, not skipped: the inbox
            # marks an envelope seen before this layer judges it,
            # so a share refused for outrunning its proposal must
            # be processable on redelivery. Every handler below is
            # idempotent for identical material and refuses
            # different material for one binding.
            sender, kind = result["sender"], result["kind"]
            try:
                payload = json.loads(result["payload"].decode())
            except (ValueError, UnicodeDecodeError):
                raise EarlyTransportError(
                    "envelope payload is not JSON") from None
            handler = {OBSERVATION_KIND: self._on_observation,
                       PROPOSAL_KIND: self._on_proposal,
                       SHARE_KIND: self._on_share}.get(kind)
            if handler is None or not isinstance(payload, dict) \
                    or payload.get("v") != 1 \
                    or payload.get("event_id") != self.event_id:
                raise EarlyTransportError(
                    f"kind {kind!r} or payload is not this session's "
                    "early-transport material")
            handler(sender, payload)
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
        standing = self._observations.get(sender)
        if standing is not None and standing != outcome:
            raise EarlyTransportError(
                f"operator {sender} observed {standing} and then "
                f"{outcome}; equivocation, the second is refused")
        self._observations[sender] = outcome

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
        if self._proposal is not None and self._proposal != proposal:
            # Recorded, never obeyed: after a burn this is the
            # second-reveal attempt itself.
            self._refuse(
                f"proposal {proposal} differs from the standing "
                f"{self._proposal}"
                + (" and this operator's nonces are already burned; "
                   "a second share under one nonce leaks the key "
                   "share" if self.burned else "")
                + "; refused")
            raise EarlyTransportError(self.refusals[-1])
        self._proposal = proposal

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
            self._maybe_share()
            self._maybe_publish(now)
            return self.status()

    def _maybe_observe(self, now):
        if self._snap["observation_envelope"] is not None \
                or self._observation is None:
            return
        if now < event_time(self.path, self.announcement):
            return      # the event has not happened; silence
        self._snap["observation_envelope"] = self._envelope(
            OBSERVATION_KIND, transport.BROADCAST,
            {"v": 1, "type": "observation", "event_id": self.event_id,
             "outcome": self._observation, "observed_at": int(now)})
        self._observations[self.operator_id] = self._observation
        self._save()

    def _maybe_propose(self):
        if self.operator_id != self.proposer_id \
                or self._proposal is not None \
                or self._observation is None \
                or self.operator_id not in self._observations:
            return
        agreeing = sorted(oid for oid, outcome
                          in self._observations.items()
                          if outcome == self._observation)
        if len(agreeing) < es.THRESHOLD:
            return
        self._proposal = {"outcome": self._observation,
                          "signer_ids": agreeing}
        self._snap["proposal_envelope"] = self._envelope(
            PROPOSAL_KIND, transport.BROADCAST,
            {"v": 1, "type": "proposal", "event_id": self.event_id,
             **self._proposal})
        self._save()

    def _maybe_share(self):
        if self.burned or self._proposal is None:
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
                self._snap["nonces"], nonce_hexes, messages):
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
        if self.event_id in self.board.reveals():
            self.published = "already_on_board"
            return
        outcome = self._proposal["outcome"]
        announcement = self.announcement
        messages = outcome_messages(self.path, announcement, outcome)
        secrets = []
        for index, (nonce, nonce_hex, message) in enumerate(zip(
                self._snap["nonces"],
                _nonce_hexes(self.path, announcement), messages)):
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
        result = self.board.publish(self.operator_id, self.path,
                                    outcome, reveal, self._identity)
        self.published = result["status"]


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
    operator = EarlyOperator(
        state_path=config["state_path"], identity_secret=identity,
        board=board, proposer_id=config["proposer_id"],
        observation=config.get("observation"),
        aggregate_grace_seconds=config.get(
            "aggregate_grace_seconds",
            DEFAULT_AGGREGATE_GRACE_SECONDS))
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
            if operator.event_id in board.reveals():
                outcome = "reveal_on_board"
                # One last delivery pass happened above; peers that
                # missed a share can read the board, which is the
                # point of publishing there first.
                break
            if status["published"] == "aggregation_refused":
                outcome = "aggregation_refused"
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
