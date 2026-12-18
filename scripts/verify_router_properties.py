#!/usr/bin/env python3
"""Exhaustive property verification of the SFD swap router.

Phase 3 preparation (ROADMAP.md: formal verification), seventh
part, done locally ahead of that phase and mirroring
scripts/verify_cadence_properties.py and its predecessors.
This is property verification over broad deterministic grids
-- it is NOT a formal proof and NOT an independent audit;
both Phase 3 audits and any mainnet step remain future and
owner-gated.

The subject is prototype/router.py, the Phase 2 layer that
quotes the bound AMM route and the mint/redeem backstop route
(whitepaper sections 4.1, 4.2, 4.5; DECISIONS.md section 10
for the breaker swap pause) and executes the better net.
Unlike its predecessors the router is not a pure math module:
it owns a bound pool and an engine. What is verified here is
its pure decision core and its quote surface, which is pure
with respect to that state (a quote books and mutates
nothing -- itself checked below against a full state
snapshot): route choice, backstop pricing from the two
presented rounds, every pre-check refusal class, hook-mode
stability pricing, and the breaker-paused AMM quote. A small
number of executions check that execution applies exactly
what the quote priced, atomically; the booking rule, the
AMM swap math and the CET split themselves belong to their
own modules (booking.py, amm.py/bound_amm.py, lifecycle.py)
and are not re-verified here beyond the relations the
router's own specification states about their outputs.

The oracle is the specification, not the implementation:
route-choice relations (better net wins, tie to the AMM, a
route below the caller's minimum is not a candidate, no
candidate means no route); accounting identities (redeem
proceeds split into user net plus the 0.10% fee, user net
split into output collateral plus the 0.10% mint fee plus
leftover, CET user plus HP shares exhaust the vault total);
spec bounds judged with exact rational arithmetic (each
0.10% fee is the floor of one-thousandth of its base, the
collateral is the floor of mint_cents * 1e8 / price, the CET
price lies in [0.5x, 2.0x] of P0 on steps 0..300); the
backstop net is the pre-opened output vault's fixed mint
size, never a price-derived amount; monotonicity between
paired quotes (redeem price, mint price, output mint size,
caller minimum, stability payable); exact one-step flips at
the fundability, minimum, CET-range and zero-collateral
boundaries; and refusal classes with their spec implications.
No router formula is reimplemented as its own oracle: amounts
are observed values judged by identities, bounds and paired
relations.

Honest scope: quoting judges no signature, tier or freshness
(measured below, not asserted away) -- execution prices come
only from booked rounds, and the booking judge is outside
this module. The leftover sats are not counted in the
backstop net (measured), so route choice compares cents
only. Balances are ledger numbers in one process: no rollup,
no token, no real funds, no user wallet balances. Signet/test
design only: no mainnet, no token, no real funds.

Usage: python3 scripts/verify_router_properties.py
Exit 0 iff every property holds; nonzero with a counterexample
otherwise. Standard library only, deterministic.
"""

import copy
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype" / "oracle"))

import amm  # noqa: E402
import attestation_v2  # noqa: E402
import bound_amm  # noqa: E402
import engine  # noqa: E402
import lifecycle  # noqa: E402
import oracle  # noqa: E402
import router  # noqa: E402
import stress_twap  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

# Specification literals, by hand from the whitepaper and the
# router header: 0.10% mint and redeem fees (section 4.1),
# CET grid [0.5x, 2.0x] of P0 on 301 steps plus tail 302
# above the cap (quote v2; 301 below the floor is gap_settle's
# exit, refused by name), 1e8 sats per BTC.
SPEC_FEE_BPS = 10
SPEC_CET_STEPS = 301
SPEC_SATS_PER_BTC = 100_000_000

NOW = 1_796_990_000
ORACLE_SET_ID = "ab" * 32
TIER_SECRETS = {"normal": (11).to_bytes(32, "big"),
                "stress": (13).to_bytes(32, "big")}
TIER_PUBKEYS = {t: pubkey_from_secret(s)
                for t, s in TIER_SECRETS.items()}
USER_KEY = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c"
    "709ee5")
HP_KEY = bytes.fromhex(
    "02f9308a019258c31049344f85a89d5229b531c845836f99b08601f113b"
    "ce036f9")
USD = 100
BASE = 90_000 * USD
EUR_CENTS = 46_296_296
USD_CENTS = 50_000_000
TERMS = dict(cl_base_cents=EUR_CENTS, cl_quote_cents=USD_CENTS,
             cl_range_bps=10, ss_base_cents=EUR_CENTS,
             ss_quote_cents=USD_CENTS, ss_amplification=100)
SMALL_TERMS = dict(cl_base_cents=925, cl_quote_cents=1_000,
                   cl_range_bps=10, ss_base_cents=925,
                   ss_quote_cents=1_000, ss_amplification=100)
AMOUNT = 1_000_000        # 10,000.00 SATEUR input vault
OUT_MINT = 1_070_000      # 10,700.00 SATUSD output vault

PRICE_FIELD = {"USD": "btc_usd_twap_cents",
               "EUR": "btc_eur_derived_cents"}


class Results:
    """Per-property check counts, worst measured values, failures.

    Refusals are counted separately (self.refusals) and never
    counted as passes of a property."""

    def __init__(self):
        self.counts = {}
        self.worst = {}
        self.worst_max = {}
        self.worst_min = {}
        self.refusals = {}
        self.failures = []

    def check(self, name, ok, counterexample=""):
        self.counts[name] = self.counts.get(name, 0) + 1
        if not ok and len(self.failures) < 20:
            self.failures.append((name, counterexample))
        return ok

    def measure(self, name, value, description):
        value = abs(Fraction(value))
        if name not in self.worst or value > self.worst[name][0]:
            self.worst[name] = (value, description)

    def measure_max(self, name, value, description):
        value = Fraction(value)
        if name not in self.worst_max or value > self.worst_max[name][0]:
            self.worst_max[name] = (value, description)

    def measure_min(self, name, value, description):
        value = Fraction(value)
        if name not in self.worst_min or value < self.worst_min[name][0]:
            self.worst_min[name] = (value, description)

    def refuse(self, kind):
        self.refusals[kind] = self.refusals.get(kind, 0) + 1


# ----------------------------------------------------------------
# Fixtures: signed rounds and routers, built exactly as
# prototype/tests/test_router.py builds them (no signing
# shortcut). A quote judges no signature, so the price grids
# below present copies of these rounds with the leg's price
# field moved -- the amounts a quote prices from that price,
# which is the surface under verification.
# ----------------------------------------------------------------

def selection(stress=False, breaker=False):
    if stress and breaker:
        return stress_twap.select_attested_price(
            63_000 * USD, 44_100 * USD, 53_550 * USD, 4_646_250,
            76_500 * USD)
    if stress:
        return stress_twap.select_attested_price(
            BASE, 63_000 * USD, 76_500 * USD, 66_375 * USD, BASE)
    return stress_twap.select_attested_price(
        BASE, 92_000 * USD, 91_000 * USD, None,
        70_000 * USD if breaker else BASE)


def signed(sel=None, tier="normal", **overrides):
    kwargs = dict(
        selection=sel if sel is not None else selection(),
        twap_end=NOW,
        btc_usd_spot_prices={"coinbase": 90_010.0,
                             "kraken": 89_990.0,
                             "bitstamp": 90_000.0},
        btc_eur_spot_prices={"coinbase": 83_340.0,
                             "kraken": 83_330.0,
                             "bitstamp": 83_333.33},
        eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                        "bitstamp": 1.0801},
        ecb_date="2026-12-10", threshold_tier=tier,
        oracle_set_id=ORACLE_SET_ID, now=NOW)
    kwargs.update(overrides)
    sel = kwargs["selection"]
    if hasattr(sel, "twap_end") \
            and kwargs["twap_end"] != sel.twap_end:
        # A time-shifted amm_rate fixture is a real 300s
        # selector window ending at the requested minute (same
        # flat price); the builder refuses an amm_rate price
        # signed under any window but its own.
        end = kwargs["twap_end"] - (kwargs["twap_end"] % 60)
        sel = stress_twap.select_amm_rate(
            [(end - 300 + 60 * i, sel.attested_price_cents)
             for i in range(6)])
        kwargs.update(selection=sel, twap_end=sel.twap_end)
    rnd, halts = attestation_v2.build_round_v2(**kwargs)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS[tier])


def amm_selection(stress=False, breaker=False):
    # Same attested price, produced by the real 300s
    # selector over a flat per-minute grid window;
    # selections are spec-shaped and refuse a forged
    # window. Stress/breaker stay the keeper's hourly
    # readings, passed explicitly by callers at booking.
    price = selection(stress, breaker).attested_price_cents
    end = NOW - (NOW % 60)
    return stress_twap.select_amm_rate(
        [(end - 300 + 60 * i, price) for i in range(6)])


def make_router(terms=TERMS, out_mint=OUT_MINT, open_pool=True,
                in_currency="EUR", in_mint=AMOUNT,
                out_currency="USD", hooks=None):
    pool = bound_amm.BoundAmm(
        "pool-eur-usd", "EUR", "USD", oracle_set_id=ORACLE_SET_ID,
        tier_pubkeys=TIER_PUBKEYS)
    if open_pool:
        result = pool.open(signed(amm_selection()),
                           stress_fired=False, breaker_active=False,
                           now=NOW, **terms)
        assert result.applied, result.failures
    eng = engine.Engine()
    eng.open_vault("in-vault", currency=in_currency,
                   mint_cents=in_mint, user_pubkey=USER_KEY,
                   hp_pubkey=HP_KEY, oracle_set_id=ORACLE_SET_ID,
                   tier_pubkeys=TIER_PUBKEYS)
    minted = eng.mint("in-vault", signed(twap_end=NOW - 300),
                      stress_fired=False, breaker_active=False,
                      now=NOW)
    assert minted.applied, minted.failures
    eng.open_vault("out-vault", currency=out_currency,
                   mint_cents=out_mint, user_pubkey=USER_KEY,
                   hp_pubkey=HP_KEY, oracle_set_id=ORACLE_SET_ID,
                   tier_pubkeys=TIER_PUBKEYS)
    if hooks is None:
        return router.Router(pool, eng)
    return router.Router(pool, eng, stability_payable_fn=hooks[0],
                         leg_fn=hooks[1])


REDEEM_ROUND = signed(twap_end=NOW - 60)
MINT_ROUND = signed(twap_end=NOW - 120)


def priced_round(base, currency, price_cents):
    rnd = copy.deepcopy(base)
    rnd[PRICE_FIELD[currency]] = price_cents
    return rnd


# ----------------------------------------------------------------
# Relational wrappers
# ----------------------------------------------------------------

def choice_relations(r, name, amm_net, backstop_net, minimum,
                     chosen, net, where, backstop_effective=None):
    """Spec route choice (header): better net wins, tie to the
    AMM, below the caller's minimum is not a candidate, no
    candidate means no route and no net."""
    candidates = {}
    if amm_net is not None and amm_net >= minimum:
        candidates[router.ROUTE_AMM] = amm_net
    if backstop_net is not None and backstop_net >= minimum:
        candidates[router.ROUTE_BACKSTOP] = backstop_net
    r.check(f"{name}_choice_candidate_set",
            (chosen is None) == (not candidates)
            and (net is None) == (chosen is None), where)
    if chosen is not None:
        r.check(f"{name}_choice_net_is_chosen_route",
                candidates.get(chosen) == net and net >= minimum,
                where)
        values = dict(candidates)
        if router.ROUTE_BACKSTOP in values and backstop_effective is not None:
            values[router.ROUTE_BACKSTOP] = backstop_effective
        r.check(f"{name}_choice_net_is_best_candidate",
                values[chosen] == max(values.values()), where)
        if amm_net is not None and amm_net == values.get(router.ROUTE_BACKSTOP) \
                and amm_net >= minimum:
            r.check(f"{name}_choice_tie_to_amm",
                    chosen == router.ROUTE_AMM, where)


def quote_call(r, rt, direction, amount, redeem_price, mint_price,
               *, minimum=0, out_mint=OUT_MINT, breaker=False,
               now=None, rate_bps=None, in_vault="in-vault",
               out_vault="out-vault", redeem_round=None,
               mint_round=None):
    """Quote once and check the spec relations between the
    presented prices, the vault terms and the quote."""
    in_currency, out_currency = (
        ("EUR", "USD") if direction == amm.BASE_TO_QUOTE
        else ("USD", "EUR"))
    if redeem_round is None:
        redeem_round = priced_round(REDEEM_ROUND, in_currency,
                                    redeem_price)
    if mint_round is None:
        mint_round = priced_round(MINT_ROUND, out_currency,
                                  mint_price)
    # Price grids mutate signed fields: math surface only,
    # validation judged separately in execution/breaker checks.
    quoted = rt._quote(direction, amount, input_vault_id=in_vault,
                      output_vault_id=out_vault,
                      redeem_round=redeem_round,
                      mint_round=mint_round,
                      min_amount_out_cents=minimum, now=now,
                      rate_bps=rate_bps, breaker_active=breaker,
                      validate_rounds=False)
    where = (f"dir={direction} amount={amount} "
             f"redeem_price={redeem_price} mint_price={mint_price} "
             f"min={minimum} out_mint={out_mint} breaker={breaker}")
    r.check("quote_exactly_one_verdict_per_route",
            (quoted.amm is None) != (quoted.amm_refusal is None)
            and (quoted.backstop is None)
            != (quoted.backstop_refusal is None), where)
    r.check("quote_echoes_inputs",
            quoted.direction == direction
            and quoted.input_currency == in_currency
            and quoted.output_currency == out_currency
            and quoted.amount_in_cents == amount
            and quoted.min_amount_out_cents == minimum
            and quoted.input_vault_id == in_vault
            and quoted.output_vault_id == out_vault, where)
    choice_relations(
        r, "quote",
        quoted.amm.net_out_cents if quoted.amm else None,
        quoted.backstop.net_out_cents if quoted.backstop else None,
        minimum, quoted.chosen_route, quoted.net_out_cents, where,
        quoted.backstop.effective_value_cents if quoted.backstop else None)
    backstop = quoted.backstop
    if backstop is not None:
        in_state = rt.engine.vault(in_vault)
        p0, total = in_state["p0_cents"], in_state["total_sats"]
        r.check("backstop_net_is_fixed_mint_size",
                backstop.net_out_cents == out_mint
                and backstop.amount_in_cents == amount
                and backstop.redeem_price_cents == redeem_price
                and backstop.mint_price_cents == mint_price, where)
        r.check("backstop_redeem_accounting",
                backstop.redeem_user_net_sats
                == backstop.redeem_user_sats
                - backstop.redeem_fee_sats
                and backstop.redeem_user_sats
                + backstop.redeem_hp_sats == total
                and backstop.redeem_user_sats >= 0
                and backstop.redeem_hp_sats >= 0, where)
        # 0.10% fees are floors of one-thousandth of the base:
        # fee <= base/1000 < fee + 1, exact rational bounds.
        for fee, base in ((backstop.redeem_fee_sats,
                           backstop.redeem_user_sats),
                          (backstop.mint_fee_sats,
                           backstop.mint_collateral_sats_per_side)):
            exact = Fraction(base * SPEC_FEE_BPS, 10_000)
            r.check("backstop_fee_is_spec_floor",
                    fee <= exact < fee + 1 and fee >= 0, where)
        # Collateral is the floor of mint * 1e8 / price.
        exact_collateral = Fraction(
            out_mint * SPEC_SATS_PER_BTC, mint_price)
        collateral = backstop.mint_collateral_sats_per_side
        r.check("backstop_collateral_is_spec_floor",
                collateral >= 1
                and collateral <= exact_collateral < collateral + 1,
                where)
        r.check("backstop_cet_in_spec_range",
                (0 <= backstop.cet_step < SPEC_CET_STEPS
                 or backstop.cet_step == 302)
                and backstop.quote_version == 2
                and (backstop.cet_step == 302)
                == (backstop.outcome_kind == "tail_above_cap_302")
                and (backstop.boundary_price_cents is not None)
                == (backstop.cet_step == 302)
                and Fraction(p0, 2) - 1 <= backstop.cet_price_cents
                <= 2 * p0 + 1, where)
        stability = backstop.stability
        fundable_from = (stability.user_net_after_stability_sats
                         if stability
                         else backstop.redeem_user_net_sats)
        r.check("backstop_fundability_accounting",
                backstop.leftover_sats >= 0
                and fundable_from == collateral
                + backstop.mint_fee_sats + backstop.leftover_sats,
                where)
        if stability is not None:
            r.check("backstop_stability_accounting",
                    stability.paid_sats <= stability.payable_sats
                    and stability.paid_sats
                    <= backstop.redeem_user_net_sats
                    and (stability.paid_sats
                         == stability.payable_sats
                         or stability.paid_sats
                         == backstop.redeem_user_net_sats)
                    and stability.user_net_after_stability_sats
                    == backstop.redeem_user_net_sats
                    - stability.paid_sats, where)
        r.measure_max("measured_backstop_leftover_sats",
                      backstop.leftover_sats, where)
    return quoted


def refusal_class(refusal):
    for needle, kind in (
            ("distinct vault ids", "vault_ids"),
            ("not open in the engine", "vault_unknown"),
            ("vault, not", "vault_currency"),
            ("not open; only a minted", "input_status"),
            ("not unminted", "output_status"),
            ("whole vaults only", "amount_not_mint_size"),
            ("supply is below", "supply_below_amount"),
            ("not strict JSON", "round_not_json"),
            ("distinct rounds", "same_round"),
            ("no readable positive", "unreadable_price"),
            # Quote v2: the only CET refusal left is tail 301
            # below the floor, named as gap_settle's exit.
            ("tail outcome 301", "cet_out_of_range"),
            ("rounds to 0 sats", "zero_collateral"),
            ("cannot fund", "unfundable")):
        if needle in refusal:
            return kind
    return None


# ----------------------------------------------------------------
# Pure decision core: _choose, _price_cents, constants
# ----------------------------------------------------------------

def check_constants(r):
    r.check("constants",
            router.ROUTE_AMM == "amm"
            and router.ROUTE_BACKSTOP == "mint_redeem"
            and router.ROUTER_VERSION == 1
            and router.GENESIS_PREV_HASH == "0" * 64)
    r.check("constants",
            lifecycle.MINT_FEE_BPS == SPEC_FEE_BPS
            and lifecycle.REDEEM_FEE_BPS == SPEC_FEE_BPS
            and lifecycle.CET_COUNT == SPEC_CET_STEPS
            and lifecycle.SATS_PER_BTC == SPEC_SATS_PER_BTC)


def check_choose_grid(r, reduced):
    step = 100 if reduced else 25
    values = [None] + list(range(0, 2_001, step)) \
        + [999_999, 10**12]
    minimums = [0, 1, 500, 1_000, 1_500, 2_000, 2_001, 10**6]
    for amm_net in values:
        for backstop_net in values:
            for minimum in minimums:
                chosen, net = router.Router._choose(
                    amm_net, backstop_net, minimum)
                choice_relations(
                    r, "choose", amm_net, backstop_net, minimum,
                    chosen, net,
                    f"amm={amm_net} backstop={backstop_net} "
                    f"min={minimum}")
    # Monotonicity between paired calls: raising one route's
    # net never lowers the chosen net; raising the minimum
    # never raises it and never revives a route.
    for backstop_net in (None, 0, 1_000):
        prev_net = -1
        for amm_net in range(0, 2_001, 50):
            _, net = router.Router._choose(amm_net, backstop_net, 0)
            r.check("choose_monotone_in_amm_net",
                    net is not None and net >= prev_net,
                    f"amm={amm_net} backstop={backstop_net}")
            prev_net = net
    for amm_net, backstop_net in ((1_500, 1_000), (1_000, 1_500),
                                  (1_000, 1_000), (None, 1_000),
                                  (1_000, None), (None, None)):
        prev_net = None
        for minimum in range(0, 2_001, 25):
            chosen, net = router.Router._choose(
                amm_net, backstop_net, minimum)
            r.check("choose_antitone_in_minimum",
                    prev_net is None or net is None
                    or net <= prev_net,
                    f"amm={amm_net} backstop={backstop_net} "
                    f"min={minimum}")
            if net is not None:
                prev_net = net
            # Exact flip: at minimum == best net the route is
            # still a candidate; one cent above, none is.
        best = max([n for n in (amm_net, backstop_net)
                    if n is not None], default=None)
        if best is not None:
            at = router.Router._choose(amm_net, backstop_net, best)
            above = router.Router._choose(
                amm_net, backstop_net, best + 1)
            r.check("choose_minimum_boundary_flip",
                    at[1] == best and above == (None, None),
                    f"amm={amm_net} backstop={backstop_net}")


def check_price_cents_grid(r, reduced):
    good = [1, 2, 100, 8_425_146, 10**15]
    bad = [0, -1, -10**12, True, False, 1.5, 100.0, "100", None,
           [100], {"x": 100}]
    for currency in ("USD", "EUR"):
        field = PRICE_FIELD[currency]
        for price in good:
            r.check("price_cents_reads_leg_field",
                    router._price_cents(currency, {field: price})
                    == price,
                    f"{currency} {price}")
            # The other leg's field is ignored for this leg.
            other = PRICE_FIELD["EUR" if currency == "USD"
                                else "USD"]
            r.check("price_cents_ignores_other_field",
                    router._price_cents(
                        currency, {field: price, other: 7}) == price,
                    f"{currency} {price}")
        for price in bad:
            r.check("price_cents_refuses_malformed",
                    router._price_cents(currency, {field: price})
                    is None,
                    f"{currency} {price!r}")
        r.check("price_cents_refuses_missing",
                router._price_cents(currency, {}) is None, currency)
    for rnd in (None, 100, "round", [1], True):
        r.check("price_cents_refuses_non_dict",
                router._price_cents("USD", rnd) is None, repr(rnd))
    # Measured: any currency other than USD reads the EUR
    # field. Only EUR/USD reach this helper (the pool's two
    # currencies), so the fallback is unreachable in routing,
    # but it is recorded rather than assumed away.
    r.check("measured_price_cents_unknown_currency_reads_eur",
            router._price_cents(
                "BRL", {"btc_eur_derived_cents": 123,
                        "btc_usd_twap_cents": 456}) is None)
    r.measure_max("measured_price_cents_fallback_currencies", 1,
                  "non-USD currency reads btc_eur_derived_cents; "
                  "unreachable via the EUR/USD pool")
    for value, is_int in ((0, True), (1, True), (-5, True),
                          (True, False), (False, False),
                          (1.0, False), ("1", False),
                          (None, False)):
        r.check("is_int_rejects_bool_and_non_int",
                router._is_int(value) == is_int, repr(value))


# ----------------------------------------------------------------
# Quote grids over presented prices
# ----------------------------------------------------------------

def check_quote_price_grids(r, reduced):
    rt = make_router()
    snapshot = copy.deepcopy(rt.to_dict())
    in_state = rt.engine.vault("in-vault")
    p0 = in_state["p0_cents"]
    base = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT,
                      REDEEM_ROUND["btc_eur_derived_cents"],
                      MINT_ROUND["btc_usd_twap_cents"])
    amm_net = base.amm.net_out_cents
    r.check("measured_base_quote_routes",
            base.chosen_route == router.ROUTE_AMM
            and base.backstop.net_out_cents == OUT_MINT
            and amm_net > OUT_MINT,
            f"amm={amm_net} backstop={OUT_MINT}")
    # The leftover at the presented cross is real value the
    # route choice does not count (header): measured as a
    # share of the redeem proceeds.
    r.measure_max(
        "measured_leftover_share_of_proceeds",
        Fraction(base.backstop.leftover_sats,
                 base.backstop.redeem_user_net_sats),
        f"leftover {base.backstop.leftover_sats} of "
        f"{base.backstop.redeem_user_net_sats} sats not counted "
        "in the backstop net cents")

    # Two-dimensional redeem x mint price grid. The AMM net is
    # priced at the pool centre only: constant across every
    # presented round pair (measured relation).
    redeem_bps = range(4_000, 21_001, 1_000 if reduced else 250)
    mint_prices = range(4_000_000, 16_000_001,
                        1_000_000 if reduced else 250_000)
    quoted_count = refused = 0
    for bps in redeem_bps:
        redeem_price = p0 * bps // 10_000
        for mint_price in mint_prices:
            quoted = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT,
                                redeem_price, mint_price)
            r.check("quote_amm_net_independent_of_rounds",
                    quoted.amm is not None
                    and quoted.amm.net_out_cents == amm_net,
                    f"bps={bps} mint_price={mint_price}")
            if quoted.backstop is not None:
                quoted_count += 1
                r.check("quote_backstop_net_price_independent",
                        quoted.backstop.net_out_cents == OUT_MINT,
                        f"bps={bps} mint_price={mint_price}")
            else:
                refused += 1
                kind = refusal_class(quoted.backstop_refusal)
                r.check("quote_grid_refusal_class_known",
                        kind in ("cet_out_of_range", "unfundable"),
                        f"bps={bps} mint_price={mint_price} "
                        f"refusal={quoted.backstop_refusal}")
                if kind == "cet_out_of_range":
                    # V2 refuses only below the floor (301);
                    # above the cap quotes tail 302.
                    r.check(
                        "quote_cet_refusal_implies_outside_range",
                        2 * redeem_price < p0 + 2,
                        f"redeem_price={redeem_price} p0={p0}")
                r.refuse(f"quote_grid_{kind}")
    r.measure_max("measured_quote_grid_backstop_quoted", quoted_count,
                  "of the redeem x mint price grid")
    r.measure_max("measured_quote_grid_backstop_refused", refused,
                  "CET-range or unfundable, counted separately")

    # Fine redeem sweep at a fixed mint price: CET step
    # non-decreasing (302 last), user sats non-increasing in
    # redeem price; CET refusal only below the floor.
    prev_step, prev_user = -1, None
    step_bps = 50 if reduced else 10
    for bps in range(4_500, 20_501, step_bps):
        redeem_price = p0 * bps // 10_000
        quoted = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT,
                            redeem_price, 9_100_000)
        if quoted.backstop is None:
            kind = refusal_class(quoted.backstop_refusal)
            r.check("redeem_sweep_refusal_only_outside_or_unfunded",
                    kind in ("cet_out_of_range", "unfundable"),
                    f"bps={bps} refusal={quoted.backstop_refusal}")
            r.refuse(f"redeem_sweep_{kind}")
            continue
        backstop = quoted.backstop
        r.check("redeem_sweep_step_monotone",
                backstop.cet_step >= prev_step, f"bps={bps}")
        if prev_user is not None:
            r.check("redeem_sweep_user_sats_antitone",
                    backstop.redeem_user_sats <= prev_user,
                    f"bps={bps}")
        prev_step, prev_user = backstop.cet_step, \
            backstop.redeem_user_sats
    # Exact CET boundaries, quote v2: 2.0x P0 is grid step
    # 300, one cent above is tail 302 at the SAME split (or
    # either refuses only as unfundable -- here the mint price
    # makes both fundable); the rounded 0.5x floor quotes, one
    # cent below refuses as tail 301.
    floor_price = (p0 + 1) // 2
    for price, in_range in ((floor_price, True),
                            (floor_price - 1, False),
                            (2 * p0, True), (2 * p0 + 1, True)):
        quoted = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT,
                            price, 10**12)
        kind = refusal_class(quoted.backstop_refusal) \
            if quoted.backstop is None else None
        r.check("cet_range_boundary_flip",
                (kind != "cet_out_of_range") == in_range,
                f"price={price} p0={p0} kind={kind}")
    cap_quote = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT,
                           2 * p0, 10**12).backstop
    tail_quote = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT,
                            2 * p0 + 1, 10**12).backstop
    far_quote = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT,
                           10 * p0, 10**12).backstop
    r.check("cet_range_boundary_flip",
            cap_quote is not None and tail_quote is not None
            and far_quote is not None
            and (cap_quote.cet_step, tail_quote.cet_step,
                 far_quote.cet_step) == (300, 302, 302)
            and len({(q.redeem_user_sats, q.redeem_hp_sats,
                      q.redeem_fee_sats, q.redeem_user_net_sats)
                     for q in (cap_quote, tail_quote,
                               far_quote)}) == 1,
            "one cent across the cap, or any higher price, "
            "changes proceeds by exactly 0 sats")
    r.measure_max("measured_cet_cap_price_cents", 2 * p0,
                  "redeem price at exactly 2.0x P0 is step 300; "
                  "one cent above is tail 302, same split")

    # Fine mint sweep at P0: collateral non-increasing,
    # leftover non-decreasing, fundability monotone -- the
    # refusal flips to a quote exactly once as mint price
    # rises (cheaper output collateral).
    prev_collateral, prev_leftover = None, None
    seen_quoted = False
    flips = 0
    was_quoted = False
    step_price = 50_000 if reduced else 10_000
    for mint_price in range(1_000_000, 20_000_001, step_price):
        quoted = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT,
                            p0, mint_price)
        is_quoted = quoted.backstop is not None
        if is_quoted and not was_quoted and mint_price > 1_000_000:
            flips += 1
        if is_quoted:
            seen_quoted = True
            backstop = quoted.backstop
            if prev_collateral is not None:
                r.check("mint_sweep_collateral_antitone",
                        backstop.mint_collateral_sats_per_side
                        <= prev_collateral,
                        f"mint_price={mint_price}")
                r.check("mint_sweep_leftover_monotone",
                        backstop.leftover_sats >= prev_leftover,
                        f"mint_price={mint_price}")
            prev_collateral = \
                backstop.mint_collateral_sats_per_side
            prev_leftover = backstop.leftover_sats
        else:
            r.check("mint_sweep_no_unquote_after_quote",
                    not seen_quoted,
                    f"mint_price={mint_price} "
                    f"refusal={quoted.backstop_refusal}")
            r.refuse("mint_sweep_unfundable")
        was_quoted = is_quoted
    r.check("mint_sweep_fundability_single_flip", flips == 1,
            f"flips={flips}")

    # Zero-collateral boundary: collateral floors to 0 exactly
    # when mint_price > out_mint * 1e8; at equality it is
    # 1 sat and the route quotes.
    threshold = OUT_MINT * SPEC_SATS_PER_BTC
    at = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT, p0, threshold)
    above = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT, p0,
                       threshold + 1)
    r.check("zero_collateral_boundary_flip",
            at.backstop is not None
            and at.backstop.mint_collateral_sats_per_side == 1
            and above.backstop is None
            and refusal_class(above.backstop_refusal)
            == "zero_collateral",
            f"threshold={threshold}")
    r.measure_max("measured_zero_collateral_mint_price_cents",
                  threshold + 1,
                  "first mint price whose output collateral "
                  "rounds to 0 sats")

    # Caller-minimum sweep at the base cross: the AMM nets
    # more, so the choice flips AMM -> none at amm_net + 1 and
    # the backstop is never chosen by raising the minimum
    # (measured: a minimum cannot promote the worse route).
    transitions = []
    prev_route = None
    step_min = 5_000 if reduced else 1_000
    for minimum in range(0, 1_200_001, step_min):
        quoted = quote_call(
            r, rt, amm.BASE_TO_QUOTE, AMOUNT,
            REDEEM_ROUND["btc_eur_derived_cents"],
            MINT_ROUND["btc_usd_twap_cents"], minimum=minimum)
        if quoted.chosen_route != prev_route:
            transitions.append((minimum, quoted.chosen_route))
            prev_route = quoted.chosen_route
    r.check("measured_minimum_never_promotes_worse_route",
            [route for _, route in transitions]
            == [router.ROUTE_AMM, None],
            f"transitions={transitions}")
    for minimum, want in ((amm_net, router.ROUTE_AMM),
                          (amm_net + 1, None),
                          (OUT_MINT, router.ROUTE_AMM),
                          (OUT_MINT + 1, router.ROUTE_AMM)):
        quoted = quote_call(
            r, rt, amm.BASE_TO_QUOTE, AMOUNT,
            REDEEM_ROUND["btc_eur_derived_cents"],
            MINT_ROUND["btc_usd_twap_cents"], minimum=minimum)
        r.check("minimum_boundary_exact",
                quoted.chosen_route == want,
                f"min={minimum} chosen={quoted.chosen_route}")

    # Tie at the quote level: an output vault sized exactly at
    # the AMM net, fundable at a higher mint price, ties and
    # the AMM wins; one cent larger and the backstop wins.
    tie_router = make_router(out_mint=amm_net)
    tie = quote_call(r, tie_router, amm.BASE_TO_QUOTE, AMOUNT,
                     p0, 9_300_000, out_mint=amm_net)
    r.check("quote_tie_takes_amm",
            tie.backstop is not None
            and tie.backstop.net_out_cents == amm_net
            and tie.chosen_route == (router.ROUTE_BACKSTOP
                if tie.backstop.leftover_value_cents else router.ROUTE_AMM),
            f"amm={amm_net} tie={tie.chosen_route}")
    bigger_router = make_router(out_mint=amm_net + 1)
    bigger = quote_call(r, bigger_router, amm.BASE_TO_QUOTE,
                        AMOUNT, p0, 9_300_000, out_mint=amm_net + 1)
    r.check("quote_one_cent_better_takes_backstop",
            bigger.chosen_route == router.ROUTE_BACKSTOP
            and bigger.net_out_cents == amm_net + 1,
            f"chosen={bigger.chosen_route}")

    # Quoting judges no signature, tier or freshness (header):
    # mutated rounds price identical backstop amounts. The
    # booking judge at execution is what refuses these.
    mutations = []
    for field, value in (("signature", "00" * 64),
                         ("signed_at", 0),
                         ("threshold_tier", "stress"),
                         ("sources", {}),
                         ("extra_field", "ignored")):
        rnd = copy.deepcopy(REDEEM_ROUND)
        rnd[field] = value
        mutations.append((field, rnd))
    for field, rnd in mutations:
        quoted = quote_call(
            r, rt, amm.BASE_TO_QUOTE, AMOUNT,
            REDEEM_ROUND["btc_eur_derived_cents"],
            MINT_ROUND["btc_usd_twap_cents"], redeem_round=rnd)
        r.check("measured_quote_judges_no_signature_or_freshness",
                quoted.backstop == base.backstop,
                f"mutated {field}")
    r.measure_max("measured_quote_unjudged_round_fields",
                  len(mutations),
                  "signature/signed_at/tier/sources/extra field "
                  "mutations price identically; booking judges")

    # Purity: thousands of quotes changed nothing anywhere.
    r.check("quote_purity_state_unchanged",
            rt.to_dict() == snapshot)
    again = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT,
                       REDEEM_ROUND["btc_eur_derived_cents"],
                       MINT_ROUND["btc_usd_twap_cents"])
    r.check("quote_deterministic", again == base)
    return rt, p0, amm_net


def check_reverse_and_out_mint(r, reduced):
    # Reverse direction USD -> EUR over a price grid.
    rt = make_router(terms=SMALL_TERMS, in_currency="USD",
                     in_mint=1_080_000, out_currency="EUR",
                     out_mint=990_000)
    p0 = rt.engine.vault("in-vault")["p0_cents"]
    for bps in range(5_000, 20_001, 1_000 if reduced else 500):
        for mint_price in range(4_000_000, 12_000_001,
                                1_000_000 if reduced else 500_000):
            quoted = quote_call(
                r, rt, amm.QUOTE_TO_BASE, 1_080_000,
                p0 * bps // 10_000, mint_price, out_mint=990_000)
            if quoted.backstop is None:
                kind = refusal_class(quoted.backstop_refusal)
                r.check("reverse_grid_refusal_class_known",
                        kind in ("cet_out_of_range", "unfundable"),
                        f"bps={bps} mint_price={mint_price}")
                r.refuse(f"reverse_grid_{kind}")
    # Output mint size sweep at the base cross: net equals the
    # mint size when quoted, fundability antitone in size,
    # leftover antitone; exactly one flip to unfundable.
    step = 10_000 if reduced else 2_500
    prev_leftover, seen_refused, flips = None, False, 0
    last_fundable = first_unfundable = None
    last_leftover = None
    for out_mint in range(900_000, 1_150_001, step):
        sweep = make_router(out_mint=out_mint)
        quoted = quote_call(
            r, sweep, amm.BASE_TO_QUOTE, AMOUNT,
            REDEEM_ROUND["btc_eur_derived_cents"],
            MINT_ROUND["btc_usd_twap_cents"], out_mint=out_mint)
        if quoted.backstop is not None:
            r.check("out_mint_sweep_no_refund_after_refusal",
                    not seen_refused, f"out_mint={out_mint}")
            if prev_leftover is not None:
                r.check("out_mint_sweep_leftover_antitone",
                        quoted.backstop.leftover_sats
                        <= prev_leftover,
                        f"out_mint={out_mint}")
            prev_leftover = quoted.backstop.leftover_sats
            last_fundable, last_leftover = out_mint, prev_leftover
        else:
            if not seen_refused:
                flips += 1
                first_unfundable = out_mint
            seen_refused = True
            r.check("out_mint_sweep_refusal_is_unfundable",
                    refusal_class(quoted.backstop_refusal)
                    == "unfundable",
                    f"out_mint={out_mint}")
            r.refuse("out_mint_sweep_unfundable")
    r.check("out_mint_sweep_single_flip",
            flips == 1 and last_fundable is not None
            and first_unfundable == last_fundable + step,
            f"last_fundable={last_fundable} "
            f"first_unfundable={first_unfundable}")
    r.measure_max("measured_max_fundable_out_mint_cents",
                  last_fundable or 0,
                  f"at the base cross, leftover {last_leftover} "
                  "sats; one sweep step larger refuses")


def check_hook_stability(r, reduced):
    payable_box = {"value": 0}

    def payable_fn(vault_id, now, rate_bps):
        return payable_box["value"]

    def leg_fn(*args, **kwargs):  # never called by a quote
        raise AssertionError("leg_fn called during quote")

    rt = make_router(hooks=(payable_fn, leg_fn))
    p0 = rt.engine.vault("in-vault")["p0_cents"]
    plain = quote_call(r, make_router(), amm.BASE_TO_QUOTE, AMOUNT,
                       p0, 9_100_000)
    leftover_plain = plain.backstop.leftover_sats
    user_net = plain.backstop.redeem_user_net_sats
    # Payable sweep: paid = min(payable, user net) relationally
    # (checked in quote_call), leftover falls one-for-one, and
    # fundability flips exactly at payable = leftover + 1.
    values = list(range(0, 200_001, 10_000 if reduced else 1_000))
    values += [leftover_plain - 1, leftover_plain,
               leftover_plain + 1, user_net - 1, user_net,
               user_net + 1, 10**12]
    prev_leftover = None
    for payable in sorted(set(values)):
        payable_box["value"] = payable
        quoted = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT,
                            p0, 9_100_000, now=NOW, rate_bps=500)
        stability = quoted.backstop_stability
        r.check("hook_stability_priced_at_fundability",
                stability is not None
                and stability.payable_sats == payable,
                f"payable={payable}")
        if payable <= leftover_plain:
            r.check("hook_fundable_up_to_leftover",
                    quoted.backstop is not None
                    and quoted.backstop.leftover_sats
                    == leftover_plain - payable,
                    f"payable={payable}")
            if prev_leftover is not None:
                r.check("hook_leftover_antitone_in_payable",
                        quoted.backstop.leftover_sats
                        <= prev_leftover,
                        f"payable={payable}")
            prev_leftover = quoted.backstop.leftover_sats
        else:
            r.check("hook_unfundable_above_leftover",
                    quoted.backstop is None
                    and refusal_class(quoted.backstop_refusal)
                    == "unfundable",
                    f"payable={payable}")
            r.refuse("hook_unfundable")
            if payable >= user_net:
                r.check("hook_paid_capped_at_user_net",
                        stability.paid_sats == user_net
                        and stability
                        .user_net_after_stability_sats == 0,
                        f"payable={payable}")
    r.measure_max("measured_hook_max_fundable_payable_sats",
                  leftover_plain,
                  "payable equal to the plain leftover still "
                  "funds (leftover 0); one sat more refuses")
    # A refusal before the fundability check prices no
    # stability at all.
    payable_box["value"] = 0
    early = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT - 1,
                       p0, 9_100_000, now=NOW, rate_bps=500)
    r.check("hook_early_refusal_prices_no_stability",
            early.backstop is None
            and early.backstop_stability is None,
            f"refusal={early.backstop_refusal}")
    r.refuse("hook_early_refusal")


# ----------------------------------------------------------------
# Pre-check refusals and malformed input
# ----------------------------------------------------------------

def check_precheck_refusals(r, reduced):
    rt = make_router()
    snapshot = copy.deepcopy(rt.to_dict())
    p0 = rt.engine.vault("in-vault")["p0_cents"]
    good_redeem = priced_round(REDEEM_ROUND, "EUR", p0)
    good_mint = priced_round(MINT_ROUND, "USD", 9_100_000)

    def expect(kind, where, **overrides):
        kwargs = dict(direction=amm.BASE_TO_QUOTE, amount=AMOUNT,
                      redeem_price=p0, mint_price=9_100_000)
        kwargs.update(overrides)
        quoted = quote_call(r, rt, **kwargs)
        r.check("precheck_refusal_class",
                quoted.backstop is None
                and refusal_class(quoted.backstop_refusal) == kind,
                f"{where}: refusal={quoted.backstop_refusal}")
        r.refuse(f"precheck_{kind}")
        return quoted

    expect("vault_ids", "same id", out_vault="in-vault")
    expect("vault_ids", "non-str in", in_vault=123)
    expect("vault_ids", "non-str out", out_vault=None)
    expect("vault_unknown", "unknown in", in_vault="nope")
    expect("vault_unknown", "unknown out", out_vault="nope")
    # Swapped vaults: the USD output vault as EUR input.
    expect("vault_currency", "swapped", in_vault="out-vault",
           out_vault="in-vault")
    # Reverse direction against EUR/USD vaults.
    expect("vault_currency", "reverse against vaults",
           direction=amm.QUOTE_TO_BASE, redeem_price=9_100_000,
           mint_price=p0)
    # Amount is not the whole-vault mint size, either side.
    for amount in (1, AMOUNT - 1, AMOUNT + 1, 10**12):
        expect("amount_not_mint_size", f"amount={amount}",
               amount=amount)
    # Same round for both legs; non-JSON round.
    expect("same_round", "same round", redeem_round=good_redeem,
           mint_round=copy.deepcopy(good_redeem))
    nan_round = copy.deepcopy(good_redeem)
    nan_round["signed_at"] = float("nan")
    expect("round_not_json", "NaN round", redeem_round=nan_round)
    # Unreadable price on each leg, every malformed shape.
    for bad in (0, -1, True, 1.5, "9100000", None):
        expect("unreadable_price", f"redeem price {bad!r}",
               redeem_price=bad)
        expect("unreadable_price", f"mint price {bad!r}",
               mint_price=bad)
    missing = copy.deepcopy(good_mint)
    del missing["btc_usd_twap_cents"]
    expect("unreadable_price", "missing mint price",
           mint_round=missing)
    expect("cet_out_of_range", "redeem below range (301)",
           redeem_price=p0 // 4)
    # Above the cap is no longer a refusal: tail 302 quotes
    # (fundable at this mint price) and names its boundary.
    above = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT,
                       3 * p0, 10**12)
    r.check("precheck_refusal_class",
            above.backstop is not None
            and above.backstop.cet_step == 302
            and above.backstop.boundary_price_cents == 2 * p0,
            f"above-cap quote={above.backstop!r}")
    expect("zero_collateral", "mint price astronomical",
           mint_price=10**18)
    expect("unfundable", "mint price tiny", mint_price=1_000_000)
    # Status refusals need vaults in the wrong state: an
    # unminted input and an already-open output.
    status_rt = make_router()
    quoted = quote_call(r, status_rt, amm.QUOTE_TO_BASE, OUT_MINT,
                        9_100_000, p0, out_mint=AMOUNT,
                        in_vault="out-vault", out_vault="in-vault")
    r.check("precheck_refusal_class",
            quoted.backstop is None
            and refusal_class(quoted.backstop_refusal)
            in ("input_status", "output_status"),
            f"status refusal={quoted.backstop_refusal}")
    r.refuse("precheck_status")
    # Every pre-check refusal booked and changed nothing, and
    # the AMM route still quoted throughout (a backstop
    # refusal is a route verdict, not a swap failure).
    r.check("precheck_refusals_book_nothing",
            rt.to_dict() == snapshot)


def _raises_router_error(r, kind, call):
    try:
        call()
    except router.RouterError:
        r.refuse(kind)
        return
    except Exception as exc:
        r.check("malformed_refused_with_router_error", False,
                f"{kind} raised {type(exc).__name__}: {exc}")
        return
    r.check("malformed_refused", False, f"{kind} did not refuse")


def check_malformed(r, reduced):
    rt = make_router()
    p0 = rt.engine.vault("in-vault")["p0_cents"]
    good = dict(input_vault_id="in-vault",
                output_vault_id="out-vault",
                redeem_round=priced_round(REDEEM_ROUND, "EUR", p0),
                mint_round=priced_round(MINT_ROUND, "USD",
                                        9_100_000))
    for direction in ("sideways", None, 1, True, ""):
        _raises_router_error(
            r, "quote_direction_malformed",
            lambda d=direction: rt.quote(d, AMOUNT, **good))
    for amount in (0, -1, True, 1.5, "100", None):
        _raises_router_error(
            r, "quote_amount_malformed",
            lambda a=amount: rt.quote(amm.BASE_TO_QUOTE, a, **good))
    for minimum in (-1, True, 1.5, "0"):
        _raises_router_error(
            r, "quote_minimum_malformed",
            lambda m=minimum: rt.quote(
                amm.BASE_TO_QUOTE, AMOUNT,
                min_amount_out_cents=m, **good))
    for breaker in (1, 0, "yes", None):
        _raises_router_error(
            r, "quote_breaker_flag_malformed",
            lambda b=breaker: rt.quote(
                amm.BASE_TO_QUOTE, AMOUNT, breaker_active=b,
                now=NOW, **good))
    # Breaker quoting requires now; plain quoting refuses a
    # rate it would silently ignore.
    _raises_router_error(
        r, "quote_breaker_without_now",
        lambda: rt.quote(amm.BASE_TO_QUOTE, AMOUNT,
                         breaker_active=True, **good))
    _raises_router_error(
        r, "quote_rate_without_hooks",
        lambda: rt.quote(amm.BASE_TO_QUOTE, AMOUNT, rate_bps=500,
                         **good))
    # Constructor: subsystem types and hook pairing.
    pool, eng = rt.bound_amm, rt.engine
    _raises_router_error(r, "constructor_pool_type",
                         lambda: router.Router(eng, eng))
    _raises_router_error(r, "constructor_engine_type",
                         lambda: router.Router(pool, pool))
    _raises_router_error(
        r, "constructor_hook_pairing",
        lambda: router.Router(pool, eng,
                              stability_payable_fn=lambda *a: 0))
    _raises_router_error(
        r, "constructor_hook_pairing",
        lambda: router.Router(pool, eng, leg_fn=lambda *a, **k: 0))
    _raises_router_error(
        r, "constructor_hook_not_callable",
        lambda: router.Router(pool, eng,
                              stability_payable_fn=0, leg_fn=0))
    # Hook mode requires explicit now and rate_bps, and the
    # payable hook must return a non-negative int.
    payable_box = {"value": 0}
    hook_rt = make_router(
        hooks=(lambda v, n, rate: payable_box["value"],
               lambda *a, **k: None))
    for kwargs in (dict(), dict(now=NOW), dict(rate_bps=500),
                   dict(now=-1, rate_bps=500),
                   dict(now=True, rate_bps=500),
                   dict(now=NOW, rate_bps=1.5),
                   dict(now=NOW, rate_bps=True)):
        _raises_router_error(
            r, "hook_quote_inputs_malformed",
            lambda kwargs=kwargs: hook_rt.quote(
                amm.BASE_TO_QUOTE, AMOUNT, **good, **kwargs))
    for bad in (-1, True, 1.5, "0", None):
        payable_box["value"] = bad
        _raises_router_error(
            r, "hook_payable_malformed",
            lambda: hook_rt.quote(amm.BASE_TO_QUOTE, AMOUNT,
                                  now=NOW, rate_bps=500, **good))


def check_breaker_quote(r, reduced):
    # DECISIONS.md section 10: during a breaker on a
    # calm-booked centre the AMM leg quotes as the recorded
    # pause refusal and the backstop is chosen on its own
    # verdict, never silently replaced by the paused pool.
    rt = make_router()
    rt.bound_amm.recentre(
        signed(amm_selection(stress=True, breaker=True), twap_end=NOW-30),
        stress_fired=True, breaker_active=None, now=NOW)
    p0 = rt.engine.vault("in-vault")["p0_cents"]
    step = 10_000 if reduced else 2_500
    for minimum in range(0, 1_200_001, step):
        quoted = quote_call(r, rt, amm.BASE_TO_QUOTE, AMOUNT,
                            p0, 9_100_000, minimum=minimum,
                            breaker=True, now=NOW)
        r.check("breaker_amm_quotes_as_pause_refusal",
                quoted.amm is None
                and "paused during the circuit breaker"
                in quoted.amm_refusal,
                f"min={minimum} refusal={quoted.amm_refusal}")
        r.check("breaker_choice_is_backstop_or_none",
                quoted.chosen_route in (router.ROUTE_BACKSTOP,
                                        None)
                and (quoted.chosen_route == router.ROUTE_BACKSTOP)
                == (minimum <= OUT_MINT),
                f"min={minimum} chosen={quoted.chosen_route}")
        r.refuse("breaker_amm_paused")
    # No pool at all: the backstop still quotes (section 4.1).
    no_pool = make_router(open_pool=False)
    quoted = quote_call(r, no_pool, amm.BASE_TO_QUOTE, AMOUNT,
                        p0, 9_100_000)
    r.check("no_pool_backstop_quotes",
            quoted.amm is None and "not open" in quoted.amm_refusal
            and quoted.chosen_route == router.ROUTE_BACKSTOP,
            f"refusal={quoted.amm_refusal}")
    r.refuse("no_pool_amm_refusal")


def check_execution_spot(r, reduced):
    # Execution applies exactly the quoted route and amounts;
    # a swap no route can execute books nothing; a rejected
    # backstop leg is recorded alone and burns no round.
    rt = make_router()
    result = rt.swap(
        amm.BASE_TO_QUOTE, AMOUNT, input_vault_id="in-vault",
        output_vault_id="out-vault",
        redeem_round=signed(twap_end=NOW - 60),
        mint_round=signed(twap_end=NOW - 120),
        stress_fired=False, breaker_active=False, now=NOW)
    r.check("execution_amm_applies_quote",
            result.applied and result.route == router.ROUTE_AMM
            and result.entry["net_out_cents"]
            == result.quote.amm.net_out_cents
            and rt.engine.supply_cents("EUR") == AMOUNT
            and len(rt.journal) == 1)
    small = make_router(terms=SMALL_TERMS)
    result = small.swap(
        amm.BASE_TO_QUOTE, AMOUNT, input_vault_id="in-vault",
        output_vault_id="out-vault",
        redeem_round=signed(twap_end=NOW - 60),
        mint_round=signed(twap_end=NOW - 120),
        stress_fired=False, breaker_active=False, now=NOW)
    r.check("execution_backstop_applies_quote",
            result.applied
            and result.route == router.ROUTE_BACKSTOP
            and result.entry["issued_cents"] == OUT_MINT
            and result.entry["burned_cents"] == AMOUNT
            and small.engine.supply_cents("EUR") == 0
            and small.engine.supply_cents("USD") == OUT_MINT
            and result.entry["leftover_sats"]
            == result.quote.backstop.leftover_sats)
    blocked = make_router()
    snapshot = copy.deepcopy(blocked.to_dict())
    try:
        blocked.swap(
            amm.BASE_TO_QUOTE, AMOUNT, input_vault_id="in-vault",
            output_vault_id="out-vault",
            redeem_round=signed(twap_end=NOW - 60),
            mint_round=signed(twap_end=NOW - 120),
            stress_fired=False, breaker_active=False, now=NOW,
            min_amount_out_cents=2_000_000)
        r.check("execution_no_route_raises", False, "did not raise")
    except router.RouterError:
        r.refuse("execution_no_route")
    r.check("execution_no_route_books_nothing",
            blocked.to_dict() == snapshot)
    paused = make_router(terms=SMALL_TERMS)
    redeem_round = signed(tier="stress", twap_end=NOW - 60)
    mint_round = signed(twap_end=NOW - 120)
    try:
        paused.swap(
            amm.BASE_TO_QUOTE, AMOUNT, input_vault_id="in-vault",
            output_vault_id="out-vault", redeem_round=redeem_round,
            mint_round=mint_round, stress_fired=False,
            breaker_active=True, now=NOW)
        rejected = False
    except router.RouterError:
        rejected = True
    r.check("execution_rejected_mint_atomic",
            rejected
            and paused.journal == []
            and paused.engine.vault("in-vault")["status"] == "open"
            and paused.engine.vault("out-vault")["status"]
            == "unminted")
    r.refuse("execution_mint_paused")
    retry = paused.swap(
        amm.BASE_TO_QUOTE, AMOUNT, input_vault_id="in-vault",
        output_vault_id="out-vault", redeem_round=redeem_round,
        mint_round=mint_round, stress_fired=False,
        breaker_active=False, now=NOW)
    r.check("execution_rejection_burns_no_round",
            retry.applied and retry.route == router.ROUTE_BACKSTOP)


def run_all(reduced=False):
    r = Results()
    check_constants(r)
    check_choose_grid(r, reduced)
    check_price_cents_grid(r, reduced)
    check_quote_price_grids(r, reduced)
    check_reverse_and_out_mint(r, reduced)
    check_hook_stability(r, reduced)
    check_precheck_refusals(r, reduced)
    check_malformed(r, reduced)
    check_breaker_quote(r, reduced)
    check_execution_spot(r, reduced)
    return r


def _fmt(frac):
    return f"{float(frac):.6g} (exact {frac})"


def main():
    r = run_all()
    total = sum(r.counts.values())
    print("SFD router property verification "
          "(oracle: whitepaper sections 4.1/4.2/4.5 and "
          "DECISIONS.md section 10 as spec relations -- route "
          "choice, accounting identities, exact rational fee/"
          "collateral/CET bounds, monotonicity, boundary "
          "flips; no router formula reimplemented as its own "
          "oracle)")
    for name in sorted(r.counts):
        line = f"  {name}: {r.counts[name]} checks"
        if name in r.worst:
            value, where = r.worst[name]
            line += f", worst measured {_fmt(value)} at {where}"
        if name in r.worst_max:
            value, where = r.worst_max[name]
            line += f", worst measured max {_fmt(value)} at {where}"
        if name in r.worst_min:
            value, where = r.worst_min[name]
            line += f", worst measured min {_fmt(value)} at {where}"
        print(line)
    measured_only = (set(r.worst) | set(r.worst_max)
                     | set(r.worst_min)) - set(r.counts)
    for name in sorted(measured_only):
        for label, table in (("worst measured", r.worst),
                             ("worst measured max", r.worst_max),
                             ("worst measured min", r.worst_min)):
            if name in table:
                value, where = table[name]
                print(f"  {name}: {label} {_fmt(value)} at {where}")
    for kind in sorted(r.refusals):
        print(f"  refusals[{kind}]: {r.refusals[kind]} "
              "(counted separately, not property passes)")
    print(f"  TOTAL: {total} checks, {len(r.failures)} failures")
    if r.failures:
        for name, counterexample in r.failures:
            print(f"FAIL {name}: {counterexample}", file=sys.stderr)
        return 1
    print("All properties hold on the grid. Honest limits: property "
          "verification over a grid is not a formal proof and not "
          "an independent audit (Phase 3); quoting judges no "
          "signature, tier or freshness (booking does, outside "
          "this module); the backstop net is the output vault's "
          "fixed mint size and the leftover sats are not counted "
          "in route choice; balances are ledger numbers in one "
          "process, with no rollup, token, real funds or user "
          "wallet balances.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
