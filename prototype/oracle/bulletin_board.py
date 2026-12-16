# Authenticated bulletin board for the Phase 2 threshold oracle.
#
# transport.py is honest that its broadcast means "addressed to
# all", not Byzantine agreement: a Byzantine sender can show
# different broadcasts to different subsets, and the sequence/
# chain equivocation evidence only exists for an operator who
# receives both versions. The DKG (dkg_transport.py) and the
# resharing (reshare_transport.py) inherit that assumption --
# the standard GJKR/Pedersen common-view broadcast assumption,
# stated there as a limit. This module is the authenticated
# bulletin board that removes the assumption for the rounds
# posted to it:
#
# - A board is bound to one pinned roster and one caller
#   context (for the DKG, the session id, which already binds
#   roster, purpose and tier/event). `board_id` hashes both,
#   and the first entry chains to it, so an entry replayed
#   into another roster, session or board fails verification
#   instead of being read as posted there.
# - Entries are append-only and hash-chained: each entry is
#   signed by the author's roster identity key over
#   domain-separated canonical JSON binding roster, context,
#   sequence, author, write-once slot, payload and the
#   previous entry's hash. Sequence numbers are contiguous
#   from 1 with no gaps, so a dropped, reordered or inserted
#   entry breaks the chain on re-verification.
# - A slot is write-once. Re-posting the identical
#   (author, slot, payload) is an idempotent no-op returning
#   the existing entry. A conflicting post to the same slot
#   is refused and yields signed evidence: the standing entry
#   plus the conflicting signed entry the author attempted.
#   When both entries carry the same author -- the intended
#   use, where the slot names its author, as the DKG
#   commitment slot does -- that pair is equivocation
#   evidence verifiable from the pinned roster alone
#   (`verify_equivocation`), by anyone, without trusting the
#   board or whoever carried the evidence. A conflict from a
#   different author is slot squatting, refused the same way
#   but not equivocation, and the verifier says so.
# - A snapshot is the portable form: plain JSON-able data
#   (roster id, context, entries). Import re-verifies every
#   entry from the pinned roster -- shape, roster/context
#   binding, author membership, slot uniqueness, contiguous
#   sequence, hash chain and every signature; stored values
#   are never trusted. Forged, tampered, reordered or
#   dropped-entry snapshots fail to load, with nothing
#   partially applied.
# - `check_common_view` compares two verified snapshots and
#   names the first divergent sequence, so two operators who
#   were shown different boards (a fork) can detect it by
#   exchanging snapshots or heads; a snapshot that is a
#   prefix of the other is compatible -- one operator simply
#   saw fewer entries.
#
# dkg_transport.py wires the DKG broadcast rounds --
# commitments, complaints and responses -- onto this board
# behind an optional caller-supplied board,
# reshare_transport.py wires the resharing broadcast rounds
# the same way under `reshare_`-namespaced slots that cannot
# collide with the DKG slots, and tier_operator.py wires the
# announcement-signing rounds (`sign_commitment:<signer>`,
# `announcement_share:<signer>`) and the attestation reveal
# (`attest_share:<signer>`) the same way, each session's id
# as the board context: the sender posts its payload before
# the envelope is delivered, and a recipient accepts a
# broadcast envelope only when it matches the board entry
# for that round's slot. A sender showing different
# broadcasts to different subsets is then caught by every
# recipient holding the board view, not only by one who
# received both envelopes.
#
# Honest limits: this is an in-process emulation of a board,
# not a consensus protocol and not a deployment. There is no
# board operator, availability, replication, deadline or
# clock here: who runs the board, how entries propagate, how
# fresh a recipient's board view must be before it judges an
# envelope, and what happens when the board withholds or
# forks are caller/deployment questions, deliberately not
# invented as policy in code. Withholding stays possible (an
# entry never shown is absence, and absence at a phase
# deadline keeps the protocol's existing meaning); forking
# stays possible and is detectable only by comparing
# snapshots/heads between operators -- the board makes a
# split view provable, it does not prevent one, and two
# subsets that never compare views can still diverge. A
# compromised identity key signs board entries exactly as it
# signs envelopes; rotation is roster_rotation.py's
# certificate and revocation is not defined. Payloads are
# public by design -- only broadcast-round material belongs
# here, never a private share. A real board (replicated,
# available, operated by parties who do not trust each other)
# is a post-v1.0 deployment limit, never a v1.0 gate.
#
# Test only. No mainnet keys, no real funds, no real value.

import copy

from . import transport
from .bip340 import _tagged_hash, pubkey_from_secret, schnorr_sign, \
    schnorr_verify

MAX_SLOT = 128
MAX_CONTEXT = 256

_ENTRY_FIELDS = frozenset({
    "v", "roster", "context", "seq", "author", "slot",
    "payload", "prev", "sig",
})
_SNAPSHOT_FIELDS = frozenset({"v", "roster", "context", "entries"})
_EVIDENCE_FIELDS = frozenset({
    "v", "roster", "context", "slot", "first", "second",
})


class BulletinBoardError(transport.TransportError):
    pass


class SlotConflictError(BulletinBoardError):
    """A write-once slot already holds a different entry.

    `evidence` carries both signed entries (the standing one
    and the refused attempt) so the caller can present it;
    `verify_equivocation` checks it from the pinned roster
    alone when both entries share one author.
    """

    def __init__(self, message, evidence):
        super().__init__(message)
        self.evidence = evidence


def _board_id(roster_id, context):
    return _tagged_hash(
        "SFD-BULLETIN-BOARD",
        bytes.fromhex(roster_id)
        + len(context.encode()).to_bytes(2, "big")
        + context.encode()).hex()


def _entry_digest(entry):
    # Domain-separated canonical bytes binding every signed
    # field; the signature itself is the only exclusion.
    return _tagged_hash(
        "SFD-BULLETIN-BOARD-ENTRY",
        transport._canonical(
            {k: entry[k] for k in sorted(_ENTRY_FIELDS - {"sig"})}))


def entry_hash(entry):
    return _tagged_hash(
        "SFD-BULLETIN-BOARD-HASH",
        transport._canonical(entry)).hex()


def _check_context(context):
    if not isinstance(context, str) or not context \
            or len(context) > MAX_CONTEXT:
        raise BulletinBoardError(
            "board context must be a non-empty string of at "
            f"most {MAX_CONTEXT} characters")
    return context


def _check_slot(slot):
    if not isinstance(slot, str) or not slot \
            or len(slot) > MAX_SLOT:
        raise BulletinBoardError(
            "slot must be a non-empty string of at most "
            f"{MAX_SLOT} characters")
    return slot


def _validate_entry(roster, context, entry, *,
                    expect_seq=None, expect_prev=None):
    """Strict-shape load of one entry against the pinned roster.

    Re-verifies binding, author membership, payload cap and
    signature; sequence/chain position only when the caller
    states the expectation (snapshot import does, equivocation
    evidence cannot -- the refused entry was never appended).
    Returns a clean copy; stored values are never trusted.
    """
    if not isinstance(entry, dict) or set(entry) != _ENTRY_FIELDS:
        raise BulletinBoardError("board entry field set mismatch")
    if entry["v"] != 1 or isinstance(entry["v"], bool):
        raise BulletinBoardError("unsupported board entry version")
    if entry["roster"] != roster.roster_id:
        raise BulletinBoardError("board entry is for another roster")
    if entry["context"] != context:
        raise BulletinBoardError(
            "board entry is for another board context (replay "
            "across sessions/boards refused)")
    if not transport._is_int(entry["seq"]) or entry["seq"] < 1:
        raise BulletinBoardError("board entry sequence out of range")
    if expect_seq is not None and entry["seq"] != expect_seq:
        raise BulletinBoardError(
            f"board entry sequence {entry['seq']} out of order "
            f"(expected {expect_seq}); dropped, inserted or "
            "reordered entries are refused")
    if not transport._is_int(entry["author"]) \
            or entry["author"] not in roster:
        raise BulletinBoardError("board entry author is not in "
                                 "the roster")
    _check_slot(entry["slot"])
    payload = transport._hex_bytes(entry["payload"])
    if payload is None or len(payload) > transport.MAX_PAYLOAD:
        raise BulletinBoardError(
            "board entry payload malformed or over cap")
    if transport._hex_bytes(entry["prev"], 32) is None:
        raise BulletinBoardError("board entry prev hash malformed")
    if expect_prev is not None and entry["prev"] != expect_prev:
        raise BulletinBoardError(
            "board entry does not chain to its predecessor "
            "(dropped, inserted or reordered entries are refused)")
    sig = transport._hex_bytes(entry["sig"], 64)
    if sig is None:
        raise BulletinBoardError("board entry signature malformed")
    if not schnorr_verify(roster.pubkeys[entry["author"]],
                          _entry_digest(entry), sig):
        raise BulletinBoardError(
            "board entry signature does not verify under the "
            f"roster key for operator {entry['author']}")
    return copy.deepcopy(entry)


class BulletinBoard:
    """Append-only hash-chained board for one roster + context.

    The caller supplies the board (like every other explicit
    term in this prototype): constructing one invents no
    operator, deadline or availability policy. Posting needs
    the author's identity secret, checked against the pinned
    roster exactly as transport.Sender checks it.
    """

    def __init__(self, roster, context):
        if not isinstance(roster, transport.Roster):
            raise BulletinBoardError(
                "board roster must be a pinned transport.Roster")
        self.roster = roster
        self.context = _check_context(context)
        self.board_id = _board_id(roster.roster_id, self.context)
        self._entries = []     # verified entries, seq order
        self._slots = {}       # slot -> entry

    def __len__(self):
        return len(self._entries)

    @property
    def head(self):
        """Hash of the last entry, or the board id when empty."""
        if not self._entries:
            return self.board_id
        return entry_hash(self._entries[-1])

    def entries(self):
        return copy.deepcopy(self._entries)

    def get(self, slot):
        """The standing entry for `slot`, or None."""
        entry = self._slots.get(slot)
        return copy.deepcopy(entry) if entry is not None else None

    def post(self, author, slot, payload, identity_secret):
        """Append one signed entry to a write-once slot.

        Identical re-post (same author, slot and payload)
        returns the standing entry and appends nothing. A
        conflicting post raises SlotConflictError carrying
        both signed entries as evidence and appends nothing.
        """
        _check_slot(slot)
        if not transport._is_int(author) or author not in self.roster:
            raise BulletinBoardError("board author is not in the "
                                     "roster")
        if not isinstance(payload, (bytes, bytearray)):
            raise BulletinBoardError("board payload must be bytes")
        payload = bytes(payload)
        if len(payload) > transport.MAX_PAYLOAD:
            raise BulletinBoardError("board payload exceeds cap")
        if not isinstance(identity_secret, (bytes, bytearray)) \
                or len(identity_secret) != 32:
            raise BulletinBoardError(
                "identity secret must be 32 bytes")
        try:
            pubkey = pubkey_from_secret(bytes(identity_secret))
        except ValueError:
            raise BulletinBoardError(
                "identity secret out of range") from None
        if pubkey != self.roster.pubkeys[author]:
            raise BulletinBoardError(
                "identity secret does not match the roster key "
                f"for operator {author}")
        standing = self._slots.get(slot)
        if standing is not None and standing["author"] == author \
                and standing["payload"] == payload.hex():
            return copy.deepcopy(standing)
        entry = {
            "v": 1,
            "roster": self.roster.roster_id,
            "context": self.context,
            "seq": len(self._entries) + 1,
            "author": author,
            "slot": slot,
            "payload": payload.hex(),
            "prev": self.head,
            "sig": None,
        }
        entry["sig"] = schnorr_sign(
            bytes(identity_secret), _entry_digest(entry)).hex()
        if standing is not None:
            evidence = {
                "v": 1,
                "roster": self.roster.roster_id,
                "context": self.context,
                "slot": slot,
                "first": copy.deepcopy(standing),
                "second": entry,
            }
            if standing["author"] == author:
                raise SlotConflictError(
                    f"operator {author} already posted a "
                    f"different entry to slot {slot!r}; refusing "
                    "the conflicting post (signed equivocation "
                    "evidence attached)", evidence)
            raise SlotConflictError(
                f"slot {slot!r} already holds an entry by "
                f"operator {standing['author']}; refusing the "
                "conflicting post (slot squatting, not "
                "equivocation)", evidence)
        self._entries.append(entry)
        self._slots[slot] = entry
        return copy.deepcopy(entry)

    # -- portable snapshot -------------------------------------------

    def snapshot(self):
        """Portable JSON-able snapshot of the whole board."""
        return {
            "v": 1,
            "roster": self.roster.roster_id,
            "context": self.context,
            "entries": copy.deepcopy(self._entries),
        }

    @classmethod
    def from_snapshot(cls, roster, context, snapshot):
        """Import a snapshot, re-verifying every entry.

        Strict shape; roster/context binding, author
        membership, write-once slot uniqueness, contiguous
        sequence from 1, hash chain rooted at the board id,
        and every signature are re-checked from the pinned
        roster. Any failure raises and nothing is partially
        applied.
        """
        board = cls(roster, context)
        if not isinstance(snapshot, dict) \
                or set(snapshot) != _SNAPSHOT_FIELDS:
            raise BulletinBoardError(
                "board snapshot field set mismatch")
        if snapshot["v"] != 1 or isinstance(snapshot["v"], bool):
            raise BulletinBoardError(
                "unsupported board snapshot version")
        if snapshot["roster"] != roster.roster_id:
            raise BulletinBoardError(
                "board snapshot is for another roster")
        if snapshot["context"] != board.context:
            raise BulletinBoardError(
                "board snapshot is for another board context")
        if not isinstance(snapshot["entries"], list):
            raise BulletinBoardError(
                "board snapshot entries must be a list")
        prev = board.board_id
        for index, raw in enumerate(snapshot["entries"]):
            entry = _validate_entry(
                roster, board.context, raw,
                expect_seq=index + 1, expect_prev=prev)
            if entry["slot"] in board._slots:
                raise BulletinBoardError(
                    f"board snapshot posts slot {entry['slot']!r} "
                    "twice; slots are write-once")
            board._entries.append(entry)
            board._slots[entry["slot"]] = entry
            prev = entry_hash(entry)
        return board


def verify_snapshot(roster, context, snapshot):
    """Verify a snapshot from the pinned roster; return the board."""
    return BulletinBoard.from_snapshot(roster, context, snapshot)


def _as_board(roster, context, view):
    if isinstance(view, BulletinBoard):
        if view.roster.roster_id != roster.roster_id \
                or view.context != context:
            raise BulletinBoardError(
                "board view is for another roster or context")
        view = view.snapshot()
    return BulletinBoard.from_snapshot(roster, context, view)


def check_common_view(roster, context, view_a, view_b):
    """Compare two board views (snapshots or boards) for a fork.

    Both views are fully re-verified from the pinned roster
    first -- a forged view raises rather than comparing. The
    result names the first divergent sequence when the views
    fork; a view that is a prefix of the other is compatible
    (one operator simply saw fewer entries), as are identical
    views.
    """
    board_a = _as_board(roster, context, view_a)
    board_b = _as_board(roster, context, view_b)
    entries_a, entries_b = board_a.entries(), board_b.entries()
    common = 0
    for entry_a, entry_b in zip(entries_a, entries_b):
        if entry_hash(entry_a) != entry_hash(entry_b):
            return {
                "compatible": False,
                "divergent_seq": entry_a["seq"],
                "common_prefix": common,
                "entries_a": len(entries_a),
                "entries_b": len(entries_b),
            }
        common += 1
    return {
        "compatible": True,
        "divergent_seq": None,
        "common_prefix": common,
        "entries_a": len(entries_a),
        "entries_b": len(entries_b),
    }


def verify_equivocation(roster, context, evidence):
    """Verify signed equivocation evidence from the roster alone.

    The evidence is the pair a refused conflicting post
    yields: two entries, both signed by the same roster
    identity key, bound to this roster and context, naming
    the same write-once slot with different payloads. Anyone
    holding the pinned roster can check it; the board and
    whoever carried the evidence need not be trusted. Returns
    True, or raises BulletinBoardError -- including for a
    same-slot conflict between two different authors, which
    is slot squatting, not equivocation.
    """
    if not isinstance(roster, transport.Roster):
        raise BulletinBoardError(
            "evidence roster must be a pinned transport.Roster")
    _check_context(context)
    if not isinstance(evidence, dict) \
            or set(evidence) != _EVIDENCE_FIELDS:
        raise BulletinBoardError(
            "equivocation evidence field set mismatch")
    if evidence["v"] != 1 or isinstance(evidence["v"], bool):
        raise BulletinBoardError(
            "unsupported equivocation evidence version")
    if evidence["roster"] != roster.roster_id:
        raise BulletinBoardError(
            "equivocation evidence is for another roster")
    if evidence["context"] != context:
        raise BulletinBoardError(
            "equivocation evidence is for another board context")
    _check_slot(evidence["slot"])
    first = _validate_entry(roster, context, evidence["first"])
    second = _validate_entry(roster, context, evidence["second"])
    if first["slot"] != evidence["slot"] \
            or second["slot"] != evidence["slot"]:
        raise BulletinBoardError(
            "equivocation evidence entries do not name its slot")
    if first["author"] != second["author"]:
        raise BulletinBoardError(
            "same-slot conflict between different authors is "
            "slot squatting, not equivocation")
    if first["payload"] == second["payload"]:
        raise BulletinBoardError(
            "both entries carry the same payload; that is a "
            "re-post, not equivocation")
    return True
