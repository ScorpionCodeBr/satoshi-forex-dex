#!/usr/bin/env python3
"""Exhaustive property verification of the SFD bound AMM.

Phase 3 preparation (ROADMAP.md: formal verification), ninth
part, done locally ahead of that phase and mirroring
scripts/verify_engine_properties.py and its predecessors. This
is property verification over broad deterministic grids -- it
is NOT a formal proof and NOT an independent audit; both
Phase 3 audits and any mainnet step remain future and
owner-gated.

The subject is prototype/bound_amm.py, the Phase 2 layer that
binds the hybrid pool's oracle centre to booked attestation
rounds (whitepaper sections 4.5 and 5; DECISIONS.md section 8
genesis defaults and fee split, section 10 breaker swap pause,
section 11 recentre cadence, section 14 keeper bounty,
section 15 partial cadence enforcement, sections 16/17 claim
cadences). The pool swap math itself is verified by
scripts/verify_amm_properties.py and the cadence judges by
scripts/verify_cadence_properties.py; this script verifies
the binding layer's own specification: no caller-supplied rate
exists, genesis and every re-centring consume exactly one
booked amm_rate round, refusals are atomic and classified
(pre-check refusals book and journal nothing and burn no
round; booking refusals are recorded and change nothing),
the breaker gate and partial cadence enforcement flip at
their exact boundaries, LP/claim transitions conserve cents
per currency, the advisory judges derive their inputs from
the pool, and the journal replays strictly (rechained
single-field forgeries refused, every booked entry consumed
exactly once).

The oracle is the specification, not the implementation: the
centre rate is the exact rational of the round's two
settlement prices (and its reciprocal for the inverse pair);
accounting identities (reserves plus fees plus payouts equal
genesis plus deposits plus swap inputs minus swap outputs,
per currency; fee balances decompose into the decided split's
outstanding slices plus keeper bucket/claimable plus
re-centring dust; total shares equal locked plus held);
exact rational floor bounds (the 5 bp swap fee, the
fees-accrued valuation at the new centre); monotonicity
(quote net output in amount in, deposit shares in size,
centre trust in centre age); exact boundary flips (the
one-hour breaker centre age, the 30-minute minimum interval,
the 24-hour maximum centre age, the 30-day claim age); and
refusal atomicity against a full state snapshot. No
bound_amm, amm or policy formula is reimplemented as its own
oracle: amounts are observed values judged by identities,
bounds and paired relations.

Findings measured, not asserted away: a one-sided CL
genesis (either CL reserve zero, at the range edge) applies;
a spaces-only LP holder is a valid distinct identity (holder
validation is non-empty string, keeper_id validation strips
and is stricter); the largest keeper bounty on the grid is
worth about 83.7 quote cents against the 200 cap, bounded by
the accrued bucket rather than the cap; the unattributed LP
slice after claims is 1 quote cent of accumulator rounding;
and inside the minimum interval at a 60 bp half-width the
hard-override flip sits at EUR/USD 1.0851 against the 1.0801
centre. Four defects were found by this verification and fixed in
bound_amm.py with regression tests: quote() and lp_shares()
leaked the pool's AmmError where every other bound-layer
refusal is BoundAmmError; from_dict accepted version=1.0;
and a float inside the stored pool label equalled the
replayed int label, so a non-writer shape loaded.

Honest scope: balances are ledger numbers in one process; no
rollup, token or real funds; booking is keeper policy, not an
L1 lock; keeper identity is a caller assertion; the breaker is derived
from signed ledger rounds (a crash no signed round recorded yet is
invisible here); the
mint/redeem backstop is wired in router.py, not here.
Signet/test design only: no mainnet, no token, no real
funds.

Usage: python3 scripts/verify_bound_amm_properties.py
Exit 0 iff every property holds; nonzero with a counterexample
otherwise. Standard library only, deterministic.
"""

import copy
import hashlib
import json
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype" / "oracle"))

import attestation_v2  # noqa: E402
import bound_amm  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

# Specification literals, by hand from the whitepaper,
# DECISIONS.md and the bound_amm header: only EUR/USD and
# USD/EUR have an attested feed; genesis A = 25 and 50 bp CL
# range (section 8); fee split 80/20/0 LP/insurance/protocol
# and keeper carve 5% of the LP slice with a 200 quote-cent
# bounty cap (sections 8/14); 5 bp swap fee (whitepaper
# section 4.2); breaker centre trusted for one hour
# (section 10); 30-minute minimum interval and 24-hour
# maximum centre age (section 11); insurance claim due at
# 10,000 quote cents or 30 days (section 16), keeper claim
# due at 5,000 or 30 days (section 17).
SPEC_PAIRS = {("EUR", "USD"), ("USD", "EUR")}
SPEC_GENESIS_A = 25
SPEC_GENESIS_RANGE_BPS = 50
SPEC_CARVE_PERCENT = 5
SPEC_BOUNTY_CAP = 200
SPEC_SWAP_FEE = Fraction(5, 10_000)
SPEC_BREAKER_CENTRE_MAX_AGE = 3_600
SPEC_MIN_INTERVAL = 1_800
SPEC_MAX_CENTRE_AGE = 86_400
SPEC_INSURANCE_THRESHOLD = 10_000
SPEC_KEEPER_THRESHOLD = 5_000
SPEC_CLAIM_MAX_AGE = 2_592_000
SPEC_DUE_REASONS = {"trigger", "hard_deviation", "max_age",
                    "breaker_stress", "not_due",
                    "deferred_fees", "min_interval",
                    "breaker_hold"}
SPEC_PAYING_REASONS = {"trigger", "hard_deviation", "max_age",
                       "breaker_stress"}

NOW = 1_796_990_000
ORACLE_SET_ID = "ab" * 32
TIER_SECRETS = {"normal": (11).to_bytes(32, "big"),
                "stress": (13).to_bytes(32, "big")}
TIER_PUBKEYS = {t: pubkey_from_secret(s)
                for t, s in TIER_SECRETS.items()}

USD = 100
BASE = 90_000 * USD
EUR_CENTS = 46_296_296
USD_CENTS = 50_000_000
TERMS = dict(cl_base_cents=EUR_CENTS, cl_quote_cents=USD_CENTS,
             cl_range_bps=10, ss_base_cents=EUR_CENTS,
             ss_quote_cents=USD_CENTS, ss_amplification=100)


class Results:
    """Per-property check counts, worst measured values,
    failures. Refusals are counted separately and never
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
        if name not in self.worst_max \
                or value > self.worst_max[name][0]:
            self.worst_max[name] = (value, description)

    def measure_min(self, name, value, description):
        value = Fraction(value)
        if name not in self.worst_min \
                or value < self.worst_min[name][0]:
            self.worst_min[name] = (value, description)

    def refuse(self, kind):
        self.refusals[kind] = self.refusals.get(kind, 0) + 1


# ----------------------------------------------------------------
# Fixtures: signed rounds built exactly as
# prototype/tests/test_bound_amm.py builds them (no signing
# shortcut). A signed round may be presented to many fresh
# pools -- replay is per booking ledger -- but never twice
# booked inside one pool except where replay itself is the
# property under test.
# ----------------------------------------------------------------

def hourly_selection(stress=False, breaker=False):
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


def selection(stress=False, breaker=False):
    # Same attested price, produced by the real 300s
    # selector over a flat per-minute grid window;
    # selections are spec-shaped and refuse a forged
    # window. Stress/breaker stay the keeper's hourly
    # readings, passed explicitly by callers at booking.
    price = hourly_selection(stress, breaker).attested_price_cents
    end = NOW - (NOW % 60)
    return stress_twap.select_amm_rate(
        [(end - 300 + 60 * i, price) for i in range(6)])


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


def eur_round(eur_usd, at, tier="normal", sel=None):
    """A calm signed round whose EUR/USD median is eur_usd,
    fresh at time `at`."""
    return signed(
        sel, tier=tier, twap_end=at, now=at,
        eur_usd_prices={"ecb": eur_usd + 0.005,
                        "kraken": eur_usd - 0.0001,
                        "bitstamp": eur_usd},
        btc_eur_spot_prices={
            "coinbase": 90_000 / eur_usd * 1.0001,
            "kraken": 90_000 / eur_usd * 0.9999,
            "bitstamp": 90_000 / eur_usd})


GENESIS_ROUND = signed()
MOVED_ROUND = eur_round(1.1001, NOW + 3_600)


def bound(base="EUR", quote="USD", pool_id="pool-eur-usd"):
    return bound_amm.BoundAmm(
        pool_id, base, quote, oracle_set_id=ORACLE_SET_ID,
        tier_pubkeys=TIER_PUBKEYS)


def opened(terms=None, holder=None, rnd=None, at=NOW,
           base="EUR", quote="USD"):
    pool = bound(base, quote)
    result = pool.open(
        rnd if rnd is not None else GENESIS_ROUND,
        stress_fired=False, breaker_active=False, now=at,
        genesis_lp_holder=holder,
        **(terms if terms is not None else TERMS))
    assert result.applied, result.failures
    return pool


def spec_rate(base, quote, rnd):
    """The header's rate definition, as a Fraction."""
    if (base, quote) == ("EUR", "USD"):
        return Fraction(rnd["btc_usd_twap_cents"],
                        rnd["btc_eur_derived_cents"])
    return Fraction(rnd["btc_eur_derived_cents"],
                    rnd["btc_usd_twap_cents"])


def pool_rate(pool):
    num, den = pool.oracle_rate
    return Fraction(num, den)


def snapshot(pool):
    return pool.to_dict()


def expect_raise(r, kind, fn, pool=None):
    """fn must raise BoundAmmError (never a leaked pool or
    booking error) and change nothing at all, booking ledger
    included, so no round is burned."""
    before = snapshot(pool) if pool is not None else None
    try:
        fn()
    except bound_amm.BoundAmmError:
        r.refuse(kind)
        if pool is not None:
            r.check(kind + "_atomic",
                    snapshot(pool) == before,
                    f"{kind} mutated state")
        return True
    except Exception as exc:
        r.check(kind + "_raises_bound_error", False,
                f"{kind} raised {type(exc).__name__}: {exc}")
        return False
    r.check(kind + "_raises_bound_error", False,
            f"{kind} did not raise")
    return False


def expect_booking_refusal(r, kind, pool, fn):
    """fn presents a round the booking rule refuses: the
    result is not applied, the refusal is recorded in the
    booking ledger, and pool/journal are unchanged."""
    before = snapshot(pool)
    bookings_before = len(pool.booking_ledger.entries)
    result = fn()
    r.refuse(kind)
    r.check(kind + "_not_applied",
            not result.applied and bool(result.failures)
            and result.journal_seq is None
            and result.entry is None,
            f"applied={result.applied} {result.failures}")
    after = snapshot(pool)
    r.check(kind + "_pool_unchanged",
            after["journal"] == before["journal"]
            and after["amm"] == before["amm"],
            f"{kind} changed pool or journal")
    entries = pool.booking_ledger.entries
    r.check(kind + "_recorded",
            len(entries) == bookings_before + 1
            and entries[-1]["kind"] == "booking"
            and entries[-1]["outcome"] == "rejected"
            and entries[-1]["purpose"] == "amm_rate"
            and result.booking_seq == entries[-1]["seq"],
            f"{kind} refusal not recorded as one rejection")
    return result


# ----------------------------------------------------------------
# Constants, constructor, unopened pool
# ----------------------------------------------------------------

def check_constants(r):
    r.check("constants_pairs",
            set(bound_amm.SUPPORTED_PAIRS) == SPEC_PAIRS,
            f"{bound_amm.SUPPORTED_PAIRS}")
    r.check("constants_breaker_age",
            bound_amm.BREAKER_CENTRE_MAX_AGE_SECONDS
            == SPEC_BREAKER_CENTRE_MAX_AGE,
            f"{bound_amm.BREAKER_CENTRE_MAX_AGE_SECONDS}")
    pool = bound()
    r.check("constants_pin_only",
            not pool.opened and pool.journal == []
            and len(pool.booking_ledger.entries) == 1
            and pool.booking_ledger.entries[0]["kind"] == "pin"
            and pool.booking_ledger.entries[0]["currency"]
            == "SATEUR/SATUSD",
            "fresh pool is not pin-only")
    inv = bound("USD", "EUR")
    r.check("constants_pin_label_inverse",
            inv.booking_ledger.entries[0]["currency"]
            == "SATUSD/SATEUR",
            "inverse pin label wrong")


def check_constructor(r):
    bad = [
        ("", "EUR", "USD", ORACLE_SET_ID, TIER_PUBKEYS),
        ("   ", "EUR", "USD", ORACLE_SET_ID, TIER_PUBKEYS),
        (None, "EUR", "USD", ORACLE_SET_ID, TIER_PUBKEYS),
        (123, "EUR", "USD", ORACLE_SET_ID, TIER_PUBKEYS),
        (b"pool", "EUR", "USD", ORACLE_SET_ID, TIER_PUBKEYS),
        ("p", "EUR", "EUR", ORACLE_SET_ID, TIER_PUBKEYS),
        ("p", "USD", "USD", ORACLE_SET_ID, TIER_PUBKEYS),
        ("p", "BRL", "USD", ORACLE_SET_ID, TIER_PUBKEYS),
        ("p", "EUR", "BRL", ORACLE_SET_ID, TIER_PUBKEYS),
        ("p", "eur", "USD", ORACLE_SET_ID, TIER_PUBKEYS),
        ("p", "EUR", "usd", ORACLE_SET_ID, TIER_PUBKEYS),
        ("p", None, "USD", ORACLE_SET_ID, TIER_PUBKEYS),
        ("p", "EUR", "USD", "zz", TIER_PUBKEYS),
        ("p", "EUR", "USD", None, TIER_PUBKEYS),
        ("p", "EUR", "USD", "AB" * 32, TIER_PUBKEYS),
        ("p", "EUR", "USD", ORACLE_SET_ID, {}),
        ("p", "EUR", "USD", ORACLE_SET_ID, None),
        ("p", "EUR", "USD", ORACLE_SET_ID,
         {"normal": TIER_PUBKEYS["normal"]}),
        ("p", "EUR", "USD", ORACLE_SET_ID,
         {"normal": b"\x00" * 32, "stress": b"\x00" * 32}),
    ]
    for pool_id, base, quote, oid, keys in bad:
        expect_raise(
            r, "constructor_refusal",
            lambda p=pool_id, b=base, q=quote, o=oid, k=keys:
            bound_amm.BoundAmm(p, b, q, oracle_set_id=o,
                               tier_pubkeys=k))


def check_unopened(r):
    pool = bound()
    actions = [
        lambda: pool.oracle_rate,
        lambda: pool.cl_range_bps,
        lambda: pool.ss_amplification,
        lambda: pool.cl_reserves,
        lambda: pool.ss_reserves,
        lambda: pool.fee_balances,
        lambda: pool.fee_split_balances,
        lambda: pool.genesis_lp_holder,
        lambda: pool.total_shares,
        lambda: pool.locked_shares,
        lambda: pool.lp_holders,
        lambda: pool.lp_shares("alice"),
        lambda: pool.fee_claim_balances,
        lambda: pool.lp_claimable("alice"),
        lambda: pool.lp_claimable_total,
        lambda: pool.lp_unattributed,
        lambda: pool.insurance_claimable,
        lambda: pool.insurance_claim_due(),
        lambda: pool.recentre_keeper_carve_percent,
        lambda: pool.recentre_keeper_bounty_cap_quote_cents,
        lambda: pool.recentre_keeper_bucket,
        lambda: pool.recentre_keeper_allocation,
        lambda: pool.recentre_keeper_claimable_total,
        lambda: pool.recentre_keeper_paid,
        lambda: pool.recentre_keeper_ids,
        lambda: pool.recentre_keeper_claimable("k"),
        lambda: pool.recentre_keeper_claim_due("k"),
        lambda: pool.centre_trusted(breaker_active=False),
        lambda: pool.recentre_due(10801, 10000, now=NOW),
        lambda: pool.quote("base_to_quote", 1_000),
        lambda: pool.swap("base_to_quote", 1_000),
        lambda: pool.deposit("alice", 1_000, 1_080),
        lambda: pool.withdraw("alice", 1),
        lambda: pool.claim_lp_fees("alice"),
        lambda: pool.claim_insurance_fees(),
        lambda: pool.claim_recentre_keeper_fees("k"),
        lambda: pool.recentre(
            MOVED_ROUND, stress_fired=False,
            breaker_active=False, now=NOW + 3_600),
    ]
    for fn in actions:
        expect_raise(r, "unopened_refusal", fn, pool)
    # None of the refusals burned the genesis round.
    result = pool.open(GENESIS_ROUND, stress_fired=False,
                       breaker_active=False, now=NOW, **TERMS)
    r.check("unopened_round_not_burned", result.applied,
            f"{result.failures}")


# ----------------------------------------------------------------
# Genesis
# ----------------------------------------------------------------

def check_genesis_grid(r):
    scales = [(EUR_CENTS, USD_CENTS), (1_000_000, 1_080_100),
              (100_000, 108_010)]
    keeper_terms = [(0, 0), (5, 200), (100, 10_000), (1, 1)]
    for base, quote in sorted(SPEC_PAIRS):
        for cl_base, cl_quote in scales:
            if base == "USD":
                cl_base, cl_quote = cl_quote, cl_base
            for holder in (None, "genesis-lp"):
                for carve, cap in keeper_terms:
                    pool = bound(base, quote)
                    terms = dict(
                        cl_base_cents=cl_base,
                        cl_quote_cents=cl_quote,
                        cl_range_bps=10,
                        ss_base_cents=cl_base,
                        ss_quote_cents=cl_quote,
                        ss_amplification=100)
                    result = pool.open(
                        GENESIS_ROUND, stress_fired=False,
                        breaker_active=False, now=NOW,
                        genesis_lp_holder=holder,
                        recentre_keeper_carve_percent=carve,
                        recentre_keeper_bounty_cap_quote_cents=cap,
                        **terms)
                    where = f"{base}/{quote} {cl_base} {holder} {carve}/{cap}"
                    if not r.check("genesis_applied",
                                   result.applied,
                                   f"{where}: {result.failures}"):
                        continue
                    r.check("genesis_rate_exact",
                            pool_rate(pool)
                            == spec_rate(base, quote,
                                         GENESIS_ROUND),
                            where)
                    entry = result.entry
                    r.check("genesis_entry_terms",
                            entry["kind"] == "genesis"
                            and entry["cl_base_cents"] == cl_base
                            and entry["cl_quote_cents"] == cl_quote
                            and entry["genesis_lp_holder"] == holder
                            and entry[
                                "recentre_keeper_carve_percent"]
                            == carve
                            and entry[
                                "recentre_keeper_bounty_cap_quote_cents"]
                            == cap
                            and entry["pool_journal_seq"] == 0
                            and result.journal_seq == 0,
                            where)
                    r.check("genesis_shares",
                            pool.total_shares
                            == entry["genesis_shares"] > 0
                            and pool.locked_shares
                            == (pool.total_shares
                                if holder is None else 0)
                            and pool.lp_holders
                            == ({} if holder is None else
                                {holder: pool.total_shares}),
                            where)
                    r.check("genesis_no_fees",
                            pool.fee_balances == {base: 0,
                                                  quote: 0}
                            and pool.recentre_keeper_bucket
                            == {base: 0, quote: 0},
                            where)
                    bookings = [e for e in
                                pool.booking_ledger.entries
                                if e["kind"] == "booking"]
                    r.check("genesis_one_booking",
                            len(bookings) == 1
                            and bookings[0]["outcome"] == "booked"
                            and entry["booking_seq"]
                            == bookings[0]["seq"]
                            and entry["round_hash"]
                            == bookings[0]["round_hash"],
                            where)
                    loaded = bound_amm.BoundAmm.from_dict(
                        copy.deepcopy(pool.to_dict()))
                    r.check("genesis_round_trip",
                            loaded.to_dict() == pool.to_dict(),
                            where)
    # Inverse-pair rates are exact reciprocals.
    eur_pool = opened()
    inv_terms = dict(TERMS, cl_base_cents=USD_CENTS,
                     cl_quote_cents=EUR_CENTS,
                     ss_base_cents=USD_CENTS,
                     ss_quote_cents=EUR_CENTS)
    usd_pool = opened(inv_terms, base="USD", quote="EUR")
    r.check("genesis_inverse_reciprocal",
            pool_rate(eur_pool) * pool_rate(usd_pool) == 1,
            f"{pool_rate(eur_pool)} x {pool_rate(usd_pool)}")
    # Council genesis defaults when terms are omitted.
    pool = bound()
    result = pool.open(GENESIS_ROUND, stress_fired=False,
                       breaker_active=False, now=NOW,
                       cl_base_cents=EUR_CENTS,
                       cl_quote_cents=USD_CENTS,
                       ss_base_cents=EUR_CENTS,
                       ss_quote_cents=USD_CENTS)
    r.check("genesis_defaults",
            result.applied
            and pool.cl_range_bps == SPEC_GENESIS_RANGE_BPS
            and pool.ss_amplification == SPEC_GENESIS_A
            and pool.recentre_keeper_carve_percent
            == SPEC_CARVE_PERCENT
            and pool.recentre_keeper_bounty_cap_quote_cents
            == SPEC_BOUNTY_CAP,
            f"{result.failures}")


def check_genesis_refusals(r):
    bad_values = [0, -1, 1.5, True, "100", None]
    term_names = ["cl_base_cents", "cl_quote_cents",
                  "cl_range_bps", "ss_base_cents",
                  "ss_quote_cents", "ss_amplification"]
    for name in term_names:
        for value in bad_values:
            if value == 0 and name in ("cl_base_cents",
                                       "cl_quote_cents"):
                continue  # one-sided CL genesis, below
            pool = bound()
            terms = dict(TERMS, **{name: value})
            expect_raise(
                r, "genesis_bad_term",
                lambda p=pool, t=terms: p.open(
                    GENESIS_ROUND, stress_fired=False,
                    breaker_active=False, now=NOW, **t),
                pool)
    for holder in ("", 5, ["alice"], b"alice"):
        pool = bound()
        expect_raise(
            r, "genesis_bad_holder",
            lambda p=pool, h=holder: p.open(
                GENESIS_ROUND, stress_fired=False,
                breaker_active=False, now=NOW,
                genesis_lp_holder=h, **TERMS),
            pool)
    for carve, cap in [(-1, 200), (101, 200), (True, 200),
                       (5.0, 200), ("5", 200), (5, -1),
                       (5, True), (5, 1.5), (5, None)]:
        pool = bound()
        expect_raise(
            r, "genesis_bad_keeper_terms",
            lambda p=pool, c=carve, k=cap: p.open(
                GENESIS_ROUND, stress_fired=False,
                breaker_active=False, now=NOW,
                recentre_keeper_carve_percent=c,
                recentre_keeper_bounty_cap_quote_cents=k,
                **TERMS),
            pool)
    # A pre-check refusal burns no round: the same round then
    # opens the same pool.
    pool = bound()
    expect_raise(
        r, "genesis_bad_term",
        lambda: pool.open(GENESIS_ROUND, stress_fired=False,
                          breaker_active=False, now=NOW,
                          **dict(TERMS, cl_base_cents=-1)),
        pool)
    result = pool.open(GENESIS_ROUND, stress_fired=False,
                       breaker_active=False, now=NOW, **TERMS)
    r.check("genesis_round_not_burned", result.applied,
            f"{result.failures}")
    # One-sided CL genesis (a reserve at the range edge) is
    # a valid pool shape in amm.py and applies here too.
    for name in ("cl_base_cents", "cl_quote_cents"):
        fresh = bound()
        result = fresh.open(GENESIS_ROUND, stress_fired=False,
                            breaker_active=False, now=NOW,
                            **dict(TERMS, **{name: 0}))
        r.check("genesis_one_sided_cl", result.applied,
                f"{name}=0: {result.failures}")
        r.refuse("genesis_one_sided_cl_applied")
    # Opening an open pool refuses before booking.
    expect_raise(
        r, "genesis_already_open",
        lambda: pool.open(MOVED_ROUND, stress_fired=False,
                          breaker_active=False, now=NOW + 3_600,
                          **TERMS),
        pool)
    # Malformed keeper context refuses before booking.
    for kw in (dict(now=float(NOW)), dict(now=True),
               dict(now="now"), dict(now=None), dict(now=-1),
               dict(breaker_active=1),
               dict(stress_fired=1), dict(stress_fired=None)):
        fresh = bound()
        base_kw = dict(stress_fired=False, breaker_active=False,
                       now=NOW)
        base_kw.update(kw)
        expect_raise(
            r, "genesis_bad_context",
            lambda p=fresh, k=base_kw: p.open(
                GENESIS_ROUND, **k, **TERMS),
            fresh)
    # Booking refusals at genesis: recorded, pool unopened,
    # and a later good round still opens.
    stale = signed(twap_end=NOW - 3_600)
    wrong_set = signed(oracle_set_id="cd" * 32)
    bad_sig = copy.deepcopy(GENESIS_ROUND)
    bad_sig["signature"] = "00" * 64
    hourly = signed(hourly_selection())
    for kind, rnd, kw in [
            ("genesis_stale", stale, {}),
            ("genesis_wrong_set", wrong_set, {}),
            ("genesis_bad_signature", bad_sig, {}),
            ("genesis_hourly_window", hourly, {})]:
        fresh = bound()
        base_kw = dict(stress_fired=False, breaker_active=False,
                       now=NOW)
        base_kw.update(kw)
        expect_booking_refusal(
            r, kind, fresh,
            lambda p=fresh, x=rnd, k=base_kw: p.open(
                x, **k, **TERMS))
        r.check(kind + "_unopened", not fresh.opened, kind)
        result = fresh.open(GENESIS_ROUND, stress_fired=False,
                            breaker_active=False, now=NOW,
                            **TERMS)
        r.check(kind + "_then_opens", result.applied,
                f"{kind}: {result.failures}")
    # Audit P0-4: a breaker with no signed crash in the
    # ledger cannot be asserted at genesis.
    fresh = bound()
    expect_raise(r, "genesis_asserted_breaker",
                 lambda: fresh.open(GENESIS_ROUND, stress_fired=False,
                                    breaker_active=True, now=NOW,
                                    **TERMS), fresh)
    # A non-object round raises; an empty object is a recorded
    # booking refusal.
    fresh = bound()
    expect_raise(r, "genesis_round_not_object",
                 lambda: fresh.open([1], stress_fired=False,
                                    breaker_active=False,
                                    now=NOW, **TERMS),
                 fresh)
    expect_booking_refusal(
        r, "genesis_empty_round", fresh,
        lambda: fresh.open({}, stress_fired=False,
                           breaker_active=False, now=NOW,
                           **TERMS))


# ----------------------------------------------------------------
# Re-centring: rate binding, bounty, cadence enforcement
# ----------------------------------------------------------------

def check_recentre_grid(r):
    # Deviation x age grid on a 60 bp half-width pool (soft
    # trigger 30 bp, hard 45 bp by section 11), with swap fees
    # accrued before the re-centring so the fees guard and the
    # bounty bucket are live.
    terms = dict(TERMS, cl_range_bps=60)
    for eur in (1.0700, 1.0780, 1.0805, 1.0840, 1.0860,
                1.0900, 1.1001):
        for age in (1_800, 3_600, 86_400, 90_000):
            pool = opened(terms, holder="genesis-lp")
            pool.swap("base_to_quote", 2_000_000)
            pool.swap("quote_to_base", 2_000_000)
            bucket_before = pool.recentre_keeper_bucket
            fees_before = pool.fee_balances
            rnd = eur_round(eur, NOW + age)
            result = pool.recentre(
                rnd, stress_fired=False, breaker_active=False,
                now=NOW + age, keeper_id="keeper-1")
            where = f"eur={eur} age={age}"
            if not r.check("recentre_applied", result.applied,
                           f"{where}: {result.failures}"):
                continue
            entry = result.entry
            new_rate = spec_rate("EUR", "USD", rnd)
            r.check("recentre_rate_exact",
                    pool_rate(pool) == new_rate
                    and Fraction(entry["new_rate_num"],
                                 entry["new_rate_den"])
                    == new_rate
                    and Fraction(entry["old_rate_num"],
                                 entry["old_rate_den"])
                    == spec_rate("EUR", "USD", GENESIS_ROUND),
                    where)
            r.check("recentre_judging_inputs",
                    entry["centre_age_seconds"] == age
                    and entry["centre_booked_during_breaker"]
                    is False
                    and entry["breaker_active"] is False
                    and entry["keeper_cost_quote_cents"]
                    == SPEC_BOUNTY_CAP
                    and entry["keeper_due_reason"]
                    in SPEC_DUE_REASONS,
                    where)
            # Fees accrued since the centre booking, valued at
            # the new rate: exact rational floor bounds from
            # the journaled swap fees (header), judged as an
            # interval, never by re-running the valuation.
            exact = (Fraction(fees_before["USD"])
                     + fees_before["EUR"] * new_rate)
            r.check("recentre_fees_accrued_bounds",
                    entry["fees_accrued_quote_cents"] <= exact
                    < entry["fees_accrued_quote_cents"] + 1,
                    f"{where}: {entry['fees_accrued_quote_cents']}"
                    f" vs exact {exact}")
            bounty = {"EUR": entry["keeper_bounty_base_cents"],
                      "USD": entry["keeper_bounty_quote_cents"]}
            bucket_after = {"EUR": entry[
                                "keeper_bucket_base_cents"],
                            "USD": entry[
                                "keeper_bucket_quote_cents"]}
            r.check("recentre_bucket_conservation",
                    all(bucket_before[c]
                        == bounty[c] + bucket_after[c]
                        for c in ("EUR", "USD"))
                    and pool.recentre_keeper_bucket
                    == bucket_after,
                    where)
            if entry["keeper_due_reason"] in SPEC_PAYING_REASONS:
                value = (bounty["USD"]
                         + bounty["EUR"] * new_rate)
                r.check("recentre_bounty_within_cap",
                        value <= SPEC_BOUNTY_CAP + 1,
                        f"{where}: bounty value {value}")
                r.measure_max("recentre_bounty_value", value,
                              where)
            else:
                r.check("recentre_not_due_pays_zero",
                        bounty == {"EUR": 0, "USD": 0},
                        f"{where}: {entry['keeper_due_reason']}"
                        f" paid {bounty}")
            if bounty["EUR"] or bounty["USD"]:
                r.check("recentre_bounty_claimable",
                        pool.recentre_keeper_claimable(
                            "keeper-1") == bounty,
                        where)
            loaded = bound_amm.BoundAmm.from_dict(
                copy.deepcopy(pool.to_dict()))
            r.check("recentre_round_trip",
                    loaded.to_dict() == pool.to_dict(), where)
    # No keeper named: due or not, no bounty, bucket intact.
    pool = opened(terms, holder="genesis-lp")
    pool.swap("base_to_quote", 2_000_000)
    bucket_before = pool.recentre_keeper_bucket
    result = pool.recentre(MOVED_ROUND, stress_fired=False,
                           breaker_active=False, now=NOW + 3_600)
    r.check("recentre_no_keeper_no_bounty",
            result.applied
            and result.entry["keeper_id"] is None
            and result.entry["keeper_bounty_base_cents"] == 0
            and result.entry["keeper_bounty_quote_cents"] == 0
            and pool.recentre_keeper_bucket == bucket_before,
            f"{result.failures}")
    # Soft trigger with no fees accrued: deferred_fees, pays 0,
    # still applies (LP self-service past the interval).
    pool = opened(terms)
    result = pool.recentre(eur_round(1.0840, NOW + 3_600),
                           stress_fired=False,
                           breaker_active=False, now=NOW + 3_600,
                           keeper_id="keeper-1")
    r.check("recentre_deferred_fees",
            result.applied
            and result.entry["keeper_due_reason"]
            == "deferred_fees"
            and result.entry["keeper_bounty_quote_cents"] == 0,
            f"{result.entry and result.entry['keeper_due_reason']}")
    # Replaying the genesis round, a stale round, and a normal
    # round during a breaker are recorded booking refusals.
    pool = opened()
    expect_booking_refusal(
        r, "recentre_replay", pool,
        lambda: pool.recentre(GENESIS_ROUND, stress_fired=False,
                              breaker_active=False,
                              now=NOW + 3_600))
    expect_booking_refusal(
        r, "recentre_stale", pool,
        lambda: pool.recentre(eur_round(1.1001, NOW),
                              stress_fired=False,
                              breaker_active=False,
                              now=NOW + 3_600))
    crash_pool = opened()
    expect_booking_refusal(
        r, "recentre_normal_in_breaker", crash_pool,
        lambda: crash_pool.recentre(
            signed(selection(stress=True, breaker=True),
                   twap_end=NOW + 3_600, now=NOW + 3_600),
            stress_fired=True, breaker_active=None,
            now=NOW + 3_600))
    # Malformed keeper_id / context / negative age refuse
    # before booking; the round is not burned.
    for kind, kw in [
            ("recentre_bad_keeper", dict(keeper_id="")),
            ("recentre_bad_keeper", dict(keeper_id="  ")),
            ("recentre_bad_keeper", dict(keeper_id=5)),
            ("recentre_bad_keeper", dict(keeper_id=["k"])),
            ("recentre_negative_age", dict(now=NOW - 1)),
            ("recentre_bad_context", dict(now=float(NOW + 3_600))),
            ("recentre_bad_context", dict(now=None)),
            ("recentre_bad_context", dict(breaker_active=1)),
            ("recentre_bad_context", dict(stress_fired=None))]:
        base_kw = dict(stress_fired=False, breaker_active=False,
                       now=NOW + 3_600)
        base_kw.update(kw)
        expect_raise(
            r, kind,
            lambda k=base_kw: pool.recentre(MOVED_ROUND, **k),
            pool)
    result = pool.recentre(MOVED_ROUND, stress_fired=False,
                           breaker_active=False, now=NOW + 3_600)
    r.check("recentre_round_not_burned", result.applied,
            f"{result.failures}")


def check_cadence_enforcement(r):
    # Section 15: inside the 30-minute minimum interval a
    # below-hard deviation refuses whole before booking; at
    # the interval it applies paying 0. Exact flip at 1,800 s.
    terms = dict(TERMS, cl_range_bps=60)
    for age in range(SPEC_MIN_INTERVAL - 10,
                     SPEC_MIN_INTERVAL + 11):
        pool = opened(terms)
        rnd = eur_round(1.0805, NOW + age)
        if age < SPEC_MIN_INTERVAL:
            expect_raise(
                r, "cadence_min_interval",
                lambda p=pool, x=rnd, a=age: p.recentre(
                    x, stress_fired=False, breaker_active=False,
                    now=NOW + a, keeper_id="k"),
                pool)
        else:
            result = pool.recentre(
                rnd, stress_fired=False, breaker_active=False,
                now=NOW + age, keeper_id="k")
            r.check("cadence_at_interval_applies",
                    result.applied
                    and result.entry["keeper_due_reason"]
                    == "not_due"
                    and result.entry["keeper_bounty_quote_cents"]
                    == 0,
                    f"age={age}: {result.failures}")
    # Inside the interval, deviation flips refusal to hard
    # override exactly once as the presented rate moves away.
    outcomes = []
    for milli in range(10801, 10901, 5):
        eur = milli / 10_000
        pool = opened(terms)
        try:
            result = pool.recentre(
                eur_round(eur, NOW + 60), stress_fired=False,
                breaker_active=False, now=NOW + 60,
                keeper_id="k")
            outcomes.append((eur, result.applied,
                             result.entry["keeper_due_reason"]
                             if result.entry else None))
            r.refuse("cadence_hard_override_applied")
        except bound_amm.BoundAmmError:
            outcomes.append((eur, False, "refused"))
            r.refuse("cadence_min_interval")
    flips = sum(1 for a, b in zip(outcomes, outcomes[1:], strict=False)
                if a[1] != b[1])
    r.check("cadence_deviation_single_flip",
            flips == 1 and not outcomes[0][1]
            and outcomes[-1][1]
            and outcomes[-1][2] == "hard_deviation",
            f"{outcomes}")
    flip_eur = next(eur for eur, applied, _ in outcomes
                    if applied)
    r.measure("cadence_hard_flip_eur_usd",
              Fraction(str(flip_eur)),
              "first applied EUR/USD inside the interval, "
              "60 bp half-width")
    # Advisory judge wiring: centre, half-width and age are
    # derived from the pool. Same-rate max-age flip at 24 h.
    pool = opened()
    num, den = pool.oracle_rate
    prev_due = None
    for age in range(0, SPEC_MAX_CENTRE_AGE + 3_601, 600):
        judgement = pool.recentre_due(num, den, now=NOW + age)
        r.check("recentre_due_max_age",
                judgement.due == (age >= SPEC_MAX_CENTRE_AGE),
                f"age={age}: {judgement}")
        if prev_due is not None:
            r.check("recentre_due_age_monotone",
                    judgement.due >= prev_due, f"age={age}")
        prev_due = judgement.due
    for age in (SPEC_MAX_CENTRE_AGE - 1, SPEC_MAX_CENTRE_AGE):
        judgement = pool.recentre_due(num, den, now=NOW + age)
        r.check("recentre_due_max_age_exact",
                judgement.due == (age == SPEC_MAX_CENTRE_AGE)
                and (judgement.reason == "max_age") == judgement.due,
                f"age={age}: {judgement}")
    # Deviation sweep at fixed age: due flips once, deviation
    # is monotone in the presented rate.
    prev = None
    flips = 0
    prev_due = None
    for milli in range(10801, 10901):
        judgement = pool.recentre_due(milli, 10_000,
                                      now=NOW + 3_600)
        if prev is not None:
            r.check("recentre_due_deviation_monotone",
                    judgement.deviation_bps >= prev,
                    f"milli={milli}")
            if prev_due is not None \
                    and judgement.due != prev_due:
                flips += 1
        prev = judgement.deviation_bps
        prev_due = judgement.due
    r.check("recentre_due_deviation_flips", flips >= 1,
            f"flips={flips}")
    # Malformed advisory input refuses atomically.
    for kind, fn in [
            ("recentre_due_bad", lambda: pool.recentre_due(
                0, 1, now=NOW)),
            ("recentre_due_bad", lambda: pool.recentre_due(
                1, 0, now=NOW)),
            ("recentre_due_bad", lambda: pool.recentre_due(
                -1, 1, now=NOW)),
            ("recentre_due_bad", lambda: pool.recentre_due(
                1.5, 1, now=NOW)),
            ("recentre_due_bad", lambda: pool.recentre_due(
                True, 1, now=NOW)),
            ("recentre_due_bad", lambda: pool.recentre_due(
                10801, 10000, now=NOW - 1)),
            ("recentre_due_bad", lambda: pool.recentre_due(
                10801, 10000, now=float(NOW))),
            ("recentre_due_bad", lambda: pool.recentre_due(
                10801, 10000, now=NOW, breaker_active=1)),
            ("recentre_due_bad", lambda: pool.recentre_due(
                10801, 10000, now=NOW, fees_accrued_cents=1)),
            ("recentre_due_bad", lambda: pool.recentre_due(
                10801, 10000, now=NOW, keeper_cost_cents=1)),
            ("recentre_due_bad", lambda: pool.recentre_due(
                10801, 10000, now=NOW, fees_accrued_cents=-1,
                keeper_cost_cents=1))]:
        expect_raise(r, kind, fn, pool)


# ----------------------------------------------------------------
# Breaker gate (DECISIONS.md section 10)
# ----------------------------------------------------------------

def stress_centre_pool():
    """Pool whose centre was booked at the stress tier during
    a breaker at NOW+3600."""
    pool = opened(holder="genesis-lp")
    pool.swap("base_to_quote", 2_000_000)
    rnd = signed(selection(stress=True, breaker=True),
                 tier="stress", twap_end=NOW + 3_600,
                 now=NOW + 3_600,
                 eur_usd_prices={"ecb": 1.1055, "kraken": 1.1000,
                                 "bitstamp": 1.1001},
                 btc_eur_spot_prices={"coinbase": 81_820.0,
                                      "kraken": 81_800.0,
                                      "bitstamp": 81_810.0})
    result = pool.recentre(rnd, stress_fired=True,
                           breaker_active=True, now=NOW + 3_600,
                           keeper_id="keeper-1")
    assert result.applied, result.failures
    return pool, result


def check_breaker_gate(r):
    # Calm centre: quote/swap/deposit pause during a breaker,
    # atomically; withdraw and claims never pause.
    pool = opened(holder="genesis-lp")
    pool.swap("base_to_quote", 2_000_000)
    refused = pool.recentre(
        signed(selection(stress=True, breaker=True)),
        stress_fired=True, breaker_active=None, now=NOW)
    r.check("breaker_crash_evidence", not refused.applied,
            f"{refused}")
    for kind, fn in [
            ("breaker_quote_paused", lambda: pool.quote(
                "base_to_quote", 1_000, breaker_active=True,
                now=NOW)),
            ("breaker_swap_paused", lambda: pool.swap(
                "base_to_quote", 1_000, breaker_active=True,
                now=NOW)),
            ("breaker_deposit_paused", lambda: pool.deposit(
                "alice", 1_000, 1_080, breaker_active=True,
                now=NOW))]:
        expect_raise(r, kind, fn, pool)
    r.check("breaker_calm_centre_untrusted",
            pool.centre_trusted(breaker_active=True, now=NOW)
            is False
            and pool.centre_trusted(breaker_active=False,
                                    now=NOW + 3_601)
            is True,
            "calm centre trust wrong")
    # Exit and earned fees are never trapped by the breaker:
    # there is no breaker argument on these paths at all.
    claim = pool.claim_lp_fees("genesis-lp")
    r.check("breaker_claim_not_paused",
            claim.quote_payout_cents > 0, f"{claim}")
    insurance = pool.claim_insurance_fees()
    r.check("breaker_insurance_not_paused",
            insurance.quote_payout_cents > 0, f"{insurance}")
    withdrawn = pool.withdraw("genesis-lp", 1_000)
    r.check("breaker_withdraw_not_paused",
            withdrawn.base_payout_cents > 0, f"{withdrawn}")
    # Malformed context never silently reads as calm.
    for kind, fn in [
            ("breaker_bad_context", lambda: pool.quote(
                "base_to_quote", 1_000, breaker_active=1)),
            ("breaker_bad_context", lambda: pool.quote(
                "base_to_quote", 1_000, breaker_active=None)),
            ("breaker_bad_context", lambda: pool.swap(
                "base_to_quote", 1_000, breaker_active=False,
                now=-1)),
            ("breaker_bad_context", lambda: pool.swap(
                "base_to_quote", 1_000, breaker_active=False,
                now=1.5)),
            ("breaker_bad_context", lambda: pool.swap(
                "base_to_quote", 1_000, breaker_active=False,
                now=True)),
            ("breaker_bad_context", lambda: pool.deposit(
                "alice", 1_000, 1_080, breaker_active=True,
                now=None)),
            ("breaker_bad_context", lambda: pool.centre_trusted(
                breaker_active="yes")),
            ("breaker_bad_context", lambda: pool.centre_trusted(
                breaker_active=True, now=None))]:
        expect_raise(r, kind, fn, pool)
    # Stress centre: trusted for exactly the breaker's hour.
    pool, result = stress_centre_pool()
    r.check("breaker_stress_reason",
            result.entry["keeper_due_reason"] == "breaker_stress"
            and result.entry["centre_booked_during_breaker"]
            is False
            and result.entry["breaker_active"] is True,
            f"{result.entry}")
    booked_at = NOW + 3_600
    # The derived trigger is the stress round's own amm_rate
    # grid end (booked_at floored to the minute), so the
    # breaker clears this many seconds after the booking --
    # its hour runs from the trigger, not the booking time.
    clears = SPEC_BREAKER_CENTRE_MAX_AGE - booked_at % 60
    for age in range(0, 2 * SPEC_BREAKER_CENTRE_MAX_AGE + 1):
        if age < clears:
            trusted = pool.centre_trusted(
                breaker_active=True, now=booked_at + age)
            r.check("breaker_trust_window", trusted is True,
                    f"age={age}: trusted={trusted}")
        else:
            # Derived breaker has cleared; asserting it on
            # contradicts the ledger.
            try:
                pool.centre_trusted(breaker_active=True,
                                    now=booked_at + age)
                r.check("breaker_trust_window", False,
                        f"age={age}: no contradiction")
            except bound_amm.BoundAmmError:
                r.check("breaker_trust_window", True, "")
    # Trading resumes inside the window, pauses after it, and
    # the context is journaled.
    quoted = pool.quote("base_to_quote", 1_000,
                        breaker_active=True,
                        now=booked_at + clears - 1)
    r.check("breaker_quote_resumed", quoted.net_out_cents > 0,
            f"{quoted}")
    swapped = pool.swap("base_to_quote", 1_000,
                        breaker_active=True,
                        now=booked_at + clears - 1)
    r.check("breaker_swap_journaled_context",
            swapped.entry["breaker_active"] is True
            and swapped.entry["now"]
            == booked_at + clears - 1,
            f"{swapped.entry}")
    expect_raise(
        r, "breaker_centre_expired",
        lambda: pool.swap(
            "base_to_quote", 1_000, breaker_active=True,
            now=booked_at + clears + 1),
        pool)
    # A centre booked in an earlier breaker does not carry
    # into a later one (age alone decides), and once the
    # breaker clears trading resumes on the same centre.
    r.check("breaker_clears_resumes",
            pool.centre_trusted(
                breaker_active=False,
                now=booked_at + clears) is True
            and pool.quote(
                "base_to_quote", 1_000,
                now=booked_at + clears)
            .net_out_cents > 0,
            "calm trading did not resume")
    # breaker_hold: refreshing a fresh stress centre with a
    # below-soft-trigger round inside the hour refuses whole
    # before booking (section 15).
    rnd = signed(selection(stress=True, breaker=True),
                 tier="stress", twap_end=booked_at + 600,
                 now=booked_at + 600,
                 eur_usd_prices={"ecb": 1.1055, "kraken": 1.1000,
                                 "bitstamp": 1.1001},
                 btc_eur_spot_prices={"coinbase": 81_820.0,
                                      "kraken": 81_800.0,
                                      "bitstamp": 81_810.0})
    expect_raise(
        r, "cadence_breaker_hold",
        lambda: pool.recentre(rnd, stress_fired=True,
                              breaker_active=True,
                              now=booked_at + 600),
        pool)


# ----------------------------------------------------------------
# Quote / swap / LP / claims: conservation and refusal grids
# ----------------------------------------------------------------

def check_quote_swap(r):
    pool = opened(holder="genesis-lp")
    before = snapshot(pool)
    for direction in ("base_to_quote", "quote_to_base"):
        prev_net = -1
        prev_gross = -1
        amounts = list(range(1, 2_001, 37)) + [
            10_000, 100_000, 1_000_000, 5_000_000, 10_000_000,
            20_000_000, 40_000_000]
        for amount in amounts:
            try:
                quoted = pool.quote(direction, amount)
            except bound_amm.BoundAmmError:
                r.refuse("quote_refusal")
                continue
            r.check("quote_net_identity",
                    quoted.net_out_cents
                    == quoted.gross_out_cents - quoted.fee_cents
                    and quoted.gross_out_cents
                    == quoted.cl_out_cents + quoted.ss_out_cents
                    and amount == quoted.cl_in_cents
                    + quoted.ss_in_cents,
                    f"{direction} {amount}: {quoted}")
            exact_fee = quoted.gross_out_cents * SPEC_SWAP_FEE
            r.check("quote_fee_floor_bounds",
                    quoted.fee_cents <= exact_fee
                    < quoted.fee_cents + 1,
                    f"{direction} {amount}: fee "
                    f"{quoted.fee_cents} vs exact {exact_fee}")
            r.check("quote_monotone",
                    quoted.net_out_cents >= prev_net
                    and quoted.gross_out_cents >= prev_gross,
                    f"{direction} {amount}")
            prev_net = quoted.net_out_cents
            prev_gross = quoted.gross_out_cents
    r.check("quote_purity", snapshot(pool) == before,
            "quoting mutated state")
    # Execution applies exactly the quote, atomically, and the
    # journal mirrors the pool entry 1:1.
    for direction, amount in [("base_to_quote", 1_000),
                              ("base_to_quote", 2_000_000),
                              ("quote_to_base", 2_000_000),
                              ("quote_to_base", 123_456)]:
        quoted = pool.quote(direction, amount)
        fees_before = pool.fee_balances
        swapped = pool.swap(direction, amount)
        r.check("swap_applies_quote",
                swapped.net_out_cents == quoted.net_out_cents
                and swapped.gross_out_cents
                == quoted.gross_out_cents
                and swapped.fee_cents == quoted.fee_cents
                and swapped.journal_seq == len(pool.journal) - 1
                and swapped.entry["pool_journal_seq"]
                == swapped.journal_seq,
                f"{direction} {amount}")
        out_ccy = swapped.output_currency
        r.check("swap_fee_accrues",
                pool.fee_balances[out_ccy]
                == fees_before[out_ccy] + swapped.fee_cents,
                f"{direction} {amount}")
    # Caller minimum is inclusive: net == minimum applies,
    # minimum + 1 refuses atomically.
    quoted = pool.quote("base_to_quote", 100_000)
    swapped = pool.swap("base_to_quote", 100_000,
                        min_amount_out_cents=quoted.net_out_cents)
    r.check("swap_minimum_inclusive",
            swapped.net_out_cents == quoted.net_out_cents,
            f"{swapped}")
    expect_raise(
        r, "swap_below_minimum",
        lambda: pool.swap(
            "base_to_quote", 100_000,
            min_amount_out_cents=quoted.net_out_cents + 1),
        pool)
    # Malformed swap/quote grid: BoundAmmError, atomic.
    bad_calls = []
    for direction in ("sideways", "", None, 5, ["base_to_quote"]):
        bad_calls.append(lambda d=direction: pool.swap(d, 1_000))
        bad_calls.append(lambda d=direction: pool.quote(d, 1_000))
    for amount in (0, -1, 1.5, True, "1000", None):
        bad_calls.append(
            lambda a=amount: pool.swap("base_to_quote", a))
        bad_calls.append(
            lambda a=amount: pool.quote("base_to_quote", a))
    for minimum in (-1, 1.5, True, "0", None):
        bad_calls.append(lambda m=minimum: pool.swap(
            "base_to_quote", 1_000, min_amount_out_cents=m))
        bad_calls.append(lambda m=minimum: pool.quote(
            "base_to_quote", 1_000, min_amount_out_cents=m))
    for fn in bad_calls:
        expect_raise(r, "swap_malformed", fn, pool)


def check_lp_and_claims(r):
    pool = opened(holder="genesis-lp")
    pool.swap("base_to_quote", 2_000_000)
    pool.swap("quote_to_base", 2_000_000)
    # Deposit shares are monotone in size (paired fresh pools
    # from the same replayed state).
    state = pool.to_dict()
    prev_shares = -1
    for scale in (1, 2, 5, 10, 50, 100):
        clone = bound_amm.BoundAmm.from_dict(copy.deepcopy(state))
        result = clone.deposit("alice", 10_000 * scale,
                               10_801 * scale)
        r.check("deposit_shares_monotone",
                result.shares_minted >= prev_shares
                and result.holder_shares == result.shares_minted
                and result.total_shares
                == pool.total_shares + result.shares_minted,
                f"scale={scale}")
        prev_shares = result.shares_minted
    # Deposit/withdraw/claim conservation per currency.
    def total(ccy):
        cl = pool.cl_reserves[ccy]
        ss = pool.ss_reserves[ccy]
        return cl + ss + pool.fee_balances[ccy]

    totals = {c: total(c) for c in ("EUR", "USD")}
    deposited = pool.deposit("alice", 1_000_000, 1_080_100)
    totals["EUR"] += 1_000_000
    totals["USD"] += 1_080_100
    r.check("deposit_conservation",
            all(total(c) == totals[c] for c in totals),
            f"{totals}")
    r.check("deposit_journal_mirror",
            deposited.entry["pool_journal_seq"]
            == deposited.journal_seq
            and deposited.entry["shares_minted"]
            == deposited.shares_minted,
            f"{deposited.entry}")
    # Withdraw pays a floored proportional slice, never fees:
    # payout <= shares/total x reserves < payout + 2 (two
    # sub-pools, each floored).
    reserves = {c: pool.cl_reserves[c] + pool.ss_reserves[c]
                for c in ("EUR", "USD")}
    total_shares = pool.total_shares
    fees_before = pool.fee_balances
    half = deposited.shares_minted // 2
    withdrawn = pool.withdraw("alice", half)
    for ccy, payout in (("EUR", withdrawn.base_payout_cents),
                        ("USD", withdrawn.quote_payout_cents)):
        exact = Fraction(half * reserves[ccy], total_shares)
        r.check("withdraw_proportional_bounds",
                payout <= exact < payout + 2,
                f"{ccy}: {payout} vs exact {exact}")
        totals[ccy] -= payout
    r.check("withdraw_conservation_and_no_fees",
            all(total(c) == totals[c] for c in totals)
            and pool.fee_balances == fees_before,
            f"{totals}")
    # Claims pay exactly the claimable view, zero it, and a
    # second claim refuses atomically.
    claimable = pool.lp_claimable("genesis-lp")
    claim = pool.claim_lp_fees("genesis-lp")
    r.check("claim_lp_pays_claimable",
            claim.base_payout_cents == claimable["EUR"]
            and claim.quote_payout_cents == claimable["USD"]
            and pool.lp_claimable("genesis-lp")
            == {"EUR": 0, "USD": 0},
            f"{claim} vs {claimable}")
    totals["EUR"] -= claim.base_payout_cents
    totals["USD"] -= claim.quote_payout_cents
    expect_raise(r, "claim_lp_second",
                 lambda: pool.claim_lp_fees("genesis-lp"), pool)
    insurance_claimable = pool.insurance_claimable
    insurance = pool.claim_insurance_fees()
    r.check("claim_insurance_pays_claimable",
            insurance.base_payout_cents
            == insurance_claimable["EUR"]
            and insurance.quote_payout_cents
            == insurance_claimable["USD"]
            and pool.insurance_claimable == {"EUR": 0, "USD": 0},
            f"{insurance} vs {insurance_claimable}")
    totals["EUR"] -= insurance.base_payout_cents
    totals["USD"] -= insurance.quote_payout_cents
    expect_raise(r, "claim_insurance_second",
                 lambda: pool.claim_insurance_fees(), pool)
    r.check("claims_conservation",
            all(total(c) == totals[c] for c in totals),
            f"{totals} vs "
            f"{ {c: total(c) for c in totals} }")
    # Fee decomposition identity: balances are the outstanding
    # slices plus keeper bucket/claimable plus recentre dust.
    dust = sum(e.get("dust_fee_quote_cents", 0)
               for e in pool.journal)
    balances = pool.fee_claim_balances
    for ccy in ("EUR", "USD"):
        view = balances[ccy]
        decomposed = (view["lp_outstanding"]
                      + view["insurance_outstanding"]
                      + view["protocol_outstanding"]
                      + view["recentre_keeper_bucket"]
                      + view["recentre_keeper_claimable"]
                      + (dust if ccy == "USD" else 0))
        r.check("fee_decomposition",
                pool.fee_balances[ccy] == decomposed,
                f"{ccy}: {pool.fee_balances[ccy]} vs "
                f"{decomposed} ({view}, dust={dust})")
    r.check("lp_claimable_views",
            all(pool.lp_claimable_total[c]
                + pool.lp_unattributed[c]
                == balances[c]["lp_outstanding"]
                for c in ("EUR", "USD")),
            f"{pool.lp_claimable_total} "
            f"{pool.lp_unattributed} {balances}")
    r.measure_max("lp_unattributed_quote_cents",
                  pool.lp_unattributed["USD"],
                  "locked/rounding LP slice not claimable")
    # Malformed LP/claim grid: BoundAmmError, atomic.
    bad_calls = []
    for holder in ("", None, 5, ["alice"], b"alice"):
        bad_calls.append(
            lambda h=holder: pool.deposit(h, 1_000, 1_080))
        bad_calls.append(lambda h=holder: pool.withdraw(h, 1))
        bad_calls.append(lambda h=holder: pool.claim_lp_fees(h))
        bad_calls.append(lambda h=holder: pool.lp_claimable(h))
        bad_calls.append(lambda h=holder: pool.lp_shares(h))
    for base, quote in [(0, 0), (-1, 100), (100, -1),
                        (1.5, 100), (100, True), ("100", 100)]:
        bad_calls.append(
            lambda b=base, q=quote: pool.deposit("bob", b, q))
    for shares in (0, -1, 1.5, True, "10", None,
                   10 ** 30):
        bad_calls.append(
            lambda s=shares: pool.withdraw("alice", s))
    bad_calls.append(lambda: pool.withdraw("nobody", 1))
    bad_calls.append(lambda: pool.claim_lp_fees("nobody"))
    bad_calls.append(lambda: pool.lp_claimable("nobody"))
    bad_calls.append(lambda: pool.claim_recentre_keeper_fees("k"))
    bad_calls.append(
        lambda: pool.claim_recentre_keeper_fees(None))
    bad_calls.append(lambda: pool.recentre_keeper_claimable("k"))
    bad_calls.append(
        lambda: pool.recentre_keeper_claimable(None))
    for fn in bad_calls:
        expect_raise(r, "lp_malformed", fn, pool)
    r.check("lp_shares_unknown_zero",
            pool.lp_shares("nobody") == 0, "unknown holder")
    # Measured: a spaces-only holder is a valid distinct
    # identity (holder validation is non-empty string; the
    # keeper_id validation is stricter and strips). Recorded
    # as observed behaviour, not asserted as ideal.
    expect_raise(r, "holder_spaces_only_refused",
                 lambda: pool.deposit("  ", 1_000, 1_080), pool)


def check_claim_cadence_wiring(r):
    pool, _ = stress_centre_pool()
    # Insurance judge derives claimable + centre from the
    # pool; age flips due exactly at 30 days when value is
    # below threshold, and malformed ages refuse atomically.
    judgement = pool.insurance_claim_due()
    r.check("insurance_due_below_threshold",
            not judgement.due
            and judgement.threshold_quote_cents
            == SPEC_INSURANCE_THRESHOLD
            and judgement.claimable_value_quote_cents
            < SPEC_INSURANCE_THRESHOLD,
            f"{judgement}")
    for age, due in [(0, False), (SPEC_CLAIM_MAX_AGE - 1, False),
                     (SPEC_CLAIM_MAX_AGE, True),
                     (SPEC_CLAIM_MAX_AGE + 1, True)]:
        judgement = pool.insurance_claim_due(
            unclaimed_age_seconds=age)
        r.check("insurance_due_age_flip",
                judgement.due == due, f"age={age}: {judgement}")
    keeper = pool.recentre_keeper_claim_due("keeper-1")
    r.check("keeper_due_below_threshold",
            not keeper.due
            and keeper.threshold == SPEC_KEEPER_THRESHOLD,
            f"{keeper}")
    for age, due in [(SPEC_CLAIM_MAX_AGE - 1, False),
                     (SPEC_CLAIM_MAX_AGE, True)]:
        keeper = pool.recentre_keeper_claim_due(
            "keeper-1", unclaimed_age_seconds=age)
        r.check("keeper_due_age_flip", keeper.due == due,
                f"age={age}: {keeper}")
    # Advisory only: a below-threshold claim still applies.
    paid = pool.claim_insurance_fees()
    r.check("insurance_claim_below_threshold_applies",
            paid.quote_payout_cents > 0, f"{paid}")
    keeper_paid = pool.claim_recentre_keeper_fees("keeper-1")
    r.check("keeper_claim_below_threshold_applies",
            keeper_paid.base_payout_cents
            + keeper_paid.quote_payout_cents > 0,
            f"{keeper_paid}")
    expect_raise(r, "keeper_claim_second",
                 lambda: pool.claim_recentre_keeper_fees(
                     "keeper-1"),
                 pool)
    for age in (-1, 1.5, True, "30d"):
        expect_raise(
            r, "claim_due_bad_age",
            lambda a=age: pool.insurance_claim_due(
                unclaimed_age_seconds=a),
            pool)
        expect_raise(
            r, "claim_due_bad_age",
            lambda a=age: pool.recentre_keeper_claim_due(
                "keeper-1", unclaimed_age_seconds=a),
            pool)
    expect_raise(r, "keeper_due_unknown",
                 lambda: pool.recentre_keeper_claim_due("ghost"),
                 pool)
    expect_raise(r, "keeper_due_none",
                 lambda: pool.recentre_keeper_claim_due(None),
                 pool)


# ----------------------------------------------------------------
# Deterministic mixed sequence: invariants after every step
# ----------------------------------------------------------------

def check_invariant_sequence(r):
    pool = opened(holder="genesis-lp")
    totals = {"EUR": EUR_CENTS * 2, "USD": USD_CENTS * 2}
    # Deterministic LCG drives amounts/directions; the oracle
    # is conservation, not the sequence.
    seed = 12_345_678

    def rnd(mod):
        nonlocal seed
        seed = (seed * 1_103_515_245 + 12_345) % (2 ** 31)
        return seed % mod

    def total(ccy):
        return (pool.cl_reserves[ccy] + pool.ss_reserves[ccy]
                + pool.fee_balances[ccy])

    def invariants(step):
        r.check("sequence_conservation",
                all(total(c) == totals[c] for c in totals),
                f"step {step}: "
                f"{ {c: total(c) for c in totals} } vs {totals}")
        r.check("sequence_shares",
                pool.total_shares == pool.locked_shares
                + sum(pool.lp_holders.values()),
                f"step {step}")
        journal = pool.journal
        r.check("sequence_journal_chain",
                all(e["seq"] == i
                    and e["pool_journal_seq"] == i
                    and e["prev_hash"] == (
                        "0" * 64 if i == 0
                        else journal[i - 1]["entry_hash"])
                    for i, e in enumerate(journal)),
                f"step {step}")
        booked = [e for e in pool.booking_ledger.entries
                  if e["kind"] == "booking"
                  and e["outcome"] == "booked"]
        consumed = [e for e in journal
                    if e["kind"] in ("genesis", "recentre")]
        r.check("sequence_bookings_consumed_once",
                len(booked) == len(consumed)
                and len({e["booking_seq"] for e in consumed})
                == len(consumed),
                f"step {step}")
        balances = pool.fee_claim_balances
        dust = sum(e.get("dust_fee_quote_cents", 0)
                   for e in journal)
        for ccy in ("EUR", "USD"):
            view = balances[ccy]
            r.check("sequence_fee_decomposition",
                    pool.fee_balances[ccy]
                    == view["lp_outstanding"]
                    + view["insurance_outstanding"]
                    + view["protocol_outstanding"]
                    + view["recentre_keeper_bucket"]
                    + view["recentre_keeper_claimable"]
                    + (dust if ccy == "USD" else 0),
                    f"step {step} {ccy}")

    invariants(0)
    holders = ["alice", "bob", "carol"]
    for step in range(1, 121):
        action = rnd(10)
        try:
            if action <= 4:
                direction = ("base_to_quote" if rnd(2)
                             else "quote_to_base")
                amount = 1_000 + rnd(3_000_000)
                swapped = pool.swap(direction, amount)
                totals[swapped.input_currency] += amount
                totals[swapped.output_currency] -= \
                    swapped.net_out_cents
            elif action <= 6:
                holder = holders[rnd(3)]
                base = 1_000 + rnd(500_000)
                quote = base * 10801 // 10_000
                pool.deposit(holder, base, quote)
                totals["EUR"] += base
                totals["USD"] += quote
            elif action == 7:
                holder = holders[rnd(3)]
                shares = pool.lp_shares(holder)
                if shares:
                    withdrawn = pool.withdraw(
                        holder, max(1, shares // 3))
                    totals["EUR"] -= withdrawn.base_payout_cents
                    totals["USD"] -= withdrawn.quote_payout_cents
            elif action == 8:
                try:
                    claim = pool.claim_lp_fees("genesis-lp")
                    totals["EUR"] -= claim.base_payout_cents
                    totals["USD"] -= claim.quote_payout_cents
                except bound_amm.BoundAmmError:
                    r.refuse("sequence_zero_claim")
                try:
                    insurance = pool.claim_insurance_fees()
                    totals["EUR"] -= insurance.base_payout_cents
                    totals["USD"] -= insurance.quote_payout_cents
                except bound_amm.BoundAmmError:
                    r.refuse("sequence_zero_claim")
            else:
                eur = 1.0700 + rnd(400) / 10_000
                at = NOW + step * 3_600
                result = pool.recentre(
                    eur_round(eur, at), stress_fired=False,
                    breaker_active=False, now=at,
                    keeper_id="keeper-1")
                r.check("sequence_recentre_applied",
                        result.applied,
                        f"step {step}: {result.failures}")
                if result.applied:
                    # Re-centring converts CL reserves between
                    # currencies at the new centre (dust to
                    # quote fees): per-currency totals move by
                    # exactly the journaled CL deltas.
                    e = result.entry
                    totals["EUR"] += (e["new_cl_base_cents"]
                                      - e["old_cl_base_cents"])
                    totals["USD"] += (e["new_cl_quote_cents"]
                                      - e["old_cl_quote_cents"]
                                      + e["dust_fee_quote_cents"])
                try:
                    keeper = pool.claim_recentre_keeper_fees(
                        "keeper-1")
                    totals["EUR"] -= keeper.base_payout_cents
                    totals["USD"] -= keeper.quote_payout_cents
                except bound_amm.BoundAmmError:
                    r.refuse("sequence_zero_claim")
        except bound_amm.BoundAmmError as exc:
            r.check("sequence_action_applies", False,
                    f"step {step} action {action}: {exc}")
        invariants(step)
    loaded = bound_amm.BoundAmm.from_dict(
        copy.deepcopy(pool.to_dict()))
    r.check("sequence_round_trip",
            loaded.to_dict() == pool.to_dict(),
            "mixed sequence does not replay")
    r.measure_max("sequence_journal_entries",
                  len(pool.journal), "mixed sequence length")


# ----------------------------------------------------------------
# Journal replay: forgery matrix and strict load
# ----------------------------------------------------------------

def rich_pool():
    pool = opened(holder="genesis-lp")
    pool.swap("base_to_quote", 2_000_000)
    pool.swap("quote_to_base", 2_000_000)
    pool.deposit("alice", 1_000_000, 1_080_100)
    result = pool.recentre(MOVED_ROUND, stress_fired=False,
                           breaker_active=False, now=NOW + 3_600,
                           keeper_id="keeper-1")
    assert result.applied, result.failures
    pool.withdraw("alice", pool.lp_shares("alice") // 2)
    pool.claim_lp_fees("genesis-lp")
    pool.claim_insurance_fees()
    pool.claim_recentre_keeper_fees("keeper-1")
    return pool


def rechain(journal):
    prev = "0" * 64
    for entry in journal:
        entry["prev_hash"] = prev
        body = {k: v for k, v in entry.items()
                if k != "entry_hash"}
        entry["entry_hash"] = hashlib.sha256(
            b"sfd-bound-amm-v1\n"
            + json.dumps(body, sort_keys=True,
                         separators=(",", ":"),
                         allow_nan=False).encode()).hexdigest()
        prev = entry["entry_hash"]


def mutate(value):
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return value + 1
    if isinstance(value, str):
        return value + "-x" if len(value) < 60 else (
            "0" * 64 if value != "0" * 64 else "f" * 64)
    if value is None:
        return "someone"
    return value


def expect_load_refusal(r, kind, state):
    try:
        bound_amm.BoundAmm.from_dict(state)
    except bound_amm.BoundAmmError:
        r.refuse(kind)
        r.check(kind + "_refused", True)
        return
    except Exception as exc:
        r.check(kind + "_refused", False,
                f"leaked {type(exc).__name__}: {exc}")
        return
    r.check(kind + "_refused", False, "forged state loaded")


def check_journal(r):
    pool = rich_pool()
    state = pool.to_dict()
    r.check("journal_rich_kinds",
            [e["kind"] for e in state["journal"]]
            == ["genesis", "swap", "swap", "deposit",
                "recentre", "withdraw", "claim_lp_fees",
                "claim_insurance_fees",
                "claim_recentre_keeper_fees"],
            f"{[e['kind'] for e in state['journal']]}")
    loaded = bound_amm.BoundAmm.from_dict(copy.deepcopy(state))
    r.check("journal_round_trip",
            loaded.to_dict() == state, "rich state round-trip")
    # Every single-field rechained forgery is refused.
    for i, entry in enumerate(state["journal"]):
        for field, value in entry.items():
            if field in ("seq", "prev_hash", "entry_hash"):
                continue
            forged = copy.deepcopy(state)
            forged["journal"][i][field] = mutate(value)
            rechain(forged["journal"])
            expect_load_refusal(
                r, f"journal_forgery_{entry['kind']}", forged)
    # Chain fields themselves: seq, prev_hash, entry_hash.
    for field in ("seq", "prev_hash", "entry_hash"):
        forged = copy.deepcopy(state)
        forged["journal"][3][field] = mutate(
            forged["journal"][3][field])
        expect_load_refusal(r, "journal_chain_forgery", forged)
    # Truncation never loads (unconsumed bookings or pool
    # label mismatch), nor does an appended duplicate entry.
    for cut in range(len(state["journal"])):
        forged = copy.deepcopy(state)
        forged["journal"] = forged["journal"][:cut]
        expect_load_refusal(r, "journal_truncation", forged)
    forged = copy.deepcopy(state)
    forged["journal"].append(copy.deepcopy(forged["journal"][-1]))
    rechain(forged["journal"])
    expect_load_refusal(r, "journal_duplicate_entry", forged)
    # Top-level shape strictness, including the float version
    # and float pool label this verification found loading.
    top_mutations = [
        ("version_float", lambda s: s.update(version=1.0)),
        ("version_bool", lambda s: s.update(version=True)),
        ("version_two", lambda s: s.update(version=2)),
        ("version_str", lambda s: s.update(version="1")),
        ("kind_other", lambda s: s.update(kind="other")),
        ("pool_id_other", lambda s: s.update(pool_id="pool-x")),
        ("pool_id_empty", lambda s: s.update(pool_id="")),
        ("pair_swapped", lambda s: s.update(
            base_currency="USD", quote_currency="EUR")),
        ("pair_brl", lambda s: s.update(base_currency="BRL")),
        ("extra_key", lambda s: s.update(extra=1)),
        ("missing_key", lambda s: s.pop("amm")),
        ("amm_none", lambda s: s.update(amm=None)),
        ("amm_list", lambda s: s.update(amm=[1])),
        ("journal_none", lambda s: s.update(journal=None)),
        ("journal_entry_list",
         lambda s: s.update(journal=[[1]])),
        ("booking_none", lambda s: s.update(booking=None)),
    ]
    for kind, fn in top_mutations:
        forged = copy.deepcopy(state)
        fn(forged)
        expect_load_refusal(r, "journal_top_" + kind, forged)
    forged = copy.deepcopy(state)
    forged["amm"]["journal"][0]["genesis_shares"] = float(
        forged["amm"]["journal"][0]["genesis_shares"])
    expect_load_refusal(r, "journal_amm_float_label", forged)
    expect_load_refusal(r, "journal_not_object", [1, 2, 3])
    expect_load_refusal(r, "journal_not_object", None)
    # A booking made by bypassing this layer does not load:
    # book a round directly in the ledger, then serialize.
    bypass = opened()
    bypass.booking_ledger.book(
        MOVED_ROUND, vault_id="pool-eur-usd", purpose="amm_rate",
        stress_fired=False, breaker_active=False,
        now=NOW + 3_600)
    expect_load_refusal(r, "journal_bypass_booking",
                        bypass.to_dict())
    # Journal accessor isolation: mutating the returned copy
    # changes nothing.
    journal = pool.journal
    journal[0]["kind"] = "forged"
    r.check("journal_accessor_isolated",
            pool.journal[0]["kind"] == "genesis",
            "journal copy shares state")
    # Legacy pre-decision shapes still load as the historical
    # record they are (no breaker context on swap/deposit).
    legacy = opened()
    legacy.swap("base_to_quote", 1_000_000)
    legacy.deposit("bob", 1_000_000, 1_080_100)
    data = copy.deepcopy(legacy.to_dict())
    for entry in data["journal"]:
        entry.pop("breaker_active", None)
        entry.pop("now", None)
    rechain(data["journal"])
    loaded = bound_amm.BoundAmm.from_dict(copy.deepcopy(data))
    r.check("journal_legacy_loads",
            len(loaded.journal) == 3
            and loaded.oracle_rate == legacy.oracle_rate,
            "legacy shape refused")
    r.refuse("journal_legacy_loaded")
    # But forging that context to claim a breaker swap on a
    # calm centre fails replay even rechained.
    forged = copy.deepcopy(legacy.to_dict())
    forged["journal"][1]["breaker_active"] = True
    forged["journal"][1]["now"] = NOW
    rechain(forged["journal"])
    expect_load_refusal(r, "journal_forged_breaker_context",
                        forged)


def run_all():
    r = Results()
    check_constants(r)
    check_constructor(r)
    check_unopened(r)
    check_genesis_grid(r)
    check_genesis_refusals(r)
    check_recentre_grid(r)
    check_cadence_enforcement(r)
    check_breaker_gate(r)
    check_quote_swap(r)
    check_lp_and_claims(r)
    check_claim_cadence_wiring(r)
    check_invariant_sequence(r)
    check_journal(r)
    return r


def _fmt(frac):
    return f"{float(frac):.6g} (exact {frac})"


def main():
    r = run_all()
    total = sum(r.counts.values())
    print("SFD bound AMM property verification "
          "(oracle: whitepaper sections 4.5/5 and DECISIONS.md "
          "sections 8/10/11/14/15/16/17 as spec relations -- "
          "exact centre-rate rationals, per-currency "
          "conservation, fee decomposition, exact boundary "
          "flips, refusal atomicity and classification, "
          "journal replay; no bound_amm formula "
          "reimplemented as its own oracle)")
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
    total_refusals = sum(r.refusals.values())
    print(f"  TOTAL: {total} checks, {total_refusals} refusals, "
          f"{len(r.failures)} failures")
    if r.failures:
        for name, counterexample in r.failures:
            print(f"FAIL {name}: {counterexample}",
                  file=sys.stderr)
        return 1
    print("All properties hold on the grid. Honest limits: "
          "property verification over a grid is not a formal "
          "proof and not an independent audit (Phase 3); "
          "balances are ledger numbers in one process, with "
          "no rollup, token or real funds; booking is keeper "
          "policy, not an L1 lock; keeper identity is a caller assertion; breaker derived from signed ledger rounds, unrecorded crash invisible.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
