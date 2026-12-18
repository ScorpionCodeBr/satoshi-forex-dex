# SFD Phase 2 emulated swap router: bound AMM + mint/redeem
# backstop (whitepaper sections 4.1, 4.2, 4.5).
#
# Why this module exists. The hybrid AMM (amm.py, rate bound to
# booked rounds by bound_amm.py) refuses a swap it cannot fill
# or that nets below the caller's minimum, and that refusal was
# documented everywhere as the handoff point to the mint/redeem
# backstop -- but nothing took the handoff: the engine
# (engine.py) could mint and redeem vaults, the pool could swap,
# and no layer quoted both routes, chose between them, or fell
# back. This router is that layer, emulated in one process
# under the only-us-and-code rule. It owns one BoundAmm plus
# one Engine (handed in already set up: pool opened or not,
# vaults opened/minted through the engine) and routes one
# SATX -> SATY swap over the EUR/USD pair -- the only pair a
# v2 round prices, width frozen.
#
# The composition, stated exactly. Engine vaults are
# whole-vault instruments with a fixed mint size: there is no
# partial redeem and no mint of an arbitrary amount, so the
# backstop route is composed from two pre-opened vaults:
# - the input vault: open (minted) in the input currency with
#   mint_cents exactly equal to the swap amount. Redeeming it
#   (purpose "settlement") burns the whole amount and pays the
#   nearest-CET user leg minus the 0.10% redeem fee, in sats.
# - the output vault: opened but unminted in the output
#   currency. Its fixed mint_cents is the route's net output.
#   Minting it (purpose "mint") issues that many SATY cents
#   against floor(mint * 1e8 / P_out) collateral per side with
#   the 0.10% mint fee recorded in sats, exactly as engine.py
#   records every mint.
# The route is fundable only if the redeem proceeds cover the
# user side of the new vault plus its mint fee:
# collateral_per_side + mint_fee_sats <= redeem user net sats.
# The leftover sats (proceeds minus collateral minus fee) stay
# the user's BTC and are recorded in the journal; they are not
# counted in the route's net output cents, so an undersized
# output vault makes the backstop quote look worse than its
# total value -- sizing the output vault near fair value is
# the caller's vault-terms choice, and no valuation of the
# leftover is invented here. The HP side of the output vault
# is matched by its hedge provider exactly as in any engine
# mint; the engine models no funding source for either side,
# and this layer does not invent one.
#
# Pricing. No caller-supplied rate or price exists anywhere in
# this layer. The AMM route is quoted at the pool's last
# booked amm_rate centre (bound_amm.py). The backstop route is
# quoted from the two signed rounds the caller presents -- one
# for the redeem leg, one for the mint leg, distinct rounds
# because a round books once ledger-wide (section 4.1: two
# vault operations, one round each) -- and the quoted amounts
# are exactly what execution applies if and only if both
# rounds book; a quote books nothing and judges no signature,
# tier or freshness. Execution prices therefore come only
# from booked rounds, as in engine.py.
#
# Route choice. Both routes are quoted; a route is a
# candidate only if it quotes and nets at least the caller's
# minimum. The better net output cents wins; a tie takes the
# AMM (one instant operation against two vault operations,
# section 4.2). When the AMM cannot fill or nets below the
# minimum, the backstop executes instead of the swap failing
# -- that fallback is the point of the slice, and it also
# covers a pair with no pool at all (unopened pool, section
# 4.1). If the backstop wins on quote but a leg's booking is
# rejected (mint pause during a breaker, normal tier where
# the stress tier is required, replayed/stale round, wrong
# oracle set, bad signature), the swap does NOT silently fall
# back to the worse AMM route: the rejection is returned for
# the caller to decide, because taking a worse route after a
# breaker pause is a policy choice that has not been made.
# AMM swaps pause during a breaker until a stress-tier
# re-centring (DECISIONS.md section 10, bound_amm.py
# header): the quote prices the AMM leg under the same
# breaker context execution would face, so a paused pool
# quotes as the recorded AMM refusal and the backstop --
# whose mint leg the breaker also pauses -- is chosen or
# refused on its own recorded verdict, never silently
# replaced by the paused pool. No reverse fallback is
# invented.
#
# Atomicity. Pre-checks run before any booking, so a round is
# never burned by an attempt this layer cannot apply: wrong
# vault state/currency, amount not equal to the input vault's
# mint size, insufficient supply, unreadable round prices,
# settlement price below the CET floor (tail 301, below),
# zero output
# collateral, proceeds that cannot fund the output vault, the
# same round presented for both legs, or a net below the
# caller's minimum on every route all refuse with nothing
# booked and nothing changed. A backstop execution is first
# trialled whole on a clone of the engine (redeem then mint);
# only if both legs book on the clone are they executed on
# the real engine, where the same inputs against the same
# state book identically. If a leg's booking is rejected on
# the clone, that leg alone is presented to the real engine
# so the rejection is recorded as evidence exactly as
# engine.py records it, and the other leg is never presented:
# a rejected mint during the pause leaves the input vault
# open and unburned, and a rejected redeem leaves the output
# vault unminted. (Presenting the mint alone reproduces its
# verdict because the legs use distinct rounds and distinct
# vaults, so the redeem booking cannot change the mint
# evaluation.) A rejected attempt burns no round: the same
# rounds can execute once the breaker clears, freshness
# permitting. The AMM route delegates to the pool's own
# atomic swap.
#
# Quote version 2: the tails, explicit (C8 remainder 5;
# record in docs/router-tail-quote-v2-and-funding-parameters-
# 2026-12-17.md). Version 1 quoted the grid only and refused
# every out-of-band redeem price as "no CET exists" -- false
# since DECISIONS.md section 37 announced tails 301/302, and
# journal-pinned, because an AMM entry records the backstop
# refusal it beat and replay re-quotes it. Version 2 admits
# tail 302 (attested price strictly above the step-300 price)
# at exactly the cap split the engine redeems, and names it:
# the quote and every journal entry carry quote_version, the
# CET step, the outcome kind ("grid" or "tail_above_cap_302")
# and the boundary price, beside the attested redeem price --
# cet_price_cents on a tail is the BOUNDARY, never a price the
# oracle attested, and no caller input names a step, a price
# or a version (the version is this code's, downgrading to
# version 1 is replay-only). The risk, stated: proceeds stop
# moving at the cap, so above it the user gains past face in
# input-currency value and the HP's gain is capped (section
# 37: 125% of face at +150%); the router prices no compensation
# for that -- an HP prices it in funding, and the leftover is
# still valued at the MINT round, not the redeem round. There
# is nothing to grind or bribe at the boundary: step 300 and
# tail 302 are the same split and the same 10 bp fee sat for
# sat, so pushing an attested cent across the cap, or shopping
# signed rounds for a higher above-cap price, changes the
# proceeds by exactly 0 sats; both rounds still preview
# booking (signature, tier, freshness), book once, and must be
# distinct. Tail 301 is NOT a router redeem, coherently with
# the engine: below the floor the exit is gap_settle (whole
# vault, no redeem fee, the insurance obligation derived
# there), so version 2 refuses 301 by name before booking
# instead of redeeming around the obligation or charging the
# waived fee; settle the gap, then reopen on fresh terms. A
# pre-v2 entry (no quote_version) replays under version 1
# exactly, its out-of-band refusal byte for byte; a stored
# version that is not 2, or v2 fields that do not recompute,
# fail closed.
#
# The journal is self-contained evidence like engine.py's:
# each applied swap records the direction, amount, minimum,
# both vault ids, both presented rounds, both route quotes
# (or the exact refusal), the chosen route, every amount, and
# the subsystem journal lengths at quote time plus the
# subsystem journal seqs the swap consumed. from_dict loads
# the bound AMM and the engine strictly (their loaders
# re-judge every booking and recompute every amount),
# reconstructs each subsystem's state at quote time from its
# journal prefix, recomputes both quotes and the route choice
# from that state and the recorded rounds, and requires the
# consumed subsystem entries to be exactly the next entries
# after the prefix with amounts matching the recomputation --
# a forged amount, quote, refusal or route fails to load even
# with every hash chain recomputed.
#
# Composition hooks. The constructor takes optional
# stability_payable_fn and leg_fn hooks (both or neither),
# the roll_fn pattern of autoroll.py. With them, quoting a
# backstop also asks stability_payable_fn(input_vault_id,
# now, rate_bps) for the input vault's stability payable
# after accruing to now at the explicit rate_bps, and the
# route is fundable only if collateral plus mint fee fits
# the redeem proceeds after settling that payable
# (paid = min(payable, user net); the leftover is computed
# from user net after stability). Execution presents each
# leg through leg_fn(kind, vault_id, round, *,
# stress_fired, breaker_active, now, rate_bps,
# trial_engine) instead of engine.redeem/mint directly:
# trial_engine is the trial clone for the atomicity trial
# above and None for the real presentation, and the hook
# returns a LegOutcome. This is how composed.py routes the
# backstop legs through the insurance keeper sharing the
# engine, so both fees route, stability settles and the
# output vault is tracked open, instead of the legs
# bypassing insurance. A hook caller error raises
# RouterError before anything books; the AMM route is
# untouched by the hooks and its swap fee stays in the
# pool, never routed to insurance (the whitepaper does not
# say so). Hook-mode journal entries additionally record
# now, rate_bps and the stability amounts; from_dict
# re-quotes with the recorded payable and verifies the
# arithmetic and route choice, but verifying the payable
# itself against keeper state is the hook owner's loader
# (composed.py). The hooks are live wiring, not state:
# to_dict does not store them, and from_dict(data,
# stability_payable_fn=..., leg_fn=...) rebinds them --
# loading hook-mode state without them restores the plain
# engine legs, which would bypass a composed insurance
# keeper, so composed state must load through composed.py.
# Without hooks every quote, entry and verdict is exactly
# the plain router's.
#
# Honest limits. Emulation in one process: balances are ledger
# numbers, there is no rollup, no token and no real funds, and
# no user wallet balances are modelled on either route (the
# pool side and the vault side are ledger state; whose SATX
# paid into the pool is outside both subsystems). The backstop
# swaps whole vault denominations only -- partial redeem and
# arbitrary-amount mint do not exist in the engine, so a swap
# amount that is not an open vault's mint size has no backstop
# route here and is refused as such, never approximated. The
# output vault must be pre-opened at a chosen mint size; this
# layer does not open vaults, choose parties, or size mints.
# Booking remains keeper policy, not an L1 lock; one keeper,
# no consensus or persistence discipline (to_dict/from_dict is
# the serialization boundary). Fees are the existing ones
# recorded where the existing code records them (AMM 0.05% to
# the pool fee balance, redeem/mint 0.10% each to the engine
# fee balance); the fee-recipient split, the stableswap A, the
# CL range remain open exactly as amm.py/bound_amm.py
# state, and none is decided here; the breaker swap pause
# is decided (DECISIONS.md section 10) and enforced by the
# bound layer's gate, quoted here under the caller's
# breaker context. LP deposit/withdraw and the LP and
# insurance fee claims are deliberately not exposed
# through this layer:
# they are pool management with no route to choose, no
# vault legs and no rounds to book, so they live in
# bound_amm.py with pool opening and re-centring (and in
# the composed keeper, journaled by slice); a
# deposit/withdraw/claim on the bound pool between routed
# swaps is accounted for here by the journal-prefix
# replay above, which rebuilds the pool at each swap's
# quote time, claim entries included. Forwards are not
# here. A plain router's backstop legs bypass the
# insurance keeper (fees unrouted, stability unsettled,
# output vault untracked); composition
# exists only through composed.py and the hooks above.
# Signet/test design only: no mainnet, no token, no real
# funds.

import copy
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import amm  # noqa: E402
import booking  # noqa: E402
import bound_amm  # noqa: E402
import engine  # noqa: E402
import lifecycle  # noqa: E402

ROUTER_VERSION = 1
# The QUOTE version is separate from the state version: the
# state shape did not change, journal entries gained the v2
# fields below, and a pre-v2 entry is version 1 by absence.
QUOTE_VERSION = 2
QUOTE_VERSION_LEGACY = 1
OUTCOME_GRID = "grid"
OUTCOME_TAIL_ABOVE_CAP = "tail_above_cap_302"
ROUTER_KIND = "sfd_router"
GENESIS_PREV_HASH = "0" * 64
_ENTRY_DOMAIN = b"sfd-router-v1\n"

ROUTE_AMM = "amm"
ROUTE_BACKSTOP = "mint_redeem"

_COMMON_FIELDS = {"seq", "prev_hash", "kind", "direction",
                  "amount_in_cents", "min_amount_out_cents",
                  "input_currency", "output_currency",
                  "input_vault_id", "output_vault_id",
                  "redeem_round", "mint_round",
                  "amm_net_out_cents", "amm_refusal",
                  "backstop_net_out_cents", "backstop_refusal",
                  "bound_journal_len", "engine_journal_len",
                  "net_out_cents", "entry_hash"}
_AMM_FIELDS = _COMMON_FIELDS | {"bound_journal_seq",
                                "amm_gross_out_cents",
                                "amm_fee_cents"}
_BACKSTOP_FIELDS = _COMMON_FIELDS | {
    "redeem_journal_seq", "mint_journal_seq",
    "redeem_booking_seq", "mint_booking_seq",
    "redeem_round_hash", "mint_round_hash", "burned_cents",
    "redeem_user_sats", "redeem_hp_sats", "redeem_fee_sats",
    "redeem_user_net_sats", "issued_cents",
    "mint_collateral_sats_per_side", "mint_fee_sats",
    "leftover_sats"}
_HOOK_FIELDS = {"now", "rate_bps", "stability_payable_sats",
                "stability_paid_sats",
                "user_net_after_stability_sats"}
# Entries written since the breaker-pause decision
# (DECISIONS.md section 10) record the breaker context the
# AMM leg was quoted under; pre-decision entries load as
# the historical record they are.
_BREAKER_FIELDS = {"breaker_active", "now"}
_FIELDS = {"amm_swap": (_AMM_FIELDS, _AMM_FIELDS | _HOOK_FIELDS,
                        _AMM_FIELDS | _BREAKER_FIELDS,
                        _AMM_FIELDS | _HOOK_FIELDS
                        | {"breaker_active"}),
           "backstop_swap": (_BACKSTOP_FIELDS,
                             _BACKSTOP_FIELDS | _HOOK_FIELDS,
                             _BACKSTOP_FIELDS | _BREAKER_FIELDS,
                             _BACKSTOP_FIELDS | _HOOK_FIELDS
                             | {"breaker_active"})}
_FIELDS["amm_swap"] += tuple(f | {"stress_fired"} for f in _FIELDS["amm_swap"][2:])
_FIELDS["backstop_swap"] += tuple(f | {"stress_fired"} for f in _FIELDS["backstop_swap"][2:])
# Quote v2 (header): only the current, stress_fired-carrying
# shapes may carry the version and the explicit backstop
# outcome; no older shape is silently upgraded.
_V2_FIELDS = {"quote_version", "backstop_cet_step",
              "backstop_outcome",
              "backstop_boundary_price_cents"}
for _kind in _FIELDS:
    _FIELDS[_kind] += tuple(f | _V2_FIELDS
                            for f in _FIELDS[_kind][-2:])


class RouterError(Exception):
    """Caller error, a swap no route can execute, or
    unloadable router state (never a booking verdict: a
    backstop attempt the booking rule refuses is returned as
    a rejected RouterResult, not raised). Nothing changes
    when this is raised by quote/swap pre-checks."""


@dataclass(frozen=True)
class StabilityQuote:
    """Stability settlement priced into a hook-mode backstop
    quote (header): the input vault's payable after accruing
    to now at the explicit rate, the part of it the redeem
    proceeds pay, and the proceeds left after settling."""

    payable_sats: int
    paid_sats: int
    user_net_after_stability_sats: int


@dataclass(frozen=True)
class LegOutcome:
    """What a leg_fn (or the default engine leg) returns:
    the booking verdict and, when applied, the engine
    journal seq and entry the leg consumed."""

    applied: bool
    failures: tuple
    booking_seq: int
    journal_seq: int | None
    entry: dict | None


@dataclass(frozen=True)
class BackstopQuote:
    """One fully priced mint/redeem route: the amounts
    execution applies iff both presented rounds book."""

    input_vault_id: str
    output_vault_id: str
    input_currency: str
    output_currency: str
    amount_in_cents: int
    redeem_price_cents: int
    cet_step: int
    cet_price_cents: int
    redeem_user_sats: int
    redeem_hp_sats: int
    redeem_fee_sats: int
    redeem_user_net_sats: int
    mint_price_cents: int
    mint_collateral_sats_per_side: int
    mint_fee_sats: int
    leftover_sats: int
    net_out_cents: int
    stability: StabilityQuote | None = None
    # Quote v2, explicit (header): which quote rules priced
    # this, grid or tail 302, and on a tail the cap boundary
    # the attested redeem_price_cents crossed (cet_price_cents
    # is that boundary, never an attested price). A version-1
    # replay quote is always grid with no boundary.
    quote_version: int = QUOTE_VERSION
    outcome_kind: str = OUTCOME_GRID
    boundary_price_cents: int | None = None

    @property
    def leftover_value_cents(self):
        return self.leftover_sats * self.mint_price_cents // 100_000_000

    @property
    def effective_value_cents(self):
        return self.net_out_cents + self.leftover_value_cents


@dataclass(frozen=True)
class RouterQuote:
    """Both routes priced, mutating and booking nothing.
    Exactly one of amm/amm_refusal and one of
    backstop/backstop_refusal is set. chosen_route is the
    route swap() would execute, or None when no route meets
    the caller's minimum."""

    direction: str
    input_currency: str
    output_currency: str
    amount_in_cents: int
    min_amount_out_cents: int
    input_vault_id: str
    output_vault_id: str
    amm: amm.SwapQuote | None
    amm_refusal: str | None
    backstop: BackstopQuote | None
    backstop_refusal: str | None
    chosen_route: str | None
    net_out_cents: int | None
    # Hook mode only: the stability settlement priced into
    # the backstop quote, set whenever quoting reached the
    # fundability check (quoted or refused there), else None.
    backstop_stability: StabilityQuote | None = None


@dataclass(frozen=True)
class RouterResult:
    """Outcome of one attempted swap."""

    applied: bool
    route: str | None       # executed route, or the rejected
                            # backstop route when not applied
    failures: tuple         # booking failures when rejected
    booking_seq: int | None  # recorded rejection, when any
    journal_seq: int | None  # router journal seq when applied
    entry: dict | None       # router journal entry when applied
    quote: RouterQuote
    rejected_leg: str | None = None  # "redeem"/"mint" when a
                                     # backstop leg was refused


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_ENTRY_DOMAIN + _canonical(body)).hexdigest()


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


# Replay-only marker: no recorded stability payable override
# (live quoting asks the hook instead).
_NO_OVERRIDE = object()


def _price_cents(currency, rnd):
    """Readable positive attested price for a currency, else
    None (a malformed round is a pre-check refusal here; the
    booking judge never sees a round this layer cannot price,
    so no round is burned on it)."""
    if not isinstance(rnd, dict):
        return None
    if currency not in ("USD", "EUR", "BRL"):
        return None  # explicit map, no EUR fallback (SOL-12.4)
    try:
        price = engine._price_cents(currency, rnd, "mint")
    except Exception:
        return None
    return price if _is_int(price) and price > 0 else None


class Router:
    """Swap router over one bound AMM pool and one engine
    (see header). Takes ownership of both: set them up first
    (open the pool, open/mint the vaults), then route swaps
    through here so the journal evidences every routed swap."""

    def __init__(self, bound_pool, eng, *,
                 stability_payable_fn=None, leg_fn=None):
        if not isinstance(bound_pool, bound_amm.BoundAmm):
            raise RouterError("bound_pool is not a BoundAmm")
        if not isinstance(eng, engine.Engine):
            raise RouterError("eng is not an Engine")
        if (stability_payable_fn is None) != (leg_fn is None):
            raise RouterError(
                "stability_payable_fn and leg_fn are given "
                "together or not at all: quoting stability "
                "without settling it through the leg hook (or "
                "the reverse) would price one route and "
                "execute another")
        for name, fn in (("stability_payable_fn",
                          stability_payable_fn),
                         ("leg_fn", leg_fn)):
            if fn is not None and not callable(fn):
                raise RouterError(f"{name} is not callable")
        self._bound = bound_pool
        self._engine = eng
        self._stability_payable_fn = stability_payable_fn
        self._leg_fn = leg_fn
        self._journal = []

    @property
    def bound_amm(self):
        return self._bound

    @property
    def engine(self):
        return self._engine

    @property
    def journal(self):
        return copy.deepcopy(self._journal)

    # -- quoting -----------------------------------------------------

    def _currencies(self, direction):
        if direction == amm.BASE_TO_QUOTE:
            return self._bound.base_currency, \
                self._bound.quote_currency
        if direction == amm.QUOTE_TO_BASE:
            return self._bound.quote_currency, \
                self._bound.base_currency
        raise RouterError(
            f"direction {direction!r} is not one of "
            f"{(amm.BASE_TO_QUOTE, amm.QUOTE_TO_BASE)}")

    def quote(self, direction, amount_in_cents, *,
              input_vault_id, output_vault_id, redeem_round,
              mint_round, min_amount_out_cents=0, now=None,
              rate_bps=None, breaker_active=False,
              stress_fired=False):
        """Price both routes, mutating and booking nothing.
        In hook mode now and rate_bps are required explicit
        inputs (the stability accrual point and rate); a
        quote accrues, books and journals nothing either
        way. The AMM leg is priced under breaker_active/now
        (the section 10 pause), so a quote never prices a
        pool swap execution would pause."""
        return self._quote(direction, amount_in_cents,
                           input_vault_id=input_vault_id,
                           output_vault_id=output_vault_id,
                           redeem_round=redeem_round,
                           mint_round=mint_round,
                           min_amount_out_cents=min_amount_out_cents,
                           now=now, rate_bps=rate_bps,
                           breaker_active=breaker_active,
                           stress_fired=stress_fired)

    def _require_hook_inputs(self, now, rate_bps):
        if self._stability_payable_fn is None:
            if rate_bps is not None:
                raise RouterError(
                    "rate_bps given without composition hooks; "
                    "a plain router prices no stability, so the "
                    "rate would silently do nothing")
            return
        if not _is_int(now) or now < 0:
            raise RouterError(
                "hook-mode quoting requires now as a "
                "non-negative integer (the stability accrual "
                "point)")
        if not _is_int(rate_bps):
            raise RouterError(
                "hook-mode quoting requires rate_bps as an "
                "explicit integer (the stability rate; its "
                "band is the hook owner's policy)")

    def _quote(self, direction, amount_in_cents, *,
               input_vault_id, output_vault_id, redeem_round,
               mint_round, min_amount_out_cents, now=None,
               rate_bps=None, breaker_active=False,
               stress_fired=False, validate_rounds=True,
               legacy_objective=False,
               quote_version=QUOTE_VERSION,
               stability_payable_override=_NO_OVERRIDE):
        # Replay-only knob: quote()/swap() never expose it, so
        # no caller can downgrade a live quote to version 1.
        if not _is_int(quote_version) \
                or quote_version not in (QUOTE_VERSION_LEGACY,
                                         QUOTE_VERSION):
            raise RouterError(
                f"quote_version {quote_version!r} is not a "
                "known quote version; refusing fail closed")
        input_currency, output_currency = self._currencies(direction)
        if not _is_int(amount_in_cents) or amount_in_cents <= 0:
            raise RouterError(
                "amount_in_cents is not a positive integer")
        if not _is_int(min_amount_out_cents) \
                or min_amount_out_cents < 0:
            raise RouterError(
                "min_amount_out_cents is not a non-negative integer")
        if not isinstance(breaker_active, bool):
            raise RouterError("breaker_active must be a boolean")
        if breaker_active and (not _is_int(now) or now < 0):
            raise RouterError(
                "quoting during a breaker requires now as a "
                "non-negative integer, so the pool centre "
                "booking's age can be judged (section 10)")
        if stability_payable_override is _NO_OVERRIDE:
            self._require_hook_inputs(now, rate_bps)
            payable_fn = self._stability_payable_fn
        elif stability_payable_override is None:
            # Replay of a hook-mode entry whose backstop
            # refused before stability was priced: reaching
            # the fundability check now contradicts the entry.
            def payable_fn(vault_id, at, rate):
                raise RouterError(
                    "stored entry records no stability payable "
                    "but its backstop quote reaches the "
                    "fundability check")
        else:
            payable_fn = lambda vault_id, at, rate: \
                stability_payable_override
        try:
            amm_quote = self._bound.quote(
                direction, amount_in_cents,
                breaker_active=breaker_active, now=now)
            amm_refusal = None
        except (bound_amm.BoundAmmError, amm.AmmError) as exc:
            # A bound-pool quote refusal (BoundAmmError; the
            # AmmError arm is belt-and-braces) is the
            # backstop handoff.
            amm_quote, amm_refusal = None, str(exc)
        backstop, backstop_refusal, stability = \
            self._backstop_quote(
                input_currency, output_currency, amount_in_cents,
                input_vault_id, output_vault_id, redeem_round,
                mint_round, payable_fn=payable_fn, now=now,
                rate_bps=rate_bps, stress_fired=stress_fired,
                breaker_active=breaker_active,
                validate_rounds=validate_rounds,
                quote_version=quote_version)
        chosen, net = self._choose(
            amm_quote.net_out_cents if amm_quote else None,
            backstop.net_out_cents if backstop else None,
            min_amount_out_cents,
            None if legacy_objective or not backstop
            else backstop.effective_value_cents)
        return RouterQuote(
            direction=direction, input_currency=input_currency,
            output_currency=output_currency,
            amount_in_cents=amount_in_cents,
            min_amount_out_cents=min_amount_out_cents,
            input_vault_id=input_vault_id,
            output_vault_id=output_vault_id,
            amm=amm_quote, amm_refusal=amm_refusal,
            backstop=backstop, backstop_refusal=backstop_refusal,
            chosen_route=chosen, net_out_cents=net,
            backstop_stability=stability)

    @staticmethod
    def _choose(amm_net, backstop_net, min_amount_out_cents,
                backstop_effective=None):
        """Better net wins, tie to the AMM (header); a route
        below the caller's minimum is not a candidate."""
        amm_ok = amm_net is not None \
            and amm_net >= min_amount_out_cents
        backstop_ok = backstop_net is not None \
            and backstop_net >= min_amount_out_cents
        value = backstop_net if backstop_effective is None \
            else backstop_effective
        if amm_ok and (not backstop_ok or amm_net >= value):
            return ROUTE_AMM, amm_net
        if backstop_ok:
            return ROUTE_BACKSTOP, backstop_net
        return None, None

    def _backstop_quote(self, input_currency, output_currency,
                        amount_in_cents, input_vault_id,
                        output_vault_id, redeem_round, mint_round,
                        *, payable_fn=None, now=None,
                        rate_bps=None, stress_fired=False,
                        breaker_active=False,
                        validate_rounds=True,
                        quote_version=QUOTE_VERSION):
        """(BackstopQuote, None, stability) or (None, refusal,
        stability-or-None). Every refusal here is a
        pre-check: nothing is booked, so no round is burned
        by an attempt that cannot apply. In hook mode the
        stability settlement is priced at the fundability
        check (header); refusals before it price none."""
        def refuse(reason, stability=None):
            return None, reason, stability

        if not isinstance(input_vault_id, str) \
                or not isinstance(output_vault_id, str) \
                or input_vault_id == output_vault_id:
            return refuse(
                "input and output vault ids are not two distinct "
                "vault ids")
        in_state = self._engine.vault(input_vault_id)
        out_state = self._engine.vault(output_vault_id)
        if in_state is None:
            return refuse(
                f"input vault {input_vault_id!r} is not open in "
                "the engine")
        if out_state is None:
            return refuse(
                f"output vault {output_vault_id!r} is not open "
                "in the engine; the backstop mints a pre-opened "
                "vault and opens none itself")
        if in_state["currency"] != input_currency:
            return refuse(
                f"input vault is a {in_state['currency']} vault, "
                f"not {input_currency}")
        if out_state["currency"] != output_currency:
            return refuse(
                f"output vault is a {out_state['currency']} "
                f"vault, not {output_currency}")
        if in_state["status"] != "open":
            return refuse(
                f"input vault is {in_state['status']}, not open; "
                "only a minted vault can be redeemed")
        if out_state["status"] != "unminted":
            return refuse(
                f"output vault is {out_state['status']}, not "
                "unminted; only an unminted vault can be minted")
        if in_state["mint_cents"] != amount_in_cents:
            return refuse(
                f"amount {amount_in_cents} cents is not the "
                f"input vault's mint size "
                f"{in_state['mint_cents']} cents; the engine "
                "redeems whole vaults only, so this amount has "
                "no backstop route")
        if self._engine.supply_cents(input_currency) \
                < amount_in_cents:
            return refuse(
                f"outstanding {input_currency} supply is below "
                "the amount; nothing to burn")
        try:
            same_round = booking.round_hash(redeem_round) \
                == booking.round_hash(mint_round)
        except (booking.BookingError, TypeError, ValueError):
            return refuse(
                "a presented round is not strict JSON and "
                "cannot be priced or booked")
        if same_round:
            return refuse(
                "the same round is presented for both legs; a "
                "round books once, so the redeem and mint legs "
                "need distinct rounds")
        if validate_rounds:
            if not _is_int(now) or now < 0:
                return refuse("backstop quote requires now to "
                              "validate round freshness/tier/"
                              "signature (audit P6)")
            for leg, rnd, vid, purpose in (
                    ("redeem", redeem_round, input_vault_id,
                     "settlement"),
                    ("mint", mint_round, output_vault_id, "mint")):
                failures = self._engine.booking_ledger.preview(
                    rnd, vault_id=vid, purpose=purpose,
                    stress_fired=stress_fired,
                    breaker_active=breaker_active, now=now)
                if failures:
                    return refuse(f"{leg} round would not book: "
                                  + "; ".join(failures))
        redeem_price = _price_cents(input_currency, redeem_round)
        mint_price = _price_cents(output_currency, mint_round)
        if redeem_price is None or mint_price is None:
            return refuse(
                "a presented round carries no readable positive "
                "settlement price for its leg's currency")
        # Input CET on the input vault's pinned class grid.
        # The output side below funds only the user side C,
        # which is the same in both classes (the HP lock is
        # the HP's), so fundability needs no class term; the
        # engine mints the output in its pinned class.
        cls = in_state.get("leverage_class", "2x")
        # The pinned grid version too (DECISIONS 39): quoting a
        # v2 vault on the legacy rows would price user_sats off a
        # grid the vault never signed.
        cet = lifecycle.cet_for_price(
            in_state["p0_cents"], in_state["mint_cents"],
            in_state["total_sats"], redeem_price, cls,
            in_state.get("grid_version", 1))
        boundary = None
        if cet is None and quote_version == QUOTE_VERSION_LEGACY:
            # Byte for byte the version-1 refusal a pre-v2
            # journal recorded; replay must recompute it.
            # (The grid version above cannot move it: the
            # boundary cents and range label are shared.)
            return refuse(
                f"redeem price {redeem_price} cents is outside "
                f"the input vault's CET range "
                f"{lifecycle.cet_range_label(cls)} "
                f"of P0 {in_state['p0_cents']}; no CET exists "
                "for this round")
        if cet is None:
            cap = lifecycle.cet_cap_price_cents(
                in_state["p0_cents"], cls,
                in_state.get("grid_version", 1))
            if redeem_price <= cap:
                # Strictly below the floor (the grid refused
                # and the price is not above the cap): tail
                # 301, which is gap_settle's exit, never a
                # router redeem (header).
                floor = lifecycle.cet_floor_price_cents(
                    in_state["p0_cents"], cls,
                    in_state.get("grid_version", 1))
                return refuse(
                    f"redeem price {redeem_price} cents is "
                    f"strictly below the input vault's CET "
                    f"floor {floor} cents of P0 "
                    f"{in_state['p0_cents']} (tail outcome 301); "
                    "the router does not redeem 301 -- "
                    "gap_settle is that exit (whole vault, no "
                    "redeem fee, the insurance obligation "
                    "derived there), then reopen on fresh "
                    "terms; refusing before booking so no "
                    "round is burned")
            boundary = cap
            cet = lifecycle.cet_payout(
                in_state["p0_cents"], in_state["mint_cents"],
                in_state["total_sats"],
                lifecycle.TAIL_ABOVE_CAP_STEP, cls,
                in_state.get("grid_version", 1))
        # One fee rule, one source: grid and 302 pay 10 bp;
        # 301 never reaches here (refused by name above).
        _fee_bps, redeem_fee = lifecycle.redeem_fee_for_outcome(
            cet["step"], cet["user_sats"])
        user_net = cet["user_sats"] - redeem_fee
        collateral = lifecycle.collateral_sats(
            mint_price, out_state["mint_cents"])
        if collateral == 0:
            return refuse(
                "output collateral rounds to 0 sats; the output "
                "mint is too small at the presented price")
        mint_fee = lifecycle.fee_sats(collateral,
                                      lifecycle.MINT_FEE_BPS)
        stability = None
        fundable_from = user_net
        if payable_fn is not None:
            payable = payable_fn(input_vault_id, now, rate_bps)
            if not _is_int(payable) or payable < 0:
                raise RouterError(
                    "stability_payable_fn returned "
                    f"{payable!r}, not a non-negative integer")
            paid = min(payable, user_net)
            stability = StabilityQuote(payable, paid,
                                       user_net - paid)
            fundable_from = stability.user_net_after_stability_sats
        if collateral + mint_fee > fundable_from:
            if stability is None:
                return refuse(
                    f"redeem proceeds {user_net} sats cannot fund "
                    f"the output vault: collateral {collateral} "
                    f"sats plus mint fee {mint_fee} sats exceeds "
                    "them; the output mint size is too large for "
                    "this swap at the presented prices")
            return refuse(
                f"redeem proceeds {user_net} sats, "
                f"{fundable_from} sats after settling the "
                f"stability payable of "
                f"{stability.payable_sats} sats (paid "
                f"{stability.paid_sats} sats), cannot fund "
                f"the output vault: collateral {collateral} "
                f"sats plus mint fee {mint_fee} sats exceeds "
                "them; the output mint size is too large for "
                "this swap at the presented prices and "
                "stability rate", stability)
        return BackstopQuote(
            input_vault_id=input_vault_id,
            output_vault_id=output_vault_id,
            input_currency=input_currency,
            output_currency=output_currency,
            amount_in_cents=amount_in_cents,
            redeem_price_cents=redeem_price,
            cet_step=cet["step"], cet_price_cents=cet["price_cents"],
            redeem_user_sats=cet["user_sats"],
            redeem_hp_sats=cet["hp_sats"],
            redeem_fee_sats=redeem_fee,
            redeem_user_net_sats=user_net,
            mint_price_cents=mint_price,
            mint_collateral_sats_per_side=collateral,
            mint_fee_sats=mint_fee,
            leftover_sats=fundable_from - collateral - mint_fee,
            net_out_cents=out_state["mint_cents"],
            stability=stability,
            quote_version=quote_version,
            outcome_kind=(OUTCOME_TAIL_ABOVE_CAP
                          if boundary is not None
                          else OUTCOME_GRID),
            boundary_price_cents=boundary), None, stability

    # -- execution -----------------------------------------------------

    def swap(self, direction, amount_in_cents, *,
             input_vault_id, output_vault_id, redeem_round,
             mint_round, stress_fired, breaker_active, now,
             min_amount_out_cents=0, rate_bps=None):
        """Execute the better route atomically (header).

        Raises RouterError, changing and booking nothing, when
        no route can execute. Returns a rejected RouterResult
        when the chosen backstop route's booking is refused:
        the rejection is recorded, nothing else changes, and
        the rounds are not burned."""
        quoted = self._quote(
            direction, amount_in_cents,
            input_vault_id=input_vault_id,
            output_vault_id=output_vault_id,
            redeem_round=redeem_round, mint_round=mint_round,
            min_amount_out_cents=min_amount_out_cents, now=now,
            rate_bps=rate_bps, breaker_active=breaker_active,
            stress_fired=stress_fired)
        if quoted.chosen_route is None:
            raise RouterError(
                "no route can execute this swap: AMM "
                + (quoted.amm_refusal
                   or f"nets {quoted.amm.net_out_cents} cents")
                + "; mint/redeem backstop "
                + (quoted.backstop_refusal
                   or f"nets {quoted.backstop.net_out_cents} "
                      "cents")
                + f"; caller minimum is "
                  f"{min_amount_out_cents} cents")
        bound_len = len(self._bound.journal)
        engine_len = len(self._engine.journal)
        if quoted.chosen_route == ROUTE_AMM:
            return self._execute_amm(
                quoted, redeem_round, mint_round,
                bound_len, engine_len, now=now, rate_bps=rate_bps,
                breaker_active=breaker_active,
                stress_fired=stress_fired)
        return self._execute_backstop(
            quoted, redeem_round, mint_round,
            stress_fired=stress_fired,
            breaker_active=breaker_active, now=now,
            rate_bps=rate_bps,
            bound_len=bound_len, engine_len=engine_len)

    def _common_entry(self, quoted, redeem_round, mint_round,
                      bound_len, engine_len, *, now, rate_bps,
                      breaker_active, stress_fired=False):
        entry = {
            "direction": quoted.direction,
            "amount_in_cents": quoted.amount_in_cents,
            "min_amount_out_cents": quoted.min_amount_out_cents,
            "input_currency": quoted.input_currency,
            "output_currency": quoted.output_currency,
            "input_vault_id": quoted.input_vault_id,
            "output_vault_id": quoted.output_vault_id,
            "redeem_round": copy.deepcopy(redeem_round),
            "mint_round": copy.deepcopy(mint_round),
            "amm_net_out_cents": quoted.amm.net_out_cents
            if quoted.amm else None,
            "amm_refusal": quoted.amm_refusal,
            "backstop_net_out_cents": quoted.backstop.net_out_cents
            if quoted.backstop else None,
            "backstop_refusal": quoted.backstop_refusal,
            "bound_journal_len": bound_len,
            "engine_journal_len": engine_len,
            "breaker_active": breaker_active, "now": now,
            "stress_fired": stress_fired,
            "quote_version": QUOTE_VERSION,
            "backstop_cet_step": quoted.backstop.cet_step
            if quoted.backstop else None,
            "backstop_outcome": quoted.backstop.outcome_kind
            if quoted.backstop else None,
            "backstop_boundary_price_cents":
                quoted.backstop.boundary_price_cents
                if quoted.backstop else None,
            "net_out_cents": quoted.net_out_cents}
        if self._leg_fn is not None:
            stability = quoted.backstop_stability
            entry.update({
                "now": now, "rate_bps": rate_bps,
                "stability_payable_sats":
                    stability.payable_sats if stability else None,
                "stability_paid_sats":
                    stability.paid_sats if stability else None,
                "user_net_after_stability_sats":
                    stability.user_net_after_stability_sats
                    if stability else None})
        return entry

    def _execute_amm(self, quoted, redeem_round, mint_round,
                     bound_len, engine_len, *, now, rate_bps,
                     breaker_active, stress_fired=False):
        body = self._common_entry(quoted, redeem_round, mint_round,
                                  bound_len, engine_len, now=now,
                                  rate_bps=rate_bps,
                                  breaker_active=breaker_active,
                                  stress_fired=stress_fired)
        try:
            priced = self._bound.swap(
                quoted.direction, quoted.amount_in_cents,
                min_amount_out_cents=quoted.min_amount_out_cents,
                breaker_active=breaker_active, now=now)
        except bound_amm.BoundAmmError as exc:
            raise RouterError(
                f"AMM route refused at execution after quoting: "
                f"{exc}") from exc
        if priced.net_out_cents != quoted.amm.net_out_cents:
            raise RouterError(
                "AMM execution net differs from its quote; "
                "refusing to journal an inconsistent swap")
        entry = self._append({
            **body, "kind": "amm_swap",
            "bound_journal_seq": priced.journal_seq,
            "amm_gross_out_cents": priced.gross_out_cents,
            "amm_fee_cents": priced.fee_cents})
        return RouterResult(True, ROUTE_AMM, (), None,
                            entry["seq"], copy.deepcopy(entry),
                            quoted)

    def _leg(self, kind, vault_id, rnd, *, stress_fired,
             breaker_active, now, rate_bps, trial_engine):
        """Present one backstop leg: through leg_fn in hook
        mode (trial_engine is the trial clone, or None for
        the real presentation), else directly on the trial
        clone or the real engine, exactly as the plain
        router always has."""
        if self._leg_fn is not None:
            outcome = self._leg_fn(
                kind, vault_id, rnd, stress_fired=stress_fired,
                breaker_active=breaker_active, now=now,
                rate_bps=rate_bps, trial_engine=trial_engine)
            if not isinstance(outcome, LegOutcome):
                raise RouterError(
                    "leg_fn did not return a LegOutcome")
            return outcome
        eng = trial_engine if trial_engine is not None \
            else self._engine
        result = getattr(eng, kind)(
            vault_id, rnd, stress_fired=stress_fired,
            breaker_active=breaker_active, now=now)
        return LegOutcome(result.applied, result.failures,
                          result.booking_seq, result.journal_seq,
                          result.entry)

    def _execute_backstop(self, quoted, redeem_round, mint_round,
                          *, stress_fired, breaker_active, now,
                          rate_bps, bound_len, engine_len):
        backstop = quoted.backstop
        # Trial the whole route on a clone first (header): the
        # real engine is touched only when both legs book, or
        # to record the one rejected leg. In hook mode the
        # trial legs go through leg_fn against the clone, so
        # a refused mint accrues and routes nothing for real
        # and a refused redeem leaves only its accrual.
        clone = engine.Engine.from_dict(self._engine.to_dict())
        try:
            trial_redeem = self._leg(
                "redeem", backstop.input_vault_id, redeem_round,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now,
                rate_bps=rate_bps, trial_engine=clone)
            trial_mint = self._leg(
                "mint", backstop.output_vault_id, mint_round,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now,
                rate_bps=rate_bps, trial_engine=clone) \
                if trial_redeem.applied else None
        except engine.EngineError as exc:
            raise RouterError(
                f"backstop route cannot apply: {exc}") from exc
        if not trial_redeem.applied:
            recorded = self._leg(
                "redeem", backstop.input_vault_id, redeem_round,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now,
                rate_bps=rate_bps, trial_engine=None)
            self._require_same_verdict(recorded, trial_redeem)
            return RouterResult(False, ROUTE_BACKSTOP,
                                recorded.failures, recorded.booking_seq,
                                None, None, quoted,
                                rejected_leg="redeem")
        if not trial_mint.applied:
            recorded = self._leg(
                "mint", backstop.output_vault_id, mint_round,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now,
                rate_bps=rate_bps, trial_engine=None)
            self._require_same_verdict(recorded, trial_mint)
            return RouterResult(False, ROUTE_BACKSTOP,
                                recorded.failures, recorded.booking_seq,
                                None, None, quoted,
                                rejected_leg="mint")
        # Both legs booked on the clone against the same state;
        # execute on the real engine, where they book
        # identically, and require the quoted amounts.
        redeem = self._leg(
            "redeem", backstop.input_vault_id, redeem_round,
            stress_fired=stress_fired,
            breaker_active=breaker_active, now=now,
            rate_bps=rate_bps, trial_engine=None)
        mint = self._leg(
            "mint", backstop.output_vault_id, mint_round,
            stress_fired=stress_fired,
            breaker_active=breaker_active, now=now,
            rate_bps=rate_bps, trial_engine=None) \
            if redeem.applied else None
        if not redeem.applied or mint is None or not mint.applied:
            raise RouterError(
                "backstop legs booked on the trial clone but not "
                "on the real engine; state diverged under a "
                "single keeper, which must not happen")
        self._require_backstop_amounts(backstop, redeem.entry,
                                       mint.entry)
        body = self._common_entry(quoted, redeem_round, mint_round,
                                  bound_len, engine_len, now=now,
                                  rate_bps=rate_bps,
                                  breaker_active=breaker_active,
                                  stress_fired=stress_fired)
        entry = self._append({
            **body, "kind": "backstop_swap",
            "redeem_journal_seq": redeem.journal_seq,
            "mint_journal_seq": mint.journal_seq,
            "redeem_booking_seq": redeem.booking_seq,
            "mint_booking_seq": mint.booking_seq,
            "redeem_round_hash": redeem.entry["round_hash"],
            "mint_round_hash": mint.entry["round_hash"],
            "burned_cents": redeem.entry["burned_cents"],
            "redeem_user_sats": redeem.entry["user_sats"],
            "redeem_hp_sats": redeem.entry["hp_sats"],
            "redeem_fee_sats": redeem.entry["redeem_fee_sats"],
            "redeem_user_net_sats": redeem.entry["user_net_sats"],
            "issued_cents": mint.entry["issued_cents"],
            "mint_collateral_sats_per_side":
                mint.entry["collateral_sats_per_side"],
            "mint_fee_sats": mint.entry["mint_fee_sats"],
            "leftover_sats": backstop.leftover_sats})
        return RouterResult(True, ROUTE_BACKSTOP, (), None,
                            entry["seq"], copy.deepcopy(entry),
                            quoted)

    @staticmethod
    def _require_same_verdict(recorded, trial):
        if recorded.applied != trial.applied \
                or recorded.failures != trial.failures:
            raise RouterError(
                "recorded booking verdict differs from the trial "
                "clone; state diverged under a single keeper, "
                "which must not happen")

    @staticmethod
    def _require_backstop_amounts(backstop, redeem_entry, mint_entry):
        expected = {
            "cet_step": backstop.cet_step,
            "cet_price_cents": backstop.cet_price_cents,
            "p1_cents": backstop.redeem_price_cents,
            "burned_cents": backstop.amount_in_cents,
            "user_sats": backstop.redeem_user_sats,
            "hp_sats": backstop.redeem_hp_sats,
            "redeem_fee_sats": backstop.redeem_fee_sats,
            "user_net_sats": backstop.redeem_user_net_sats}
        for field, value in expected.items():
            if redeem_entry[field] != value:
                raise RouterError(
                    f"redeem {field} differs from its quote; "
                    "refusing to journal an inconsistent swap")
        expected = {
            "issued_cents": backstop.net_out_cents,
            "collateral_sats_per_side":
                backstop.mint_collateral_sats_per_side,
            "mint_fee_sats": backstop.mint_fee_sats}
        for field, value in expected.items():
            if mint_entry[field] != value:
                raise RouterError(
                    f"mint {field} differs from its quote; "
                    "refusing to journal an inconsistent swap")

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
        return {"version": ROUTER_VERSION, "kind": ROUTER_KIND,
                "bound_amm": self._bound.to_dict(),
                "engine": self._engine.to_dict(),
                "journal": copy.deepcopy(self._journal)}

    @classmethod
    def from_dict(cls, data, *, stability_payable_fn=None,
                  leg_fn=None):
        """Strict load (header): subsystems re-judged by their
        own loaders, every router entry replayed against the
        subsystem state at its quote time with both quotes and
        the route choice recomputed. Hook-mode entries
        re-quote from their recorded stability payable, whose
        verification against keeper state is the hook owner's
        loader. Anything a live router could not have
        produced raises RouterError."""
        if not isinstance(data, dict) or set(data) != {
                "version", "kind", "bound_amm", "engine",
                "journal"}:
            raise RouterError(
                "router state is not the exact writer shape")
        if data["version"] != ROUTER_VERSION \
                or isinstance(data["version"], bool) \
                or data["kind"] != ROUTER_KIND:
            raise RouterError("router version/kind mismatch")
        if not isinstance(data["journal"], list):
            raise RouterError("router journal is not a list")
        try:
            bound_pool = bound_amm.BoundAmm.from_dict(
                data["bound_amm"])
            eng = engine.Engine.from_dict(data["engine"])
        except (bound_amm.BoundAmmError,
                engine.EngineError) as exc:
            raise RouterError(
                f"subsystem state does not load: {exc}") from exc
        router = cls(bound_pool, eng,
                     stability_payable_fn=stability_payable_fn,
                     leg_fn=leg_fn)
        consumed_bound = set()
        consumed_engine = set()
        for raw in data["journal"]:
            router._load_entry(raw, data, consumed_bound,
                               consumed_engine)
        return router

    def _load_entry(self, raw, data, consumed_bound,
                    consumed_engine):
        if not isinstance(raw, dict):
            raise RouterError("journal entry is not an object")
        fields = _FIELDS.get(raw.get("kind"))
        if fields is None or set(raw) not in fields:
            raise RouterError(
                "journal entry kind/fields are not the writer's "
                f"({raw.get('kind')!r})")
        try:
            entry = json.loads(_canonical(raw))
        except (TypeError, ValueError) as exc:
            raise RouterError(
                f"journal entry does not canonicalize: {exc}") \
                from exc
        if entry["seq"] != len(self._journal) \
                or isinstance(entry["seq"], bool):
            raise RouterError("journal seq breaks the chain order")
        expected_prev = self._journal[-1]["entry_hash"] \
            if self._journal else GENESIS_PREV_HASH
        if entry["prev_hash"] != expected_prev:
            raise RouterError("journal prev_hash breaks the chain")
        if entry["entry_hash"] != _entry_hash(entry):
            raise RouterError(
                "journal entry_hash does not recompute")
        self._replay_entry(entry, data, consumed_bound,
                           consumed_engine)
        self._journal.append(entry)

    def _replay_entry(self, entry, data, consumed_bound,
                      consumed_engine):
        # Rebuild both subsystems as they stood at quote time
        # and recompute both quotes and the choice from the
        # recorded inputs. The live subsystems stay untouched.
        bound_prefix = self._bound_prefix(
            data["bound_amm"], entry["bound_journal_len"])
        engine_prefix = self._engine_prefix(
            data["engine"], entry["engine_journal_len"])
        probe = Router.__new__(Router)
        probe._bound = bound_prefix
        probe._engine = engine_prefix
        probe._stability_payable_fn = None
        probe._leg_fn = None
        probe._journal = []
        hook_mode = "rate_bps" in entry
        quote_version = entry.get("quote_version",
                                  QUOTE_VERSION_LEGACY)
        if not _is_int(quote_version) \
                or quote_version not in (QUOTE_VERSION_LEGACY,
                                         QUOTE_VERSION) \
                or (quote_version == QUOTE_VERSION_LEGACY
                    and "quote_version" in entry):
            # Version 1 is absence, never a stored claim: a
            # journal that names 1 (or anything unknown) is
            # not one a live router wrote.
            raise RouterError(
                "stored quote_version is not the current "
                "version; refusing fail closed")
        breaker_active = entry.get("breaker_active", False)
        if not isinstance(breaker_active, bool):
            raise RouterError(
                "stored breaker_active is not a boolean")
        if hook_mode and (not _is_int(entry["now"])
                          or entry["now"] < 0
                          or not _is_int(entry["rate_bps"])):
            raise RouterError(
                "stored hook-mode entry now/rate_bps is not "
                "valid")
        try:
            quoted = probe._quote(
                entry["direction"], entry["amount_in_cents"],
                input_vault_id=entry["input_vault_id"],
                output_vault_id=entry["output_vault_id"],
                redeem_round=entry["redeem_round"],
                mint_round=entry["mint_round"],
                min_amount_out_cents=entry["min_amount_out_cents"],
                now=entry.get("now"),
                rate_bps=entry["rate_bps"] if hook_mode else None,
                breaker_active=breaker_active,
                stress_fired=entry.get("stress_fired", False),
                validate_rounds="stress_fired" in entry,
                legacy_objective="stress_fired" not in entry,
                quote_version=quote_version,
                stability_payable_override=
                entry["stability_payable_sats"] if hook_mode
                else _NO_OVERRIDE)
        except RouterError as exc:
            raise RouterError(
                f"stored swap does not re-quote: {exc}") from exc
        if hook_mode:
            stability = quoted.backstop_stability
            if entry["stability_payable_sats"] != (
                    stability.payable_sats if stability else None) \
                    or entry["stability_paid_sats"] != (
                        stability.paid_sats if stability else None) \
                    or entry["user_net_after_stability_sats"] != (
                        stability.user_net_after_stability_sats
                        if stability else None):
                raise RouterError(
                    "stored stability amounts do not recompute "
                    "from the recorded payable and the "
                    "recomputed quote")
        if quote_version == QUOTE_VERSION and (
                entry["backstop_cet_step"] != (
                    quoted.backstop.cet_step
                    if quoted.backstop else None)
                or entry["backstop_outcome"] != (
                    quoted.backstop.outcome_kind
                    if quoted.backstop else None)
                or entry["backstop_boundary_price_cents"] != (
                    quoted.backstop.boundary_price_cents
                    if quoted.backstop else None)):
            raise RouterError(
                "stored quote-v2 backstop outcome does not "
                "recompute from the recorded rounds: a tail "
                "was forged, hidden or tampered with")
        expected_kind = "amm_swap" \
            if quoted.chosen_route == ROUTE_AMM else "backstop_swap"
        if quoted.chosen_route is None \
                or entry["kind"] != expected_kind \
                or entry["input_currency"] != quoted.input_currency \
                or entry["output_currency"] != quoted.output_currency \
                or entry["amm_net_out_cents"] != (
                    quoted.amm.net_out_cents if quoted.amm else None) \
                or entry["amm_refusal"] != quoted.amm_refusal \
                or entry["backstop_net_out_cents"] != (
                    quoted.backstop.net_out_cents
                    if quoted.backstop else None) \
                or entry["backstop_refusal"] \
                != quoted.backstop_refusal \
                or entry["net_out_cents"] != quoted.net_out_cents:
            raise RouterError(
                "stored swap quotes/route do not recompute from "
                "the subsystem state at quote time and the "
                "recorded rounds: the label was forged or "
                "tampered with")
        if entry["kind"] == "amm_swap":
            self._replay_amm_entry(entry, data, quoted,
                                   consumed_bound)
        else:
            self._replay_backstop_entry(entry, data, quoted,
                                        consumed_engine)

    def _replay_amm_entry(self, entry, data, quoted, consumed):
        seq = entry["bound_journal_seq"]
        journal = data["bound_amm"]["journal"]
        if seq != entry["bound_journal_len"] \
                or not _is_int(seq) or seq >= len(journal) \
                or seq in consumed:
            raise RouterError(
                "stored AMM swap does not consume exactly the "
                "next bound-AMM journal entry after its quote")
        consumed.add(seq)
        bound_entry = journal[seq]
        if bound_entry["kind"] != "swap" \
                or bound_entry["direction"] != entry["direction"] \
                or bound_entry["amount_in_cents"] \
                != entry["amount_in_cents"] \
                or bound_entry["gross_out_cents"] \
                != entry["amm_gross_out_cents"] \
                or bound_entry["fee_cents"] \
                != entry["amm_fee_cents"] \
                or bound_entry["net_out_cents"] \
                != entry["net_out_cents"] \
                or ("breaker_active" in entry
                    and (bound_entry.get("breaker_active")
                         != entry["breaker_active"]
                         or bound_entry.get("now")
                         != entry["now"])) \
                or bound_entry["gross_out_cents"] \
                != quoted.amm.gross_out_cents \
                or bound_entry["fee_cents"] != quoted.amm.fee_cents:
            raise RouterError(
                "stored AMM swap amounts do not match the bound "
                "journal entry it consumes and the recomputed "
                "quote")

    def _replay_backstop_entry(self, entry, data, quoted, consumed):
        redeem_seq = entry["redeem_journal_seq"]
        mint_seq = entry["mint_journal_seq"]
        journal = data["engine"]["journal"]
        if redeem_seq != entry["engine_journal_len"] \
                or mint_seq != entry["engine_journal_len"] + 1 \
                or not _is_int(redeem_seq) \
                or mint_seq >= len(journal) \
                or redeem_seq in consumed or mint_seq in consumed:
            raise RouterError(
                "stored backstop swap does not consume exactly "
                "the next two engine journal entries after its "
                "quote")
        consumed.update((redeem_seq, mint_seq))
        redeem_entry, mint_entry = journal[redeem_seq], \
            journal[mint_seq]
        backstop = quoted.backstop
        try:
            rounds_match = booking.round_hash(
                entry["redeem_round"]) == entry["redeem_round_hash"] \
                and booking.round_hash(entry["mint_round"]) \
                == entry["mint_round_hash"]
        except (booking.BookingError, TypeError, ValueError):
            rounds_match = False
        if redeem_entry["kind"] != "redeem" \
                or mint_entry["kind"] != "mint" \
                or redeem_entry["vault_id"] \
                != entry["input_vault_id"] \
                or mint_entry["vault_id"] \
                != entry["output_vault_id"] \
                or redeem_entry["booking_seq"] \
                != entry["redeem_booking_seq"] \
                or mint_entry["booking_seq"] \
                != entry["mint_booking_seq"] \
                or redeem_entry["round_hash"] \
                != entry["redeem_round_hash"] \
                or mint_entry["round_hash"] \
                != entry["mint_round_hash"] \
                or not rounds_match \
                or entry["burned_cents"] \
                != redeem_entry["burned_cents"] \
                or entry["burned_cents"] != backstop.amount_in_cents \
                or redeem_entry["cet_step"] != backstop.cet_step \
                or redeem_entry["cet_price_cents"] \
                != backstop.cet_price_cents \
                or redeem_entry["p1_cents"] \
                != backstop.redeem_price_cents \
                or entry["redeem_user_sats"] \
                != redeem_entry["user_sats"] \
                or entry["redeem_user_sats"] \
                != backstop.redeem_user_sats \
                or entry["redeem_hp_sats"] \
                != redeem_entry["hp_sats"] \
                or entry["redeem_hp_sats"] \
                != backstop.redeem_hp_sats \
                or entry["redeem_fee_sats"] \
                != redeem_entry["redeem_fee_sats"] \
                or entry["redeem_fee_sats"] \
                != backstop.redeem_fee_sats \
                or entry["redeem_user_net_sats"] \
                != redeem_entry["user_net_sats"] \
                or entry["redeem_user_net_sats"] \
                != backstop.redeem_user_net_sats \
                or entry["issued_cents"] \
                != mint_entry["issued_cents"] \
                or entry["issued_cents"] != backstop.net_out_cents \
                or entry["mint_collateral_sats_per_side"] \
                != mint_entry["collateral_sats_per_side"] \
                or entry["mint_collateral_sats_per_side"] \
                != backstop.mint_collateral_sats_per_side \
                or entry["mint_fee_sats"] \
                != mint_entry["mint_fee_sats"] \
                or entry["mint_fee_sats"] != backstop.mint_fee_sats \
                or entry["leftover_sats"] != backstop.leftover_sats:
            raise RouterError(
                "stored backstop swap amounts do not match the "
                "engine journal entries it consumes and the "
                "recomputed quote")

    @staticmethod
    def _bound_prefix(bound_data, journal_len):
        """Bound AMM as it stood after journal_len entries.
        The booking ledger is truncated to the last booking
        the prefix consumed (the pin alone for an unopened
        pool): rejected attempts after that point cannot
        affect the pool state or any quote from it."""
        journal = bound_data["journal"]
        if not _is_int(journal_len) \
                or not 0 <= journal_len <= len(journal):
            raise RouterError(
                "stored bound_journal_len is outside the bound "
                "journal")
        prefix = journal[:journal_len]
        consumed = [e["booking_seq"] for e in prefix
                    if e["kind"] in ("genesis", "recentre")]
        booking_entries = bound_data["booking"]["entries"]
        keep = max(consumed) + 1 if consumed else 1
        if keep > len(booking_entries):
            raise RouterError(
                "stored bound journal consumes a booking outside "
                "its ledger")
        pool = None
        if journal_len:
            if bound_data["amm"] is None:
                raise RouterError(
                    "stored bound journal has entries but no pool")
            pool = {"version": bound_data["amm"]["version"],
                    "kind": bound_data["amm"]["kind"],
                    "journal":
                        bound_data["amm"]["journal"][:journal_len]}
        try:
            return bound_amm.BoundAmm.from_dict({
                "version": bound_data["version"],
                "kind": bound_data["kind"],
                "pool_id": bound_data["pool_id"],
                "base_currency": bound_data["base_currency"],
                "quote_currency": bound_data["quote_currency"],
                "booking": {
                    "version": bound_data["booking"]["version"],
                    "kind": bound_data["booking"]["kind"],
                    "entries": booking_entries[:keep]},
                "journal": copy.deepcopy(prefix),
                "amm": pool})
        except bound_amm.BoundAmmError as exc:
            raise RouterError(
                f"bound AMM prefix at quote time does not load: "
                f"{exc}") from exc

    @staticmethod
    def _engine_prefix(engine_data, journal_len):
        """Engine as it stood after journal_len entries. The
        booking ledger is truncated to the last pin/booking
        the prefix references; every booked entry in that
        range was consumed by a prefix entry (bookings and
        their journal entries append chronologically under
        one keeper), so the prefix loads strictly."""
        journal = engine_data["journal"]
        if not _is_int(journal_len) \
                or not 0 <= journal_len <= len(journal):
            raise RouterError(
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
            raise RouterError(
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
            raise RouterError(
                f"engine prefix at quote time does not load: "
                f"{exc}") from exc
