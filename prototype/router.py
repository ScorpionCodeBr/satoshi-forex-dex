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
# Whether AMM swaps pause during a breaker remains undecided
# exactly as bound_amm.py records it; this layer invents no
# pause and no reverse fallback.
#
# Atomicity. Pre-checks run before any booking, so a round is
# never burned by an attempt this layer cannot apply: wrong
# vault state/currency, amount not equal to the input vault's
# mint size, insufficient supply, unreadable round prices,
# settlement price outside the CET range, zero output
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
# CL range, LP shares and the swap-pause-in-breaker question
# remain open exactly as amm.py/bound_amm.py state, and none
# is decided here. Forwards are not here. Signet/test design
# only: no mainnet, no token, no real funds.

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
_FIELDS = {"amm_swap": _AMM_FIELDS,
           "backstop_swap": _BACKSTOP_FIELDS}


class RouterError(Exception):
    """Caller error, a swap no route can execute, or
    unloadable router state (never a booking verdict: a
    backstop attempt the booking rule refuses is returned as
    a rejected RouterResult, not raised). Nothing changes
    when this is raised by quote/swap pre-checks."""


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


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_ENTRY_DOMAIN + _canonical(body)).hexdigest()


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _price_cents(currency, rnd):
    """Readable positive attested price for a currency, else
    None (a malformed round is a pre-check refusal here; the
    booking judge never sees a round this layer cannot price,
    so no round is burned on it)."""
    if not isinstance(rnd, dict):
        return None
    price = rnd.get("btc_usd_twap_cents" if currency == "USD"
                    else "btc_eur_derived_cents")
    return price if _is_int(price) and price > 0 else None


class Router:
    """Swap router over one bound AMM pool and one engine
    (see header). Takes ownership of both: set them up first
    (open the pool, open/mint the vaults), then route swaps
    through here so the journal evidences every routed swap."""

    def __init__(self, bound_pool, eng):
        if not isinstance(bound_pool, bound_amm.BoundAmm):
            raise RouterError("bound_pool is not a BoundAmm")
        if not isinstance(eng, engine.Engine):
            raise RouterError("eng is not an Engine")
        self._bound = bound_pool
        self._engine = eng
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
              mint_round, min_amount_out_cents=0):
        """Price both routes, mutating and booking nothing."""
        return self._quote(direction, amount_in_cents,
                           input_vault_id=input_vault_id,
                           output_vault_id=output_vault_id,
                           redeem_round=redeem_round,
                           mint_round=mint_round,
                           min_amount_out_cents=min_amount_out_cents)

    def _quote(self, direction, amount_in_cents, *,
               input_vault_id, output_vault_id, redeem_round,
               mint_round, min_amount_out_cents):
        input_currency, output_currency = self._currencies(direction)
        if not _is_int(amount_in_cents) or amount_in_cents <= 0:
            raise RouterError(
                "amount_in_cents is not a positive integer")
        if not _is_int(min_amount_out_cents) \
                or min_amount_out_cents < 0:
            raise RouterError(
                "min_amount_out_cents is not a non-negative integer")
        try:
            amm_quote = self._bound.quote(direction, amount_in_cents)
            amm_refusal = None
        except (bound_amm.BoundAmmError, amm.AmmError) as exc:
            # BoundAmm.quote delegates to the pool, whose
            # refusal is AmmError; an unopened pool refuses as
            # BoundAmmError. Both are the backstop handoff.
            amm_quote, amm_refusal = None, str(exc)
        backstop, backstop_refusal = self._backstop_quote(
            input_currency, output_currency, amount_in_cents,
            input_vault_id, output_vault_id, redeem_round,
            mint_round)
        chosen, net = self._choose(
            amm_quote.net_out_cents if amm_quote else None,
            backstop.net_out_cents if backstop else None,
            min_amount_out_cents)
        return RouterQuote(
            direction=direction, input_currency=input_currency,
            output_currency=output_currency,
            amount_in_cents=amount_in_cents,
            min_amount_out_cents=min_amount_out_cents,
            input_vault_id=input_vault_id,
            output_vault_id=output_vault_id,
            amm=amm_quote, amm_refusal=amm_refusal,
            backstop=backstop, backstop_refusal=backstop_refusal,
            chosen_route=chosen, net_out_cents=net)

    @staticmethod
    def _choose(amm_net, backstop_net, min_amount_out_cents):
        """Better net wins, tie to the AMM (header); a route
        below the caller's minimum is not a candidate."""
        amm_ok = amm_net is not None \
            and amm_net >= min_amount_out_cents
        backstop_ok = backstop_net is not None \
            and backstop_net >= min_amount_out_cents
        if amm_ok and (not backstop_ok or amm_net >= backstop_net):
            return ROUTE_AMM, amm_net
        if backstop_ok:
            return ROUTE_BACKSTOP, backstop_net
        return None, None

    def _backstop_quote(self, input_currency, output_currency,
                        amount_in_cents, input_vault_id,
                        output_vault_id, redeem_round, mint_round):
        """(BackstopQuote, None) or (None, refusal). Every
        refusal here is a pre-check: nothing is booked, so no
        round is burned by an attempt that cannot apply."""
        def refuse(reason):
            return None, reason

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
        redeem_price = _price_cents(input_currency, redeem_round)
        mint_price = _price_cents(output_currency, mint_round)
        if redeem_price is None or mint_price is None:
            return refuse(
                "a presented round carries no readable positive "
                "settlement price for its leg's currency")
        cet = lifecycle.cet_for_price(
            in_state["p0_cents"], in_state["mint_cents"],
            in_state["total_sats"], redeem_price)
        if cet is None:
            return refuse(
                f"redeem price {redeem_price} cents is outside "
                f"the input vault's CET range [0.5x, 2.0x] of "
                f"P0 {in_state['p0_cents']}; no CET exists for "
                "this round")
        redeem_fee = lifecycle.fee_sats(cet["user_sats"],
                                        lifecycle.REDEEM_FEE_BPS)
        user_net = cet["user_sats"] - redeem_fee
        collateral = lifecycle.collateral_sats(
            mint_price, out_state["mint_cents"])
        if collateral == 0:
            return refuse(
                "output collateral rounds to 0 sats; the output "
                "mint is too small at the presented price")
        mint_fee = lifecycle.fee_sats(collateral,
                                      lifecycle.MINT_FEE_BPS)
        if collateral + mint_fee > user_net:
            return refuse(
                f"redeem proceeds {user_net} sats cannot fund "
                f"the output vault: collateral {collateral} "
                f"sats plus mint fee {mint_fee} sats exceeds "
                "them; the output mint size is too large for "
                "this swap at the presented prices")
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
            leftover_sats=user_net - collateral - mint_fee,
            net_out_cents=out_state["mint_cents"]), None

    # -- execution -----------------------------------------------------

    def swap(self, direction, amount_in_cents, *,
             input_vault_id, output_vault_id, redeem_round,
             mint_round, stress_fired, breaker_active, now,
             min_amount_out_cents=0):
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
            min_amount_out_cents=min_amount_out_cents)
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
                bound_len, engine_len)
        return self._execute_backstop(
            quoted, redeem_round, mint_round,
            stress_fired=stress_fired,
            breaker_active=breaker_active, now=now,
            bound_len=bound_len, engine_len=engine_len)

    def _common_entry(self, quoted, redeem_round, mint_round,
                      bound_len, engine_len):
        return {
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
            "net_out_cents": quoted.net_out_cents}

    def _execute_amm(self, quoted, redeem_round, mint_round,
                     bound_len, engine_len):
        body = self._common_entry(quoted, redeem_round, mint_round,
                                  bound_len, engine_len)
        try:
            priced = self._bound.swap(
                quoted.direction, quoted.amount_in_cents,
                min_amount_out_cents=quoted.min_amount_out_cents)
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

    def _execute_backstop(self, quoted, redeem_round, mint_round,
                          *, stress_fired, breaker_active, now,
                          bound_len, engine_len):
        backstop = quoted.backstop
        # Trial the whole route on a clone first (header): the
        # real engine is touched only when both legs book, or
        # to record the one rejected leg.
        clone = engine.Engine.from_dict(self._engine.to_dict())
        try:
            trial_redeem = clone.redeem(
                backstop.input_vault_id, redeem_round,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now)
            trial_mint = clone.mint(
                backstop.output_vault_id, mint_round,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now) \
                if trial_redeem.applied else None
        except engine.EngineError as exc:
            raise RouterError(
                f"backstop route cannot apply: {exc}") from exc
        if not trial_redeem.applied:
            recorded = self._engine.redeem(
                backstop.input_vault_id, redeem_round,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now)
            self._require_same_verdict(recorded, trial_redeem)
            return RouterResult(False, ROUTE_BACKSTOP,
                                recorded.failures, recorded.booking_seq,
                                None, None, quoted)
        if not trial_mint.applied:
            recorded = self._engine.mint(
                backstop.output_vault_id, mint_round,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now)
            self._require_same_verdict(recorded, trial_mint)
            return RouterResult(False, ROUTE_BACKSTOP,
                                recorded.failures, recorded.booking_seq,
                                None, None, quoted)
        # Both legs booked on the clone against the same state;
        # execute on the real engine, where they book
        # identically, and require the quoted amounts.
        redeem = self._engine.redeem(
            backstop.input_vault_id, redeem_round,
            stress_fired=stress_fired,
            breaker_active=breaker_active, now=now)
        mint = self._engine.mint(
            backstop.output_vault_id, mint_round,
            stress_fired=stress_fired,
            breaker_active=breaker_active, now=now) \
            if redeem.applied else None
        if not redeem.applied or mint is None or not mint.applied:
            raise RouterError(
                "backstop legs booked on the trial clone but not "
                "on the real engine; state diverged under a "
                "single keeper, which must not happen")
        self._require_backstop_amounts(backstop, redeem.entry,
                                       mint.entry)
        body = self._common_entry(quoted, redeem_round, mint_round,
                                  bound_len, engine_len)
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
    def from_dict(cls, data):
        """Strict load (header): subsystems re-judged by their
        own loaders, every router entry replayed against the
        subsystem state at its quote time with both quotes and
        the route choice recomputed. Anything a live router
        could not have produced raises RouterError."""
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
        router = cls(bound_pool, eng)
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
        if fields is None or set(raw) != fields:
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
        probe._journal = []
        try:
            quoted = probe._quote(
                entry["direction"], entry["amount_in_cents"],
                input_vault_id=entry["input_vault_id"],
                output_vault_id=entry["output_vault_id"],
                redeem_round=entry["redeem_round"],
                mint_round=entry["mint_round"],
                min_amount_out_cents=entry["min_amount_out_cents"])
        except RouterError as exc:
            raise RouterError(
                f"stored swap does not re-quote: {exc}") from exc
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
