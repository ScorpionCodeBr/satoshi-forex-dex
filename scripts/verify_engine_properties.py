#!/usr/bin/env python3
"""Exhaustive property verification of the SFD mint/redeem engine.

Phase 3 preparation (ROADMAP.md: formal verification), eighth
part, done locally ahead of that phase and mirroring
scripts/verify_router_properties.py and its predecessors. This
is property verification over broad deterministic grids -- it
is NOT a formal proof and NOT an independent audit; both
Phase 3 audits and any mainnet step remain future and
owner-gated.

The subject is prototype/engine.py, the Phase 2 emulated
booking-wired engine: open_vault pins terms and the oracle
set, and mint / redeem / gap_settle / roll_check / roll apply
if and only if their booking booked, priced by the booked
round (whitepaper sections 3.2 and 4; DECISIONS.md section 5
for roll fees recorded not charged, section 10 for the
breaker rules the booking enforces, section 19 for the
below-floor gap settlement). Unlike its pure-math
predecessors the engine is stateful and every applied
transition consumes a signed oracle round judged by
booking.py, so the grids here are sized by signed bookings:
each grid case is a full open/mint/transition cycle in a
fresh engine (signed rounds are reused across fresh engines,
where replay is per-ledger, never within one), plus dense
pre-check grids that present mutated-price rounds the engine
must refuse before booking, and a single-field journal
forgery matrix with the hash chain recomputed.

The oracle is the specification, not the implementation:
accounting identities (total = 2 x collateral per side,
CET user + HP = vault total, user net = user - fee, gap user
= whole total with HP 0, roll old total + top-ups = new
total + excesses, supply = sum of mint sizes of open
vaults); exact rational floor bounds (collateral is the
floor of mint_cents * 1e8 / price, each 0.10% fee is the
floor of one-thousandth of its base -- judged as
fee <= base/1000 < fee+1, never by re-running the fee
formula); CET relations (grid step 0..300, CET price within
rounding of P0 x (0.5 + 0.005 x step), user share within
half a satoshi of the exact peg claim at the CET price
unless clamped at the total, nearest-CET distance within
half a grid step); the enumerated tails (a redeem strictly
above the cap settles tail 302 at exactly the observed cap
split, the same sats at every price above the cap, never a
refund and never a price-scaled claim; strictly below the
floor redeem still refuses before booking, because
gap_settle -- tail 301, the whole vault, no redeem fee --
is that exit; a roll from either tail refuses, a tail
carrying no real reopening price); monotonicity between
paired cases (collateral in price and mint size, CET
step/user/HP in settlement price, gap recovery in price);
exact one-cent flips at the CET floor and cap (including
odd P0, where gap and redeem partition the prices with no
overlap or hole, cap+1 cent landing on 302),
the +-30% roll triggers, maturity, and the zero-collateral
mint boundary; refusal atomicity (a pre-check refusal books
and journals nothing and does not burn the round, a booking
refusal is recorded and changes no balance, supply or
journal); booking-gate relations (mint pause at either tier
during a breaker, stress tier for settlement-family
purposes, round replay and single-use); and journal replay
(to_dict/from_dict round-trip, rechained single-field
forgeries refused). No engine or lifecycle formula is
reimplemented as its own oracle: amounts are observed values
judged by identities, bounds and paired relations, and the
roll-due predicate is judged only at its specification
thresholds (+-30% of P0, 7-day maturity).

One real defect was found by this verification and fixed in
engine.py with regression tests: mint had no state guard, so
a roll successor -- open by continuation, its own mint
single-use unconsumed -- could mint a second time, doubling
supply and producing a journal from_dict itself refused to
reload. Two smaller defects were fixed with it: the
idempotent re-open path leaked booking.BookingError instead
of EngineError, and from_dict accepted version=1.0.

Honest scope: balances are ledger numbers in one process;
no CET is completed, no transaction built, no rollup, token
or real funds; the booking rule is policy for honest
keepers, not an L1 lock; fees accrue to a recorded balance
with no recipient split; top-ups are ledger numbers nobody
is proven to have paid. Signet/test design only: no
mainnet, no token, no real funds.

Usage: python3 scripts/verify_engine_properties.py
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

import attestation_v2  # noqa: E402
import engine  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

# Specification literals, by hand from the whitepaper,
# DECISIONS.md and the engine header: 0.10% mint/redeem fees
# (section 4.1), 1 bp protocol roll fee charged elsewhere
# (DECISIONS.md section 5), CET range [0.5x, 2.0x] of P0 on
# 301 grid steps of 0.5% (section 3.2) plus the enumerated
# tails 301 (strictly below the step-0 price, whole vault)
# and 302 (strictly above the step-300 price, cap split),
# +-30% early-roll trigger, 7-day maturity, 1e8 sats per BTC,
# currencies USD/EUR/BRL.
SPEC_FEE = Fraction(1, 1000)
SPEC_ROLL_FEE = Fraction(1, 10_000)
SPEC_CET_STEPS = 301
SPEC_TAIL_BELOW_FLOOR = 301
SPEC_TAIL_ABOVE_CAP = 302
SPEC_MATURITY_SECONDS = 604_800
SPEC_SATS_PER_BTC = 100_000_000
SPEC_CURRENCIES = {"USD", "EUR", "BRL"}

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
# The secp256k1 generator, a third valid party key.
GEN_KEY = bytes.fromhex(
    "0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16"
    "f81798")
USD = 100
P0 = 90_000 * USD          # 9,000,000 cents
MINT = 10_000              # 100.00 SATX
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
# Fixtures: signed rounds built exactly as
# prototype/tests/test_engine.py builds them (no signing
# shortcut). A signed round may be presented to many fresh
# engines -- replay is per booking ledger -- but never twice
# booked inside one engine except where replay itself is the
# property under test. Mutated copies are used only where the
# property is the refusal classification of a presented round.
# ----------------------------------------------------------------

def selection(stress=False, breaker=False):
    if stress and breaker:
        return stress_twap.select_attested_price(
            63_000 * USD, 44_100 * USD, 53_550 * USD, 4_646_250,
            76_500 * USD)
    if stress:
        return stress_twap.select_attested_price(
            P0, 63_000 * USD, 76_500 * USD, 66_375 * USD, P0)
    return stress_twap.select_attested_price(
        P0, 92_000 * USD, 91_000 * USD, None,
        70_000 * USD if breaker else P0)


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
    rnd, halts = attestation_v2.build_round_v2(**kwargs)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS[tier])


def calm(cents, offset=0, tier="normal", now=NOW,
         ecb_date="2026-12-10"):
    """A calm signed round attesting exactly `cents` USD cents."""
    usd = cents / 100
    scale = cents / P0
    sel = stress_twap.select_attested_price(
        cents, cents, cents, None, cents)
    return signed(
        sel, tier=tier, twap_end=now - offset, now=now,
        ecb_date=ecb_date,
        btc_usd_spot_prices={"coinbase": usd * 1.0001,
                             "kraken": usd * 0.9999,
                             "bitstamp": usd},
        btc_eur_spot_prices={"coinbase": 83_340.0 * scale,
                             "kraken": 83_330.0 * scale,
                             "bitstamp": 83_333.33 * scale})


def signed_brl(price_usd=90_000, live_brl=513_000.0, **overrides):
    """Signed round carrying a brl_leg (design rates, as in
    prototype/tests/test_engine_brl.py)."""
    scale = price_usd / 90_000
    kwargs = dict(
        selection=stress_twap.select_attested_price(
            price_usd * USD, price_usd * USD, price_usd * USD,
            None, price_usd * USD),
        twap_end=NOW,
        btc_usd_spot_prices={"coinbase": price_usd + 10.0,
                             "kraken": price_usd - 10.0,
                             "bitstamp": float(price_usd)},
        btc_eur_spot_prices={"coinbase": 83_340.0 * scale,
                             "kraken": 83_330.0 * scale,
                             "bitstamp": 83_333.33 * scale},
        eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                        "bitstamp": 1.0801},
        ecb_date="2026-12-10", threshold_tier="normal",
        oracle_set_id=ORACLE_SET_ID, now=NOW,
        ptax_buy_usd_brl_micro=5_679_660,
        ptax_sell_usd_brl_micro=5_680_340, ptax_date="2026-12-11",
        btc_brl_spot_prices={"venue_a": live_brl - 100.0,
                             "venue_b": live_brl,
                             "venue_c": live_brl + 100.0})
    kwargs.update(overrides)
    rnd, halts = attestation_v2.build_round_v2(**kwargs)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS["normal"])


MINT_ROUND = calm(P0)
BASE_ROUND = calm(P0, offset=60)


def opened(currency="USD", mint_cents=MINT, vault_id="vault-1",
           eng=None):
    eng = eng if eng is not None else engine.Engine()
    eng.open_vault(vault_id, currency=currency,
                   mint_cents=mint_cents, user_pubkey=USER_KEY,
                   hp_pubkey=HP_KEY, oracle_set_id=ORACLE_SET_ID,
                   tier_pubkeys=TIER_PUBKEYS)
    return eng


def minted(currency="USD", mint_cents=MINT, vault_id="vault-1",
           rnd=None):
    eng = opened(currency, mint_cents, vault_id)
    result = eng.mint(vault_id, rnd if rnd is not None else MINT_ROUND,
                      stress_fired=False, breaker_active=False,
                      now=NOW)
    assert result.applied, result.failures
    return eng


def snapshot(eng, vault_ids=("vault-1",)):
    """Balances/supply/fees/journal shape, without the booking
    ledger (whose recorded refusals are audit evidence)."""
    journal = eng.journal
    return (len(journal),
            journal[-1]["entry_hash"] if journal else None,
            eng.fees_sats,
            tuple(eng.supply_cents(c) for c in ("USD", "EUR", "BRL")),
            tuple(eng.vault(v) for v in vault_ids))


def expect_raise(r, kind, fn, eng=None, vault_ids=("vault-1",),
                 full=False):
    """fn must raise EngineError and change nothing: balances,
    supply and journal always; the whole to_dict (booking
    ledger included, so the round is not burned) when full."""
    before = eng.to_dict() if (eng is not None and full) else None
    snap = snapshot(eng, vault_ids) if eng is not None else None
    booking_len = len(eng.booking_ledger) if eng is not None else None
    try:
        fn()
    except engine.EngineError:
        r.refuse(kind)
        if eng is not None:
            r.check(kind + "_atomic",
                    snapshot(eng, vault_ids) == snap
                    and len(eng.booking_ledger) == booking_len
                    and (before is None or eng.to_dict() == before),
                    f"{kind} mutated state")
        return True
    except Exception as exc:  # wrong exception type is a failure
        r.check(kind + "_raises_engine_error", False,
                f"{kind} raised {type(exc).__name__}: {exc}")
        return False
    r.check(kind + "_raises_engine_error", False,
            f"{kind} did not raise")
    return False


def expect_raise_dense(r, kind, fn, eng):
    """Dense pre-check grid variant: fn must raise EngineError
    with booking length, fees and supply unchanged per case;
    the caller compares a full snapshot once after the loop."""
    booking_len = len(eng.booking_ledger)
    fees = eng.fees_sats
    supply = eng.supply_cents("USD")
    try:
        fn()
    except engine.EngineError:
        r.refuse(kind)
        r.check(kind + "_atomic",
                len(eng.booking_ledger) == booking_len
                and eng.fees_sats == fees
                and eng.supply_cents("USD") == supply,
                f"{kind} mutated state")
        return True
    except Exception as exc:
        r.check(kind + "_raises_engine_error", False,
                f"{kind} raised {type(exc).__name__}: {exc}")
        return False
    r.check(kind + "_raises_engine_error", False,
            f"{kind} did not raise")
    return False


def expect_refused(r, kind, result, eng, vault_ids=("vault-1",),
                   snap=None, booking_len=None):
    """A booking refusal: recorded, applied=False, no balance,
    supply, fee or journal change."""
    r.refuse(kind)
    r.check(kind + "_refused_recorded",
            not result.applied and result.failures
            and result.journal_seq is None and result.entry is None
            and snapshot(eng, vault_ids) == snap
            and len(eng.booking_ledger) == booking_len + 1,
            f"applied={result.applied} failures={result.failures}")


def floor_bounds(r, name, observed, exact, where):
    """observed is the floor of exact (a Fraction): the spec
    relation, judged without re-running any formula."""
    r.check(name, observed <= exact < observed + 1,
            f"{where}: observed {observed}, exact {exact}")
    r.measure(name + "_remainder", exact - observed, where)


def check_cet(r, prefix, entry, p0, mint_cents, total_sats, p1):
    """CET relations shared by redeem and roll entries."""
    step = entry["cet_step"]
    cet_price = entry["cet_price_cents"]
    r.check(prefix + "_cet_step_in_range",
            isinstance(step, int) and 0 <= step < SPEC_CET_STEPS,
            f"step={step}")
    grid_price = Fraction(p0 * (5_000 + 50 * step), 10_000)
    r.check(prefix + "_cet_price_on_grid",
            abs(cet_price - grid_price) <= Fraction(1, 2),
            f"cet_price={cet_price} grid={grid_price}")
    r.check(prefix + "_cet_price_in_range",
            Fraction(p0, 2) - 1 <= cet_price <= 2 * p0,
            f"cet_price={cet_price} p0={p0}")
    half_spacing = Fraction(p0, 400)
    r.check(prefix + "_cet_nearest",
            abs(p1 - cet_price) <= half_spacing + 1,
            f"p1={p1} cet_price={cet_price}")
    r.measure_max(prefix + "_cet_nearest_ratio",
                  Fraction(abs(p1 - cet_price), 1) / half_spacing,
                  f"p0={p0} p1={p1}")
    r.check(prefix + "_cet_split_exhausts_total",
            entry["user_sats"] + entry["hp_sats"] == total_sats
            and 0 <= entry["user_sats"] <= total_sats
            and 0 <= entry["hp_sats"] <= total_sats,
            f"user={entry['user_sats']} hp={entry['hp_sats']} "
            f"total={total_sats}")
    exact_claim = Fraction(mint_cents * SPEC_SATS_PER_BTC, cet_price)
    clamped = entry["user_sats"] == total_sats \
        and exact_claim >= total_sats - Fraction(1, 2)
    r.check(prefix + "_cet_peg_within_half_sat",
            clamped
            or abs(entry["user_sats"] - exact_claim)
            <= Fraction(1, 2),
            f"user={entry['user_sats']} exact={exact_claim} "
            f"total={total_sats}")
    if not clamped:
        r.measure(prefix + "_cet_peg_error_sats",
                  entry["user_sats"] - exact_claim,
                  f"p0={p0} p1={p1} mint={mint_cents}")


def check_constants(r):
    r.check("constants",
            engine.ENGINE_CURRENCIES == SPEC_CURRENCIES
            and engine.ENGINE_VERSION == 1
            and engine.ENGINE_KIND == "sfd_engine"
            and engine.GENESIS_PREV_HASH == "0" * 64,
            f"{engine.ENGINE_CURRENCIES} {engine.ENGINE_VERSION}")
    eng = engine.Engine()
    r.check("constants_empty_engine",
            eng.journal == [] and eng.fees_sats == 0
            and eng.supply_cents("USD") == 0
            and eng.supply_cents("JPY") == 0
            and eng.vault("nope") is None
            and eng.vault(None) is None,
            "fresh engine not empty")


def check_open_matrix(r, reduced):
    # Valid opens in every currency; entry shape and chain head.
    for currency in sorted(SPEC_CURRENCIES):
        eng = opened(currency)
        entry = eng.journal[-1]
        r.check("open_entry_shape",
                entry["kind"] == "open" and entry["seq"] == 0
                and entry["prev_hash"] == engine.GENESIS_PREV_HASH
                and entry["currency"] == currency
                and entry["mint_cents"] == MINT
                and len(entry["entry_hash"]) == 64,
                f"{currency}: {entry}")
        r.check("open_state_unminted",
                eng.vault("vault-1")["status"] == "unminted"
                and eng.supply_cents(currency) == 0,
                currency)
        # Identical re-open is idempotent: same entry, no growth.
        before = eng.to_dict()
        again = eng.open_vault(
            "vault-1", currency=currency, mint_cents=MINT,
            user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
            oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)
        r.check("open_idempotent_reopen",
                again == entry and eng.to_dict() == before,
                currency)
    # Refusal matrix: every malformed term refuses atomically.
    eng = opened()
    bad_currencies = ["JPY", "usd", "", None, 1, True, b"USD"]
    bad_mints = [0, -1, True, 1.5, "100", None, -10_000]
    bad_keys = [(USER_KEY, USER_KEY), (b"\x02" + b"\x00" * 32, HP_KEY),
                (USER_KEY[:32], HP_KEY), (None, HP_KEY),
                (USER_KEY, "02" + "00" * 32),
                (b"\x04" + USER_KEY[1:], HP_KEY)]
    combos = [(c, MINT, USER_KEY, HP_KEY) for c in bad_currencies]
    combos += [("USD", m, USER_KEY, HP_KEY) for m in bad_mints]
    combos += [("USD", MINT, u, h) for u, h in bad_keys]
    if not reduced:
        combos += [(c, m, USER_KEY, HP_KEY)
                   for c in bad_currencies for m in bad_mints]
    for i, (currency, mint_cents, user, hp) in enumerate(combos):
        expect_raise(
            r, "open_malformed_terms",
            lambda c=currency, m=mint_cents, u=user, h=hp, i=i:
            eng.open_vault(f"bad-{i}", currency=c, mint_cents=m,
                           user_pubkey=u, hp_pubkey=h,
                           oracle_set_id=ORACLE_SET_ID,
                           tier_pubkeys=TIER_PUBKEYS),
            eng=eng, full=True)
    # Malformed oracle pin terms refuse through EngineError.
    for kind, kwargs in (
            ("open_bad_oracle_set_id",
             dict(oracle_set_id="xyz", tier_pubkeys=TIER_PUBKEYS)),
            ("open_bad_oracle_set_id",
             dict(oracle_set_id="AB" * 32, tier_pubkeys=TIER_PUBKEYS)),
            ("open_bad_tier_pubkeys",
             dict(oracle_set_id=ORACLE_SET_ID,
                  tier_pubkeys={"normal": TIER_PUBKEYS["normal"]})),
            ("open_bad_tier_pubkeys",
             dict(oracle_set_id=ORACLE_SET_ID,
                  tier_pubkeys={"normal": TIER_PUBKEYS["normal"],
                                "stress": TIER_PUBKEYS["normal"]})),
            ("open_bad_vault_id",
             dict(oracle_set_id=ORACLE_SET_ID,
                  tier_pubkeys=TIER_PUBKEYS))):
        vault_id = "" if kind == "open_bad_vault_id" else "bad-pin"
        expect_raise(
            r, kind,
            lambda v=vault_id, k=kwargs: eng.open_vault(
                v, currency="USD", mint_cents=MINT,
                user_pubkey=USER_KEY, hp_pubkey=HP_KEY, **k),
            eng=eng, full=True)
    # Different terms under a live vault refuse, field by field;
    # different oracle terms under identical vault terms refuse
    # as EngineError (regression: BookingError leaked here).
    for kind, kwargs in (
            ("open_reopen_different_terms", dict(currency="EUR")),
            ("open_reopen_different_terms", dict(mint_cents=MINT + 1)),
            ("open_reopen_different_terms",
             dict(user_pubkey=GEN_KEY)),
            ("open_reopen_different_terms", dict(hp_pubkey=GEN_KEY)),
            ("open_reopen_different_oracle",
             dict(oracle_set_id="cd" * 32)),
            ("open_reopen_different_oracle",
             dict(tier_pubkeys={"normal": TIER_PUBKEYS["stress"],
                                "stress": TIER_PUBKEYS["normal"]}))):
        call = dict(currency="USD", mint_cents=MINT,
                    user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
                    oracle_set_id=ORACLE_SET_ID,
                    tier_pubkeys=TIER_PUBKEYS)
        call.update(kwargs)
        expect_raise(r, kind,
                     lambda c=call: eng.open_vault("vault-1", **c),
                     eng=eng, full=True)


def check_mint_grid(r, reduced):
    prices = [100_000, 4_500_000, P0, P0 + 1, 18_000_000,
              100_000_000]
    mints = [1, 99, 100, MINT, 1_000_000, 100_000_000]
    if reduced:
        prices = [4_500_000, P0, 18_000_000]
        mints = [1, MINT, 1_000_000]
    coll_by = {}
    for currency in ("USD", "EUR"):
        for cents in prices:
            rnd = calm(cents)
            p0 = rnd[PRICE_FIELD[currency]]
            for mint_cents in mints:
                if currency == "EUR" and mint_cents not in (1, MINT):
                    continue
                eng = opened(currency, mint_cents)
                result = eng.mint("vault-1", rnd, stress_fired=False,
                                  breaker_active=False, now=NOW)
                entry = result.entry
                where = f"{currency} p0={p0} mint={mint_cents}"
                r.check("mint_applies_and_prices_from_round",
                        result.applied and entry["p0_cents"] == p0
                        and entry["issued_cents"] == mint_cents,
                        where)
                coll = entry["collateral_sats_per_side"]
                coll_by[(currency, cents, mint_cents)] = coll
                floor_bounds(
                    r, "mint_collateral_is_spec_floor", coll,
                    Fraction(mint_cents * SPEC_SATS_PER_BTC, p0),
                    where)
                floor_bounds(r, "mint_fee_is_spec_floor",
                             entry["mint_fee_sats"],
                             Fraction(coll) * SPEC_FEE, where)
                r.check("mint_accounting",
                        entry["total_sats"] == 2 * coll
                        and eng.supply_cents(currency) == mint_cents
                        and eng.fees_sats == entry["mint_fee_sats"]
                        and entry["maturity"] - entry["created_at"]
                        == SPEC_MATURITY_SECONDS
                        and entry["created_at"] == NOW
                        and eng.vault("vault-1")["status"] == "open"
                        and eng.vault("vault-1")["total_sats"]
                        == 2 * coll,
                        where)
                # Collateral value at P0 never exceeds the peg
                # face it backs, per side.
                r.check("mint_collateral_value_within_peg",
                        Fraction(coll * p0, SPEC_SATS_PER_BTC)
                        <= mint_cents,
                        where)
    # Monotonicity between paired cases.
    for currency in ("USD",):
        for mint_cents in mints:
            seq = [coll_by[(currency, c, mint_cents)]
                   for c in prices]
            r.check("mint_collateral_antitone_in_price",
                    all(a >= b for a, b in zip(seq, seq[1:], strict=False)),
                    f"mint={mint_cents} seq={seq}")
        for cents in prices:
            seq = [coll_by[(currency, cents, m)] for m in mints]
            r.check("mint_collateral_monotone_in_mint_size",
                    all(a <= b for a, b in zip(seq, seq[1:], strict=False)),
                    f"price={cents} seq={seq}")
    # Zero-collateral boundary flips exactly: collateral is
    # 1 sat at price == mint * 1e8 and the mint refuses before
    # booking one cent above, round unburned.
    for mint_cents in (1, 100, MINT):
        boundary = mint_cents * SPEC_SATS_PER_BTC
        eng = opened("USD", mint_cents)
        result = eng.mint("vault-1", calm(boundary),
                          stress_fired=False, breaker_active=False,
                          now=NOW)
        r.check("mint_zero_collateral_boundary_applies",
                result.applied
                and result.entry["collateral_sats_per_side"] == 1,
                f"mint={mint_cents}")
        eng = opened("USD", mint_cents)
        expect_raise(
            r, "mint_zero_collateral_refused",
            lambda e=eng, b=boundary: e.mint(
                "vault-1", calm(b + 1), stress_fired=False,
                breaker_active=False, now=NOW),
            eng=eng, full=True)
        r.measure_max("measured_zero_collateral_mint_price_cents",
                      boundary + 1, f"mint={mint_cents}")
    # Dense pre-check grid: presented prices above the boundary
    # (mutated copies; the refusal is pre-booking, so no
    # signature is judged and nothing is recorded) all refuse
    # atomically. The flip itself is pinned with signed rounds
    # above.
    eng = opened("USD", 1)
    snap = snapshot(eng)
    step = 49_973 if reduced else 6_997
    price = SPEC_SATS_PER_BTC + 1
    while price <= 2 * SPEC_SATS_PER_BTC:
        mutated = dict(BASE_ROUND, btc_usd_twap_cents=price)
        expect_raise_dense(
            r, "mint_zero_collateral_dense",
            lambda m=mutated: eng.mint(
                "vault-1", m, stress_fired=False,
                breaker_active=False, now=NOW),
            eng)
        price += step
    r.check("mint_zero_collateral_dense_state_intact",
            snapshot(eng) == snap, "")


def redeem_case(r, p1, mint_cents=MINT, p0=P0, currency="USD"):
    eng = minted(currency, mint_cents,
                 rnd=calm(p0) if p0 != P0 else MINT_ROUND)
    state = eng.vault("vault-1")
    fees_before = eng.fees_sats
    rnd = calm(p1, offset=60)
    result = eng.redeem("vault-1", rnd, stress_fired=False,
                        breaker_active=False, now=NOW)
    entry = result.entry
    where = f"{currency} p0={state['p0_cents']} p1={p1} " \
            f"mint={mint_cents}"
    r.check("redeem_applies_and_prices_from_round",
            result.applied
            and entry["p1_cents"] == rnd[PRICE_FIELD[currency]],
            where)
    check_cet(r, "redeem", entry, state["p0_cents"], mint_cents,
              state["total_sats"], entry["p1_cents"])
    floor_bounds(r, "redeem_fee_is_spec_floor",
                 entry["redeem_fee_sats"],
                 Fraction(entry["user_sats"]) * SPEC_FEE, where)
    r.check("redeem_accounting",
            entry["user_net_sats"]
            == entry["user_sats"] - entry["redeem_fee_sats"]
            and entry["burned_cents"] == mint_cents
            and eng.supply_cents(currency) == 0
            and eng.fees_sats - fees_before
            == entry["redeem_fee_sats"]
            and eng.vault("vault-1")["status"] == "settled"
            and eng.vault("vault-1")["user_sats"]
            == entry["user_net_sats"]
            and eng.vault("vault-1")["hp_sats"] == entry["hp_sats"],
            where)
    return entry


def tail_redeem_case(r, p1, cap_entry, p0=P0, mint_cents=MINT,
                     round_trip=False):
    """A redeem strictly above the cap settles tail 302.

    The split is pinned two independent ways, neither of them
    a re-run of a lifecycle formula: sat for sat against the
    OBSERVED at-cap redeem of the same vault terms
    (cap_entry, step 300), and as the round-half-up interval
    of the exact peg claim at the cap price 2*P0 -- the cap,
    never the attested price, so a price-scaled or refund
    split above the cap fails here. Signed round, fresh
    engine: a mutated round cannot settle (the booking
    judge would refuse its signature), so the dense
    above-cap grid pays full signed cycles."""
    eng = minted(mint_cents=mint_cents,
                 rnd=calm(p0) if p0 != P0 else MINT_ROUND)
    state = eng.vault("vault-1")
    fees_before = eng.fees_sats
    result = eng.redeem("vault-1", calm(p1, offset=60),
                        stress_fired=False, breaker_active=False,
                        now=NOW)
    entry = result.entry
    where = f"p0={p0} p1={p1} mint={mint_cents}"
    if not r.check("redeem_above_cap_settles_tail_302",
                   result.applied and entry is not None
                   and entry["cet_step"] == SPEC_TAIL_ABOVE_CAP
                   and entry["p1_cents"] == p1
                   and p1 > 2 * p0
                   and entry["cet_price_cents"] == 2 * p0,
                   f"{where}: applied={result.applied} "
                   f"failures={result.failures} entry={entry}"):
        return eng, entry
    r.check("redeem_tail_302_cap_split_exact",
            cap_entry["cet_step"] == SPEC_CET_STEPS - 1
            and entry["user_sats"] == cap_entry["user_sats"]
            and entry["hp_sats"] == cap_entry["hp_sats"]
            and entry["redeem_fee_sats"]
            == cap_entry["redeem_fee_sats"]
            and entry["user_net_sats"]
            == cap_entry["user_net_sats"]
            and entry["cet_price_cents"]
            == cap_entry["cet_price_cents"],
            f"{where}: tail={entry} cap={cap_entry}")
    r.check("redeem_tail_302_conservation",
            entry["user_sats"] + entry["hp_sats"]
            == state["total_sats"]
            and 0 < entry["user_sats"] < state["total_sats"]
            and 0 < entry["hp_sats"] < state["total_sats"],
            where)
    exact_at_cap = Fraction(mint_cents * SPEC_SATS_PER_BTC,
                            2 * p0)
    r.check("redeem_tail_302_claim_at_cap_round_half_up",
            entry["user_sats"] - Fraction(1, 2) <= exact_at_cap
            < entry["user_sats"] + Fraction(1, 2),
            f"{where}: user={entry['user_sats']} "
            f"exact_at_cap={exact_at_cap}")
    floor_bounds(r, "redeem_tail_302_fee_is_spec_floor",
                 entry["redeem_fee_sats"],
                 Fraction(entry["user_sats"]) * SPEC_FEE, where)
    r.check("redeem_tail_302_accounting",
            entry["user_net_sats"]
            == entry["user_sats"] - entry["redeem_fee_sats"]
            and entry["burned_cents"] == mint_cents
            and eng.supply_cents("USD") == 0
            and eng.fees_sats - fees_before
            == entry["redeem_fee_sats"]
            and eng.vault("vault-1")["status"] == "settled"
            and eng.vault("vault-1")["user_sats"]
            == entry["user_net_sats"]
            and eng.vault("vault-1")["hp_sats"]
            == entry["hp_sats"],
            where)
    if round_trip:
        # Replay must recompute step 302, not just carry it.
        loaded = engine.Engine.from_dict(
            copy.deepcopy(eng.to_dict()))
        r.check("redeem_tail_302_journal_round_trip",
                loaded.to_dict() == eng.to_dict(), where)
    return eng, entry

def check_redeem_sweep(r, reduced):
    step_bps = 500 if reduced else 125
    entries = []
    for bps in range(5_000, 20_001, step_bps):
        p1 = P0 * bps // 10_000
        entries.append((p1, redeem_case(r, p1)))
    steps = [e["cet_step"] for _, e in entries]
    users = [e["user_sats"] for _, e in entries]
    hps = [e["hp_sats"] for _, e in entries]
    fees = [e["redeem_fee_sats"] for _, e in entries]
    r.check("redeem_sweep_step_monotone",
            all(a <= b for a, b in zip(steps, steps[1:], strict=False)),
            f"steps={steps[:5]}...{steps[-5:]}")
    r.check("redeem_sweep_user_antitone",
            all(a >= b for a, b in zip(users, users[1:], strict=False)), "")
    r.check("redeem_sweep_hp_monotone",
            all(a <= b for a, b in zip(hps, hps[1:], strict=False)), "")
    r.check("redeem_sweep_fee_antitone",
            all(a >= b for a, b in zip(fees, fees[1:], strict=False)), "")
    r.check("redeem_sweep_endpoints",
            steps[0] == 0 and steps[-1] == SPEC_CET_STEPS - 1,
            f"first={steps[0]} last={steps[-1]}")
    # A second mint size and the EUR leg, coarser.
    for bps in range(5_000, 20_001, 1_000 if reduced else 500):
        redeem_case(r, P0 * bps // 10_000, mint_cents=1_000_000)
        redeem_case(r, P0 * bps // 10_000, currency="EUR")
    # Exact boundary flips at the floor and cap, even and odd
    # P0. Below the floor: one cent outside raises before
    # booking (round and settlement single-use unburned,
    # proved by the gap settlement -- tail 301 -- on the same
    # engine). On the boundary: steps 0 and 300. Above the
    # cap there is no refusal any more: cap+1 cent settles
    # tail 302 at exactly the cap split and consumes the
    # vault, so the old "above cap refused, single-use intact"
    # property is replaced by its tail opposite, not dropped.
    cap_entry_p0 = None
    for p0 in (P0, P0 + 1, 1_000_003):
        floor = -(-p0 // 2)  # ceil(p0/2): first grid cent
        cap = 2 * p0
        eng = minted(rnd=calm(p0))
        total_sats = eng.vault("vault-1")["total_sats"]
        expect_raise(
            r, "redeem_below_floor_refused",
            lambda e=eng, f=floor: e.redeem(
                "vault-1", calm(f - 1, offset=60),
                stress_fired=False, breaker_active=False, now=NOW),
            eng=eng, full=True)
        # The same below-floor round gap-settles: not burned,
        # and the split is tail 301's -- the whole vault, HP 0,
        # no redeem fee line -- even where the rounded step-0
        # row would leave the HP a few sats (odd P0).
        gap = eng.gap_settle("vault-1", calm(floor - 1, offset=60),
                             stress_fired=False,
                             breaker_active=False, now=NOW)
        r.check("redeem_below_floor_round_not_burned",
                gap.applied and gap.entry["p1_cents"] == floor - 1,
                f"p0={p0}")
        r.check("gap_split_is_tail_301",
                gap.entry["user_sats"] == total_sats
                and gap.entry["hp_sats"] == 0
                and "redeem_fee_sats" not in gap.entry,
                f"p0={p0} entry={gap.entry}")
        entry = redeem_case(r, floor, p0=p0)
        r.check("redeem_at_floor_step_zero",
                entry["cet_step"] == 0, f"p0={p0} entry={entry}")
        cap_entry = redeem_case(r, cap, p0=p0)
        r.check("redeem_at_cap_last_step",
                cap_entry["cet_step"] == SPEC_CET_STEPS - 1,
                f"p0={p0}")
        if p0 == P0:
            cap_entry_p0 = cap_entry
        eng, _tail = tail_redeem_case(r, cap + 1, cap_entry,
                                      p0=p0, round_trip=True)
        # 302 closed the vault: no second settlement, in range
        # or in the tail, and the refusal books nothing.
        for price in (p0, cap + 1):
            expect_raise(
                r, "redeem_after_tail_302_refused",
                lambda e=eng, x=price: e.redeem(
                    "vault-1", calm(x, offset=120),
                    stress_fired=False, breaker_active=False,
                    now=NOW),
                eng=eng, full=True)
    # Dense below-floor pre-check grid (mutated copies, refused
    # before booking; the flip is pinned signed above). There
    # is no matching mutated grid above the cap: those prices
    # are settleable, so a mutated round would reach the
    # booking judge and fail its signature, proving nothing
    # about the tail.
    eng = minted()
    snap = snapshot(eng)
    step = 6_973 if reduced else 997
    for price in range(1, P0 // 2, step):
        mutated = dict(BASE_ROUND, btc_usd_twap_cents=price)
        expect_raise_dense(
            r, "redeem_below_floor_dense",
            lambda m=mutated: eng.redeem(
                "vault-1", m, stress_fired=False,
                breaker_active=False, now=NOW),
            eng)
    r.check("redeem_below_floor_dense_state_intact",
            snapshot(eng) == snap, "")
    # Dense above-cap grid, signed, a fresh engine per price
    # (see tail_redeem_case): the boundary cents, an arithmetic
    # sweep to 10x P0, and 100x P0. Every price must settle
    # 302 with the IDENTICAL cap split -- the tail is one
    # presigned outcome, so any price dependence above the cap
    # (a scaled claim, a refund at some threshold) fails.
    dense_step = 3_600_000 if reduced else 600_000
    tail_prices = [2 * P0 + 2, 2 * P0 + 3, 2 * P0 + 100] \
        + list(range(2 * P0 + dense_step, 10 * P0 + 1,
                     dense_step)) \
        + [100 * P0]
    splits = set()
    for price in tail_prices:
        _eng, entry = tail_redeem_case(r, price, cap_entry_p0)
        if entry is not None:
            splits.add((entry["cet_step"], entry["user_sats"],
                        entry["hp_sats"],
                        entry["redeem_fee_sats"],
                        entry["cet_price_cents"]))
    r.check("redeem_tail_302_dense_one_split",
            splits == {(SPEC_TAIL_ABOVE_CAP,
                        cap_entry_p0["user_sats"],
                        cap_entry_p0["hp_sats"],
                        cap_entry_p0["redeem_fee_sats"],
                        2 * P0)},
            f"{len(tail_prices)} prices, splits={splits}")
    r.measure_max("measured_tail_302_dense_prices",
                  len(tail_prices),
                  "signed above-cap redeems, cap+2 to 100x P0")

def check_gap_sweep(r, reduced):
    ratios = [Fraction(1, 100), Fraction(1, 10), Fraction(1, 4),
              Fraction(2, 5), Fraction(49, 100)]
    recoveries = []
    for ratio in ratios:
        p1 = int(P0 * ratio)
        for mint_cents in ((MINT,) if reduced
                           else (MINT, 1_000_000)):
            eng = minted(mint_cents=mint_cents)
            state = eng.vault("vault-1")
            fees_before = eng.fees_sats
            result = eng.gap_settle(
                "vault-1", calm(p1, offset=60), stress_fired=False,
                breaker_active=False, now=NOW)
            entry = result.entry
            where = f"p1={p1} mint={mint_cents}"
            r.check("gap_applies_below_floor",
                    result.applied and 2 * entry["p1_cents"] < P0
                    and entry["p0_cents"] == P0, where)
            r.check("gap_whole_collateral_to_user",
                    entry["user_sats"] == state["total_sats"]
                    and entry["total_sats"] == state["total_sats"]
                    and entry["hp_sats"] == 0
                    and "redeem_fee_sats" not in entry
                    and eng.fees_sats == fees_before, where)
            r.check("gap_accounting",
                    entry["burned_cents"] == mint_cents
                    and eng.supply_cents("USD") == 0
                    and eng.vault("vault-1")["status"]
                    == "gap_settled"
                    and eng.vault("vault-1")["user_sats"]
                    == state["total_sats"]
                    and eng.vault("vault-1")["hp_sats"] == 0,
                    where)
            # Recovery value at the attested price is always
            # strictly below the peg face (DECISIONS.md s.19
            # shortfall is real, never negative).
            recovery = Fraction(entry["user_sats"] * p1,
                                SPEC_SATS_PER_BTC)
            r.check("gap_recovery_below_peg_face",
                    recovery < mint_cents, where)
            recoveries.append((p1, recovery / mint_cents))
            r.measure_min("measured_gap_recovery_ratio",
                          recovery / mint_cents, where)
            r.measure_max("measured_gap_recovery_ratio_max",
                          recovery / mint_cents, where)
    seq = [v for _, v in sorted(recoveries)]
    r.check("gap_recovery_monotone_in_price",
            all(a <= b for a, b in zip(seq, seq[1:], strict=False)), "")
    # Flip exactly at the floor: at/above raises before
    # booking and the same round redeems; one cent below
    # gap-settles (odd P0 included -- no overlap, no hole).
    for p0 in (P0, P0 + 1):
        floor = -(-p0 // 2)
        eng = minted(rnd=calm(p0))
        expect_raise(
            r, "gap_at_floor_refused",
            lambda e=eng, f=floor: e.gap_settle(
                "vault-1", calm(f, offset=60), stress_fired=False,
                breaker_active=False, now=NOW),
            eng=eng, full=True)
        follow = eng.redeem("vault-1", calm(floor, offset=60),
                             stress_fired=False,
                             breaker_active=False, now=NOW)
        r.check("gap_at_floor_round_not_burned", follow.applied,
                f"p0={p0}")
        eng = minted(rnd=calm(p0))
        gap = eng.gap_settle("vault-1", calm(floor - 1, offset=60),
                             stress_fired=False,
                             breaker_active=False, now=NOW)
        r.check("gap_one_cent_below_floor_applies", gap.applied,
                f"p0={p0}")
        recovery = Fraction(gap.entry["user_sats"] * (floor - 1),
                            SPEC_SATS_PER_BTC)
        r.measure_max("measured_gap_recovery_just_below_floor",
                      recovery / MINT, f"p0={p0}")
    # Dense pre-check grid at/above the floor.
    eng = minted()
    snap = snapshot(eng)
    step = 6_973 if reduced else 997
    for price in range(P0 // 2, 2 * P0 + 1, step):
        mutated = dict(BASE_ROUND, btc_usd_twap_cents=price)
        expect_raise_dense(
            r, "gap_at_or_above_floor_dense",
            lambda m=mutated: eng.gap_settle(
                "vault-1", m, stress_fired=False,
                breaker_active=False, now=NOW),
            eng)
    r.check("gap_dense_state_intact", snapshot(eng) == snap, "")


def spec_roll_due(p0, price, signed_at, maturity):
    """The specification thresholds only (whitepaper sections
    3.2/9): at/above +30%, at/below -30%, or attested at/after
    the 7-day maturity."""
    return (Fraction(price) >= Fraction(13, 10) * p0
            or Fraction(price) <= Fraction(7, 10) * p0
            or signed_at >= maturity)


def check_roll_check(r, reduced):
    eng = minted()
    maturity = eng.vault("vault-1")["maturity"]
    bps_grid = range(5_000, 20_001, 500 if reduced else 250)
    offset = 0
    due_flags = []
    for bps in bps_grid:
        price = P0 * bps // 10_000
        offset += 1
        snap = snapshot(eng)
        result = eng.roll_check(
            "vault-1", calm(price, offset=offset),
            stress_fired=False, breaker_active=False, now=NOW)
        entry = result.entry
        r.check("roll_check_records_price_and_due",
                result.applied and entry["price_cents"] == price
                and entry["roll_due"]
                == spec_roll_due(P0, price, NOW, maturity),
                f"price={price}")
        after = snapshot(eng)
        r.check("roll_check_moves_nothing",
                after[2:] == snap[2:]
                and after[0] == snap[0] + 1
                and eng.vault("vault-1")["status"] == "open",
                f"price={price}")
        due_flags.append(entry["roll_due"])
    # The not-due prices form one contiguous interval: due
    # flags flip at most twice across the sweep (due, not
    # due, due).
    flips = sum(1 for a, b in zip(due_flags, due_flags[1:], strict=False)
                if a != b)
    r.check("roll_check_not_due_interval_contiguous",
            flips <= 2 and not all(due_flags)
            and due_flags[0] and due_flags[-1],
            f"flips={flips}")
    # Exact one-cent flips at both triggers, even and odd P0.
    for p0 in (P0, P0 + 1, 1_000_003):
        eng = minted(rnd=calm(p0))
        maturity = eng.vault("vault-1")["maturity"]
        low = int(Fraction(7, 10) * p0)      # last due cent below
        high = -(-int(Fraction(13, 10) * p0 * 10) // 10)
        high = (13 * p0 + 9) // 10           # first due cent above
        cases = [(low, True), (low + 1, False),
                 (high - 1, False), (high, True), (p0, False)]
        for i, (price, want) in enumerate(cases):
            result = eng.roll_check(
                "vault-1", calm(price, offset=10 + i),
                stress_fired=False, breaker_active=False, now=NOW)
            r.check("roll_check_trigger_flip",
                    result.applied
                    and result.entry["roll_due"] is want
                    and want == spec_roll_due(p0, price, NOW,
                                              maturity),
                    f"p0={p0} price={price} want={want}")
    # Maturity flip is judged on the round's signed_at: one
    # second before maturity not due even when presented at
    # maturity; at maturity due at an unchanged price.
    eng = minted()
    maturity = eng.vault("vault-1")["maturity"]
    before = eng.roll_check(
        "vault-1",
        calm(P0, offset=1, now=maturity - 1,
             ecb_date="2026-12-17"),
        stress_fired=False, breaker_active=False, now=maturity)
    r.check("roll_check_maturity_judged_on_signed_at",
            before.applied and before.entry["roll_due"] is False,
            f"maturity={maturity}")
    r.measure_max("measured_roll_check_signed_at_lag_seconds",
                  1, "presented at maturity, signed 1s before")
    maturity_round = calm(P0, offset=0, now=maturity,
                          ecb_date="2026-12-17")
    at = eng.roll_check(
        "vault-1", maturity_round,
        stress_fired=False, breaker_active=False, now=maturity)
    r.check("roll_check_maturity_flip",
            at.applied and at.entry["roll_due"] is True,
            f"maturity={maturity}")
    # Replay of a booked roll-check round is a recorded
    # refusal and moves nothing; a fresh round still books.
    snap = snapshot(eng)
    booking_len = len(eng.booking_ledger)
    replay = eng.roll_check(
        "vault-1", maturity_round,
        stress_fired=False, breaker_active=False, now=maturity)
    expect_refused(r, "roll_check_replay", replay, eng, snap=snap,
                   booking_len=booking_len)
    r.check("roll_check_replay_failure_named",
            any("already booked" in f for f in replay.failures),
            f"{replay.failures}")


def roll_case(r, p1, mint_cents=MINT, now=NOW, offset=60,
              ecb_date="2026-12-10"):
    eng = minted(mint_cents=mint_cents)
    state = eng.vault("vault-1")
    fees_before = eng.fees_sats
    result = eng.roll("vault-1", "vault-2",
                      calm(p1, offset=offset, now=now,
                           ecb_date=ecb_date),
                      stress_fired=False, breaker_active=False,
                      now=now)
    entry = result.entry
    where = f"p1={p1} mint={mint_cents}"
    r.check("roll_applies_and_prices_from_round",
            result.applied and entry["p1_cents"] == p1, where)
    check_cet(r, "roll", entry, P0, mint_cents,
              state["total_sats"], p1)
    new_coll = entry["new_collateral_sats_per_side"]
    floor_bounds(r, "roll_new_collateral_is_spec_floor", new_coll,
                 Fraction(mint_cents * SPEC_SATS_PER_BTC, p1),
                 where)
    r.check("roll_conservation",
            state["total_sats"] + entry["user_top_up_sats"]
            + entry["hp_top_up_sats"]
            == entry["new_total_sats"] + entry["user_excess_sats"]
            + entry["hp_excess_sats"]
            and entry["new_total_sats"] == 2 * new_coll,
            where)
    for side in ("user", "hp"):
        r.check("roll_side_top_up_excess_identity",
                entry[f"{side}_top_up_sats"]
                - entry[f"{side}_excess_sats"]
                == new_coll - entry[f"{side}_sats"]
                and entry[f"{side}_top_up_sats"]
                * entry[f"{side}_excess_sats"] == 0
                and entry[f"{side}_top_up_sats"] >= 0
                and entry[f"{side}_excess_sats"] >= 0,
                f"{where} side={side}")
    floor_bounds(r, "roll_would_be_redeem_fee_is_spec_floor",
                 entry["would_be_redeem_fee_sats"],
                 Fraction(entry["user_sats"]) * SPEC_FEE, where)
    floor_bounds(r, "roll_would_be_mint_fee_is_spec_floor",
                 entry["would_be_mint_fee_sats"],
                 Fraction(new_coll) * SPEC_FEE, where)
    # DECISIONS.md section 5: the would-be redeem+mint legs
    # are recorded, neither charged; the 1 bp protocol fee is
    # the insurance keeper's charge, not this engine's.
    r.check("roll_fees_recorded_not_charged",
            eng.fees_sats == fees_before
            and entry["would_be_redeem_fee_sats"] >= 0
            and entry["would_be_mint_fee_sats"] >= 0,
            where)
    if entry["new_total_sats"]:
        r.measure_max(
            "measured_roll_would_be_fees_over_1bp",
            Fraction(entry["would_be_redeem_fee_sats"]
                     + entry["would_be_mint_fee_sats"])
            / (Fraction(entry["new_total_sats"]) * SPEC_ROLL_FEE),
            where)
        r.measure_max(
            "measured_roll_top_up_share_of_new_total",
            Fraction(entry["user_top_up_sats"]
                     + entry["hp_top_up_sats"],
                     entry["new_total_sats"]),
            where)
    successor = eng.vault("vault-2")
    old = eng.vault("vault-1")
    r.check("roll_successor_inherits_terms",
            successor["status"] == "open"
            and successor["currency"] == state["currency"]
            and successor["mint_cents"] == mint_cents
            and successor["user_pubkey"] == state["user_pubkey"]
            and successor["hp_pubkey"] == state["hp_pubkey"]
            and successor["p0_cents"] == p1
            and successor["total_sats"] == entry["new_total_sats"]
            and successor["maturity"] - successor["created_at"]
            == SPEC_MATURITY_SECONDS
            and successor["rolled_from"] == "vault-1",
            where)
    r.check("roll_accounting",
            eng.supply_cents("USD") == mint_cents
            and old["status"] == "rolled"
            and old["rolled_into"] == "vault-2"
            and old["user_sats"] == entry["user_excess_sats"]
            and old["hp_sats"] == entry["hp_excess_sats"],
            where)
    return eng, entry


def check_roll(r, reduced):
    due_prices = [P0 // 2, 3 * P0 // 5, 7 * P0 // 10,
                  13 * P0 // 10, 3 * P0 // 2, 2 * P0]
    for p1 in due_prices:
        roll_case(r, p1)
        if not reduced:
            roll_case(r, p1, mint_cents=1_000_000)
    # Maturity roll at an unchanged price; successor redeems;
    # chained rolls keep supply constant.
    later = NOW + SPEC_MATURITY_SECONDS
    eng, _ = roll_case(r, P0, now=later, offset=0,
                       ecb_date="2026-12-17")
    redeem = eng.redeem(
        "vault-2",
        calm(P0, offset=60, now=later, ecb_date="2026-12-17"),
        stress_fired=False, breaker_active=False, now=later)
    r.check("roll_successor_redeemable",
            redeem.applied and eng.supply_cents("USD") == 0, "")
    eng = minted()
    for i, (old_id, new_id, when, ecb) in enumerate((
            ("vault-1", "vault-2", later, "2026-12-17"),
            ("vault-2", "vault-3", later + SPEC_MATURITY_SECONDS,
             "2026-12-24"))):
        result = eng.roll(
            old_id, new_id,
            calm(P0, offset=0, now=when, ecb_date=ecb),
            stress_fired=False, breaker_active=False, now=when)
        r.check("roll_chained_supply_constant",
                result.applied
                and eng.supply_cents("USD") == MINT
                and eng.vault(new_id)["status"] == "open",
                f"hop={i}")
    # Successor double-mint regression: the successor is open
    # by continuation and minting it raises before booking.
    expect_raise(
        r, "roll_successor_double_mint_refused",
        lambda: eng.mint(
            "vault-3",
            calm(P0, offset=60,
                 now=later + SPEC_MATURITY_SECONDS,
                 ecb_date="2026-12-24"),
            stress_fired=False, breaker_active=False,
            now=later + SPEC_MATURITY_SECONDS),
        eng=eng, vault_ids=("vault-1", "vault-2", "vault-3"),
        full=True)
    r.check("roll_successor_double_mint_supply_intact",
            eng.supply_cents("USD") == MINT, "")
    # Not-due roll raises before booking; redeem stays live.
    eng = minted()
    expect_raise(
        r, "roll_not_due_refused",
        lambda: eng.roll("vault-1", "vault-2", BASE_ROUND,
                         stress_fired=False, breaker_active=False,
                         now=NOW),
        eng=eng, vault_ids=("vault-1", "vault-2"), full=True)
    follow = eng.redeem("vault-1", calm(P0, offset=120),
                         stress_fired=False, breaker_active=False,
                         now=NOW)
    r.check("roll_not_due_single_use_intact", follow.applied, "")
    # Dense not-due pre-check grid inside (-30%, +30%).
    eng = minted()
    snap = snapshot(eng, ("vault-1", "vault-2"))
    step = 6_973 if reduced else 997
    for price in range(7 * P0 // 10 + 1, 13 * P0 // 10, step):
        mutated = dict(BASE_ROUND, btc_usd_twap_cents=price)
        expect_raise_dense(
            r, "roll_not_due_dense",
            lambda m=mutated: eng.roll(
                "vault-1", "vault-2", m, stress_fired=False,
                breaker_active=False, now=NOW),
            eng)
    r.check("roll_not_due_dense_state_intact",
            snapshot(eng, ("vault-1", "vault-2")) == snap, "")
    # Successor id matrix and out-of-grid roll refuse before
    # booking, creating no successor and no pin: both prices
    # below are settleable tails (301/302), and a roll from a
    # tail is refused all the same -- no real reopening price.
    eng = minted()
    opened(eng=eng, vault_id="vault-9")
    for successor in ("vault-1", "vault-9", "", None, 7, True):
        expect_raise(
            r, "roll_bad_successor_id",
            lambda s=successor: eng.roll(
                "vault-1", s, calm(2 * P0, offset=60),
                stress_fired=False, breaker_active=False, now=NOW),
            eng=eng, vault_ids=("vault-1", "vault-9"), full=True)
    for price in (P0 // 2 - 1, 2 * P0 + 1):
        expect_raise(
            r, "roll_out_of_range_refused",
            lambda p=price: eng.roll(
                "vault-1", "vault-2", calm(p, offset=60),
                stress_fired=False, breaker_active=False, now=NOW),
            eng=eng, vault_ids=("vault-1", "vault-2"), full=True)


def check_status_matrix(r, reduced):
    # Every action against every vault status. Applied cells
    # get a fresh engine; refused cells must raise before
    # booking (state, not single-use, is the guard).
    def in_status(status):
        if status == "unminted":
            return opened()
        eng = minted()
        if status == "open":
            return eng
        if status == "settled":
            eng.redeem("vault-1", BASE_ROUND, stress_fired=False,
                       breaker_active=False, now=NOW)
        elif status == "gap_settled":
            eng.gap_settle("vault-1", calm(P0 // 4, offset=60),
                           stress_fired=False,
                           breaker_active=False, now=NOW)
        elif status == "rolled":
            later = NOW + SPEC_MATURITY_SECONDS
            eng.roll("vault-1", "vault-2",
                     calm(P0, offset=0, now=later,
                          ecb_date="2026-12-17"),
                     stress_fired=False, breaker_active=False,
                     now=later)
        return eng

    actions = {
        "mint": lambda e: e.mint(
            "vault-1", calm(P0, offset=180), stress_fired=False,
            breaker_active=False, now=NOW),
        "redeem": lambda e: e.redeem(
            "vault-1", calm(P0, offset=180), stress_fired=False,
            breaker_active=False, now=NOW),
        "gap_settle": lambda e: e.gap_settle(
            "vault-1", calm(P0 // 4, offset=180),
            stress_fired=False, breaker_active=False, now=NOW),
        "roll_check": lambda e: e.roll_check(
            "vault-1", calm(P0, offset=180), stress_fired=False,
            breaker_active=False, now=NOW),
        "roll": lambda e: e.roll(
            "vault-1", "vault-2", calm(2 * P0, offset=180),
            stress_fired=False, breaker_active=False, now=NOW),
    }
    applied_cells = {("unminted", "mint"), ("open", "redeem"),
                     ("open", "gap_settle"),
                     ("open", "roll_check"), ("open", "roll")}
    for status in ("unminted", "open", "settled", "gap_settled",
                   "rolled"):
        for action, fn in actions.items():
            eng = in_status(status)
            if (status, action) in applied_cells:
                result = fn(eng)
                r.check("status_matrix_applied_cell",
                        result.applied, f"{status}/{action}")
            else:
                expect_raise(
                    r, f"status_matrix_{action}_on_{status}",
                    lambda f=fn, e=eng: f(e), eng=eng,
                    vault_ids=("vault-1", "vault-2"), full=True)
    # Unknown vault ids refuse every action before booking.
    eng = minted()
    for vault_id in ("nope", None, 7, ""):
        for action in ("mint", "redeem", "gap_settle",
                       "roll_check"):
            expect_raise(
                r, "unknown_vault_refused",
                lambda a=action, v=vault_id: getattr(eng, a)(
                    v, BASE_ROUND, stress_fired=False,
                    breaker_active=False, now=NOW),
                eng=eng, full=True)
        expect_raise(
            r, "unknown_vault_refused",
            lambda v=vault_id: eng.roll(
                v, "vault-2", BASE_ROUND, stress_fired=False,
                breaker_active=False, now=NOW),
            eng=eng, vault_ids=("vault-1", "vault-2"), full=True)


def check_booking_gates(r, reduced):
    # Mint pause during a breaker at either tier (DECISIONS.md
    # section 10 / whitepaper section 5): recorded refusal,
    # nothing issued, same round books after the pause.
    for tier in ("normal", "stress"):
        eng = opened()
        rnd = signed(selection(breaker=True), tier=tier)
        snap, booking_len = snapshot(eng), len(eng.booking_ledger)
        result = eng.mint("vault-1", rnd, stress_fired=False,
                          breaker_active=True, now=NOW)
        expect_refused(r, "gate_mint_paused", result, eng,
                       snap=snap, booking_len=booking_len)
        r.check("gate_mint_paused_failure_named",
                any("paused" in f for f in result.failures),
                f"{tier}: {result.failures}")
        retry = eng.mint("vault-1", rnd, stress_fired=False,
                         breaker_active=False, now=NOW)
        r.check("gate_mint_pause_burns_no_round",
                retry.applied and eng.supply_cents("USD") == MINT,
                tier)
    # Settlement-family purposes during a breaker: normal tier
    # refused recorded, stress tier applies. Prices: stress
    # selection attests 46,462.50 (in CET range, roll-due);
    # gap uses a stress selection attesting 40,000 (below the
    # 45,000 floor).
    gap_sel = stress_twap.select_attested_price(
        P0, 50_000 * USD, 63_000 * USD, 40_000 * USD, P0)
    cases = (
        ("redeem", signed(selection(stress=True, breaker=True)),
         signed(selection(stress=True, breaker=True),
                tier="stress")),
        ("roll_check",
         signed(selection(stress=True, breaker=True),
                twap_end=NOW - 60),
         signed(selection(stress=True, breaker=True),
                tier="stress", twap_end=NOW - 60)),
        ("gap_settle", signed(gap_sel), signed(gap_sel,
                                               tier="stress")),
    )
    for action, normal_rnd, stress_rnd in cases:
        eng = minted()
        snap, booking_len = snapshot(eng), len(eng.booking_ledger)
        result = getattr(eng, action)(
            "vault-1", normal_rnd, stress_fired=True,
            breaker_active=True, now=NOW)
        expect_refused(r, f"gate_breaker_normal_{action}", result,
                       eng, snap=snap, booking_len=booking_len)
        r.check("gate_breaker_failure_named",
                any("6-of-7" in f for f in result.failures),
                f"{action}: {result.failures}")
        applied = getattr(eng, action)(
            "vault-1", stress_rnd, stress_fired=True,
            breaker_active=True, now=NOW)
        r.check(f"gate_breaker_stress_{action}_applies",
                applied.applied, action)
    # Roll during a breaker follows the settlement rule; the
    # mint pause is not applied to the reopening leg.
    eng = minted()
    snap, booking_len = snapshot(eng, ("vault-1", "vault-2")), \
        len(eng.booking_ledger)
    result = eng.roll(
        "vault-1", "vault-2",
        signed(selection(stress=True, breaker=True)),
        stress_fired=True, breaker_active=True, now=NOW)
    expect_refused(r, "gate_breaker_normal_roll", result, eng,
                   vault_ids=("vault-1", "vault-2"), snap=snap,
                   booking_len=booking_len)
    r.check("gate_breaker_roll_no_successor_no_pin",
            eng.vault("vault-2") is None
            and not [e for e in eng.booking_ledger.entries
                     if e["kind"] == "pin"
                     and e["vault_id"] == "vault-2"],
            "")
    applied = eng.roll(
        "vault-1", "vault-2",
        signed(selection(stress=True, breaker=True),
               tier="stress"),
        stress_fired=True, breaker_active=True, now=NOW)
    r.check("gate_breaker_stress_roll_applies_despite_mint_pause",
            applied.applied and eng.supply_cents("USD") == MINT
            and eng.vault("vault-2")["status"] == "open",
            "")
    # Replay: a booked round books nowhere else -- other
    # vault, other purpose -- and the refusal changes nothing.
    eng = minted()
    opened(eng=eng, vault_id="vault-2")
    snap = snapshot(eng, ("vault-1", "vault-2"))
    booking_len = len(eng.booking_ledger)
    result = eng.mint("vault-2", MINT_ROUND, stress_fired=False,
                      breaker_active=False, now=NOW)
    expect_refused(r, "gate_replay_other_vault", result, eng,
                   vault_ids=("vault-1", "vault-2"), snap=snap,
                   booking_len=booking_len)
    r.check("gate_replay_failure_named",
            any("already booked" in f for f in result.failures),
            f"{result.failures}")
    check_round = calm(P0, offset=60)
    eng.roll_check("vault-1", check_round, stress_fired=False,
                   breaker_active=False, now=NOW)
    snap, booking_len = snapshot(eng), len(eng.booking_ledger)
    result = eng.redeem("vault-1", check_round, stress_fired=False,
                        breaker_active=False, now=NOW)
    expect_refused(r, "gate_replay_other_purpose", result, eng,
                   snap=snap, booking_len=booking_len)
    follow = eng.redeem("vault-1", calm(P0, offset=120),
                         stress_fired=False, breaker_active=False,
                         now=NOW)
    r.check("gate_replay_single_use_intact", follow.applied, "")
    # Forged signature, wrong oracle set, stale round, wrong
    # window for the keeper's stress reading: recorded
    # refusals, balances untouched.
    forged = copy.deepcopy(BASE_ROUND)
    forged["signature"] = "00" * 64
    wrong_set = copy.deepcopy(BASE_ROUND)
    wrong_set["oracle_set_id"] = "cd" * 32
    for kind, rnd, kwargs in (
            ("gate_forged_signature", forged, {}),
            ("gate_wrong_oracle_set", wrong_set, {}),
            ("gate_stale_round", BASE_ROUND, {"now": NOW + 10_000}),
            ("gate_window_mismatch", BASE_ROUND,
             {"stress_fired": True})):
        eng = minted()
        snap, booking_len = snapshot(eng), len(eng.booking_ledger)
        call = dict(stress_fired=False, breaker_active=False,
                    now=NOW)
        call.update(kwargs)
        result = eng.redeem("vault-1", rnd, **call)
        expect_refused(r, kind, result, eng, snap=snap,
                       booking_len=booking_len)


def check_malformed_rounds(r, reduced):
    # Classification of malformed presented rounds: a readable
    # price the transition cannot pay refuses before booking
    # (raise, round unburned -- below the floor for redeem,
    # whose above-cap tail 302 does pay; either tail for a
    # roll); an unreadable price is left to the booking
    # judge (recorded refusal). Either way balances, supply
    # and journal never change. Measured asymmetry: a
    # negative/zero price raises pre-booking on redeem/roll
    # (below the CET floor; not a tail price) but is a
    # recorded refusal on
    # mint/gap_settle/roll_check.
    mutations = {
        "negative": lambda rnd: rnd.update(
            btc_usd_twap_cents=-5),
        "zero": lambda rnd: rnd.update(btc_usd_twap_cents=0),
        "missing": lambda rnd: rnd.pop("btc_usd_twap_cents"),
        "bool": lambda rnd: rnd.update(btc_usd_twap_cents=True),
        "string": lambda rnd: rnd.update(
            btc_usd_twap_cents="9000000"),
        "float": lambda rnd: rnd.update(
            btc_usd_twap_cents=9_000_000.0),
    }
    raises_pre_booking = {
        ("redeem", "negative"), ("redeem", "zero"),
        ("roll", "negative"), ("roll", "zero"),
    }
    for action in ("mint", "redeem", "gap_settle", "roll_check",
                   "roll"):
        for label, mutate in mutations.items():
            eng = opened() if action == "mint" else minted()
            rnd = copy.deepcopy(BASE_ROUND)
            mutate(rnd)
            snap = snapshot(eng, ("vault-1", "vault-2"))
            booking_len = len(eng.booking_ledger)

            def call(e=eng, a=action, m=rnd):
                if a == "roll":
                    return e.roll("vault-1", "vault-2", m,
                                  stress_fired=False,
                                  breaker_active=False, now=NOW)
                return getattr(e, a)("vault-1", m,
                                     stress_fired=False,
                                     breaker_active=False, now=NOW)
            if (action, label) in raises_pre_booking:
                expect_raise(r, f"malformed_{action}_{label}",
                             call, eng=eng,
                             vault_ids=("vault-1", "vault-2"),
                             full=True)
            else:
                result = call()
                expect_refused(r, f"malformed_{action}_{label}",
                               result, eng,
                               vault_ids=("vault-1", "vault-2"),
                               snap=snap, booking_len=booking_len)
    r.measure_max("measured_malformed_prebooking_raise_classes",
                  len(raises_pre_booking),
                  "redeem/roll x negative/zero price")
    # Non-dict rounds and malformed keeper readings raise
    # EngineError and record nothing.
    eng = minted()
    for bad_round in (None, 7, "round", [1, 2]):
        expect_raise(
            r, "malformed_round_not_object",
            lambda b=bad_round: eng.redeem(
                "vault-1", b, stress_fired=False,
                breaker_active=False, now=NOW),
            eng=eng, full=True)
    for kwargs in (dict(now=True), dict(now="now"), dict(now=-1),
                   dict(now=1.5), dict(stress_fired=1),
                   dict(breaker_active="yes")):
        call = dict(stress_fired=False, breaker_active=False,
                    now=NOW)
        call.update(kwargs)
        expect_raise(
            r, "malformed_keeper_readings",
            lambda c=call: eng.redeem("vault-1", BASE_ROUND, **c),
            eng=eng, full=True)
    # A mutated in-range price is not a pre-check refusal: it
    # reaches the booking judge, whose signature check records
    # the refusal. Pre-checks trust the presented price only
    # to refuse early, never to apply.
    eng = minted()
    mutated = copy.deepcopy(BASE_ROUND)
    mutated["btc_usd_twap_cents"] = P0 + 1
    snap, booking_len = snapshot(eng), len(eng.booking_ledger)
    result = eng.redeem("vault-1", mutated, stress_fired=False,
                        breaker_active=False, now=NOW)
    expect_refused(r, "malformed_mutated_in_range_price", result,
                   eng, snap=snap, booking_len=booking_len)


def check_brl(r, reduced):
    # Whitepaper section 3.5 price selection: mint/redeem at
    # the live spot median, gap/roll/roll_check at the
    # PTAX-derived settlement price. Judged as relations
    # between the round's leg fields and the entry price.
    mint_cents = 1_000_000
    rnd = signed_brl()
    leg = rnd["brl_leg"]
    live = leg["mint_redeem_btc_brl_cents"]
    settle = leg["settlement_btc_brl_cents"]
    r.check("brl_leg_prices_distinguishable", live != settle,
            f"live={live} settle={settle}")
    eng = opened("BRL", mint_cents, "vault-brl")
    result = eng.mint("vault-brl", rnd, stress_fired=False,
                      breaker_active=False, now=NOW)
    entry = result.entry
    r.check("brl_mint_prices_at_live",
            result.applied and entry["p0_cents"] == live
            and eng.supply_cents("BRL") == mint_cents,
            f"entry={entry}")
    floor_bounds(r, "brl_mint_collateral_is_spec_floor",
                 entry["collateral_sats_per_side"],
                 Fraction(mint_cents * SPEC_SATS_PER_BTC, live),
                 "brl mint")
    check_round = signed_brl(twap_end=NOW - 60)
    result = eng.roll_check("vault-brl", check_round,
                            stress_fired=False,
                            breaker_active=False, now=NOW)
    r.check("brl_roll_check_prices_at_settlement",
            result.applied
            and result.entry["price_cents"] == settle,
            f"entry={result.entry}")
    redeem = eng.redeem("vault-brl", signed_brl(twap_end=NOW - 120),
                        stress_fired=False, breaker_active=False,
                        now=NOW)
    r.check("brl_redeem_prices_at_live",
            redeem.applied and redeem.entry["p1_cents"] == live
            and eng.supply_cents("BRL") == 0,
            f"entry={redeem.entry}")
    check_cet(r, "brl_redeem", redeem.entry, live, mint_cents,
              entry["total_sats"], live)
    # Roll and gap bind to the settlement price.
    eng = opened("BRL", mint_cents, "vault-brl")
    eng.mint("vault-brl", signed_brl(), stress_fired=False,
             breaker_active=False, now=NOW)
    later = NOW + SPEC_MATURITY_SECONDS
    roll = eng.roll(
        "vault-brl", "vault-brl-2",
        signed_brl(twap_end=later, now=later,
                   ecb_date="2026-12-17", ptax_date="2026-12-17"),
        stress_fired=False, breaker_active=False, now=later)
    r.check("brl_roll_prices_at_settlement",
            roll.applied and roll.entry["p1_cents"] == settle
            and eng.vault("vault-brl-2")["p0_cents"] == settle
            and eng.supply_cents("BRL") == mint_cents,
            f"entry={roll.entry}")
    eng = opened("BRL", mint_cents, "vault-brl")
    eng.mint("vault-brl", signed_brl(), stress_fired=False,
             breaker_active=False, now=NOW)
    crash = signed_brl(price_usd=40_000, live_brl=228_000.0,
                       twap_end=NOW - 60)
    gap = eng.gap_settle("vault-brl", crash, stress_fired=False,
                         breaker_active=False, now=NOW)
    r.check("brl_gap_prices_at_settlement",
            gap.applied
            and gap.entry["p1_cents"]
            == crash["brl_leg"]["settlement_btc_brl_cents"]
            and gap.entry["hp_sats"] == 0
            and eng.supply_cents("BRL") == 0,
            f"entry={gap.entry}")
    # A leg-less or malformed-leg round refuses before booking
    # on every transition; the round and single-use survive.
    no_leg = signed_brl(ptax_buy_usd_brl_micro=None,
                        ptax_sell_usd_brl_micro=None, ptax_date=None,
                        btc_brl_spot_prices=None)
    r.check("brl_no_leg_round_shape", "brl_leg" not in no_leg, "")
    eng = opened("BRL", mint_cents, "vault-brl")
    expect_raise(
        r, "brl_mint_without_leg_refused",
        lambda: eng.mint("vault-brl", no_leg, stress_fired=False,
                         breaker_active=False, now=NOW),
        eng=eng, vault_ids=("vault-brl",), full=True)
    eng.mint("vault-brl", signed_brl(), stress_fired=False,
             breaker_active=False, now=NOW)
    for action in ("redeem", "gap_settle", "roll_check"):
        expect_raise(
            r, f"brl_{action}_without_leg_refused",
            lambda a=action: getattr(eng, a)(
                "vault-brl", no_leg, stress_fired=False,
                breaker_active=False, now=NOW),
            eng=eng, vault_ids=("vault-brl",), full=True)
    expect_raise(
        r, "brl_roll_without_leg_refused",
        lambda: eng.roll("vault-brl", "vault-brl-2", no_leg,
                         stress_fired=False, breaker_active=False,
                         now=NOW),
        eng=eng, vault_ids=("vault-brl", "vault-brl-2"), full=True)
    mutations = (
        lambda leg: leg.update(mint_redeem_btc_brl_cents=0),
        lambda leg: leg.update(settlement_btc_brl_cents=-1),
        lambda leg: leg.update(kind="sfd_brl_leg_v2"),
        lambda leg: leg.update(ptax_usd_brl_micro=5_680_000),
        lambda leg: leg.pop("ptax_sell_usd_brl_micro"),
        lambda leg: leg.update(mint_redeem_btc_brl_cents=True),
    )
    for mutate in mutations:
        bad = signed_brl(twap_end=NOW - 60)
        mutate(bad["brl_leg"])
        expect_raise(
            r, "brl_malformed_leg_refused",
            lambda b=bad: eng.redeem(
                "vault-brl", b, stress_fired=False,
                breaker_active=False, now=NOW),
            eng=eng, vault_ids=("vault-brl",), full=True)
    follow = eng.redeem("vault-brl", signed_brl(twap_end=NOW - 180),
                        stress_fired=False, breaker_active=False,
                        now=NOW)
    r.check("brl_refusals_burn_no_single_use", follow.applied, "")


def rich_engine():
    """One engine with open/mint/roll_check/roll/redeem
    journal entries across two vaults."""
    eng = minted()
    eng.roll_check("vault-1", calm(P0, offset=60),
                   stress_fired=False, breaker_active=False,
                   now=NOW)
    later = NOW + SPEC_MATURITY_SECONDS
    eng.roll("vault-1", "vault-2",
             calm(P0, offset=0, now=later, ecb_date="2026-12-17"),
             stress_fired=False, breaker_active=False, now=later)
    eng.redeem("vault-2",
               calm(P0, offset=60, now=later,
                    ecb_date="2026-12-17"),
               stress_fired=False, breaker_active=False, now=later)
    return eng


def rechain(journal):
    prev = engine.GENESIS_PREV_HASH
    for entry in journal:
        entry["prev_hash"] = prev
        entry["entry_hash"] = engine._entry_hash(entry)
        prev = entry["entry_hash"]


def check_journal(r, reduced):
    eng = rich_engine()
    data = eng.to_dict()
    journal = data["journal"]
    r.check("journal_chain_linkage",
            all(e["seq"] == i for i, e in enumerate(journal))
            and journal[0]["prev_hash"] == engine.GENESIS_PREV_HASH
            and all(journal[i]["prev_hash"]
                    == journal[i - 1]["entry_hash"]
                    for i in range(1, len(journal)))
            and len({e["entry_hash"] for e in journal})
            == len(journal),
            f"kinds={[e['kind'] for e in journal]}")
    loaded = engine.Engine.from_dict(copy.deepcopy(data))
    r.check("journal_round_trip",
            loaded.to_dict() == data
            and loaded.supply_cents("USD")
            == eng.supply_cents("USD")
            and loaded.fees_sats == eng.fees_sats
            and loaded.vault("vault-1")["status"] == "rolled"
            and loaded.vault("vault-2")["status"] == "settled",
            "")
    # Empty and open-only engines round-trip too.
    for label, candidate in (("empty", engine.Engine()),
                             ("open_only", opened()),
                             ("minted", minted())):
        state = candidate.to_dict()
        r.check("journal_round_trip_shapes",
                engine.Engine.from_dict(
                    copy.deepcopy(state)).to_dict() == state,
                label)
    # Single-field forgeries with the chain recomputed: replay
    # recomputes every amount from the consumed round and
    # pinned terms, so derived fields refuse. The two party
    # keys in the open entry are the measured exception: the
    # booking pin anchors the oracle set, not the party keys,
    # so substituting another valid party key loads as an
    # alternative history (amounts and supply unchanged).
    alternative_loads = 0
    forgery_cases = 0
    for index, entry in enumerate(journal):
        for field, value in entry.items():
            if field in ("prev_hash", "entry_hash"):
                continue
            if reduced and field not in (
                    "mint_cents", "collateral_sats_per_side",
                    "user_sats", "hp_top_up_sats", "roll_due",
                    "p0_cents", "booking_seq", "user_pubkey"):
                continue
            forged = copy.deepcopy(data)
            target = forged["journal"][index]
            if isinstance(value, bool):
                target[field] = not value
            elif isinstance(value, int):
                target[field] = value + 1
            elif field in ("user_pubkey", "hp_pubkey"):
                target[field] = GEN_KEY.hex()
            elif isinstance(value, str):
                target[field] = value + "x"
            else:
                continue
            rechain(forged["journal"])
            forgery_cases += 1
            try:
                alt = engine.Engine.from_dict(forged)
            except engine.EngineError:
                r.refuse("journal_single_field_forgery")
                r.check("journal_forgery_refused", True,
                        f"{entry['kind']}.{field}")
            else:
                alternative_loads += 1
                r.check("journal_forgery_alternative_history",
                        field in ("user_pubkey", "hp_pubkey")
                        and alt.supply_cents("USD")
                        == eng.supply_cents("USD")
                        and alt.fees_sats == eng.fees_sats,
                        f"{entry['kind']}.{field} loaded")
    r.measure_max("measured_journal_forgery_cases", forgery_cases,
                  "rich journal, chain recomputed")
    r.measure_max("measured_journal_alternative_history_loads",
                  alternative_loads,
                  "party-key substitutions in the open entry")
    # Raw tamper without rechaining, structural edits, and
    # writer-shape violations all refuse.
    def variant(mutate):
        forged = copy.deepcopy(data)
        mutate(forged)
        return forged

    variants = (
        ("journal_raw_tamper",
         variant(lambda d: d["journal"][-1].update(
             user_sats=d["journal"][-1]["user_sats"] + 1))),
        ("journal_float_field",
         variant(lambda d: (d["journal"][-1].update(
             user_sats=float(d["journal"][-1]["user_sats"])),
             rechain(d["journal"])))),
        ("journal_extra_field",
         variant(lambda d: (d["journal"][1].update(extra=1),
                            rechain(d["journal"])))),
        ("journal_missing_field",
         variant(lambda d: (d["journal"][1].pop("mint_fee_sats"),
                            rechain(d["journal"])))),
        ("journal_kind_changed",
         variant(lambda d: (d["journal"][1].update(kind="redeem"),
                            rechain(d["journal"])))),
        ("journal_entry_dropped",
         variant(lambda d: (d["journal"].pop(1),
                            [e.update(seq=i) for i, e in
                             enumerate(d["journal"])],
                            rechain(d["journal"])))),
        ("journal_entry_duplicated",
         variant(lambda d: (d["journal"].insert(
             3, copy.deepcopy(d["journal"][2])),
             [e.update(seq=i) for i, e in enumerate(d["journal"])],
             rechain(d["journal"])))),
        ("journal_entries_reordered",
         variant(lambda d: (d["journal"].__setitem__(
             slice(1, 3), [d["journal"][2], d["journal"][1]]),
             [e.update(seq=i) for i, e in enumerate(d["journal"])],
             rechain(d["journal"])))),
        ("journal_truncated_only",
         variant(lambda d: d.update(journal=d["journal"][:2]))),
        ("journal_version_float",
         variant(lambda d: d.update(version=1.0))),
        ("journal_version_bool",
         variant(lambda d: d.update(version=True))),
        ("journal_version_wrong",
         variant(lambda d: d.update(version=2))),
        ("journal_kind_wrong",
         variant(lambda d: d.update(kind="other"))),
        ("journal_extra_top_key",
         variant(lambda d: d.update(extra=1))),
        ("journal_missing_top_key",
         variant(lambda d: d.pop("journal"))),
        ("journal_not_a_list",
         variant(lambda d: d.update(journal={}))),
        ("journal_entry_not_object",
         variant(lambda d: d["journal"].__setitem__(1, 7))),
    )
    for kind, forged in variants:
        try:
            engine.Engine.from_dict(forged)
        except engine.EngineError:
            r.refuse(kind)
            r.check(kind + "_refused", True, kind)
        else:
            r.check(kind + "_refused", False, f"{kind} loaded")
    for bad in (None, 7, "state", []):
        try:
            engine.Engine.from_dict(bad)
        except engine.EngineError:
            r.refuse("journal_state_not_object")
            r.check("journal_state_not_object_refused", True,
                    repr(bad))
        else:
            r.check("journal_state_not_object_refused", False,
                    repr(bad))
    # A booking made by bypassing the engine (booked, never
    # consumed by the journal) refuses to load.
    bypass = minted()
    bypass.booking_ledger.book(
        calm(P0, offset=60), vault_id="vault-1",
        purpose="roll_check", stress_fired=False,
        breaker_active=False, now=NOW)
    try:
        engine.Engine.from_dict(bypass.to_dict())
        r.check("journal_unconsumed_booking_refused", False,
                "bypass booking loaded")
    except engine.EngineError:
        r.refuse("journal_unconsumed_booking")
        r.check("journal_unconsumed_booking_refused", True, "")
    # A consistently truncated prefix (journal and booking
    # together) loads as the earlier state: the chains anchor
    # consistency, not length, against an external copy.
    prefix = copy.deepcopy(data)
    prefix["journal"] = prefix["journal"][:2]
    prefix["booking"]["entries"] = \
        prefix["booking"]["entries"][:2]
    loaded_prefix = engine.Engine.from_dict(prefix)
    r.check("measured_journal_prefix_loads_as_earlier_state",
            loaded_prefix.vault("vault-1")["status"] == "open"
            and loaded_prefix.supply_cents("USD") == MINT,
            "")


def check_supply_invariant(r, reduced):
    # Multi-vault, multi-currency sequence: after every step,
    # supply per currency is the sum of mint sizes of open
    # vaults in it, and fees are the journal's mint+redeem
    # fees. (Gap and roll entries carry no charged fee.)
    eng = engine.Engine()
    vault_ids = []
    offset = 0

    def invariant(label):
        for currency in ("USD", "EUR", "BRL"):
            open_sum = sum(
                eng.vault(v)["mint_cents"] for v in vault_ids
                if eng.vault(v)["status"] == "open"
                and eng.vault(v)["currency"] == currency)
            r.check("supply_is_open_vault_mint_sum",
                    eng.supply_cents(currency) == open_sum,
                    f"{label} {currency}")
        journal_fees = sum(
            e.get("mint_fee_sats", 0) + e.get("redeem_fee_sats", 0)
            for e in eng.journal)
        r.check("fees_are_journal_mint_plus_redeem_fees",
                eng.fees_sats == journal_fees, label)

    plan = []
    for i, (currency, mint_cents) in enumerate(
            (("USD", MINT), ("EUR", 20_000), ("USD", 30_000),
             ("EUR", MINT))):
        vault_id = f"vault-{i}"
        vault_ids.append(vault_id)
        opened(currency, mint_cents, vault_id, eng=eng)
        offset += 10
        plan.append((vault_id, currency))
        invariant(f"open {vault_id}")
    for vault_id, currency in plan:
        offset += 10
        result = eng.mint(vault_id, calm(P0, offset=offset),
                          stress_fired=False, breaker_active=False,
                          now=NOW)
        r.check("supply_sequence_mint_applies", result.applied,
                vault_id)
        invariant(f"mint {vault_id}")
    offset += 10
    eng.redeem("vault-0", calm(P0, offset=offset),
               stress_fired=False, breaker_active=False, now=NOW)
    invariant("redeem vault-0")
    offset += 10
    eng.gap_settle("vault-1", calm(P0 // 4, offset=offset),
                   stress_fired=False, breaker_active=False,
                   now=NOW)
    invariant("gap vault-1")
    vault_ids.append("vault-2b")
    offset += 10
    eng.roll("vault-2", "vault-2b", calm(2 * P0, offset=offset),
             stress_fired=False, breaker_active=False, now=NOW)
    invariant("roll vault-2")
    offset += 10
    eng.roll_check("vault-3", calm(P0, offset=offset),
                   stress_fired=False, breaker_active=False,
                   now=NOW)
    invariant("roll_check vault-3")
    loaded = engine.Engine.from_dict(copy.deepcopy(eng.to_dict()))
    r.check("supply_sequence_round_trip",
            loaded.to_dict() == eng.to_dict(), "")


def run_all(reduced=False):
    r = Results()
    check_constants(r)
    check_open_matrix(r, reduced)
    check_mint_grid(r, reduced)
    check_redeem_sweep(r, reduced)
    check_gap_sweep(r, reduced)
    check_roll_check(r, reduced)
    check_roll(r, reduced)
    check_status_matrix(r, reduced)
    check_booking_gates(r, reduced)
    check_malformed_rounds(r, reduced)
    check_brl(r, reduced)
    check_journal(r, reduced)
    check_supply_invariant(r, reduced)
    return r


def _fmt(frac):
    return f"{float(frac):.6g} (exact {frac})"


def main():
    r = run_all()
    total = sum(r.counts.values())
    print("SFD engine property verification "
          "(oracle: whitepaper sections 3.2/4 and DECISIONS.md "
          "sections 5/10/19 as spec relations -- accounting "
          "identities, exact rational floor bounds, CET grid "
          "relations, monotonicity, boundary flips, refusal "
          "atomicity, booking gates, journal replay; no engine "
          "formula reimplemented as its own oracle)")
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
          "an independent audit (Phase 3); balances are ledger "
          "numbers in one process, with no CET completed, no "
          "transaction built, no rollup, token or real funds; "
          "the booking rule is policy for honest keepers, not "
          "an L1 lock; fees accrue with no recipient split and "
          "top-ups are ledger numbers nobody is proven to have "
          "paid.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
