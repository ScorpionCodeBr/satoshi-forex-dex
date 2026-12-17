#!/usr/bin/env python3
"""Exhaustive property verification of the SFD auto-roll keeper.

Phase 3 preparation (ROADMAP.md: formal verification), tenth
part, done locally ahead of that phase and mirroring
scripts/verify_bound_amm_properties.py and its predecessors.
This is property verification over broad deterministic grids --
it is NOT a formal proof and NOT an independent audit; both
Phase 3 audits and any mainnet step remain future and
owner-gated. It also prepares WP6 directly: the keeper is the
automated form of the manual roll whose on-chain version
waits for the 2026-12-22 maturity, so its trigger, lapse,
blocked and successor behaviour is pinned down here before
that roll is attempted.

The subject is prototype/autoroll.py, the Phase 2 keeper that
watches minted engine vaults, flags a roll due from a booked
roll_check at the +-30% trigger or the 7-day maturity
(whitepaper sections 3.2/9 and the parameter table; PHASE1_PLAN
WP6 for the manual roll it automates), and settles on a fresh
round into the deterministic successor, carrying the watch
across generations. The engine roll amounts themselves are
verified by scripts/verify_engine_properties.py; this script
verifies the keeper's own specification: the check round never
settles, due flips at the exact trigger/maturity boundaries,
pre-check outcomes (successor collision, CET out of range,
zero collateral, due lapsed) book nothing and burn no round,
booking refusals are recorded and leave the flag untouched,
supply and satoshi conservation hold across rolls, malformed
caller context refuses atomically on every path, and the
journal replays strictly (rechained single-field forgeries,
including equal-valued type flips such as 1.0 for 1, refused;
the forgery grid is representative -- every field of the
watch/rolled/unwatch entries and the load-bearing fields of
each step action -- because each load re-judges the engine).

The oracle is the specification, not the implementation: due
is the exact rational relation price/P0 <= 7/10 or >= 13/10 or
signed_at >= maturity; the CET range is [1/2, 2] x P0 as exact
fractions; roll amounts are observed values judged by
conservation identities (CET shares sum to the old total,
top-up minus excess per side equals new collateral minus CET
share, new total is twice the per-side collateral, supply is
unchanged) and by the exact rational floor interval for the
reopening collateral (lifecycle header: floor(mint x 1e8 /
price), judged as an interval, never recomputed); refusal
atomicity is judged against a strict-JSON state snapshot that
distinguishes 1, 1.0 and true. No autoroll, engine or lifecycle
formula is reimplemented as its own oracle.

Findings measured, not asserted away: a journal truncated to
a prefix still loads (it is indistinguishable from engine
activity that bypassed the keeper, and the stranded watch is
then removable by unwatch); a round carrying tuple values or
integer keys is canonicalized to strict JSON before journaling
and booking, so the stored round is the JSON form; the
zero-collateral pre-check is reachable only at extreme P0
(a 1-cent mint at $600,000 rolling to $1,200,000); and a root
vault id already ending in #r1 derives successors #r1#r1,
#r1#r2, keeper-local naming as the header states. Four
defects were found by this verification and fixed in
autoroll.py with regression tests: malformed caller context
(non-boolean readings, non-integer or negative now) was
journaled verbatim on the due pre-check paths instead of
refusing atomically as on the check path, and the loader
likewise accepted rechained type-flipped context on those
pre-check entries; from_dict accepted
version=1.0; rechained journal forgeries that only flipped a
field's type to an equal value (float seq, 0 for false) loaded;
and a roll_fn returning a malformed outcome leaked
AttributeError/TypeError/KeyError instead of AutoRollError.

Honest scope: balances are ledger numbers in one process; no
CET is completed, no transaction is built, and booking is
keeper policy, not an L1 lock; the WP6 on-chain roll remains
the Phase 1 path. Liveness is the caller's: no cadence, fee or
reward is invented here. Signet/test design only: no mainnet,
no token, no real funds.

Usage: python3 scripts/verify_autoroll_properties.py
Exit 0 iff every property holds; nonzero with a counterexample
otherwise. Standard library only, deterministic.
"""

import copy
import json
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype" / "oracle"))

import attestation_v2  # noqa: E402
import autoroll  # noqa: E402
import engine  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

# Specification literals, by hand from the whitepaper and the
# autoroll header: early-roll trigger +-30% of P0 (sections
# 3.2/9), maturity 7 days, CET range [0.5x, 2.0x] of P0,
# successor f"{root}#r{generation+1}".
SPEC_TRIGGER_LOW = Fraction(7, 10)
SPEC_TRIGGER_HIGH = Fraction(13, 10)
SPEC_MATURITY_SECONDS = 7 * 24 * 3_600
SPEC_CET_LOW = Fraction(1, 2)
SPEC_CET_HIGH = Fraction(2, 1)
SPEC_ACTIONS = {"checked_not_due", "due_flagged", "rolled",
                "roll_refused", "due_lapsed",
                "blocked_out_of_range", "check_refused"}

NOW = 1_796_990_000
ORACLE_SET_ID = "ab" * 32
TIER_SECRETS = {"normal": (11).to_bytes(32, "big"),
                "stress": (13).to_bytes(32, "big")}
TIER_PUBKEYS = {t: pubkey_from_secret(s)
                for t, s in TIER_SECRETS.items()}
USER_KEY = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5")
HP_KEY = bytes.fromhex(
    "02f9308a019258c31049344f85a89d5229b531c845836f99b08601f113bce036f9")

USD = 100
BASE = 90_000 * USD          # P0 of the standard vault, cents
MINT_CENTS = 10_000
MATURITY = NOW + SPEC_MATURITY_SECONDS
TRIGGER_LOW = 63_000 * USD   # exactly 7/10 of BASE
TRIGGER_HIGH = 117_000 * USD  # exactly 13/10 of BASE
CET_LOW = 45_000 * USD       # exactly 1/2 of BASE
CET_HIGH = 180_000 * USD     # exactly 2x BASE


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
# prototype/tests/test_autoroll.py builds them (no signing
# shortcut), cached because a signed round may be presented to
# many fresh keepers -- booking replay is per engine ledger.
# ----------------------------------------------------------------

_ROUND_CACHE = {}


def signed(price_cents=BASE, tier="normal", twap_end=NOW, now=NOW,
           ecb_date="2026-12-10"):
    """A calm signed round attesting exactly price_cents."""
    key = (price_cents, tier, twap_end, now, ecb_date)
    if key not in _ROUND_CACHE:
        selection = stress_twap.select_attested_price(
            price_cents, price_cents, price_cents, None,
            price_cents)
        rnd, halts = attestation_v2.build_round_v2(
            selection=selection, twap_end=twap_end,
            btc_usd_spot_prices={"coinbase": 90_010.0,
                                 "kraken": 89_990.0,
                                 "bitstamp": 90_000.0},
            btc_eur_spot_prices={"coinbase": 83_340.0,
                                 "kraken": 83_330.0,
                                 "bitstamp": 83_333.33},
            eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                            "bitstamp": 1.0801},
            ecb_date=ecb_date, threshold_tier=tier,
            oracle_set_id=ORACLE_SET_ID, now=now)
        assert not halts, halts
        _ROUND_CACHE[key] = oracle.sign_round(
            rnd, TIER_SECRETS[tier])
    return copy.deepcopy(_ROUND_CACHE[key])


def make_keeper(vault_id="vault-1", mint_cents=MINT_CENTS,
                currency="USD", roll_fn=None, watch=True,
                mint_price=BASE):
    eng = engine.Engine()
    eng.open_vault(vault_id, currency=currency,
                   mint_cents=mint_cents, user_pubkey=USER_KEY,
                   hp_pubkey=HP_KEY, oracle_set_id=ORACLE_SET_ID,
                   tier_pubkeys=TIER_PUBKEYS)
    minted = eng.mint(vault_id,
                      signed(mint_price, twap_end=NOW - 300),
                      stress_fired=False, breaker_active=False,
                      now=NOW)
    assert minted.applied, minted.failures
    keeper = autoroll.AutoRollKeeper(eng, roll_fn=roll_fn)
    if watch:
        keeper.watch(vault_id)
    return keeper


def step(keeper, vault_id, rnd, **overrides):
    kwargs = dict(stress_fired=False, breaker_active=False, now=NOW)
    kwargs.update(overrides)
    return keeper.step(vault_id, rnd, **kwargs)


def flagged_due(keeper, vault_id="vault-1", price=TRIGGER_LOW):
    result = step(keeper, vault_id, signed(price, twap_end=NOW - 60))
    assert result.action == "due_flagged", result
    return result


def snapshot(keeper):
    """Strict-JSON state fingerprint: distinguishes 1, 1.0
    and true, unlike dict equality."""
    return json.dumps(keeper.to_dict(), sort_keys=True)


def lengths(keeper):
    return (len(keeper.engine.journal),
            len(keeper.engine.booking_ledger),
            len(keeper.journal))


def expect_raise(r, kind, fn, keeper=None):
    """fn must raise AutoRollError (never a leaked engine or
    booking error) and change nothing at all."""
    before = snapshot(keeper) if keeper is not None else None
    try:
        fn()
    except autoroll.AutoRollError:
        r.refuse(kind)
        if keeper is not None:
            r.check(kind + "_atomic", snapshot(keeper) == before,
                    f"{kind} mutated state")
        return True
    except Exception as exc:
        r.check(kind + "_raises_autoroll_error", False,
                f"{kind} raised {type(exc).__name__}: {exc}")
        return False
    r.check(kind + "_raises_autoroll_error", False,
            f"{kind} did not raise")
    return False


def spec_due(price_cents, p0_cents, signed_at, maturity):
    ratio = Fraction(price_cents, p0_cents)
    return (ratio <= SPEC_TRIGGER_LOW
            or ratio >= SPEC_TRIGGER_HIGH
            or signed_at >= maturity)


# ----------------------------------------------------------------
# Constants, constructor, watch/unwatch/is_due
# ----------------------------------------------------------------

def check_constants(r):
    r.check("constants_actions",
            {autoroll.ACTION_CHECKED_NOT_DUE,
             autoroll.ACTION_DUE_FLAGGED,
             autoroll.ACTION_ROLLED,
             autoroll.ACTION_ROLL_REFUSED,
             autoroll.ACTION_DUE_LAPSED,
             autoroll.ACTION_BLOCKED_OUT_OF_RANGE,
             autoroll.ACTION_CHECK_REFUSED} == SPEC_ACTIONS,
            "action vocabulary drifted")
    keeper = make_keeper(watch=False)
    r.check("constants_unwatched_empty",
            keeper.watched() == {} and keeper.journal == [],
            "fresh keeper is not empty")
    entry = keeper.watch("vault-1")
    vault = keeper.engine.vault("vault-1")
    r.check("watch_entry_terms",
            entry["kind"] == "watch"
            and entry["root_id"] == "vault-1"
            and entry["generation"] == 0
            and entry["due_after"] is False
            and entry["currency"] == "USD"
            and entry["mint_cents"] == MINT_CENTS
            and entry["p0_cents"] == BASE
            and entry["maturity"] == MATURITY
            and vault["maturity"] - NOW == SPEC_MATURITY_SECONDS,
            f"{entry}")
    r.check("watch_state",
            keeper.watched() == {"vault-1": {
                "root_id": "vault-1", "generation": 0,
                "due": False}}
            and keeper.is_due("vault-1") is False,
            f"{keeper.watched()}")
    # Accessor isolation: mutating copies changes nothing.
    journal = keeper.journal
    journal[0]["kind"] = "forged"
    watched = keeper.watched()
    watched["vault-1"]["due"] = True
    entry["kind"] = "forged"
    r.check("accessor_isolation",
            keeper.journal[0]["kind"] == "watch"
            and keeper.is_due("vault-1") is False,
            "accessor copy shares state")


def check_constructor(r):
    eng = engine.Engine()
    for bad_eng in (None, "engine", 5, {}, []):
        expect_raise(r, "constructor_bad_engine",
                     lambda e=bad_eng: autoroll.AutoRollKeeper(e))
    for bad_fn in (5, "roll", {}, []):
        expect_raise(
            r, "constructor_bad_roll_fn",
            lambda f=bad_fn: autoroll.AutoRollKeeper(
                eng, roll_fn=f))
    keeper = autoroll.AutoRollKeeper(eng, roll_fn=lambda *a, **k: None)
    r.check("constructor_callable_ok", keeper.watched() == {},
            "callable roll_fn refused")


def check_watch_refusals(r):
    keeper = make_keeper()
    # Unknown, duplicate, malformed ids.
    for bad in ("no-such-vault", "vault-1", None, 42, True, 1.5,
                b"vault-1", ["vault-1"], {"v": 1}):
        expect_raise(r, "watch_refusal",
                     lambda b=bad: keeper.watch(b), keeper)
    # Unminted and settled vaults cannot be watched.
    eng = keeper.engine
    eng.open_vault("unminted", currency="USD",
                   mint_cents=MINT_CENTS, user_pubkey=USER_KEY,
                   hp_pubkey=HP_KEY, oracle_set_id=ORACLE_SET_ID,
                   tier_pubkeys=TIER_PUBKEYS)
    expect_raise(r, "watch_unminted",
                 lambda: keeper.watch("unminted"), keeper)
    eng.open_vault("vault-2", currency="USD",
                   mint_cents=MINT_CENTS, user_pubkey=USER_KEY,
                   hp_pubkey=HP_KEY, oracle_set_id=ORACLE_SET_ID,
                   tier_pubkeys=TIER_PUBKEYS)
    eng.mint("vault-2", signed(twap_end=NOW - 330),
             stress_fired=False, breaker_active=False, now=NOW)
    eng.redeem("vault-2", signed(twap_end=NOW - 360),
               stress_fired=False, breaker_active=False, now=NOW)
    expect_raise(r, "watch_settled",
                 lambda: keeper.watch("vault-2"), keeper)
    # is_due / step / unwatch on unwatched or malformed ids.
    for bad in ("vault-2", "no-such-vault", None, 42, True,
                ["vault-1"], b"vault-1"):
        expect_raise(r, "is_due_refusal",
                     lambda b=bad: keeper.is_due(b), keeper)
        expect_raise(r, "unwatch_refusal",
                     lambda b=bad: keeper.unwatch(b), keeper)
        expect_raise(
            r, "step_unwatched_refusal",
            lambda b=bad: step(keeper, b, signed(twap_end=NOW - 60)),
            keeper)


def check_unwatch(r):
    # Open, not due: engine untouched, lineage gone, reloads.
    keeper = make_keeper()
    step(keeper, "vault-1", signed(twap_end=NOW - 60))
    engine_before = json.dumps(keeper.engine.to_dict(),
                                sort_keys=True)
    entry = keeper.unwatch("vault-1")
    r.check("unwatch_entry_terms",
            entry["kind"] == "unwatch"
            and entry["root_id"] == "vault-1"
            and entry["generation"] == 0
            and entry["due_before"] is False
            and entry["vault_status"] == "open"
            and entry["p0_cents"] == BASE
            and entry["maturity"] == MATURITY
            and keeper.watched() == {}
            and json.dumps(keeper.engine.to_dict(),
                           sort_keys=True) == engine_before,
            f"{entry}")
    loaded = autoroll.AutoRollKeeper.from_dict(
        copy.deepcopy(keeper.to_dict()))
    r.check("unwatch_round_trip",
            snapshot(loaded) == snapshot(keeper)
            and loaded.watched() == {},
            "unwatch state does not reload")
    # While due: flag discarded and recorded, nothing rolls.
    keeper = make_keeper()
    flagged_due(keeper)
    entry = keeper.unwatch("vault-1")
    r.check("unwatch_due_discards",
            entry["due_before"] is True
            and keeper.engine.vault("vault-1")["status"] == "open"
            and keeper.engine.vault("vault-1#r1") is None,
            f"{entry}")
    # Re-watch starts a fresh lineage at generation 0.
    keeper.watch("vault-1")
    r.check("rewatch_fresh",
            keeper.watched() == {"vault-1": {
                "root_id": "vault-1", "generation": 0,
                "due": False}},
            f"{keeper.watched()}")
    flagged = step(keeper, "vault-1",
                   signed(TRIGGER_LOW, twap_end=NOW - 90))
    assert flagged.action == "due_flagged", flagged
    result = step(keeper, "vault-1",
                  signed(TRIGGER_LOW, twap_end=NOW - 120))
    r.check("rewatch_rolls",
            result.action == "rolled"
            and result.watched_vault_id == "vault-1#r1"
            and result.generation == 1,
            f"{result.action}")
    # Stranded watches: redeemed and bypass-rolled vaults
    # cannot step but unwatch cleanly with status recorded.
    for label, bypass, status in (
            ("redeemed",
             lambda k: k.engine.redeem(
                 "vault-1", signed(twap_end=NOW - 60),
                 stress_fired=False, breaker_active=False,
                 now=NOW),
             "settled"),
            ("bypass_rolled",
             lambda k: k.engine.roll(
                 "vault-1", "manual-1",
                 signed(TRIGGER_LOW, twap_end=NOW - 120),
                 stress_fired=False, breaker_active=False,
                 now=NOW),
             "rolled")):
        keeper = make_keeper()
        if label == "bypass_rolled":
            flagged_due(keeper)
        outcome = bypass(keeper)
        assert outcome.applied, outcome.failures
        expect_raise(
            r, "step_stranded_refusal",
            lambda k=keeper: step(k, "vault-1",
                                  signed(twap_end=NOW - 180)),
            keeper)
        entry = keeper.unwatch("vault-1")
        r.check("unwatch_stranded_" + label,
                entry["vault_status"] == status
                and keeper.watched() == {},
                f"{entry}")
        loaded = autoroll.AutoRollKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        r.check("unwatch_stranded_round_trip",
                snapshot(loaded) == snapshot(keeper), label)


# ----------------------------------------------------------------
# Check step: exact trigger/maturity boundaries
# ----------------------------------------------------------------

def check_trigger_grid(r):
    prices = list(range(CET_LOW, CET_HIGH + 1, 100_000))
    prices += [TRIGGER_LOW - 2, TRIGGER_LOW - 1, TRIGGER_LOW + 1,
               TRIGGER_LOW + 2, TRIGGER_HIGH - 2,
               TRIGGER_HIGH - 1, TRIGGER_HIGH + 1,
               TRIGGER_HIGH + 2, BASE - 1, BASE + 1]
    for price in sorted(set(prices)):
        keeper = make_keeper()
        vault_before = keeper.engine.vault("vault-1")
        eng_len, book_len, _ = lengths(keeper)
        result = step(keeper, "vault-1",
                      signed(price, twap_end=NOW - 60))
        due = spec_due(price, BASE, NOW, MATURITY)
        where = f"price={price}"
        r.check("trigger_due_relation",
                result.due == due
                and result.action
                == ("due_flagged" if due else "checked_not_due")
                and result.roll_due_at_round == due
                and keeper.is_due("vault-1") == due,
                f"{where}: {result.action}")
        r.check("trigger_reason",
                result.entry["due_reason"]
                == ("trigger" if due else None),
                f"{where}: {result.entry['due_reason']}")
        r.check("trigger_check_moves_nothing",
                keeper.engine.vault("vault-1") == vault_before
                and keeper.engine.vault("vault-1#r1") is None
                and keeper.engine.supply_cents("USD")
                == MINT_CENTS
                and result.successor_vault_id is None
                and result.generation == 0
                and result.watched_vault_id == "vault-1",
                where)
        r.check("trigger_booking_consumed_once",
                result.booking_seq == book_len
                and result.entry["engine_journal_seq"] == eng_len
                and lengths(keeper)
                == (eng_len + 1, book_len + 1, 2),
                where)
        r.check("trigger_price_evidence",
                result.price_cents == price
                and result.p0_cents == BASE
                and result.maturity == MATURITY
                and result.signed_at == NOW,
                where)
    # Exact flips one cent either side of each trigger.
    for price, due in ((TRIGGER_LOW - 1, True),
                       (TRIGGER_LOW, True),
                       (TRIGGER_LOW + 1, False),
                       (TRIGGER_HIGH - 1, False),
                       (TRIGGER_HIGH, True),
                       (TRIGGER_HIGH + 1, True)):
        keeper = make_keeper()
        result = step(keeper, "vault-1",
                      signed(price, twap_end=NOW - 60))
        r.check("trigger_boundary_exact", result.due == due,
                f"price={price} due={result.due}")
    # Due is monotone as price moves away from P0 on each side.
    for side in (range(BASE, CET_LOW - 1, -500_000),
                 range(BASE, CET_HIGH + 1, 500_000)):
        seen_due = False
        for price in side:
            keeper = make_keeper()
            result = step(keeper, "vault-1",
                          signed(price, twap_end=NOW - 60))
            r.check("trigger_monotone_away",
                    result.due >= seen_due,
                    f"price={price}")
            seen_due = seen_due or result.due


def check_maturity_grid(r):
    # Calm price: due flips exactly at signed_at == maturity.
    for offset in (-3_600, -60, -1, 0, 1, 60, 3_600):
        at = MATURITY + offset
        keeper = make_keeper()
        result = step(
            keeper, "vault-1",
            signed(twap_end=at, now=at, ecb_date="2026-12-17"),
            now=at)
        due = offset >= 0
        r.check("maturity_boundary",
                result.due == due
                and result.action
                == ("due_flagged" if due else "checked_not_due")
                and result.entry["due_reason"]
                == ("maturity" if due else None)
                and result.signed_at == at,
                f"offset={offset}: {result.action}")
    # Trigger and maturity together name both legs.
    keeper = make_keeper()
    result = step(
        keeper, "vault-1",
        signed(TRIGGER_LOW, twap_end=MATURITY, now=MATURITY,
               ecb_date="2026-12-17"),
        now=MATURITY)
    r.check("maturity_and_trigger_reason",
            result.action == "due_flagged"
            and result.entry["due_reason"]
            == "trigger_and_maturity",
            f"{result.entry['due_reason']}")
    # A matured vault rolls inside the band; successor
    # maturity is step-now plus seven days.
    result = step(
        keeper, "vault-1",
        signed(twap_end=MATURITY, now=MATURITY + 60,
               ecb_date="2026-12-17"),
        now=MATURITY + 60)
    successor = keeper.engine.vault("vault-1#r1")
    r.check("maturity_roll_inside_band",
            result.action == "rolled"
            and successor["p0_cents"] == BASE
            and successor["maturity"]
            == MATURITY + 60 + SPEC_MATURITY_SECONDS
            and keeper.engine.supply_cents("USD") == MINT_CENTS,
            f"{result.action} {successor}")
    # EUR vault: the attested EUR price, not the USD price,
    # is the evidence; maturity flags and rolls it too.
    keeper = make_keeper("eur-1", currency="EUR")
    p0_eur = keeper.engine.vault("eur-1")["p0_cents"]
    rnd = signed(twap_end=NOW - 60)
    result = step(keeper, "eur-1", rnd)
    r.check("eur_price_field",
            result.action == "checked_not_due"
            and result.price_cents
            == rnd["btc_eur_derived_cents"]
            and result.p0_cents == p0_eur
            and result.price_cents != rnd["btc_usd_twap_cents"],
            f"{result.price_cents} vs p0 {p0_eur}")
    result = step(
        keeper, "eur-1",
        signed(twap_end=MATURITY, now=MATURITY,
               ecb_date="2026-12-17"),
        now=MATURITY)
    r.check("eur_maturity_flag",
            result.action == "due_flagged"
            and result.entry["due_reason"] == "maturity",
            f"{result.action}")
    result = step(
        keeper, "eur-1",
        signed(twap_end=MATURITY, now=MATURITY + 60,
               ecb_date="2026-12-17"),
        now=MATURITY + 60)
    r.check("eur_maturity_roll",
            result.action == "rolled"
            and result.watched_vault_id == "eur-1#r1"
            and keeper.engine.supply_cents("EUR") == MINT_CENTS
            and keeper.engine.supply_cents("USD") == 0,
            f"{result.action}")


# ----------------------------------------------------------------
# Roll step: conservation, successor, generations
# ----------------------------------------------------------------

def check_roll_grid(r):
    for price in (CET_LOW, 50_000 * USD, TRIGGER_LOW,
                  TRIGGER_HIGH, 130_000 * USD, CET_HIGH):
        keeper = make_keeper()
        old = keeper.engine.vault("vault-1")
        flagged_due(keeper)
        eng_len, book_len, _ = lengths(keeper)
        result = step(keeper, "vault-1",
                      signed(price, twap_end=NOW - 120))
        where = f"price={price}"
        if not r.check("roll_applied", result.action == "rolled",
                       f"{where}: {result.action} "
                       f"{result.failures}"):
            continue
        e = result.entry
        successor = keeper.engine.vault("vault-1#r1")
        r.check("roll_successor_terms",
                result.watched_vault_id == "vault-1#r1"
                and result.successor_vault_id == "vault-1#r1"
                and result.generation == 1
                and result.due is False
                and keeper.watched() == {"vault-1#r1": {
                    "root_id": "vault-1", "generation": 1,
                    "due": False}}
                and successor["status"] == "open"
                and successor["p0_cents"] == price
                and successor["mint_cents"] == MINT_CENTS
                and successor["currency"] == "USD"
                and successor["maturity"]
                == NOW + SPEC_MATURITY_SECONDS
                and keeper.engine.vault("vault-1")["status"]
                == "rolled",
                where)
        r.check("roll_supply_conserved",
                keeper.engine.supply_cents("USD") == MINT_CENTS,
                where)
        # Conservation identities over observed amounts.
        r.check("roll_cet_shares_sum_to_old_total",
                e["user_sats"] + e["hp_sats"] == old["total_sats"]
                and e["user_sats"] >= 0 and e["hp_sats"] >= 0,
                f"{where}: {e['user_sats']}+{e['hp_sats']} "
                f"vs {old['total_sats']}")
        r.check("roll_new_total_twice_per_side",
                e["new_total_sats"]
                == 2 * e["new_collateral_sats_per_side"]
                and successor["total_sats"] == e["new_total_sats"]
                and successor["collateral_sats_per_side"]
                == e["new_collateral_sats_per_side"],
                where)
        for side in ("user", "hp"):
            top = e[f"{side}_top_up_sats"]
            excess = e[f"{side}_excess_sats"]
            r.check("roll_topup_excess_identity",
                    top - excess
                    == e["new_collateral_sats_per_side"]
                    - e[f"{side}_sats"]
                    and min(top, excess) == 0
                    and top >= 0 and excess >= 0,
                    f"{where} {side}: {top}/{excess}")
        r.check("roll_sats_conservation",
                old["total_sats"] + e["user_top_up_sats"]
                + e["hp_top_up_sats"]
                == e["new_total_sats"] + e["user_excess_sats"]
                + e["hp_excess_sats"],
                where)
        # Reopening collateral: exact rational floor interval
        # (lifecycle header), judged as bounds.
        exact = Fraction(MINT_CENTS * 100_000_000, price)
        r.check("roll_collateral_floor_bounds",
                e["new_collateral_sats_per_side"] <= exact
                < e["new_collateral_sats_per_side"] + 1,
                f"{where}: {e['new_collateral_sats_per_side']} "
                f"vs exact {exact}")
        r.check("roll_booking_consumed",
                result.booking_seq == book_len
                and e["engine_journal_seq"] == eng_len
                and lengths(keeper)[0] == eng_len + 1
                and lengths(keeper)[1] == book_len + 2,
                where)  # settlement booking + successor pin
        booked = keeper.engine.booking_ledger.entries[
            result.booking_seq]
        r.check("roll_booking_entry",
                booked["kind"] == "booking"
                and booked["purpose"] == "settlement"
                and booked["outcome"] == "booked"
                and booked["vault_id"] == "vault-1",
                where)
        r.measure_max("roll_top_up_sats",
                      e["user_top_up_sats"] + e["hp_top_up_sats"],
                      where)
        loaded = autoroll.AutoRollKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        r.check("roll_round_trip",
                snapshot(loaded) == snapshot(keeper), where)
    # CET edges are inclusive; one cent outside blocks.
    for price, action in ((CET_LOW - 1, "blocked_out_of_range"),
                          (CET_LOW, "rolled"),
                          (CET_HIGH, "rolled"),
                          (CET_HIGH + 1, "blocked_out_of_range")):
        keeper = make_keeper()
        flagged_due(keeper)
        result = step(keeper, "vault-1",
                      signed(price, twap_end=NOW - 120))
        r.check("cet_edge_exact", result.action == action,
                f"price={price}: {result.action}")
    # Generations chain: each successor is watched, root and
    # naming follow the header, supply never moves.
    keeper = make_keeper()
    price = BASE
    for generation in (1, 2, 3):
        vault_id = keeper.watched().__iter__().__next__()
        price = price * 7 // 10
        flagged = step(keeper, vault_id,
                       signed(price, twap_end=NOW - 60 * generation))
        r.check("generation_flag",
                flagged.action == "due_flagged"
                and flagged.generation == generation - 1,
                f"gen={generation}: {flagged.action}")
        result = step(
            keeper, vault_id,
            signed(price, twap_end=NOW - 60 * generation - 30))
        r.check("generation_roll",
                result.action == "rolled"
                and result.watched_vault_id
                == f"vault-1#r{generation}"
                and result.generation == generation
                and keeper.engine.supply_cents("USD")
                == MINT_CENTS
                and keeper.engine.vault(
                    f"vault-1#r{generation}")["p0_cents"] == price,
                f"gen={generation}: {result.action}")
    # A root already ending in #r1 derives #r1#r1 (measured).
    keeper = make_keeper("vault#r1")
    flagged_due(keeper, "vault#r1")
    result = step(keeper, "vault#r1",
                  signed(TRIGGER_LOW, twap_end=NOW - 120))
    r.check("successor_naming_root_suffix",
            result.watched_vault_id == "vault#r1#r1",
            f"{result.watched_vault_id}")
    r.refuse("successor_naming_measured")


# ----------------------------------------------------------------
# Pre-check outcomes: lapse, blocked, collision, zero collateral
# ----------------------------------------------------------------

def check_lapse(r):
    # Inside the band before maturity: lapse, flag cleared,
    # round not consumed and reusable as a check.
    for price in (TRIGGER_LOW + 1, BASE, TRIGGER_HIGH - 1):
        keeper = make_keeper()
        flagged_due(keeper)
        before = lengths(keeper)
        rnd = signed(price, twap_end=NOW - 120)
        result = step(keeper, "vault-1", rnd)
        r.check("lapse_applies",
                result.action == "due_lapsed"
                and result.due is False
                and result.booking_seq is None
                and result.entry["engine_journal_seq"] is None
                and result.successor_vault_id == "vault-1#r1"
                and keeper.engine.vault("vault-1")["status"]
                == "open"
                and keeper.engine.vault("vault-1#r1") is None,
                f"price={price}: {result.action}")
        after = lengths(keeper)
        r.check("lapse_books_nothing",
                after[0] == before[0] and after[1] == before[1]
                and after[2] == before[2] + 1,
                f"price={price}")
        retry = step(keeper, "vault-1", rnd)
        r.check("lapse_round_reusable",
                retry.action == "checked_not_due"
                and retry.booking_seq is not None,
                f"price={price}: {retry.action}")
    # At the trigger exactly there is no lapse: it rolls.
    for price in (TRIGGER_LOW, TRIGGER_HIGH):
        keeper = make_keeper()
        flagged_due(keeper)
        result = step(keeper, "vault-1",
                      signed(price, twap_end=NOW - 120))
        r.check("lapse_boundary_rolls",
                result.action == "rolled",
                f"price={price}: {result.action}")
    # Once matured, price reversion cannot lapse the due flag.
    keeper = make_keeper()
    flagged_due(keeper)
    result = step(
        keeper, "vault-1",
        signed(twap_end=MATURITY, now=MATURITY,
               ecb_date="2026-12-17"),
        now=MATURITY)
    r.check("lapse_matured_rolls",
            result.action == "rolled"
            and result.entry["due_reason"] == "maturity",
            f"{result.action}")


def check_blocked_and_collision(r):
    # Outside the CET range: blocked, flag stays due, round
    # not burned (it later books against the successor).
    for price in (CET_LOW - 1, 40_000 * USD, CET_HIGH + 1,
                  250_000 * USD):
        keeper = make_keeper()
        flagged_due(keeper)
        before = lengths(keeper)
        blocked_round = signed(price, twap_end=NOW - 120)
        result = step(keeper, "vault-1", blocked_round)
        after = lengths(keeper)
        r.check("blocked_applies",
                result.action == "blocked_out_of_range"
                and result.due is True
                and keeper.is_due("vault-1") is True
                and result.booking_seq is None
                and after[0] == before[0]
                and after[1] == before[1]
                and keeper.engine.vault("vault-1")["status"]
                == "open",
                f"price={price}: {result.action}")
        rolled = step(keeper, "vault-1",
                      signed(TRIGGER_LOW, twap_end=NOW - 180))
        r.check("blocked_then_rolls",
                rolled.action == "rolled", f"price={price}")
    keeper = make_keeper()
    flagged_due(keeper)
    blocked_round = signed(40_000 * USD, twap_end=NOW - 120)
    step(keeper, "vault-1", blocked_round)
    step(keeper, "vault-1", signed(TRIGGER_LOW, twap_end=NOW - 180))
    check = step(keeper, "vault-1#r1", blocked_round)
    r.check("blocked_round_not_burned",
            check.action == "due_flagged",
            f"{check.action}")
    # Successor collision, foreign vault and pin-only: refuse
    # before booking, flag stays due, no alternate name.
    for label, plant in (
            ("foreign_vault",
             lambda k: k.engine.open_vault(
                 "vault-1#r1", currency="USD",
                 mint_cents=MINT_CENTS, user_pubkey=USER_KEY,
                 hp_pubkey=HP_KEY, oracle_set_id=ORACLE_SET_ID,
                 tier_pubkeys=TIER_PUBKEYS)),
            ("pin_only",
             lambda k: k.engine.booking_ledger.pin_vault(
                 "vault-1#r1", "SATUSD", ORACLE_SET_ID,
                 TIER_PUBKEYS))):
        keeper = make_keeper()
        flagged_due(keeper)
        plant(keeper)
        before = lengths(keeper)
        rnd = signed(TRIGGER_LOW, twap_end=NOW - 120)
        result = step(keeper, "vault-1", rnd)
        after = lengths(keeper)
        r.check("collision_" + label,
                result.action == "roll_refused"
                and result.due is True
                and result.booking_seq is None
                and bool(result.failures)
                and after[0] == before[0]
                and after[1] == before[1]
                and keeper.engine.vault("vault-1")["status"]
                == "open",
                f"{label}: {result.action} {result.failures}")
        loaded = autoroll.AutoRollKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        r.check("collision_round_trip",
                snapshot(loaded) == snapshot(keeper), label)
    # Zero collateral: reachable only at extreme P0 (measured
    # in the header); refuses before booking, flag stays due.
    keeper = make_keeper("tiny", mint_cents=1,
                         mint_price=600_000 * USD)
    flagged = step(keeper, "tiny",
                   signed(780_000 * USD, twap_end=NOW - 60))
    r.check("zero_collateral_flag",
            flagged.action == "due_flagged", flagged.action)
    before = lengths(keeper)
    result = step(keeper, "tiny",
                  signed(1_200_000 * USD, twap_end=NOW - 120))
    after = lengths(keeper)
    r.check("zero_collateral_refused",
            result.action == "roll_refused"
            and result.due is True
            and result.booking_seq is None
            and after[1] == before[1]
            and any("0 sats" in f for f in result.failures),
            f"{result.action} {result.failures}")
    r.refuse("zero_collateral_measured")


# ----------------------------------------------------------------
# Booking refusals: recorded, flag untouched, round not burned
# ----------------------------------------------------------------

def expect_booking_refusal(r, kind, keeper, vault_id, rnd,
                           due_before, **overrides):
    eng_len, book_len, journal_len = lengths(keeper)
    vault_before = keeper.engine.vault(vault_id)
    result = step(keeper, vault_id, rnd, **overrides)
    r.refuse(kind)
    expected_action = "roll_refused" if due_before \
        else "check_refused"
    r.check(kind + "_action",
            result.action == expected_action
            and result.due == due_before
            and keeper.is_due(vault_id) == due_before
            and bool(result.failures),
            f"{kind}: {result.action}")
    after = lengths(keeper)
    r.check(kind + "_recorded_only",
            result.booking_seq == book_len
            and after == (eng_len, book_len + 1, journal_len + 1)
            and keeper.engine.vault(vault_id) == vault_before,
            f"{kind}: lengths {after}")
    booked = keeper.engine.booking_ledger.entries[book_len]
    r.check(kind + "_booking_entry",
            booked["kind"] == "booking"
            and booked["outcome"] == "rejected"
            and booked["purpose"]
            == ("settlement" if due_before else "roll_check"),
            f"{kind}: {booked.get('purpose')}")
    return result


def check_booking_refusals(r):
    # Normal tier during a breaker, check and roll paths; the
    # same round succeeds once the breaker clears (not burned).
    keeper = make_keeper()
    rnd = signed(TRIGGER_LOW, twap_end=NOW - 60)
    expect_booking_refusal(r, "breaker_check", keeper, "vault-1",
                           rnd, False, breaker_active=True)
    retry = step(keeper, "vault-1", rnd)
    r.check("breaker_check_round_not_burned",
            retry.action == "due_flagged", retry.action)
    roll_round = signed(TRIGGER_LOW, twap_end=NOW - 120)
    expect_booking_refusal(r, "breaker_roll", keeper, "vault-1",
                           roll_round, True, breaker_active=True)
    retry = step(keeper, "vault-1", roll_round)
    r.check("breaker_roll_round_not_burned",
            retry.action == "rolled", retry.action)
    # Stress tier during a breaker rolls.
    keeper = make_keeper()
    flagged_due(keeper)
    result = step(keeper, "vault-1",
                  signed(TRIGGER_LOW, tier="stress",
                         twap_end=NOW - 120),
                  breaker_active=True)
    r.check("breaker_stress_rolls", result.action == "rolled",
            result.action)
    # The check round cannot also settle: replay refuses.
    keeper = make_keeper()
    check_round = signed(TRIGGER_LOW, twap_end=NOW - 60)
    step(keeper, "vault-1", check_round)
    expect_booking_refusal(r, "check_round_replay", keeper,
                           "vault-1", check_round, True)
    # Replay of a calm check round refuses the same way.
    keeper = make_keeper()
    calm = signed(twap_end=NOW - 60)
    step(keeper, "vault-1", calm)
    expect_booking_refusal(r, "check_replay", keeper, "vault-1",
                           calm, False)
    # Stale, bad signature, stress reading on a calm round,
    # and now=0 are recorded refusals, flag untouched.
    keeper = make_keeper()
    expect_booking_refusal(
        r, "stale_check", keeper, "vault-1",
        signed(twap_end=NOW - 7_200), False)
    bad_sig = signed(TRIGGER_LOW, twap_end=NOW - 60)
    bad_sig["signature"] = "00" * 64
    expect_booking_refusal(r, "bad_signature_check", keeper,
                           "vault-1", bad_sig, False)
    expect_booking_refusal(
        r, "stress_reading_calm", keeper, "vault-1",
        signed(twap_end=NOW - 120), False, stress_fired=True)
    expect_booking_refusal(
        r, "now_zero", keeper, "vault-1",
        signed(twap_end=NOW - 180), False, now=0)


# ----------------------------------------------------------------
# Malformed input: context, rounds, roll_fn
# ----------------------------------------------------------------

BAD_CONTEXT = [dict(now=float(NOW)), dict(now="now"),
               dict(now=True), dict(now=None), dict(now=-1),
               dict(now=[NOW]), dict(stress_fired=1),
               dict(stress_fired=0), dict(stress_fired=None),
               dict(stress_fired="yes"), dict(breaker_active=1),
               dict(breaker_active=None),
               dict(breaker_active="no")]


def check_malformed_context(r):
    # Every path refuses malformed context atomically: check,
    # due roll, due lapse, blocked and collision. (The due
    # pre-check paths journaled it verbatim before the fix.)
    setups = []
    setups.append(("check", lambda: make_keeper(),
                   signed(twap_end=NOW - 60)))
    setups.append(("due_roll",
                   lambda: (lambda k: (flagged_due(k), k)[1])(
                       make_keeper()),
                   signed(TRIGGER_LOW, twap_end=NOW - 120)))
    setups.append(("due_lapse",
                   lambda: (lambda k: (flagged_due(k), k)[1])(
                       make_keeper()),
                   signed(twap_end=NOW - 120)))
    setups.append(("blocked",
                   lambda: (lambda k: (flagged_due(k), k)[1])(
                       make_keeper()),
                   signed(40_000 * USD, twap_end=NOW - 120)))

    def collision_keeper():
        keeper = make_keeper()
        flagged_due(keeper)
        keeper.engine.open_vault(
            "vault-1#r1", currency="USD", mint_cents=MINT_CENTS,
            user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
            oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)
        return keeper
    setups.append(("collision", collision_keeper,
                   signed(TRIGGER_LOW, twap_end=NOW - 120)))
    for label, make, rnd in setups:
        for kw in BAD_CONTEXT:
            keeper = make()
            expect_raise(
                r, f"context_{label}",
                lambda k=keeper, x=rnd, w=kw: step(
                    k, "vault-1", copy.deepcopy(x), **w),
                keeper)


def check_malformed_rounds(r):
    # Non-object and non-JSON rounds raise atomically.
    for bad in ([1], "round", None, 5, True, 1.5,
                {"x": float("nan")}, {"x": float("inf")},
                {"x": object()}, {"x": {1, 2}}):
        keeper = make_keeper()
        expect_raise(r, "round_not_object",
                     lambda k=keeper, b=bad: step(k, "vault-1", b),
                     keeper)
        flagged_due(keeper)
        expect_raise(r, "round_not_object_due",
                     lambda k=keeper, b=bad: step(k, "vault-1", b),
                     keeper)
    # Tuple values and integer keys canonicalize to strict
    # JSON (measured): journaled in JSON form, reloadable.
    keeper = make_keeper()
    result = step(keeper, "vault-1", {"bogus": (1, 2)})
    r.check("round_canonicalized",
            result.action == "check_refused"
            and result.entry["round"] == {"bogus": [1, 2]},
            f"{result.entry['round']}")
    result = step(keeper, "vault-1", {3: "x"})
    r.check("round_int_key_canonicalized",
            result.action == "check_refused"
            and result.entry["round"] == {"3": "x"},
            f"{result.entry['round']}")
    # Mixed integer/string keys cannot canonicalize at all.
    expect_raise(r, "round_mixed_keys",
                 lambda: step(keeper, "vault-1",
                              {"bogus": 1, 3: "x"}),
                 keeper)
    loaded = autoroll.AutoRollKeeper.from_dict(
        copy.deepcopy(keeper.to_dict()))
    r.check("round_canonicalized_reloads",
            snapshot(loaded) == snapshot(keeper), "reload failed")
    r.refuse("round_canonicalized_measured")
    # Malformed fields inside an object round are judged by
    # the booking (recorded refusal), except a readable
    # non-positive price on the due path, which is outside
    # the CET range by construction and blocks pre-booking.
    mutations = [
        ("price_bool", "btc_usd_twap_cents", True, None),
        ("price_float", "btc_usd_twap_cents", float(TRIGGER_LOW),
         None),
        ("price_str", "btc_usd_twap_cents", "6300000", None),
        ("price_none", "btc_usd_twap_cents", None, None),
        ("signed_at_bool", "signed_at", True, TRIGGER_LOW),
        ("signed_at_str", "signed_at", "now", TRIGGER_LOW),
        ("signed_at_none", "signed_at", None, TRIGGER_LOW),
    ]
    for label, field, value, price_evidence in mutations:
        for due_before in (False, True):
            keeper = make_keeper()
            if due_before:
                flagged_due(keeper)
            rnd = signed(TRIGGER_LOW, twap_end=NOW - 120)
            rnd[field] = value
            expect_booking_refusal(
                r, f"malformed_{label}", keeper, "vault-1", rnd,
                due_before)
            entry = keeper.journal[-1]
            r.check(f"malformed_{label}_evidence",
                    entry["price_cents"] == price_evidence,
                    f"{label} due={due_before}: "
                    f"{entry['price_cents']}")
            loaded = autoroll.AutoRollKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))
            r.check(f"malformed_{label}_reloads",
                    snapshot(loaded) == snapshot(keeper), label)
    for label, value in (("price_zero", 0), ("price_negative", -5)):
        keeper = make_keeper()
        rnd = signed(TRIGGER_LOW, twap_end=NOW - 60)
        rnd["btc_usd_twap_cents"] = value
        expect_booking_refusal(r, f"malformed_{label}", keeper,
                               "vault-1", rnd, False)
        keeper = make_keeper()
        flagged_due(keeper)
        before = lengths(keeper)
        rnd = signed(TRIGGER_LOW, twap_end=NOW - 120)
        rnd["btc_usd_twap_cents"] = value
        result = step(keeper, "vault-1", rnd)
        after = lengths(keeper)
        r.check(f"malformed_{label}_due_blocked",
                result.action == "blocked_out_of_range"
                and result.due is True
                and after[1] == before[1]
                and result.price_cents == value,
                f"{label}: {result.action}")
        loaded = autoroll.AutoRollKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        r.check(f"malformed_{label}_reloads",
                snapshot(loaded) == snapshot(keeper), label)
    # An empty object is a recorded booking refusal both ways.
    keeper = make_keeper()
    expect_booking_refusal(r, "empty_round", keeper, "vault-1",
                           {}, False)
    flagged_due(keeper)
    expect_booking_refusal(r, "empty_round_due", keeper,
                           "vault-1", {}, True)


def check_roll_fn(r):
    calls = []

    def delegating(vault_id, successor_id, rnd, *, stress_fired,
                   breaker_active, now):
        calls.append((vault_id, successor_id))
        # The engine is reached through the keeper under test
        # via closure replacement below.
        booked = delegating.keeper.engine.roll(
            vault_id, successor_id, rnd,
            stress_fired=stress_fired,
            breaker_active=breaker_active, now=now)
        return autoroll.RollOutcome(
            booked.applied, booked.failures, booked.booking_seq,
            booked.journal_seq, booked.entry)

    keeper = make_keeper(roll_fn=delegating)
    delegating.keeper = keeper
    flagged_due(keeper)
    r.check("roll_fn_not_called_for_check", calls == [],
            f"{calls}")
    # Pre-check outcomes never reach roll_fn.
    step(keeper, "vault-1", signed(twap_end=NOW - 120))  # lapse
    flagged = step(keeper, "vault-1",
                   signed(TRIGGER_LOW, twap_end=NOW - 150))
    assert flagged.action == "due_flagged", flagged
    step(keeper, "vault-1", signed(40_000 * USD, twap_end=NOW - 180))
    r.check("roll_fn_not_called_for_prechecks", calls == [],
            f"{calls}")
    result = step(keeper, "vault-1",
                  signed(TRIGGER_LOW, twap_end=NOW - 240))
    r.check("roll_fn_rolls",
            result.action == "rolled"
            and calls == [("vault-1", "vault-1#r1")]
            and keeper.engine.supply_cents("USD") == MINT_CENTS,
            f"{result.action} {calls}")
    # The hook is live wiring, not stored state: plain load
    # restores engine.roll; load with roll_fn rebinds it.
    r.check("roll_fn_not_stored",
            set(keeper.to_dict())
            == {"version", "kind", "engine", "journal"},
            f"{sorted(keeper.to_dict())}")
    loaded = autoroll.AutoRollKeeper.from_dict(
        copy.deepcopy(keeper.to_dict()), roll_fn=delegating)
    delegating.keeper = loaded
    flagged = step(loaded, "vault-1#r1",
                   signed(44_100 * USD, twap_end=NOW - 300))
    result = step(loaded, "vault-1#r1",
                  signed(44_100 * USD, twap_end=NOW - 360))
    r.check("roll_fn_rebound_on_load",
            flagged.action == "due_flagged"
            and result.action == "rolled"
            and calls[-1] == ("vault-1#r1", "vault-1#r2"),
            f"{result.action} {calls}")
    # A booking refusal through roll_fn is recorded as
    # roll_refused with the flag still due.
    keeper = make_keeper(roll_fn=delegating)
    delegating.keeper = keeper
    flagged_due(keeper)
    expect_booking_refusal(
        r, "roll_fn_booking_refusal", keeper, "vault-1",
        signed(TRIGGER_LOW, twap_end=NOW - 120), True,
        breaker_active=True)
    # roll_fn raising AutoRollError propagates atomically.
    def raising(*args, **kwargs):
        raise autoroll.AutoRollError("caller error")
    keeper = make_keeper(roll_fn=raising)
    flagged_due(keeper)
    expect_raise(
        r, "roll_fn_raises",
        lambda: step(keeper, "vault-1",
                     signed(TRIGGER_LOW, twap_end=NOW - 120)),
        keeper)
    # Malformed outcomes raise AutoRollError atomically
    # (leaked AttributeError/TypeError/KeyError before fix).
    garbage = [
        lambda *a, **k: None,
        lambda *a, **k: "rolled",
        lambda *a, **k: autoroll.RollOutcome(
            True, (), 0, 0, None),
        lambda *a, **k: autoroll.RollOutcome(
            True, (), 0, 0, {}),
        lambda *a, **k: autoroll.RollOutcome(
            "yes", (), 0, 0, {}),
        lambda *a, **k: autoroll.RollOutcome(
            False, "nope", 0, None, None),
        lambda *a, **k: autoroll.RollOutcome(
            False, (), "0", None, None),
        lambda *a, **k: autoroll.RollOutcome(
            False, (), 0, 0, {"user_sats": 1}),
        lambda *a, **k: autoroll.RollOutcome(
            True, (), 0, None,
            {f: 0 for f in autoroll._AMOUNT_FIELDS}),
        lambda *a, **k: autoroll.RollOutcome(
            True, (), 0, 0,
            {f: -1 for f in autoroll._AMOUNT_FIELDS}),
        lambda *a, **k: autoroll.RollOutcome(
            True, (), 0, 0,
            {f: 1.5 for f in autoroll._AMOUNT_FIELDS}),
    ]
    for fn in garbage:
        keeper = make_keeper(roll_fn=fn)
        flagged_due(keeper)
        expect_raise(
            r, "roll_fn_garbage_outcome",
            lambda k=keeper: step(
                k, "vault-1", signed(TRIGGER_LOW, twap_end=NOW - 120)),
            keeper)


# ----------------------------------------------------------------
# Journal: round-trip, rechained forgeries, truncation
# ----------------------------------------------------------------

def exercised_keeper():
    keeper = make_keeper()
    step(keeper, "vault-1", signed(twap_end=NOW - 60))
    flagged_due(keeper)
    step(keeper, "vault-1", signed(TRIGGER_LOW, twap_end=NOW - 120),
         breaker_active=True)                      # roll_refused
    step(keeper, "vault-1", signed(40_000 * USD, twap_end=NOW - 180))
    step(keeper, "vault-1", signed(twap_end=NOW - 240))  # lapsed
    step(keeper, "vault-1", signed(TRIGGER_LOW, twap_end=NOW - 300),
         breaker_active=True)                      # check_refused
    flagged = step(keeper, "vault-1",
                   signed(TRIGGER_LOW, twap_end=NOW - 360))
    assert flagged.action == "due_flagged", flagged
    rolled = step(keeper, "vault-1",
                  signed(TRIGGER_LOW, twap_end=NOW - 420))
    assert rolled.action == "rolled", rolled
    keeper.unwatch("vault-1#r1")
    return keeper


def rechain(data):
    prev = autoroll.GENESIS_PREV_HASH
    for entry in data["journal"]:
        entry["prev_hash"] = prev
        entry["entry_hash"] = autoroll._entry_hash(entry)
        prev = entry["entry_hash"]
    return data


def expect_load_refusal(r, kind, data):
    try:
        autoroll.AutoRollKeeper.from_dict(data)
    except autoroll.AutoRollError:
        r.refuse(kind)
        return True
    except Exception as exc:
        r.check(kind + "_raises_autoroll_error", False,
                f"{kind} raised {type(exc).__name__}: {exc}")
        return False
    r.check(kind + "_refused", False, f"{kind} loaded")
    return False


def mutated_value(value):
    """A forged value: equal-valued type flip where one
    exists (the strictness the loader must catch), else a
    plain change."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return float(value)
    if isinstance(value, float):
        return value + 0.5
    if isinstance(value, str):
        return value + "x"
    if value is None:
        return 0
    if isinstance(value, list):
        return value + ["forged"]
    if isinstance(value, dict):
        forged = copy.deepcopy(value)
        forged["forged_field"] = 1
        return forged
    raise AssertionError(type(value))


def check_journal(r):
    keeper = exercised_keeper()
    kinds = [e["kind"] if e["kind"] != "step" else e["action"]
             for e in keeper.journal]
    r.check("journal_exercised_actions",
            kinds == ["watch", "checked_not_due", "due_flagged",
                      "roll_refused", "blocked_out_of_range",
                      "due_lapsed", "check_refused",
                      "due_flagged", "rolled", "unwatch"],
            f"{kinds}")
    loaded = autoroll.AutoRollKeeper.from_dict(
        copy.deepcopy(keeper.to_dict()))
    r.check("journal_round_trip",
            snapshot(loaded) == snapshot(keeper)
            and loaded.watched() == keeper.watched(),
            "exercised keeper does not reload identically")
    # Single-field forgeries, rechained, are refused --
    # including equal-valued type flips. Every field of the
    # watch, rolled and unwatch entries of a small keeper,
    # and the load-bearing fields of every exercised step
    # entry (each load re-judges the whole engine, so the
    # grid is representative rather than exhaustive here;
    # the exercised round-trip above covers the full shape).
    small = make_keeper()
    flagged_due(small)
    step(small, "vault-1", signed(TRIGGER_LOW, twap_end=NOW - 120))
    small.unwatch("vault-1#r1")
    for index, entry in enumerate(small.journal):
        if entry["kind"] == "step" \
                and entry["action"] != "rolled":
            continue
        for field, value in entry.items():
            if field in ("prev_hash", "entry_hash"):
                continue  # rechain rewrites these; tested below
            data = copy.deepcopy(small.to_dict())
            data["journal"][index][field] = mutated_value(value)
            expect_load_refusal(
                r, f"journal_forged_{entry['kind']}_{field}",
                rechain(data))
    key_fields = ("action", "due_before", "due_after",
                  "booking_seq", "engine_journal_seq",
                  "price_cents", "successor_vault_id",
                  "generation_after", "watched_vault_id_after",
                  "failures", "round", "now", "stress_fired")
    for index, entry in enumerate(keeper.journal):
        if entry["kind"] != "step":
            continue
        for field in key_fields:
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = mutated_value(
                entry[field])
            expect_load_refusal(
                r, f"journal_forged_step_{field}", rechain(data))
    # Missing and extra fields, rechained.
    for index, entry in enumerate(small.journal):
        for field in ("kind", "seq"):
            data = copy.deepcopy(small.to_dict())
            del data["journal"][index][field]
            expect_load_refusal(r, "journal_missing_field",
                                rechain(data))
        data = copy.deepcopy(small.to_dict())
        data["journal"][index]["extra_field"] = 1
        expect_load_refusal(r, "journal_extra_field", rechain(data))
    rolled_index = next(
        i for i, e in enumerate(small.journal)
        if e["kind"] == "step" and e["action"] == "rolled")
    for field in ("action", "user_sats", "hp_top_up_sats",
                  "new_total_sats", "round_hash"):
        data = copy.deepcopy(small.to_dict())
        del data["journal"][rolled_index][field]
        expect_load_refusal(r, "journal_missing_field",
                            rechain(data))
    # Hash chain tampering without rechaining.
    for index in (0, len(keeper.journal) // 2,
                  len(keeper.journal) - 1):
        for field in ("prev_hash", "entry_hash", "seq"):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = mutated_value(
                data["journal"][index][field])
            expect_load_refusal(r, "journal_chain_tamper", data)
    # Reordering and duplicating entries, rechained.
    data = copy.deepcopy(keeper.to_dict())
    data["journal"][1], data["journal"][2] = \
        data["journal"][2], data["journal"][1]
    for i, entry in enumerate(data["journal"]):
        entry["seq"] = i
    expect_load_refusal(r, "journal_reordered", rechain(data))
    data = copy.deepcopy(keeper.to_dict())
    duplicate = copy.deepcopy(data["journal"][-1])
    duplicate["seq"] = len(data["journal"])
    data["journal"].append(duplicate)
    expect_load_refusal(r, "journal_duplicated_unwatch",
                        rechain(data))
    # Top-level shape strictness.
    base = keeper.to_dict()
    for label, mutate in (
            ("version_float", lambda d: d.update(version=1.0)),
            ("version_bool", lambda d: d.update(version=True)),
            ("version_str", lambda d: d.update(version="1")),
            ("version_two", lambda d: d.update(version=2)),
            ("kind_other", lambda d: d.update(kind="other")),
            ("extra_key", lambda d: d.update(extra=1)),
            ("missing_journal", lambda d: d.pop("journal")),
            ("missing_engine", lambda d: d.pop("engine")),
            ("journal_not_list", lambda d: d.update(journal={})),
            ("journal_entry_not_object",
             lambda d: d.update(journal=[5])),
            ("engine_not_object", lambda d: d.update(engine=5))):
        data = copy.deepcopy(base)
        mutate(data)
        expect_load_refusal(r, "journal_top_" + label, data)
    for bad in (None, [], "keeper", 5):
        expect_load_refusal(r, "journal_top_not_object", bad)
    # A truncated journal loads (measured): it is shaped like
    # engine activity that bypassed the keeper. The stranded
    # watch cannot step and unwatch removes it.
    keeper = make_keeper()
    flagged_due(keeper)
    step(keeper, "vault-1", signed(TRIGGER_LOW, twap_end=NOW - 120))
    data = copy.deepcopy(keeper.to_dict())
    data["journal"] = data["journal"][:-1]
    loaded = autoroll.AutoRollKeeper.from_dict(data)
    r.check("journal_truncated_loads_measured",
            loaded.watched() == {"vault-1": {
                "root_id": "vault-1", "generation": 0,
                "due": True}},
            f"{loaded.watched()}")
    expect_raise(r, "journal_truncated_stranded",
                 lambda: step(loaded, "vault-1",
                              signed(twap_end=NOW - 180)),
                 loaded)
    entry = loaded.unwatch("vault-1")
    r.check("journal_truncated_unwatch",
            entry["vault_status"] == "rolled"
            and loaded.watched() == {},
            f"{entry}")
    r.refuse("journal_truncated_measured")


# ----------------------------------------------------------------
# Mixed sequence: several lineages interleaved
# ----------------------------------------------------------------

def check_mixed_sequence(r):
    eng = engine.Engine()
    keeper = autoroll.AutoRollKeeper(eng)
    specs = [("alpha", "USD", 10_000), ("beta", "EUR", 25_000),
             ("gamma", "USD", 5_000)]
    for i, (vault_id, currency, mint) in enumerate(specs):
        eng.open_vault(vault_id, currency=currency,
                       mint_cents=mint, user_pubkey=USER_KEY,
                       hp_pubkey=HP_KEY,
                       oracle_set_id=ORACLE_SET_ID,
                       tier_pubkeys=TIER_PUBKEYS)
        minted = eng.mint(vault_id,
                          signed(twap_end=NOW - 300 - 30 * i),
                          stress_fired=False,
                          breaker_active=False, now=NOW)
        assert minted.applied, minted.failures
        keeper.watch(vault_id)

    def invariants(label):
        r.check("mixed_supply",
                eng.supply_cents("USD") == 15_000
                and eng.supply_cents("EUR") == 25_000,
                label)
        journal = keeper.journal
        r.check("mixed_journal_chain",
                all(e["seq"] == i for i, e in enumerate(journal))
                and all(journal[i]["prev_hash"]
                        == journal[i - 1]["entry_hash"]
                        for i in range(1, len(journal))),
                label)
        for vault_id, lineage in keeper.watched().items():
            vault = eng.vault(vault_id)
            r.check("mixed_watched_open",
                    vault is not None
                    and vault["status"] == "open"
                    and lineage["generation"] >= 0
                    and isinstance(lineage["due"], bool),
                    f"{label} {vault_id}")
        loaded = autoroll.AutoRollKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        r.check("mixed_round_trip",
                snapshot(loaded) == snapshot(keeper)
                and loaded.watched() == keeper.watched(),
                label)

    invariants("genesis")
    step(keeper, "alpha", signed(TRIGGER_LOW, twap_end=NOW - 60))
    step(keeper, "gamma", signed(twap_end=NOW - 60))
    invariants("alpha flagged")
    step(keeper, "alpha", signed(TRIGGER_LOW, twap_end=NOW - 120))
    step(keeper, "beta",
         signed(twap_end=MATURITY, now=MATURITY,
                ecb_date="2026-12-17"),
         now=MATURITY)
    invariants("alpha rolled, beta flagged")
    step(keeper, "beta",
         signed(twap_end=MATURITY, now=MATURITY + 60,
                ecb_date="2026-12-17"),
         now=MATURITY + 60)
    step(keeper, "gamma", signed(TRIGGER_HIGH, twap_end=NOW - 120))
    invariants("beta rolled, gamma flagged")
    step(keeper, "gamma", signed(twap_end=NOW - 180))  # lapse
    step(keeper, "alpha#r1", signed(44_100 * USD, twap_end=NOW - 180))
    invariants("gamma lapsed, alpha gen1 flagged")
    step(keeper, "alpha#r1", signed(44_100 * USD, twap_end=NOW - 240))
    keeper.unwatch("gamma")
    invariants("alpha gen2, gamma unwatched")
    r.check("mixed_final_watched",
            keeper.watched() == {
                "alpha#r2": {"root_id": "alpha", "generation": 2,
                             "due": False},
                "beta#r1": {"root_id": "beta", "generation": 1,
                            "due": False}},
            f"{keeper.watched()}")


def run_all():
    r = Results()
    check_constants(r)
    check_constructor(r)
    check_watch_refusals(r)
    check_unwatch(r)
    check_trigger_grid(r)
    check_maturity_grid(r)
    check_roll_grid(r)
    check_lapse(r)
    check_blocked_and_collision(r)
    check_booking_refusals(r)
    check_malformed_context(r)
    check_malformed_rounds(r)
    check_roll_fn(r)
    check_journal(r)
    check_mixed_sequence(r)
    return r


def _fmt(frac):
    return f"{float(frac):.6g} (exact {frac})"


def main():
    r = run_all()
    total = sum(r.counts.values())
    print("SFD auto-roll keeper property verification "
          "(oracle: whitepaper sections 3.2/9 trigger and "
          "maturity and the autoroll header state machine as "
          "spec relations -- exact trigger/CET fractions, "
          "conservation identities, collateral floor bounds, "
          "exact boundary flips, refusal atomicity and "
          "classification, journal replay; no autoroll "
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
          "balances are ledger numbers in one process, no CET "
          "is completed and no transaction is built; booking "
          "is keeper policy, not an L1 lock; the WP6 on-chain "
          "roll remains the Phase 1 path; liveness, cadence "
          "and any keeper reward are the caller's, not "
          "invented here.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
