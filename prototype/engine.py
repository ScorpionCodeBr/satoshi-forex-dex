# SFD Phase 2 emulated mint/redeem engine (booking wiring).
#
# Why this module exists. booking.BookingLedger can judge and
# record a signed v2 round against a pinned vault -- stress tier
# during a breaker, mint pause, round replay, single-use mint and
# settlement -- but booking a round moved no coins, issued no
# SATX and paid nobody: the verdict had no engine behind it.
# This engine is that wiring, emulated in one process under the
# only-us-and-code rule: it owns one BookingLedger plus its own
# hash-chained journal, and a state transition happens if and
# only if the booking for it booked. A rejected attempt (normal
# tier during a breaker, mint during the pause, replayed round)
# changes no balance and issues nothing; the booking entry stays
# as the audit evidence, exactly as booking.py designed it.
#
# The transitions, priced by the booked round and nothing else:
# - open_vault pins the vault's oracle set in the booking ledger
#   and records the terms (currency, mint size, user/HP keys) in
#   the journal. Terms never change under a live engine.
# - mint books purpose "mint"; on booked, P0 is the round's
#   attested price for the currency (BTC/USD TWAP, or the derived
#   BTC/EUR cross), collateral per side is lifecycle's
#   floor(mint * 1e8 / P0), the 0.10% mint fee is recorded, and
#   mint_cents of SATX supply is issued to the user.
# - redeem books purpose "settlement"; on booked, the payout is
#   the nearest CET on the 301-step grid (lifecycle.cet_for_price,
#   the split a DLC would enforce, not the exact-price split),
#   or -- strictly above the cap -- tail outcome 302, exactly
#   the cap split (lifecycle tails: out of band used to mean no
#   CET on L1 and a refund cliff; above the cap redeem was
#   simply impossible here). The 0.10% redeem fee comes off the
#   user's leg either way, the supply is burned, and user/HP
#   are credited in sats. Below the floor redeem still refuses
#   by name: gap_settle is that exit (whole vault, no redeem
#   fee, the insurance obligation derived from it), now backed
#   on L1 by tail 301 instead of ledger policy alone. A roll
#   from either tail is refused: a tail carries no real price
#   to reopen at, so the vault settles and a fresh one mints.
# - gap_settle books purpose "settlement" when the attested
#   price is strictly below the class CET floor (0.5x P0 at
#   2x, the P0/3 step-0 price at 1.5x, so
#   no grid CET can pay the peg; tail 301 enforces this
#   split on L1): the vault closes,
#   the whole collateral (both sides) is credited to the
#   user side, the HP side gets 0, the supply is burned
#   and no redeem fee is charged (DECISIONS.md section 19).
#   The peg shortfall this creates is the insurance
#   keeper's derived obligation, never a caller assertion.
# - roll_check books purpose "roll_check" and records the price
#   and whether a roll is due (+-30% trigger or maturity); it
#   moves nothing.
# - roll executes the roll, mirroring lifecycle.roll (WP6): it
#   books purpose "settlement" against the old vault (the old
#   vault settles once, so single-use is exactly right), and on
#   booked the old vault closes at the nearest CET split and a
#   successor vault -- same currency, mint size, parties and
#   pinned oracle set, new caller-chosen id -- reopens at the
#   attested price with floor(mint * 1e8 / P1) collateral per
#   side and a fresh 7-day maturity. Each side's CET share
#   funds its new side: the shortfall is that side's top-up
#   (the HP top-up WP6 verifies on chain), the surplus is
#   excess credited back to that side, so old total + top-ups
#   = new total + excesses exactly and no satoshi appears or
#   vanishes silently. Supply is unchanged (continuation, no
#   burn/reissue). A roll does not re-charge the redeem+mint
#   legs (DECISIONS.md section 5): both would-be fees are
#   recorded for scale and neither is charged here; the
#   1 bp protocol roll fee is charged/routed by the
#   insurance keeper, and this top-up math uses the gross
#   CET shares, matching WP6.
#   During a breaker a roll follows the settlement rule
#   (stress tier required); it issues no new supply, so the
#   mint pause is not applied to the reopening leg -- recorded
#   here as the emulation's policy, not a whitepaper quote.
#
# Pre-checks run BEFORE booking, so a round is never burned
# by an attempt the engine could not apply: settling,
# roll-checking or rolling a vault that is not minted-and-open
# raises EngineError and books nothing (booking alone would
# happily book a settlement for an unminted vault -- single-use
# is not state), minting a vault that is not unminted likewise
# raises and books nothing (a roll successor is minted-and-open
# by continuation, but its own mint single-use is unconsumed, so
# booking alone would happily issue its supply a second time),
# a settlement price outside the class CET grid
# of P0 raises and books nothing on redeem/roll
# (gap_settle is the below-floor path; at or above the floor
# it likewise raises and books nothing, leaving redeem/roll
# available), leaving the round
# presentable again if the price returns into range within
# freshness, and a roll that is not due (+-30% trigger or
# maturity), names an existing successor id, or would reopen
# with zero collateral likewise raises and books nothing.
# Everything the booking rule itself judges -- tier, breaker,
# pause, replay, single-use -- is left to the booking, so those
# refusals ARE recorded.
#
# SATBRL (Phase 2, WHITEPAPER.md section 3.5): open_vault also
# accepts currency "BRL". The booking pin currency is a
# free-form name ("SATBRL"); lifecycle.CURRENCIES and the Rust
# terms currency set were widened to BRL on 2026-12-17 (tag
# 0x42), so a lifecycle ledger record can carry BRL too, priced
# off the same leg the same way. The leg binds to the exact
# midpoint of the PTAX buy/sell sides (DECISIONS.md section
# 20; a legacy single-micro leg refuses before booking). A
# live PTAX/spot feed and a Signet SATBRL vault remain pending. A BRL vault prices every
# transition off the booked round's "brl_leg" through
# brl_leg.select_price_cents, never mixing the two section 3.5
# prices (PTAX fixes the amount owed; a live quote moves the
# money): mint and redeem execute at the live spot median
# (mint_redeem_btc_brl_cents, so a mint's P0 is the live price),
# while gap_settle and roll bind to the PTAX-derived
# settlement price (settlement_btc_brl_cents) -- for a roll,
# both the closing CET split and the successor's reopening
# collateral/P0 -- and roll_check records and judges roll-due
# on that same settlement price, the price a roll would bind
# to. A BRL transition whose round carries no brl_leg, or a
# malformed leg / non-positive price, raises EngineError
# BEFORE booking (round not burned, no journal entry), the
# same pre-booking discipline as the CET-range check; the
# CET-range, below-floor and roll-due pre-checks read the
# same per-transition price the apply step will use. Journal
# entry shapes are unchanged: p0_cents/p1_cents/price_cents
# carry the selected price. USD/EUR pricing is untouched.
#
# The journal is self-contained evidence like the booking
# ledger: every applied transition stores the booking seq and
# round hash it consumed, and from_dict re-derives the booking
# ledger (which re-judges every round), replays the journal
# recomputing every amount from the consumed round's price and
# the pinned terms, and requires every booked booking entry to
# be consumed by exactly one journal entry -- a booking made by
# bypassing the engine, a forged payout, or a flipped outcome
# fails to load even with both hash chains recomputed.
#
# Leverage classes (DECISIONS.md section 21, B10): open_vault
# takes leverage_class="2x" (default) or "1.5x" and the journal
# open always records it; a legacy journal whose open carries
# no class loads as 2x and is rebuilt in its legacy shape, so
# old hash chains still recompute. C (collateral_sats_per_side)
# is the user side in both classes: 2x total 2C on the legacy
# [0.5x, 2.0x] grid, 1.5x HP 2C / total 3C on the [P0/3, 2.0x]
# grid (lifecycle.py owns the math). Mint total, redeem/roll
# CET, the below-floor gap test and roll top-ups all read the
# pinned class -- a roll successor keeps it, its HP leg topping
# up against 2C_new at 1.5x and the user against C_new -- and
# replay recomputes every amount from the class in the open, so
# a journal tampered in class or total does not load. Fees stay
# on C (notional). Terms still never change: re-opening one id
# in the other class refuses.
#
# Honest limits. Emulation in one process: balances are ledger
# numbers, no CET is completed, no transaction is built or
# broadcast, and the booking rule remains policy for honest
# keepers, not an L1 lock (five colluding oracles can still
# spend the normal grid during a breaker). One keeper, no
# consensus or persistence discipline (to_dict/from_dict is the
# serialization boundary). Fees accrue to a recorded fee balance
# with no recipient split (the LP/HP split is an open Phase 2
# decision, as lifecycle.py already states); the protocol
# roll fee (DECISIONS.md section 5) is the insurance
# keeper's charge, not this engine's. Top-ups and
# excesses are ledger numbers: no party is proven to have paid
# a top-up, and no CET/roll transaction is built (WP6's on-chain
# roll is the Phase 1 path). Forwards and the AMM are not here.
# Signet/test design only: no mainnet, no token, no real funds.

import copy
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import booking  # noqa: E402
import brl_leg  # noqa: E402
import lifecycle  # noqa: E402

# Currencies this engine emulates: exactly the lifecycle set
# (USD/EUR/BRL since the 2026-12-17 widening, header).
ENGINE_CURRENCIES = frozenset(lifecycle.CURRENCIES)

ENGINE_VERSION = 1
ENGINE_KIND = "sfd_engine"
GENESIS_PREV_HASH = "0" * 64
_ENTRY_DOMAIN = b"sfd-engine-v1\n"

_OPEN_FIELDS = {"seq", "prev_hash", "kind", "vault_id", "currency",
                "mint_cents", "user_pubkey", "hp_pubkey",
                "leverage_class", "booking_pin_seq", "entry_hash"}
# Pre-B10 opens carry no class: they are 2x by construction and
# replay rebuilds them in exactly this shape (header).
_OPEN_FIELDS_LEGACY = _OPEN_FIELDS - {"leverage_class"}
# Grid v2 opens (DECISIONS.md section 39) name their version;
# v1 opens keep the exact shapes above (absent = v1).
_OPEN_FIELDS_V2 = _OPEN_FIELDS | {"grid_version"}
_MINT_FIELDS = {"seq", "prev_hash", "kind", "vault_id",
                "booking_seq", "round_hash", "p0_cents",
                "collateral_sats_per_side", "total_sats",
                "mint_fee_sats", "issued_cents", "created_at",
                "maturity", "entry_hash"}
_REDEEM_FIELDS = {"seq", "prev_hash", "kind", "vault_id",
                  "booking_seq", "round_hash", "p1_cents",
                  "cet_step", "cet_price_cents", "user_sats",
                  "hp_sats", "redeem_fee_sats", "user_net_sats",
                  "burned_cents", "entry_hash"}
_ROLL_CHECK_FIELDS = {"seq", "prev_hash", "kind", "vault_id",
                      "booking_seq", "round_hash", "price_cents",
                      "roll_due", "entry_hash"}
_GAP_SETTLEMENT_FIELDS = {"seq", "prev_hash", "kind",
                          "vault_id", "booking_seq",
                          "round_hash", "p0_cents",
                          "p1_cents", "total_sats",
                          "user_sats", "hp_sats",
                          "burned_cents", "entry_hash"}
_ROLL_FIELDS = {"seq", "prev_hash", "kind", "vault_id",
                "successor_vault_id", "booking_seq", "round_hash",
                "p1_cents", "cet_step", "cet_price_cents",
                "user_sats", "hp_sats",
                "new_collateral_sats_per_side", "new_total_sats",
                "user_top_up_sats", "user_excess_sats",
                "hp_top_up_sats", "hp_excess_sats",
                "would_be_redeem_fee_sats",
                "would_be_mint_fee_sats", "created_at",
                "maturity", "successor_pin_seq", "entry_hash"}
_FIELDS = {"open": _OPEN_FIELDS, "mint": _MINT_FIELDS,
           "redeem": _REDEEM_FIELDS,
           "gap_settlement": _GAP_SETTLEMENT_FIELDS,
           "roll_check": _ROLL_CHECK_FIELDS,
           "roll": _ROLL_FIELDS}
# Journal kind -> booking purpose it must consume. A roll
# consumes the old vault's single settlement booking.
_PURPOSE = {"mint": "mint", "redeem": "settlement",
            "gap_settlement": "settlement",
            "roll_check": "roll_check", "roll": "settlement"}


class EngineError(Exception):
    """Caller error or unloadable engine state (never a booking
    verdict: a well-formed attempt the booking rule refuses is
    returned as a rejected EngineResult, not raised)."""


@dataclass(frozen=True)
class EngineResult:
    """Outcome of one attempted transition."""

    applied: bool
    failures: tuple
    booking_seq: int
    journal_seq: int | None   # None when nothing was applied
    entry: dict | None        # journal entry when applied


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_ENTRY_DOMAIN + _canonical(body)).hexdigest()


def _class_of(state):
    return state.get("leverage_class", "2x")


def _grid_of(state):
    return state.get("grid_version", 1)


def _is_positive_int(value):
    return isinstance(value, int) \
        and not isinstance(value, bool) and value > 0


def _price_cents(currency, rnd, purpose):
    # USD settles on the attested BTC/USD TWAP; EUR on the derived
    # BTC/EUR cross (whitepaper section 3.4), as in lifecycle.py.
    # BRL selects per transition purpose from the round's
    # brl_leg (header): "mint"/"redeem" the live spot median,
    # "settlement"/"roll" the PTAX-derived fix. A missing or
    # malformed leg raises EngineError; callers run this before
    # booking so the round is not burned.
    if currency == "USD":
        return rnd["btc_usd_twap_cents"]
    if currency == "EUR":
        return rnd["btc_eur_derived_cents"]
    leg = rnd.get("brl_leg") if isinstance(rnd, dict) else None
    try:
        price = brl_leg.select_price_cents(leg, purpose)
    except (ValueError, KeyError, TypeError) as exc:
        raise EngineError(
            "BRL transition round carries no usable brl_leg "
            f"({exc}); refusing before booking so the round is "
            "not burned") from exc
    if not _is_positive_int(price) or not _is_positive_int(
            leg.get("settlement_btc_brl_cents")) \
            or not _is_positive_int(
                leg.get("mint_redeem_btc_brl_cents")):
        raise EngineError(
            "brl_leg prices are not positive integers; refusing "
            "before booking so the round is not burned")
    return price


def _presented_price(state, rnd, purpose):
    # Pre-booking price read. USD/EUR: a malformed round has no
    # readable price (None) and is left to the booking judge,
    # which records the refusal. BRL: a missing/malformed leg
    # raises EngineError here, before booking (header).
    if state["currency"] == "BRL":
        return _price_cents("BRL", rnd, purpose)
    if not isinstance(rnd, dict):
        return None
    price = rnd.get("btc_usd_twap_cents"
                    if state["currency"] == "USD"
                    else "btc_eur_derived_cents")
    if not isinstance(price, int) or isinstance(price, bool):
        return None
    return price


class Engine:
    """Emulated mint/redeem engine over one booking ledger."""

    def __init__(self):
        self._booking = booking.BookingLedger()
        self._journal = []
        self._vaults = {}   # vault_id -> state dict
        self._supply = {}   # currency -> issued cents outstanding
        self._fees_sats = 0

    @property
    def booking_ledger(self):
        return self._booking

    @property
    def journal(self):
        return copy.deepcopy(self._journal)

    def vault(self, vault_id):
        state = self._vaults.get(vault_id)
        return copy.deepcopy(state) if state is not None else None

    def supply_cents(self, currency):
        return self._supply.get(currency, 0)

    @property
    def fees_sats(self):
        return self._fees_sats

    # -- opening -----------------------------------------------------

    def open_vault(self, vault_id, *, currency, mint_cents,
                   user_pubkey, hp_pubkey, oracle_set_id,
                   tier_pubkeys, leverage_class="2x",
                   grid_version=1):
        """Pin terms + oracle set; returns the journal entry.
        Identical re-open is idempotent; different terms refuse."""
        if currency not in ENGINE_CURRENCIES:
            raise EngineError(
                f"currency {currency!r} is not one of "
                f"{sorted(ENGINE_CURRENCIES)}")
        if not isinstance(mint_cents, int) \
                or isinstance(mint_cents, bool) or mint_cents <= 0:
            raise EngineError("mint_cents is not a positive integer")
        try:
            lifecycle.require_leverage_class(leverage_class)
            lifecycle.require_grid_version(grid_version)
        except lifecycle.LifecycleError as exc:
            raise EngineError(str(exc)) from exc
        try:
            lifecycle._check_party_keys(user_pubkey, hp_pubkey)
        except (lifecycle.LifecycleError, TypeError) as exc:
            raise EngineError(str(exc)) from exc
        terms = {"currency": currency, "mint_cents": mint_cents,
                 "user_pubkey": user_pubkey.hex(),
                 "hp_pubkey": hp_pubkey.hex(),
                 "leverage_class": leverage_class}
        if grid_version == 2:
            terms["grid_version"] = 2
        existing = self._vaults.get(vault_id)
        if existing is not None:
            if all(existing[k] == v for k, v in terms.items()) \
                    and _grid_of(existing) == grid_version:
                # Booking pin re-check: identical oracle terms are
                # idempotent there too, different ones refuse.
                try:
                    self._booking.pin_vault(
                        vault_id, f"SAT{currency}", oracle_set_id,
                        tier_pubkeys)
                except booking.BookingError as exc:
                    raise EngineError(str(exc)) from exc
                return copy.deepcopy(existing["open_entry"])
            raise EngineError(
                f"vault {vault_id!r} is already open with different "
                "terms; terms do not change under a live engine")
        try:
            pin_seq = self._booking.pin_vault(
                vault_id, f"SAT{currency}", oracle_set_id,
                tier_pubkeys)
        except booking.BookingError as exc:
            raise EngineError(str(exc)) from exc
        entry = self._append({"kind": "open", "vault_id": vault_id,
                              **terms, "booking_pin_seq": pin_seq})
        self._vaults[vault_id] = {
            **terms, "grid_version": grid_version,
            "status": "unminted", "open_entry": entry,
            "p0_cents": None, "collateral_sats_per_side": None,
            "total_sats": None, "created_at": None,
            "maturity": None, "user_sats": 0, "hp_sats": 0}
        return copy.deepcopy(entry)

    # -- transitions ---------------------------------------------------

    def mint(self, vault_id, rnd, *, stress_fired, breaker_active,
             now):
        """Book a mint round; issue supply iff it books."""
        state = self._require_vault(vault_id)
        if state["status"] != "unminted":
            # Header: a roll successor's mint single-use is
            # unconsumed, so state, not booking, must refuse a
            # second issuance -- before booking, round unburned.
            raise EngineError(
                f"vault {vault_id!r} is {state['status']}, not "
                "unminted; refusing to mint and booking nothing "
                "(the round is not burned)")
        # Same pre-booking discipline as the CET range check: a
        # mint whose collateral rounds to 0 sats must not burn
        # its single booking on an issuance the engine refuses.
        # For BRL this also raises on a missing/malformed leg,
        # priced at the live mint price P0 will bind to.
        price = _presented_price(state, rnd, "mint")
        if price is not None:
            if price > 0 \
                    and lifecycle.collateral_sats(
                        price, state["mint_cents"]) == 0:
                raise EngineError(
                    "collateral rounds to 0 sats; mint too small -- "
                    "refusing before booking so the round is not "
                    "burned")
        result = self._book(vault_id, rnd, purpose="mint",
                            stress_fired=stress_fired,
                            breaker_active=breaker_active, now=now)
        if not result.booked:
            return EngineResult(False, result.failures, result.seq,
                                None, None)
        entry = self._apply_mint(state, vault_id, result, rnd, now)
        return EngineResult(True, (), result.seq, entry["seq"],
                            copy.deepcopy(entry))

    def redeem(self, vault_id, rnd, *, stress_fired, breaker_active,
               now):
        """Book a settlement round; pay the CET split iff it books."""
        state = self._require_open(vault_id, "redeem")
        self._require_cet_in_range(state, rnd, "redeem")
        result = self._book(vault_id, rnd, purpose="settlement",
                            stress_fired=stress_fired,
                            breaker_active=breaker_active, now=now)
        if not result.booked:
            return EngineResult(False, result.failures, result.seq,
                                None, None)
        entry = self._apply_redeem(state, vault_id, result, rnd)
        return EngineResult(True, (), result.seq, entry["seq"],
                            copy.deepcopy(entry))

    def gap_settle(self, vault_id, rnd, *, stress_fired,
                   breaker_active, now):
        """Book a settlement round below the CET floor; close
        the vault crediting the whole collateral to the user
        side iff it books (header, DECISIONS.md section 19).
        At or above the floor this refuses before booking --
        redeem/roll are the in-range paths -- so the round
        and the settlement single-use are not burned."""
        state = self._require_open(vault_id, "gap-settle")
        self._require_below_cet_floor(state, rnd)
        result = self._book(vault_id, rnd, purpose="settlement",
                            stress_fired=stress_fired,
                            breaker_active=breaker_active, now=now)
        if not result.booked:
            return EngineResult(False, result.failures, result.seq,
                                None, None)
        entry = self._apply_gap_settlement(state, vault_id,
                                           result, rnd)
        return EngineResult(True, (), result.seq, entry["seq"],
                            copy.deepcopy(entry))

    def roll_check(self, vault_id, rnd, *, stress_fired,
                   breaker_active, now):
        """Book a roll-check round; record price + due iff it books."""
        state = self._require_open(vault_id, "roll-check")
        # BRL: refuse a leg-less round before booking; the
        # recorded/judged price is the settlement price.
        _presented_price(state, rnd, "roll")
        result = self._book(vault_id, rnd, purpose="roll_check",
                            stress_fired=stress_fired,
                            breaker_active=breaker_active, now=now)
        if not result.booked:
            return EngineResult(False, result.failures, result.seq,
                                None, None)
        entry = self._apply_roll_check(state, vault_id, result, rnd)
        return EngineResult(True, (), result.seq, entry["seq"],
                            copy.deepcopy(entry))

    def roll(self, vault_id, successor_vault_id, rnd, *,
             stress_fired, breaker_active, now):
        """Book a settlement round; close + reopen iff it books.

        The successor inherits currency, mint size, parties and
        the pinned oracle set. A rejected booking changes
        nothing and creates no successor (its pin is only made
        once the roll applies)."""
        state = self._require_open(vault_id, "roll")
        if not isinstance(successor_vault_id, str) \
                or not successor_vault_id \
                or successor_vault_id == vault_id \
                or successor_vault_id in self._vaults:
            raise EngineError(
                f"successor vault {successor_vault_id!r} is not a "
                "fresh vault id; refusing before booking so the "
                "round is not burned")
        pin = self._pin_for(vault_id)
        stray = self._pin_for(successor_vault_id)
        if stray is not None and (
                stray["currency"] != pin["currency"]
                or stray["oracle_set_id"] != pin["oracle_set_id"]
                or stray["tier_pubkeys"] != pin["tier_pubkeys"]):
            raise EngineError(
                f"successor vault {successor_vault_id!r} is "
                "already pinned to different oracle terms; "
                "refusing before booking")
        self._require_cet_in_range(state, rnd, "roll")
        self._require_roll_due(state, rnd)
        result = self._book(vault_id, rnd, purpose="settlement",
                            stress_fired=stress_fired,
                            breaker_active=breaker_active, now=now)
        if not result.booked:
            return EngineResult(False, result.failures, result.seq,
                                None, None)
        # Pin the successor only now: a refused roll leaves no
        # successor pin behind. Pre-checked above, so this
        # cannot conflict under a single keeper.
        try:
            pin_seq = self._booking.pin_vault(
                successor_vault_id, pin["currency"],
                pin["oracle_set_id"],
                {t: bytes.fromhex(k)
                 for t, k in pin["tier_pubkeys"].items()})
        except booking.BookingError as exc:
            raise EngineError(str(exc)) from exc
        entry = self._apply_roll(state, vault_id,
                                 successor_vault_id, result, rnd,
                                 now, pin_seq)
        return EngineResult(True, (), result.seq, entry["seq"],
                            copy.deepcopy(entry))

    # -- application (shared by live path and replay) ----------------

    def _apply_mint(self, state, vault_id, booked, rnd, now):
        p0 = _price_cents(state["currency"], rnd, "mint")
        coll = lifecycle.collateral_sats(p0, state["mint_cents"])
        if coll == 0:
            raise EngineError(
                "collateral rounds to 0 sats; mint too small")
        fee = lifecycle.fee_sats(coll, lifecycle.MINT_FEE_BPS)
        total = lifecycle.total_collateral_sats(coll, _class_of(state))
        entry = self._append({
            "kind": "mint", "vault_id": vault_id,
            "booking_seq": booked.seq, "round_hash": booked.round_hash,
            "p0_cents": p0, "collateral_sats_per_side": coll,
            "total_sats": total, "mint_fee_sats": fee,
            "issued_cents": state["mint_cents"], "created_at": now,
            "maturity": now + lifecycle.MATURITY_SECONDS})
        state.update(status="open", p0_cents=p0,
                     collateral_sats_per_side=coll,
                     total_sats=total, created_at=now,
                     maturity=entry["maturity"])
        self._supply[state["currency"]] = \
            self.supply_cents(state["currency"]) + state["mint_cents"]
        self._fees_sats += fee
        return entry

    def _apply_redeem(self, state, vault_id, booked, rnd):
        p1 = _price_cents(state["currency"], rnd, "redeem")
        cet = lifecycle.cet_for_price(state["p0_cents"],
                                      state["mint_cents"],
                                      state["total_sats"], p1,
                                      _class_of(state), _grid_of(state))
        if cet is None:
            # Above the cap: tail 302, exactly the cap split,
            # journaled cet_step=302 so replay recomputes it
            # through this same path. Below the floor (or a
            # non-price): gap_settle is the exit, never a redeem
            # that would charge the fee and skip the derived
            # insurance obligation.
            if not _is_positive_int(p1) or p1 <= \
                    lifecycle.cet_cap_price_cents(
                        state["p0_cents"], _class_of(state)):
                raise EngineError(
                    "settlement price below the CET floor; redeem "
                    "refused -- gap_settle (tail outcome 301, "
                    "whole vault, no redeem fee) is that exit")
            cet = lifecycle.cet_payout(
                state["p0_cents"], state["mint_cents"],
                state["total_sats"],
                lifecycle.TAIL_ABOVE_CAP_STEP, _class_of(state),
                _grid_of(state))
        # Single fee rule (lifecycle.redeem_fee_for_outcome):
        # grid and 302 pay 10 bp here; 301 never reaches redeem
        # (gap_settle above, fee waived there and in lifecycle).
        _fee_bps, fee = lifecycle.redeem_fee_for_outcome(
            cet["step"], cet["user_sats"])
        entry = self._append({
            "kind": "redeem", "vault_id": vault_id,
            "booking_seq": booked.seq, "round_hash": booked.round_hash,
            "p1_cents": p1, "cet_step": cet["step"],
            "cet_price_cents": cet["price_cents"],
            "user_sats": cet["user_sats"], "hp_sats": cet["hp_sats"],
            "redeem_fee_sats": fee,
            "user_net_sats": cet["user_sats"] - fee,
            "burned_cents": state["mint_cents"]})
        state.update(status="settled",
                     user_sats=state["user_sats"] + entry["user_net_sats"],
                     hp_sats=state["hp_sats"] + cet["hp_sats"])
        self._supply[state["currency"]] -= state["mint_cents"]
        self._fees_sats += fee
        return entry

    def _apply_gap_settlement(self, state, vault_id, booked,
                              rnd):
        p1 = _price_cents(state["currency"], rnd, "settlement")
        if not _is_positive_int(p1) \
                or not lifecycle.below_cet_floor(
                    state["p0_cents"], p1, _class_of(state)):
            raise EngineError(
                "gap settlement price is not strictly below "
                f"the CET floor "
                f"[{lifecycle.cet_floor_label(_class_of(state))}]; "
                "no gap exists for this round")
        # The ledger split below IS tail outcome 301's split
        # (whole vault / 0): the journal shape stays the legacy
        # gap record -- old journals replay unchanged and the
        # insurance obligation keys on it -- but it is no longer
        # ledger policy without an L1 transaction behind it.
        entry = self._append({
            "kind": "gap_settlement", "vault_id": vault_id,
            "booking_seq": booked.seq,
            "round_hash": booked.round_hash,
            "p0_cents": state["p0_cents"], "p1_cents": p1,
            "total_sats": state["total_sats"],
            "user_sats": state["total_sats"], "hp_sats": 0,
            "burned_cents": state["mint_cents"]})
        state.update(
            status="gap_settled",
            user_sats=state["user_sats"] + state["total_sats"])
        self._supply[state["currency"]] -= state["mint_cents"]
        return entry

    def _apply_roll_check(self, state, vault_id, booked, rnd):
        price = _price_cents(state["currency"], rnd, "roll")
        return self._append({
            "kind": "roll_check", "vault_id": vault_id,
            "booking_seq": booked.seq, "round_hash": booked.round_hash,
            "price_cents": price,
            "roll_due": lifecycle.roll_due(
                state["p0_cents"], price, rnd["signed_at"],
                state["maturity"])})

    def _apply_roll(self, state, vault_id, successor_vault_id,
                    booked, rnd, now, pin_seq):
        p1 = _price_cents(state["currency"], rnd, "roll")
        if not lifecycle.roll_due(state["p0_cents"], p1,
                                  rnd["signed_at"],
                                  state["maturity"]):
            raise EngineError(
                "roll not due: attested price is within +-30% of "
                "P0 and the vault has not matured")
        cet = lifecycle.cet_for_price(state["p0_cents"],
                                      state["mint_cents"],
                                      state["total_sats"], p1,
                                      _class_of(state), _grid_of(state))
        if cet is None:
            raise EngineError(
                "settlement price outside the CET grid; a roll "
                "from a tail outcome is refused (the tail "
                "carries no real reopening price) -- settle the "
                "tail instead")
        new_coll = lifecycle.collateral_sats(p1, state["mint_cents"])
        new_hp = lifecycle.hp_collateral_sats(new_coll,
                                              _class_of(state))
        new_total = lifecycle.total_collateral_sats(
            new_coll, _class_of(state))
        if new_coll == 0:
            raise EngineError(
                "new collateral rounds to 0 sats; mint too small "
                "to reopen")
        entry = self._append({
            "kind": "roll", "vault_id": vault_id,
            "successor_vault_id": successor_vault_id,
            "booking_seq": booked.seq, "round_hash": booked.round_hash,
            "p1_cents": p1, "cet_step": cet["step"],
            "cet_price_cents": cet["price_cents"],
            "user_sats": cet["user_sats"], "hp_sats": cet["hp_sats"],
            "new_collateral_sats_per_side": new_coll,
            "new_total_sats": new_total,
            "user_top_up_sats": max(0, new_coll - cet["user_sats"]),
            "user_excess_sats": max(0, cet["user_sats"] - new_coll),
            # HP leg against its class side: C_new at 2x,
            # 2C_new at 1.5x (header).
            "hp_top_up_sats": max(0, new_hp - cet["hp_sats"]),
            "hp_excess_sats": max(0, cet["hp_sats"] - new_hp),
            # Would-be legs only: charging them is the open
            # Phase 2 roll-fee decision, not taken here.
            "would_be_redeem_fee_sats": lifecycle.fee_sats(
                cet["user_sats"], lifecycle.REDEEM_FEE_BPS),
            "would_be_mint_fee_sats": lifecycle.fee_sats(
                new_coll, lifecycle.MINT_FEE_BPS),
            "created_at": now,
            "maturity": now + lifecycle.MATURITY_SECONDS,
            "successor_pin_seq": pin_seq})
        state.update(
            status="rolled", rolled_into=successor_vault_id,
            user_sats=state["user_sats"] + entry["user_excess_sats"],
            hp_sats=state["hp_sats"] + entry["hp_excess_sats"])
        self._vaults[successor_vault_id] = {
            "currency": state["currency"],
            "mint_cents": state["mint_cents"],
            "user_pubkey": state["user_pubkey"],
            "hp_pubkey": state["hp_pubkey"],
            "leverage_class": _class_of(state),
            "grid_version": _grid_of(state),
            "status": "open", "open_entry": entry,
            "rolled_from": vault_id,
            "p0_cents": p1, "collateral_sats_per_side": new_coll,
            "total_sats": new_total, "created_at": now,
            "maturity": entry["maturity"],
            "user_sats": 0, "hp_sats": 0}
        return entry

    # -- guards --------------------------------------------------------

    def _require_vault(self, vault_id):
        state = self._vaults.get(vault_id) \
            if isinstance(vault_id, str) else None
        if state is None:
            raise EngineError(
                f"vault {vault_id!r} is not open in this engine; "
                "open it (pinning its oracle set) first")
        return state

    def _require_open(self, vault_id, action):
        state = self._require_vault(vault_id)
        if state["status"] != "open":
            raise EngineError(
                f"vault {vault_id!r} is {state['status']}, not "
                f"open; refusing to {action} and booking nothing "
                "(the round is not burned)")
        return state

    def _require_cet_in_range(self, state, rnd, purpose):
        # Pre-booking range check on the presented round's price
        # for this transition (BRL redeem: live; BRL roll:
        # settlement): a round this transition cannot pay must
        # not burn its single booking. Redeem CAN pay above the
        # cap (tail 302), so only below-floor redeem refuses
        # here (gap_settle is that exit); a roll refuses outside
        # the grid on both sides -- a tail has no real reopening
        # price. A malformed USD/EUR round has no readable price;
        # leave it to the booking judge, which records the
        # refusal. A BRL leg-less/malformed round raises here.
        price = _presented_price(state, rnd, purpose)
        if price is None:
            return
        if lifecycle.cet_for_price(state["p0_cents"],
                                   state["mint_cents"],
                                   state["total_sats"], price,
                                   _class_of(state), _grid_of(state)) is not None:
            return
        if purpose == "redeem" and price > \
                lifecycle.cet_cap_price_cents(state["p0_cents"],
                                              _class_of(state)):
            return  # tail 302 pays exactly the cap split
        raise EngineError(
            f"attested price {price} cents is outside the CET "
            f"grid {lifecycle.cet_range_label(_class_of(state))} "
            f"of P0 {state['p0_cents']}; "
            + ("redeem below the floor is gap_settle's exit "
               "(tail 301); " if purpose == "redeem" else
               "a roll from a tail outcome is refused (no real "
               "reopening price); settle the tail instead; ")
            + "refusing before booking so the round is not burned")

    def _require_below_cet_floor(self, state, rnd):
        # Pre-booking mirror of _apply_gap_settlement: a
        # readable price at or above the CET floor must not
        # burn the single settlement booking on a gap
        # settlement the engine cannot apply. A malformed
        # round has no readable price; leave it to the
        # booking judge, which records the refusal. BRL reads
        # the settlement price and raises on a missing leg.
        price = _presented_price(state, rnd, "settlement")
        if price is None:
            return
        if price > 0 and not lifecycle.below_cet_floor(
                state["p0_cents"], price, _class_of(state)):
            raise EngineError(
                f"attested price {price} cents is at or above "
                f"the CET floor "
                f"[{lifecycle.cet_floor_label(_class_of(state))} "
                f"{state['p0_cents']}]; refusing to gap-settle "
                "before booking so the round is not burned -- "
                "redeem/roll stay available in range")

    def _pin_for(self, vault_id):
        for entry in self._booking.entries:
            if entry["kind"] == "pin" \
                    and entry["vault_id"] == vault_id:
                return entry
        return None

    def _require_roll_due(self, state, rnd):
        # Pre-booking due check, same discipline as the CET
        # range check: a not-due roll must not burn the vault's
        # single settlement booking. A malformed round has no
        # readable price/signed_at; leave it to the booking
        # judge, which records the refusal.
        # BRL roll-due is judged on the settlement price, the
        # price the roll would bind to; a missing leg raises.
        price = _presented_price(state, rnd, "roll")
        signed_at = rnd.get("signed_at") \
            if isinstance(rnd, dict) else None
        if price is None \
                or not isinstance(signed_at, int) \
                or isinstance(signed_at, bool):
            return
        if price > 0 and lifecycle.collateral_sats(
                price, state["mint_cents"]) == 0:
            raise EngineError(
                "new collateral rounds to 0 sats; refusing "
                "before booking so the round is not burned")
        if not lifecycle.roll_due(state["p0_cents"], price,
                                  signed_at, state["maturity"]):
            raise EngineError(
                f"roll not due: attested price {price} cents is "
                f"within +-30% of P0 {state['p0_cents']} and the "
                f"vault matures at {state['maturity']} (attested "
                f"{signed_at}); refusing before booking so the "
                "round and the settlement single-use are not "
                "burned -- redeem stays available anytime")

    def _book(self, vault_id, rnd, *, purpose, stress_fired,
              breaker_active, now):
        try:
            return self._booking.book(
                rnd, vault_id=vault_id, purpose=purpose,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now)
        except booking.BookingError as exc:
            raise EngineError(str(exc)) from exc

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
        return {"version": ENGINE_VERSION, "kind": ENGINE_KIND,
                "booking": self._booking.to_dict(),
                "journal": copy.deepcopy(self._journal)}

    @classmethod
    def from_dict(cls, data):
        """Strict load: booking ledger re-judged by its own loader,
        journal replayed with every amount recomputed from the
        consumed round and pinned terms, and every booked booking
        entry consumed exactly once. Anything a live engine could
        not have produced raises EngineError."""
        if not isinstance(data, dict) or set(data) != {
                "version", "kind", "booking", "journal"}:
            raise EngineError("engine state is not the exact writer shape")
        if data["version"] != ENGINE_VERSION \
                or not isinstance(data["version"], int) \
                or isinstance(data["version"], bool) \
                or data["kind"] != ENGINE_KIND:
            raise EngineError("engine version/kind mismatch")
        if not isinstance(data["journal"], list):
            raise EngineError("engine journal is not a list")
        engine = cls()
        try:
            engine._booking = booking.BookingLedger.from_dict(
                data["booking"])
        except booking.BookingError as exc:
            raise EngineError(f"booking ledger does not load: {exc}") \
                from exc
        booked = {e["seq"]: e for e in engine._booking.entries
                  if e["kind"] == "booking" and e["outcome"] == "booked"}
        consumed = set()
        for raw in data["journal"]:
            engine._load_entry(raw, booked, consumed)
        if consumed != set(booked):
            raise EngineError(
                "booked booking entries not consumed by the journal "
                f"(seqs {sorted(set(booked) - consumed)}): a booking "
                "made by bypassing the engine does not load")
        return engine

    def _load_entry(self, raw, booked, consumed):
        if not isinstance(raw, dict):
            raise EngineError("journal entry is not an object")
        fields = _FIELDS.get(raw.get("kind"))
        if raw.get("kind") == "open" \
                and set(raw) == _OPEN_FIELDS_LEGACY:
            fields = _OPEN_FIELDS_LEGACY  # pre-B10 open: 2x
        if raw.get("kind") == "open" \
                and set(raw) == _OPEN_FIELDS_V2:
            fields = _OPEN_FIELDS_V2  # grid v2 open
        if fields is None or set(raw) != fields:
            raise EngineError(
                "journal entry kind/fields are not the writer's "
                f"({raw.get('kind')!r})")
        try:
            entry = json.loads(_canonical(raw))
        except (TypeError, ValueError) as exc:
            raise EngineError(
                f"journal entry does not canonicalize: {exc}") from exc
        if entry["seq"] != len(self._journal) \
                or isinstance(entry["seq"], bool):
            raise EngineError("journal seq breaks the chain order")
        expected_prev = self._journal[-1]["entry_hash"] \
            if self._journal else GENESIS_PREV_HASH
        if entry["prev_hash"] != expected_prev:
            raise EngineError("journal prev_hash breaks the chain")
        if entry["entry_hash"] != _entry_hash(entry):
            raise EngineError("journal entry_hash does not recompute")
        if entry["kind"] == "open":
            self._load_open(entry)
        else:
            self._load_transition(entry, booked, consumed)
        if self._journal[-1] != entry:
            raise EngineError(
                "journal entry does not recompute from the consumed "
                "round and pinned terms: the label was forged or "
                "tampered with")

    def _load_open(self, entry):
        vault_id = entry["vault_id"]
        if vault_id in self._vaults:
            raise EngineError("stored journal opens one vault twice")
        pins = [e for e in self._booking.entries
                if e["kind"] == "pin" and e["vault_id"] == vault_id]
        if len(pins) != 1 \
                or pins[0]["seq"] != entry["booking_pin_seq"] \
                or pins[0]["currency"] != f"SAT{entry['currency']}":
            raise EngineError(
                "stored open does not match its booking pin")
        try:
            user = bytes.fromhex(entry["user_pubkey"])
            hp = bytes.fromhex(entry["hp_pubkey"])
            lifecycle._check_party_keys(user, hp)
        except (ValueError, TypeError,
                lifecycle.LifecycleError) as exc:
            raise EngineError(f"stored open keys malformed: {exc}") \
                from exc
        cls = entry.get("leverage_class", "2x")
        gv = entry.get("grid_version", 1)
        if entry["currency"] not in ENGINE_CURRENCIES \
                or cls not in lifecycle.LEVERAGE_CLASSES \
                or type(gv) is not int or gv not in (1, 2) \
                or ("grid_version" in entry and gv != 2) \
                or not isinstance(entry["mint_cents"], int) \
                or isinstance(entry["mint_cents"], bool) \
                or entry["mint_cents"] <= 0:
            raise EngineError("stored open terms malformed")
        # Rebuild through the writer shape the entry carries --
        # a legacy open stays classless, so its hash recomputes
        # -- then let the caller's equality check judge it.
        body = {"kind": "open", "vault_id": vault_id,
                "currency": entry["currency"],
                "mint_cents": entry["mint_cents"],
                "user_pubkey": entry["user_pubkey"],
                "hp_pubkey": entry["hp_pubkey"],
                "booking_pin_seq": entry["booking_pin_seq"]}
        if "leverage_class" in entry:
            body["leverage_class"] = cls
        if "grid_version" in entry:
            body["grid_version"] = gv
        rebuilt = self._append(body)
        self._vaults[vault_id] = {
            "currency": entry["currency"],
            "mint_cents": entry["mint_cents"],
            "user_pubkey": entry["user_pubkey"],
            "hp_pubkey": entry["hp_pubkey"],
            "leverage_class": cls, "grid_version": gv,
            "status": "unminted", "open_entry": rebuilt,
            "p0_cents": None, "collateral_sats_per_side": None,
            "total_sats": None, "created_at": None, "maturity": None,
            "user_sats": 0, "hp_sats": 0}

    def _load_transition(self, entry, booked, consumed):
        vault_id = entry["vault_id"]
        state = self._vaults.get(vault_id) \
            if isinstance(vault_id, str) else None
        if state is None:
            raise EngineError(
                "stored transition names a vault with no earlier open")
        seq = entry["booking_seq"]
        booking_entry = booked.get(seq) if isinstance(seq, int) \
            and not isinstance(seq, bool) else None
        if booking_entry is None or seq in consumed:
            raise EngineError(
                "stored transition consumes no unconsumed booked "
                "booking entry")
        if booking_entry["vault_id"] != vault_id \
                or booking_entry["purpose"] != _PURPOSE[entry["kind"]] \
                or booking_entry["round_hash"] != entry["round_hash"]:
            raise EngineError(
                "stored transition does not match the booking entry "
                "it claims to consume")
        consumed.add(seq)
        rnd = booking_entry["round"]
        booked_result = booking.BookingResult(
            booked=True, failures=(), seq=seq,
            entry_hash=booking_entry["entry_hash"],
            tier=booking_entry["tier"],
            window_seconds=booking_entry["window_seconds"],
            round_hash=booking_entry["round_hash"])
        if entry["kind"] == "mint":
            if state["status"] != "unminted":
                raise EngineError("stored mint on a non-unminted vault")
            self._apply_mint(state, vault_id, booked_result, rnd,
                             booking_entry["booked_at"])
        elif entry["kind"] == "redeem":
            if state["status"] != "open":
                raise EngineError("stored redeem on a non-open vault")
            self._apply_redeem(state, vault_id, booked_result, rnd)
        elif entry["kind"] == "gap_settlement":
            if state["status"] != "open":
                raise EngineError(
                    "stored gap_settlement on a non-open vault")
            self._apply_gap_settlement(state, vault_id,
                                       booked_result, rnd)
        elif entry["kind"] == "roll":
            if state["status"] != "open":
                raise EngineError("stored roll on a non-open vault")
            successor = entry["successor_vault_id"]
            if not isinstance(successor, str) or not successor \
                    or successor == vault_id \
                    or successor in self._vaults:
                raise EngineError(
                    "stored roll successor is not a fresh vault id")
            old_pin = self._pin_for(vault_id)
            pin = self._pin_for(successor)
            if pin is None or old_pin is None \
                    or pin["seq"] != entry["successor_pin_seq"] \
                    or pin["currency"] != old_pin["currency"] \
                    or pin["oracle_set_id"] \
                    != old_pin["oracle_set_id"] \
                    or pin["tier_pubkeys"] != old_pin["tier_pubkeys"]:
                raise EngineError(
                    "stored roll successor pin does not match the "
                    "old vault's pinned oracle set")
            self._apply_roll(state, vault_id, successor,
                             booked_result, rnd,
                             booking_entry["booked_at"], pin["seq"])
        else:
            if state["status"] != "open":
                raise EngineError(
                    "stored roll_check on a non-open vault")
            self._apply_roll_check(state, vault_id, booked_result, rnd)
