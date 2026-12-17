# SFD fractional backstop routing (audit M11 / v1.0 ruler B13):
# order-level fractions over Tier-1 bilateral vaults.
#
# The problem. router.py settles one whole vault into one
# pre-opened vault: an order that is not exactly an open
# vault's mint size has no mint/redeem backstop route at all
# (ADVERSARIAL_AUDIT_2026-12-17.md P6, M11). The audit's
# suggested shape -- a partial-redemption buffer pool on the
# rollup -- is NOT built here, deliberately: DECISIONS.md
# section 23 settled v1.0 as Tier 1 bilateral, non-fungible,
# no rollup holding vault BTC, holder and 2-of-2 key the same
# person. A buffer pool that can redeem part of someone's
# vault needs exactly the custody / fungible claim section 23
# rejected, so adopting M11's shape would silently reopen a
# decided architecture. A "break one vault, re-mint change"
# split was also considered and not chosen as the v1.0
# mechanism: every split redeems the whole vault (10 bp on
# the whole face), needs the hedge provider to co-open two
# new 2-of-2 vaults, charges two mint fees, and -- because
# fees come out of the proceeds -- cannot even fund the same
# total face without an explicit user top-up; resizing
# belongs at the weekly roll, where the vault is re-opened
# anyway, not inside a swap.
#
# The mechanism built instead, in two halves that only work
# together:
# (1) denomination_ladder(): a holding is opened as a binary
#     ladder of bilateral vaults (unit, 2u, 4u, ..., remainder)
#     instead of one large vault. Any order that is a multiple
#     of the unit, up to the whole holding, is then an exact
#     subset of whole vaults -- the same reason cash has
#     denominations, with log2(total/unit) vaults, not
#     total/unit. The unit is an economic choice, not a free
#     one: smaller unit, finer fractions, more DLC setups,
#     rolls and network fees (priced below, never hidden).
# (2) FractionalBackstopRouter: given an order and candidate
#     vault pairs, it quotes every candidate through the
#     existing Router (amount read from the engine vault,
#     never caller-asserted), selects the subset that fills
#     the most of the order without ever overfilling, then
#     executes each slice as an ordinary Router.swap. Every
#     existing property therefore survives per slice unchanged:
#     signed-round pricing only, quote-time booking validation,
#     trial-clone atomicity, the self-re-deriving journal, and
#     composed.py insurance hooks when the router has them.
#     This layer adds selection, explicit remainders and a
#     who-pays ledger; it invents no price, balance, token or
#     custody.
#
# Selection objective, fixed in advance: maximise filled
# input cents (never above the order -- overfill is not a
# fill), then maximise value after network fees (net output
# cents + leftover sats valued at the slice's own mint price,
# the router's effective value, minus the slice's network
# fees valued the same way), then fewer slices, then
# lexicographic vault ids, so the plan is deterministic.
# Candidates whose backstop does not quote, or where the AMM
# route wins, are excluded with the recorded reason: this is
# the backstop layer, and a pool that can fill an amount
# better is quoted whole through Router.swap by the caller --
# slicing through a live pool would reprice every later slice
# and make a pre-quoted plan a fiction. Duplicate vault ids
# or a round presented twice refuse the whole plan (a round
# books once ledger-wide; a vault counted twice is phantom
# liquidity), never a silent dedup.
#
# Who pays, per slice and in total (integer sats/cents only).
# The user pays the 10 bp redeem fee out of the CET user leg,
# the stability payable when hooks price one (plain-router
# plans record None, not a fake zero), the 10 bp mint fee and
# the user-side collateral out of the proceeds, and the
# network fees on top: network_fee_sats_per_operation is a
# required explicit input (an emulation estimate of one DLC
# vault operation's on-chain fee, two operations per slice;
# the engine models no chain, so no default is invented and
# zero must be said out loud). The hedge provider receives
# the CET HP leg of the old vault and must post the matching
# collateral side of each new vault -- HP consent per
# pre-opened output vault is a precondition, not something
# this layer can manufacture. Protocol fees are the existing
# redeem+mint fees, recorded where the existing code records
# them (engine fee balance plain, insurance keeper composed).
# No spread is charged by the backstop; the CET grid
# quantisation stays visible in each slice quote
# (redeem_price_cents vs cet_price_cents), and an undersized
# output vault is not a loss -- the leftover sats stay the
# user's and are in the ledger. Conservation is checked, not
# asserted in prose: CET user + HP == the vault total; CET
# user leg == redeem fee + stability paid + user collateral
# + mint fee + leftover; filled + remainder == the order.
#
# Remainders and failure, honestly. A remainder is a
# first-class result, never silently dropped or approximated:
# an order below the smallest vault, a non-multiple of the
# ladder unit, or insufficient vaults all plan with the exact
# unfilled cents, and execute() refuses a partial plan unless
# the caller says allow_partial=True. Cross-slice atomicity
# does NOT exist and is not claimed: slices are distinct
# vaults with distinct rounds, each preview-validated at plan
# time and re-quoted immediately before its swap, so under
# one keeper a planned slice should book -- but if one is
# refused or its quote moved, execution stops there and the
# result names the applied slices, the unexecuted ones and
# the true remainder, instead of pretending all-or-nothing
# across independent 2-of-2 vaults (no such L1 primitive is
# being emulated).
#
# Honest limits. Fractions are exact at the ladder unit, not
# arbitrary: partial redemption of a single bilateral vault
# remains impossible in Tier 1, and a holding opened as one
# large vault gains nothing until it is re-laddered at a roll.
# Output vaults must be pre-opened per candidate, sized by
# the caller, with a hedge provider matched; this layer opens
# no vaults and finds no counterparties, so "liquidity" here
# is only the candidates presented. Network fees are a
# caller estimate in emulation, not a measured chain fee, and
# are charged in the ledger but not deducted from collateral
# (the user funds them from their wallet, which no subsystem
# models). Candidate and search-state counts are capped
# fail-closed. Offline emulation only: no mainnet, no token,
# no real funds, no trading.

import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import booking  # noqa: E402
import router  # noqa: E402

MAX_CANDIDATES = 24
MAX_PLAN_STATES = 200_000
OPERATIONS_PER_SLICE = 2  # one redeem, one mint


class FractionalRouterError(router.RouterError):
    """Caller error, an unexecutable or tampered plan, or a
    conservation violation. Raised before anything books;
    a slice refused mid-execution is a recorded partial
    result, not this exception (header)."""


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def denomination_ladder(total_cents, unit_cents):
    """Vault sizes (cents) for a holding: unit, 2u, 4u, ...,
    remainder. Every multiple of unit_cents up to total_cents
    is an exact subset sum. Fail-closed on non-integers,
    non-positives, a unit above the total, or a total the unit
    does not divide (the caller picks a unit that does; a
    sub-unit stub vault would make the granularity claim
    false)."""
    if not _is_int(total_cents) or total_cents <= 0:
        raise FractionalRouterError(
            "total_cents is not a positive integer")
    if not _is_int(unit_cents) or unit_cents <= 0:
        raise FractionalRouterError(
            "unit_cents is not a positive integer")
    if unit_cents > total_cents:
        raise FractionalRouterError(
            "unit_cents exceeds total_cents; the ladder would "
            "be coarser than the holding")
    if total_cents % unit_cents:
        raise FractionalRouterError(
            f"total {total_cents} cents is not a multiple of "
            f"the unit {unit_cents} cents")
    sizes, remaining, step = [], total_cents, unit_cents
    while remaining > step:
        sizes.append(step)
        remaining -= step
        step *= 2
    sizes.append(remaining)
    if sum(sizes) != total_cents:
        raise FractionalRouterError("ladder does not sum to total")
    return tuple(sizes)


@dataclass(frozen=True)
class Candidate:
    """One presentable slice: an open input vault, a pre-opened
    unminted output vault, and the two distinct signed rounds
    for its legs. Amounts are never stated here -- they are
    read from the engine and the rounds."""

    input_vault_id: str
    output_vault_id: str
    redeem_round: dict
    mint_round: dict


@dataclass(frozen=True)
class Slice:
    candidate: Candidate
    quote: router.BackstopQuote
    input_total_sats: int
    network_fee_sats: int

    @property
    def network_fee_value_cents(self):
        return self.network_fee_sats * self.quote.mint_price_cents \
            // 100_000_000

    @property
    def value_cents(self):
        """Router effective value (net out + leftover) minus
        this slice's network fees, all at the slice's mint
        price, floored -- the selection objective's currency."""
        return self.quote.effective_value_cents \
            - self.network_fee_value_cents


@dataclass(frozen=True)
class Exclusion:
    input_vault_id: str
    output_vault_id: str
    reason: str


@dataclass(frozen=True)
class Ledger:
    """Who pays what, summed over the planned slices (header).
    stability_paid_sats is None when any slice priced none
    (plain router), never a fake zero."""

    order_cents: int
    filled_cents: int
    remainder_cents: int
    net_out_cents: int
    redeem_user_sats: int
    redeem_hp_sats: int
    redeem_fee_sats: int
    stability_paid_sats: int | None
    user_collateral_sats: int
    hp_collateral_sats: int
    mint_fee_sats: int
    leftover_sats: int
    network_fee_sats: int
    protocol_fees_sats: int
    value_cents_after_network: int


def _check_slice(slice_):
    q = slice_.quote
    stability = q.stability.paid_sats if q.stability else 0
    if q.redeem_user_sats + q.redeem_hp_sats \
            != slice_.input_total_sats:
        raise FractionalRouterError(
            f"slice {q.input_vault_id!r}: CET legs do not sum "
            "to the vault total")
    if q.redeem_user_sats != q.redeem_fee_sats + stability \
            + q.mint_collateral_sats_per_side + q.mint_fee_sats \
            + q.leftover_sats:
        raise FractionalRouterError(
            f"slice {q.input_vault_id!r}: user leg is not "
            "conserved across fees, stability, collateral and "
            "leftover")
    if q.leftover_sats < 0 or slice_.network_fee_sats < 0:
        raise FractionalRouterError(
            f"slice {q.input_vault_id!r}: negative leftover or "
            "network fee")


def _ledger(order_cents, slices):
    for s in slices:
        _check_slice(s)
    filled = sum(s.quote.amount_in_cents for s in slices)
    if filled > order_cents:
        raise FractionalRouterError(
            "plan overfills the order; overfill is not a fill")
    stability = None if any(s.quote.stability is None
                            for s in slices) else sum(
        s.quote.stability.paid_sats for s in slices)
    total = lambda field: sum(getattr(s.quote, field) for s in slices)
    ledger = Ledger(
        order_cents=order_cents, filled_cents=filled,
        remainder_cents=order_cents - filled,
        net_out_cents=total("net_out_cents"),
        redeem_user_sats=total("redeem_user_sats"),
        redeem_hp_sats=total("redeem_hp_sats"),
        redeem_fee_sats=total("redeem_fee_sats"),
        stability_paid_sats=stability,
        user_collateral_sats=total("mint_collateral_sats_per_side"),
        hp_collateral_sats=total("mint_collateral_sats_per_side"),
        mint_fee_sats=total("mint_fee_sats"),
        leftover_sats=total("leftover_sats"),
        network_fee_sats=sum(s.network_fee_sats for s in slices),
        protocol_fees_sats=total("redeem_fee_sats")
        + total("mint_fee_sats"),
        value_cents_after_network=sum(s.value_cents for s in slices))
    if ledger.filled_cents + ledger.remainder_cents != order_cents:
        raise FractionalRouterError("order is not conserved")
    return ledger


@dataclass(frozen=True)
class Plan:
    direction: str
    amount_in_cents: int
    slices: tuple
    exclusions: tuple
    ledger: Ledger
    now: int
    rate_bps: int | None
    stress_fired: bool
    breaker_active: bool
    min_total_out_cents: int
    network_fee_sats_per_operation: int

    @property
    def complete(self):
        return self.ledger.remainder_cents == 0


@dataclass(frozen=True)
class FractionalResult:
    plan: Plan
    applied: tuple          # router.RouterResult per applied slice
    applied_vault_ids: tuple
    unexecuted_vault_ids: tuple
    filled_applied_cents: int
    net_out_applied_cents: int
    remainder_cents: int    # order minus what actually applied
    stopped_reason: str | None

    @property
    def complete(self):
        return self.stopped_reason is None \
            and self.remainder_cents == 0


class FractionalBackstopRouter:
    """Plans and executes fractional backstop orders over one
    existing Router (header). Holds no state of its own: the
    router journal remains the evidence, one entry per slice."""

    def __init__(self, base_router):
        if not isinstance(base_router, router.Router):
            raise FractionalRouterError(
                "base_router is not a router.Router")
        self._router = base_router

    @property
    def router(self):
        return self._router

    def plan(self, direction, amount_in_cents, candidates, *,
             now, network_fee_sats_per_operation, rate_bps=None,
             stress_fired=False, breaker_active=False,
             min_total_out_cents=0):
        """Quote every candidate, select the best subset that
        does not overfill (header objective), book nothing."""
        if not _is_int(amount_in_cents) or amount_in_cents <= 0:
            raise FractionalRouterError(
                "amount_in_cents is not a positive integer")
        if not _is_int(now) or now < 0:
            raise FractionalRouterError(
                "now is not a non-negative integer")
        if not _is_int(network_fee_sats_per_operation) \
                or network_fee_sats_per_operation < 0:
            raise FractionalRouterError(
                "network_fee_sats_per_operation must be an "
                "explicit non-negative integer (zero said out "
                "loud, never a silent default)")
        if not _is_int(min_total_out_cents) \
                or min_total_out_cents < 0:
            raise FractionalRouterError(
                "min_total_out_cents is not a non-negative integer")
        if rate_bps is not None and not _is_int(rate_bps):
            raise FractionalRouterError("rate_bps is not an integer")
        for name, flag in (("stress_fired", stress_fired),
                           ("breaker_active", breaker_active)):
            if not isinstance(flag, bool):
                raise FractionalRouterError(f"{name} must be a boolean")
        if not isinstance(candidates, (list, tuple)) \
                or not all(isinstance(c, Candidate)
                           for c in candidates):
            raise FractionalRouterError(
                "candidates is not a list/tuple of Candidate")
        if len(candidates) > MAX_CANDIDATES:
            raise FractionalRouterError(
                f"{len(candidates)} candidates over the "
                f"{MAX_CANDIDATES} cap; present a ladder, not a "
                "warehouse")
        vault_ids, round_hashes = [], []
        for c in candidates:
            if not isinstance(c.input_vault_id, str) \
                    or not isinstance(c.output_vault_id, str):
                raise FractionalRouterError(
                    "candidate vault ids must be strings")
            vault_ids += [c.input_vault_id, c.output_vault_id]
            try:
                round_hashes += [booking.round_hash(c.redeem_round),
                                 booking.round_hash(c.mint_round)]
            except Exception as exc:
                raise FractionalRouterError(
                    f"candidate {c.input_vault_id!r} presents a "
                    f"round that is not strict JSON: {exc}") from exc
        if len(set(vault_ids)) != len(vault_ids):
            raise FractionalRouterError(
                "a vault id appears twice across candidates; a "
                "vault counted twice is phantom liquidity")
        if len(set(round_hashes)) != len(round_hashes):
            raise FractionalRouterError(
                "a round is presented twice; a round books once "
                "ledger-wide, so each slice needs its own rounds")

        slices, exclusions = [], []
        for c in candidates:
            state = self._router.engine.vault(c.input_vault_id)
            if state is None or not _is_int(state.get("mint_cents")):
                exclusions.append(Exclusion(
                    c.input_vault_id, c.output_vault_id,
                    "input vault is not open in the engine"))
                continue
            quoted = self._router.quote(
                direction, state["mint_cents"],
                input_vault_id=c.input_vault_id,
                output_vault_id=c.output_vault_id,
                redeem_round=c.redeem_round, mint_round=c.mint_round,
                now=now, rate_bps=rate_bps,
                breaker_active=breaker_active,
                stress_fired=stress_fired)
            if quoted.backstop is None:
                exclusions.append(Exclusion(
                    c.input_vault_id, c.output_vault_id,
                    quoted.backstop_refusal))
            elif quoted.chosen_route != router.ROUTE_BACKSTOP:
                exclusions.append(Exclusion(
                    c.input_vault_id, c.output_vault_id,
                    "the AMM route wins this amount; quote it "
                    "whole through Router.swap instead of slicing "
                    "through a live pool"))
            elif not _is_int(state.get("total_sats")):
                exclusions.append(Exclusion(
                    c.input_vault_id, c.output_vault_id,
                    "input vault carries no total_sats"))
            else:
                slices.append(Slice(
                    c, quoted.backstop, state["total_sats"],
                    OPERATIONS_PER_SLICE
                    * network_fee_sats_per_operation))

        chosen = self._select(amount_in_cents, slices)
        ledger = _ledger(amount_in_cents, chosen)
        if chosen and ledger.filled_cents > self._router.engine \
                .supply_cents(chosen[0].quote.input_currency):
            raise FractionalRouterError(
                "planned fill exceeds outstanding supply")
        return Plan(direction, amount_in_cents, chosen,
                    tuple(exclusions), ledger, now, rate_bps,
                    stress_fired, breaker_active,
                    min_total_out_cents,
                    network_fee_sats_per_operation)

    @staticmethod
    def _select(amount_in_cents, slices):
        """Exact subset selection (header objective). DP over
        reachable filled sums; capped fail-closed."""
        # sum -> (value, slice tuple), best per sum kept.
        states = {0: (0, ())}
        for s in slices:
            for filled, (value, picked) in list(states.items()):
                new = filled + s.quote.amount_in_cents
                if new > amount_in_cents:
                    continue
                candidate = (value + s.value_cents, picked + (s,))
                current = states.get(new)
                if current is None or _better(candidate, current):
                    states[new] = candidate
            if len(states) > MAX_PLAN_STATES:
                raise FractionalRouterError(
                    "subset search over the state cap; present "
                    "fewer or laddered candidates")
        best_filled = max(states)
        return tuple(sorted(
            states[best_filled][1],
            key=lambda s: s.quote.input_vault_id))

    def execute(self, plan, *, allow_partial=False):
        """Execute a plan slice by slice through Router.swap.
        Refuses before booking: a tampered/inconsistent plan, a
        partial plan without allow_partial, or a net below the
        plan minimum. A slice whose quote moved or whose
        booking is refused stops execution and is reported,
        with the true remainder (header)."""
        if not isinstance(plan, Plan):
            raise FractionalRouterError("plan is not a Plan")
        if not isinstance(allow_partial, bool):
            raise FractionalRouterError(
                "allow_partial must be a boolean")
        if _ledger(plan.amount_in_cents, plan.slices) != plan.ledger:
            raise FractionalRouterError(
                "plan ledger does not recompute from its slices; "
                "refusing a tampered or stale plan")
        for s in plan.slices:
            if s.network_fee_sats != OPERATIONS_PER_SLICE \
                    * plan.network_fee_sats_per_operation:
                raise FractionalRouterError(
                    "slice network fee does not match the plan")
        if plan.ledger.remainder_cents and not allow_partial:
            raise FractionalRouterError(
                f"plan fills {plan.ledger.filled_cents} of "
                f"{plan.amount_in_cents} cents, remainder "
                f"{plan.ledger.remainder_cents} cents; pass "
                "allow_partial=True to execute a partial fill "
                "knowingly")
        if plan.ledger.net_out_cents < plan.min_total_out_cents:
            raise FractionalRouterError(
                f"plan nets {plan.ledger.net_out_cents} cents, "
                f"below the minimum {plan.min_total_out_cents}")

        applied, stopped = [], None
        for s in plan.slices:
            c = s.candidate
            try:
                requoted = self._router.quote(
                    plan.direction, s.quote.amount_in_cents,
                    input_vault_id=c.input_vault_id,
                    output_vault_id=c.output_vault_id,
                    redeem_round=c.redeem_round,
                    mint_round=c.mint_round, now=plan.now,
                    rate_bps=plan.rate_bps,
                    breaker_active=plan.breaker_active,
                    stress_fired=plan.stress_fired)
            except router.RouterError as exc:
                stopped = f"slice {c.input_vault_id!r}: {exc}"
                break
            if requoted.backstop != s.quote \
                    or requoted.chosen_route != router.ROUTE_BACKSTOP:
                stopped = (
                    f"slice {c.input_vault_id!r}: quote moved or "
                    f"no longer routes to the backstop "
                    f"({requoted.backstop_refusal or requoted.chosen_route}); "
                    "stopping instead of executing a stale plan")
                break
            try:
                result = self._router.swap(
                    plan.direction, s.quote.amount_in_cents,
                    input_vault_id=c.input_vault_id,
                    output_vault_id=c.output_vault_id,
                    redeem_round=c.redeem_round,
                    mint_round=c.mint_round,
                    stress_fired=plan.stress_fired,
                    breaker_active=plan.breaker_active,
                    now=plan.now, rate_bps=plan.rate_bps)
            except router.RouterError as exc:
                stopped = f"slice {c.input_vault_id!r}: {exc}"
                break
            if not result.applied:
                stopped = (f"slice {c.input_vault_id!r}: booking "
                           f"refused ({'; '.join(result.failures)})")
                break
            applied.append(result)
        done = plan.slices[:len(applied)]
        filled = sum(s.quote.amount_in_cents for s in done)
        return FractionalResult(
            plan=plan, applied=tuple(applied),
            applied_vault_ids=tuple(s.quote.input_vault_id
                                    for s in done),
            unexecuted_vault_ids=tuple(
                s.quote.input_vault_id
                for s in plan.slices[len(applied):]),
            filled_applied_cents=filled,
            net_out_applied_cents=sum(s.quote.net_out_cents
                                      for s in done),
            remainder_cents=plan.amount_in_cents - filled,
            stopped_reason=stopped)


def _better(candidate, current):
    """Same filled sum: more value after network fees, then
    fewer slices, then lexicographic ids (deterministic)."""
    if candidate[0] != current[0]:
        return candidate[0] > current[0]
    if len(candidate[1]) != len(current[1]):
        return len(candidate[1]) < len(current[1])
    ids = lambda picked: tuple(sorted(
        s.quote.input_vault_id for s in picked))
    return ids(candidate[1]) < ids(current[1])
