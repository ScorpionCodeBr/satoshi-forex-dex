# SFD emulated EUR/USD forwards (whitepaper section 4.4,
# roadmap Phase 4 -- emulation only; launch stays Phase 4,
# after spot is proven).
#
# Why this module exists. Section 4.4 defines forwards as
# DLCs with a future settlement date between a hedger and a
# hedge provider (HP): a premium paid to the HP, no margin
# calls, both sides fully collateralized at inception, payout
# bounded by the DLC range, rolls if the move exceeds +-30%
# before maturity. The roadmap launches them in Phase 4
# (7/30/90 days, after spot is proven, and no forwards before
# spot has 6 clean months), so nothing here launches
# anything: this is the keeper/book layer emulated in one
# process under the only-us-and-code rule, the same slice
# shape as bound_amm.py (own booking ledger + hash-chained
# journal) so the contract math, collateral derivation, roll
# and settlement discipline are proven in code before any
# Phase 4 deployment question is asked. EUR/USD only: width
# is frozen, and the paper's EUR/BRL exporter example is
# illustrative -- no BRL (or any other currency) is added.
#
# The contract, exactly. The hedger is the section 4.4
# exporter shape: sells eur_notional_cents of EUR at the
# agreed strike_micro (USD per EUR, millionths) for
# settlement at maturity = inception_at + tenor_days, tenor
# restricted to the roadmap's 7/30/90 days. It cash-settles
# the difference, as a DLC would: at settlement spot S
# (eur_usd_micro) the hedger's profit is (K - S) * notional
# in USD, so spot proceeds S * notional plus the forward
# profit equal the locked K * notional for every S inside
# the DLC range -- the section 4.4 guaranteed amount. The
# profit converts to sats at the settlement round's
# btc_usd_twap_cents (BTC is the collateral numeraire, not
# the underlying): pnl_sats = floor(notional_cents *
# (K - S) * 100 / btc_usd_cents), exact integer arithmetic,
# no floats for money. Settlement prices come only from a
# booked signed round: S is the round's attested EUR/USD leg
# (eur_usd_micro, the signed fact for this underlying; its
# millionth rounding is inside the signed round, as the
# derived leg's cent rounding is for vaults) and the
# conversion price is the round's BTC/USD TWAP.
#
# Decided parameters only; nothing else is invented:
# - Premium is a required explicit input with no default:
#   the fee table sets it "by HP competition per maturity",
#   so no pricing model is invented here. It is paid by the
#   hedger to the HP at inception, recorded, and kept
#   outside the settlement split, so conservation reads
#   hedger payout + HP payout = total collateral and the
#   premium is accounted separately, never netted silently.
# - Strike is a required explicit agreed input, recorded.
#   No forward-points / interest-differential model exists
#   in the paper, so none is invented: the strike is
#   whatever the parties agreed, validated only to the
#   attestation sanity range for EUR/USD [0.5, 2.0].
# - Inception terms are recorded agreed inputs, NOT booked
#   from a round, and no new booking purpose is added.
#   Booking proves oracle facts; strike, premium and tenor
#   are party agreements, not oracle facts, and the contract
#   never uses inception spot (the strike is agreed, not
#   spot-derived), so burning a round at inception would
#   prove a number nothing settles on. The inception
#   BTC/USD price is likewise a recorded agreed input used
#   only to size collateral and to anchor the conversion
#   bound below; only check, roll and settlement are priced
#   from booked rounds (purposes roll_check / settlement,
#   the existing purposes, with their breaker tier rules
#   and single-use settlement per forward).
# - Collateral is derived, not asserted. The DLC range is
#   the engine CET range [0.5x, 2.0x] applied to both legs
#   that can move the payout: spot S is clamped to
#   [ceil(K/2), 2K] and the conversion price to
#   [ceil(P0/2), 2*P0], P0 the inception BTC/USD. Over
#   that bounded range the hedger's worst loss (S = 2K,
#   conversion at P0/2) is 2 * notional * K * 100 / P0
#   sats and the HP's worst loss (S = K/2, conversion at
#   P0/2) is notional * K * 100 / P0 sats -- asymmetric
#   because the hedger is short EUR and EUR doubling
#   hurts twice what EUR halving gains, the same [0.5x,
#   2.0x] asymmetry the vault CET grid has. Each side must
#   post at least its own worst case (ceil, so the floor
#   in pnl_sats is covered): hedger 2x and HP 1x the locked
#   amount in sats at P0. A caller may post more (explicit
#   inputs, validated to cover the bounded worst case and
#   refused otherwise); the excess is part of that side's
#   payout. No margin calls ever: the bound is what makes
#   that true.
# - Outside the range the payout is bounded, never
#   silently approximated: settlement clamps S and the
#   conversion price to the range bounds, flags exactly
#   which leg capped and in which direction, and pays the
#   boundary amount (the section 4.4 "smaller payout,
#   bounded by the DLC range"). The guaranteed-amount
#   identity holds inside the range and is explicitly
#   capped outside it.
#
# The +-30% roll (section 4.4: "rolls if the move exceeds
# +-30% before maturity") is an actual re-anchoring roll,
# not only a flag, because it composes cleanly with the
# existing booking purposes: check() books a roll_check
# round and records the due evidence/flag (trigger or
# maturity, mirroring autoroll.py; a later booked check
# inside the band clears a trigger flag), and roll()
# presents a fresh round, books settlement against the old
# forward (single-use, exactly right), crystallizes the
# bounded payout at that round, and opens the deterministic
# successor f"{root}#f{generation+1}" re-anchored at the
# attested spot (strike = S, P0 = attested BTC/USD, the
# engine roll's reopen-at-attested-price shape) with the
# same notional, parties and -- deliberately -- the same
# maturity: the hedge date is the point of the contract, so
# a roll re-centres the range without moving the date it
# hedges to. Collateral is re-derived for the successor;
# each side's old payout funds its successor side, the
# shortfall is that side's top-up and the surplus its
# excess, exact as in engine.roll. The successor premium
# is again a required explicit HP-competition input; no
# roll fee is invented or charged. Roll does not require a
# prior check flag: the settlement round itself must prove
# the trigger in pre-check, which is stronger evidence than
# a stale flag.
#
# Pre-checks run BEFORE booking, engine-style, so a round
# is never burned by an attempt that cannot apply and
# keeper state is unchanged: unknown or non-open forward,
# non-boolean stress/breaker readings, a round that is not
# strict JSON, settlement whose readable signed_at is
# before maturity, a roll whose readable spot is inside
# +-30% or whose readable signed_at is at/after maturity
# (settle instead), a successor id that collides with an
# existing forward or booking pin, and a successor whose
# re-derived collateral would round to zero all raise
# ForwardError and book/journal nothing. Everything the
# booking rule itself judges -- tier (stress tier during a
# breaker for both roll_check and settlement), breaker,
# replay, single-use, signature, freshness -- is left to
# the booking: a booking rejection is journaled here as
# evidence with state unchanged and the round unburned,
# retryable with a fresh (or, after the breaker, the same
# tier-correct) round, mirroring autoroll.py.
#
# The journal is self-contained evidence like bound_amm.py:
# open, check, roll and settle entries are hash-chained and
# store the terms, the booking seq and round hash consumed,
# due flags, cap flags and every amount. from_dict loads
# the booking ledger strictly (its loader re-judges every
# round), replays this journal recomputing every required
# collateral, flag, payout, top-up and excess from the
# consumed booked rounds and the forward state at that
# point, verifies the live pre-check conditions held for
# every stored entry, and requires every ledger entry --
# pins and booked or rejected bookings alike -- to be
# consumed exactly once, in ledger order. A forged payout,
# required collateral, cap flag or top-up therefore fails
# to load even with both hash chains recomputed. Inception
# inputs (strike, premium, posted excess) are the recorded
# agreement itself: rewriting them consistently is a
# different agreement, detectable only against an external
# copy -- the hash chain detects tampering with a presented
# copy, it does not anchor one (booking.py's limit).
#
# Honest limits. Emulation in one process: collateral,
# premium, payouts and top-ups are ledger numbers, not DLC
# custody -- no 2-of-2 lock, CET grid or transaction is
# built, and booking remains keeper policy, not an L1 lock
# (five colluding oracles can still spend a normal grid
# during a breaker). Forwards launch stays Phase 4, after
# spot is proven; this slice proves contract math and
# keeper discipline only. There is no premium pricing
# model and no forward-points model (both inputs), no
# importer (long-EUR) direction -- the exporter shape is
# the paper's example and the opposite direction is the
# same contract with parties swapped, not modelled
# separately -- and inception inputs are recorded
# agreements, not oracle-proven: coverage is exact against
# the recorded P0 and bounds by construction, but whether
# P0 was the true inception BTC price is the parties'
# record, not a proof. One book, no consensus or
# persistence discipline (to_dict/from_dict is the
# serialization boundary), and no unwatch-style removal.
# composed.py can compose this book alongside insurance /
# auto-roll / router (clean-start only, separate booking
# ledger); operating a retained reference directly then
# bypasses that composition and fails its load.
# No rollup, no token, no mainnet, no real funds.

import copy
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import booking  # noqa: E402
import lifecycle  # noqa: E402

FORWARDS_VERSION = 1
FORWARDS_KIND = "sfd_forwards"
GENESIS_PREV_HASH = "0" * 64
_ENTRY_DOMAIN = b"sfd-forwards-v1\n"

PAIR_LABEL = "EUR/USD"  # pin currency label, bound_amm shape
TENORS_DAYS = (7, 30, 90)  # roadmap Phase 4
SECONDS_PER_DAY = 86_400
# Attestation sanity range for eur_usd_micro (attestation_v2).
STRIKE_MIN_MICRO = 500_000
STRIKE_MAX_MICRO = 2_000_000

ACTION_CHECKED_DUE = "checked_due"
ACTION_CHECKED_NOT_DUE = "checked_not_due"
ACTION_CHECK_REFUSED = "check_refused"
ACTION_SETTLED = "settled"
ACTION_SETTLE_REFUSED = "settle_refused"
ACTION_ROLLED = "rolled"
ACTION_ROLL_REFUSED = "roll_refused"

_OPEN_FIELDS = {"seq", "prev_hash", "kind", "forward_id",
                "root_id", "generation", "hedger_id", "hp_id",
                "eur_notional_cents", "strike_micro",
                "inception_btc_usd_cents", "premium_sats",
                "tenor_days", "inception_at", "maturity",
                "hedger_required_sats", "hp_required_sats",
                "hedger_collateral_sats", "hp_collateral_sats",
                "oracle_set_id", "tier_pubkeys",
                "booking_pin_seq", "entry_hash"}
_CHECK_FIELDS = {"seq", "prev_hash", "kind", "action",
                 "forward_id", "booking_seq", "round_hash",
                 "outcome", "failures", "stress_fired",
                 "breaker_active", "now", "spot_micro",
                 "signed_at", "maturity", "due_reason",
                 "due_before", "due_after", "entry_hash"}
_SETTLE_FIELDS = {"seq", "prev_hash", "kind", "action",
                  "forward_id", "booking_seq", "round_hash",
                  "outcome", "failures", "stress_fired",
                  "breaker_active", "now", "spot_micro",
                  "btc_usd_cents", "signed_at", "maturity",
                  "spot_clamped_micro", "btc_clamped_cents",
                  "spot_capped", "btc_capped",
                  "locked_usd_microcents",
                  "spot_proceeds_microcents",
                  "pnl_usd_microcents", "pnl_sats",
                  "hedger_payout_sats", "hp_payout_sats",
                  "total_collateral_sats", "premium_sats",
                  "entry_hash"}
_ROLL_FIELDS = {"seq", "prev_hash", "kind", "action",
                "forward_id", "successor_forward_id",
                "root_id", "generation_before",
                "generation_after", "booking_seq", "round_hash",
                "outcome", "failures", "stress_fired",
                "breaker_active", "now", "spot_micro",
                "btc_usd_cents", "signed_at", "maturity",
                "spot_clamped_micro", "btc_clamped_cents",
                "spot_capped", "btc_capped", "pnl_sats",
                "hedger_payout_sats", "hp_payout_sats",
                "successor_strike_micro",
                "successor_inception_btc_usd_cents",
                "successor_premium_sats",
                "successor_hedger_required_sats",
                "successor_hp_required_sats",
                "hedger_top_up_sats", "hedger_excess_sats",
                "hp_top_up_sats", "hp_excess_sats",
                "successor_pin_seq", "entry_hash"}
_FIELDS = {"open": _OPEN_FIELDS, "check": _CHECK_FIELDS,
           "settle": _SETTLE_FIELDS, "roll": _ROLL_FIELDS}


class ForwardError(Exception):
    """Caller error or unloadable book state (never a booking
    verdict: a well-formed attempt the booking rule refuses
    is returned as a refused ForwardResult, journaled)."""


@dataclass(frozen=True)
class ForwardResult:
    """Outcome of one check / settle / roll attempt."""

    action: str
    forward_id: str
    successor_forward_id: str | None
    applied: bool                # booking booked and applied
    failures: tuple
    booking_seq: int
    journal_seq: int
    due: bool                    # due flag after the attempt
    pnl_sats: int | None
    hedger_payout_sats: int | None
    hp_payout_sats: int | None
    entry: dict                  # journal entry


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_ENTRY_DOMAIN + _canonical(body)).hexdigest()


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _ceil_div(num, den):
    return -(-num // den)


def required_collateral_sats(eur_notional_cents, strike_micro,
                             inception_btc_usd_cents):
    """(hedger, HP) required collateral: each side's bounded
    worst case over the [0.5x, 2.0x] DLC range (header)."""
    base = eur_notional_cents * strike_micro * 100
    return (_ceil_div(2 * base, inception_btc_usd_cents),
            _ceil_div(base, inception_btc_usd_cents))


def _clamp(value, low, high):
    return min(max(value, low), high)


def settlement_amounts(state, spot_micro, btc_usd_cents):
    """Bounded cash-settlement amounts for an open forward
    state at attested spot/conversion prices (header). Pure
    integer arithmetic; conservation is exact by construction
    (hedger payout + HP payout = total collateral)."""
    notional = state["eur_notional_cents"]
    strike = state["strike_micro"]
    p0 = state["inception_btc_usd_cents"]
    spot_clamped = _clamp(spot_micro, _ceil_div(strike, 2),
                          2 * strike)
    btc_clamped = _clamp(btc_usd_cents, _ceil_div(p0, 2), 2 * p0)
    pnl_sats = (notional * (strike - spot_clamped) * 100
                // btc_clamped)
    hedger_payout = state["hedger_collateral_sats"] + pnl_sats
    hp_payout = state["hp_collateral_sats"] - pnl_sats
    return {
        "spot_clamped_micro": spot_clamped,
        "btc_clamped_cents": btc_clamped,
        "spot_capped": ("high" if spot_micro > spot_clamped
                        else "low" if spot_micro < spot_clamped
                        else None),
        "btc_capped": ("high" if btc_usd_cents > btc_clamped
                       else "low" if btc_usd_cents < btc_clamped
                       else None),
        "locked_usd_microcents": notional * strike,
        "spot_proceeds_microcents": notional * spot_micro,
        "pnl_usd_microcents": notional * (strike - spot_micro),
        "pnl_sats": pnl_sats,
        "hedger_payout_sats": hedger_payout,
        "hp_payout_sats": hp_payout,
        "total_collateral_sats":
            state["hedger_collateral_sats"]
            + state["hp_collateral_sats"]}


def _trigger_due(strike_micro, spot_micro):
    """+-30% move against the strike (section 4.4), exact."""
    trigger = lifecycle.ROLL_TRIGGER_BPS
    return (spot_micro * 10_000 >= strike_micro * (10_000 + trigger)
            or spot_micro * 10_000
            <= strike_micro * (10_000 - trigger))


def _due_reason(strike_micro, spot_micro, signed_at, maturity):
    if spot_micro is None or signed_at is None:
        return None
    trigger = _trigger_due(strike_micro, spot_micro)
    matured = signed_at >= maturity
    if trigger and matured:
        return "trigger_and_maturity"
    if trigger:
        return "trigger"
    if matured:
        return "maturity"
    return None


def _readable_int(rnd, field):
    if not isinstance(rnd, dict):
        return None
    value = rnd.get(field)
    return value if _is_int(value) else None


def _successor_id(root_id, generation):
    return f"{root_id}#f{generation + 1}"


class ForwardBook:
    """Emulated EUR/USD forward book over one booking ledger
    (see header). Open forwards here; check, roll and settle
    present signed rounds and apply iff the booking books."""

    def __init__(self):
        self._booking = booking.BookingLedger()
        self._journal = []
        self._forwards = {}  # forward_id -> state dict

    @property
    def booking_ledger(self):
        return self._booking

    @property
    def journal(self):
        return copy.deepcopy(self._journal)

    def forward(self, forward_id):
        state = self._forwards.get(forward_id) \
            if isinstance(forward_id, str) else None
        return copy.deepcopy(state) if state is not None else None

    def is_due(self, forward_id):
        state = self._forwards.get(forward_id) \
            if isinstance(forward_id, str) else None
        if state is None:
            raise ForwardError(
                f"forward {forward_id!r} is not in this book")
        return state["due"]

    # -- opening -------------------------------------------------------

    def open_forward(self, forward_id, *, hedger_id, hp_id,
                     eur_notional_cents, strike_micro,
                     inception_btc_usd_cents, premium_sats,
                     tenor_days, inception_at, oracle_set_id,
                     tier_pubkeys, hedger_collateral_sats=None,
                     hp_collateral_sats=None):
        """Record agreed inception terms, pin the oracle set,
        and post derived (or validated explicit) collateral.
        Premium and strike are required explicit inputs with
        no defaults (header). Returns the journal entry.
        Every validation failure raises and pins/journals
        nothing."""
        terms = self._validate_open_terms(
            forward_id, hedger_id, hp_id, eur_notional_cents,
            strike_micro, inception_btc_usd_cents, premium_sats,
            tenor_days, inception_at, hedger_collateral_sats,
            hp_collateral_sats)
        if forward_id in self._forwards:
            raise ForwardError(
                f"forward {forward_id!r} already exists in "
                "this book; ids are never reused")
        if self._pin_exists(forward_id):
            raise ForwardError(
                f"forward {forward_id!r} is already pinned in "
                "the booking ledger (foreign pin); refusing "
                "before pinning or journaling")
        try:
            pin_seq = self._booking.pin_vault(
                forward_id, PAIR_LABEL, oracle_set_id, tier_pubkeys)
        except booking.BookingError as exc:
            raise ForwardError(str(exc)) from exc
        pin = self._booking.entries[pin_seq]
        entry = self._apply_open(terms, pin["oracle_set_id"],
                                 pin["tier_pubkeys"], pin_seq)
        return copy.deepcopy(entry)

    @staticmethod
    def _validate_open_terms(forward_id, hedger_id, hp_id,
                             eur_notional_cents, strike_micro,
                             inception_btc_usd_cents,
                             premium_sats, tenor_days,
                             inception_at,
                             hedger_collateral_sats,
                             hp_collateral_sats):
        for label, value in (("forward_id", forward_id),
                             ("hedger_id", hedger_id),
                             ("hp_id", hp_id)):
            if not isinstance(value, str) or not value.strip():
                raise ForwardError(
                    f"{label} is not a non-empty string")
        if hedger_id == hp_id:
            raise ForwardError(
                "hedger_id and hp_id are the same party; a "
                "forward needs two sides")
        if not _is_int(eur_notional_cents) \
                or eur_notional_cents <= 0:
            raise ForwardError(
                "eur_notional_cents is not a positive integer")
        if not _is_int(strike_micro) \
                or not STRIKE_MIN_MICRO <= strike_micro \
                <= STRIKE_MAX_MICRO:
            raise ForwardError(
                f"strike_micro {strike_micro!r} is outside the "
                f"EUR/USD attestation sanity range "
                f"[{STRIKE_MIN_MICRO}, {STRIKE_MAX_MICRO}] "
                "micro; the strike is an agreed input, but a "
                "strike no round can attest near is refused")
        if not _is_int(inception_btc_usd_cents) \
                or inception_btc_usd_cents <= 0:
            raise ForwardError(
                "inception_btc_usd_cents is not a positive "
                "integer")
        ForwardBook._require_premium(premium_sats)
        if not _is_int(tenor_days) or tenor_days not in TENORS_DAYS:
            raise ForwardError(
                f"tenor_days {tenor_days!r} is not one of the "
                f"roadmap Phase 4 tenors {list(TENORS_DAYS)}")
        if not _is_int(inception_at) or inception_at < 0:
            raise ForwardError(
                "inception_at is not a non-negative integer")
        hedger_required, hp_required = required_collateral_sats(
            eur_notional_cents, strike_micro,
            inception_btc_usd_cents)
        hedger_posted = ForwardBook._require_collateral(
            "hedger_collateral_sats", hedger_collateral_sats,
            hedger_required)
        hp_posted = ForwardBook._require_collateral(
            "hp_collateral_sats", hp_collateral_sats, hp_required)
        return {
            "forward_id": forward_id, "root_id": forward_id,
            "generation": 0, "hedger_id": hedger_id,
            "hp_id": hp_id,
            "eur_notional_cents": eur_notional_cents,
            "strike_micro": strike_micro,
            "inception_btc_usd_cents": inception_btc_usd_cents,
            "premium_sats": premium_sats,
            "tenor_days": tenor_days,
            "inception_at": inception_at,
            "maturity": inception_at
            + tenor_days * SECONDS_PER_DAY,
            "hedger_required_sats": hedger_required,
            "hp_required_sats": hp_required,
            "hedger_collateral_sats": hedger_posted,
            "hp_collateral_sats": hp_posted}

    @staticmethod
    def _require_premium(premium_sats):
        if not _is_int(premium_sats) or premium_sats < 0:
            raise ForwardError(
                "premium_sats is not a non-negative integer; "
                "the premium is set by HP competition per "
                "maturity and is a required explicit input, "
                "never defaulted or modelled here")

    @staticmethod
    def _require_collateral(label, posted, required):
        if posted is None:
            return required
        if not _is_int(posted) or posted < required:
            raise ForwardError(
                f"{label} {posted!r} does not cover the "
                f"bounded worst case {required} sats over the "
                "DLC range [0.5x, 2.0x]; both sides are fully "
                "collateralized at inception, no margin calls")
        return posted

    def _apply_open(self, terms, oracle_set_id, tier_pubkeys,
                    pin_seq):
        entry = self._append({
            "kind": "open", **terms,
            "oracle_set_id": oracle_set_id,
            "tier_pubkeys": copy.deepcopy(tier_pubkeys),
            "booking_pin_seq": pin_seq})
        self._forwards[terms["forward_id"]] = {
            **terms, "oracle_set_id": oracle_set_id,
            "tier_pubkeys": copy.deepcopy(tier_pubkeys),
            "status": "open", "due": False}
        return entry

    # -- check / settle / roll -----------------------------------------

    def check(self, forward_id, rnd, *, stress_fired,
              breaker_active, now):
        """Book a roll_check round and record the due evidence
        (header). A booked check flags due on the +-30%
        trigger or maturity and clears a trigger flag when
        the price has reverted inside the band; a booking
        rejection is journaled with the flag unchanged."""
        state = self._precheck_context(forward_id, rnd,
                                       stress_fired,
                                       breaker_active, now,
                                       "check")
        result = self._book(state, rnd, "roll_check",
                            stress_fired, breaker_active, now)
        entry = self._apply_check(state, result, stress_fired,
                                  breaker_active, now)
        return self._result(entry, result)

    def settle(self, forward_id, rnd, *, stress_fired,
               breaker_active, now):
        """Settle at/after maturity from a booked settlement
        round (header). A readable signed_at before maturity
        refuses in pre-check, round unburned; a booking
        rejection is journaled, state unchanged, retryable."""
        state = self._precheck_context(forward_id, rnd,
                                       stress_fired,
                                       breaker_active, now,
                                       "settle")
        signed_at = _readable_int(rnd, "signed_at")
        if signed_at is not None and signed_at < state["maturity"]:
            raise ForwardError(
                f"settlement round signed_at {signed_at} is "
                f"before maturity {state['maturity']}; "
                "refusing before booking so the round is not "
                "burned (a forward settles at/after maturity; "
                "before maturity only a +-30% roll applies)")
        result = self._book(state, rnd, "settlement",
                            stress_fired, breaker_active, now)
        entry = self._apply_settle(state, result, stress_fired,
                                   breaker_active, now)
        return self._result(entry, result)

    def roll(self, forward_id, rnd, *, premium_sats, stress_fired,
             breaker_active, now):
        """Re-anchoring roll on a +-30% trigger before maturity
        (header): books settlement against the old forward
        and opens the deterministic successor at the attested
        spot, same notional/parties/maturity, collateral
        re-derived with exact top-ups/excesses. The successor
        premium is a required explicit input; no roll fee."""
        self._require_premium(premium_sats)
        state = self._precheck_context(forward_id, rnd,
                                       stress_fired,
                                       breaker_active, now, "roll")
        spot = _readable_int(rnd, "eur_usd_micro")
        signed_at = _readable_int(rnd, "signed_at")
        btc = _readable_int(rnd, "btc_usd_twap_cents")
        if signed_at is not None \
                and signed_at >= state["maturity"]:
            raise ForwardError(
                f"roll round signed_at {signed_at} is at/after "
                f"maturity {state['maturity']}; refusing "
                "before booking so the round is not burned -- "
                "a matured forward settles, it does not roll")
        if spot is not None and not _trigger_due(
                state["strike_micro"], spot):
            raise ForwardError(
                f"roll not due: attested spot {spot} micro is "
                f"within +-30% of strike "
                f"{state['strike_micro']} micro; refusing "
                "before booking so the round is not burned")
        successor_id = _successor_id(state["root_id"],
                                     state["generation"])
        if successor_id in self._forwards \
                or self._pin_exists(successor_id):
            raise ForwardError(
                f"successor forward {successor_id!r} already "
                "exists or is pinned in the booking ledger; "
                "refusing before booking so the round is not "
                "burned (no silent rename)")
        result = self._book(state, rnd, "settlement",
                            stress_fired, breaker_active, now)
        pin_seq = None
        if result["outcome"] == "booked":
            # Successor pin after the settlement booking, the
            # engine-roll order; collision was pre-checked, so
            # this pin cannot refuse.
            pin_seq = self._booking.pin_vault(
                successor_id, PAIR_LABEL, state["oracle_set_id"],
                state["tier_pubkeys"])
        entry = self._apply_roll(state, result, premium_sats,
                                 pin_seq, stress_fired,
                                 breaker_active, now)
        return self._result(entry, result)

    # -- application (shared by live path and replay) ------------------

    def _apply_check(self, state, booking_entry, stress_fired,
                     breaker_active, now):
        rnd = booking_entry["round"]
        spot = _readable_int(rnd, "eur_usd_micro")
        signed_at = _readable_int(rnd, "signed_at")
        reason = _due_reason(state["strike_micro"], spot,
                             signed_at, state["maturity"])
        due_before = state["due"]
        booked = booking_entry["outcome"] == "booked"
        due_after = reason is not None if booked else due_before
        entry = self._append({
            "kind": "check",
            "action": (ACTION_CHECKED_DUE if due_after
                       else ACTION_CHECKED_NOT_DUE) if booked
            else ACTION_CHECK_REFUSED,
            "forward_id": state["forward_id"],
            "booking_seq": booking_entry["seq"],
            "round_hash": booking_entry["round_hash"],
            "outcome": booking_entry["outcome"],
            "failures": list(booking_entry["failures"]),
            "stress_fired": stress_fired,
            "breaker_active": breaker_active, "now": now,
            "spot_micro": spot, "signed_at": signed_at,
            "maturity": state["maturity"],
            "due_reason": reason if booked else None,
            "due_before": due_before, "due_after": due_after})
        state["due"] = due_after
        return entry

    def _apply_settle(self, state, booking_entry, stress_fired,
                      breaker_active, now):
        rnd = booking_entry["round"]
        booked = booking_entry["outcome"] == "booked"
        amounts = settlement_amounts(
            state, rnd["eur_usd_micro"],
            rnd["btc_usd_twap_cents"]) if booked else None
        entry = self._append({
            "kind": "settle",
            "action": ACTION_SETTLED if booked
            else ACTION_SETTLE_REFUSED,
            "forward_id": state["forward_id"],
            "booking_seq": booking_entry["seq"],
            "round_hash": booking_entry["round_hash"],
            "outcome": booking_entry["outcome"],
            "failures": list(booking_entry["failures"]),
            "stress_fired": stress_fired,
            "breaker_active": breaker_active, "now": now,
            "spot_micro": _readable_int(rnd, "eur_usd_micro"),
            "btc_usd_cents":
                _readable_int(rnd, "btc_usd_twap_cents"),
            "signed_at": _readable_int(rnd, "signed_at"),
            "maturity": state["maturity"],
            "spot_clamped_micro":
                amounts["spot_clamped_micro"] if amounts else None,
            "btc_clamped_cents":
                amounts["btc_clamped_cents"] if amounts else None,
            "spot_capped":
                amounts["spot_capped"] if amounts else None,
            "btc_capped":
                amounts["btc_capped"] if amounts else None,
            "locked_usd_microcents":
                amounts["locked_usd_microcents"]
                if amounts else None,
            "spot_proceeds_microcents":
                amounts["spot_proceeds_microcents"]
                if amounts else None,
            "pnl_usd_microcents":
                amounts["pnl_usd_microcents"] if amounts else None,
            "pnl_sats": amounts["pnl_sats"] if amounts else None,
            "hedger_payout_sats":
                amounts["hedger_payout_sats"] if amounts else None,
            "hp_payout_sats":
                amounts["hp_payout_sats"] if amounts else None,
            "total_collateral_sats":
                amounts["total_collateral_sats"]
                if amounts else None,
            "premium_sats": state["premium_sats"]})
        if booked:
            state["status"] = "settled"
            state["due"] = False
        return entry

    def _apply_roll(self, state, booking_entry, premium_sats,
                    pin_seq, stress_fired, breaker_active, now):
        rnd = booking_entry["round"]
        booked = booking_entry["outcome"] == "booked"
        successor_id = _successor_id(state["root_id"],
                                     state["generation"])
        spot = _readable_int(rnd, "eur_usd_micro")
        btc = _readable_int(rnd, "btc_usd_twap_cents")
        amounts = settlement_amounts(state, spot, btc) \
            if booked else None
        if booked:
            hedger_required, hp_required = \
                required_collateral_sats(
                    state["eur_notional_cents"], spot, btc)
        else:
            hedger_required = hp_required = None
        entry = self._append({
            "kind": "roll",
            "action": ACTION_ROLLED if booked
            else ACTION_ROLL_REFUSED,
            "forward_id": state["forward_id"],
            "successor_forward_id": successor_id,
            "root_id": state["root_id"],
            "generation_before": state["generation"],
            "generation_after": state["generation"] + 1
            if booked else state["generation"],
            "booking_seq": booking_entry["seq"],
            "round_hash": booking_entry["round_hash"],
            "outcome": booking_entry["outcome"],
            "failures": list(booking_entry["failures"]),
            "stress_fired": stress_fired,
            "breaker_active": breaker_active, "now": now,
            "spot_micro": spot, "btc_usd_cents": btc,
            "signed_at": _readable_int(rnd, "signed_at"),
            "maturity": state["maturity"],
            "spot_clamped_micro":
                amounts["spot_clamped_micro"] if amounts else None,
            "btc_clamped_cents":
                amounts["btc_clamped_cents"] if amounts else None,
            "spot_capped":
                amounts["spot_capped"] if amounts else None,
            "btc_capped":
                amounts["btc_capped"] if amounts else None,
            "pnl_sats": amounts["pnl_sats"] if amounts else None,
            "hedger_payout_sats":
                amounts["hedger_payout_sats"] if amounts else None,
            "hp_payout_sats":
                amounts["hp_payout_sats"] if amounts else None,
            "successor_strike_micro": spot if booked else None,
            "successor_inception_btc_usd_cents":
                btc if booked else None,
            "successor_premium_sats": premium_sats,
            "successor_hedger_required_sats": hedger_required,
            "successor_hp_required_sats": hp_required,
            "hedger_top_up_sats":
                max(0, hedger_required
                    - amounts["hedger_payout_sats"])
                if booked else None,
            "hedger_excess_sats":
                max(0, amounts["hedger_payout_sats"]
                    - hedger_required) if booked else None,
            "hp_top_up_sats":
                max(0, hp_required - amounts["hp_payout_sats"])
                if booked else None,
            "hp_excess_sats":
                max(0, amounts["hp_payout_sats"] - hp_required)
                if booked else None,
            "successor_pin_seq": pin_seq})
        if booked:
            state["status"] = "rolled"
            state["due"] = False
            self._forwards[successor_id] = {
                "forward_id": successor_id,
                "root_id": state["root_id"],
                "generation": state["generation"] + 1,
                "hedger_id": state["hedger_id"],
                "hp_id": state["hp_id"],
                "eur_notional_cents": state["eur_notional_cents"],
                "strike_micro": spot,
                "inception_btc_usd_cents": btc,
                "premium_sats": premium_sats,
                "tenor_days": None,
                "inception_at": rnd["signed_at"],
                "maturity": state["maturity"],
                "hedger_required_sats": hedger_required,
                "hp_required_sats": hp_required,
                "hedger_collateral_sats": hedger_required,
                "hp_collateral_sats": hp_required,
                "oracle_set_id": state["oracle_set_id"],
                "tier_pubkeys": copy.deepcopy(
                    state["tier_pubkeys"]),
                "status": "open", "due": False}
        return entry

    # -- guards / helpers ------------------------------------------------

    def _precheck_context(self, forward_id, rnd, stress_fired,
                          breaker_active, now, action):
        state = self._forwards.get(forward_id) \
            if isinstance(forward_id, str) else None
        if state is None:
            raise ForwardError(
                f"forward {forward_id!r} is not in this book; "
                f"open it before {action}")
        if state["status"] != "open":
            raise ForwardError(
                f"forward {forward_id!r} is {state['status']}, "
                f"not open; refusing to {action}")
        if not isinstance(stress_fired, bool) \
                or not isinstance(breaker_active, bool):
            raise ForwardError(
                "stress_fired/breaker_active must be booleans")
        if not _is_int(now) or now < 0:
            raise ForwardError(
                "now is not a non-negative integer")
        if not isinstance(rnd, dict):
            raise ForwardError(
                f"round is not an object ({type(rnd).__name__})")
        try:
            _canonical(rnd)
        except (TypeError, ValueError) as exc:
            raise ForwardError(
                f"round does not canonicalize as strict JSON: "
                f"{exc}") from exc
        return state

    def _book(self, state, rnd, purpose, stress_fired,
              breaker_active, now):
        try:
            result = self._booking.book(
                rnd, vault_id=state["forward_id"], purpose=purpose,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now)
        except booking.BookingError as exc:
            raise ForwardError(str(exc)) from exc
        # The stored booking entry is the exact artifact judged;
        # amounts derive from its round, never the caller's dict.
        return self._booking.entries[result.seq]

    def _pin_exists(self, forward_id):
        return any(entry["kind"] == "pin"
                   and entry["vault_id"] == forward_id
                   for entry in self._booking.entries)

    @staticmethod
    def _result(entry, booking_entry):
        return ForwardResult(
            action=entry["action"],
            forward_id=entry["forward_id"],
            successor_forward_id=entry.get(
                "successor_forward_id")
            if entry["outcome"] == "booked" else None,
            applied=entry["outcome"] == "booked",
            failures=tuple(booking_entry["failures"]),
            booking_seq=entry["booking_seq"],
            journal_seq=entry["seq"],
            due=entry.get("due_after", False)
            if entry["kind"] == "check" else False,
            pnl_sats=entry.get("pnl_sats"),
            hedger_payout_sats=entry.get("hedger_payout_sats"),
            hp_payout_sats=entry.get("hp_payout_sats"),
            entry=copy.deepcopy(entry))

    def _append(self, body):
        entry = {"seq": len(self._journal),
                 "prev_hash": self._journal[-1]["entry_hash"]
                 if self._journal else GENESIS_PREV_HASH,
                 **body}
        entry["entry_hash"] = _entry_hash(entry)
        self._journal.append(entry)
        return entry

    # -- serialization ---------------------------------------------------

    def to_dict(self):
        return {"version": FORWARDS_VERSION,
                "kind": FORWARDS_KIND,
                "booking": self._booking.to_dict(),
                "journal": copy.deepcopy(self._journal)}

    @classmethod
    def from_dict(cls, data):
        """Strict load (header): booking ledger re-judged by its
        own loader, journal replayed with every collateral,
        flag, payout and top-up recomputed from the consumed
        booked rounds, live pre-check conditions re-verified,
        and every ledger entry consumed exactly once in order.
        Anything a live book could not have produced raises
        ForwardError."""
        if not isinstance(data, dict) or set(data) != {
                "version", "kind", "booking", "journal"}:
            raise ForwardError(
                "book state is not the exact writer shape")
        if data["version"] != FORWARDS_VERSION \
                or isinstance(data["version"], bool) \
                or data["kind"] != FORWARDS_KIND:
            raise ForwardError("book version/kind mismatch")
        if not isinstance(data["journal"], list):
            raise ForwardError("book journal is not a list")
        try:
            ledger = booking.BookingLedger.from_dict(
                data["booking"])
        except booking.BookingError as exc:
            raise ForwardError(
                f"booking ledger does not load: {exc}") from exc
        book = cls()
        book._booking = ledger
        ledger_entries = ledger.entries
        next_ledger_seq = 0
        for raw in data["journal"]:
            next_ledger_seq = book._load_entry(
                raw, ledger_entries, next_ledger_seq)
        if next_ledger_seq != len(ledger_entries):
            raise ForwardError(
                "ledger entries not consumed by the journal "
                f"(seqs {list(range(next_ledger_seq, len(ledger_entries)))}): "
                "a pin or booking made by bypassing the book "
                "does not load")
        return book

    def _load_entry(self, raw, ledger_entries, next_ledger_seq):
        if not isinstance(raw, dict):
            raise ForwardError("journal entry is not an object")
        fields = _FIELDS.get(raw.get("kind"))
        if fields is None or set(raw) != fields:
            raise ForwardError(
                "journal entry kind/fields are not the writer's "
                f"({raw.get('kind')!r})")
        try:
            entry = json.loads(_canonical(raw))
        except (TypeError, ValueError) as exc:
            raise ForwardError(
                f"journal entry does not canonicalize: {exc}") \
                from exc
        if entry["seq"] != len(self._journal) \
                or isinstance(entry["seq"], bool):
            raise ForwardError(
                "journal seq breaks the chain order")
        expected_prev = self._journal[-1]["entry_hash"] \
            if self._journal else GENESIS_PREV_HASH
        if entry["prev_hash"] != expected_prev:
            raise ForwardError(
                "journal prev_hash breaks the chain")
        if entry["entry_hash"] != _entry_hash(entry):
            raise ForwardError(
                "journal entry_hash does not recompute")
        kind = entry["kind"]
        if kind == "open":
            rebuilt, next_ledger_seq = self._load_open(
                entry, ledger_entries, next_ledger_seq)
        else:
            rebuilt, next_ledger_seq = self._load_attempt(
                entry, ledger_entries, next_ledger_seq)
        if rebuilt != entry:
            raise ForwardError(
                "journal entry does not recompute from the "
                "consumed booked round and book state: the "
                "amount, strike, premium, collateral, flag or "
                "payout was forged or tampered with")
        return next_ledger_seq

    @staticmethod
    def _consume(ledger_entries, next_ledger_seq, label):
        if next_ledger_seq >= len(ledger_entries):
            raise ForwardError(
                f"stored entry consumes a {label} outside the "
                "ledger")
        return ledger_entries[next_ledger_seq], next_ledger_seq + 1

    def _load_open(self, entry, ledger_entries, next_ledger_seq):
        if not isinstance(entry["forward_id"], str) \
                or entry["forward_id"] in self._forwards:
            raise ForwardError(
                "stored open names an existing forward")
        terms = self._validate_open_terms(
            entry["forward_id"], entry["hedger_id"],
            entry["hp_id"], entry["eur_notional_cents"],
            entry["strike_micro"],
            entry["inception_btc_usd_cents"],
            entry["premium_sats"], entry["tenor_days"],
            entry["inception_at"],
            entry["hedger_collateral_sats"],
            entry["hp_collateral_sats"])
        pin, next_ledger_seq = self._consume(
            ledger_entries, next_ledger_seq, "pin")
        if pin["kind"] != "pin" \
                or pin["vault_id"] != entry["forward_id"] \
                or pin["currency"] != PAIR_LABEL \
                or pin["oracle_set_id"] != entry["oracle_set_id"] \
                or pin["tier_pubkeys"] != entry["tier_pubkeys"] \
                or entry["booking_pin_seq"] != pin["seq"]:
            raise ForwardError(
                "stored open does not consume exactly the next "
                "ledger pin with its recorded oracle terms")
        rebuilt = self._apply_open(terms, pin["oracle_set_id"],
                                   pin["tier_pubkeys"],
                                   pin["seq"])
        return rebuilt, next_ledger_seq

    def _load_attempt(self, entry, ledger_entries,
                      next_ledger_seq):
        kind = entry["kind"]
        state = self._forwards.get(entry["forward_id"]) \
            if isinstance(entry["forward_id"], str) else None
        if state is None or state["status"] != "open":
            raise ForwardError(
                "stored attempt names a forward that was not "
                "open at attempt time")
        if not isinstance(entry["stress_fired"], bool) \
                or not isinstance(entry["breaker_active"], bool) \
                or not _is_int(entry["now"]) or entry["now"] < 0:
            raise ForwardError(
                "stored attempt context is malformed")
        purpose = "roll_check" if kind == "check" else "settlement"
        booked, next_ledger_seq = self._consume(
            ledger_entries, next_ledger_seq, "booking")
        if booked["kind"] != "booking" \
                or booked["vault_id"] != entry["forward_id"] \
                or booked["purpose"] != purpose \
                or booked["stress_fired"] != entry["stress_fired"] \
                or booked["breaker_active"] \
                != entry["breaker_active"] \
                or booked["booked_at"] != entry["now"] \
                or entry["booking_seq"] != booked["seq"] \
                or entry["round_hash"] != booked["round_hash"]:
            raise ForwardError(
                "stored attempt does not consume exactly the "
                "next ledger booking with its recorded context")
        # Live pre-check conditions must have held (header): a
        # stored entry a live book would have refused before
        # booking is forged, whatever its outcome label says.
        rnd = booked["round"]
        spot = _readable_int(rnd, "eur_usd_micro")
        signed_at = _readable_int(rnd, "signed_at")
        if kind == "settle" and signed_at is not None \
                and signed_at < state["maturity"]:
            raise ForwardError(
                "stored settlement was signed before maturity; "
                "a live book refuses it before booking")
        if kind == "roll":
            self._require_premium(entry["successor_premium_sats"])
            if signed_at is not None \
                    and signed_at >= state["maturity"]:
                raise ForwardError(
                    "stored roll was signed at/after maturity; "
                    "a live book refuses it before booking")
            if spot is not None and not _trigger_due(
                    state["strike_micro"], spot):
                raise ForwardError(
                    "stored roll spot is inside +-30% of the "
                    "strike; a live book refuses it before "
                    "booking")
            successor_id = _successor_id(state["root_id"],
                                         state["generation"])
            if successor_id in self._forwards:
                raise ForwardError(
                    "stored roll successor already existed; a "
                    "live book refuses it before booking")
        if kind == "check":
            rebuilt = self._apply_check(
                state, booked, entry["stress_fired"],
                entry["breaker_active"], entry["now"])
        elif kind == "settle":
            rebuilt = self._apply_settle(
                state, booked, entry["stress_fired"],
                entry["breaker_active"], entry["now"])
        else:
            pin_seq = None
            if booked["outcome"] == "booked":
                pin, next_ledger_seq = self._consume(
                    ledger_entries, next_ledger_seq, "pin")
                successor_id = _successor_id(
                    state["root_id"], state["generation"])
                if pin["kind"] != "pin" \
                        or pin["vault_id"] != successor_id \
                        or pin["currency"] != PAIR_LABEL \
                        or pin["oracle_set_id"] \
                        != state["oracle_set_id"] \
                        or pin["tier_pubkeys"] \
                        != state["tier_pubkeys"] \
                        or entry["successor_pin_seq"] != pin["seq"]:
                    raise ForwardError(
                        "stored roll does not consume exactly "
                        "the next ledger pin for its successor "
                        "with the inherited oracle terms")
                pin_seq = pin["seq"]
            rebuilt = self._apply_roll(
                state, booked, entry["successor_premium_sats"],
                pin_seq, entry["stress_fired"],
                entry["breaker_active"], entry["now"])
        return rebuilt, next_ledger_seq
