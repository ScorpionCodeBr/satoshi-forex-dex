#!/usr/bin/env python3
"""Exhaustive property verification of the SFD lifecycle ledger.

Phase 3 preparation (ROADMAP.md: formal verification), eleventh
part, done locally ahead of that phase and mirroring
scripts/verify_autoroll_properties.py and its predecessors.
This is property verification over broad deterministic grids --
it is NOT a formal proof and NOT an independent audit; both
Phase 3 audits and any mainnet step remain future and
owner-gated.

The subject is prototype/lifecycle.py, the Phase 1 WP4 core:
the integer vault math (collateral, exact settlement, the
301-step CET grid plus the enumerated tails 301/302, fees,
the +-30%/7-day roll trigger), party
and oracle key validation, the hash-chained JSONL ledger, and
the mint/settle/roll/cross-check transitions with replay
re-derivation of every mint, close and pin record (whitepaper
sections 3.2/4, PHASE1_PLAN.md WP4/WP6, DECISIONS.md fee and
roll sections, and the lifecycle header as the record-shape
specification).

The oracle is the specification, not the implementation:
collateral and fees are judged by exact rational floor
intervals (Fraction) -- the redeem fee per DECISIONS.md
section 40, 10 bp on the grid and tail 302 and exactly zero
on tail 301, where nobody pays -- the exact split by the
round-half-up
interval clamped to the vault total, CET prices by the
0.5%-step grid relation over [0.5x, 2.0x] of P0, the tails
by their stated splits (301 strictly below the step-0 price:
the whole vault, HP 0, bps sentinel 0; 302 strictly above
the step-300 price: exactly the observed cap row, bps
sentinel 4294967295; cet_for_price stays grid-only None
outside, outcome_for_price never None for a positive price,
all 303 outcomes conserve and the user share never rises
with price across 301, the grid, 302), the roll
trigger by the exact fractions 7/10 and 13/10 plus maturity,
key validity by the secp256k1 curve equation (Legendre
symbol) and fixed generator vectors, and ledger records by
re-derivation relations stated in the header -- a rechained
forgery must be flagged or refused, including equal-valued
type flips (1.0 for 1, true for 1, false for 0), because the
writer's shape is part of the audit trail. No lifecycle
formula is reimplemented as its own oracle; where a value
must be recomputed (the vault-id hash layout), it is derived
independently from the header text and labelled as such.
Refusal atomicity is judged against the ledger file bytes.

Findings measured, not asserted away: the oracle round itself
is not stored, so a rechained edit to fields only the round
could judge (a close's eur_usd_micro, a cross-divergence
inside tolerance, an attested signed_at still before
creation) replays clean -- verify_round at transition time
is the gate, exactly as the header states; the CET chosen
for a price is nearest in rounded-basis-point space, so
within a few hundred cents of a step midpoint at prototype
prices it can differ from the cent-nearest step (worst
deviation measured below); a flagged mint/close record
quarantines that vault (it cannot close) but does not stop
minting an unrelated new vault on the same ledger, while a
broken pin, an unknown kind or an unaudited field refuses
every transition; and the public Ledger.entries
list remains caller-mutable in memory (the file and a reload
are the audit trail). Defects found by this verification and
fixed in lifecycle.py with regression tests are recorded in
the header of that module and in the commit message.

Honest scope: dry-run ledger numbers only; no transaction is
built, nothing is signed or broadcast, and the WP5/WP6
on-chain paths remain Signet-gated. Signet/test design only:
no mainnet, no token, no real funds.

Usage: python3 scripts/verify_lifecycle_properties.py
Exit 0 iff every property holds; nonzero with a counterexample
otherwise. Standard library only, deterministic.
"""

import copy
import hashlib
import json
import os
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype" / "oracle"))

import lifecycle  # noqa: E402
import oracle  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

# Specification literals, by hand from the whitepaper and the
# lifecycle header: 7-day maturity, early roll at +-30% of P0
# (sections 3.2/9), CET grid 301 steps of 0.5% over [0.5x,
# 2.0x] of P0 plus tails 301/302 (303 announced outcomes;
# tail price_bps are the sentinels 0 and u32 max, never
# prices), mint/redeem fees 0.10% (section 4.1) with the
# DECISIONS.md section 40 exception (no redeem fee on tail
# 301; grid and 302 pay 10 bp), cross tolerance 0.5%
# (section 5).
SPEC_MATURITY_SECONDS = 7 * 24 * 3_600
SPEC_TRIGGER_LOW = Fraction(7, 10)
SPEC_TRIGGER_HIGH = Fraction(13, 10)
SPEC_CET_STEPS = 301
SPEC_TAIL_BELOW_FLOOR = 301
SPEC_TAIL_ABOVE_CAP = 302
SPEC_OUTCOMES = 303
SPEC_TAIL_BELOW_BPS = 0
SPEC_TAIL_ABOVE_BPS = 4_294_967_295      # u32 max sentinel
SPEC_CET_STEP = Fraction(5, 1_000)       # 0.5% of P0 per step
SPEC_CET_LOW = Fraction(1, 2)
SPEC_FEE = Fraction(10, 10_000)          # 0.10%
SPEC_SATS_PER_BTC = 100_000_000
SPEC_TAGS = {"USD": 0x55, "EUR": 0x45, "BRL": 0x42}
SECP256K1_P = \
    0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F

SECRET = (9).to_bytes(32, "big")  # fixed test key, never real
PUBKEY = pubkey_from_secret(SECRET)
OTHER_PUBKEY = pubkey_from_secret((10).to_bytes(32, "big"))
NOW = 1_796_990_000
USER_PK = bytes.fromhex(
    "0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798")
HP_PK = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5")
THIRD_PK = bytes.fromhex(
    "02f9308a019258c31049344f85a89d5229b531c845836f99b08601f113bce036f9")
P0_USD = 9_000_000      # $90,000.00 in cents
MINT_CENTS = 10_000     # $100.00 of SATUSD
CREATED = NOW - 86_400
MATURITY = CREATED + SPEC_MATURITY_SECONDS

_TMP = tempfile.TemporaryDirectory()
_LEDGER_SEQ = [0]


def fresh_ledger(pin=True):
    _LEDGER_SEQ[0] += 1
    path = Path(_TMP.name) / f"ledger-{_LEDGER_SEQ[0]}.jsonl"
    ledger = lifecycle.Ledger(path)
    if pin:
        ledger.pin_oracle(PUBKEY)
    return ledger, path


class Results:
    """Per-property check counts, worst measured values,
    failures. Refusals are counted separately and never
    counted as passes of a property."""

    def __init__(self):
        self.counts = {}
        self.worst = {}
        self.worst_max = {}
        self.refusals = {}
        self.failures = []

    def check(self, name, ok, counterexample=""):
        self.counts[name] = self.counts.get(name, 0) + 1
        if not ok and len(self.failures) < 25:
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

    def refuse(self, kind):
        self.refusals[kind] = self.refusals.get(kind, 0) + 1


# ----------------------------------------------------------------
# Fixtures: signed rounds built exactly as
# prototype/tests/test_lifecycle.py builds them, cached.
# ----------------------------------------------------------------

_ROUND_CACHE = {}


def signed(price_dollars=99_000.0, signed_at=NOW,
           ecb_date="2026-12-10", with_brl=False,
           live_brl=513_000.0):
    key = (price_dollars, signed_at, ecb_date, with_brl, live_brl)
    if key not in _ROUND_CACHE:
        eur = price_dollars / 1.08
        kwargs = {}
        if with_brl:
            kwargs = dict(
                ptax_buy_usd_brl_micro=5_679_660,
                ptax_sell_usd_brl_micro=5_680_340,
                ptax_date="2026-12-11",
                btc_brl_spot_prices={"venue_a": live_brl - 100.0,
                                     "venue_b": live_brl,
                                     "venue_c": live_brl + 100.0})
        rnd, halts = oracle.build_round(
            btc_usd_twap=price_dollars,
            twap_start=signed_at - 3_600, twap_end=signed_at,
            btc_usd_spot_prices={"coinbase": price_dollars,
                                 "kraken": price_dollars,
                                 "bitstamp": price_dollars},
            btc_eur_spot_prices={"coinbase": eur, "kraken": eur,
                                 "bitstamp": eur},
            eur_usd_prices={"ecb": 1.08, "kraken": 1.08,
                            "bitstamp": 1.08},
            ecb_date=ecb_date, now=signed_at, **kwargs)
        assert not halts, halts
        _ROUND_CACHE[key] = oracle.sign_round(rnd, SECRET)
    return copy.deepcopy(_ROUND_CACHE[key])


def mint_usd(ledger, created_at=CREATED, mint_cents=MINT_CENTS,
             p0_cents=P0_USD):
    return lifecycle.mint(
        ledger, currency="USD", p0_cents=p0_cents,
        mint_cents=mint_cents, user_pubkey=USER_PK,
        hp_pubkey=HP_PK, created_at=created_at)


def ledger_bytes(path):
    return path.read_bytes() if path.exists() else b""


def expect_raise(r, kind, fn, ledger=None, path=None):
    """fn must raise LifecycleError (never a leaked builtin)
    and, when a ledger is given, leave its file byte-identical
    and its in-memory entries unchanged."""
    before_bytes = ledger_bytes(path) if path else None
    before_entries = copy.deepcopy(ledger.entries) \
        if ledger is not None else None
    try:
        fn()
    except lifecycle.LifecycleError:
        r.refuse(kind)
        if ledger is not None:
            r.check(kind + "_atomic",
                    ledger_bytes(path) == before_bytes
                    and ledger.entries == before_entries,
                    f"{kind} mutated the ledger")
        return True
    except Exception as exc:
        r.check(kind + "_raises_lifecycle_error", False,
                f"{kind} raised {type(exc).__name__}: {exc}")
        return False
    r.check(kind + "_raises_lifecycle_error", False,
            f"{kind} did not raise")
    return False


def floor_interval_ok(value, exact):
    """value is the floor of the exact rational: judged as an
    interval, never recomputed."""
    return type(value) is int and value <= exact < value + 1


def spec_redeem_fee_ok(step, bps, sats, user_sats):
    """The redeem-fee rule of DECISIONS.md section 40 (C8
    remainder 5c), one rule in one source: on the grid and
    tail 302 the user pays 10 bp of the gross BTC leg, judged
    as the exact rational floor interval; on tail 301 nobody
    pays, so both the bps and the sats are exactly zero -- the
    claim below the floor is already impaired, the HP share
    is 0, and the insurance shortfall keys on the gross total.
    An earlier draft of this grid demanded the 10 bp line on
    301 too; that was this script lagging section 40, not the
    ledger, which had already been aligned to the engine gap
    path (lifecycle.redeem_fee_for_outcome)."""
    if type(bps) is not int or type(sats) is not int:
        return False
    if step == SPEC_TAIL_BELOW_FLOOR:
        return bps == 0 and sats == 0
    return bps == 10 and floor_interval_ok(sats,
                                           user_sats * SPEC_FEE)


def round_half_up_ok(value, exact, cap):
    """value is exact rounded half-up, clamped to [0, cap]."""
    if type(value) is not int or not 0 <= value <= cap:
        return False
    if value == cap:
        return exact >= cap - Fraction(1, 2)
    if value == 0:
        return exact < Fraction(1, 2)
    return value - Fraction(1, 2) <= exact < value + Fraction(1, 2)


# ----------------------------------------------------------------
# Constants and integer vault math
# ----------------------------------------------------------------

def check_constants(r):
    r.check("constants_maturity",
            lifecycle.MATURITY_SECONDS == SPEC_MATURITY_SECONDS,
            f"{lifecycle.MATURITY_SECONDS}")
    r.check("constants_cet_grid",
            lifecycle.CET_COUNT == SPEC_CET_STEPS
            and lifecycle.CET_STEP_BPS == 50
            and lifecycle.RANGE_MIN_BPS == 5_000
            and Fraction(lifecycle.CET_STEP_BPS, 10_000)
            == SPEC_CET_STEP
            and Fraction(lifecycle.RANGE_MIN_BPS, 10_000)
            == SPEC_CET_LOW,
            "CET grid constants drifted")
    r.check("constants_cet_tails",
            lifecycle.TAIL_BELOW_FLOOR_STEP
            == SPEC_TAIL_BELOW_FLOOR
            and lifecycle.TAIL_ABOVE_CAP_STEP
            == SPEC_TAIL_ABOVE_CAP
            and lifecycle.OUTCOME_COUNT == SPEC_OUTCOMES
            and lifecycle.CET_COUNT + 2 == SPEC_OUTCOMES
            and lifecycle.TAIL_BELOW_PRICE_BPS
            == SPEC_TAIL_BELOW_BPS
            and lifecycle.TAIL_ABOVE_PRICE_BPS
            == SPEC_TAIL_ABOVE_BPS,
            "tail outcome constants drifted")
    r.check("constants_fees_and_trigger",
            lifecycle.MINT_FEE_BPS == 10
            and lifecycle.REDEEM_FEE_BPS == 10
            and lifecycle.ROLL_TRIGGER_BPS == 3_000
            and lifecycle.CROSS_TOLERANCE_BPS == 50
            and lifecycle.SATS_PER_BTC == SPEC_SATS_PER_BTC,
            "fee/trigger constants drifted")
    r.check("constants_currencies",
            lifecycle.CURRENCIES == SPEC_TAGS,
            f"{lifecycle.CURRENCIES}")
    # Grid endpoints: step 0 is 0.5x P0, step 300 is 2.0x P0.
    r.check("constants_grid_endpoints",
            Fraction(5_000, 10_000) == SPEC_CET_LOW
            and Fraction(5_000 + 300 * 50, 10_000) == 2,
            "grid does not span [0.5x, 2.0x]")


def check_collateral_and_fees(r):
    p0s = [1, 3, 100, 8_333_333, P0_USD, 9_000_001, 51_300_000,
           600_000_000, 2 ** 40]
    mints = [1, 7, 100, MINT_CENTS, 1_000_000, 10 ** 12]
    for p0 in p0s:
        for mint_cents in mints:
            coll = lifecycle.collateral_sats(p0, mint_cents)
            exact = Fraction(mint_cents * SPEC_SATS_PER_BTC, p0)
            r.check("collateral_floor_interval",
                    floor_interval_ok(coll, exact),
                    f"p0={p0} mint={mint_cents} coll={coll}")
            r.measure("collateral_floor_remainder",
                      exact - coll, f"p0={p0} mint={mint_cents}")
    # Monotone: collateral rises with mint, falls with P0.
    prev = -1
    for mint_cents in range(1, 200_001, 9_999):
        coll = lifecycle.collateral_sats(P0_USD, mint_cents)
        r.check("collateral_monotone_mint", coll >= prev,
                f"mint={mint_cents}")
        prev = coll
    prev = None
    for p0 in range(1_000_000, 20_000_001, 999_983):
        coll = lifecycle.collateral_sats(p0, MINT_CENTS)
        r.check("collateral_monotone_p0",
                prev is None or coll <= prev, f"p0={p0}")
        prev = coll
    # Fixed vectors from the test suite / whitepaper rows.
    r.check("collateral_fixed_vectors",
            lifecycle.collateral_sats(8_333_333, 10_000) == 120_000
            and lifecycle.collateral_sats(P0_USD, 10_000) == 111_111
            and lifecycle.collateral_sats(51_300_000, 1_000_000)
            == 1_949_317,
            "fixed collateral vector drifted")
    for amount in [0, 1, 9, 99, 999, 1_000, 111_111, 10 ** 9,
                   2 ** 53 + 1]:
        for bps in [0, 1, 10, 50, 10_000]:
            fee = lifecycle.fee_sats(amount, bps)
            exact = Fraction(amount * bps, 10_000)
            r.check("fee_floor_interval",
                    floor_interval_ok(fee, exact)
                    and 0 <= fee <= max(amount, 0)
                    if bps <= 10_000 else
                    floor_interval_ok(fee, exact),
                    f"amount={amount} bps={bps} fee={fee}")
    r.check("fee_fixed_vectors",
            lifecycle.fee_sats(120_000, 10) == 120
            and lifecycle.fee_sats(111_111, 10) == 111
            and lifecycle.fee_sats(101_010, 10) == 101
            and lifecycle.fee_sats(999, 10) == 0,
            "fixed fee vector drifted")
    # The 0.10% fee never exceeds the amount and the sub-satoshi
    # remainder stays with the user (fee <= exact < fee + 1).
    for amount in range(0, 1_000_001, 7_919):
        fee = lifecycle.fee_sats(amount, 10)
        r.check("fee_ten_bps_relation",
                Fraction(fee) <= amount * SPEC_FEE < fee + 1,
                f"amount={amount} fee={fee}")
    # The redeem fee for EVERY announced outcome, per
    # DECISIONS.md section 40: 301 is the only waiver, and it
    # waives the bps line as well as the sats, so a sub-satoshi
    # grid fee (999 sats floors to 0) can never be mistaken for
    # the tail rule. Step 0 pays like the rest of the grid --
    # the bounded 10 bp step at the floor section 40 declares.
    for step in range(SPEC_OUTCOMES):
        for amount in (0, 999, 111_111, 222_222, 10 ** 9):
            bps, fee = lifecycle.redeem_fee_for_outcome(step,
                                                        amount)
            r.check("redeem_fee_rule_per_outcome",
                    spec_redeem_fee_ok(step, bps, fee, amount)
                    and 0 <= fee <= amount,
                    f"step={step} amount={amount} bps={bps} "
                    f"fee={fee}")
    # No fee rule exists past the pinned table, or below it.
    for step in (-1, SPEC_OUTCOMES, SPEC_OUTCOMES + 1):
        expect_raise(r, "redeem_fee_step_outside_table",
                     lambda st=step:
                     lifecycle.redeem_fee_for_outcome(st, 222_222))


def check_settle_math(r):
    combos = [(P0_USD, MINT_CENTS), (8_333_333, 10_000),
              (51_300_000, 1_000_000), (100, 1), (3, 7),
              (600_000_000, 1)]
    for p0, mint_cents in combos:
        coll = lifecycle.collateral_sats(p0, mint_cents)
        total = 2 * coll
        # Price sweep across and beyond the CET range.
        for num in range(20, 401, 5):  # 0.20x .. 4.00x of P0
            p1 = max(1, p0 * num // 100)
            user, hp = lifecycle.settle_sats(total, mint_cents, p1)
            exact = Fraction(mint_cents * SPEC_SATS_PER_BTC, p1)
            where = f"p0={p0} mint={mint_cents} p1={p1}"
            r.check("settle_conservation",
                    user + hp == total and 0 <= user <= total
                    and 0 <= hp <= total,
                    f"{where}: {user}+{hp} vs {total}")
            r.check("settle_round_half_up_clamped",
                    round_half_up_ok(user, exact, total), where)
            if user < total:
                r.measure("settle_rounding_error",
                          Fraction(user) - exact, where)
        # Boundary flips around the clamp: as p1 falls the user
        # share rises to the whole total and stays there.
        prev_user = -1
        for num in range(400, 19, -5):
            p1 = max(1, p0 * num // 100)
            user, _ = lifecycle.settle_sats(total, mint_cents, p1)
            r.check("settle_monotone_in_price", user >= prev_user,
                    f"p0={p0} p1={p1}")
            prev_user = user
    # Exact half-satoshi ties round up, one cent either side
    # flips: mint*1e8/p1 = k + 1/2 exactly.
    for mint_cents, p1, k in [(1, 200_000_000, 0),
                              (3, 200_000_000, 1),
                              (1, 40_000_000, 2)]:
        total = 10 ** 12
        user, hp = lifecycle.settle_sats(total, mint_cents, p1)
        exact = Fraction(mint_cents * SPEC_SATS_PER_BTC, p1)
        r.check("settle_tie_rounds_up",
                exact == k + Fraction(1, 2) and user == k + 1
                and user + hp == total,
                f"mint={mint_cents} p1={p1} user={user}")
    r.check("settle_fixed_vectors",
            lifecycle.settle_sats(222_222, 10_000, 9_900_000)
            == (101_010, 121_212)
            and lifecycle.settle_sats(240_000, 10_000, 8_333_333)
            == (120_000, 120_000),
            "fixed settle vector drifted")


def check_cet_grid(r):
    combos = [(P0_USD, MINT_CENTS), (8_333_333, 10_000),
              (51_300_000, 1_000_000), (9_000_001, 9_999),
              (100, 100)]
    for p0, mint_cents in combos:
        total = 2 * lifecycle.collateral_sats(p0, mint_cents)
        prev_user = None
        prev_price = None
        for step in range(SPEC_CET_STEPS):
            cet = lifecycle.cet_payout(p0, mint_cents, total, step)
            ratio = SPEC_CET_LOW + step * SPEC_CET_STEP
            exact_price = p0 * ratio
            where = f"p0={p0} mint={mint_cents} step={step}"
            r.check("cet_step_terms",
                    cet["step"] == step
                    and Fraction(cet["price_bps"], 10_000) == ratio,
                    where)
            # CET price is the grid price rounded half-up to
            # whole cents (header mirror of cet.rs).
            r.check("cet_price_rounding",
                    cet["price_cents"] - Fraction(1, 2)
                    <= exact_price
                    < cet["price_cents"] + Fraction(1, 2)
                    or cet["price_cents"] - exact_price
                    == Fraction(1, 2),
                    f"{where}: {cet['price_cents']} vs "
                    f"{float(exact_price)}")
            r.check("cet_conservation",
                    cet["user_sats"] + cet["hp_sats"] == total
                    and 0 <= cet["user_sats"] <= total
                    and 0 <= cet["hp_sats"] <= total,
                    where)
            exact_user = Fraction(mint_cents * SPEC_SATS_PER_BTC,
                                  cet["price_cents"])
            r.check("cet_payout_round_half_up",
                    round_half_up_ok(cet["user_sats"], exact_user,
                                     total),
                    where)
            r.check("cet_monotone",
                    (prev_user is None
                     or cet["user_sats"] <= prev_user)
                    and (prev_price is None
                         or cet["price_cents"] >= prev_price),
                    where)
            prev_user = cet["user_sats"]
            prev_price = cet["price_cents"]
        # Endpoints: at 0.5x the user takes (nearly) all, at
        # 2.0x the HP takes the larger share; neither exceeds
        # the total and the two endpoints bracket P0's split.
        low = lifecycle.cet_payout(p0, mint_cents, total, 0)
        mid = lifecycle.cet_payout(p0, mint_cents, total, 100)
        high = lifecycle.cet_payout(p0, mint_cents, total, 300)
        r.check("cet_endpoints_bracket",
                low["user_sats"] >= mid["user_sats"]
                >= high["user_sats"]
                and low["hp_sats"] <= mid["hp_sats"]
                <= high["hp_sats"],
                f"p0={p0}")
        # The tails, against the OBSERVED boundary rows. 301
        # is the whole vault stated directly -- at an odd P0
        # the rounded step-0 row can leave the HP a few sats,
        # and the tail must never pay the user less than that
        # row; 302 is the cap row sat for sat. Their
        # price_cents is the boundary they continue, their
        # price_bps a sentinel, never a price.
        below = lifecycle.cet_payout(p0, mint_cents, total,
                                     SPEC_TAIL_BELOW_FLOOR)
        above = lifecycle.cet_payout(p0, mint_cents, total,
                                     SPEC_TAIL_ABOVE_CAP)
        where = f"p0={p0} mint={mint_cents}"
        r.check("cet_tail_301_whole_vault",
                below["step"] == SPEC_TAIL_BELOW_FLOOR
                and below["user_sats"] == total
                and below["hp_sats"] == 0
                and below["user_sats"] >= low["user_sats"]
                and below["price_bps"] == SPEC_TAIL_BELOW_BPS
                and below["price_cents"] == low["price_cents"],
                f"{where}: {below} vs step0 {low}")
        r.check("cet_tail_302_cap_row_exact",
                above["step"] == SPEC_TAIL_ABOVE_CAP
                and above["user_sats"] == high["user_sats"]
                and above["hp_sats"] == high["hp_sats"]
                and above["price_bps"] == SPEC_TAIL_ABOVE_BPS
                and above["price_cents"] == high["price_cents"],
                f"{where}: {above} vs step300 {high}")
        # All 303 announced outcomes: every one conserves the
        # total, steps are exactly 0..302, no grid bps
        # collides with a sentinel, and in PRICE order (301,
        # grid, 302) the user share never rises -- no cliff
        # back toward a refund at either edge.
        rows = [lifecycle.cet_payout(p0, mint_cents, total,
                                     step)
                for step in range(SPEC_OUTCOMES)]
        r.check("cet_303_outcomes_conserve",
                len(rows) == SPEC_OUTCOMES
                and [x["step"] for x in rows]
                == list(range(SPEC_OUTCOMES))
                and all(x["user_sats"] + x["hp_sats"] == total
                        and 0 <= x["user_sats"] <= total
                        and 0 <= x["hp_sats"] <= total
                        for x in rows)
                and all(x["price_bps"] not in
                        (SPEC_TAIL_BELOW_BPS, SPEC_TAIL_ABOVE_BPS)
                        for x in rows[:SPEC_CET_STEPS]),
                where)
        price_order = [rows[SPEC_TAIL_BELOW_FLOOR]] \
            + rows[:SPEC_CET_STEPS] \
            + [rows[SPEC_TAIL_ABOVE_CAP]]
        r.check("cet_303_user_antitone_in_price",
                all(a["user_sats"] >= b["user_sats"]
                    and a["hp_sats"] <= b["hp_sats"]
                    for a, b in zip(price_order,
                                    price_order[1:], strict=False)),
                where)
    # Step outside the 303 announced outcomes refuses; 301
    # and 302 themselves are valid (checked per combo above).
    for bad_step in (-1, 303, 10_000):
        expect_raise(r, "cet_step_out_of_range",
                     lambda s=bad_step: lifecycle.cet_payout(
                         P0_USD, MINT_CENTS, 222_222, s))
        expect_raise(r, "cet_step_out_of_range",
                     lambda s=bad_step: lifecycle.cet_price_bps(s))
    r.check("cet_tail_steps_valid",
            lifecycle.cet_price_bps(SPEC_TAIL_BELOW_FLOOR)
            == SPEC_TAIL_BELOW_BPS
            and lifecycle.cet_price_bps(SPEC_TAIL_ABOVE_CAP)
            == SPEC_TAIL_ABOVE_BPS
            and lifecycle.is_tail_step(SPEC_TAIL_BELOW_FLOOR)
            and lifecycle.is_tail_step(SPEC_TAIL_ABOVE_CAP)
            and not lifecycle.is_tail_step(0)
            and not lifecycle.is_tail_step(SPEC_CET_STEPS - 1)
            and not lifecycle.is_tail_step(303)
            and not lifecycle.is_tail_step(True),
            "tail step classification drifted")


def check_cet_for_price(r):
    p0, mint_cents = P0_USD, MINT_CENTS
    total = 2 * lifecycle.collateral_sats(p0, mint_cents)
    floor_price = p0 // 2          # 0.5x exactly at this P0
    cap_price = 2 * p0             # 2.0x exactly
    # Grid edges are inclusive; one cent outside cet_for_price
    # is None -- GRID-only truth, kept on purpose (the roll
    # guard and the gap path key on it). The announced outcome
    # for that cent is a tail, checked just below: no positive
    # price is left with only the refund.
    for p1, exists in [(floor_price - 1, False),
                       (floor_price, True),
                       (cap_price, True),
                       (cap_price + 1, False),
                       (1, False), (10 * p0, False)]:
        cet = lifecycle.cet_for_price(p0, mint_cents, total, p1)
        r.check("cet_range_edges", (cet is not None) == exists,
                f"p1={p1} cet={cet}")
    # Odd P0: the rounded floor/cap are the boundary cents.
    for odd_p0 in (9_000_001, 8_333_333, 101, 3):
        odd_total = 2 * lifecycle.collateral_sats(odd_p0, 10_000)
        # floor = round-half-up(0.5 * p0), cap = 2 * p0 exactly
        # (2.0x of an integer is an integer).
        floor_cents = (odd_p0 + 1) // 2
        for p1, exists in [(floor_cents - 1, False),
                           (floor_cents, True),
                           (2 * odd_p0, True),
                           (2 * odd_p0 + 1, False)]:
            cet = lifecycle.cet_for_price(odd_p0, 10_000,
                                          odd_total, p1)
            r.check("cet_range_edges_odd_p0",
                    (cet is not None) == exists,
                    f"p0={odd_p0} p1={p1}")
    # outcome_for_price: the tails meet the grid cent for
    # cent -- floor-1 is 301 (whole vault), the boundary
    # cents are steps 0/300, cap+1 is 302 (the observed cap
    # row) -- even and odd P0 and a tiny one, so no cent is
    # unclaimed and none claimed twice. Far prices land on
    # the same two outcomes, never None, never scaled.
    for tp0, tmint in [(P0_USD, MINT_CENTS), (9_000_001, 9_999),
                       (8_333_333, 10_000), (1_000_003, 10_000),
                       (101, 10_000), (3, 10_000)]:
        ttotal = 2 * lifecycle.collateral_sats(tp0, tmint)
        tfloor = (tp0 + 1) // 2   # round-half-up(0.5 * p0)
        tcap = 2 * tp0
        cap_row = lifecycle.cet_payout(tp0, tmint, ttotal,
                                       SPEC_CET_STEPS - 1)
        # At a tiny P0 several grid steps round to the floor
        # cent and nearest-in-bps picks one above 0 (measured:
        # step 1 at P0=101, 33 at P0=3) -- pre-existing cent
        # rounding, so there the floor cent is pinned as GRID,
        # not as step 0; at any realistic P0 it is step 0.
        floor_step = 0 if tp0 > 10_000 else None
        cases = [(1, SPEC_TAIL_BELOW_FLOOR),
                 (tfloor - 1, SPEC_TAIL_BELOW_FLOOR),
                 (tfloor, floor_step),
                 (tcap, SPEC_CET_STEPS - 1),
                 (tcap + 1, SPEC_TAIL_ABOVE_CAP),
                 (10 * tp0, SPEC_TAIL_ABOVE_CAP),
                 (1_000 * tp0, SPEC_TAIL_ABOVE_CAP)]
        for p1, step in cases:
            if p1 < 1:
                continue
            out = lifecycle.outcome_for_price(tp0, tmint,
                                              ttotal, p1)
            where = f"p0={tp0} mint={tmint} p1={p1}"
            r.check("outcome_boundary_cents",
                    out is not None
                    and (out["step"] == step if step is not None
                         else 0 <= out["step"] < SPEC_CET_STEPS
                         and out["price_cents"] == tfloor)
                    and out["user_sats"] + out["hp_sats"]
                    == ttotal,
                    f"{where}: {out}")
            if step == SPEC_TAIL_BELOW_FLOOR:
                r.check("outcome_301_whole_vault",
                        out["user_sats"] == ttotal
                        and out["hp_sats"] == 0
                        and out["price_bps"]
                        == SPEC_TAIL_BELOW_BPS
                        and out["price_cents"] == tfloor,
                        f"{where}: {out}")
            if step == SPEC_TAIL_ABOVE_CAP:
                r.check("outcome_302_cap_split",
                        out["user_sats"] == cap_row["user_sats"]
                        and out["hp_sats"] == cap_row["hp_sats"]
                        and out["price_bps"]
                        == SPEC_TAIL_ABOVE_BPS
                        and out["price_cents"] == tcap,
                        f"{where}: {out} vs {cap_row}")
    # A non-positive price is not a price: it raises, rather
    # than settling the whole vault on garbage.
    for bad in (0, -1, -9_000_000):
        expect_raise(r, "outcome_nonpositive_price",
                     lambda b=bad: lifecycle.outcome_for_price(
                         p0, mint_cents, total, b))
    # Dense outcome sweep from 1 cent to 3x P0: never None,
    # classification exactly by the boundary cents, the grid
    # part identical to cet_for_price, each tail one single
    # split at every price, conservation throughout.
    cap_row = lifecycle.cet_payout(p0, mint_cents, total,
                                   SPEC_CET_STEPS - 1)
    tail_splits = set()
    for p1 in list(range(1, 3 * p0 + 1, 9_973)) \
            + [floor_price - 1, floor_price, cap_price,
               cap_price + 1, 3 * p0]:
        out = lifecycle.outcome_for_price(p0, mint_cents, total,
                                          p1)
        where = f"p1={p1}"
        if not r.check("outcome_never_none_dense",
                       out is not None
                       and out["user_sats"] + out["hp_sats"]
                       == total, where):
            continue
        if p1 < floor_price:
            r.check("outcome_dense_below_is_301",
                    out["step"] == SPEC_TAIL_BELOW_FLOOR
                    and out["user_sats"] == total
                    and out["hp_sats"] == 0, where)
            tail_splits.add((out["step"], out["user_sats"],
                             out["hp_sats"]))
        elif p1 > cap_price:
            r.check("outcome_dense_above_is_302",
                    out["step"] == SPEC_TAIL_ABOVE_CAP
                    and out["user_sats"] == cap_row["user_sats"]
                    and out["hp_sats"] == cap_row["hp_sats"],
                    where)
            tail_splits.add((out["step"], out["user_sats"],
                             out["hp_sats"]))
        else:
            r.check("outcome_dense_inside_is_grid",
                    out == lifecycle.cet_for_price(
                        p0, mint_cents, total, p1), where)
    r.check("outcome_dense_tails_are_two_splits",
            tail_splits == {(SPEC_TAIL_BELOW_FLOOR, total, 0),
                            (SPEC_TAIL_ABOVE_CAP,
                             cap_row["user_sats"],
                             cap_row["hp_sats"])},
            f"{tail_splits}")
    # Sweep the whole range: step monotone in price, chosen
    # CET price within half a step (plus cent rounding) of the
    # attested price, payout conserves the total.
    prev_step = -1
    half_step_cents = p0 * SPEC_CET_STEP / 2
    for p1 in range(floor_price, cap_price + 1, 9_973):
        cet = lifecycle.cet_for_price(p0, mint_cents, total, p1)
        where = f"p1={p1}"
        if not r.check("cet_for_price_exists", cet is not None,
                       where):
            continue
        r.check("cet_for_price_monotone_step",
                cet["step"] >= prev_step, where)
        prev_step = cet["step"]
        deviation = abs(cet["price_cents"] - p1)
        # Half a step plus the rounded-bps flip allowance
        # measured below (450 cents at this P0: 1 bp is 900
        # cents, so bps rounding shifts a flip by at most
        # half a bp) plus cent rounding of the CET price.
        r.check("cet_for_price_deviation_bound",
                deviation <= half_step_cents + 451,
                f"{where}: deviation {deviation}")
        r.measure_max("cet_price_deviation_cents", deviation,
                      where)
        r.check("cet_for_price_conservation",
                cet["user_sats"] + cet["hp_sats"] == total, where)
        # Grid deviation vs the exact split is bounded by the
        # payout change across half a step: measured, and the
        # recorded sign relation holds by construction of the
        # two observed values.
        exact_user, _ = lifecycle.settle_sats(total, mint_cents,
                                              p1)
        r.measure("cet_grid_deviation_sats",
                  cet["user_sats"] - exact_user, where)
    # Boundary flips: around each step midpoint the chosen
    # step flips exactly once, within the basis-point rounding
    # allowance of the true midpoint (measured in the header:
    # nearest in rounded-bps space, not cent space). One cent
    # either side of the observed flip the step differs by 1.
    for step in range(0, SPEC_CET_STEPS - 1, 17):
        mid_ratio = SPEC_CET_LOW + (step + Fraction(1, 2)) \
            * SPEC_CET_STEP
        mid_cents = int(p0 * mid_ratio)
        flips = []
        prev = None
        for p1 in range(mid_cents - 2_000, mid_cents + 2_001):
            cet = lifecycle.cet_for_price(p0, mint_cents, total,
                                          p1)
            if prev is not None and cet["step"] != prev:
                flips.append((p1, prev, cet["step"]))
            prev = cet["step"]
        r.check("cet_boundary_single_flip",
                len(flips) == 1
                and flips[0][2] == flips[0][1] + 1
                and abs(flips[0][0] - mid_cents) <= 1_000,
                f"step={step} flips={flips} mid={mid_cents}")
        if flips:
            r.measure_max("cet_flip_offset_from_midpoint_cents",
                          abs(flips[0][0] - mid_cents),
                          f"step={step}")
    # At an exact grid price the chosen step is that step.
    for step in range(SPEC_CET_STEPS):
        cet = lifecycle.cet_payout(p0, mint_cents, total, step)
        chosen = lifecycle.cet_for_price(p0, mint_cents, total,
                                         cet["price_cents"])
        r.check("cet_exact_grid_price_selects_step",
                chosen is not None and chosen["step"] == step,
                f"step={step}")


def check_roll_due(r):
    for p0 in (P0_USD, 8_333_333, 51_300_000, 101, 3):
        low = p0 * SPEC_TRIGGER_LOW
        high = p0 * SPEC_TRIGGER_HIGH
        for p1 in range(max(1, p0 // 3), 2 * p0 + 1,
                        max(1, p0 // 977)):
            due = lifecycle.roll_due(p0, p1, CREATED, MATURITY)
            expected = Fraction(p1) <= low or Fraction(p1) >= high
            r.check("roll_due_trigger_relation", due == expected,
                    f"p0={p0} p1={p1}")
        # Exact flips one cent either side of each trigger
        # (integer triggers at the prototype P0).
        if p0 == P0_USD:
            for p1, expected in [(6_299_999, True),
                                  (6_300_000, True),
                                  (6_300_001, False),
                                  (11_699_999, False),
                                  (11_700_000, True),
                                  (11_700_001, True),
                                  (P0_USD, False)]:
                r.check("roll_due_boundary_exact",
                        lifecycle.roll_due(p0, p1, CREATED,
                                           MATURITY) == expected,
                        f"p1={p1}")
        # Maturity flips exactly at signed_at == maturity,
        # at a calm price, for every P0.
        for offset, expected in [(-86_400, False), (-1, False),
                                 (0, True), (1, True),
                                 (86_400, True)]:
            r.check("roll_due_maturity_boundary",
                    lifecycle.roll_due(p0, p0, MATURITY + offset,
                                       MATURITY) == expected,
                    f"p0={p0} offset={offset}")


# ----------------------------------------------------------------
# Key validation and vault id
# ----------------------------------------------------------------

def _legendre_is_point(x):
    """Spec oracle: x is a curve x-coordinate iff x < p and
    x^3+7 is a quadratic residue mod p (or zero)."""
    if not 0 <= x < SECP256K1_P:
        return False
    y_sq = (pow(x, 3, SECP256K1_P) + 7) % SECP256K1_P
    return y_sq == 0 or pow(y_sq, (SECP256K1_P - 1) // 2,
                            SECP256K1_P) == 1


def check_pubkeys(r):
    # Fixed vectors: generator and its first multiples.
    for pk in (USER_PK, HP_PK, THIRD_PK):
        r.check("pubkey_fixed_vectors",
                lifecycle.valid_compressed_pubkey(pk) is True
                and lifecycle.valid_xonly_pubkey(pk[1:]) is True,
                pk.hex())
    # Exhaustive small-x grid against the curve equation,
    # both prefixes and x-only.
    for x in range(0, 600):
        expected = _legendre_is_point(x)
        for prefix in (0x02, 0x03):
            pk = bytes([prefix]) + x.to_bytes(32, "big")
            r.check("pubkey_compressed_grid",
                    lifecycle.valid_compressed_pubkey(pk)
                    == expected,
                    f"x={x} prefix={prefix}")
        r.check("pubkey_xonly_grid",
                lifecycle.valid_xonly_pubkey(
                    x.to_bytes(32, "big")) == expected,
                f"x={x}")
    # Boundary x values: p-1, p, p+1, 2^256-1, and the
    # generator x with each prefix byte.
    gx = int.from_bytes(USER_PK[1:], "big")
    for x in (SECP256K1_P - 1, SECP256K1_P, SECP256K1_P + 1,
              2 ** 256 - 1):
        expected = _legendre_is_point(x)
        r.check("pubkey_boundary_x",
                lifecycle.valid_xonly_pubkey(
                    x.to_bytes(32, "big")) == expected
                and lifecycle.valid_compressed_pubkey(
                    b"\x02" + x.to_bytes(32, "big")) == expected,
                f"x={x:#x}")
    for prefix in range(256):
        pk = bytes([prefix]) + USER_PK[1:]
        r.check("pubkey_prefix_grid",
                lifecycle.valid_compressed_pubkey(pk)
                == (prefix in (0x02, 0x03)),
                f"prefix={prefix}")
    # Wrong lengths and non-bytes are simply not valid points
    # (a predicate must not leak), for both shapes.
    for bad in (b"", b"\x02", USER_PK[:32], USER_PK + b"\x00",
                b"\x00" * 33, b"\x02" + b"\x00" * 32,
                None, "x" * 33, 33, 1.5, True, [2] * 33,
                {"k": 1}):
        r.check("pubkey_malformed_compressed",
                lifecycle.valid_compressed_pubkey(bad) is False,
                repr(bad)[:40])
    for bad in (b"", PUBKEY[:31], PUBKEY + b"\x00",
                None, "x" * 32, 32, True, [1] * 32):
        r.check("pubkey_malformed_xonly",
                lifecycle.valid_xonly_pubkey(bad) is False,
                repr(bad)[:40])
    # Every BIP340 pubkey from a small secret is a valid
    # x-only point.
    for secret in range(1, 41):
        pk = pubkey_from_secret(secret.to_bytes(32, "big"))
        r.check("pubkey_bip340_secrets",
                lifecycle.valid_xonly_pubkey(pk) is True,
                f"secret={secret}")


def check_vault_id(r):
    # Independent derivation from the header layout:
    # sha256(user || hp || tag || P0 || mint || created_at),
    # integers big-endian u64. Labelled derivation, not the
    # implementation run backwards.
    def spec_vault_id(user, hp, currency, p0, mint_cents,
                      created):
        h = hashlib.sha256()
        h.update(user)
        h.update(hp)
        h.update(bytes([SPEC_TAGS[currency]]))
        for value in (p0, mint_cents, created):
            h.update(value.to_bytes(8, "big"))
        return h.hexdigest()

    cases = [(USER_PK, HP_PK, "USD", P0_USD, MINT_CENTS, CREATED),
             (USER_PK, HP_PK, "EUR", 8_333_333, 10_000, CREATED),
             (USER_PK, HP_PK, "BRL", 51_300_000, 1_000_000,
              1_700_000_000),
             (HP_PK, USER_PK, "USD", P0_USD, MINT_CENTS, CREATED)]
    for case in cases:
        r.check("vault_id_spec_layout",
                lifecycle.vault_id_hex(*case)
                == spec_vault_id(*case),
                f"{case[2]}")
    # Sensitivity: every field changes the id.
    base = lifecycle.vault_id_hex(USER_PK, HP_PK, "USD", P0_USD,
                                  MINT_CENTS, CREATED)
    variants = [
        (THIRD_PK, HP_PK, "USD", P0_USD, MINT_CENTS, CREATED),
        (USER_PK, THIRD_PK, "USD", P0_USD, MINT_CENTS, CREATED),
        (USER_PK, HP_PK, "EUR", P0_USD, MINT_CENTS, CREATED),
        (USER_PK, HP_PK, "BRL", P0_USD, MINT_CENTS, CREATED),
        (USER_PK, HP_PK, "USD", P0_USD + 1, MINT_CENTS, CREATED),
        (USER_PK, HP_PK, "USD", P0_USD, MINT_CENTS + 1, CREATED),
        (USER_PK, HP_PK, "USD", P0_USD, MINT_CENTS, CREATED + 1),
        (HP_PK, USER_PK, "USD", P0_USD, MINT_CENTS, CREATED),
    ]
    for variant in variants:
        r.check("vault_id_sensitivity",
                lifecycle.vault_id_hex(*variant) != base,
                f"{variant[2]} {variant[3]}")
    r.check("vault_id_shape",
            len(base) == 64
            and all(c in "0123456789abcdef" for c in base),
            base)


# ----------------------------------------------------------------
# Transitions: mint / settle / roll / cross-check
# ----------------------------------------------------------------

def check_mint_transitions(r):
    ledger, path = fresh_ledger()
    entry = mint_usd(ledger)
    coll = entry["collateral_sats_per_side"]
    r.check("mint_entry_terms",
            entry["kind"] == "mint" and entry["mode"] == "dry-run"
            and entry["currency"] == "USD"
            and entry["p0_cents"] == P0_USD
            and entry["mint_cents"] == MINT_CENTS
            and entry["total_sats"] == 2 * coll
            and floor_interval_ok(
                coll, Fraction(MINT_CENTS * SPEC_SATS_PER_BTC,
                               P0_USD))
            and entry["created_at"] == CREATED
            and entry["maturity"] == MATURITY
            and entry["p0_source"]
            == "operator-asserted-fixture"
            and entry["oracle_pubkey"] is None
            and entry["oracle_signed_at"] is None
            and entry["rolled_from"] is None
            and entry["funding_txid"] is None
            and entry["user_pubkey"] == USER_PK.hex()
            and entry["hp_pubkey"] == HP_PK.hex(),
            f"{entry}")
    r.check("mint_fee_recorded",
            entry["mint_fee_bps"] == 10
            and floor_interval_ok(entry["mint_fee_sats"],
                                  coll * SPEC_FEE),
            f"{entry['mint_fee_sats']}")
    state = ledger.vaults()[entry["vault_id"]]
    r.check("mint_replay_state",
            state["status"] == "open"
            and state["total_sats"] == entry["total_sats"]
            and state["settlement"] is None,
            f"{state}")
    reloaded = lifecycle.Ledger(path)
    r.check("mint_reload_replay",
            reloaded.vaults() == ledger.vaults()
            and reloaded.status()["mint_record_mismatch_vaults"]
            == [],
            "reload differs")
    # Duplicate mint, zero collateral, identical parties and
    # garbage party keys refuse atomically.
    expect_raise(r, "mint_duplicate",
                 lambda: mint_usd(ledger), ledger, path)
    expect_raise(r, "mint_zero_collateral",
                 lambda: lifecycle.mint(
                     ledger, currency="USD",
                     p0_cents=9_000_000_000, mint_cents=1,
                     user_pubkey=USER_PK, hp_pubkey=HP_PK,
                     created_at=NOW),
                 ledger, path)
    expect_raise(r, "mint_same_party_keys",
                 lambda: lifecycle.mint(
                     ledger, currency="USD", p0_cents=P0_USD,
                     mint_cents=MINT_CENTS, user_pubkey=USER_PK,
                     hp_pubkey=USER_PK, created_at=NOW),
                 ledger, path)
    for bad_pk in (b"\x02" + b"\x00" * 32, b"\x04" + USER_PK[1:],
                   USER_PK[:32], b"", None, USER_PK.hex()):
        expect_raise(r, "mint_bad_party_key",
                     lambda b=bad_pk: lifecycle.mint(
                         ledger, currency="USD", p0_cents=P0_USD,
                         mint_cents=MINT_CENTS, user_pubkey=b,
                         hp_pubkey=HP_PK, created_at=NOW),
                     ledger, path)
    # Attested mint binds P0 to the round exactly.
    ledger2, path2 = fresh_ledger()
    attested = lifecycle.mint(
        ledger2, currency="USD", p0_cents=P0_USD,
        mint_cents=MINT_CENTS, user_pubkey=USER_PK,
        hp_pubkey=HP_PK, created_at=NOW,
        attestation=signed(90_000.0), oracle_pubkey=PUBKEY,
        now=NOW)
    r.check("mint_attested_terms",
            attested["p0_source"] == "oracle-attestation"
            and attested["oracle_pubkey"] == PUBKEY.hex()
            and attested["oracle_signed_at"] == NOW,
            f"{attested}")
    for label, kwargs in [
            ("p0_off_by_one_cent",
             dict(p0_cents=P0_USD + 1, created_at=NOW + 1)),
            ("created_before_attestation",
             dict(p0_cents=P0_USD, created_at=NOW - 1)),
            ("wrong_oracle_key",
             dict(p0_cents=P0_USD, created_at=NOW + 2,
                  oracle_pubkey=OTHER_PUBKEY)),
            ("attestation_without_key",
             dict(p0_cents=P0_USD, created_at=NOW + 3,
                  oracle_pubkey=None)),
            ("key_without_attestation",
             dict(p0_cents=P0_USD, created_at=NOW + 4,
                  attestation=None))]:
        call = dict(currency="USD", mint_cents=MINT_CENTS,
                    user_pubkey=USER_PK, hp_pubkey=HP_PK,
                    attestation=signed(90_000.0),
                    oracle_pubkey=PUBKEY, now=NOW)
        call.update(kwargs)
        expect_raise(r, "mint_attested_" + label,
                     lambda c=call: lifecycle.mint(ledger2, **c),
                     ledger2, path2)
    # Unpinned ledger: attested mint refuses; fixture mint is
    # labelled and never attested.
    ledger3, path3 = fresh_ledger(pin=False)
    expect_raise(r, "mint_attested_unpinned",
                 lambda: lifecycle.mint(
                     ledger3, currency="USD", p0_cents=P0_USD,
                     mint_cents=MINT_CENTS, user_pubkey=USER_PK,
                     hp_pubkey=HP_PK, created_at=NOW,
                     attestation=signed(90_000.0),
                     oracle_pubkey=PUBKEY, now=NOW),
                 ledger3, path3)
    fixture = mint_usd(ledger3)
    r.check("mint_fixture_unpinned_labelled",
            fixture["p0_source"] == "operator-asserted-fixture"
            and ledger3.status()["oracle_unpinned_vaults"] == [],
            f"{fixture['p0_source']}")
    # Pin discipline: same key idempotent, different refused,
    # garbage refused, all atomic.
    before = ledger_bytes(path)
    again = ledger.pin_oracle(PUBKEY)
    r.check("pin_idempotent",
            again.get("already_pinned") is True
            and ledger_bytes(path) == before,
            f"{again}")
    expect_raise(r, "pin_different_key",
                 lambda: ledger.pin_oracle(OTHER_PUBKEY),
                 ledger, path)
    for bad in (b"\x00" * 32, PUBKEY[:31], None, "x" * 32, 5):
        expect_raise(r, "pin_garbage_key",
                     lambda b=bad: ledger3.pin_oracle(b),
                     ledger3, path3)


def check_settle_transitions(r):
    # Price grid across the CET range: conservation, fee,
    # deviation sign relation, replay.
    for dollars in (45_000.0, 54_000.0, 63_000.0, 81_000.0,
                    90_000.0, 99_000.0, 117_000.0, 144_000.0,
                    180_000.0):
        ledger, path = fresh_ledger()
        vault = mint_usd(ledger)
        total = vault["total_sats"]
        entry = lifecycle.settle(
            ledger, vault_id=vault["vault_id"],
            attestation=signed(dollars), oracle_pubkey=PUBKEY,
            now=NOW)
        s = entry["settlement"]
        p1 = int(dollars * 100)
        where = f"dollars={dollars}"
        r.check("settle_entry_terms",
                entry["kind"] == "settle"
                and entry["mode"] == "dry-run"
                and entry["currency"] == "USD"
                and s["attested_price_cents"] == p1
                and s["oracle_pubkey"] == PUBKEY.hex()
                and s["oracle_signed_at"] == NOW
                and s["settlement_txid"] is None,
                where)
        r.check("settle_conservation",
                s["user_sats"] + s["hp_sats"] == total
                and s["exact_user_sats"] + s["exact_hp_sats"]
                == total,
                where)
        exact = Fraction(MINT_CENTS * SPEC_SATS_PER_BTC, p1)
        r.check("settle_exact_round_half_up",
                round_half_up_ok(s["exact_user_sats"], exact,
                                 total),
                where)
        r.check("settle_cet_terms",
                0 <= s["cet_step"] < SPEC_CET_STEPS
                and abs(s["cet_price_cents"] - p1)
                <= P0_USD * SPEC_CET_STEP / 2 + 1,
                where)
        r.check("settle_deviation_relation",
                s["grid_deviation_sats"]
                == s["user_sats"] - s["exact_user_sats"],
                where)
        r.measure("settle_grid_deviation_sats",
                  s["grid_deviation_sats"], where)
        # In band the section 40 rule is the plain 10 bp line.
        r.check("settle_redeem_fee",
                s["redeem_fee_bps"] == 10
                and spec_redeem_fee_ok(s["cet_step"],
                                       s["redeem_fee_bps"],
                                       s["redeem_fee_sats"],
                                       s["user_sats"])
                and s["user_net_sats"]
                == s["user_sats"] - s["redeem_fee_sats"]
                and s["user_net_sats"] + s["hp_sats"]
                + s["redeem_fee_sats"] == total,
                where)
        state = lifecycle.Ledger(path).vaults()[vault["vault_id"]]
        r.check("settle_replay_state",
                state["status"] == "settled"
                and state["settlement"] == s,
                where)
        # Second close refuses atomically.
        expect_raise(r, "settle_double_close",
                     lambda: lifecycle.settle(
                         ledger, vault_id=vault["vault_id"],
                         attestation=signed(dollars),
                         oracle_pubkey=PUBKEY, now=NOW),
                     ledger, path)
    # Tail settlements on the ledger: below the floor settles
    # 301 (the whole vault), above the cap 302 (exactly the
    # at-cap split observed in the grid above) -- neither is a
    # refusal any more, and both re-derive on replay. The fee
    # line follows DECISIONS.md section 40, not the gross split
    # alone: 302 records the 0.10% redeem fee like the grid,
    # 301 records exactly (0 bp, 0 sats) in this ledger exactly
    # as in the engine gap exit -- one crash must not settle two
    # ways -- and the user net is the whole vault.
    cap_user = None
    for dollars, step in ((44_999.0, SPEC_TAIL_BELOW_FLOOR),
                          (180_001.0, SPEC_TAIL_ABOVE_CAP),
                          (30_000.0, SPEC_TAIL_BELOW_FLOOR),
                          (900_000.0, SPEC_TAIL_ABOVE_CAP)):
        ledger, path = fresh_ledger()
        vault = mint_usd(ledger)
        total = vault["total_sats"]
        if cap_user is None:
            cap_user = lifecycle.cet_payout(
                P0_USD, MINT_CENTS, total,
                SPEC_CET_STEPS - 1)["user_sats"]
        entry = lifecycle.settle(
            ledger, vault_id=vault["vault_id"],
            attestation=signed(dollars), oracle_pubkey=PUBKEY,
            now=NOW)
        s = entry["settlement"]
        where = f"dollars={dollars}"
        expected_user = total if step == SPEC_TAIL_BELOW_FLOOR \
            else cap_user
        r.check("settle_tail_outcome",
                s["cet_step"] == step
                and s["attested_price_cents"] == int(dollars * 100)
                and s["user_sats"] == expected_user
                and s["user_sats"] + s["hp_sats"] == total
                and s["cet_price_cents"]
                == (P0_USD // 2 if step == SPEC_TAIL_BELOW_FLOOR
                    else 2 * P0_USD)
                and spec_redeem_fee_ok(step,
                                       s["redeem_fee_bps"],
                                       s["redeem_fee_sats"],
                                       s["user_sats"])
                and s["user_net_sats"]
                == s["user_sats"] - s["redeem_fee_sats"]
                and s["user_net_sats"] + s["hp_sats"]
                + s["redeem_fee_sats"] == total
                and (step != SPEC_TAIL_BELOW_FLOOR
                     or (s["hp_sats"] == 0
                         and s["user_net_sats"] == total))
                and s["grid_deviation_sats"]
                == s["user_sats"] - s["exact_user_sats"],
                f"{where}: {s}")
        if step == SPEC_TAIL_ABOVE_CAP:
            # Independently of the observed cap row: the tail
            # user share is the round-half-up peg claim at the
            # CAP price, never at the attested price.
            r.check("settle_tail_302_claim_at_cap",
                    round_half_up_ok(
                        s["user_sats"],
                        Fraction(MINT_CENTS * SPEC_SATS_PER_BTC,
                                 2 * P0_USD), total),
                    where)
        state = lifecycle.Ledger(path).vaults()[vault["vault_id"]]
        status = lifecycle.Ledger(path).status()
        r.check("settle_tail_replay_clean",
                state["status"] == "settled"
                and state["settlement"] == s
                and status["close_record_mismatch_vaults"] == [],
                where)
        expect_raise(r, "settle_tail_double_close",
                     lambda lg=ledger, v=vault, d=dollars:
                     lifecycle.settle(
                         lg, vault_id=v["vault_id"],
                         attestation=signed(d),
                         oracle_pubkey=PUBKEY, now=NOW),
                     ledger, path)
    # Refusals: unknown vault, forged round, stale round,
    # wrong signer, unpinned. (Out of grid is NOT here: the
    # tails above settle it.)
    ledger, path = fresh_ledger()
    vault = mint_usd(ledger)
    vid = vault["vault_id"]
    forged = signed(99_000.0)
    forged["btc_usd_twap_cents"] = 4_500_000
    cases = [
        ("unknown_vault", dict(vault_id="0" * 64,
                               attestation=signed(99_000.0))),
        ("forged_round", dict(vault_id=vid, attestation=forged)),
        ("stale_round", dict(vault_id=vid,
                             attestation=signed(99_000.0),
                             now=NOW + 3_600)),
        ("wrong_signer", dict(vault_id=vid,
                              attestation=signed(99_000.0),
                              oracle_pubkey=OTHER_PUBKEY)),
        ("attestation_none", dict(vault_id=vid, attestation=None)),
        ("attestation_list", dict(vault_id=vid,
                                  attestation=[1, 2])),
    ]
    for label, kwargs in cases:
        call = dict(oracle_pubkey=PUBKEY, now=NOW)
        call.update(kwargs)
        expect_raise(r, "settle_" + label,
                     lambda c=call: lifecycle.settle(ledger, **c),
                     ledger, path)
    r.check("settle_refusals_leave_open",
            ledger.vaults()[vid]["status"] == "open",
            "a refused settle closed the vault")
    ledger2, path2 = fresh_ledger(pin=False)
    vault2 = mint_usd(ledger2)
    expect_raise(r, "settle_unpinned",
                 lambda: lifecycle.settle(
                     ledger2, vault_id=vault2["vault_id"],
                     attestation=signed(99_000.0),
                     oracle_pubkey=PUBKEY, now=NOW),
                 ledger2, path2)


def check_roll_transitions(r):
    # Trigger rolls both ways and a maturity roll inside the
    # band: successor terms and satoshi conservation.
    cases = [(63_000.0, NOW, "2026-12-10"),
             (117_000.0, NOW, "2026-12-10"),
             (45_000.0, NOW, "2026-12-10"),
             (180_000.0, NOW, "2026-12-10"),
             (90_000.0, MATURITY, "2026-12-17"),
             (99_000.0, MATURITY + 60, "2026-12-17")]
    for dollars, at, ecb in cases:
        ledger, path = fresh_ledger()
        vault = mint_usd(ledger)
        entry = lifecycle.roll(
            ledger, vault_id=vault["vault_id"],
            attestation=signed(dollars, signed_at=at,
                               ecb_date=ecb),
            oracle_pubkey=PUBKEY, now=at)
        s = entry["settlement"]
        p1 = int(dollars * 100)
        where = f"dollars={dollars} at={at}"
        new_coll = entry["new_collateral_sats_per_side"]
        r.check("roll_entry_terms",
                entry["kind"] == "roll"
                and entry["new_p0_cents"] == p1
                and floor_interval_ok(
                    new_coll,
                    Fraction(MINT_CENTS * SPEC_SATS_PER_BTC, p1)),
                where)
        for side in ("user", "hp"):
            top = entry[f"{side}_top_up_sats"]
            excess = entry[f"{side}_excess_sats"]
            r.check("roll_topup_excess_identity",
                    top - excess == new_coll - s[f"{side}_sats"]
                    and min(top, excess) == 0
                    and top >= 0 and excess >= 0,
                    f"{where} {side}")
        r.check("roll_sats_conservation",
                vault["total_sats"] + entry["user_top_up_sats"]
                + entry["hp_top_up_sats"]
                == 2 * new_coll + entry["user_excess_sats"]
                + entry["hp_excess_sats"],
                where)
        vaults = lifecycle.Ledger(path).vaults()
        successor = vaults[entry["new_vault_id"]]
        r.check("roll_successor_terms",
                vaults[vault["vault_id"]]["status"] == "rolled"
                and vaults[vault["vault_id"]]["rolled_into"]
                == entry["new_vault_id"]
                and successor["status"] == "open"
                and successor["p0_cents"] == p1
                and successor["mint_cents"] == MINT_CENTS
                and successor["currency"] == "USD"
                and successor["collateral_sats_per_side"]
                == new_coll
                and successor["total_sats"] == 2 * new_coll
                and successor["rolled_from"] == vault["vault_id"]
                and successor["p0_source"]
                == "oracle-attestation (roll)"
                and successor["created_at"] >= at
                and successor["maturity"]
                == successor["created_at"]
                + SPEC_MATURITY_SECONDS,
                where)
        status = lifecycle.Ledger(path).status()
        r.check("roll_replay_clean",
                status["mint_record_mismatch_vaults"] == []
                and status["close_record_mismatch_vaults"] == [],
                where)
    # WP6 fixed vector: EUR vault at -30% tops up 102,857.
    ledger, _ = fresh_ledger()
    eur = lifecycle.mint(
        ledger, currency="EUR", p0_cents=8_333_333,
        mint_cents=MINT_CENTS, user_pubkey=USER_PK,
        hp_pubkey=HP_PK, created_at=CREATED)
    entry = lifecycle.roll(
        ledger, vault_id=eur["vault_id"],
        attestation=signed(63_000.0), oracle_pubkey=PUBKEY,
        now=NOW)
    r.check("roll_wp6_fixed_vector",
            entry["hp_top_up_sats"] == 102_857
            and entry["new_collateral_sats_per_side"] == 171_428
            and entry["user_excess_sats"] == 1,
            f"{entry['hp_top_up_sats']}")
    # Early roll inside the band refuses; settle still works.
    ledger, path = fresh_ledger()
    vault = mint_usd(ledger)
    for dollars in (63_001.0, 90_000.0, 116_999.0):
        expect_raise(r, "roll_not_due",
                     lambda d=dollars: lifecycle.roll(
                         ledger, vault_id=vault["vault_id"],
                         attestation=signed(d),
                         oracle_pubkey=PUBKEY, now=NOW),
                     ledger, path)
    settled = lifecycle.settle(
        ledger, vault_id=vault["vault_id"],
        attestation=signed(90_000.0), oracle_pubkey=PUBKEY,
        now=NOW)
    r.check("roll_not_due_settle_still_open",
            settled["kind"] == "settle", "settle refused")
    # A roll from either tail refuses atomically -- 301/302
    # settle the vault but carry no real reopening price --
    # and the same vault then settles the tail, so the refusal
    # burned nothing.
    for dollars, step in ((44_999.0, SPEC_TAIL_BELOW_FLOOR),
                          (180_001.0, SPEC_TAIL_ABOVE_CAP)):
        ledger, path = fresh_ledger()
        vault = mint_usd(ledger)
        expect_raise(r, "roll_from_tail_refused",
                     lambda lg=ledger, v=vault, d=dollars:
                     lifecycle.roll(
                         lg, vault_id=v["vault_id"],
                         attestation=signed(d),
                         oracle_pubkey=PUBKEY, now=NOW),
                     ledger, path)
        settled = lifecycle.settle(
            ledger, vault_id=vault["vault_id"],
            attestation=signed(dollars), oracle_pubkey=PUBKEY,
            now=NOW)
        r.check("roll_from_tail_then_settles_tail",
                settled["settlement"]["cet_step"] == step,
                f"dollars={dollars}")
    # Successor backdated before the attestation refuses.
    ledger, path = fresh_ledger()
    vault = mint_usd(ledger)
    expect_raise(r, "roll_successor_backdated",
                 lambda: lifecycle.roll(
                     ledger, vault_id=vault["vault_id"],
                     attestation=signed(63_000.0),
                     oracle_pubkey=PUBKEY, now=NOW,
                     created_at=NOW - 1),
                 ledger, path)
    for bad_created in (float(NOW), True, "now", [NOW]):
        expect_raise(r, "roll_created_at_malformed",
                     lambda b=bad_created: lifecycle.roll(
                         ledger, vault_id=vault["vault_id"],
                         attestation=signed(63_000.0),
                         oracle_pubkey=PUBKEY, now=NOW,
                         created_at=b),
                     ledger, path)


def check_brl_and_cross(r):
    # BRL: attested mint at the live spot, settle at the PTAX
    # fix; a leg-less round refuses before journaling.
    ledger, path = fresh_ledger()
    brl = lifecycle.mint(
        ledger, currency="BRL", p0_cents=51_300_000,
        mint_cents=1_000_000, user_pubkey=USER_PK,
        hp_pubkey=HP_PK, created_at=NOW,
        attestation=signed(90_000.0, with_brl=True),
        oracle_pubkey=PUBKEY, now=NOW)
    r.check("brl_mint_live_spot",
            brl["collateral_sats_per_side"] == 1_949_317
            and brl["total_sats"] == 3_898_634
            and brl["mint_fee_sats"] == 1_949,
            f"{brl['collateral_sats_per_side']}")
    expect_raise(r, "brl_settle_without_leg",
                 lambda: lifecycle.settle(
                     ledger, vault_id=brl["vault_id"],
                     attestation=signed(90_000.0),
                     oracle_pubkey=PUBKEY, now=NOW),
                 ledger, path)
    entry = lifecycle.settle(
        ledger, vault_id=brl["vault_id"],
        attestation=signed(90_000.0, with_brl=True),
        oracle_pubkey=PUBKEY, now=NOW)
    s = entry["settlement"]
    r.check("brl_settle_ptax_fix",
            s["attested_price_cents"] == 51_120_000
            and (s["user_sats"], s["hp_sats"])
            == (1_959_113, 1_939_521)
            and s["grid_deviation_sats"] == 2_931,
            f"{s}")
    # Cross-check: USD and EUR closed on the same round.
    ledger, path = fresh_ledger()
    usd = mint_usd(ledger)
    eur = lifecycle.mint(
        ledger, currency="EUR", p0_cents=8_333_333,
        mint_cents=MINT_CENTS, user_pubkey=USER_PK,
        hp_pubkey=HP_PK, created_at=CREATED)
    expect_raise(r, "cross_check_missing_legs",
                 lambda: lifecycle.cross_check(ledger),
                 ledger, path)
    lifecycle.settle(ledger, vault_id=usd["vault_id"],
                     attestation=signed(99_000.0),
                     oracle_pubkey=PUBKEY, now=NOW)
    expect_raise(r, "cross_check_one_leg",
                 lambda: lifecycle.cross_check(ledger),
                 ledger, path)
    lifecycle.settle(ledger, vault_id=eur["vault_id"],
                     attestation=signed(99_000.0),
                     oracle_pubkey=PUBKEY, now=NOW)
    result = lifecycle.cross_check(ledger)
    implied = Fraction(result["btc_usd_cents"],
                       result["btc_eur_cents"])
    attested = Fraction(result["eur_usd_micro"], 1_000_000)
    deviation = abs(implied - attested) / attested * 10_000
    r.check("cross_check_terms",
            result["oracle_signed_at"] == NOW
            and result["within_tolerance"] is True
            and result["tolerance_bps"] == 50
            and deviation <= 50
            and abs(Fraction(result["deviation_bps"])
                    - deviation) <= 1,
            f"{result}")
    r.measure_max("cross_check_deviation_bps", deviation,
                  "same-round USD/EUR")


# ----------------------------------------------------------------
# Malformed direct API: LifecycleError, never a leaked builtin,
# and the writer never emits a record its own replay flags
# ----------------------------------------------------------------

BAD_INTS = [True, False, 1.0, 1.5, "100", None, [100], {"v": 1},
            b"100"]


def check_malformed_math(r):
    for bad in BAD_INTS:
        expect_raise(r, "collateral_malformed",
                     lambda b=bad: lifecycle.collateral_sats(
                         b, MINT_CENTS))
        expect_raise(r, "collateral_malformed_mint",
                     lambda b=bad: lifecycle.collateral_sats(
                         P0_USD, b))
        expect_raise(r, "fee_malformed",
                     lambda b=bad: lifecycle.fee_sats(b, 10))
        expect_raise(r, "fee_malformed_bps",
                     lambda b=bad: lifecycle.fee_sats(1_000, b))
        expect_raise(r, "settle_malformed_total",
                     lambda b=bad: lifecycle.settle_sats(
                         b, MINT_CENTS, P0_USD))
        expect_raise(r, "settle_malformed_price",
                     lambda b=bad: lifecycle.settle_sats(
                         222_222, MINT_CENTS, b))
        expect_raise(r, "cet_malformed_step",
                     lambda b=bad: lifecycle.cet_payout(
                         P0_USD, MINT_CENTS, 222_222, b))
        expect_raise(r, "cet_for_price_malformed",
                     lambda b=bad: lifecycle.cet_for_price(
                         P0_USD, MINT_CENTS, 222_222, b))
        expect_raise(r, "roll_due_malformed",
                     lambda b=bad: lifecycle.roll_due(
                         P0_USD, b, CREATED, MATURITY))
        expect_raise(r, "vault_id_malformed_p0",
                     lambda b=bad: lifecycle.vault_id_hex(
                         USER_PK, HP_PK, "USD", b, MINT_CENTS,
                         CREATED))
    for label, fn in [
            ("collateral_zero_p0",
             lambda: lifecycle.collateral_sats(0, MINT_CENTS)),
            ("collateral_negative_mint",
             lambda: lifecycle.collateral_sats(P0_USD, -1)),
            ("fee_negative_amount",
             lambda: lifecycle.fee_sats(-1, 10)),
            ("fee_negative_bps",
             lambda: lifecycle.fee_sats(1_000, -10)),
            ("settle_negative_total",
             lambda: lifecycle.settle_sats(-5, MINT_CENTS,
                                           P0_USD)),
            ("settle_negative_mint",
             lambda: lifecycle.settle_sats(222_222, -MINT_CENTS,
                                           P0_USD)),
            ("settle_zero_price",
             lambda: lifecycle.settle_sats(222_222, MINT_CENTS,
                                           0)),
            ("vault_id_negative_created",
             lambda: lifecycle.vault_id_hex(
                 USER_PK, HP_PK, "USD", P0_USD, MINT_CENTS, -1)),
            ("vault_id_huge_p0",
             lambda: lifecycle.vault_id_hex(
                 USER_PK, HP_PK, "USD", 2 ** 64, MINT_CENTS,
                 CREATED)),
            ("vault_id_unknown_currency",
             lambda: lifecycle.vault_id_hex(
                 USER_PK, HP_PK, "JPY", P0_USD, MINT_CENTS,
                 CREATED)),
            ("vault_id_currency_list",
             lambda: lifecycle.vault_id_hex(
                 USER_PK, HP_PK, ["USD"], P0_USD, MINT_CENTS,
                 CREATED)),
            ("vault_id_same_parties",
             lambda: lifecycle.vault_id_hex(
                 USER_PK, USER_PK, "USD", P0_USD, MINT_CENTS,
                 CREATED))]:
        expect_raise(r, label, fn)


def check_malformed_transitions(r):
    ledger, path = fresh_ledger()
    vault = mint_usd(ledger)
    vid = vault["vault_id"]
    # Mint field types: a float/bool/string term must refuse,
    # never journal a record replay then flags.
    for field in ("p0_cents", "mint_cents", "created_at"):
        for bad in (float(P0_USD), True, "9000000", None, [1]):
            call = dict(currency="USD", p0_cents=P0_USD,
                        mint_cents=MINT_CENTS, user_pubkey=USER_PK,
                        hp_pubkey=HP_PK, created_at=NOW + 100)
            call[field] = bad
            expect_raise(r, f"mint_malformed_{field}",
                         lambda c=call: lifecycle.mint(ledger,
                                                       **c),
                         ledger, path)
    for bad_currency in (["USD"], None, 5, "usd", "JPY", ""):
        expect_raise(r, "mint_malformed_currency",
                     lambda b=bad_currency: lifecycle.mint(
                         ledger, currency=b, p0_cents=P0_USD,
                         mint_cents=MINT_CENTS, user_pubkey=USER_PK,
                         hp_pubkey=HP_PK, created_at=NOW + 200),
                     ledger, path)
    # Provenance cannot be asserted by the caller: a forged
    # p0_source or a rolled_from without a roll refuses instead
    # of journaling a self-flagged record.
    for label, kwargs in [
            ("p0_source_attested",
             dict(p0_source="oracle-attestation")),
            ("p0_source_roll_without_roll",
             dict(p0_source="oracle-attestation (roll)",
                  rolled_from=vid)),
            ("p0_source_garbage", dict(p0_source="banana")),
            ("rolled_from_alone", dict(rolled_from=vid)),
            ("rolled_from_garbage", dict(rolled_from=5))]:
        call = dict(currency="USD", p0_cents=P0_USD,
                    mint_cents=9_999, user_pubkey=USER_PK,
                    hp_pubkey=HP_PK, created_at=NOW + 300)
        call.update(kwargs)
        expect_raise(r, "mint_" + label,
                     lambda c=call: lifecycle.mint(ledger, **c),
                     ledger, path)
    # Settle/roll caller shapes.
    for bad_vid in (None, 5, True, ["x"], {"v": 1}, b"x" * 64):
        expect_raise(r, "settle_malformed_vault_id",
                     lambda b=bad_vid: lifecycle.settle(
                         ledger, vault_id=b,
                         attestation=signed(99_000.0),
                         oracle_pubkey=PUBKEY, now=NOW),
                     ledger, path)
        expect_raise(r, "roll_malformed_vault_id",
                     lambda b=bad_vid: lifecycle.roll(
                         ledger, vault_id=b,
                         attestation=signed(63_000.0),
                         oracle_pubkey=PUBKEY, now=NOW),
                     ledger, path)
    for bad_key in (None, "x" * 32, 5, PUBKEY[:31], True):
        expect_raise(r, "settle_malformed_oracle_key",
                     lambda b=bad_key: lifecycle.settle(
                         ledger, vault_id=vid,
                         attestation=signed(99_000.0),
                         oracle_pubkey=b, now=NOW),
                     ledger, path)
    for bad_now in ("now", float(NOW), True, -1, [NOW]):
        expect_raise(r, "settle_malformed_now",
                     lambda b=bad_now: lifecycle.settle(
                         ledger, vault_id=vid,
                         attestation=signed(99_000.0),
                         oracle_pubkey=PUBKEY, now=b),
                     ledger, path)
        expect_raise(r, "mint_malformed_now",
                     lambda b=bad_now: lifecycle.mint(
                         ledger, currency="USD", p0_cents=P0_USD,
                         mint_cents=9_998, user_pubkey=USER_PK,
                         hp_pubkey=HP_PK, created_at=NOW,
                         attestation=signed(90_000.0),
                         oracle_pubkey=PUBKEY, now=b),
                     ledger, path)
    # A non-ledger first argument refuses, never AttributeError.
    for bad_ledger in (None, "ledger", 5, {}, []):
        expect_raise(r, "mint_malformed_ledger",
                     lambda b=bad_ledger: lifecycle.mint(
                         b, currency="USD", p0_cents=P0_USD,
                         mint_cents=MINT_CENTS, user_pubkey=USER_PK,
                         hp_pubkey=HP_PK, created_at=NOW))
        expect_raise(r, "cross_check_malformed_ledger",
                     lambda b=bad_ledger: lifecycle.cross_check(b))
    r.check("malformed_transitions_leave_open",
            ledger.vaults()[vid]["status"] == "open"
            and ledger.status()["mint_record_mismatch_vaults"]
            == [],
            "malformed call journaled or flagged a record")


def check_ledger_append_and_load(r):
    ledger, path = fresh_ledger()
    mint_usd(ledger)
    # Secret material refuses at any depth, any case.
    for event in ({"kind": "x", "private_key": "00"},
                  {"kind": "x", "Private_Key": "00"},
                  {"kind": "x", "nested": {"seed": "words"}},
                  {"kind": "x", "items": [{"privkey": "00"}]},
                  {"kind": "x", "secret_hex": "00"}):
        expect_raise(r, "append_secret_material",
                     lambda e=event: ledger.append(e),
                     ledger, path)
    # Malformed events refuse as LifecycleError, atomically.
    for bad in ([1, 2], "event", None, 5, True,
                {1: "x"}, {"kind": "x", "v": b"bytes"},
                {"kind": "x", "v": {1, 2}},
                {"kind": "x", "v": float("nan")},
                {"kind": "x", "v": float("inf")},
                {"kind": "x", "v": object()}):
        expect_raise(r, "append_malformed_event",
                     lambda b=bad: ledger.append(b),
                     ledger, path)
    # Strict JSON: duplicates and non-JSON constants refuse.
    for text in ('{"a": 1, "a": 2}', '{"a": NaN}',
                 '{"a": Infinity}', 'not json', '{"a": }',
                 '{"a": {"b": 1, "b": 2}}'):
        expect_raise(r, "strict_json_refusal",
                     lambda t=text: lifecycle.strict_json_loads(t))
    r.check("strict_json_accepts",
            lifecycle.strict_json_loads('{"a": [1, 1.0, true]}')
            == {"a": [1, 1.0, True]},
            "strict parser refused valid JSON")
    # Load refusals: tampered hash, seq gap, non-object line,
    # invalid UTF-8, duplicate keys in a line, a directory.
    base_lines = path.read_text().splitlines()

    def load_variant(name, data_bytes):
        _LEDGER_SEQ[0] += 1
        variant = Path(_TMP.name) / f"variant-{_LEDGER_SEQ[0]}.jsonl"
        variant.write_bytes(data_bytes)
        expect_raise(r, name,
                     lambda: lifecycle.Ledger(variant))

    tampered = json.loads(base_lines[1])
    tampered["collateral_sats_per_side"] = 1
    load_variant("load_tampered_hash",
                 ("\n".join([base_lines[0],
                             json.dumps(tampered,
                                        sort_keys=True)])
                  + "\n").encode())
    load_variant("load_non_object_line", b"[1, 2, 3]\n")
    load_variant("load_invalid_utf8", b'{"kind": "\xff"}\n')
    load_variant("load_duplicate_keys",
                 b'{"kind": "mint", "kind": "transfer"}\n')
    load_variant("load_truncated_line",
                 (base_lines[0] + "\n" + base_lines[1][:40]
                  + "\n").encode())
    expect_raise(r, "load_directory_path",
                 lambda: lifecycle.Ledger(Path(_TMP.name)))
    expect_raise(r, "load_none_path",
                 lambda: lifecycle.Ledger(None))
    # Blank lines are skipped; an empty file is an empty ledger.
    _LEDGER_SEQ[0] += 1
    blank = Path(_TMP.name) / f"blank-{_LEDGER_SEQ[0]}.jsonl"
    blank.write_text("\n\n" + "\n\n".join(base_lines) + "\n\n")
    r.check("load_blank_lines_skipped",
            len(lifecycle.Ledger(blank).entries)
            == len(base_lines),
            "blank lines broke the load")
    # Symlink ledger path refuses at load and append.
    _LEDGER_SEQ[0] += 1
    link = Path(_TMP.name) / f"link-{_LEDGER_SEQ[0]}.jsonl"
    os.symlink(path, link)
    expect_raise(r, "load_symlink_refused",
                 lambda: lifecycle.Ledger(link))
    # Accessor isolation: mutating a returned entry or a
    # replayed settlement changes neither memory nor file.
    ledger2, path2 = fresh_ledger()
    vault = mint_usd(ledger2)
    vault["collateral_sats_per_side"] = 1
    entry = lifecycle.settle(
        ledger2, vault_id=vault["vault_id"],
        attestation=signed(99_000.0), oracle_pubkey=PUBKEY,
        now=NOW)
    entry["settlement"]["user_sats"] = 1
    state = ledger2.vaults()[vault["vault_id"]]
    state["settlement"]["user_sats"] = 2
    reloaded = lifecycle.Ledger(path2)
    r.check("accessor_isolation",
            ledger2.vaults()[vault["vault_id"]]["settlement"]
            ["user_sats"] == 101_010
            and reloaded.vaults() == ledger2.vaults()
            and ledger2.status()["close_record_mismatch_vaults"]
            == [],
            "returned-entry mutation corrupted the ledger")


# ----------------------------------------------------------------
# Rechained forgeries: replay re-derivation must flag them
# ----------------------------------------------------------------

def _base_entries(kind):
    ledger, path = fresh_ledger()
    vault = mint_usd(ledger)
    if kind == "settle":
        lifecycle.settle(ledger, vault_id=vault["vault_id"],
                         attestation=signed(99_000.0),
                         oracle_pubkey=PUBKEY, now=NOW)
    elif kind == "roll":
        lifecycle.roll(ledger, vault_id=vault["vault_id"],
                       attestation=signed(63_000.0),
                       oracle_pubkey=PUBKEY, now=NOW)
    elif kind == "maturity_roll":
        lifecycle.roll(
            ledger, vault_id=vault["vault_id"],
            attestation=signed(90_000.0, signed_at=MATURITY,
                               ecb_date="2026-12-17"),
            oracle_pubkey=PUBKEY, now=MATURITY)
    return [json.loads(line)
            for line in path.read_text().splitlines()]


def _rechain(entries):
    prev = None
    out = []
    for i, entry in enumerate(entries):
        entry = copy.deepcopy(entry)
        if "seq" not in entry:
            entry["seq"] = i
        entry["prev_hash"] = prev
        body = {k: v for k, v in entry.items()
                if k != "entry_hash"}
        entry["entry_hash"] = hashlib.sha256(
            json.dumps(body, sort_keys=True,
                       separators=(",", ":"),
                       allow_nan=False).encode()).hexdigest()
        prev = entry["entry_hash"]
        out.append(entry)
    return out


def _load_entries(entries):
    _LEDGER_SEQ[0] += 1
    path = Path(_TMP.name) / f"forged-{_LEDGER_SEQ[0]}.jsonl"
    path.write_text("".join(
        json.dumps(e, sort_keys=True) + "\n"
        for e in _rechain(entries)))
    return lifecycle.Ledger(path), path


_FLAG_KEYS = ("invalid_party_key_vaults",
              "mint_record_mismatch_vaults",
              "close_record_mismatch_vaults",
              "oracle_pin_mismatch_entries",
              "unknown_record_entries",
              "unaudited_field_entries",
              "oracle_unpinned_vaults",
              "oracle_key_mismatch_vaults")


def _flags(ledger):
    status = ledger.status()
    return {key: status[key] for key in _FLAG_KEYS if status[key]}


def _expect_flagged(r, kind, entries):
    try:
        ledger, path = _load_entries(entries)
    except lifecycle.LifecycleError:
        r.refuse(kind + "_load_refused")
        return
    flags = _flags(ledger)
    r.check(kind + "_flagged", bool(flags),
            f"{kind} replayed clean")
    blocking = {"oracle_pin_mismatch_entries",
                "unknown_record_entries",
                "unaudited_field_entries"}
    if flags and blocking & set(flags):
        # A broken trust root or unaudited record refuses
        # every further transition (header).
        expect_raise(r, kind + "_transition_refused",
                     lambda: lifecycle.mint(
                         ledger, currency="EUR",
                         p0_cents=8_333_333, mint_cents=MINT_CENTS,
                         user_pubkey=USER_PK, hp_pubkey=HP_PK,
                         created_at=NOW + 500),
                     ledger, path)
    elif flags:
        # Measured design limit: a flagged mint/close record
        # refuses closing that vault (checked in the
        # transition sections), but minting an unrelated new
        # vault on the same ledger still works -- the flag
        # quarantines the record, not the operator.
        r.refuse(kind + "_flagged_history_new_mint_allowed")


def check_forgeries(r):
    settle_base = _base_entries("settle")
    roll_base = _base_entries("roll")
    maturity_base = _base_entries("maturity_roll")
    vid = settle_base[1]["vault_id"]
    # Baselines replay clean; legacy fee-field absence and an
    # integer cross-divergence are documented clean shapes.
    for label, entries in [("settle", settle_base),
                           ("roll", roll_base),
                           ("maturity_roll", maturity_base)]:
        ledger, _ = _load_entries(entries)
        r.check("forgery_baseline_clean", _flags(ledger) == {},
                label)
    legacy = copy.deepcopy(settle_base)
    del legacy[1]["mint_fee_bps"], legacy[1]["mint_fee_sats"]
    s = legacy[2]["settlement"]
    del s["redeem_fee_bps"], s["redeem_fee_sats"]
    del s["user_net_sats"]
    ledger, _ = _load_entries(legacy)
    r.check("forgery_legacy_fee_fields_absent_clean",
            _flags(ledger) == {}, f"{_flags(ledger)}")
    r.refuse("legacy_fee_fields_measured")

    def mutated(base, fn):
        entries = copy.deepcopy(base)
        fn(entries)
        return entries

    # Value forgeries on the pin and mint records.
    mint_mutations = [
        ("pin_mode_live", lambda e: e[0].update(mode="live")),
        ("pin_key_other_valid",
         lambda e: e[0].update(
             oracle_pubkey=OTHER_PUBKEY.hex())),
        ("pin_key_garbage",
         lambda e: e[0].update(oracle_pubkey="00" * 32)),
        ("pin_key_uppercase",
         lambda e: e[0].update(
             oracle_pubkey=e[0]["oracle_pubkey"].upper())),
        ("mint_mode_live", lambda e: e[1].update(mode="live")),
        ("mint_currency_eur",
         lambda e: e[1].update(currency="EUR")),
        ("mint_p0_plus_one",
         lambda e: e[1].update(p0_cents=e[1]["p0_cents"] + 1)),
        ("mint_source_relabelled_attested",
         lambda e: e[1].update(p0_source="oracle-attestation")),
        ("mint_source_roll",
         lambda e: e[1].update(
             p0_source="oracle-attestation (roll)")),
        ("mint_oracle_signed_at_invented",
         lambda e: e[1].update(oracle_signed_at=NOW)),
        ("mint_oracle_key_invented",
         lambda e: e[1].update(oracle_pubkey=PUBKEY.hex())),
        ("mint_cents_plus_one",
         lambda e: e[1].update(
             mint_cents=e[1]["mint_cents"] + 1)),
        ("mint_collateral_inflated",
         lambda e: e[1].update(
             collateral_sats_per_side=e[1][
                 "collateral_sats_per_side"] * 10)),
        ("mint_total_inflated",
         lambda e: e[1].update(
             total_sats=e[1]["total_sats"] * 10)),
        ("mint_fee_bps_changed",
         lambda e: e[1].update(mint_fee_bps=0)),
        ("mint_fee_sats_zeroed",
         lambda e: e[1].update(mint_fee_sats=0)),
        ("mint_user_key_swapped",
         lambda e: e[1].update(user_pubkey=THIRD_PK.hex())),
        ("mint_user_key_uppercase",
         lambda e: e[1].update(
             user_pubkey=e[1]["user_pubkey"].upper())),
        ("mint_hp_equals_user",
         lambda e: e[1].update(hp_pubkey=e[1]["user_pubkey"])),
        ("mint_created_plus_one",
         lambda e: e[1].update(
             created_at=e[1]["created_at"] + 1)),
        ("mint_maturity_extended",
         lambda e: e[1].update(
             maturity=e[1]["maturity"] + 86_400)),
        ("mint_rolled_from_invented",
         lambda e: e[1].update(rolled_from=vid)),
        ("mint_funding_txid_invented",
         lambda e: e[1].update(funding_txid="ab" * 32)),
        ("mint_vault_id_rewritten",
         lambda e: e[1].update(vault_id="0" * 64)),
    ]
    for label, fn in mint_mutations:
        _expect_flagged(r, "forgery_" + label,
                        mutated(settle_base, fn))
    # Value forgeries on the settle record.
    def settle_mut(field, value):
        return lambda e: e[2]["settlement"].update(
            {field: value(e[2]["settlement"])
             if callable(value) else value})

    settle_mutations = [
        ("settle_mode_live", lambda e: e[2].update(mode="live")),
        ("settle_currency_eur",
         lambda e: e[2].update(currency="EUR")),
        ("settle_vault_unknown",
         lambda e: e[2].update(vault_id="0" * 64)),
        ("settle_price_plus_100",
         settle_mut("attested_price_cents",
                    lambda s: s["attested_price_cents"] + 100)),
        ("settle_signed_before_creation",
         settle_mut("oracle_signed_at", CREATED - 1)),
        ("settle_signer_other",
         settle_mut("oracle_pubkey", OTHER_PUBKEY.hex())),
        ("settle_cross_over_tolerance",
         settle_mut("cross_divergence_bps", 51)),
        ("settle_cross_negative",
         settle_mut("cross_divergence_bps", -1)),
        ("settle_cet_step_plus_one",
         settle_mut("cet_step", lambda s: s["cet_step"] + 1)),
        ("settle_cet_price_plus_one",
         settle_mut("cet_price_cents",
                    lambda s: s["cet_price_cents"] + 1)),
        ("settle_user_payout_inflated",
         settle_mut("user_sats", lambda s: s["user_sats"] + 1)),
        ("settle_hp_payout_zeroed",
         settle_mut("hp_sats", 0)),
        ("settle_exact_user_plus_one",
         settle_mut("exact_user_sats",
                    lambda s: s["exact_user_sats"] + 1)),
        ("settle_deviation_plus_one",
         settle_mut("grid_deviation_sats",
                    lambda s: s["grid_deviation_sats"] + 1)),
        ("settle_fee_bps_changed",
         settle_mut("redeem_fee_bps", 0)),
        ("settle_fee_sats_zeroed",
         settle_mut("redeem_fee_sats", 0)),
        ("settle_user_net_inflated",
         settle_mut("user_net_sats",
                    lambda s: s["user_net_sats"] + 1)),
        ("settle_txid_invented",
         settle_mut("settlement_txid", "cd" * 32)),
        ("settle_eur_micro_zero",
         settle_mut("eur_usd_micro", 0)),
    ]
    for label, fn in settle_mutations:
        _expect_flagged(r, "forgery_" + label,
                        mutated(settle_base, fn))
    # Roll-record forgeries, successor included.
    roll_mutations = [
        ("roll_new_vault_unknown",
         lambda e: e[2].update(new_vault_id="0" * 64)),
        ("roll_new_p0_plus_one",
         lambda e: e[2].update(
             new_p0_cents=e[2]["new_p0_cents"] + 1)),
        ("roll_new_collateral_plus_one",
         lambda e: e[2].update(
             new_collateral_sats_per_side=e[2][
                 "new_collateral_sats_per_side"] + 1)),
        ("roll_hp_top_up_plus_one",
         lambda e: e[2].update(
             hp_top_up_sats=e[2]["hp_top_up_sats"] + 1)),
        ("roll_hp_excess_plus_one",
         lambda e: e[2].update(
             hp_excess_sats=e[2]["hp_excess_sats"] + 1)),
        ("roll_user_top_up_plus_one",
         lambda e: e[2].update(
             user_top_up_sats=e[2]["user_top_up_sats"] + 1)),
        ("roll_user_excess_plus_one",
         lambda e: e[2].update(
             user_excess_sats=e[2]["user_excess_sats"] + 1)),
        ("roll_successor_p0_changed",
         lambda e: e[3].update(p0_cents=e[3]["p0_cents"] + 1)),
        ("roll_successor_rolled_from_erased",
         lambda e: e[3].update(rolled_from=None)),
        ("roll_successor_source_fixture",
         lambda e: e[3].update(
             p0_source="operator-asserted-fixture")),
        ("roll_successor_backdated",
         lambda e: e[3].update(created_at=NOW - 1,
                               maturity=NOW - 1
                               + SPEC_MATURITY_SECONDS)),
        ("roll_successor_missing", lambda e: e.pop(3)),
    ]
    for label, fn in roll_mutations:
        _expect_flagged(r, "forgery_" + label,
                        mutated(roll_base, fn))
    # A maturity roll whose attestation predates maturity was
    # not due: re-derivation judges the premise.
    _expect_flagged(
        r, "forgery_roll_not_due",
        mutated(maturity_base,
                lambda e: e[2]["settlement"].update(
                    oracle_signed_at=MATURITY - 1)))
    # Structural forgeries: second close, second pin,
    # duplicate mint, unknown kind, extra/missing fields.
    structural = [
        ("second_close",
         lambda e: e.append(copy.deepcopy(e[2]))),
        ("second_pin_same_key",
         lambda e: e.append(copy.deepcopy(e[0]))),
        ("second_pin_other_key",
         lambda e: e.append(
             {"kind": "pin-oracle", "mode": "dry-run",
              "oracle_pubkey": OTHER_PUBKEY.hex()})),
        ("duplicate_mint",
         lambda e: e.append(copy.deepcopy(e[1]))),
        ("unknown_kind_transfer",
         lambda e: e.append(
             {"kind": "transfer", "mode": "live",
              "vault_id": vid, "amount_sats": 1})),
        ("extra_field_mint",
         lambda e: e[1].update(beneficiary="someone")),
        ("extra_field_private_key",
         lambda e: e[1].update(private_key="00" * 32)),
        ("extra_field_settlement",
         lambda e: e[2]["settlement"].update(
             live_payout_address="bc1qexample")),
        ("extra_field_pin",
         lambda e: e[0].update(note="rotated")),
        ("missing_field_mint",
         lambda e: e[1].pop("hp_pubkey")),
        ("missing_field_settlement",
         lambda e: e[2]["settlement"].pop("user_sats")),
        ("missing_field_close",
         lambda e: e[2].pop("settlement")),
    ]
    for label, fn in structural:
        _expect_flagged(r, "forgery_" + label,
                        mutated(settle_base, fn))
    # Equal-valued type flips: every integer field of the
    # mint/settle/roll records flipped to float, and 0/1
    # fields to bool, must flag -- the writer's shape is part
    # of the record. cross_divergence_bps is the documented
    # exception (the oracle records it as a float).
    for base_label, base in (("settle", settle_base),
                             ("roll", roll_base)):
        for index, entry in enumerate(base):
            for field, value in list(entry.items()):
                if field in ("seq", "prev_hash", "entry_hash"):
                    continue
                if type(value) is int:
                    _expect_flagged(
                        r, f"type_flip_{base_label}_{field}",
                        mutated(base, lambda e, i=index,
                                f=field, v=value:
                                e[i].update({f: float(v)})))
                    if value in (0, 1):
                        _expect_flagged(
                            r, f"bool_flip_{base_label}_{field}",
                            mutated(base, lambda e, i=index,
                                    f=field, v=value:
                                    e[i].update({f: bool(v)})))
            settlement = entry.get("settlement")
            if isinstance(settlement, dict):
                for field, value in list(settlement.items()):
                    if type(value) is int:
                        _expect_flagged(
                            r, f"type_flip_{base_label}_s_{field}",
                            mutated(
                                base,
                                lambda e, i=index, f=field,
                                v=value: e[i]["settlement"]
                                .update({f: float(v)})))
                        if value in (0, 1):
                            _expect_flagged(
                                r,
                                f"bool_flip_{base_label}_s_{field}",
                                mutated(
                                    base,
                                    lambda e, i=index, f=field,
                                    v=value: e[i]["settlement"]
                                    .update({f: bool(v)})))
    # Chain-field type flips refuse at load.
    for label, fn in [
            ("seq_float", lambda e: e[1].update(seq=1.0)),
            ("seq_bool", lambda e: e[1].update(seq=True)),
            ("seq_string", lambda e: e[1].update(seq="1")),
            ("seq_gap", lambda e: e[1].update(seq=7))]:
        entries = mutated(settle_base, fn)
        _LEDGER_SEQ[0] += 1
        path = Path(_TMP.name) / f"chain-{_LEDGER_SEQ[0]}.jsonl"
        path.write_text("".join(
            json.dumps(e, sort_keys=True) + "\n"
            for e in _rechain(entries)))
        expect_raise(r, "forgery_" + label,
                     lambda p=path: lifecycle.Ledger(p))
    # A flagged vault itself cannot close, atomically: an
    # inflated mint refuses settle, and a roll with a
    # rewritten payout refuses closing its successor.
    inflated = copy.deepcopy(settle_base[:2])
    inflated[1]["collateral_sats_per_side"] *= 10
    inflated[1]["total_sats"] *= 10
    ledger, path = _load_entries(inflated)
    expect_raise(r, "forgery_inflated_mint_never_settles",
                 lambda: lifecycle.settle(
                     ledger, vault_id=vid,
                     attestation=signed(99_000.0),
                     oracle_pubkey=PUBKEY, now=NOW),
                 ledger, path)
    rewritten = copy.deepcopy(roll_base)
    rewritten[2]["settlement"]["user_sats"] += 1
    ledger, path = _load_entries(rewritten)
    successor_id = roll_base[2]["new_vault_id"]
    expect_raise(r, "forgery_rewritten_roll_successor_refused",
                 lambda: lifecycle.settle(
                     ledger, vault_id=successor_id,
                     attestation=signed(63_000.0),
                     oracle_pubkey=PUBKEY, now=NOW),
                 ledger, path)
    # Measured clean limits (header): fields only the
    # unstored round could judge.
    measured = [
        ("close_eur_micro_plus_one",
         settle_mut("eur_usd_micro",
                    lambda s: s["eur_usd_micro"] + 1)),
        ("close_cross_within_tolerance",
         settle_mut("cross_divergence_bps", 49)),
        ("close_cross_int_zero",
         settle_mut("cross_divergence_bps", 0)),
        ("close_signed_at_plus_one",
         settle_mut("oracle_signed_at",
                    lambda s: s["oracle_signed_at"] + 1)),
    ]
    for label, fn in measured:
        ledger, _ = _load_entries(mutated(settle_base, fn))
        r.check("forgery_measured_clean_" + label,
                _flags(ledger) == {}, f"{_flags(ledger)}")
        r.refuse("forgery_measured_clean_" + label)


def check_status_robustness(r):
    # Malformed record shapes flag or refuse; status() and
    # vaults() never crash with a leaked builtin.
    base = _base_entries("settle")
    shapes = [
        ("kind_list", lambda e: e[1].update(kind=["mint"])),
        ("kind_dict", lambda e: e[1].update(kind={"k": 1})),
        ("kind_none", lambda e: e[1].update(kind=None)),
        ("vault_id_list_mint",
         lambda e: e[1].update(vault_id=["x"])),
        ("vault_id_list_settle",
         lambda e: e[2].update(vault_id=["x"])),
        ("settlement_string",
         lambda e: e[2].update(settlement="paid")),
        ("settlement_list",
         lambda e: e[2].update(settlement=[1, 2])),
        ("settlement_none",
         lambda e: e[2].update(settlement=None)),
        ("p0_source_list",
         lambda e: e[1].update(p0_source=["x"])),
        ("currency_list",
         lambda e: e[1].update(currency=["USD"])),
        ("user_pubkey_int",
         lambda e: e[1].update(user_pubkey=5)),
        ("pin_pubkey_int",
         lambda e: e[0].update(oracle_pubkey=5)),
        ("rolled_from_list",
         lambda e: e[1].update(rolled_from=["x"])),
    ]
    for label, fn in shapes:
        entries = copy.deepcopy(base)
        fn(entries)
        try:
            ledger, path = _load_entries(entries)
            flags = _flags(ledger)
            vaults = ledger.vaults()
        except lifecycle.LifecycleError:
            r.refuse("shape_" + label + "_load_refused")
            continue
        except Exception as exc:
            r.check("shape_" + label + "_no_crash", False,
                    f"raised {type(exc).__name__}: {exc}")
            continue
        r.check("shape_" + label + "_flagged",
                bool(flags) and isinstance(vaults, dict),
                f"{label} replayed clean")
        expect_raise(r, "shape_" + label + "_transition_refused",
                     lambda: lifecycle.cross_check(ledger),
                     ledger, path)


def check_mixed_sequence(r):
    # Several vaults, mixed closes, replay equality and
    # status cleanliness at every step.
    ledger, path = fresh_ledger()
    usd = mint_usd(ledger)
    eur = lifecycle.mint(
        ledger, currency="EUR", p0_cents=8_333_333,
        mint_cents=MINT_CENTS, user_pubkey=USER_PK,
        hp_pubkey=HP_PK, created_at=CREATED)
    brl = lifecycle.mint(
        ledger, currency="BRL", p0_cents=51_300_000,
        mint_cents=1_000_000, user_pubkey=USER_PK,
        hp_pubkey=HP_PK, created_at=NOW,
        attestation=signed(90_000.0, with_brl=True),
        oracle_pubkey=PUBKEY, now=NOW)

    def invariants(label):
        reloaded = lifecycle.Ledger(path)
        status = reloaded.status()
        r.check("mixed_replay_" + label,
                reloaded.vaults() == ledger.vaults()
                and _flags(reloaded) == {}
                and status["entries"] == len(ledger.entries),
                label)

    invariants("minted")
    roll = lifecycle.roll(
        ledger, vault_id=eur["vault_id"],
        attestation=signed(63_000.0), oracle_pubkey=PUBKEY,
        now=NOW)
    invariants("eur_rolled")
    lifecycle.settle(ledger, vault_id=usd["vault_id"],
                     attestation=signed(63_000.0),
                     oracle_pubkey=PUBKEY, now=NOW)
    invariants("usd_settled")
    lifecycle.settle(
        ledger, vault_id=brl["vault_id"],
        attestation=signed(90_000.0, with_brl=True),
        oracle_pubkey=PUBKEY, now=NOW)
    invariants("brl_settled")
    successor = ledger.vaults()[roll["new_vault_id"]]
    r.check("mixed_final_states",
            successor["status"] == "open"
            and ledger.vaults()[usd["vault_id"]]["status"]
            == "settled"
            and ledger.vaults()[eur["vault_id"]]["status"]
            == "rolled"
            and ledger.vaults()[brl["vault_id"]]["status"]
            == "settled",
            f"{successor['status']}")
    # The successor can itself roll at its own trigger.
    lifecycle.roll(
        ledger, vault_id=roll["new_vault_id"],
        attestation=signed(44_100.0, signed_at=NOW + 60,
                           ecb_date="2026-12-10"),
        oracle_pubkey=PUBKEY, now=NOW + 60)
    invariants("successor_rolled")


def run_all():
    r = Results()
    check_constants(r)
    check_collateral_and_fees(r)
    check_settle_math(r)
    check_cet_grid(r)
    check_cet_for_price(r)
    check_roll_due(r)
    check_pubkeys(r)
    check_vault_id(r)
    check_mint_transitions(r)
    check_settle_transitions(r)
    check_roll_transitions(r)
    check_brl_and_cross(r)
    check_malformed_math(r)
    check_malformed_transitions(r)
    check_ledger_append_and_load(r)
    check_forgeries(r)
    check_status_robustness(r)
    check_mixed_sequence(r)
    return r


def _fmt(frac):
    return f"{float(frac):.6g} (exact {frac})"


def main():
    r = run_all()
    total = sum(r.counts.values())
    print("SFD lifecycle ledger property verification "
          "(oracle: whitepaper sections 3.2/4 and the lifecycle "
          "header as spec relations -- rational floor and "
          "round-half-up intervals, CET grid and trigger "
          "fractions, curve-equation key validity, conservation "
          "identities, refusal atomicity against file bytes, "
          "rechained-forgery replay including equal-valued "
          "type flips; no lifecycle formula reimplemented as "
          "its own oracle)")
    for name in sorted(r.counts):
        line = f"  {name}: {r.counts[name]} checks"
        if name in r.worst:
            value, where = r.worst[name]
            line += f", worst measured {_fmt(value)} at {where}"
        if name in r.worst_max:
            value, where = r.worst_max[name]
            line += (f", worst measured max {_fmt(value)} "
                     f"at {where}")
        print(line)
    measured_only = (set(r.worst) | set(r.worst_max)) \
        - set(r.counts)
    for name in sorted(measured_only):
        for label, table in (("worst measured", r.worst),
                             ("worst measured max", r.worst_max)):
            if name in table:
                value, where = table[name]
                print(f"  {name}: {label} {_fmt(value)} "
                      f"at {where}")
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
          "proof and not an independent audit (Phase 3); the "
          "oracle round is not stored, so fields only it could "
          "judge replay as measured above and verify_round at "
          "transition time is the gate; the ledger is dry-run "
          "only, no transaction is built or signed, and the "
          "WP5/WP6 on-chain paths remain Signet-gated.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
