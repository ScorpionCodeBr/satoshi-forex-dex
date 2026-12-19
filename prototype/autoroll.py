# SFD Phase 2 emulated auto-roll keeper: the roll lifecycle
# automated over engine.py (whitepaper sections 3.2/9, the
# roadmap's Phase 2 "auto-roll").
#
# Why this module exists. engine.Engine can roll-check a vault
# and roll it manually -- a caller who already knows a roll is
# due names a successor and presents a settlement round -- but
# nothing watched a vault, noticed the +-30% trigger or the
# 7-day maturity, or carried the watch across the successor.
# The on-chain WP6 roll is still Phase 1 (it waits for the
# 2026-12-22 maturity), so the attackable milestone is the
# keeper policy layer, emulated in one process under the
# only-us-and-code rule. This keeper owns one Engine handed in
# already set up, exactly as router.Router owns its bound pool
# plus engine: open and mint vaults through keeper.engine
# (before or after constructing the keeper), then watch() an
# existing open (minted) vault and present signed rounds to
# step(). The keeper opens, mints and redeems nothing itself.
#
# The state machine, per watched lineage. A watch starts at
# generation 0 on the watched vault, not due. Each step()
# presents ONE signed round:
# - Not flagged due: the round is booked as a roll_check via
#   the engine. If the booking is refused (normal tier during
#   a breaker, replay, stale, bad signature) the refusal is
#   recorded, the flag stays clear, and the round is not
#   burned. If it books and the attested price/maturity says
#   no roll is due, nothing moves. If it books and a roll IS
#   due (+-30% trigger or signed_at at/after maturity), the
#   lineage is flagged due with the price/maturity evidence
#   recorded, and the step returns due_flagged: the check
#   round booked once ledger-wide and cannot also settle, so
#   settling waits for a fresh round. The keeper never tries
#   to settle on the check round.
# - Flagged due: the round is presented to engine.roll into
#   the deterministic successor id f"{root}#r{generation+1}"
#   (root = the originally watched vault id, so generation 1
#   of "vault-1" is "vault-1#r1", generation 2 "vault-1#r2").
#   On a booked roll the successor automatically becomes the
#   watched vault -- same lineage, generation+1, due flag
#   cleared -- and the top-ups/excesses are surfaced exactly
#   as the engine computed them. Supply is unchanged, as in
#   every engine roll.
# - unwatch(vault_id) removes a currently watched lineage
#   from the watch table and journals the removal (root,
#   generation, the due flag being discarded, the vault's
#   terms and its engine status at removal). It works
#   whether the vault is still open or no longer open in
#   the engine (redeemed/settled, or rolled by bypassing
#   the keeper): cleaning up a stranded watch is the point.
#   Engine vault records persist with their status and
#   terms, so unwatch requires the record to exist and
#   records that status; a vault with no engine record, an
#   unwatched vault, or a non-string id refuses and
#   journals/mutates nothing. Unwatching discards the due
#   flag: a due vault that is unwatched will not auto-roll,
#   and whether that is safe is the caller's
#   responsibility -- no cadence or policy is invented
#   here. After unwatch, step()/is_due() refuse the vault
#   as unwatched, and re-watching the same still-open vault
#   starts a fresh lineage at generation 0 with
#   root = vault_id (the successor-collision pre-check
#   still guards the derived successor name, so a name a
#   previous lineage already used refuses at step time
#   before booking rather than corrupting anything).
#
# Pre-checks run BEFORE booking, engine-style, so a round is
# never burned by an attempt that cannot apply, and every
# such outcome is journaled here as evidence:
# - Successor-id collision: if the derived successor id is
#   already an engine vault or already pinned in the booking
#   ledger, the step refuses before booking (roll_refused,
#   flag stays due, round presentable again once the caller
#   resolves the foreign vault -- the keeper invents no
#   alternate name, because a silent rename would hide the
#   collision).
# - CET out of range: a due vault whose presented price is
#   outside the vault's class CET grid cannot ROLL -- a tail
#   outcome (301/302) settles it, but carries no real price to
#   reopen at. The step
#   records blocked_out_of_range, the flag stays due, and the
#   round is not burned; a later in-range round can still
#   roll. (Beyond +-50%/+100% the trigger is met by
#   construction, so this is checked before the lapse check,
#   mirroring engine.roll's own pre-check order.)
# - Due lapsed: if the presented round's price has reverted
#   inside +-30% and the vault has not matured, the roll is
#   no longer due at that round. The keeper clears the due
#   flag, records due_lapsed, and does NOT consume the round:
#   the caller may present the same round again, and it then
#   books as an ordinary roll_check. Once the vault has
#   matured (signed_at at/after maturity) due cannot lapse
#   by price reversion; a matured vault rolls inside the band.
# - A reopening that would round to zero collateral likewise
#   refuses before booking (roll_refused, flag stays due),
#   mirroring the engine's own guard.
# Everything the booking rule itself judges -- tier, breaker,
# replay, single-use, signature, freshness -- is left to the
# booking, so those refusals ARE recorded in the booking
# ledger and surfaced here as check_refused / roll_refused
# with the flag unchanged; the same or a fresh round can
# retry. A malformed round is judged the same way: readable
# price/signed_at fields drive the pre-checks above exactly
# as engine.roll's pre-checks read them, and anything
# unreadable is left to the booking judge, which records the
# refusal (a round that is not strict JSON at all raises from
# the booking layer and records nothing, as in engine.py).
#
# No policy is invented. No roll fee is charged (the engine
# records would-be fees only; charging them is the open
# Phase 2 decision), no keeper reward exists, and no timing
# cadence is imposed: the caller presents rounds when it
# chooses, and the stress/breaker readings remain
# caller-supplied context recorded through the booking.
# Top-ups and excesses are the engine's ledger numbers, not
# proven payments.
#
# Composition hook. The constructor takes an optional
# roll_fn(vault_id, successor_vault_id, rnd, *,
# stress_fired, breaker_active, now) returning a RollOutcome;
# when present, a due step that reaches booking rolls through
# it instead of engine.roll directly, after every pre-check
# above has run, so the pre-check outcomes (collision, CET
# range, lapse, zero collateral) never reach it and burn
# nothing. A roll_fn caller error raises AutoRollError and
# journals nothing, exactly like an engine caller error; a
# booking refusal is returned as a refused RollOutcome and
# recorded as roll_refused with the flag still due. This is
# how composed.py routes the auto-roll through
# insurance.InsuranceKeeper.roll on the same engine, so the
# stability payable accrues to the roll and carries to the
# successor instead of being stranded. The hook is live
# wiring, not state: to_dict does not store it, and
# from_dict(data, roll_fn=...) rebinds it on load -- loading
# without it restores the plain engine.roll path, which is
# the non-composed behavior and would bypass a composed
# insurance keeper, so composed state must load through
# composed.py, never through here alone.
#
# The journal is self-contained evidence like router.py's:
# watch, unwatch and step entries are hash-chained; step
# entries store the presented round and its hash, the
# booking seq and engine journal seq consumed (or None
# when a pre-check refused before booking), the
# engine/booking journal lengths before
# the step, due flags and generation before/after, the
# successor id, the price/maturity evidence and every roll
# amount. from_dict loads the engine strictly (its loader
# re-judges every booking and recomputes every amount),
# replays this journal recomputing the watch state, rebuilds
# the engine state at each step from its journal prefix, and
# requires the consumed booking/engine entries to be exactly
# the next entries after the recorded lengths with action,
# flags, successor and amounts matching the recomputation --
# a forged flag, action, amount or successor fails to load
# even with every hash chain recomputed. An unwatch entry
# likewise recomputes from the lineage state and the engine
# prefix at its recorded lengths (root, generation, the
# discarded due flag, terms and vault status), and a stored
# unwatch of a vault that was not watched fails; journals
# written before unwatch existed (watch/step only) load
# unchanged.
#
# Honest limits. Emulation in one process: balances are
# ledger numbers, no CET is completed, no transaction is
# built or broadcast, and booking remains keeper policy, not
# an L1 lock. The WP6 on-chain roll (manual, with the hedge
# provider top-up verified on chain) is still the Phase 1
# path; this keeper automates the emulated engine only. One
# keeper, no consensus or persistence discipline
# (to_dict/from_dict is the serialization boundary). Liveness
# is the caller's: a keeper that never steps never rolls, and
# no cadence, fee or reward incentivizes stepping. The
# successor id derivation is keeper-local naming, not a
# protocol identifier. Settling or rolling a watched vault
# by bypassing the keeper through keeper.engine strands
# the watch (the next step raises, booking nothing) until
# unwatch() removes it; unwatching a due vault discards
# the due flag, so that vault will not auto-roll unless it
# is re-watched and stepped again -- the caller's
# responsibility, recorded in the journal as due_before.
# Composition with the insurance keeper and the swap router
# exists only through composed.py (the roll_fn hook above
# for this keeper). Signet/test design only: no
# mainnet, no token, no real funds.

import copy
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import booking  # noqa: E402
import engine  # noqa: E402
import lifecycle  # noqa: E402

AUTOROLL_VERSION = 1
AUTOROLL_KIND = "sfd_autoroll"
GENESIS_PREV_HASH = "0" * 64
_ENTRY_DOMAIN = b"sfd-autoroll-v1\n"

ACTION_CHECKED_NOT_DUE = "checked_not_due"
ACTION_DUE_FLAGGED = "due_flagged"
ACTION_ROLLED = "rolled"
ACTION_ROLL_REFUSED = "roll_refused"
ACTION_DUE_LAPSED = "due_lapsed"
ACTION_BLOCKED_OUT_OF_RANGE = "blocked_out_of_range"
ACTION_CHECK_REFUSED = "check_refused"

_WATCH_FIELDS = {"seq", "prev_hash", "kind", "vault_id",
                 "root_id", "generation", "due_after",
                 "currency", "mint_cents", "p0_cents",
                 "maturity", "engine_journal_len",
                 "booking_len", "entry_hash"}
_UNWATCH_FIELDS = {"seq", "prev_hash", "kind", "vault_id",
                   "root_id", "generation", "due_before",
                   "currency", "mint_cents", "p0_cents",
                   "maturity", "vault_status",
                   "engine_journal_len", "booking_len",
                   "entry_hash"}
_STEP_FIELDS = {"seq", "prev_hash", "kind", "action",
                "vault_id", "root_id", "generation_before",
                "generation_after", "due_before", "due_after",
                "watched_vault_id_after", "successor_vault_id",
                "round", "round_hash", "booking_seq",
                "engine_journal_seq", "engine_journal_len_before",
                "booking_len_before", "stress_fired",
                "breaker_active", "now", "price_cents",
                "p0_cents", "maturity", "signed_at",
                "roll_due_at_round", "due_reason", "failures",
                "detail", "user_sats", "hp_sats",
                "new_collateral_sats_per_side", "new_total_sats",
                "user_top_up_sats", "user_excess_sats",
                "hp_top_up_sats", "hp_excess_sats", "entry_hash"}
_FIELDS = {"watch": _WATCH_FIELDS, "unwatch": _UNWATCH_FIELDS,
           "step": _STEP_FIELDS}

_AMOUNT_FIELDS = ("user_sats", "hp_sats",
                  "new_collateral_sats_per_side", "new_total_sats",
                  "user_top_up_sats", "user_excess_sats",
                  "hp_top_up_sats", "hp_excess_sats")


def _blocked_out_of_range_failure(price, cls, p0_cents,
                                  legacy=False):
    """The journaled blocked-roll failure string.

    The legacy spelling ("due but unsettleable, no CET exists")
    was true only before the tail outcomes; new steps journal
    the tail truth. Replay passes legacy=True only when the
    stored entry carries exactly the legacy string for its own
    price/class/P0, so a pre-tail journal still re-derives
    byte for byte and no other stored text is ever accepted.
    """
    head = (f"attested price {price} cents is outside the "
            f"CET range {lifecycle.cet_range_label(cls)} "
            f"of P0 {p0_cents}; ")
    if legacy:
        return head + "due but unsettleable, no CET exists for this round"
    return head + ("due but unrollable -- a tail outcome "
                   "(301/302) settles it, but carries no real "
                   "reopening price")


class AutoRollError(Exception):
    """Caller error or unloadable keeper state (never a
    booking verdict: a well-formed attempt the booking rule
    refuses, and every pre-check outcome, is returned as an
    AutoRollResult, not raised)."""


@dataclass(frozen=True)
class RollOutcome:
    """What a roll_fn (or the default engine.roll path) must
    return for a due step that reached booking: the booking
    verdict and, when applied, the engine journal entry the
    roll consumed. entry is None when not applied."""

    applied: bool
    failures: tuple
    booking_seq: int
    engine_journal_seq: int | None  # None when not applied
    entry: dict | None              # engine entry when applied


@dataclass(frozen=True)
class AutoRollResult:
    """Outcome of one step() presenting one round."""

    action: str
    vault_id: str                # vault the round was stepped on
    watched_vault_id: str        # watched vault after the step
    successor_vault_id: str | None
    generation: int              # lineage generation after
    due: bool                    # due flag after
    booking_seq: int | None      # None when nothing was booked
    journal_seq: int             # keeper journal seq
    failures: tuple
    price_cents: int | None
    p0_cents: int
    maturity: int
    signed_at: int | None
    roll_due_at_round: bool | None
    user_top_up_sats: int | None
    user_excess_sats: int | None
    hp_top_up_sats: int | None
    hp_excess_sats: int | None
    entry: dict                  # keeper journal entry


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_ENTRY_DOMAIN + _canonical(body)).hexdigest()


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _strict_equal(left, right):
    """Type-sensitive equality: 1, 1.0 and True are three
    different stored values, so a rechained journal entry
    that only flips a field to an equal-valued type is a
    forgery, not the writer's shape."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return set(left) == set(right) and all(
            _strict_equal(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(
            _strict_equal(a, b) for a, b in zip(left, right, strict=True))
    return left == right


def _readable_price(currency, rnd):
    if not isinstance(rnd, dict):
        return None
    price = rnd.get("btc_usd_twap_cents" if currency == "USD"
                    else "btc_eur_derived_cents")
    return price if _is_int(price) else None


def _readable_signed_at(rnd):
    if not isinstance(rnd, dict):
        return None
    signed_at = rnd.get("signed_at")
    return signed_at if _is_int(signed_at) else None


def _due_reason(p0_cents, price_cents, signed_at, maturity):
    """Why a roll is due at this round, or None when it is not
    (or cannot be read). Trigger and maturity are independent
    legs of lifecycle.roll_due, kept apart as evidence."""
    if price_cents is None or signed_at is None:
        return None
    trigger = (
        price_cents * 10_000
        >= p0_cents * (10_000 + lifecycle.ROLL_TRIGGER_BPS)
        or price_cents * 10_000
        <= p0_cents * (10_000 - lifecycle.ROLL_TRIGGER_BPS))
    matured = signed_at >= maturity
    if trigger and matured:
        return "trigger_and_maturity"
    if trigger:
        return "trigger"
    if matured:
        return "maturity"
    return None


def _successor_id(root_id, generation):
    return f"{root_id}#r{generation + 1}"


def _validate_roll_outcome(result):
    """A roll_fn must return a well-formed RollOutcome; a
    malformed one is a caller error (AutoRollError, nothing
    journaled here), never a leaked AttributeError/TypeError
    from reading fields off garbage."""
    if not isinstance(result, RollOutcome) \
            or not isinstance(result.applied, bool) \
            or not isinstance(result.failures, tuple) \
            or not all(isinstance(f, str)
                       for f in result.failures) \
            or not _is_int(result.booking_seq) \
            or result.booking_seq < 0:
        raise AutoRollError(
            "roll_fn did not return a well-formed RollOutcome")
    if result.applied:
        if not _is_int(result.engine_journal_seq) \
                or result.engine_journal_seq < 0 \
                or not isinstance(result.entry, dict) \
                or not all(_is_int(result.entry.get(field))
                           and result.entry[field] >= 0
                           for field in _AMOUNT_FIELDS):
            raise AutoRollError(
                "roll_fn applied outcome lacks the engine "
                "journal seq or roll amounts")
    elif result.engine_journal_seq is not None \
            or result.entry is not None:
        raise AutoRollError(
            "roll_fn refused outcome carries an engine entry")


class AutoRollKeeper:
    """Auto-roll keeper over one engine (see header). Takes
    ownership of the engine: set it up first (open/mint the
    vaults through keeper.engine), then watch and step
    through here so the journal evidences every outcome.
    roll_fn, when given, replaces the direct engine.roll call
    for a due step that reaches booking (header)."""

    def __init__(self, eng, roll_fn=None):
        if not isinstance(eng, engine.Engine):
            raise AutoRollError("eng is not an Engine")
        if roll_fn is not None and not callable(roll_fn):
            raise AutoRollError("roll_fn is not callable")
        self._engine = eng
        self._roll_fn = roll_fn
        self._journal = []
        # current watched vault_id -> lineage state dict with
        # root_id, generation, due.
        self._watched = {}

    @property
    def engine(self):
        return self._engine

    @property
    def journal(self):
        return copy.deepcopy(self._journal)

    def watched(self):
        """Copy of the watch table: current vault id -> lineage
        state (root_id, generation, due)."""
        return copy.deepcopy(self._watched)

    def is_due(self, vault_id):
        state = self._watched.get(vault_id) \
            if isinstance(vault_id, str) else None
        if state is None:
            raise AutoRollError(
                f"vault {vault_id!r} is not watched by this keeper")
        return state["due"]

    # -- watching ------------------------------------------------------

    def watch(self, vault_id):
        """Register an existing open (minted) engine vault for
        auto-roll at generation 0, not due. Unknown, non-open
        or already-watched vaults refuse and journal nothing.
        Returns the journal entry."""
        state = self._engine.vault(vault_id) \
            if isinstance(vault_id, str) else None
        if state is None:
            raise AutoRollError(
                f"vault {vault_id!r} is not open in the engine; "
                "open and mint it through keeper.engine first")
        if state["status"] != "open":
            raise AutoRollError(
                f"vault {vault_id!r} is {state['status']}, not "
                "open; only a minted vault can be watched")
        if vault_id in self._watched:
            raise AutoRollError(
                f"vault {vault_id!r} is already watched")
        entry = self._append({
            "kind": "watch", "vault_id": vault_id,
            "root_id": vault_id, "generation": 0,
            "due_after": False, "currency": state["currency"],
            "mint_cents": state["mint_cents"],
            "p0_cents": state["p0_cents"],
            "maturity": state["maturity"],
            "engine_journal_len": len(self._engine.journal),
            "booking_len": len(self._engine.booking_ledger)})
        self._watched[vault_id] = {"root_id": vault_id,
                                   "generation": 0, "due": False}
        return copy.deepcopy(entry)

    def unwatch(self, vault_id):
        """Remove a currently watched lineage from the watch
        table, journaling the removal. Works whether the
        vault is still open or no longer open in the engine
        (settled/rolled by bypassing the keeper), so a
        stranded watch can be cleaned up; the engine vault
        record must exist (records persist with status and
        terms) and its status is recorded. The due flag is
        discarded and recorded as due_before: an unwatched
        due vault will not auto-roll (header). Unknown,
        unwatched or non-string vaults refuse and journal
        and mutate nothing. Returns the journal entry."""
        lineage = self._watched.get(vault_id) \
            if isinstance(vault_id, str) else None
        if lineage is None:
            raise AutoRollError(
                f"vault {vault_id!r} is not watched by this "
                "keeper; only a currently watched vault can "
                "be unwatched")
        state = self._engine.vault(vault_id)
        if state is None:
            raise AutoRollError(
                f"watched vault {vault_id!r} has no engine "
                "record; refusing to unwatch without the "
                "vault's status and terms to record")
        entry = self._append({
            "kind": "unwatch", "vault_id": vault_id,
            "root_id": lineage["root_id"],
            "generation": lineage["generation"],
            "due_before": lineage["due"],
            "currency": state["currency"],
            "mint_cents": state["mint_cents"],
            "p0_cents": state["p0_cents"],
            "maturity": state["maturity"],
            "vault_status": state["status"],
            "engine_journal_len": len(self._engine.journal),
            "booking_len": len(self._engine.booking_ledger)})
        del self._watched[vault_id]
        return copy.deepcopy(entry)

    # -- stepping --------------------------------------------------------

    def step(self, vault_id, rnd, *, stress_fired, breaker_active,
             now):
        """Present one signed round for a watched vault and
        advance its roll lifecycle (header state machine).
        Returns an AutoRollResult for every booking verdict and
        pre-check outcome; raises AutoRollError only for caller
        errors (unwatched vault, watched vault no longer open
        in the engine, or a round the booking layer cannot
        record at all), booking and journaling nothing then."""
        # Caller context is validated before every path, so a
        # pre-check outcome (lapse, blocked, collision) can
        # never journal a non-boolean reading or a non-integer
        # now verbatim: malformed context refuses atomically
        # exactly as the booking layer would refuse it.
        if not isinstance(stress_fired, bool) \
                or not isinstance(breaker_active, bool):
            raise AutoRollError(
                "stress_fired/breaker_active must be booleans "
                "from the keeper's own reading")
        if not _is_int(now) or now < 0:
            raise AutoRollError("now is not a non-negative integer")
        lineage = self._watched.get(vault_id) \
            if isinstance(vault_id, str) else None
        if lineage is None:
            raise AutoRollError(
                f"vault {vault_id!r} is not watched by this "
                "keeper; watch() it first (after a roll, step "
                "the successor id the result named)")
        state = self._engine.vault(vault_id)
        if state is None or state["status"] != "open":
            status = state["status"] if state else "missing"
            raise AutoRollError(
                f"watched vault {vault_id!r} is {status} in the "
                "engine, not open; it was settled or rolled by "
                "bypassing the keeper, which strands the watch "
                "until unwatch() removes it -- booking and "
                "journaling nothing")
        # The round must be recordable evidence before any
        # journal entry can store it; a non-JSON round raises
        # here exactly as the booking layer would raise, and
        # nothing is booked or journaled.
        try:
            stored_round = json.loads(_canonical(rnd)) \
                if isinstance(rnd, dict) else None
            round_hash = booking.round_hash(stored_round) \
                if stored_round is not None else None
        except (TypeError, ValueError) as exc:
            raise AutoRollError(
                f"round does not canonicalize as strict JSON: "
                f"{exc}") from exc
        if stored_round is None:
            raise AutoRollError(
                f"round is not an object ({type(rnd).__name__})")
        context = {
            "vault_id": vault_id, "root_id": lineage["root_id"],
            "generation_before": lineage["generation"],
            "due_before": lineage["due"],
            "round": stored_round, "round_hash": round_hash,
            "engine_journal_len_before": len(self._engine.journal),
            "booking_len_before": len(self._engine.booking_ledger),
            "stress_fired": stress_fired,
            "breaker_active": breaker_active, "now": now,
            "price_cents": _readable_price(state["currency"], rnd),
            "p0_cents": state["p0_cents"],
            "maturity": state["maturity"],
            "signed_at": _readable_signed_at(rnd)}
        context["due_reason"] = _due_reason(
            context["p0_cents"], context["price_cents"],
            context["signed_at"], context["maturity"])
        context["roll_due_at_round"] = (
            None if context["price_cents"] is None
            or context["signed_at"] is None
            else context["due_reason"] is not None)
        if not lineage["due"]:
            body = self._step_check(state, rnd, context)
        else:
            body = self._step_due(state, rnd, context)
        entry = self._append({"kind": "step", **body})
        # Apply the lineage transition the entry records.
        del self._watched[vault_id]
        self._watched[entry["watched_vault_id_after"]] = {
            "root_id": entry["root_id"],
            "generation": entry["generation_after"],
            "due": entry["due_after"]}
        return AutoRollResult(
            action=entry["action"], vault_id=vault_id,
            watched_vault_id=entry["watched_vault_id_after"],
            successor_vault_id=entry["successor_vault_id"],
            generation=entry["generation_after"],
            due=entry["due_after"],
            booking_seq=entry["booking_seq"],
            journal_seq=entry["seq"],
            failures=tuple(entry["failures"]),
            price_cents=entry["price_cents"],
            p0_cents=entry["p0_cents"],
            maturity=entry["maturity"],
            signed_at=entry["signed_at"],
            roll_due_at_round=entry["roll_due_at_round"],
            user_top_up_sats=entry["user_top_up_sats"],
            user_excess_sats=entry["user_excess_sats"],
            hp_top_up_sats=entry["hp_top_up_sats"],
            hp_excess_sats=entry["hp_excess_sats"],
            entry=copy.deepcopy(entry))

    def _base_body(self, context, *, action, due_after,
                   watched_after, generation_after, successor_id,
                   booking_seq, engine_journal_seq, failures,
                   detail, amounts=None):
        body = {
            **context, "action": action, "due_after": due_after,
            "watched_vault_id_after": watched_after,
            "generation_after": generation_after,
            "successor_vault_id": successor_id,
            "booking_seq": booking_seq,
            "engine_journal_seq": engine_journal_seq,
            "failures": list(failures), "detail": detail}
        for field in _AMOUNT_FIELDS:
            body[field] = amounts[field] if amounts else None
        return body

    def _step_check(self, state, rnd, context):
        """Not flagged due: book a roll_check; flag due iff the
        booked round says a roll is due. The check round cannot
        also settle (header)."""
        vault_id = context["vault_id"]
        try:
            result = self._engine.roll_check(
                vault_id, rnd,
                stress_fired=context["stress_fired"],
                breaker_active=context["breaker_active"],
                now=context["now"])
        except engine.EngineError as exc:
            raise AutoRollError(str(exc)) from exc
        if not result.applied:
            return self._base_body(
                context, action=ACTION_CHECK_REFUSED,
                due_after=False, watched_after=vault_id,
                generation_after=context["generation_before"],
                successor_id=None, booking_seq=result.booking_seq,
                engine_journal_seq=None, failures=result.failures,
                detail="roll_check booking refused; not flagged "
                       "due and the round is not burned")
        due = result.entry["roll_due"]
        return self._base_body(
            context,
            action=ACTION_DUE_FLAGGED if due
            else ACTION_CHECKED_NOT_DUE,
            due_after=due, watched_after=vault_id,
            generation_after=context["generation_before"],
            successor_id=None, booking_seq=result.booking_seq,
            engine_journal_seq=result.journal_seq, failures=(),
            detail="roll due at the booked check round; flagged "
                   "due, awaiting a fresh settlement round (the "
                   "check round booked once and cannot also "
                   "settle)" if due else
                   "roll not due at the booked check round; "
                   "nothing moved")

    def _successor_collision(self, successor_id):
        """Why the derived successor id is taken, or None. Both
        an existing engine vault and a booking-ledger pin count
        (header): the keeper invents no alternate name."""
        if self._engine.vault(successor_id) is not None:
            return (f"successor vault {successor_id!r} already "
                    "exists in the engine (foreign vault); "
                    "refusing before booking so the round is "
                    "not burned")
        for entry in self._engine.booking_ledger.entries:
            if entry["kind"] == "pin" \
                    and entry["vault_id"] == successor_id:
                return (f"successor vault {successor_id!r} is "
                        "already pinned in the booking ledger; "
                        "refusing before booking so the round "
                        "is not burned")
        return None

    def _step_due(self, state, rnd, context):
        """Flagged due: pre-checks first (collision, CET range,
        zero collateral, lapse -- engine.roll's order), then
        engine.roll into the deterministic successor."""
        vault_id = context["vault_id"]
        generation = context["generation_before"]
        successor_id = _successor_id(context["root_id"], generation)
        price = context["price_cents"]
        signed_at = context["signed_at"]

        def refuse(action, failures, detail, due_after=True):
            return self._base_body(
                context, action=action, due_after=due_after,
                watched_after=vault_id,
                generation_after=generation,
                successor_id=successor_id, booking_seq=None,
                engine_journal_seq=None, failures=failures,
                detail=detail)

        collision = self._successor_collision(successor_id)
        if collision is not None:
            return refuse(ACTION_ROLL_REFUSED, (collision,),
                          "successor id collision; still flagged "
                          "due, round not burned")
        cls = state.get("leverage_class", "2x")
        if price is not None and lifecycle.cet_for_price(
                state["p0_cents"], state["mint_cents"],
                state["total_sats"], price, cls,
                state.get("grid_version", 1)) is None:
            return refuse(
                ACTION_BLOCKED_OUT_OF_RANGE,
                (_blocked_out_of_range_failure(
                    price, cls, state["p0_cents"]),),
                "due but blocked out of CET range; still "
                "flagged due, round not burned")
        if price is not None and signed_at is not None:
            if price > 0 and lifecycle.collateral_sats(
                    price, state["mint_cents"]) == 0:
                return refuse(
                    ACTION_ROLL_REFUSED,
                    ("new collateral rounds to 0 sats; refusing "
                     "before booking so the round is not burned",),
                    "reopening collateral rounds to zero; still "
                    "flagged due, round not burned")
            if not lifecycle.roll_due(state["p0_cents"], price,
                                      signed_at,
                                      state["maturity"]):
                return refuse(
                    ACTION_DUE_LAPSED, (),
                    "price reverted inside +-30% before "
                    "maturity; due flag cleared and the round "
                    "not consumed (present it again as a check)",
                    due_after=False)
        try:
            if self._roll_fn is not None:
                result = self._roll_fn(
                    vault_id, successor_id, rnd,
                    stress_fired=context["stress_fired"],
                    breaker_active=context["breaker_active"],
                    now=context["now"])
            else:
                booked = self._engine.roll(
                    vault_id, successor_id, rnd,
                    stress_fired=context["stress_fired"],
                    breaker_active=context["breaker_active"],
                    now=context["now"])
                result = RollOutcome(
                    booked.applied, booked.failures,
                    booked.booking_seq, booked.journal_seq,
                    booked.entry)
            if self._roll_fn is not None:
                _validate_roll_outcome(result)
        except engine.EngineError as exc:
            # Every engine pre-check is mirrored above, so this
            # is a caller/context error the booking layer
            # raises on (non-boolean readings, non-integer now);
            # nothing was booked or journaled. A roll_fn caller
            # error raises AutoRollError itself, likewise
            # booking and journaling nothing here.
            raise AutoRollError(str(exc)) from exc
        if not result.applied:
            return self._base_body(
                context, action=ACTION_ROLL_REFUSED, due_after=True,
                watched_after=vault_id, generation_after=generation,
                successor_id=successor_id,
                booking_seq=result.booking_seq,
                engine_journal_seq=None, failures=result.failures,
                detail="roll booking refused; still flagged due, "
                       "nothing else changed, round not burned")
        amounts = {field: result.entry[field]
                   for field in _AMOUNT_FIELDS}
        return self._base_body(
            context, action=ACTION_ROLLED, due_after=False,
            watched_after=successor_id,
            generation_after=generation + 1,
            successor_id=successor_id,
            booking_seq=result.booking_seq,
            engine_journal_seq=result.engine_journal_seq,
            failures=(),
            detail="rolled; successor is now the watched vault "
                   "at the next generation, due flag cleared",
            amounts=amounts)

    def _append(self, body):
        entry = {"seq": len(self._journal),
                 "prev_hash": self._journal[-1]["entry_hash"]
                 if self._journal else GENESIS_PREV_HASH,
                 **body}
        entry["entry_hash"] = _entry_hash(entry)
        self._journal.append(entry)
        return entry

    # -- serialization -------------------------------------------------

    def to_dict(self):
        return {"version": AUTOROLL_VERSION, "kind": AUTOROLL_KIND,
                "engine": self._engine.to_dict(),
                "journal": copy.deepcopy(self._journal)}

    @classmethod
    def from_dict(cls, data, roll_fn=None):
        """Strict load (header): engine re-judged by its own
        loader, keeper journal replayed with watch state
        (watch/unwatch lineage, root, generation, discarded
        due flag, vault terms/status), due flags, action,
        successor and amounts recomputed from
        the engine prefix and consumed booking/engine entries
        at each step. Anything a live keeper could not have
        produced raises AutoRollError. roll_fn rebinds the
        live composition hook, which is not stored state."""
        if not isinstance(data, dict) or set(data) != {
                "version", "kind", "engine", "journal"}:
            raise AutoRollError(
                "keeper state is not the exact writer shape")
        if not _is_int(data["version"]) \
                or data["version"] != AUTOROLL_VERSION \
                or data["kind"] != AUTOROLL_KIND:
            raise AutoRollError("keeper version/kind mismatch")
        if not isinstance(data["journal"], list):
            raise AutoRollError("keeper journal is not a list")
        try:
            eng = engine.Engine.from_dict(data["engine"])
        except engine.EngineError as exc:
            raise AutoRollError(
                f"engine state does not load: {exc}") from exc
        keeper = cls(eng, roll_fn=roll_fn)
        # Consumed seqs must strictly advance: no booking or
        # engine entry is consumed twice, and recorded lengths
        # never go backwards (external engine activity between
        # steps only ever appends).
        floor = {"engine_journal_len": 0, "booking_len": 0}
        for raw in data["journal"]:
            keeper._load_entry(raw, data, floor)
        return keeper

    def _load_entry(self, raw, data, floor):
        if not isinstance(raw, dict):
            raise AutoRollError("journal entry is not an object")
        fields = _FIELDS.get(raw.get("kind"))
        if fields is None or set(raw) != fields:
            raise AutoRollError(
                "journal entry kind/fields are not the writer's "
                f"({raw.get('kind')!r})")
        try:
            entry = json.loads(_canonical(raw))
        except (TypeError, ValueError) as exc:
            raise AutoRollError(
                f"journal entry does not canonicalize: {exc}") \
                from exc
        if not _is_int(entry["seq"]) \
                or entry["seq"] != len(self._journal):
            raise AutoRollError("journal seq breaks the chain order")
        expected_prev = self._journal[-1]["entry_hash"] \
            if self._journal else GENESIS_PREV_HASH
        if entry["prev_hash"] != expected_prev:
            raise AutoRollError("journal prev_hash breaks the chain")
        if entry["entry_hash"] != _entry_hash(entry):
            raise AutoRollError(
                "journal entry_hash does not recompute")
        if entry["kind"] == "watch":
            expected = self._replay_watch(entry, data, floor)
        elif entry["kind"] == "unwatch":
            expected = self._replay_unwatch(entry, data, floor)
        else:
            expected = self._replay_step(entry, data, floor)
        if not _strict_equal(
                {k: v for k, v in entry.items()
                 if k not in ("seq", "prev_hash", "entry_hash")},
                expected):
            raise AutoRollError(
                "journal entry does not recompute from the "
                "engine prefix, consumed entries and watch "
                "state: the flag, action, amount or successor "
                "was forged or tampered with")
        self._journal.append(entry)

    def _check_lengths(self, engine_len, booking_len, data, floor):
        if not _is_int(engine_len) or not _is_int(booking_len) \
                or not floor["engine_journal_len"] <= engine_len \
                <= len(data["engine"]["journal"]) \
                or not floor["booking_len"] <= booking_len \
                <= len(data["engine"]["booking"]["entries"]):
            raise AutoRollError(
                "stored engine/booking lengths are outside the "
                "engine state or go backwards")
        floor["engine_journal_len"] = engine_len
        floor["booking_len"] = booking_len

    def _replay_watch(self, entry, data, floor):
        self._check_lengths(entry["engine_journal_len"],
                            entry["booking_len"], data, floor)
        vault_id = entry["vault_id"]
        if not isinstance(vault_id, str) \
                or vault_id in self._watched:
            raise AutoRollError(
                "stored watch names an already-watched vault")
        prefix = self._engine_prefix(data["engine"],
                                     entry["engine_journal_len"])
        state = prefix.vault(vault_id)
        if state is None or state["status"] != "open":
            raise AutoRollError(
                "stored watch names a vault that was not open "
                "at watch time")
        self._watched[vault_id] = {"root_id": vault_id,
                                   "generation": 0, "due": False}
        return {"kind": "watch", "vault_id": vault_id,
                "root_id": vault_id, "generation": 0,
                "due_after": False, "currency": state["currency"],
                "mint_cents": state["mint_cents"],
                "p0_cents": state["p0_cents"],
                "maturity": state["maturity"],
                "engine_journal_len": entry["engine_journal_len"],
                "booking_len": entry["booking_len"]}

    def _replay_unwatch(self, entry, data, floor):
        self._check_lengths(entry["engine_journal_len"],
                            entry["booking_len"], data, floor)
        vault_id = entry["vault_id"]
        lineage = self._watched.get(vault_id) \
            if isinstance(vault_id, str) else None
        if lineage is None:
            raise AutoRollError(
                "stored unwatch names a vault that was not "
                "watched")
        prefix = self._engine_prefix(data["engine"],
                                     entry["engine_journal_len"])
        state = prefix.vault(vault_id)
        if state is None:
            raise AutoRollError(
                "stored unwatch names a vault with no engine "
                "record at unwatch time")
        del self._watched[vault_id]
        return {"kind": "unwatch", "vault_id": vault_id,
                "root_id": lineage["root_id"],
                "generation": lineage["generation"],
                "due_before": lineage["due"],
                "currency": state["currency"],
                "mint_cents": state["mint_cents"],
                "p0_cents": state["p0_cents"],
                "maturity": state["maturity"],
                "vault_status": state["status"],
                "engine_journal_len": entry["engine_journal_len"],
                "booking_len": entry["booking_len"]}

    def _replay_step(self, entry, data, floor):
        engine_len = entry["engine_journal_len_before"]
        booking_len = entry["booking_len_before"]
        self._check_lengths(engine_len, booking_len, data, floor)
        vault_id = entry["vault_id"]
        lineage = self._watched.get(vault_id) \
            if isinstance(vault_id, str) else None
        if lineage is None:
            raise AutoRollError(
                "stored step names a vault that was not watched")
        prefix = self._engine_prefix(data["engine"], engine_len)
        state = prefix.vault(vault_id)
        if state is None or state["status"] != "open":
            raise AutoRollError(
                "stored step names a vault that was not open "
                "at step time")
        # Stored caller context must be the writer's shape
        # even on pre-check entries, which consume no booking
        # entry to compare it against: a rechained float now
        # or 0-for-false reading is a forgery.
        if not isinstance(entry["stress_fired"], bool) \
                or not isinstance(entry["breaker_active"], bool) \
                or not _is_int(entry["now"]) or entry["now"] < 0:
            raise AutoRollError(
                "stored step context is not the writer's shape")
        rnd = entry["round"]
        if not isinstance(rnd, dict):
            raise AutoRollError("stored step round is not an object")
        try:
            round_hash = booking.round_hash(rnd)
        except (booking.BookingError, TypeError, ValueError) \
                as exc:
            raise AutoRollError(
                f"stored step round does not hash: {exc}") from exc
        context = {
            "vault_id": vault_id, "root_id": lineage["root_id"],
            "generation_before": lineage["generation"],
            "due_before": lineage["due"], "round": rnd,
            "round_hash": round_hash,
            "engine_journal_len_before": engine_len,
            "booking_len_before": booking_len,
            "stress_fired": entry["stress_fired"],
            "breaker_active": entry["breaker_active"],
            "now": entry["now"],
            "price_cents": _readable_price(state["currency"], rnd),
            "p0_cents": state["p0_cents"],
            "maturity": state["maturity"],
            "signed_at": _readable_signed_at(rnd)}
        context["due_reason"] = _due_reason(
            context["p0_cents"], context["price_cents"],
            context["signed_at"], context["maturity"])
        context["roll_due_at_round"] = (
            None if context["price_cents"] is None
            or context["signed_at"] is None
            else context["due_reason"] is not None)
        # A probe keeper over the prefix engine replays the
        # step logic against the state at step time; the real
        # engine and watch table stay untouched until the
        # expected body is built. Booking verdicts are not
        # re-booked on the probe (its ledger is truncated);
        # they are read from the consumed booking entry, which
        # the engine loader already re-judged.
        probe = AutoRollKeeper.__new__(AutoRollKeeper)
        probe._engine = prefix
        probe._journal = []
        probe._watched = {vault_id: dict(lineage)}
        if not lineage["due"]:
            expected = probe._expected_check(
                entry, data, state, context)
        else:
            expected = probe._expected_due(
                entry, data, state, context)
        # Advance floors past consumed entries so no later
        # entry can consume them again.
        if expected["booking_seq"] is not None:
            floor["booking_len"] = expected["booking_seq"] + 1
        if expected["engine_journal_seq"] is not None:
            floor["engine_journal_len"] = \
                expected["engine_journal_seq"] + 1
        del self._watched[vault_id]
        self._watched[expected["watched_vault_id_after"]] = {
            "root_id": expected["root_id"],
            "generation": expected["generation_after"],
            "due": expected["due_after"]}
        return {"kind": "step", **expected}

    def _consumed_booking(self, entry, data, purpose):
        """The booking entry a booked/refused step must have
        consumed: exactly the next booking entry after the
        recorded length, matching vault, purpose, round and
        caller context. Returns it, or raises."""
        seq = entry["booking_len_before"]
        entries = data["engine"]["booking"]["entries"]
        if seq >= len(entries):
            raise AutoRollError(
                "stored step consumes a booking outside the "
                "ledger")
        booked = entries[seq]
        if booked["kind"] != "booking" \
                or booked["vault_id"] != entry["vault_id"] \
                or booked["purpose"] != purpose \
                or not _strict_equal(booked["round"],
                                     entry["round"]) \
                or booked["round_hash"] != entry["round_hash"] \
                or not _strict_equal(booked["stress_fired"],
                                     entry["stress_fired"]) \
                or not _strict_equal(booked["breaker_active"],
                                     entry["breaker_active"]) \
                or not _strict_equal(booked["booked_at"],
                                     entry["now"]):
            raise AutoRollError(
                "stored step does not consume exactly the next "
                "booking entry after its recorded length")
        return booked

    def _consumed_engine_entry(self, entry, data, kind):
        seq = entry["engine_journal_len_before"]
        journal = data["engine"]["journal"]
        if seq >= len(journal):
            raise AutoRollError(
                "stored step consumes an engine entry outside "
                "the journal")
        consumed = journal[seq]
        if consumed["kind"] != kind \
                or consumed["vault_id"] != entry["vault_id"] \
                or consumed["booking_seq"] \
                != entry["booking_len_before"] \
                or consumed["round_hash"] != entry["round_hash"]:
            raise AutoRollError(
                "stored step does not consume exactly the next "
                "engine journal entry after its recorded length")
        return consumed

    def _expected_check(self, entry, data, state, context):
        vault_id = context["vault_id"]
        booked = self._consumed_booking(entry, data, "roll_check")
        if booked["outcome"] == "rejected":
            return self._base_body(
                context, action=ACTION_CHECK_REFUSED,
                due_after=False, watched_after=vault_id,
                generation_after=context["generation_before"],
                successor_id=None,
                booking_seq=entry["booking_len_before"],
                engine_journal_seq=None,
                failures=tuple(booked["failures"]),
                detail="roll_check booking refused; not flagged "
                       "due and the round is not burned")
        consumed = self._consumed_engine_entry(
            entry, data, "roll_check")
        due = consumed["roll_due"]
        if not _strict_equal(consumed["price_cents"],
                             context["price_cents"]):
            raise AutoRollError(
                "stored check price does not match the consumed "
                "engine entry")
        return self._base_body(
            context,
            action=ACTION_DUE_FLAGGED if due
            else ACTION_CHECKED_NOT_DUE,
            due_after=due, watched_after=vault_id,
            generation_after=context["generation_before"],
            successor_id=None,
            booking_seq=entry["booking_len_before"],
            engine_journal_seq=entry["engine_journal_len_before"],
            failures=(),
            detail="roll due at the booked check round; flagged "
                   "due, awaiting a fresh settlement round (the "
                   "check round booked once and cannot also "
                   "settle)" if due else
                   "roll not due at the booked check round; "
                   "nothing moved")

    def _expected_due(self, entry, data, state, context):
        vault_id = context["vault_id"]
        generation = context["generation_before"]
        successor_id = _successor_id(context["root_id"], generation)
        price = context["price_cents"]
        signed_at = context["signed_at"]

        def refuse(action, failures, detail, due_after=True):
            return self._base_body(
                context, action=action, due_after=due_after,
                watched_after=vault_id,
                generation_after=generation,
                successor_id=successor_id, booking_seq=None,
                engine_journal_seq=None, failures=failures,
                detail=detail)

        # Collision judged against the prefix engine and the
        # booking pins that existed at step time.
        collision = None
        if self._engine.vault(successor_id) is not None:
            collision = (f"successor vault {successor_id!r} "
                         "already exists in the engine (foreign "
                         "vault); refusing before booking so the "
                         "round is not burned")
        else:
            pins = data["engine"]["booking"]["entries"][
                :entry["booking_len_before"]]
            if any(e["kind"] == "pin"
                   and e["vault_id"] == successor_id
                   for e in pins):
                collision = (f"successor vault {successor_id!r} "
                             "is already pinned in the booking "
                             "ledger; refusing before booking so "
                             "the round is not burned")
        if collision is not None:
            return refuse(ACTION_ROLL_REFUSED, (collision,),
                          "successor id collision; still flagged "
                          "due, round not burned")
        cls = state.get("leverage_class", "2x")
        if price is not None and lifecycle.cet_for_price(
                state["p0_cents"], state["mint_cents"],
                state["total_sats"], price, cls,
                state.get("grid_version", 1)) is None:
            return refuse(
                ACTION_BLOCKED_OUT_OF_RANGE,
                (_blocked_out_of_range_failure(
                    price, cls, state["p0_cents"],
                    legacy=entry.get("failures") == [
                        _blocked_out_of_range_failure(
                            price, cls, state["p0_cents"],
                            legacy=True)]),),
                "due but blocked out of CET range; still "
                "flagged due, round not burned")
        if price is not None and signed_at is not None:
            if price > 0 and lifecycle.collateral_sats(
                    price, state["mint_cents"]) == 0:
                return refuse(
                    ACTION_ROLL_REFUSED,
                    ("new collateral rounds to 0 sats; refusing "
                     "before booking so the round is not burned",),
                    "reopening collateral rounds to zero; still "
                    "flagged due, round not burned")
            if not lifecycle.roll_due(state["p0_cents"], price,
                                      signed_at,
                                      state["maturity"]):
                return refuse(
                    ACTION_DUE_LAPSED, (),
                    "price reverted inside +-30% before "
                    "maturity; due flag cleared and the round "
                    "not consumed (present it again as a check)",
                    due_after=False)
        booked = self._consumed_booking(entry, data, "settlement")
        if booked["outcome"] == "rejected":
            return self._base_body(
                context, action=ACTION_ROLL_REFUSED, due_after=True,
                watched_after=vault_id, generation_after=generation,
                successor_id=successor_id,
                booking_seq=entry["booking_len_before"],
                engine_journal_seq=None,
                failures=tuple(booked["failures"]),
                detail="roll booking refused; still flagged due, "
                       "nothing else changed, round not burned")
        consumed = self._consumed_engine_entry(entry, data, "roll")
        if consumed["successor_vault_id"] != successor_id \
                or not _strict_equal(consumed["p1_cents"], price):
            raise AutoRollError(
                "stored roll successor/price does not match the "
                "consumed engine entry")
        amounts = {field: consumed[field]
                   for field in _AMOUNT_FIELDS}
        return self._base_body(
            context, action=ACTION_ROLLED, due_after=False,
            watched_after=successor_id,
            generation_after=generation + 1,
            successor_id=successor_id,
            booking_seq=entry["booking_len_before"],
            engine_journal_seq=entry["engine_journal_len_before"],
            failures=(),
            detail="rolled; successor is now the watched vault "
                   "at the next generation, due flag cleared",
            amounts=amounts)

    @staticmethod
    def _engine_prefix(engine_data, journal_len):
        """Engine as it stood after journal_len entries (the
        router.py prefix construction): the booking ledger is
        truncated to the last pin/booking the prefix
        references; every booked entry in that range was
        consumed by a prefix entry, so the prefix loads
        strictly."""
        journal = engine_data["journal"]
        if not _is_int(journal_len) \
                or not 0 <= journal_len <= len(journal):
            raise AutoRollError(
                "stored engine_journal_len is outside the "
                "engine journal")
        prefix = journal[:journal_len]
        referenced = []
        for entry in prefix:
            for field in ("booking_pin_seq", "booking_seq",
                          "successor_pin_seq"):
                if field in entry and _is_int(entry[field]):
                    referenced.append(entry[field])
        booking_entries = engine_data["booking"]["entries"]
        keep = max(referenced) + 1 if referenced else 0
        if keep > len(booking_entries):
            raise AutoRollError(
                "stored engine journal references a booking "
                "outside its ledger")
        try:
            return engine.Engine.from_dict({
                "version": engine_data["version"],
                "kind": engine_data["kind"],
                "booking": {
                    "version": engine_data["booking"]["version"],
                    "kind": engine_data["booking"]["kind"],
                    "entries": booking_entries[:keep]},
                "journal": copy.deepcopy(prefix)})
        except engine.EngineError as exc:
            raise AutoRollError(
                f"engine prefix at step time does not load: "
                f"{exc}") from exc
