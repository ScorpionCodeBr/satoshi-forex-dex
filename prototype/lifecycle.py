# SFD Phase 1 lifecycle driver core (PHASE1_PLAN.md WP4, first slice).
#
# Append-only JSONL ledger + vault state machine for the SATUSD,
# SATEUR and (Phase 2, 2026-12-17) SATBRL prototype vaults. The
# integer math mirrors the Rust crate
# (prototype/sfd-vault/src/terms.rs and cet.rs) exactly: collateral is
# floor(mint * 1e8 / P0), settlement is round-half-up clamped to the
# vault total, and the payout that a DLC would enforce is the nearest
# CET on the 301-step, 0.5% grid over [0.5x, 2.0x] of P0 -- not the
# exact-price split. Both are recorded so the grid deviation is
# visible in the audit trail, never hidden.
#
# Honest scope: this slice is offline / dry-run only. It builds no
# transaction, signs nothing, and broadcasts nothing; funding and
# settlement on Signet are WP5 and remain gated on faucet coins.
# Every ledger entry therefore records mode="dry-run" and null
# transaction ids. A settle or roll is accepted only against a
# signed oracle round that passes oracle.verify_round (signature,
# freshness, source minimums, cross-divergence halt, derived
# BTC/EUR recomputation); a halted or forged round settles nothing.
# A mint may likewise be bound to a verified round: then P0 must
# equal the attested price for the currency exactly, and the entry
# records p0_source="oracle-attestation". A mint without a round is
# an operator-asserted dry-run fixture and is labelled as such
# (p0_source="operator-asserted-fixture") -- it can never pass for
# an attested mint in the audit trail. The CLI refuses an
# unlabelled operator P0 (see cli.py --operator-p0).
#
# Fees (whitepaper section 4.1, simulate.py MINT_FEE/REDEEM_FEE):
# mint and redeem each cost 0.10% (10 bps). The ledger records the
# fee in satoshis next to every mint and settlement, plus the user
# net after the redeem fee, so the cost is visible before any
# signing. The CET payout itself is unchanged -- it is the split a
# DLC would enforce on chain; the fee is a separate leg. Who
# receives the fee (LP/HP split) is a Phase 2 decision and is not
# allocated here. A roll does not re-charge redeem+mint fees
# (DECISIONS.md section 5: the Phase 2 protocol roll fee is
# 1 bp, charged by the insurance keeper, not here): a roll
# records both legs' would-be fees, but its top-up math uses
# the gross CET shares, matching the WP6 figure.
#
# Party keys are validated at mint: each must be a real compressed
# secp256k1 point (prefix 0x02/0x03, x < p, x^3+7 a quadratic
# residue) and the two must differ. A garbage 33-byte string would
# record an open vault no MuSig2 aggregate can ever be built for,
# and user == HP collapses the 2-of-2 into one party holding both
# shares -- that party could spend the vault alone, hedge or not.
# status() flags pre-guard/hand-edited mints that break either rule.
#
# The ledger holds no private keys and rejects entries that try to
# carry secret material. Each entry is hash-chained to its
# predecessor, so tampering with history is detectable on load, and
# vault states are reconstructed purely by replaying the ledger
# (the WP4 acceptance criterion for the ledger half). The hash
# chain alone does not make a mint record true, though: an edit
# that recomputes the chain (collateral/total inflated 10x, say)
# replays cleanly and settlement would pay out of the inflated
# total. Every mint record is therefore re-derived on replay --
# vault id, collateral, total, maturity, and the recorded mint
# fee must recompute exactly from currency/P0/mint/keys/created_at
# (legacy entries are judged on the fields they carry) -- and
# status() flags mismatches as mint_record_mismatch_vaults while
# settle/roll/cross-check refuse a mismatched vault. The same held
# for the close record itself: rewriting a settlement's payouts
# (user 222,222 / HP 0 on the prototype SATUSD vault) and
# recomputing the chain replayed cleanly, cross-check still
# passed, and a second hand-appended close silently overwrote the
# first in replay. Every settle/roll record therefore re-derives
# too -- currency, CET step/price/payouts, exact split, grid
# deviation and recorded redeem fee from the mint terms and the
# attested price, signer equal to the oracle key pinned before
# the close, no second close, no close of an unminted vault, and
# for a roll the new P0/collateral/top-up/excess figures plus a
# successor mint that matches them. status() flags mismatches as
# close_record_mismatch_vaults; cross-check refuses them and a
# successor vault of a mismatched roll cannot close. The pin
# record itself was the remaining trusted record: pinned_oracle_
# pubkey returned the LAST pin entry, so a hand-appended second
# pin-oracle (chain recomputed) silently replaced the trust root
# and an attacker's attested mint and settle were accepted, the
# settle flagged only afterwards because the close check read the
# first pin. A mint's provenance was likewise trusted: relabelling
# an operator fixture "oracle-attestation" and inventing a funding
# txid replayed clean. Now the first pin is the pin, any second or
# malformed pin record flags oracle_pin_mismatch_entries and every
# transition refuses while one exists, and mint provenance
# re-derives (exact p0_source shape, signer the pin in force
# before the mint, a roll successor named by the roll that opened
# it, dry-run mode, no funding txid claimed). Records of a kind
# no writer emits were the last invisible shape: a hand-appended
# {"kind": "transfer", "mode": "live", ...} replayed with no
# status flag at all, and a settle whose settlement was a string
# crashed status() instead of flagging. Unknown kinds now flag
# unknown_record_entries, every transition refuses while one
# exists, and status() flags malformed shapes instead of
# crashing on them. Extra fields on a known kind were the same
# hole one level in: a hand-edited mint carrying "beneficiary",
# "live_payout_address" -- or even "private_key", which append()
# refuses but a chain-recomputing hand edit bypasses -- replayed
# with no flag, an unaudited claim (or secret) sitting in the
# audit trail. Every record must now carry exactly the fields
# its writer emits (legacy fee fields may be absent, never
# extra ones, settlement sub-record included); anything else
# flags unaudited_field_entries and every transition refuses.
# Why a vault may roll was the remaining unchecked premise: the
# whitepaper rolls every 7 days with an early roll at +-30% from
# P0 (sections 3.2/9), but roll() accepted any attested price at
# any time -- a +1% roll one day after minting reopened the vault
# at a fresh P0 with a fresh 7-day maturity, fee legs recorded
# but (the open Phase 2 question) uncharged, and its successor
# could even be backdated before the attestation that priced it,
# all replaying with no flag. A roll is now due only at the
# +-30% trigger or at/after maturity, the successor cannot
# predate the attestation, and close re-derivation judges both.
# Settle stays anytime: it is the redeem exit, always available
# (section 4.1), and charges the recorded redeem fee.
#
# Stored types are part of the record shape, and caller types
# are part of every transition's premise (Phase 3 preparation,
# eleventh part, scripts/verify_lifecycle_properties.py): a
# rechained mint/close whose collateral, payout, fee or step
# field was flipped to an equal-valued float (111111.0 for
# 111111) or bool replayed with no flag, because re-derivation
# compared with ==; a seq of 1.0 or true passed the chain
# check the same way; an uppercase party-key hex replayed
# clean although no writer emits it; and the direct API
# accepted float/bool/string terms -- mint(p0_cents=9000000.0)
# journaled a record its own replay then flagged, a caller-
# asserted p0_source or rolled_from did the same -- while
# other malformed inputs leaked TypeError/AttributeError/
# OverflowError instead of LifecycleError, and status()
# crashed on unhashable kind/vault_id shapes instead of
# flagging them. Every integer field now re-derives
# type-strictly, party-key hex must be the writer's canonical
# lowercase, seq must be a plain int, and every public entry
# point validates its caller's types before journaling
# anything: the writer never emits a record its own replay
# flags, and a malformed call refuses atomically.
#
# SATBRL (Phase 2, WHITEPAPER.md section 3.5): CURRENCIES carries
# BRL (tag 0x42, terms.rs Currency::Brl), and a BRL transition
# prices off the verified round's brl_leg through
# brl_leg.select_price_cents, never mixing the two section 3.5
# prices: an attested mint's P0 must equal the live BTC/BRL spot
# median (mint executes at a live quote), while settle and roll
# bind to the PTAX-derived settlement price (PTAX fixes what is
# owed; a roll's successor reopens at that fix, the engine.py
# precedent). A BRL mint/settle/roll against a round with no
# brl_leg, or a malformed leg, refuses with a named
# LifecycleError before anything is journaled -- never a fallback
# to the USD/EUR price. verify_round already judges a present
# leg field by field; the refusal here covers the leg-less round,
# which is a valid Phase 1 shape for USD/EUR and no price at all
# for BRL. An operator-asserted fixture mint stays available for
# BRL under the same label as USD/EUR. The settlement record
# shape is unchanged (attested_price_cents carries the selected
# price; the PTAX sides/date stay in the round, which the ledger
# does not store -- the same limit USD/EUR closes already carry).
# cross_check stays the WP6 USD/EUR check explicitly and ignores
# BRL closes. The leg binds to the exact midpoint of the PTAX
# buy/sell sides (DECISIONS.md section 20; a legacy
# single-micro leg refuses before journaling). Honest limits:
# no live PTAX/spot feed (inputs are caller-supplied), no
# Signet SATBRL vault, and this ledger is still dry-run only.
#
# Leverage classes (DECISIONS.md section 21, B10): C =
# floor(mint * 1e8 / P0) is always the USER side (the legacy
# collateral_sats_per_side field keeps that meaning). "2x" is the
# original equal-sides vault (HP locks C, total 2C, floor 0.5x
# P0) and its grid, vault id and journal values are unchanged
# bit for bit, double bps rounding included. "1.5x" locks the HP
# at 200% of notional (HP 2C, total 3C) so the floor drops to
# P0/3 (-66.7%): MORE cushion than 2x, never less. Its 301 CETs
# are price_i = round_half_up(P0*(60+i)/180), i=0..300 (P0/3,
# the peg at i=120, 2*P0 at i=300), with price_bps =
# round_half_up((60+i)*500/9); the exact rational step is used
# for the price, never the rounded bps. Below-floor for 1.5x is
# p1 strictly below the step-0 CET price itself, not below the
# rational P0/3, so cent rounding can never make a price both
# gap-settleable and CET-settleable (2x keeps its legacy
# 2*p1 < P0 rule). The 1.5x vault id inserts byte 0x15 after
# the currency tag; the 2x hash preimage is the legacy one. A
# mint record may carry leverage_class (absent = legacy 2x);
# replay re-derives total, vault id, CET and roll top-ups
# against the recorded class, and a roll successor keeps the
# class. Fees stay on C (notional) in both classes.
#
# Geometric grid v2 (DECISIONS.md section 39, wired): grid_version
# 1 is the legacy linear grid above, bit for bit, double bps
# rounding included, and stays every default, so a legacy vault, a
# legacy journal and every pre-v2 caller keep settling on exactly
# the rows they signed. Grid version 2 is an explicit, versioned
# choice: the same 301 grid CETs plus tails 301/302, the same
# boundary cents and an exact peg, steps at a constant ratio from
# the pinned ppm table (oracle/grid_v2.py, hash-locked; no float
# decides a settlement), selected on the pinned table's exact
# midpoints -- never the legacy double bps rounding that shifted
# the wired 2x worst from an exact 50.0 to 50.4 bp. A v2 vault id
# inserts byte 0x02 after the currency (and any 0x15 class) byte;
# a mint record may carry grid_version (absent = legacy v1, and v1
# is never written explicitly), replay re-derives the id and every
# close against the recorded version, and a roll successor keeps
# it. The tails, fees and gap rule are version-independent: the
# boundary cents are the v1 cents in both versions, so tail 301/302
# continue the same edges. Measured wired, every US$ 1, in
# tests/test_grid_v2.py.
#
# Signet only. No mainnet, no token, no real funds.

import bisect
import copy
import functools
import errno
import fcntl
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import brl_leg  # noqa: E402
import grid_v2  # noqa: E402
import oracle  # noqa: E402

SATS_PER_BTC = 100_000_000
CET_COUNT = 301
# Enumerated tail outcomes, steps 301/302 (shared spec with the
# Rust crate). The grid alone left every price outside the band
# with NO CET on L1, only the refund (each side's own
# collateral): at 2x the user fell from the whole vault at
# -50.0% to half of it at -50.1%, a ~50-point cliff, mirrored
# above the cap (a refund at +100.1% hands the user ~200% of
# face). The DLC event here is enumerated-outcome -- the
# outcome message binds (vault_id, step, price_bps, user_sats,
# hp_sats) and the oracle reveals the secret for exactly one
# outcome -- so the fix is two more announced outcomes, not a
# new mechanism: 301 = price strictly below the step-0 price
# (whole vault to the user, HP 0), 302 = price strictly above
# the step-300 price (exactly the cap split). Their price_bps
# are sentinels, never prices: 0 (unbounded below) and
# 4294967295 (u32 max, unbounded above). Their price_cents is
# the boundary price they continue (step 0 / step 300), so a
# journaled tail names the edge it crossed, not an invented
# price. CET_COUNT stays the GRID count (301); OUTCOME_COUNT
# is the announced outcome count (303).
TAIL_BELOW_FLOOR_STEP = 301
TAIL_ABOVE_CAP_STEP = 302
TAIL_OUTCOMES = 2
OUTCOME_COUNT = CET_COUNT + TAIL_OUTCOMES
TAIL_BELOW_PRICE_BPS = 0
TAIL_ABOVE_PRICE_BPS = 4_294_967_295  # u32 max sentinel
CET_STEP_BPS = 50
RANGE_MIN_BPS = 5_000
MATURITY_SECONDS = 604_800
ROLL_TRIGGER_BPS = 3_000  # +-30% early roll, whitepaper sections 3.2/9
MINT_FEE_BPS = 10    # 0.10%, whitepaper section 4.1 / simulate.py
REDEEM_FEE_BPS = 10  # 0.10%, taken on the BTC leg (simulate.py)
CROSS_TOLERANCE_BPS = 50  # 0.5%, whitepaper section 5 / WP6 pass bar
CURRENCIES = {"USD": 0x55, "EUR": 0x45, "BRL": 0x42}  # tags, terms.rs
# DECISIONS.md section 21 classes: HP lock as a multiple of the
# user side C (2x: HP = C; 1.5x: HP = 2C, 200% of notional).
LEVERAGE_CLASSES = ("2x", "1.5x")
HP_LOCK_MULTIPLE = {"2x": 1, "1.5x": 2}
_LEVERAGE_CLASS_TAG = {"1.5x": 0x15}  # 2x: no byte (legacy id)
KNOWN_KINDS = {"pin-oracle", "mint", "settle", "roll"}
_CHAIN_FIELDS = {"seq", "prev_hash", "entry_hash"}
# Exact field shape per kind, as the writers below emit them.
# The fee fields are legacy-optional (entries predating fee
# accounting are judged on the fields they carry); every other
# field is required, and no extra field is ever audited.
_RECORD_FIELDS = {
    "pin-oracle": ({"kind", "mode", "oracle_pubkey"}, set()),
    "mint": ({"kind", "mode", "vault_id", "currency", "p0_cents",
              "p0_source", "oracle_signed_at", "oracle_pubkey",
              "mint_cents", "collateral_sats_per_side", "total_sats",
              "user_pubkey", "hp_pubkey", "created_at", "maturity",
              "rolled_from", "funding_txid"},
             {"mint_fee_bps", "mint_fee_sats", "leverage_class",
              "grid_version"}),
    "settle": ({"kind", "mode", "vault_id", "currency",
                "settlement"}, set()),
    "roll": ({"kind", "mode", "vault_id", "currency", "settlement",
              "new_vault_id", "new_p0_cents",
              "new_collateral_sats_per_side", "hp_top_up_sats",
              "hp_excess_sats", "user_top_up_sats",
              "user_excess_sats"}, set()),
}
_SETTLEMENT_FIELDS = (
    {"attested_price_cents", "oracle_signed_at", "oracle_pubkey",
     "eur_usd_micro", "cross_divergence_bps", "cet_step",
     "cet_price_cents", "user_sats", "hp_sats", "exact_user_sats",
     "exact_hp_sats", "grid_deviation_sats", "settlement_txid"},
    {"redeem_fee_bps", "redeem_fee_sats", "user_net_sats"})
_FORBIDDEN_KEYS = {"secret", "secret_hex", "private_key", "privkey", "seed"}
_SECP256K1_P = \
    0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F


class LifecycleError(ValueError):
    """A lifecycle transition the ledger must refuse."""


def _is_int(value):
    """Plain int only: bool is not an amount, and 1.0 is not
    the writer's shape for 1 (see header)."""
    return type(value) is int


def _require_int(name, value, minimum=None, maximum=None):
    if not _is_int(value) \
            or (minimum is not None and value < minimum) \
            or (maximum is not None and value > maximum):
        raise LifecycleError(
            f"{name} must be an integer"
            + (f" >= {minimum}" if minimum is not None else "")
            + (f" <= {maximum}" if maximum is not None else "")
            + f", got {value!r}")
    return value


def _is_bytes(value):
    return isinstance(value, (bytes, bytearray))


def _strict_int_eq(value, expected):
    """Type-strict equality for stored integer fields: an
    equal-valued float or bool is a forgery, not the
    writer's shape."""
    return _is_int(value) and value == expected


def strict_json_loads(text, what="JSON"):
    """Parse JSON the way an audit trail needs it parsed.

    Python's default parser is last-wins on duplicate object names
    and accepts the non-JSON constants NaN/Infinity/-Infinity.
    RFC 8259 section 4 says names SHOULD be unique and behaviour
    with duplicates is unpredictable -- other readers keep the
    first pair or all of them. For a hash-chained ledger that
    means the file bytes do not determine one record: a line
    carrying ``"kind": "transfer"`` before ``"kind": "mint"``
    loaded here as a mint with no flag (reproduced), while a
    first-wins reader audits a transfer. Duplicate names at any
    depth and non-JSON constants are therefore refused, and a
    malformed text is a LifecycleError, not a raw decode error.
    """
    def no_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise LifecycleError(
                    f"{what} carries duplicate key {key!r}; refusing "
                    "an ambiguous record")
            obj[key] = value
        return obj

    def no_constants(name):
        raise LifecycleError(
            f"{what} carries non-JSON constant {name}; refusing")

    try:
        return json.loads(text, object_pairs_hook=no_duplicates,
                          parse_constant=no_constants)
    except LifecycleError:
        raise
    except (ValueError, TypeError, RecursionError) as exc:
        raise LifecycleError(f"{what} is not valid JSON: {exc}") from exc


# --- Integer vault math (mirror of sfd-vault terms.rs / cet.rs) -----

def collateral_sats(p0_cents, mint_cents):
    _require_int("entry price", p0_cents, 1)
    _require_int("mint", mint_cents, 1)
    return mint_cents * SATS_PER_BTC // p0_cents


def settle_sats(total_sats, mint_cents, p1_cents):
    """Exact-price split: round-half-up user share, clamped."""
    _require_int("vault total", total_sats, 0)
    _require_int("mint", mint_cents, 1)
    _require_int("settlement price", p1_cents, 1)
    num = mint_cents * SATS_PER_BTC
    user = (2 * num + p1_cents) // (2 * p1_cents)
    user = min(user, total_sats)
    return user, total_sats - user


def require_leverage_class(leverage_class):
    if leverage_class not in LEVERAGE_CLASSES:
        raise LifecycleError(
            f"unknown leverage class {leverage_class!r} "
            f"(one of {LEVERAGE_CLASSES})")
    return leverage_class


def require_grid_version(grid_version):
    """1 (legacy linear) or 2 (geometric, DECISIONS.md section
    39), plain int only: True is not version 1 and "2" is not a
    version at all, so a hand-edited record fails closed here
    instead of settling on a grid nobody signed."""
    try:
        return grid_v2.require_grid_version(grid_version)
    except ValueError as exc:
        raise LifecycleError(str(exc)) from exc


def _round_half_up(numerator, denominator):
    return (2 * numerator + denominator) // (2 * denominator)


def hp_collateral_sats(collateral_sats_per_side,
                       leverage_class="2x"):
    """The HP side for user side C: C at 2x, 2C at 1.5x."""
    _require_int("collateral per side", collateral_sats_per_side, 0)
    return (HP_LOCK_MULTIPLE[require_leverage_class(leverage_class)]
            * collateral_sats_per_side)


def total_collateral_sats(collateral_sats_per_side,
                          leverage_class="2x"):
    """Vault total for user side C: 2C at 2x, 3C at 1.5x."""
    return (collateral_sats_per_side
            + hp_collateral_sats(collateral_sats_per_side,
                                 leverage_class))


def cet_price_bps(step, leverage_class="2x", grid_version=1):
    """The step's price_bps label (the DLC outcome message field).

    2x is the legacy 5000 + 50*step. 1.5x steps are 1/180 of P0
    apart, which is not a whole number of bps, so the label is
    round_half_up((60+step)*500/9) -- a label only: the CET
    price itself always comes from the exact rational step.
    Tails carry the class-independent sentinels 0 (301,
    unbounded below) and 4294967295 (302, u32 max, unbounded
    above): neither is a price, and no grid step can collide
    with either."""
    _require_int("CET step", step)
    if not 0 <= step < OUTCOME_COUNT:
        raise LifecycleError(
            f"CET step {step} outside 0..{OUTCOME_COUNT - 1}")
    require_leverage_class(leverage_class)
    require_grid_version(grid_version)
    if step == TAIL_BELOW_FLOOR_STEP:
        return TAIL_BELOW_PRICE_BPS
    if step == TAIL_ABOVE_CAP_STEP:
        return TAIL_ABOVE_PRICE_BPS
    if grid_version == 2:
        # round_half_up(ppm/100), a label only (grid_v2.py),
        # distinct for all 301 steps in both classes.
        return grid_v2.price_bps_label(step, leverage_class)
    if leverage_class == "2x":
        return RANGE_MIN_BPS + step * CET_STEP_BPS
    return _round_half_up((60 + step) * 500, 9)


def is_tail_step(step):
    """True iff step is an enumerated tail outcome (301/302)."""
    return type(step) is int and step in (TAIL_BELOW_FLOOR_STEP,
                                          TAIL_ABOVE_CAP_STEP)


def cet_step_price_cents(p0_cents, step, leverage_class="2x",
                         grid_version=1):
    """A grid step's exact price; a tail's BOUNDARY price (301:
    the step-0 price, 302: the step-300 price) -- a tail has no
    price of its own, and deriving one from its sentinel bps
    would invent 0 or an astronomical cent figure."""
    _require_int("entry price", p0_cents, 1)
    require_grid_version(grid_version)
    if is_tail_step(step):
        require_leverage_class(leverage_class)
        return cet_step_price_cents(
            p0_cents,
            0 if step == TAIL_BELOW_FLOOR_STEP else CET_COUNT - 1,
            leverage_class, grid_version)
    price_bps = cet_price_bps(step, leverage_class, grid_version)
    if grid_version == 2:
        return _grid_v2_price_cents(p0_cents, step, leverage_class)
    if leverage_class == "2x":
        return (p0_cents * price_bps + 5_000) // 10_000
    return _round_half_up(p0_cents * (60 + step), 180)


def _grid_v2_price_cents(p0_cents, step, leverage_class):
    """One v2 step's cents: round_half_up(P0 * ppm / 1e6) from
    the pinned table, except the endpoints, which are the v1
    boundary cents exactly -- the 1.5x step-0 ppm 333,333 is a
    label-grade rounding of a third and deriving the floor cent
    from it would move the gap edge by cents at large P0, and the
    tails must continue the same edges in both versions. The peg
    ppm is 1,000,000, so the peg cent is P0 exactly."""
    if step in (0, CET_COUNT - 1):
        return cet_step_price_cents(p0_cents, step, leverage_class, 1)
    ppm = grid_v2.GRID_V2_PPM[leverage_class][step]
    return (p0_cents * ppm + 500_000) // 1_000_000


@functools.lru_cache(maxsize=64)
def _grid_v2_midpoint_sums(p0_cents, leverage_class):
    """Consecutive v2 price-cent sums, the exact midpoints doubled
    (non-decreasing: the ppm table rises, rounding is monotone,
    and the v1 boundary cents bound the interior). Cached per
    (P0, class) so the selector is a bisect, not 301 rows."""
    prices = [_grid_v2_price_cents(p0_cents, step, leverage_class)
              for step in range(CET_COUNT)]
    return tuple(a + b for a, b in zip(prices, prices[1:], strict=False))


def cet_floor_price_cents(p0_cents, leverage_class="2x",
                          grid_version=1):
    """Step-0 CET price: 0.5x P0 at 2x, P0/3 at 1.5x. The same
    cent in both grid versions, by construction."""
    return cet_step_price_cents(p0_cents, 0, leverage_class,
                                grid_version)


def cet_cap_price_cents(p0_cents, leverage_class="2x",
                        grid_version=1):
    """Step-300 CET price (2.0x P0 in both classes, legacy
    rounding kept for 2x)."""
    return cet_step_price_cents(p0_cents, CET_COUNT - 1,
                                leverage_class, grid_version)


def below_cet_floor(p0_cents, p1_cents, leverage_class="2x",
                    grid_version=1):
    """True iff no GRID CET can pay the peg at p1 (the gap
    path, now backed on L1 by tail outcome 301).

    2x keeps the legacy rule 2*p1 < P0 exactly. 1.5x compares
    against the step-0 CET price itself: P0/3 rounded to cents
    can sit a cent above the rational third, and judging the
    gap against the rational would leave that cent both
    CET-settleable and gap-settleable (or neither). The two
    2x spellings cannot differ by a cent, odd P0 included:
    cet_for_price's floor is (P0*5000+5000)//10000 =
    floor((P0+1)/2), and for integer p1, p1 < floor((P0+1)/2)
    iff 2*p1 < P0 (P0 = 2k+1: floor k+1, p1 <= k both ways).
    The cap is exactly 2*P0 in both classes, so
    outcome_for_price's tails meet the grid with no cent
    unclaimed and none claimed twice."""
    _require_int("entry price", p0_cents, 1)
    _require_int("settlement price", p1_cents)
    # Version-independent (the boundary cents are shared), but
    # validated: an unknown version must fail closed, not gap.
    require_grid_version(grid_version)
    if require_leverage_class(leverage_class) == "2x":
        return 2 * p1_cents < p0_cents
    return p1_cents < cet_floor_price_cents(p0_cents, "1.5x")


def cet_range_label(leverage_class="2x"):
    """Human CET range; the 2x text is the legacy string, so
    journaled 2x refusal messages recompute unchanged."""
    return ("[0.5x, 2.0x]"
            if require_leverage_class(leverage_class) == "2x"
            else "[P0/3, 2.0x]")


def cet_floor_label(leverage_class="2x"):
    return ("0.5x P0"
            if require_leverage_class(leverage_class) == "2x"
            else "P0/3 (the 1.5x step-0 price)")


def cet_payout(p0_cents, mint_cents, total_sats, step,
               leverage_class="2x", grid_version=1):
    _require_int("entry price", p0_cents, 1)
    _require_int("mint", mint_cents, 1)
    _require_int("vault total", total_sats, 0)
    _require_int("CET step", step)
    if not 0 <= step < OUTCOME_COUNT:
        raise LifecycleError(
            f"CET step {step} outside 0..{OUTCOME_COUNT - 1}")
    require_leverage_class(leverage_class)
    require_grid_version(grid_version)
    if is_tail_step(step):
        # 301: the whole vault, HP 0 -- the floor split stated
        # directly, not settle_sats at the boundary cent: when
        # the rounded step-0 cent sits above the rational floor
        # (odd P0 at 2x, a rounded-up third at 1.5x) the step-0
        # row can leave the HP a few sats, and a price strictly
        # below that cent must never pay the user LESS than the
        # exact clamped split (the whole vault). 302: exactly
        # the cap row's split, sat for sat. price_cents is the
        # boundary (cet_step_price_cents), price_bps the
        # sentinel. Conservation holds by construction.
        if step == TAIL_BELOW_FLOOR_STEP:
            user, hp = total_sats, 0
        else:
            cap = cet_payout(p0_cents, mint_cents, total_sats,
                             CET_COUNT - 1, leverage_class,
                             grid_version)
            user, hp = cap["user_sats"], cap["hp_sats"]
        return {"step": step,
                "price_bps": cet_price_bps(step, leverage_class,
                                           grid_version),
                "price_cents": cet_step_price_cents(
                    p0_cents, step, leverage_class, grid_version),
                "user_sats": user, "hp_sats": hp}
    if grid_version == 2:
        price_bps = cet_price_bps(step, leverage_class, 2)
        price_cents = _grid_v2_price_cents(p0_cents, step,
                                           leverage_class)
    elif leverage_class == "2x":
        # Legacy path, literal: existing 2x journals and grids
        # must not move by a satoshi or a cent.
        price_bps = RANGE_MIN_BPS + step * CET_STEP_BPS
        price_cents = (p0_cents * price_bps + 5_000) // 10_000
    else:
        price_bps = cet_price_bps(step, leverage_class)
        price_cents = _round_half_up(p0_cents * (60 + step), 180)
    user, hp = settle_sats(total_sats, mint_cents, price_cents)
    return {"step": step, "price_bps": price_bps,
            "price_cents": price_cents, "user_sats": user, "hp_sats": hp}


def cet_for_price(p0_cents, mint_cents, total_sats, p1_cents,
                  leverage_class="2x", grid_version=1):
    """Nearest GRID CET, or None outside the class grid of P0
    (cet.rs): [0.5x, 2.0x] at 2x, [step-0 price, 2*P0] at 1.5x.

    Grid-only on purpose, tails notwithstanding: the engine's
    roll guard, the auto-roll keeper's blocked-out-of-range
    step and the insurance gap path all key on "no grid CET"
    meaning exactly that -- a roll needs a real reopening price
    a tail does not carry, and the gap obligation is derived
    from being below the floor. Callers that settle (a CET to
    broadcast, a redeem) use outcome_for_price instead."""
    _require_int("entry price", p0_cents, 1)
    _require_int("mint", mint_cents, 1)
    _require_int("vault total", total_sats, 0)
    _require_int("settlement price", p1_cents)
    require_leverage_class(leverage_class)
    require_grid_version(grid_version)
    if grid_version == 2:
        # Exact midpoints of the pinned table's cents, never the
        # legacy double bps rounding: the step is the count of
        # midpoint sums strictly below 2*p1, so a price exactly
        # on a midpoint takes the LOWER step, deterministically,
        # in both languages. The band is the shared boundary
        # cents, cent for cent the v1 band.
        if p1_cents < cet_floor_price_cents(p0_cents,
                                            leverage_class, 2) \
                or p1_cents > cet_cap_price_cents(p0_cents,
                                                  leverage_class, 2):
            return None
        step = bisect.bisect_left(
            _grid_v2_midpoint_sums(p0_cents, leverage_class),
            2 * p1_cents)
        return cet_payout(p0_cents, mint_cents, total_sats, step,
                          leverage_class, 2)
    if leverage_class == "1.5x":
        if p1_cents < cet_floor_price_cents(p0_cents, "1.5x") \
                or p1_cents > 2 * p0_cents:
            return None
        step = min(CET_COUNT - 1,
                   max(0, _round_half_up(p1_cents * 180, p0_cents)
                       - 60))
        return cet_payout(p0_cents, mint_cents, total_sats, step,
                          "1.5x")
    floor = (p0_cents * RANGE_MIN_BPS + 5_000) // 10_000
    cap_bps = RANGE_MIN_BPS + (CET_COUNT - 1) * CET_STEP_BPS
    cap = (p0_cents * cap_bps + 5_000) // 10_000
    if p1_cents < floor or p1_cents > cap:
        return None
    bps = (p1_cents * 10_000 + p0_cents // 2) // p0_cents
    step = ((bps - RANGE_MIN_BPS) + CET_STEP_BPS // 2) // CET_STEP_BPS
    return cet_payout(p0_cents, mint_cents, total_sats, step)


def outcome_for_price(p0_cents, mint_cents, total_sats, p1_cents,
                      leverage_class="2x", grid_version=1):
    """The announced outcome a valid price settles at: the
    nearest grid CET inside the band, tail 301 strictly below
    the step-0 price, tail 302 strictly above the step-300
    price. Never None for a positive integer price -- that is
    the point: no attested price is left with only the refund.

    The band is cet_for_price's own, cent for cent (this calls
    it first), so boundary prices map to steps 0/300, floor-1
    cent to 301 and cap+1 to 302 in both classes; see
    below_cet_floor for why the legacy 2*p1 < P0 spelling and
    the rounded floor cent agree on every integer cent, odd
    P0 included. A non-positive price is not a price and
    raises, rather than settling the whole vault on garbage.
    """
    _require_int("settlement price", p1_cents, 1)
    cet = cet_for_price(p0_cents, mint_cents, total_sats, p1_cents,
                        leverage_class, grid_version)
    if cet is not None:
        return cet
    step = (TAIL_BELOW_FLOOR_STEP
            if p1_cents < cet_floor_price_cents(p0_cents,
                                                leverage_class,
                                                grid_version)
            else TAIL_ABOVE_CAP_STEP)
    return cet_payout(p0_cents, mint_cents, total_sats, step,
                      leverage_class, grid_version)


def roll_due(p0_cents, p1_cents, signed_at, maturity):
    """True iff a roll may happen: +-30% trigger or maturity.

    Integer comparison, no float: p1 >= 1.30 * p0 or
    p1 <= 0.70 * p0, or the attestation is signed at/after the
    vault's 7-day maturity (whitepaper sections 3.2/9).
    """
    _require_int("entry price", p0_cents, 1)
    _require_int("settlement price", p1_cents)
    _require_int("oracle signed_at", signed_at)
    _require_int("maturity", maturity)
    return (p1_cents * 10_000 >= p0_cents * (10_000 + ROLL_TRIGGER_BPS)
            or p1_cents * 10_000 <= p0_cents * (10_000 - ROLL_TRIGGER_BPS)
            or signed_at >= maturity)


# The trigger zone as STEPS, per class and grid version:
# (last down step, first up step). The +-30% trigger is a
# property of the OBSERVED price (roll_due above), never of a
# step's representative price, so the zone is the selector's
# image of the trigger prices -- every step some trigger price
# names, no step none does (docs/early-v2-edge-council.md).
# v1's representatives sit exactly on both lines, so the two
# readings agree there. v2 differs at exactly one edge of four:
# 2x down, where 0.7x P0 selects step 73 (700,602 ppm, 6.02 bp
# of P0 inside the line). Excluding it would leave trigger
# prices in (698,987, 700,000] ppm unnameable or clamped to a
# +37.7 bp-of-face split past the declared 23.2 bp tolerance;
# including it keeps one split a price, early and at maturity.
# The other v2 edges (207 / 124 / 228) are the representative
# edges too. Consumers that see only a settled row (the roll
# builders) judge the trigger by this set, never by the bps
# label, so step 73 is not settled-early-but-unrollable.
# early_settlement.py carries the same table (the oracle package
# stays free of the prototype root); a parity test pins them.
TRIGGER_STEP_EDGES = {
    ("2x", 1): (40, 160), ("1.5x", 1): (66, 174),
    ("2x", 2): (73, 207), ("1.5x", 2): (124, 228),
}


def is_trigger_step(step, leverage_class="2x", grid_version=1):
    """True iff some +-30% trigger price selects this GRID step
    (tails are not trigger steps here: a tail carries no price
    to roll at, and its callers refuse it by name first)."""
    require_leverage_class(leverage_class)
    require_grid_version(grid_version)
    if type(step) is not int or not 0 <= step < CET_COUNT:
        return False
    down, up = TRIGGER_STEP_EDGES[(leverage_class, grid_version)]
    return step <= down or step >= up


def fee_sats(amount_sats, fee_bps):
    """Floor fee in satoshis; the sub-satoshi remainder stays with
    the user, never rounded up against them."""
    _require_int("fee amount", amount_sats, 0)
    _require_int("fee rate", fee_bps, 0)
    return amount_sats * fee_bps // 10_000


def redeem_fee_for_outcome(step, user_sats):
    """(bps, sats) of the redeem fee for one settled outcome --
    the single source every ledger prices from (C8 remainder 5c).

    Tail 301 (strictly below the floor) charges NONE, in the
    lifecycle ledger exactly as in the engine gap path, which is
    the authoritative exit the insurance obligation keys on and
    never charged it; lifecycle settle() recorded the line only
    because the tails arrived after the fee code, so one crash
    settled 222 sats apart on the prototype vault depending on
    which ledger wrote it. Who pays, per line: on the grid and
    tail 302 the user pays 10 bp of the gross BTC leg (protocol
    fees are ledger numbers with no L1 carrier on ANY outcome,
    DECISIONS.md section 35 -- that limit is not the reason
    here); on 301 nobody pays, because the claim is already
    impaired (the whole vault is worth less than face), the HP
    share is 0, and the insurance shortfall is derived from the
    gross total, so a fee would come straight out of the
    impaired user and be covered by no one. Declared cost of
    the waiver: a bounded 10 bp step at the floor (user net
    222,000 sats at step 0, 222,222 one cent below it on the
    prototype vault) -- the engine's pre-existing boundary,
    inside the 50.4/83.0 bp grid deviation and the fund
    deductible, recorded in DECISIONS.md rather than hidden.
    Conservation either way: user net + HP + fee == total.
    """
    _require_int("outcome step", step, 0)
    if step >= OUTCOME_COUNT:
        raise LifecycleError(
            f"outcome step {step} is past the pinned table "
            f"({OUTCOME_COUNT} outcomes); no fee rule exists for it")
    _require_int("fee amount", user_sats, 0)
    if step == TAIL_BELOW_FLOOR_STEP:
        return 0, 0
    return REDEEM_FEE_BPS, fee_sats(user_sats, REDEEM_FEE_BPS)


def _x_is_curve_point(x):
    if x >= _SECP256K1_P:
        return False
    y_sq = (pow(x, 3, _SECP256K1_P) + 7) % _SECP256K1_P
    y = pow(y_sq, (_SECP256K1_P + 1) // 4, _SECP256K1_P)
    return pow(y, 2, _SECP256K1_P) == y_sq


def valid_compressed_pubkey(pk):
    """True iff pk is a compressed secp256k1 point (not just 33 bytes)."""
    return _is_bytes(pk) and len(pk) == 33 and pk[0] in (0x02, 0x03) and \
        _x_is_curve_point(int.from_bytes(pk[1:], "big"))


def valid_xonly_pubkey(pk):
    """True iff pk is a 32-byte x-only secp256k1 point (BIP 340)."""
    return _is_bytes(pk) and len(pk) == 32 and \
        _x_is_curve_point(int.from_bytes(pk, "big"))


def _check_party_keys(user_pubkey, hp_pubkey):
    for name, pk in (("user", user_pubkey), ("hp", hp_pubkey)):
        if not _is_bytes(pk) or len(pk) != 33:
            raise LifecycleError(f"{name} pubkey must be 33-byte compressed")
        if not valid_compressed_pubkey(pk):
            raise LifecycleError(
                f"{name} pubkey is not a compressed secp256k1 point; "
                "no MuSig2 aggregate can be built for it")
    if bytes(user_pubkey) == bytes(hp_pubkey):
        raise LifecycleError(
            "user and HP pubkeys are identical; the 2-of-2 would "
            "collapse to one party holding both shares")


def vault_id_hex(user_pubkey, hp_pubkey, currency, p0_cents, mint_cents,
                 created_at, leverage_class="2x", grid_version=1):
    """sha256(user || hp || tag [|| 0x15] || P0 || mint ||
    created_at), terms.rs. The class byte exists only for 1.5x,
    so every 2x vault id is the legacy hash; the same terms in
    the two classes are two different vaults."""
    if not isinstance(currency, str) \
            or currency not in CURRENCIES:
        raise LifecycleError(
            f"unknown currency {currency!r} (USD, EUR or BRL)")
    _require_int("entry price", p0_cents, 1, 2 ** 64 - 1)
    _require_int("mint", mint_cents, 1, 2 ** 64 - 1)
    _require_int("created_at", created_at, 0, 2 ** 64 - 1)
    _check_party_keys(user_pubkey, hp_pubkey)
    require_leverage_class(leverage_class)
    require_grid_version(grid_version)
    h = hashlib.sha256()
    h.update(bytes(user_pubkey))
    h.update(bytes(hp_pubkey))
    h.update(bytes([CURRENCIES[currency]]))
    if leverage_class in _LEVERAGE_CLASS_TAG:
        h.update(bytes([_LEVERAGE_CLASS_TAG[leverage_class]]))
    if grid_version == 2:
        # After any class byte; v1 has no byte (legacy hash), and
        # 0x02 vs 0x15 keeps the only same-length preimages
        # (2x v2, 1.5x v1) distinct. See oracle/grid_v2.py.
        h.update(bytes([grid_v2.GRID_V2_ID_TAG]))
    for value in (p0_cents, mint_cents, created_at):
        h.update(value.to_bytes(8, "big"))
    return h.hexdigest()


# --- Ledger ----------------------------------------------------------

def _canonical(entry):
    # allow_nan=False: the writer must never emit the non-JSON
    # constants strict_json_loads refuses on the way back in.
    try:
        return json.dumps(entry, sort_keys=True, separators=(",", ":"),
                          allow_nan=False).encode()
    except (ValueError, TypeError) as exc:
        raise LifecycleError(
            f"ledger entry is not strict JSON: {exc}") from exc


def _check_no_secrets(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if not isinstance(key, str):
                raise LifecycleError(
                    "ledger entry keys must be strings")
            if key.lower() in _FORBIDDEN_KEYS:
                raise LifecycleError(f"ledger must never hold {key!r}")
            _check_no_secrets(value)
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            _check_no_secrets(value)


def _provenance_ok(entry, pin, rolls):
    source = entry.get("p0_source")
    if source == "operator-asserted-fixture":
        return (entry.get("oracle_pubkey") is None
                and entry.get("oracle_signed_at") is None
                and entry.get("rolled_from") is None)
    if source == "oracle-attestation":
        return (pin is not None
                and entry.get("oracle_pubkey") == pin
                and type(entry.get("oracle_signed_at")) is int
                and 0 < entry["oracle_signed_at"]
                <= entry.get("created_at", -1)
                and entry.get("rolled_from") is None)
    if source == "oracle-attestation (roll)":
        roll = rolls.get(entry.get("vault_id")) \
            if isinstance(entry.get("vault_id"), str) else None
        return (pin is not None
                and entry.get("oracle_pubkey") == pin
                and entry.get("oracle_signed_at") is None
                and roll is not None
                and entry.get("rolled_from") == roll.get("vault_id")
                and _strict_int_eq(entry.get("p0_cents"),
                                   roll.get("new_p0_cents")))
    return False


# Per-line ceiling for the ledger, and deliberately NO total
# ceiling: a legitimate ledger grows without bound, one writer
# line does not. The four writers emit fixed field shapes
# (_RECORD_FIELDS: fixed-length hex ids, keys and hashes, integer
# amounts), measured 2026-12-18 on a real pin/mint/roll/settle
# flow at 237 / up to 970 / 1,033 / 789 bytes; extreme terms move
# digit counts by tens of bytes a field, never orders of
# magnitude. 128 KiB is about 127x the largest line observed, so
# it refuses only a line no writer here can have produced, and
# append() refuses to write one load would refuse.
MAX_LEDGER_LINE_BYTES = 131_072


class Ledger:
    """Append-only JSONL ledger with a SHA-256 hash chain."""

    def __init__(self, path):
        if not isinstance(path, (str, os.PathLike)):
            raise LifecycleError(
                f"ledger path must be a path, got {path!r}")
        self.path = Path(path)
        self.entries = self._load_entries(self.path)

    @staticmethod
    def _load_entries(path):
        """Stream the ledger: decode, parse and chain-verify one
        physical line at a time, so the first defect in file order
        is the one reported and nothing behind it is read into a
        record. The old load read, decoded and parsed the whole
        file before verifying entry 0 (50,000 lines measured in
        seconds with the chain broken at entry 0, and a later
        malformed line masked the break). Error precedence
        therefore changes on purpose -- an early chain break now
        wins over a later malformed or non-UTF-8 line -- while
        every refusal and message stays the same when its defect
        is the first. Binary lines, decoded one at a time, are
        what makes that exact: a text reader decodes a buffered
        chunk ahead, so invalid UTF-8 lines later could still
        surface first. The bounded readline means a line past
        MAX_LEDGER_LINE_BYTES is refused without ever holding it
        in full; the file as a whole has no ceiling.

        A physical line is newline-terminated, the only shape
        append() writes. Blank lines are skipped (and counted),
        CRLF loads, and the exotic separators str.splitlines
        knows still split inside a physical line, exactly as the
        whole-file load split them; the one shape that changes is
        a file with no newline at all past the ceiling (a CR-only
        ledger over 128 KiB, say), which is now one overlong
        physical line instead of many small ones.
        """
        # O_NOFOLLOW: a ledger path that is a symlink is not the
        # operator's ledger -- loading through it would judge (and
        # appends would extend) whatever file it points at.
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return []
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise LifecycleError(
                    f"ledger path {path} is a symlink; refusing to "
                    "load through it") from exc
            raise LifecycleError(
                f"ledger path {path} cannot be opened: {exc}"
            ) from exc
        entries, prev, lineno = [], None, 0
        try:
            with os.fdopen(fd, "rb") as fh:
                while True:
                    # Ceiling + CRLF: a return that fills the bound
                    # without a newline is overlong however it ends.
                    raw = fh.readline(MAX_LEDGER_LINE_BYTES + 2)
                    if not raw:
                        break
                    content = raw[:-1] if raw.endswith(b"\n") else raw
                    if content.endswith(b"\r"):
                        content = content[:-1]
                    if len(content) > MAX_LEDGER_LINE_BYTES:
                        raise LifecycleError(
                            f"ledger line {lineno + 1} exceeds the "
                            f"{MAX_LEDGER_LINE_BYTES}-byte per-line "
                            "ceiling (the largest writer line "
                            "measured is about 1 KB); refusing to "
                            "parse it")
                    try:
                        text = raw.decode("utf-8")
                    except UnicodeDecodeError as exc:
                        raise LifecycleError(
                            f"ledger path {path} cannot be read as "
                            f"UTF-8 JSONL: {exc}") from exc
                    for line in text.splitlines():
                        lineno += 1
                        if line.strip():
                            entry = strict_json_loads(
                                line, f"ledger line {lineno}")
                            prev = Ledger._verify_entry(
                                entry, len(entries), prev)
                            entries.append(entry)
        except OSError as exc:
            raise LifecycleError(
                f"ledger path {path} cannot be read as UTF-8 "
                f"JSONL: {exc}") from exc
        return entries

    @staticmethod
    def _verify_entry(entry, i, prev):
        """One entry against its position and predecessor;
        returns its hash. The messages are the whole-chain
        check's, unchanged."""
        if not isinstance(entry, dict):
            raise LifecycleError(f"ledger entry {i} is not an object")
        if not _strict_int_eq(entry.get("seq"), i):
            raise LifecycleError(f"ledger seq gap at entry {i}")
        if entry.get("prev_hash") != prev:
            raise LifecycleError(f"ledger hash chain broken at entry {i}")
        body = {k: v for k, v in entry.items() if k != "entry_hash"}
        if hashlib.sha256(_canonical(body)).hexdigest() != \
                entry.get("entry_hash"):
            raise LifecycleError(f"ledger entry {i} hash mismatch "
                                 "(tampered or corrupted)")
        return entry["entry_hash"]

    @staticmethod
    def _verify_chain(entries):
        prev = None
        for i, entry in enumerate(entries):
            prev = Ledger._verify_entry(entry, i, prev)

    def append(self, event):
        """Append one entry durably and exclusively.

        The write used to be a buffered open("a") with no lock and
        no fsync: two CLI processes loaded from the same snapshot
        both appended seq N chained to the same prev_hash, forking
        the chain so the ledger no longer loaded at all (seq gap
        at entry N+1, reproduced 2026-12-14); a dangling symlink
        planted at the ledger path was followed and the audit
        trail created at its target; and a power loss could drop
        the last entry -- a settle or roll the operator believed
        recorded -- while the in-memory ledger claimed it. Now
        the whole check-and-append runs under an exclusive flock
        on the ledger directory: the on-disk entries are re-read
        and must equal this instance's, so a stale instance
        refuses instead of forking the chain (reload and retry
        the transition against current state); the line goes out
        in one O_APPEND|O_NOFOLLOW write (a new ledger is created
        0600), then file and directory are fsynced before the
        entry is claimed in memory. A crash mid-write can still
        tear the final line; the strict load then refuses the
        whole ledger rather than replaying a partial history --
        fail closed, operator repairs.

        The re-read keeps this O(n) per append, on purpose: it is
        what catches a stale instance, an on-disk tamper and a
        mutated in-memory entry list in one comparison, and a
        cached file hash would catch only the first two while
        chaining onto whatever memory now claims. The streaming
        load makes a broken on-disk ledger refuse at its first
        defect instead of after a full parse; a sound long ledger
        still costs a full verified re-read per append, the
        laboratory ledger's declared scale limit.
        """
        if not isinstance(event, dict):
            raise LifecycleError(
                f"ledger event must be an object, got {event!r}")
        _check_no_secrets(event)
        entry = copy.deepcopy(event)
        entry["seq"] = len(self.entries)
        entry["prev_hash"] = self.entries[-1]["entry_hash"] \
            if self.entries else None
        entry["entry_hash"] = hashlib.sha256(_canonical(entry)).hexdigest()
        line = (json.dumps(entry, sort_keys=True, allow_nan=False)
                + "\n").encode("utf-8")
        if len(line) - 1 > MAX_LEDGER_LINE_BYTES:
            raise LifecycleError(
                f"ledger entry exceeds the {MAX_LEDGER_LINE_BYTES}"
                "-byte per-line ceiling load enforces; refusing "
                "to write a line the ledger could never reload")
        parent = self.path.parent
        parent.mkdir(parents=True, exist_ok=True)
        dir_fd = os.open(parent, os.O_RDONLY)
        try:
            fcntl.flock(dir_fd, fcntl.LOCK_EX)
            on_disk = self._load_entries(self.path)
            if on_disk != self.entries:
                raise LifecycleError(
                    "ledger changed on disk since this instance "
                    f"loaded it ({len(on_disk)} on disk vs "
                    f"{len(self.entries)} in memory); refusing to "
                    "append from stale state -- reload and retry")
            try:
                fd = os.open(self.path,
                             os.O_WRONLY | os.O_CREAT | os.O_APPEND
                             | os.O_NOFOLLOW, 0o600)
            except OSError as exc:
                if exc.errno == errno.ELOOP:
                    raise LifecycleError(
                        f"ledger path {self.path} is a symlink; "
                        "refusing to append through it") from exc
                raise
            try:
                written = 0
                while written < len(line):
                    written += os.write(fd, line[written:])
                os.fsync(fd)
            finally:
                os.close(fd)
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
        self.entries.append(entry)
        return copy.deepcopy(entry)

    def pinned_oracle_pubkey(self):
        """The pinned oracle x-only pubkey (hex), or None.

        The FIRST pin entry is the pin: pin_oracle appends at most
        one, so a second pin record is a hand edit, never a
        rotation -- returning the last one let such an edit replace
        the trust root for every later attested transition.
        """
        for entry in self.entries:
            if entry.get("kind") == "pin-oracle":
                pin = entry.get("oracle_pubkey")
                return pin if isinstance(pin, str) else None
        return None

    def oracle_pin_mismatches(self):
        """Seqs of pin-oracle records that do not re-derive.

        Exactly one pin may exist (pin_oracle is idempotent for
        the same key and refuses a different one, so it never
        appends a second), in dry-run mode, carrying a real
        32-byte x-only point. A second pin, a garbage key, or a
        non-dry-run pin is a hand edit of the trust root.
        """
        bad, seen = [], False
        for entry in self.entries:
            if entry.get("kind") != "pin-oracle":
                continue
            try:
                key = bytes.fromhex(entry["oracle_pubkey"])
                ok = (not seen and entry.get("mode") == "dry-run"
                      and valid_xonly_pubkey(key)
                      and entry["oracle_pubkey"] == key.hex())
            except (KeyError, TypeError, ValueError):
                ok = False
            seen = True
            if not ok:
                bad.append(entry.get("seq"))
        return bad

    def unknown_record_entries(self):
        """Seqs of records whose kind no writer emits.

        pin_oracle/mint/settle/roll are the only kinds this
        ledger writes; anything else (a hand-appended
        "transfer"/"withdraw" in "live" mode, say) is a record
        no re-derivation above judges, so it must not replay
        invisibly next to the audited ones.
        """
        return [entry.get("seq") for entry in self.entries
                if not isinstance(entry.get("kind"), str)
                or entry.get("kind") not in KNOWN_KINDS]

    def unaudited_field_entries(self):
        """Seqs of known-kind records with unaudited fields.

        Re-derivation judges the fields it knows; a field no
        writer emits (a "beneficiary" or "live_payout_address"
        hand-added to a mint, a "private_key" smuggled past
        append()'s secret check by recomputing the chain, an
        extra settlement sub-field) is a claim nothing audits,
        and a missing required field is a shape no writer
        emits. Legacy fee fields may be absent; nothing may
        be extra.
        """
        bad = []
        for entry in self.entries:
            shape = _RECORD_FIELDS.get(entry.get("kind")) \
                if isinstance(entry.get("kind"), str) else None
            if shape is None:
                continue  # unknown kind: flagged separately
            required, optional = shape
            keys = set(entry) - _CHAIN_FIELDS
            ok = required <= keys <= required | optional
            if ok and entry["kind"] in ("settle", "roll"):
                settlement = entry.get("settlement")
                if isinstance(settlement, dict):
                    req, opt = _SETTLEMENT_FIELDS
                    ok = req <= set(settlement) <= req | opt
            if not ok:
                bad.append(entry.get("seq"))
        return bad

    def _require_sound_pin(self):
        bad = self.oracle_pin_mismatches()
        if bad:
            raise LifecycleError(
                f"oracle pin record(s) at seq {bad} do not "
                "re-derive (second/malformed pin); the trust root "
                "is ambiguous, refusing to act on this ledger")
        unknown = self.unknown_record_entries()
        if unknown:
            raise LifecycleError(
                f"unknown record(s) at seq {unknown} (kind no "
                "writer emits); refusing to act on a ledger "
                "carrying unaudited records")
        unaudited = self.unaudited_field_entries()
        if unaudited:
            raise LifecycleError(
                f"record(s) at seq {unaudited} carry fields no "
                "writer emits (or miss required ones); refusing "
                "to act on a ledger carrying unaudited claims")

    def pin_oracle(self, oracle_pubkey):
        """Pin the single Phase 1 oracle key in the ledger.

        Idempotent for the same key; a different key is refused --
        silently rotating the trust root mid-ledger would make every
        earlier attestation ambiguous.
        """
        if not valid_xonly_pubkey(oracle_pubkey):
            raise LifecycleError(
                "oracle pubkey must be a 32-byte x-only secp256k1 "
                "point; pinning a non-point would brick every "
                "attested transition")
        self._require_sound_pin()
        pin = self.pinned_oracle_pubkey()
        if pin is not None:
            if pin == bytes(oracle_pubkey).hex():
                return {"kind": "pin-oracle", "oracle_pubkey": pin,
                        "already_pinned": True}
            raise LifecycleError(
                "oracle already pinned to a different key; rotation "
                "means a new ledger (Phase 2: the FROST set)")
        return self.append({"kind": "pin-oracle", "mode": "dry-run",
                            "oracle_pubkey":
                                bytes(oracle_pubkey).hex()})

    def mint_record_mismatches(self):
        """Vault ids whose mint record does not re-derive.

        The hash chain proves an entry was not edited after the
        fact only if nobody recomputed the chain; it does not prove
        the recorded collateral/total/vault id are the ones the
        terms imply. Recompute them: currency known, P0/mint/
        created_at plain ints in u64 range, party keys real and
        distinct, vault_id the terms hash, collateral
        floor(mint*1e8/P0) and nonzero, total exactly the
        recorded class's (2C or 3C; absent class = legacy 2x),
        maturity
        created_at + 7 days, and -- on entries that carry them --
        the mint fee fields. A duplicate mint for one vault id
        (replay would silently overwrite the first) and a
        rolled_from naming no earlier mint also mismatch.
        Provenance re-derives too, in the exact shapes mint()
        writes: dry-run mode, no funding txid claimed, and
        p0_source one of operator-asserted-fixture (no oracle
        fields, no rolled_from), oracle-attestation (signer the
        pin in force before the mint, signed_at recorded, no
        rolled_from), or oracle-attestation (roll) (signer that
        pin, no signed_at of its own, and an earlier roll entry
        naming this vault as its successor at this P0).
        Relabelling a fixture as attested at a signed_at after
        its creation, or inventing a funding txid, therefore
        mismatches instead of replaying clean. Honest limit, as
        with closes: the round is not stored, so a relabel whose
        signed_at predates creation and names the pin is
        record-internally an attested mint -- verify_round at
        mint time is the gate that keeps it from being written.
        """
        bad, seen = [], set()
        pin, pin_seen, rolls = None, False, {}
        for entry in self.entries:
            if entry.get("kind") == "pin-oracle":
                if not pin_seen:
                    pin_seen = True
                    if isinstance(entry.get("oracle_pubkey"), str):
                        pin = entry["oracle_pubkey"]
                continue
            if entry.get("kind") == "roll" and isinstance(
                    entry.get("new_vault_id"), str):
                rolls.setdefault(entry["new_vault_id"], entry)
                continue
            if entry.get("kind") != "mint":
                continue
            vid = entry.get("vault_id")
            label = vid if isinstance(vid, str) else repr(vid)
            try:
                p0 = entry["p0_cents"]
                mint_cents = entry["mint_cents"]
                created = entry["created_at"]
                user = bytes.fromhex(entry["user_pubkey"])
                hp = bytes.fromhex(entry["hp_pubkey"])
                ints_ok = all(type(v) is int and 0 <= v < 2 ** 64
                              for v in (p0, mint_cents, created))
                coll = collateral_sats(p0, mint_cents) if ints_ok else 0
                cls = entry.get("leverage_class", "2x")
                gv = entry.get("grid_version", 1)
                rolled_from = entry.get("rolled_from")
                ok = (
                    ints_ok and coll > 0
                    and cls in LEVERAGE_CLASSES
                    # Absent = legacy v1; the writer never emits
                    # an explicit 1, a bool or a string, so any
                    # present value but plain int 2 is a record
                    # no writer made (fail closed, never a grid
                    # guessed from a hand edit).
                    and type(gv) is int and gv in (1, 2)
                    and ("grid_version" not in entry or gv == 2)
                    and entry.get("currency") in CURRENCIES
                    and vid == vault_id_hex(user, hp, entry["currency"],
                                            p0, mint_cents, created,
                                            cls, gv)
                    and entry.get("user_pubkey") == user.hex()
                    and entry.get("hp_pubkey") == hp.hex()
                    and _strict_int_eq(
                        entry.get("collateral_sats_per_side"), coll)
                    and _strict_int_eq(
                        entry.get("total_sats"),
                        total_collateral_sats(coll, cls))
                    and _strict_int_eq(
                        entry.get("maturity"),
                        created + MATURITY_SECONDS)
                    and _strict_int_eq(
                        entry.get("mint_fee_bps", MINT_FEE_BPS),
                        MINT_FEE_BPS)
                    and _strict_int_eq(
                        entry.get("mint_fee_sats",
                                  fee_sats(coll, MINT_FEE_BPS)),
                        fee_sats(coll, MINT_FEE_BPS))
                    and vid not in seen
                    # Set lookup, not (None, *seen): building a
                    # tuple of every seen id per mint made the
                    # audit quadratic (20k ids: 108.6 s for the
                    # expression alone vs 0.017 s, 2026-12-18).
                    # seen holds only strings, so a non-string
                    # (list/dict included) mismatches exactly as
                    # the tuple test did, without a TypeError.
                    and (rolled_from is None
                         or (isinstance(rolled_from, str)
                             and rolled_from in seen))
                    and entry.get("mode") == "dry-run"
                    and entry.get("funding_txid") is None
                    and _provenance_ok(entry, pin, rolls))
            except (KeyError, TypeError, ValueError):
                ok = False
            if isinstance(vid, str):
                seen.add(vid)
            if not ok:
                bad.append(label)
        return sorted(set(bad))

    def close_record_mismatches(self):
        """Vault ids whose settle/roll record does not re-derive.

        The settlement is the payout record WP5/WP6 will be audited
        against, so it gets the mint treatment: recompute it from
        the mint terms and the recorded attested price instead of
        trusting it. A close must name a vault minted earlier in
        the ledger, in the same currency, not already closed, in
        dry-run mode with no settlement txid claimed; the signer
        must be the oracle key pinned before the close (a
        pre-pinning close has no verifiable signer and mismatches,
        on top of its oracle_unpinned flag); the attested price
        must land on the CET grid and reproduce the recorded step,
        CET price, user/HP payouts, exact split, grid deviation
        and -- on entries that carry them -- the redeem-fee
        fields. A roll must additionally record the new P0 (the
        attested price), the reopened collateral and both sides'
        top-up/excess exactly, and be followed by a successor
        mint matching them (same parties/currency/mint, P0 the
        attested price, rolled_from this vault, created no earlier
        than the attestation), and the roll must have been due --
        attested price at the +-30% trigger or signed at/after
        maturity; a roll whose
        successor mint is missing is an incomplete roll, not an
        open vault. What this cannot check: that the attested
        price really came from the pinned oracle -- the round
        itself is not stored in the ledger, so that stays the
        verify_round gate at close time plus the signer recorded
        here.
        """
        bad = []
        mints = {}       # vault_id -> mint entry, first occurrence
        mint_index = {}  # vault_id -> entry index of that mint
        for i, entry in enumerate(self.entries):
            if entry.get("kind") == "mint" and \
                    isinstance(entry.get("vault_id"), str) and \
                    entry["vault_id"] not in mints:
                mints[entry["vault_id"]] = entry
                mint_index[entry["vault_id"]] = i
        minted, closed, pin = set(), set(), None
        for i, entry in enumerate(self.entries):
            kind = entry.get("kind")
            if kind == "pin-oracle":
                if pin is None:
                    pin = entry.get("oracle_pubkey")
                continue
            if kind == "mint":
                if isinstance(entry.get("vault_id"), str):
                    minted.add(entry["vault_id"])
                continue
            if kind not in ("settle", "roll"):
                continue
            vid = entry.get("vault_id")
            label = vid if isinstance(vid, str) else repr(vid)
            try:
                mint = mints[vid]
                s = entry["settlement"]
                p1 = s["attested_price_cents"]
                signed_at = s["oracle_signed_at"]
                cls = mint.get("leverage_class", "2x")
                gv = mint.get("grid_version", 1)
                # A settle re-derives through the tails (a
                # journaled 301/302 must recompute); a roll
                # stays grid-only, so a hand-appended roll from
                # a tail -- no real reopening price -- is a
                # mismatch, never a successor. Pre-tail
                # journals carry only grid closes, which both
                # paths recompute identically.
                cet = (cet_for_price if kind == "roll"
                       else outcome_for_price)(
                           mint["p0_cents"], mint["mint_cents"],
                           mint["total_sats"], p1, cls, gv) \
                    if type(p1) is int and p1 > 0 \
                    and cls in LEVERAGE_CLASSES \
                    and type(gv) is int and gv in (1, 2) else None
                exact_user, exact_hp = settle_sats(
                    mint["total_sats"], mint["mint_cents"], p1) \
                    if cet is not None else (None, None)
                fee_bps, fee = (redeem_fee_for_outcome(
                    cet["step"], cet["user_sats"])
                    if cet is not None else (None, None))
                ok = (
                    vid in minted and vid not in closed
                    and entry.get("mode") == "dry-run"
                    and entry.get("currency") == mint.get("currency")
                    and isinstance(s, dict)
                    and type(p1) is int and p1 > 0
                    and type(signed_at) is int
                    and type(mint.get("created_at")) is int
                    and signed_at >= mint["created_at"]
                    and pin is not None
                    and s.get("oracle_pubkey") == pin
                    and type(s.get("eur_usd_micro")) is int
                    and s["eur_usd_micro"] > 0
                    and type(s.get("cross_divergence_bps"))
                    in (int, float)  # oracle records it as a float
                    and 0 <= s["cross_divergence_bps"]
                    <= CROSS_TOLERANCE_BPS
                    and cet is not None
                    and _strict_int_eq(s.get("cet_step"),
                                       cet["step"])
                    and _strict_int_eq(s.get("cet_price_cents"),
                                       cet["price_cents"])
                    and _strict_int_eq(s.get("user_sats"),
                                       cet["user_sats"])
                    and _strict_int_eq(s.get("hp_sats"),
                                       cet["hp_sats"])
                    and _strict_int_eq(s.get("exact_user_sats"),
                                       exact_user)
                    and _strict_int_eq(s.get("exact_hp_sats"),
                                       exact_hp)
                    and _strict_int_eq(
                        s.get("grid_deviation_sats"),
                        cet["user_sats"] - exact_user)
                    and _strict_int_eq(
                        s.get("redeem_fee_bps", fee_bps), fee_bps)
                    and _strict_int_eq(
                        s.get("redeem_fee_sats", fee), fee)
                    and _strict_int_eq(
                        s.get("user_net_sats",
                              cet["user_sats"] - fee),
                        cet["user_sats"] - fee)
                    and s.get("settlement_txid") is None)
                if ok and kind == "roll":
                    new_coll = collateral_sats(p1, mint["mint_cents"])
                    new_hp = hp_collateral_sats(new_coll, cls)
                    successor = mints.get(entry.get("new_vault_id"))
                    ok = (
                        new_coll > 0
                        and type(mint.get("p0_cents")) is int
                        and type(mint.get("maturity")) is int
                        and roll_due(mint["p0_cents"], p1, signed_at,
                                     mint["maturity"])
                        and entry.get("new_vault_id") != vid
                        and _strict_int_eq(
                            entry.get("new_p0_cents"), p1)
                        and _strict_int_eq(
                            entry.get("new_collateral_sats_per_side"),
                            new_coll)
                        and _strict_int_eq(
                            entry.get("hp_top_up_sats"),
                            max(0, new_hp - cet["hp_sats"]))
                        and _strict_int_eq(
                            entry.get("hp_excess_sats"),
                            max(0, cet["hp_sats"] - new_hp))
                        and _strict_int_eq(
                            entry.get("user_top_up_sats"),
                            max(0, new_coll - cet["user_sats"]))
                        and _strict_int_eq(
                            entry.get("user_excess_sats"),
                            max(0, cet["user_sats"] - new_coll))
                        and successor is not None
                        and mint_index[entry["new_vault_id"]] > i
                        and successor.get("rolled_from") == vid
                        and successor.get("leverage_class", "2x")
                        == cls
                        and successor.get("grid_version", 1) == gv
                        and type(successor.get("grid_version", 1))
                        is int
                        and successor.get("currency")
                        == mint.get("currency")
                        and _strict_int_eq(
                            successor.get("p0_cents"), p1)
                        and _strict_int_eq(
                            successor.get("mint_cents"),
                            mint.get("mint_cents"))
                        and successor.get("user_pubkey")
                        == mint.get("user_pubkey")
                        and successor.get("hp_pubkey")
                        == mint.get("hp_pubkey")
                        and _strict_int_eq(
                            successor.get(
                                "collateral_sats_per_side"),
                            new_coll)
                        and type(successor.get("created_at")) is int
                        and successor["created_at"] >= signed_at)
            except (KeyError, TypeError, ValueError):
                ok = False
            if isinstance(vid, str):
                closed.add(vid)
            if not ok:
                bad.append(label)
        return sorted(set(bad))

    def status(self):
        """Vaults plus oracle-pinning flags for legacy state."""
        pin = self.pinned_oracle_pubkey()
        unpinned, mismatch = [], []
        for entry in self.entries:
            signer = None
            if entry.get("kind") == "mint" and \
                    str(entry.get("p0_source", "")).startswith(
                        "oracle-attestation"):
                signer = entry.get("oracle_pubkey")
            elif entry.get("kind") in ("settle", "roll"):
                settlement = entry.get("settlement")
                signer = settlement.get("oracle_pubkey") \
                    if isinstance(settlement, dict) else None
            else:
                continue
            label = entry.get("vault_id")
            label = label if isinstance(label, str) else repr(label)
            if signer is None:
                unpinned.append(label)
            elif pin is None or signer != pin:
                mismatch.append(label)
        invalid_party = []
        for entry in self.entries:
            if entry.get("kind") != "mint":
                continue
            try:
                user = bytes.fromhex(entry.get("user_pubkey", ""))
                hp = bytes.fromhex(entry.get("hp_pubkey", ""))
            except (TypeError, ValueError):
                label = entry.get("vault_id")
                invalid_party.append(
                    label if isinstance(label, str) else repr(label))
                continue
            if user == hp or not valid_compressed_pubkey(user) \
                    or not valid_compressed_pubkey(hp):
                label = entry.get("vault_id")
                invalid_party.append(
                    label if isinstance(label, str) else repr(label))
        return {"entries": len(self.entries),
                "pinned_oracle_pubkey": pin,
                "invalid_party_key_vaults": sorted(set(invalid_party)),
                "mint_record_mismatch_vaults":
                    self.mint_record_mismatches(),
                "close_record_mismatch_vaults":
                    self.close_record_mismatches(),
                "oracle_pin_mismatch_entries":
                    self.oracle_pin_mismatches(),
                "unknown_record_entries":
                    self.unknown_record_entries(),
                "unaudited_field_entries":
                    self.unaudited_field_entries(),
                "oracle_unpinned_vaults": sorted(set(unpinned)),
                "oracle_key_mismatch_vaults": sorted(set(mismatch)),
                "vaults": self.vaults()}

    def vaults(self):
        """Reconstruct every vault state by replaying the ledger.

        Replay must not crash on a hand-edited record -- status()
        flags it (mint/close record mismatches, invalid party
        keys) instead. Missing mint fields replay as None and a
        settle/roll naming no minted vault is skipped; the guards
        in _open_vault/cross_check refuse to act on either.
        """
        vaults = {}
        for entry in self.entries:
            kind = entry.get("kind")
            if kind == "mint" and isinstance(entry.get("vault_id"), str):
                vaults[entry["vault_id"]] = {
                    "vault_id": entry["vault_id"],
                    "currency": entry.get("currency"),
                    "leverage_class":
                        entry.get("leverage_class", "2x"),
                    "grid_version": entry.get("grid_version", 1),
                    "p0_cents": entry.get("p0_cents"),
                    "mint_cents": entry.get("mint_cents"),
                    "collateral_sats_per_side":
                        entry.get("collateral_sats_per_side"),
                    "total_sats": entry.get("total_sats"),
                    "user_pubkey": entry.get("user_pubkey"),
                    "hp_pubkey": entry.get("hp_pubkey"),
                    "created_at": entry.get("created_at"),
                    "maturity": entry.get("maturity"),
                    "status": "open",
                    "p0_source": entry.get("p0_source"),
                    "mint_fee_sats": entry.get("mint_fee_sats"),
                    "rolled_from": entry.get("rolled_from"),
                    "settlement": None,
                }
            elif kind in ("settle", "roll"):
                vault = vaults.get(entry.get("vault_id")) \
                    if isinstance(entry.get("vault_id"), str) \
                    else None
                if vault is None:
                    continue
                vault["status"] = "settled" if kind == "settle" else "rolled"
                vault["settlement"] = copy.deepcopy(
                    entry.get("settlement"))
                if kind == "roll":
                    vault["rolled_into"] = entry.get("new_vault_id")
        return vaults


# --- Lifecycle transitions (dry-run; no transaction is built) ------

def _require_ledger(ledger):
    if not isinstance(ledger, Ledger):
        raise LifecycleError(
            f"ledger must be a Ledger, got {ledger!r}")
    return ledger


def _require_now(now):
    if now is not None:
        _require_int("now", now, 0)
    return now


def mint(ledger, *, currency, p0_cents, mint_cents, user_pubkey, hp_pubkey,
         created_at, rolled_from=None, attestation=None,
         oracle_pubkey=None, now=None, p0_source=None,
         leverage_class="2x", grid_version=1):
    """Record a new vault (dry-run).

    With `attestation` + `oracle_pubkey`, the round must pass
    oracle.verify_round and P0 must equal its attested price for
    the currency exactly -- an invented entry price mints nothing.
    Without a round the mint is an operator-asserted fixture and is
    labelled so; `p0_source` is only for the roll path, whose P0
    was already verified inside _settlement.
    """
    _require_ledger(ledger)
    _require_now(now)
    require_leverage_class(leverage_class)
    require_grid_version(grid_version)
    _require_int("entry price", p0_cents, 1, 2 ** 64 - 1)
    _require_int("mint", mint_cents, 1, 2 ** 64 - 1)
    _require_int("created_at", created_at, 0, 2 ** 64 - 1)
    if attestation is not None:
        if p0_source is not None or rolled_from is not None:
            raise LifecycleError(
                "an attested mint carries no caller-asserted "
                "p0_source or rolled_from")
    elif p0_source is None:
        if rolled_from is not None:
            raise LifecycleError(
                "rolled_from without a roll would journal a "
                "record replay flags; refusing")
    elif p0_source != "oracle-attestation (roll)" \
            or not isinstance(rolled_from, str):
        raise LifecycleError(
            "p0_source is not caller-assertable; only the roll "
            "path may open a successor, against the roll entry "
            "that names it")
    ledger._require_sound_pin()
    if (attestation is None) != (oracle_pubkey is None):
        raise LifecycleError(
            "attestation and oracle_pubkey must be given together")
    oracle_signed_at = None
    if attestation is not None:
        _require_pinned_oracle(ledger, oracle_pubkey)
        failures = oracle.verify_round(attestation, oracle_pubkey,
                                       now=now)
        if failures:
            raise LifecycleError("oracle round refused: "
                                 + "; ".join(failures))
        attested = _attested_price_cents(currency, attestation, "mint")
        if p0_cents != attested:
            raise LifecycleError(
                f"P0 {p0_cents} cents does not equal the attested "
                f"BTC/{currency} price {attested} cents; refusing "
                "to mint at an unattested entry price")
        if created_at < attestation["signed_at"]:
            raise LifecycleError(
                "created_at predates the attestation; a vault "
                "cannot be created at a price attested later")
        p0_source = "oracle-attestation"
        oracle_signed_at = attestation["signed_at"]
    elif p0_source is None:
        p0_source = "operator-asserted-fixture"
    vid = vault_id_hex(user_pubkey, hp_pubkey, currency, p0_cents,
                       mint_cents, created_at, leverage_class,
                       grid_version)
    if p0_source == "oracle-attestation (roll)":
        # The successor shape only re-derives against an
        # earlier roll entry naming this vault at this P0,
        # under the pinned oracle; anything else would journal
        # a record replay flags.
        pin = ledger.pinned_oracle_pubkey()
        named = any(
            entry.get("kind") == "roll"
            and entry.get("new_vault_id") == vid
            and entry.get("vault_id") == rolled_from
            and _strict_int_eq(entry.get("new_p0_cents"),
                               p0_cents)
            for entry in ledger.entries)
        if pin is None or not named:
            raise LifecycleError(
                "roll successor does not match an earlier roll "
                "entry naming it under the pinned oracle; "
                "refusing to journal a self-flagged record")
    if vid in ledger.vaults():
        raise LifecycleError(f"vault {vid} already exists in the ledger")
    coll = collateral_sats(p0_cents, mint_cents)
    if coll == 0:
        raise LifecycleError("collateral rounds to 0 sats; mint too small")
    record = {
        "kind": "mint", "mode": "dry-run", "vault_id": vid,
        "currency": currency, "p0_cents": p0_cents,
        "p0_source": p0_source, "oracle_signed_at": oracle_signed_at,
        "oracle_pubkey": (bytes(oracle_pubkey).hex()
                          if attestation is not None else
                          ledger.pinned_oracle_pubkey()
                          if str(p0_source).startswith(
                              "oracle-attestation") else None),
        "mint_cents": mint_cents, "collateral_sats_per_side": coll,
        "leverage_class": leverage_class,
        "total_sats": total_collateral_sats(coll, leverage_class),
        # 0.10% of the mint value in sats at P0 (= 10 bps of the
        # user collateral); recorded, not deducted from collateral.
        "mint_fee_bps": MINT_FEE_BPS,
        "mint_fee_sats": fee_sats(coll, MINT_FEE_BPS),
        "user_pubkey": bytes(user_pubkey).hex(),
        "hp_pubkey": bytes(hp_pubkey).hex(),
        "created_at": created_at,
        "maturity": created_at + MATURITY_SECONDS,
        "rolled_from": rolled_from, "funding_txid": None,
    }
    if grid_version == 2:
        # v1 records keep their exact legacy shape (absent =
        # v1); only a v2 mint names its version, and the vault
        # id's 0x02 byte binds it either way.
        record["grid_version"] = 2
    return ledger.append(record)


def _require_pinned_oracle(ledger, oracle_pubkey):
    _require_ledger(ledger)
    ledger._require_sound_pin()
    pin = ledger.pinned_oracle_pubkey()
    if pin is None:
        raise LifecycleError(
            "no oracle key pinned in the ledger; pin it first "
            "(cli.py pin-oracle) -- a per-call key pins itself")
    if not _is_bytes(oracle_pubkey) or len(oracle_pubkey) != 32 \
            or bytes(oracle_pubkey).hex() != pin:
        raise LifecycleError(
            "oracle key does not match the pinned oracle key; "
            "refusing a round from an unpinned signer")


def _attested_price_cents(currency, rnd, purpose):
    # USD prices on the attested BTC/USD TWAP; EUR on the derived
    # BTC/EUR (whitepaper section 3.4 -- the cross is arithmetic),
    # for every purpose. BRL selects per purpose from the round's
    # brl_leg (header): "mint" the live spot median,
    # "settlement"/"roll" the PTAX-derived fix. A round with no
    # brl_leg is a valid Phase 1 shape verify_round accepts, so
    # the BRL refusal must happen here, named, before anything is
    # journaled -- never a fallback to the USD/EUR price.
    if currency == "USD":
        return rnd["btc_usd_twap_cents"]
    if currency == "EUR":
        return rnd["btc_eur_derived_cents"]
    if currency != "BRL":
        raise LifecycleError(
            f"unknown currency {currency!r} (USD, EUR or BRL)")
    leg = rnd.get("brl_leg") if isinstance(rnd, dict) else None
    try:
        price = brl_leg.select_price_cents(leg, purpose)
    except (ValueError, KeyError, TypeError) as exc:
        raise LifecycleError(
            f"BRL {purpose} round carries no usable brl_leg "
            f"({exc}); refusing before journaling -- a BRL vault "
            "never prices off the USD/EUR leg") from exc
    if not isinstance(leg, dict) \
            or not _is_positive_int(price) \
            or not _is_positive_int(
                leg.get("settlement_btc_brl_cents")) \
            or not _is_positive_int(
                leg.get("mint_redeem_btc_brl_cents")):
        raise LifecycleError(
            f"BRL {purpose} brl_leg prices are not positive "
            "integers; refusing before journaling")
    return price


def _is_positive_int(value):
    return isinstance(value, int) and not isinstance(value, bool) \
        and value > 0


def _settlement(ledger, vault, rnd, oracle_pubkey, now,
                purpose="settlement"):
    _require_pinned_oracle(ledger, oracle_pubkey)
    failures = oracle.verify_round(rnd, oracle_pubkey, now=now)
    if failures:
        raise LifecycleError("oracle round refused: " + "; ".join(failures))
    p1 = _attested_price_cents(vault["currency"], rnd, purpose)
    cls = vault.get("leverage_class", "2x")
    gv = require_grid_version(vault.get("grid_version", 1))
    if purpose == "roll":
        # Rolls stay grid-only: a tail outcome carries no real
        # price to reopen at (its price_cents is the boundary,
        # its bps a sentinel), so rolling from one would reopen
        # the successor at an invented P0. Settle the tail
        # instead; a fresh vault can mint at a real price.
        cet = cet_for_price(vault["p0_cents"], vault["mint_cents"],
                            vault["total_sats"], p1, cls, gv)
        if cet is None:
            raise LifecycleError(
                f"attested price {p1} cents is outside the CET "
                f"grid {cet_range_label(cls)} of P0 "
                f"{vault['p0_cents']}; a roll from a tail outcome "
                "is refused (the tail carries no real reopening "
                "price) -- settle the tail CET instead")
    else:
        cet = outcome_for_price(vault["p0_cents"],
                                vault["mint_cents"],
                                vault["total_sats"], p1, cls, gv)
    exact_user, exact_hp = settle_sats(vault["total_sats"],
                                       vault["mint_cents"], p1)
    fee_bps, fee = redeem_fee_for_outcome(cet["step"],
                                          cet["user_sats"])
    return {
        "attested_price_cents": p1,
        "oracle_signed_at": rnd["signed_at"],
        "oracle_pubkey": bytes(oracle_pubkey).hex(),
        "eur_usd_micro": rnd["eur_usd_micro"],
        "cross_divergence_bps": rnd["cross_divergence_bps"],
        "cet_step": cet["step"], "cet_price_cents": cet["price_cents"],
        "user_sats": cet["user_sats"], "hp_sats": cet["hp_sats"],
        "exact_user_sats": exact_user, "exact_hp_sats": exact_hp,
        "grid_deviation_sats": cet["user_sats"] - exact_user,
        # 0.10% redeem fee on the user's BTC leg (section 4.1),
        # waived on tail 301 exactly as the engine gap path
        # waives it (redeem_fee_for_outcome, the single source).
        # The CET split above is gross and unchanged; the fee is a
        # separate leg, recorded with the user net so the cost is
        # visible before signing. Recipient split is Phase 2.
        "redeem_fee_bps": fee_bps,
        "redeem_fee_sats": fee,
        "user_net_sats": cet["user_sats"] - fee,
        "settlement_txid": None,
    }


def _open_vault(ledger, vault_id):
    _require_ledger(ledger)
    if not isinstance(vault_id, str):
        raise LifecycleError(
            f"vault_id must be a string, got {vault_id!r}")
    if vault_id in ledger.mint_record_mismatches():
        raise LifecycleError(
            f"vault {vault_id} mint record does not re-derive from "
            "its terms (vault id/collateral/total/maturity/fee); "
            "refusing to close against an unverified record")
    vault = ledger.vaults().get(vault_id)
    close_bad = ledger.close_record_mismatches()
    if vault_id in close_bad or \
            (vault is not None and vault.get("rolled_from") in close_bad):
        raise LifecycleError(
            f"vault {vault_id} close record (or the roll that "
            "opened it) does not re-derive from the mint terms "
            "and attested price; refusing to act on an "
            "unverified settlement record")
    if vault is None:
        raise LifecycleError(f"unknown vault {vault_id}")
    if vault["status"] != "open":
        raise LifecycleError(f"vault {vault_id} is {vault['status']}, "
                             "not open; refusing a second close")
    return vault


def settle(ledger, *, vault_id, attestation, oracle_pubkey, now=None):
    _require_now(now)
    vault = _open_vault(ledger, vault_id)
    settlement = _settlement(ledger, vault, attestation, oracle_pubkey, now)
    return ledger.append({
        "kind": "settle", "mode": "dry-run", "vault_id": vault_id,
        "currency": vault["currency"], "settlement": settlement,
    })


def roll(ledger, *, vault_id, attestation, oracle_pubkey, now=None,
         created_at=None):
    """Close at the attested price and reopen at that price.

    The HP top-up is computed and recorded before any signing (WP4):
    the new vault needs floor(mint * 1e8 / P1) sats on the user
    side (the HP side is that at 2x, twice it at 1.5x, and the
    successor keeps the class), the HP
    keeps its CET share of the old vault, so it tops up the
    difference (or withdraws the excess when the price rose). The
    user's CET share funds the new user side the same way; both
    differences are recorded, so no satoshi appears or vanishes
    silently. On the prototype SATEUR vault at -30% this gives the
    PHASE1_PLAN.md WP6 top-up of 102,857 sats (0.00102857 BTC).
    """
    _require_now(now)
    vault = _open_vault(ledger, vault_id)
    settlement = _settlement(ledger, vault, attestation, oracle_pubkey,
                             now, purpose="roll")
    p1 = settlement["attested_price_cents"]
    if not roll_due(vault["p0_cents"], p1, attestation["signed_at"],
                    vault["maturity"]):
        raise LifecycleError(
            f"roll not due: attested price {p1} cents is within "
            f"+-30% of P0 {vault['p0_cents']} and the vault matures "
            f"at {vault['maturity']} (attested "
            f"{attestation['signed_at']}); rolling early would "
            "reset P0 and maturity outside the whitepaper cycle "
            "-- settle (redeem) stays available anytime")
    new_coll = collateral_sats(p1, vault["mint_cents"])
    if new_coll == 0:
        raise LifecycleError("new collateral rounds to 0 sats")
    if created_at is not None and type(created_at) is not int:
        raise LifecycleError("roll created_at must be an integer")
    created = attestation["signed_at"] if created_at is None \
        else created_at
    if created < attestation["signed_at"]:
        raise LifecycleError(
            "successor created_at predates the attestation; a "
            "vault cannot be created at a price attested later")
    cls = vault.get("leverage_class", "2x")
    gv = require_grid_version(vault.get("grid_version", 1))
    new_hp = hp_collateral_sats(new_coll, cls)
    new_id = vault_id_hex(bytes.fromhex(vault["user_pubkey"]),
                          bytes.fromhex(vault["hp_pubkey"]),
                          vault["currency"], p1, vault["mint_cents"],
                          created, cls, gv)
    if new_id in ledger.vaults():
        raise LifecycleError(f"roll target vault {new_id} already exists")
    entry = ledger.append({
        "kind": "roll", "mode": "dry-run", "vault_id": vault_id,
        "currency": vault["currency"], "settlement": settlement,
        "new_vault_id": new_id, "new_p0_cents": p1,
        "new_collateral_sats_per_side": new_coll,
        "hp_top_up_sats": max(0, new_hp - settlement["hp_sats"]),
        "hp_excess_sats": max(0, settlement["hp_sats"] - new_hp),
        "user_top_up_sats": max(0, new_coll - settlement["user_sats"]),
        "user_excess_sats": max(0, settlement["user_sats"] - new_coll),
    })
    mint(ledger, currency=vault["currency"], p0_cents=p1,
         mint_cents=vault["mint_cents"],
         user_pubkey=bytes.fromhex(vault["user_pubkey"]),
         hp_pubkey=bytes.fromhex(vault["hp_pubkey"]),
         created_at=created, rolled_from=vault_id,
         p0_source="oracle-attestation (roll)",
         leverage_class=cls, grid_version=gv)
    return entry


def cross_check(ledger):
    """WP6 cross-rate check over the ledger (offline harness).

    Finds the most recent settled/rolled SATUSD and SATEUR vaults
    that closed on the same oracle round and compares the implied
    cross (attested BTC/USD) / (attested BTC/EUR) with that round's
    attested EUR/USD. Pass: deviation within 0.5% (50 bps).

    Honest scope: BTC/EUR is derived from BTC/USD and EUR/USD
    (section 3.4), so offline this is an arithmetic/ledger
    consistency check -- it catches a mismatched round, a wrong
    leg, or rounding drift, not a dishonest oracle. The WP6
    acceptance itself still needs both payouts on Signet.

    USD/EUR-only, explicitly: this is the WP6 pair check, so BRL
    closes in the same ledger are ignored here, never counted as
    a leg and never a reason to refuse the USD/EUR comparison.
    """
    _require_ledger(ledger)
    ledger._require_sound_pin()
    closed = {}
    for entry in ledger.entries:
        if entry.get("kind") in ("settle", "roll") \
                and entry.get("currency") in ("USD", "EUR"):
            closed[entry.get("currency")] = entry  # latest wins
    if set(closed) != {"USD", "EUR"}:
        raise LifecycleError(
            "cross-check needs one closed SATUSD and one closed "
            f"SATEUR vault; ledger has {sorted(closed) or 'none'}")
    mismatched = [e["vault_id"] for e in closed.values()
                  if e["vault_id"] in ledger.mint_record_mismatches()
                  or e["vault_id"]
                  in ledger.close_record_mismatches()]
    if mismatched:
        raise LifecycleError(
            f"cross-check vault(s) {mismatched} have mint or "
            "close records that do not re-derive; refusing the "
            "comparison")
    usd, eur = closed["USD"]["settlement"], closed["EUR"]["settlement"]
    if not isinstance(usd, dict) or not isinstance(eur, dict) \
            or not all(_is_int(s.get(field)) for s in (usd, eur)
                       for field in ("oracle_signed_at",
                                     "eur_usd_micro",
                                     "attested_price_cents")) \
            or usd["eur_usd_micro"] <= 0 \
            or eur["attested_price_cents"] <= 0:
        raise LifecycleError(
            "cross-check settlement records are malformed; "
            "refusing the comparison")
    if usd["oracle_signed_at"] != eur["oracle_signed_at"]:
        raise LifecycleError(
            "vaults closed on different oracle rounds "
            f"({usd['oracle_signed_at']} vs "
            f"{eur['oracle_signed_at']}); WP6 requires the same round")
    if usd["eur_usd_micro"] != eur["eur_usd_micro"]:
        raise LifecycleError("settlements disagree on EUR/USD")
    # Integer bps deviation of implied cross vs attested EUR/USD:
    # implied = usd_cents/eur_cents; attested = eur_usd_micro/1e6.
    num = usd["attested_price_cents"] * 1_000_000
    den = eur["attested_price_cents"] * usd["eur_usd_micro"]
    deviation_bps = abs(num - den) * 10_000 // den
    return {
        "oracle_signed_at": usd["oracle_signed_at"],
        "btc_usd_cents": usd["attested_price_cents"],
        "btc_eur_cents": eur["attested_price_cents"],
        "eur_usd_micro": usd["eur_usd_micro"],
        "implied_cross_micro": num // eur["attested_price_cents"],
        "deviation_bps": deviation_bps,
        "tolerance_bps": CROSS_TOLERANCE_BPS,
        "within_tolerance": deviation_bps <= CROSS_TOLERANCE_BPS,
        "mode": "dry-run (ledger arithmetic; WP6 on-chain payouts "
                "still gated on faucet coins)",
    }


def worst_of_spot_twap_cents(purpose, twap_cents, spot_cents,
                             enabled=False):
    """SOL-02, OFF by default (economics to council): mint
    min(TWAP,spot), redeem max(TWAP,spot). Not wired into
    transitions; spot must be attested, never caller-free."""
    if purpose not in ("mint", "redeem") or not _is_int(twap_cents) \
            or not _is_int(spot_cents) or twap_cents <= 0 \
            or spot_cents <= 0:
        raise LifecycleError("worst-of inputs malformed")
    if not enabled:
        return twap_cents
    return min(twap_cents, spot_cents) if purpose == "mint" \
        else max(twap_cents, spot_cents)
