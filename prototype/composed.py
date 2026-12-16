# SFD Phase 2 emulated keeper composition: insurance +
# auto-roll sharing one engine (whitepaper sections 3.2/7/8/9).
#
# Why this module exists. insurance.InsuranceKeeper and
# autoroll.AutoRollKeeper each owned an engine, and each
# bypassed the other: an auto-roll rolled through
# engine.roll directly, so the vault's stability payable
# never accrued to the roll time and never carried to the
# successor -- and the insurance journal, which requires
# every applied engine mint/redeem/roll consumed exactly
# once, no longer loaded. This keeper composes the two over
# ONE engine, emulated in one process under the
# only-us-and-code rule, so neither bypasses the other:
#
# - mint, redeem, manual roll, accrue and draw go through
#   the insurance keeper (fees routed, stability accrued,
#   settled at redeem, carried at roll, exactly as
#   insurance.py defines);
# - watch and step go through the auto-roll keeper (due
#   flagging on the +-30% trigger or maturity, deterministic
#   successor, exactly as autoroll.py defines), except that
#   a due step reaching booking rolls through
#   InsuranceKeeper.roll via autoroll's roll_fn hook instead
#   of engine.roll. The payable therefore accrues to the
#   step's now at the step's explicit rate_bps and carries
#   to the successor, which the auto-roll keeper then
#   watches at the next generation.
#
# The full lifecycle is: open vaults through keeper.engine,
# mint through here, watch the minted vault, step check
# rounds until due, step a fresh round to auto-roll, and
# redeem the successor through here. A manual roll of a
# watched vault is refused (watched vaults roll through
# step, so the due-flag discipline cannot be bypassed);
# redeeming a watched vault is allowed -- exit instead of
# rolling is the holder's choice, and no policy here forbids
# it -- but there is still no unwatch, so that lineage's
# watch is stranded afterwards and stepping it raises.
#
# No policy is invented. The stability rate is the same
# explicit caller/governance input insurance.py validates
# to [100, 800] bps with its decided default of 300; step()
# takes it and records it, and a check step (not due) or a
# pre-check refusal (collision, CET range, lapse) accrues
# nothing, so the recorded rate is unused there. No roll
# fee, keeper reward or cadence is added, and the fee
# splits are insurance.py's decided ones.
#
# Pre-checks run before booking, as in both keepers, so a
# caller error (bad rate, now before the accrual checkpoint,
# unwatched or untracked vault, manual roll of a watched
# vault) raises ComposedError with nothing accrued, booked
# or journaled in any of the three journals, and the round
# is not burned. A booking refusal is recorded in the
# composed journal and in whichever sub-journal the refusal
# belongs to, the due flag and the payable stay correct (a
# refused due roll leaves the accrual to its now standing,
# as insurance.py defines, and carries nothing), and the
# step is retryable with a fresh round.
#
# Composition starts clean: the engine handed in may hold
# opened vaults only -- any booking or non-open journal
# entry refuses construction, because a mint/redeem/roll
# made before composition cannot be consumed by the
# insurance journal and a booking made outside the composed
# journal cannot be accounted for. Adopting a mid-life
# keeper state is a later slice, not silently approximated.
#
# The composed journal is hash-chained evidence of the
# linkage, not a third copy of the amounts: each entry
# records the operation, its explicit inputs (now, rate,
# round hash), the booking/engine seqs it consumed, the
# outcome, the one cross-keeper amount (payable carried,
# stability paid), and the insurance/auto-roll journal
# lengths before and after. to_dict stores both sub-keeper
# states (each embedding the engine) plus this journal.
# from_dict requires the two embedded engines to be
# identical, loads each sub-keeper strictly (their loaders
# re-judge every booking and recompute every amount, flag
# and split), rebinds both to the one loaded engine and the
# roll hook, then replays this journal requiring the
# recorded length ranges to tile both sub-journals exactly
# in order, every booking-ledger booking to be referenced
# exactly once, every engine roll_check to be consumed by
# an auto-roll check step, and each entry's inputs, outcome
# and amount to recompute from the sub-journal slice it
# claims -- a forged carried amount, rate, flag or linkage,
# a swapped sub-journal, or a transition made by bypassing
# this keeper fails to load even with every hash chain
# recomputed.
#
# Honest limits. Emulation in one process: balances are
# ledger numbers, the fund is not section 7's separate DLC
# vault, no CET is completed or broadcast, and booking
# remains keeper policy, not an L1 lock. The WP6 on-chain
# roll (manual, hedge-provider top-up verified on chain)
# is still the Phase 1 path and waits for the 2026-12-22
# maturity. There is no composition with the router yet
# (its mint/redeem legs would bypass the insurance keeper
# the same way), no unwatch, no mid-life adoption, and one
# keeper with no consensus or persistence discipline beyond
# to_dict/from_dict. The sub-keepers are not exposed:
# reaching keeper.engine directly to mint, redeem, roll or
# roll-check bypasses the composition and the state then
# fails to load, exactly as bypassing either keeper alone
# did. EUR/USD only, width frozen. Signet/test design only:
# no mainnet, no token, no real funds.

import copy
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import autoroll  # noqa: E402
import booking  # noqa: E402
import engine  # noqa: E402
import insurance  # noqa: E402

COMPOSED_VERSION = 1
COMPOSED_KIND = "sfd_composed"
GENESIS_PREV_HASH = "0" * 64
_ENTRY_DOMAIN = b"sfd-composed-v1\n"

_RANGES = {"insurance_len_before", "insurance_len_after",
           "autoroll_len_before", "autoroll_len_after"}
_FIELDS = {
    "mint": {"seq", "prev_hash", "kind", "vault_id",
             "round_hash", "booking_seq", "applied", "failures",
             "engine_journal_seq", "now", "entry_hash"} | _RANGES,
    "watch": {"seq", "prev_hash", "kind", "vault_id",
              "entry_hash"} | _RANGES,
    "step": {"seq", "prev_hash", "kind", "vault_id",
             "successor_vault_id", "watched_vault_id_after",
             "generation_after", "action", "due_after",
             "round_hash", "booking_seq", "engine_journal_seq",
             "failures", "now", "rate_bps",
             "payable_carried_sats", "entry_hash"} | _RANGES,
    "redeem": {"seq", "prev_hash", "kind", "vault_id",
               "round_hash", "booking_seq", "applied",
               "failures", "engine_journal_seq", "now",
               "rate_bps", "stability_paid_sats",
               "entry_hash"} | _RANGES,
    "roll": {"seq", "prev_hash", "kind", "vault_id",
             "successor_vault_id", "round_hash", "booking_seq",
             "applied", "failures", "engine_journal_seq", "now",
             "rate_bps", "payable_carried_sats",
             "entry_hash"} | _RANGES,
    "accrue": {"seq", "prev_hash", "kind", "vault_id", "now",
               "rate_bps", "amount_sats", "payable_after_sats",
               "entry_hash"} | _RANGES,
    "draw": {"seq", "prev_hash", "kind", "currency",
             "shortfall_sats", "covered_sats", "uncovered_sats",
             "entry_hash"} | _RANGES,
}
# Step actions whose insurance slice is empty: checks and
# pre-check refusals accrue nothing (header).
_NO_ACCRUAL_ACTIONS = {
    autoroll.ACTION_CHECKED_NOT_DUE,
    autoroll.ACTION_DUE_FLAGGED,
    autoroll.ACTION_CHECK_REFUSED,
    autoroll.ACTION_DUE_LAPSED,
    autoroll.ACTION_BLOCKED_OUT_OF_RANGE,
}


class ComposedError(Exception):
    """Caller error or unloadable composed state (never a
    booking verdict: a well-formed attempt the booking rule
    refuses is returned as the sub-keeper's rejected result
    and recorded, not raised)."""


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_ENTRY_DOMAIN + _canonical(body)).hexdigest()


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


class ComposedKeeper:
    """Insurance + auto-roll over one engine (see header).
    Open vaults through keeper.engine, then mint, watch,
    step, redeem, roll, accrue and draw through here so
    neither keeper bypasses the other."""

    def __init__(self, eng):
        if not isinstance(eng, engine.Engine):
            raise ComposedError("eng is not an Engine")
        if any(e["kind"] != "open" for e in eng.journal) \
                or any(e["kind"] == "booking"
                       for e in eng.booking_ledger.entries):
            raise ComposedError(
                "engine already holds bookings or transitions; "
                "composition starts before any booking (opened "
                "vaults only), so every transition is consumed "
                "by the composed journal -- adopting mid-life "
                "state is not approximated")
        self._insurance = insurance.InsuranceKeeper(eng)
        self._pending_rate_bps = None
        self._autoroll = autoroll.AutoRollKeeper(
            eng, roll_fn=self._roll_via_insurance)
        self._journal = []

    # -- reporting -----------------------------------------------------

    @property
    def engine(self):
        return self._insurance.engine

    @property
    def journal(self):
        return copy.deepcopy(self._journal)

    @property
    def insurance_journal(self):
        return self._insurance.journal

    @property
    def autoroll_journal(self):
        return self._autoroll.journal

    def watched(self):
        return self._autoroll.watched()

    def is_due(self, vault_id):
        try:
            return self._autoroll.is_due(vault_id)
        except autoroll.AutoRollError as exc:
            raise ComposedError(str(exc)) from exc

    def balances(self, currency):
        return self._report(self._insurance.balances, currency)

    def fund_sats(self, currency):
        return self._report(self._insurance.fund_sats, currency)

    def unallocated_sats(self, currency):
        return self._report(
            self._insurance.unallocated_sats, currency)

    def hp_claimable_sats(self, currency):
        return self._report(
            self._insurance.hp_claimable_sats, currency)

    def draw_count(self, currency):
        return self._report(self._insurance.draw_count, currency)

    def target_cents(self, currency):
        return self._report(self._insurance.target_cents, currency)

    def coverage_bps(self, currency, price_cents):
        return self._report(
            self._insurance.coverage_bps, currency, price_cents)

    def stability(self, vault_id):
        return self._insurance.stability(vault_id)

    def payable_sats(self, vault_id):
        return self._report(self._insurance.payable_sats, vault_id)

    @staticmethod
    def _report(fn, *args):
        try:
            return fn(*args)
        except insurance.InsuranceError as exc:
            raise ComposedError(str(exc)) from exc

    # -- transitions ---------------------------------------------------

    def mint(self, vault_id, rnd, *, stress_fired, breaker_active,
             now):
        """Mint through the insurance keeper (fee routed)."""
        round_hash = self._round_hash(rnd)
        before = self._lens()
        result = self._call(self._insurance.mint, vault_id, rnd,
                            stress_fired=stress_fired,
                            breaker_active=breaker_active, now=now)
        self._append(before, {
            "kind": "mint", "vault_id": vault_id,
            "round_hash": round_hash,
            "booking_seq": result.booking_seq,
            "applied": result.applied,
            "failures": list(result.failures),
            "engine_journal_seq": result.engine_journal_seq,
            "now": now})
        return result

    def watch(self, vault_id):
        """Watch a vault minted through here for auto-roll.
        A vault the insurance keeper does not track as open
        refuses before anything is journaled: watching it
        would strand its payable at the first roll."""
        state = self._insurance.stability(vault_id)
        if state is None or state["status"] != "open":
            raise ComposedError(
                f"vault {vault_id!r} is not tracked open by the "
                "insurance keeper; mint it through here before "
                "watching, so its stability payable is never "
                "stranded by an auto-roll")
        before = self._lens()
        entry = self._call(self._autoroll.watch, vault_id)
        self._append(before, {"kind": "watch", "vault_id": vault_id})
        return entry

    def step(self, vault_id, rnd, *, stress_fired, breaker_active,
             now, rate_bps=insurance.STABILITY_DEFAULT_BPS):
        """Present one round to the auto-roll keeper. A due
        step reaching booking rolls through the insurance
        keeper: stability accrues to now at rate_bps and the
        payable carries to the successor (header)."""
        self._require_rate(rate_bps)
        round_hash = self._round_hash(rnd)
        before = self._lens()
        self._pending_rate_bps = rate_bps
        try:
            result = self._call(
                self._autoroll.step, vault_id, rnd,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now)
        finally:
            self._pending_rate_bps = None
        carried = None
        if result.action == autoroll.ACTION_ROLLED:
            carried = self._insurance.journal[-1][
                "payable_carried_sats"]
        self._append(before, {
            "kind": "step", "vault_id": vault_id,
            "successor_vault_id": result.successor_vault_id,
            "watched_vault_id_after": result.watched_vault_id,
            "generation_after": result.generation,
            "action": result.action, "due_after": result.due,
            "round_hash": round_hash,
            "booking_seq": result.booking_seq,
            "engine_journal_seq":
                result.entry["engine_journal_seq"],
            "failures": list(result.failures), "now": now,
            "rate_bps": rate_bps,
            "payable_carried_sats": carried})
        return result

    def redeem(self, vault_id, rnd, *, stress_fired,
               breaker_active, now,
               rate_bps=insurance.STABILITY_DEFAULT_BPS):
        """Redeem through the insurance keeper (accrue to now,
        route the fee, settle the payable). A watched vault
        may redeem; its watch is then stranded (header)."""
        round_hash = self._round_hash(rnd)
        before = self._lens()
        result = self._call(
            self._insurance.redeem, vault_id, rnd,
            stress_fired=stress_fired,
            breaker_active=breaker_active, now=now,
            rate_bps=rate_bps)
        self._append(before, {
            "kind": "redeem", "vault_id": vault_id,
            "round_hash": round_hash,
            "booking_seq": result.booking_seq,
            "applied": result.applied,
            "failures": list(result.failures),
            "engine_journal_seq": result.engine_journal_seq,
            "now": now, "rate_bps": rate_bps,
            "stability_paid_sats":
                result.entry["stability_paid_sats"]
                if result.applied else None})
        return result

    def roll(self, vault_id, successor_vault_id, rnd, *,
             stress_fired, breaker_active, now,
             rate_bps=insurance.STABILITY_DEFAULT_BPS):
        """Manual roll through the insurance keeper, for an
        unwatched vault only: a watched vault rolls through
        step() so its due-flag discipline is not bypassed."""
        if isinstance(vault_id, str) \
                and vault_id in self._autoroll.watched():
            raise ComposedError(
                f"vault {vault_id!r} is watched; roll it "
                "through step() so the due flag, successor "
                "naming and payable carry stay composed -- "
                "nothing accrued, booked or journaled")
        round_hash = self._round_hash(rnd)
        before = self._lens()
        result = self._call(
            self._insurance.roll, vault_id, successor_vault_id,
            rnd, stress_fired=stress_fired,
            breaker_active=breaker_active, now=now,
            rate_bps=rate_bps)
        self._append(before, {
            "kind": "roll", "vault_id": vault_id,
            "successor_vault_id": successor_vault_id,
            "round_hash": round_hash,
            "booking_seq": result.booking_seq,
            "applied": result.applied,
            "failures": list(result.failures),
            "engine_journal_seq": result.engine_journal_seq,
            "now": now, "rate_bps": rate_bps,
            "payable_carried_sats":
                result.entry["payable_carried_sats"]
                if result.applied else None})
        return result

    def accrue(self, vault_id, now,
               rate_bps=insurance.STABILITY_DEFAULT_BPS):
        """Accrue stability through the insurance keeper."""
        before = self._lens()
        entry = self._call(self._insurance.accrue, vault_id, now,
                           rate_bps=rate_bps)
        self._append(before, {
            "kind": "accrue", "vault_id": vault_id, "now": now,
            "rate_bps": rate_bps,
            "amount_sats": entry["amount_sats"],
            "payable_after_sats": entry["payable_after_sats"]})
        return entry

    def draw(self, currency, shortfall_sats):
        """Draw on a currency's insurance fund (insurance.py)."""
        before = self._lens()
        entry = self._call(self._insurance.draw, currency,
                           shortfall_sats)
        self._append(before, {
            "kind": "draw", "currency": currency,
            "shortfall_sats": shortfall_sats,
            "covered_sats": entry["covered_sats"],
            "uncovered_sats": entry["uncovered_sats"]})
        return entry

    # -- wiring --------------------------------------------------------

    def _roll_via_insurance(self, vault_id, successor_vault_id,
                            rnd, *, stress_fired, breaker_active,
                            now):
        """autoroll roll_fn: roll through the insurance keeper
        at the step's explicit rate, so stability accrues to
        now and the payable carries to the successor. Caller
        errors become AutoRollError before anything is booked
        or journaled by the auto-roll keeper."""
        if self._pending_rate_bps is None:
            raise autoroll.AutoRollError(
                "composed roll reached outside step(); the "
                "stability rate is an explicit step input")
        try:
            result = self._insurance.roll(
                vault_id, successor_vault_id, rnd,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now,
                rate_bps=self._pending_rate_bps)
        except (insurance.InsuranceError,
                engine.EngineError) as exc:
            raise autoroll.AutoRollError(str(exc)) from exc
        return autoroll.RollOutcome(
            result.applied, result.failures, result.booking_seq,
            result.engine_journal_seq, result.engine_entry)

    @staticmethod
    def _require_rate(rate_bps):
        if not _is_int(rate_bps) \
                or not insurance.STABILITY_MIN_BPS <= rate_bps \
                <= insurance.STABILITY_MAX_BPS:
            raise ComposedError(
                f"rate_bps {rate_bps!r} is outside the section "
                f"7/8 range [{insurance.STABILITY_MIN_BPS}, "
                f"{insurance.STABILITY_MAX_BPS}]; refusing "
                "before booking or journaling anything")

    @staticmethod
    def _round_hash(rnd):
        if not isinstance(rnd, dict):
            raise ComposedError(
                f"round is not an object ({type(rnd).__name__}); "
                "refusing before booking or journaling anything")
        try:
            return booking.round_hash(rnd)
        except (booking.BookingError, TypeError, ValueError) \
                as exc:
            raise ComposedError(
                f"round does not canonicalize as strict JSON: "
                f"{exc}") from exc

    @staticmethod
    def _call(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (insurance.InsuranceError, autoroll.AutoRollError,
                engine.EngineError) as exc:
            raise ComposedError(str(exc)) from exc

    def _lens(self):
        return (len(self._insurance.journal),
                len(self._autoroll.journal))

    def _append(self, before, body):
        insurance_after, autoroll_after = self._lens()
        entry = {"seq": len(self._journal),
                 "prev_hash": self._journal[-1]["entry_hash"]
                 if self._journal else GENESIS_PREV_HASH,
                 **body,
                 "insurance_len_before": before[0],
                 "insurance_len_after": insurance_after,
                 "autoroll_len_before": before[1],
                 "autoroll_len_after": autoroll_after}
        entry["entry_hash"] = _entry_hash(entry)
        self._journal.append(entry)
        return entry

    # -- serialization -------------------------------------------------

    def to_dict(self):
        return {"version": COMPOSED_VERSION, "kind": COMPOSED_KIND,
                "insurance": self._insurance.to_dict(),
                "autoroll": self._autoroll.to_dict(),
                "journal": copy.deepcopy(self._journal)}

    @classmethod
    def from_dict(cls, data):
        """Strict load (header): identical embedded engines,
        both sub-keepers re-judged by their own loaders and
        rebound to the one engine, composed journal replayed
        with tiling, booking coverage and every linkage
        recomputed. Anything a live composed keeper could not
        have produced raises ComposedError."""
        if not isinstance(data, dict) or set(data) != {
                "version", "kind", "insurance", "autoroll",
                "journal"}:
            raise ComposedError(
                "composed state is not the exact writer shape")
        if data["version"] != COMPOSED_VERSION \
                or isinstance(data["version"], bool) \
                or data["kind"] != COMPOSED_KIND:
            raise ComposedError("composed version/kind mismatch")
        if not isinstance(data["journal"], list) \
                or not isinstance(data["insurance"], dict) \
                or not isinstance(data["autoroll"], dict):
            raise ComposedError(
                "composed journal/sub-keeper state is malformed")
        try:
            same_engine = _canonical(
                data["insurance"].get("engine")) == _canonical(
                data["autoroll"].get("engine"))
        except (TypeError, ValueError):
            same_engine = False
        if not same_engine:
            raise ComposedError(
                "insurance and auto-roll states embed different "
                "engines; composed keepers share one engine")
        try:
            insurance_keeper = insurance.InsuranceKeeper.from_dict(
                copy.deepcopy(data["insurance"]))
        except insurance.InsuranceError as exc:
            raise ComposedError(
                f"insurance state does not load: {exc}") from exc
        keeper = cls.__new__(cls)
        keeper._insurance = insurance_keeper
        keeper._pending_rate_bps = None
        keeper._journal = []
        try:
            autoroll_keeper = autoroll.AutoRollKeeper.from_dict(
                copy.deepcopy(data["autoroll"]),
                roll_fn=keeper._roll_via_insurance)
        except autoroll.AutoRollError as exc:
            raise ComposedError(
                f"auto-roll state does not load: {exc}") from exc
        # One engine object from here on: the auto-roll keeper
        # loaded its own copy of the identical engine state.
        autoroll_keeper._engine = insurance_keeper.engine
        keeper._autoroll = autoroll_keeper
        keeper._replay(data["journal"])
        return keeper

    def _replay(self, journal):
        insurance_journal = self._insurance.journal
        autoroll_journal = self._autoroll.journal
        bookings = {e["seq"]: e for e in
                    self.engine.booking_ledger.entries
                    if e["kind"] == "booking"}
        referenced_bookings = []
        tracked = {}   # vault_id -> insurance status, as replayed
        watched = set()
        cursors = [0, 0]  # insurance, autoroll tiling cursors
        for raw in journal:
            entry = self._load_entry_shape(raw)
            slices = self._tile(entry, insurance_journal,
                                autoroll_journal, cursors)
            self._check_entry(entry, slices, bookings, tracked,
                              watched)
            if entry.get("booking_seq") is not None:
                referenced_bookings.append(entry["booking_seq"])
            self._advance_state(slices, tracked, watched)
            self._journal.append(entry)
        if cursors != [len(insurance_journal),
                       len(autoroll_journal)]:
            raise ComposedError(
                "composed journal does not tile both "
                "sub-journals exactly; a sub-keeper transition "
                "was made by bypassing the composition")
        if sorted(referenced_bookings) != sorted(bookings):
            raise ComposedError(
                "booking-ledger bookings are not referenced "
                "exactly once by the composed journal; a "
                "booking was made by bypassing the composition")
        check_seqs = {e["engine_journal_seq"]
                      for e in autoroll_journal
                      if e["kind"] == "step"
                      and e["action"] in (
                          autoroll.ACTION_CHECKED_NOT_DUE,
                          autoroll.ACTION_DUE_FLAGGED)}
        roll_check_seqs = {e["seq"] for e in self.engine.journal
                           if e["kind"] == "roll_check"}
        if check_seqs != roll_check_seqs:
            raise ComposedError(
                "engine roll_check entries are not consumed "
                "exactly by auto-roll check steps; a check was "
                "made by bypassing the composition")

    def _load_entry_shape(self, raw):
        if not isinstance(raw, dict):
            raise ComposedError("journal entry is not an object")
        fields = _FIELDS.get(raw.get("kind"))
        if fields is None or set(raw) != fields:
            raise ComposedError(
                "journal entry kind/fields are not the writer's "
                f"({raw.get('kind')!r})")
        try:
            entry = json.loads(_canonical(raw))
        except (TypeError, ValueError) as exc:
            raise ComposedError(
                f"journal entry does not canonicalize: {exc}") \
                from exc
        if entry["seq"] != len(self._journal) \
                or isinstance(entry["seq"], bool):
            raise ComposedError(
                "journal seq breaks the chain order")
        expected_prev = self._journal[-1]["entry_hash"] \
            if self._journal else GENESIS_PREV_HASH
        if entry["prev_hash"] != expected_prev:
            raise ComposedError(
                "journal prev_hash breaks the chain")
        if entry["entry_hash"] != _entry_hash(entry):
            raise ComposedError(
                "journal entry_hash does not recompute")
        return entry

    @staticmethod
    def _tile(entry, insurance_journal, autoroll_journal,
              cursors):
        slices = []
        for index, (journal, before, after) in enumerate((
                (insurance_journal, entry["insurance_len_before"],
                 entry["insurance_len_after"]),
                (autoroll_journal, entry["autoroll_len_before"],
                 entry["autoroll_len_after"]))):
            if not _is_int(before) or not _is_int(after) \
                    or before != cursors[index] \
                    or not before <= after <= len(journal):
                raise ComposedError(
                    "journal length ranges do not tile the "
                    "sub-journals in order")
            slices.append(journal[before:after])
            cursors[index] = after
        return slices

    @staticmethod
    def _advance_state(slices, tracked, watched):
        for sub in slices[0]:
            if sub["kind"] == "mint_fee":
                tracked[sub["vault_id"]] = "open"
            elif sub["kind"] == "redeem":
                tracked[sub["vault_id"]] = "settled"
            elif sub["kind"] == "roll_carry":
                tracked[sub["vault_id"]] = "rolled"
                tracked[sub["successor_vault_id"]] = "open"
        for sub in slices[1]:
            if sub["kind"] == "watch":
                watched.add(sub["vault_id"])
            elif sub["kind"] == "step":
                watched.discard(sub["vault_id"])
                watched.add(sub["watched_vault_id_after"])

    def _check_entry(self, entry, slices, bookings, tracked,
                     watched):
        kind = entry["kind"]
        insurance_slice, autoroll_slice = slices
        if "now" in entry and (not _is_int(entry["now"])
                               or entry["now"] < 0):
            raise ComposedError("stored now is not valid")
        if "rate_bps" in entry:
            self._require_rate(entry["rate_bps"])
        if kind in ("mint", "redeem", "roll", "step", "accrue",
                    "watch") and not isinstance(
                        entry["vault_id"], str):
            raise ComposedError("stored vault_id is not a string")
        checker = getattr(self, f"_check_{kind}")
        checker(entry, insurance_slice, autoroll_slice, bookings,
                tracked, watched)

    @staticmethod
    def _require_slice_kinds(slice_, kinds, what):
        if [e["kind"] for e in slice_] != kinds:
            raise ComposedError(
                f"stored {what} does not claim the sub-journal "
                f"entries a live keeper would have produced "
                f"({kinds})")

    @staticmethod
    def _check_booking(entry, bookings, purpose, applied):
        seq = entry["booking_seq"]
        booked = bookings.get(seq) if _is_int(seq) else None
        if booked is None \
                or booked["vault_id"] != entry["vault_id"] \
                or booked["purpose"] != purpose \
                or booked["round_hash"] != entry["round_hash"] \
                or booked["booked_at"] != entry["now"] \
                or booked["outcome"] != (
                    "booked" if applied else "rejected") \
                or list(booked["failures"]) != entry["failures"]:
            raise ComposedError(
                "stored entry does not consume the booking it "
                "claims, with matching vault, purpose, round, "
                "time, outcome and failures")
        return booked

    @staticmethod
    def _check_accrual(entry, accrual):
        if accrual["vault_id"] != entry["vault_id"] \
                or accrual["rate_bps"] != entry["rate_bps"] \
                or accrual["checkpoint_after"] != entry["now"]:
            raise ComposedError(
                "stored accrual does not match the entry's "
                "vault, explicit rate and now")

    @staticmethod
    def _require_tracked_open(entry, tracked, what):
        if tracked.get(entry["vault_id"]) != "open":
            raise ComposedError(
                f"stored {what} names a vault that was not "
                "tracked open by the insurance keeper at that "
                "point")

    def _check_mint(self, entry, insurance_slice, autoroll_slice,
                    bookings, tracked, watched):
        self._require_slice_kinds(autoroll_slice, [], "mint")
        self._require_slice_kinds(
            insurance_slice,
            ["mint_fee"] if entry["applied"] is True else [],
            "mint")
        if not isinstance(entry["applied"], bool):
            raise ComposedError("stored applied is not a boolean")
        self._check_booking(entry, bookings, "mint",
                            entry["applied"])
        if entry["applied"]:
            sub = insurance_slice[0]
            if sub["vault_id"] != entry["vault_id"] \
                    or sub["engine_journal_seq"] \
                    != entry["engine_journal_seq"]:
                raise ComposedError(
                    "stored mint does not match its mint_fee "
                    "routing")
        elif entry["engine_journal_seq"] is not None:
            raise ComposedError(
                "stored refused mint claims an engine entry")

    def _check_watch(self, entry, insurance_slice, autoroll_slice,
                     bookings, tracked, watched):
        self._require_slice_kinds(insurance_slice, [], "watch")
        self._require_slice_kinds(autoroll_slice, ["watch"],
                                  "watch")
        self._require_tracked_open(entry, tracked, "watch")
        if autoroll_slice[0]["vault_id"] != entry["vault_id"]:
            raise ComposedError(
                "stored watch does not match its auto-roll "
                "watch entry")

    def _check_step(self, entry, insurance_slice, autoroll_slice,
                    bookings, tracked, watched):
        self._require_slice_kinds(autoroll_slice, ["step"], "step")
        self._require_tracked_open(entry, tracked, "step")
        sub = autoroll_slice[0]
        for field in ("vault_id", "successor_vault_id",
                      "watched_vault_id_after",
                      "generation_after", "action", "due_after",
                      "round_hash", "booking_seq",
                      "engine_journal_seq", "failures", "now"):
            if entry[field] != sub[field]:
                raise ComposedError(
                    f"stored step {field} does not match its "
                    "auto-roll step entry")
        action = entry["action"]
        if action == autoroll.ACTION_ROLLED:
            self._require_slice_kinds(
                insurance_slice, ["accrual", "roll_carry"],
                "rolled step")
            self._check_accrual(entry, insurance_slice[0])
            carry = insurance_slice[1]
            if carry["vault_id"] != entry["vault_id"] \
                    or carry["successor_vault_id"] \
                    != entry["successor_vault_id"] \
                    or carry["engine_journal_seq"] \
                    != entry["engine_journal_seq"] \
                    or carry["payable_carried_sats"] \
                    != entry["payable_carried_sats"]:
                raise ComposedError(
                    "stored rolled step does not match its "
                    "payable carry")
        elif action == autoroll.ACTION_ROLL_REFUSED \
                and entry["booking_seq"] is not None:
            self._require_slice_kinds(
                insurance_slice, ["accrual"], "refused step")
            self._check_accrual(entry, insurance_slice[0])
            if entry["payable_carried_sats"] is not None:
                raise ComposedError(
                    "stored refused step claims a payable carry")
        elif action in _NO_ACCRUAL_ACTIONS or (
                action == autoroll.ACTION_ROLL_REFUSED
                and entry["booking_seq"] is None):
            self._require_slice_kinds(insurance_slice, [], "step")
            if entry["payable_carried_sats"] is not None:
                raise ComposedError(
                    "stored step claims a payable carry without "
                    "rolling")
        else:
            raise ComposedError(
                f"stored step action {action!r} is not one a "
                "live keeper produces")
        if entry["booking_seq"] is not None:
            purpose = "settlement" if sub["due_before"] \
                else "roll_check"
            applied = action not in (
                autoroll.ACTION_CHECK_REFUSED,
                autoroll.ACTION_ROLL_REFUSED)
            self._check_booking(entry, bookings, purpose, applied)

    def _check_redeem(self, entry, insurance_slice, autoroll_slice,
                      bookings, tracked, watched):
        self._require_slice_kinds(autoroll_slice, [], "redeem")
        self._require_tracked_open(entry, tracked, "redeem")
        if not isinstance(entry["applied"], bool):
            raise ComposedError("stored applied is not a boolean")
        self._require_slice_kinds(
            insurance_slice,
            ["accrual", "redeem"] if entry["applied"]
            else ["accrual"], "redeem")
        self._check_accrual(entry, insurance_slice[0])
        self._check_booking(entry, bookings, "settlement",
                            entry["applied"])
        if entry["applied"]:
            sub = insurance_slice[1]
            if sub["vault_id"] != entry["vault_id"] \
                    or sub["engine_journal_seq"] \
                    != entry["engine_journal_seq"] \
                    or sub["stability_paid_sats"] \
                    != entry["stability_paid_sats"]:
                raise ComposedError(
                    "stored redeem does not match its stability "
                    "settlement")
        elif entry["engine_journal_seq"] is not None \
                or entry["stability_paid_sats"] is not None:
            raise ComposedError(
                "stored refused redeem claims a settlement")

    def _check_roll(self, entry, insurance_slice, autoroll_slice,
                    bookings, tracked, watched):
        self._require_slice_kinds(autoroll_slice, [], "roll")
        self._require_tracked_open(entry, tracked, "roll")
        if entry["vault_id"] in watched:
            raise ComposedError(
                "stored manual roll names a watched vault; "
                "watched vaults roll through step")
        if not isinstance(entry["applied"], bool):
            raise ComposedError("stored applied is not a boolean")
        self._require_slice_kinds(
            insurance_slice,
            ["accrual", "roll_carry"] if entry["applied"]
            else ["accrual"], "roll")
        self._check_accrual(entry, insurance_slice[0])
        self._check_booking(entry, bookings, "settlement",
                            entry["applied"])
        if entry["applied"]:
            sub = insurance_slice[1]
            if sub["vault_id"] != entry["vault_id"] \
                    or sub["successor_vault_id"] \
                    != entry["successor_vault_id"] \
                    or sub["engine_journal_seq"] \
                    != entry["engine_journal_seq"] \
                    or sub["payable_carried_sats"] \
                    != entry["payable_carried_sats"]:
                raise ComposedError(
                    "stored manual roll does not match its "
                    "payable carry")
        elif entry["engine_journal_seq"] is not None \
                or entry["payable_carried_sats"] is not None:
            raise ComposedError(
                "stored refused manual roll claims a carry")

    def _check_accrue(self, entry, insurance_slice, autoroll_slice,
                      bookings, tracked, watched):
        self._require_slice_kinds(autoroll_slice, [], "accrue")
        self._require_slice_kinds(insurance_slice, ["accrual"],
                                  "accrue")
        self._require_tracked_open(entry, tracked, "accrue")
        self._check_accrual(entry, insurance_slice[0])
        if insurance_slice[0]["amount_sats"] \
                != entry["amount_sats"] \
                or insurance_slice[0]["payable_after_sats"] \
                != entry["payable_after_sats"]:
            raise ComposedError(
                "stored accrual amount does not recompute")

    def _check_draw(self, entry, insurance_slice, autoroll_slice,
                    bookings, tracked, watched):
        self._require_slice_kinds(autoroll_slice, [], "draw")
        self._require_slice_kinds(insurance_slice, ["draw"],
                                  "draw")
        sub = insurance_slice[0]
        if sub["currency"] != entry["currency"] \
                or sub["shortfall_sats"] \
                != entry["shortfall_sats"] \
                or sub["covered_sats"] != entry["covered_sats"] \
                or sub["uncovered_sats"] \
                != entry["uncovered_sats"]:
            raise ComposedError(
                "stored draw does not match its fund draw")
