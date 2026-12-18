#!/usr/bin/env python3
"""WP5 Signet acceptance driver (PHASE1_PLAN.md WP5).

The plan's prototype scale (mint US$ 100 / EUR 100 at the design
rates BTC/USD 90,000 and BTC/EUR 83,333.33) cannot run at a real
attested price far from the design rate: at BTC/USD ~45,000 the
US$ 100 mint needs ~222,222 sats of collateral per side, more than
the 241,111 sats each WP5 wallet holds for BOTH vaults, and settling
a design-rate vault at the real price lands on the grid floor
(step 0, HP share 0, zero-fee CET the completion gate refuses).
So WP5 mints at the attested P0 with the notional scaled down to
the collateral the wallets actually hold -- the payout math is
scale-invariant (simulate.py), only the amounts change. This
driver computes that scale, builds each vault's pre-broadcast
setup through the Rust `wp5_setup` binary (funding PSBT, pre-signed
CET grid, signed refund), completes the attested CET at
settlement, and broadcasts each recorded transaction only through
the explicit `broadcast` subcommand (wallet signing,
`walletprocesspsbt`, stays an operator step in runbook.md
section 5; confirmation is proven by the bound chain reads, not
by the broadcast POST).

State (party secrets, oracle nonce secrets, announcements, setup
files, used-nonce registry) lives outside the repo, default
~/.config/sfd-wp5-run, mode 0600. Signet only; never mainnet.

SATBRL (Phase 2, WHITEPAPER.md section 3.5) rides the same
pre-broadcast path as a third, separate vault -- never a WP5
pair leg (the Rust pair gate still requires one SATUSD + one
SATEUR). Its two prices stay apart, as everywhere else: the
setup P0 is the live BTC/BRL spot median a mint executes at,
while the `complete` P1 is the PTAX-derived settlement fix
(attested BTC/USD x PTAX USD/BRL midpoint), not live spot.
This driver only labels which price the operator supplied; it
does not fetch or verify either feed (that is
`attest --with-brl` / the oracle leg). Preparing the path
broadcasts nothing: funding a SATBRL vault on Signet still
needs faucet coins in both wallets and the operator steps in
runbook.md section 5.
"""

import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "oracle"))

import chainview  # noqa: E402
import dlc  # noqa: E402
import fund_l1  # noqa: E402
import lifecycle  # noqa: E402
from attest import load_secret as load_oracle_secret  # noqa: E402

SATS_PER_BTC = 100_000_000
# Per-side collateral caps: the design-rate collaterals the faucet
# funding was sized for (111,111 SATUSD + 120,000 SATEUR = 231,111,
# leaving a 10,000-sat fee budget in each 241,111-sat wallet).
# BRL joins at the same prototype scale -- a R$ 100 mint
# (10,000 centavos) at the section 3.5 design rate BTC/BRL
# R$ 511,200 (51,120,000 centavos): floor(10,000 * 1e8 /
# 51,120,000) = floor(19,561.81...) = 19,561 sats per side.
# That cap was NOT in the faucet sizing: a three-vault plan at
# the design rates needs 231,111 + 19,561 = 250,672 sats of
# collateral plus 1,500 of fees per wallet, 11,061 more than
# each funded 241,111-sat wallet holds, and `plan` says so
# instead of quietly shrinking a leg.
COLLATERAL_CAP_SATS = {"USD": 111_111, "EUR": 120_000, "BRL": 19_561}
WALLET_BALANCE_SATS = 241_111
CET_FEE_SATS = 200
REFUND_FEE_EACH_SATS = 100
FUNDING_FEE_EACH_SATS = 200
ROLL_FEE_SATS = 300  # 3 P2TR inputs + 1 output, ~1.3 sat/vB
TOPUP_FEE_SATS = 200  # 1 P2WPKH input + 2 outputs, ~1.4 sat/vB
TOPUP_MIN_CHANGE_SATS = 330  # P2TR dust limit; change must clear it
REFUND_GRACE_SECONDS = 86_400  # maturity + 1 day
DEFAULT_RUN_DIR = Path.home() / ".config" / "sfd-wp5-run"
RUST_BIN = HERE / "target" / "debug" / "wp5_setup"


class Wp5Error(RuntimeError):
    pass


MAX_SATS = 21_000_000 * SATS_PER_BTC


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _require_int(name, value, minimum=None, maximum=None):
    """Strict integer gate for caller and stored money/time fields.

    An equal-valued float or bool is not the integer the writer
    recorded: accepting 200.0 as a fee lets floats into sat
    arithmetic, and True as a fee or step is a corrupted record,
    not 1. Both refuse by name instead of leaking a TypeError
    or quietly computing with them (property verification,
    2026-12-17)."""
    if not _is_int(value) \
            or (minimum is not None and value < minimum) \
            or (maximum is not None and value > maximum):
        raise Wp5Error(
            f"{name} must be an integer"
            + (f" >= {minimum}" if minimum is not None else "")
            + (f" <= {maximum}" if maximum is not None else "")
            + f", got {value!r}")
    return value


def _check_currency(currency):
    if not isinstance(currency, str) \
            or currency not in COLLATERAL_CAP_SATS:
        raise Wp5Error(f"unknown currency {currency!r}")
    return currency


def _json_loads(text, what):
    """Operator-handled JSON, fail-closed: broken or
    parser-exhausting (deeply nested) text is one Wp5Error
    refusal, never a leaked RecursionError."""
    try:
        return json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise Wp5Error(f"{what} is not valid JSON ({exc})") from exc


def _load_state(state_path):
    """Load state.json fail-closed.

    The state file is operator-handled JSON: a missing file,
    broken JSON, a list where the object belongs, or a string
    where a vault record belongs used to leak FileNotFoundError /
    JSONDecodeError / KeyError / TypeError / AttributeError out
    of every command (and a non-dict vaults mapping read as an
    empty run in `status`). All of those are one refusal here:
    the state is not understood, do not act on it."""
    try:
        text = state_path.read_text()
    except OSError as exc:
        raise Wp5Error(
            f"no readable state at {state_path} ({exc}); run "
            "setup first (runbook section 5)") from exc
    try:
        state = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise Wp5Error(
            f"state at {state_path} is not valid JSON ({exc}); "
            "do not act on this run until it is understood") \
            from exc
    if not isinstance(state, dict) \
            or not isinstance(state.get("vaults"), dict) \
            or not all(isinstance(name, str)
                       and isinstance(record, dict)
                       for name, record in state["vaults"].items()):
        raise Wp5Error(
            f"state at {state_path} is not an object of vault "
            "records; do not act on this run until it is "
            "understood")
    return state


def _vault_record(state, currency, state_path):
    _check_currency(currency)
    record = state["vaults"].get(currency)
    if record is None:
        raise Wp5Error(f"no {currency} vault in {state_path}")
    return record


def _field(record, name, what="vault record"):
    if name not in record:
        raise Wp5Error(
            f"{what} lacks {name!r}; refusing to act against a "
            "partial recording")
    return record[name]


def _str_field(record, name, what="vault record"):
    """A required string field, refused by name: a partial or
    corrupted recording must never leak a raw KeyError/TypeError
    out of a driver gate (the hosted property dispatch of
    2026-12-18 caught complete() leaking KeyError 'user_pubkey'
    on a record the tails had made reachable)."""
    value = _field(record, name, what)
    if not isinstance(value, str) or not value:
        raise Wp5Error(
            f"{what} field {name!r} is not a non-empty string; "
            "refusing to act against a corrupted recording")
    return value


def _nested(record, name, what="vault record"):
    value = record.get(name)
    if value is None:
        return None
    if not isinstance(value, dict):
        raise Wp5Error(
            f"{what} field {name!r} is not an object; refusing "
            "to act against a corrupted recording")
    return value


def _check_chain_view(view, what, require_confirmation=False):
    """Shape gate for a bound chain read before it is believed.

    chainview is the normal source, but a view that is not an
    object, whose ready flag is not a bool, whose status is not
    an object, or that claims ready without the confirmation
    fields the caller is about to record used to leak
    AttributeError/KeyError -- or worse, a truthy non-bool
    ready could settle a vault. Ready means exactly True, and
    a ready confirmation carries strict-integer confirmations
    and block height, a 64-hex block hash, and per-source
    integer figures."""
    if not isinstance(view, dict) \
            or not isinstance(view.get("ready"), bool) \
            or not isinstance(view.get("status") or {}, dict):
        raise Wp5Error(
            f"{what} chain view is malformed; state unchanged, "
            "refusing to act on it")
    if view["ready"] and require_confirmation:
        status = view.get("status") or {}
        sources = view.get("sources")
        block_hash = status.get("block_hash")
        if not _is_int(view.get("confirmations")) \
                or view["confirmations"] < 1 \
                or not _is_int(status.get("block_height")) \
                or status["block_height"] < 0 \
                or not isinstance(block_hash, str) \
                or len(block_hash) != 64 \
                or any(c not in "0123456789abcdef"
                       for c in block_hash.lower()) \
                or not isinstance(sources, dict) or not sources \
                or not all(isinstance(k, str) and _is_int(v)
                           and v >= 0 for k, v in sources.items()):
            raise Wp5Error(
                f"{what} chain view claims ready without sound "
                "confirmation fields; state unchanged, refusing "
                "to record it")
    return view


def _record_grid_version(record):
    """The vault record's grid version, fail closed: absent is a
    legacy v1 vault, plain int 2 a geometric-grid vault
    (DECISIONS.md section 39); anything else -- an explicit 1 no
    writer emits, a bool, a string -- is a corrupted record, and
    no payout is ever derived from a guessed grid."""
    if "grid_version" not in record:
        return 1
    if type(record["grid_version"]) is int \
            and record["grid_version"] == 2:
        return 2
    raise Wp5Error(
        f"recorded grid_version {record['grid_version']!r} is not "
        "the plain int 2 the writer emits (absent = legacy v1); "
        "refusing to act against a corrupted recording")


def _grid_rust_args(grid_version):
    return ["grid-v2"] if grid_version == 2 else []


# Insured terms v2 (DECISIONS.md section 43): the cohort funding
# transaction carries output 1, the exact ledger premium to the
# epoch's n-of-n fund script, on the user side. This driver
# computes the premium from fund_l1.py (the ledger's own
# functions) before Rust is called and requires the builder's
# printed premium, insured id and fee vout to agree satoshi for
# satoshi, so the two implementations cannot drift into a
# funding transaction neither side priced. Stated plainly: at
# this driver's capped prototype scale the premium is dust (84
# sats on the US$ 100 design vault) and setup refuses by name --
# the WP5 wallets cannot buy on-chain insurance, and the wiring
# is exercised at real notional in the tests and the regtest
# rehearsal, not dressed up as a WP5 capability.
_INSURANCE_INPUT_FIELDS = {"epoch_id", "fund_script_hex",
                           "stability_rate_bps", "new_vault",
                           "roll_charged"}


def _insurance_plan(insurance, *, p0_cents, mint_cents, vault_id):
    """One insured epoch, validated and priced, or a named
    refusal. The epoch length is not an input: it is the vault's
    own week, the only length the funding modes accept."""
    if not isinstance(insurance, dict) \
            or set(insurance) != _INSURANCE_INPUT_FIELDS:
        raise Wp5Error(
            "insurance must be exactly "
            f"{sorted(_INSURANCE_INPUT_FIELDS)}, not "
            f"{sorted(insurance) if isinstance(insurance, dict) else type(insurance).__name__}")
    epoch_id = insurance["epoch_id"]
    script_hex = insurance["fund_script_hex"]
    if not isinstance(script_hex, str):
        raise Wp5Error("fund_script_hex is not a hex string")
    try:
        script = bytes.fromhex(script_hex)
    except ValueError:
        raise Wp5Error("fund_script_hex is not hex") from None
    if len(script) != 34 or script[0] != 0x51 or script[1] != 0x20 \
            or script.hex() != script_hex.lower():
        raise Wp5Error(
            "fund script is not a P2TR program (OP_1 <32 bytes>); "
            "the epoch fund is one Taproot n-of-n output, never a "
            "single-key address")
    for field in ("new_vault", "roll_charged"):
        if not isinstance(insurance[field], bool):
            raise Wp5Error(f"insurance {field} is not a bool")
    try:
        premium = fund_l1.epoch_premium_sats(
            mint_cents, p0_cents, "2x",
            epoch_seconds=lifecycle.MATURITY_SECONDS,
            stability_rate_bps=insurance["stability_rate_bps"],
            new_vault=insurance["new_vault"],
            roll_charged=insurance["roll_charged"])
        insured_id = fund_l1.insured_vault_id(
            vault_id, epoch_id, script,
            epoch_seconds=lifecycle.MATURITY_SECONDS,
            stability_rate_bps=insurance["stability_rate_bps"],
            new_vault=insurance["new_vault"],
            roll_charged=insurance["roll_charged"],
            premium_total_sats=premium["total_sats"])
    except (ValueError, TypeError) as exc:
        raise Wp5Error(f"insured terms refused: {exc}") from exc
    if premium["total_sats"] < fund_l1.DUST_SATS:
        raise Wp5Error(
            f"premium {premium['total_sats']} sats is dust; a "
            "vault this small cannot buy on-chain insurance this "
            "epoch and must be told so, not silently uninsured "
            "(at this driver's capped prototype scale that is "
            "every vault)")
    return {"version": fund_l1.INSURED_TERMS_VERSION,
            "epoch_id": epoch_id, "fund_script_hex": script.hex(),
            "epoch_seconds": lifecycle.MATURITY_SECONDS,
            "stability_rate_bps": insurance["stability_rate_bps"],
            "new_vault": insurance["new_vault"],
            "roll_charged": insurance["roll_charged"],
            "premium_mint_fund_sats": premium["mint_fund_sats"],
            "premium_stability_fund_sats":
                premium["stability_fund_sats"],
            "premium_roll_fund_sats": premium["roll_fund_sats"],
            "premium_sats": premium["total_sats"],
            "fund_fee_vout": 1, "insured_id": insured_id}


def _insured_rust_args(plan):
    return ["insured-v2", plan["epoch_id"], plan["fund_script_hex"],
            str(plan["epoch_seconds"]),
            str(plan["stability_rate_bps"]),
            "new" if plan["new_vault"] else "recurring",
            "roll-charged" if plan["roll_charged"] else "roll-waived"]


def _check_insured_rust_out(out, plan, what):
    """The builder placed the premium this driver priced, or the
    setup is refused whole: version, every slice, the total, the
    fee vout, the fund script and the insured id."""
    for field, value in (
            ("insured_terms_version", plan["version"]),
            ("premium_mint_fund_sats", plan["premium_mint_fund_sats"]),
            ("premium_stability_fund_sats",
             plan["premium_stability_fund_sats"]),
            ("premium_roll_fund_sats", plan["premium_roll_fund_sats"]),
            ("premium_sats", plan["premium_sats"]),
            ("fund_fee_vout", plan["fund_fee_vout"])):
        if _rust_int(out, field, what) != value:
            raise Wp5Error(
                f"Rust {field} disagrees with the ledger's "
                f"({out.get(field)!r} vs {value}); refusing")
    if out.get("insured_id") != plan["insured_id"] \
            or out.get("fund_script_hex") != plan["fund_script_hex"] \
            or out.get("epoch_id") != plan["epoch_id"]:
        raise Wp5Error(
            "Rust insured id / fund script / epoch disagrees with "
            "the ledger's; refusing")


def _record_insurance(record):
    """The recorded insurance, re-priced from the record's own
    terms, fail closed: absent is a legacy uninsured vault;
    anything that does not re-derive exactly -- an edited
    premium, script or insured id -- refuses, so record-funding
    never verifies a funding transaction against terms nobody
    agreed."""
    if "insurance" not in record:
        return None
    stored = record["insurance"]
    if not isinstance(stored, dict):
        raise Wp5Error("recorded insurance is not an object; "
                       "refusing to act against it")
    plan = _insurance_plan(
        {field: stored.get(field)
         for field in _INSURANCE_INPUT_FIELDS},
        p0_cents=_field(record, "p0_cents"),
        mint_cents=_field(record, "mint_cents"),
        vault_id=_field(record, "vault_id"))
    if stored != plan:
        raise Wp5Error(
            "recorded insurance does not re-derive from the "
            "vault's terms (premium, script or insured id "
            "edited); refusing to act against it")
    return plan


def _validated_payout(record):
    """The recorded CET payout, re-derived from the vault terms.

    The payout in state decides real amounts later (the exact
    top-up a PSBT funds, the outputs confirm-cet binds), so it
    is never trusted as stored: step, prices and both shares
    must be strict integers and exactly the CET grid payout of
    the recorded P0/mint/collateral at that step. A corrupted
    or edited payout (negative share, wild basis points, bool
    step, float sats) refuses here instead of sizing a top-up
    or confirming against invented expectations."""
    payout = _nested(record, "payout")
    if not payout:
        raise Wp5Error(
            "vault has no recorded CET payout; settle and "
            "confirm-cet before planning a roll")
    p0 = _require_int("recorded P0", _field(record, "p0_cents"), 1)
    mint = _require_int("recorded mint",
                        _field(record, "mint_cents"), 1)
    collateral = _require_int(
        "recorded collateral",
        _field(record, "collateral_sats_per_side"), 1, MAX_SATS)
    step = _require_int("recorded CET step", payout.get("step"))
    try:
        expected = lifecycle.cet_payout(
            p0, mint, 2 * collateral, step,
            grid_version=_record_grid_version(record))
    except ValueError as exc:
        raise Wp5Error(
            f"recorded CET payout does not re-derive: {exc}") \
            from exc
    for name, value in expected.items():
        if not _is_int(payout.get(name)) or payout[name] != value:
            raise Wp5Error(
                f"recorded CET payout {name} is "
                f"{payout.get(name)!r}, not the {value} the vault "
                "terms derive at that step; refusing to act "
                "against a corrupted recording")
    return expected


def scaled_mint(p0_cents, currency):
    """Largest mint (cents) whose collateral fits the cap at P0.

    collateral = floor(mint * 1e8 / p0) <= cap, so the largest
    mint is floor(((cap + 1) * p0 - 1) / 1e8). Returns
    (mint_cents, collateral_sats)."""
    _check_currency(currency)
    # Bounded like the vault-id layout (u64 cents): a larger P0
    # could never name a vault, so it never sizes a mint either.
    _require_int("p0_cents", p0_cents, 1, 2 ** 64 - 1)
    cap = COLLATERAL_CAP_SATS[currency]
    mint = ((cap + 1) * p0_cents - 1) // SATS_PER_BTC
    if mint <= 0:
        raise Wp5Error(
            f"P0 {p0_cents} cents is too low to mint even 1 cent "
            f"inside the {cap}-sat collateral cap")
    collateral = lifecycle.collateral_sats(p0_cents, mint)
    if collateral > cap:  # arithmetic guard, never expected
        raise Wp5Error("scaled collateral exceeds its cap")
    return mint, collateral


def plan(p0_usd_cents, p0_eur_cents, p0_brl_cents=None):
    """WP5 mint plan at attested entry prices; pure arithmetic.

    The BRL leg is optional so existing two-vault callers plan
    exactly what they planned before. When given, `p0_brl_cents`
    is the live BTC/BRL spot median (WHITEPAPER.md section 3.5:
    a mint executes at a live quote; the PTAX-derived fix binds
    settlement later, at `complete`), and the leg is sized by
    the same scaled-mint cap discipline. Feasibility is still
    judged against the funded 241,111-sat wallets, so a
    three-vault plan that outgrows them reports the exact
    per-wallet shortfall the operator must fund first."""
    legs = [("USD", p0_usd_cents), ("EUR", p0_eur_cents)]
    if p0_brl_cents is not None:
        legs.append(("BRL", p0_brl_cents))
    vaults = {}
    for currency, p0 in legs:
        mint, collateral = scaled_mint(p0, currency)
        vaults[currency] = {
            "p0_cents": p0,
            "mint_cents": mint,
            "collateral_sats_per_side": collateral,
            "total_sats": 2 * collateral,
        }
        if currency == "BRL":
            vaults[currency]["p0_price_source"] = \
                "live-btc-brl-spot-median"
    per_wallet = sum(v["collateral_sats_per_side"]
                     for v in vaults.values())
    fees = len(vaults) * (FUNDING_FEE_EACH_SATS + CET_FEE_SATS
                          + REFUND_FEE_EACH_SATS)
    return {
        "vaults": vaults,
        "collateral_per_wallet_sats": per_wallet,
        "fee_budget_sats": fees,
        "wallet_balance_sats": WALLET_BALANCE_SATS,
        "headroom_sats": WALLET_BALANCE_SATS - per_wallet - fees,
        "additional_sats_needed_per_wallet":
            max(0, per_wallet + fees - WALLET_BALANCE_SATS),
        "feasible": per_wallet + fees <= WALLET_BALANCE_SATS,
    }


def _write_exclusive(path, data, mode=0o600):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                 | os.O_NOFOLLOW, mode)
    try:
        while data:
            data = data[os.write(fd, data):]
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        os.unlink(path)
        raise
    os.close(fd)


def _run_rust(args, stdin=None):
    if not RUST_BIN.exists():
        raise Wp5Error(
            f"{RUST_BIN} missing; build it with "
            "`cargo build --offline --bin wp5_setup` in prototype/")
    proc = subprocess.run([str(RUST_BIN), *args], input=stdin,
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise Wp5Error(f"wp5_setup {args[0]} failed: "
                       f"{proc.stderr.strip()}")
    out = {}
    for line in proc.stdout.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            out[key] = value
    return out


def _ensure_party_keys(run_dir):
    keys = {}
    for role in ("user", "hp"):
        path = run_dir / f"{role}.key"
        if path.exists():
            out = _run_rust(["pubkey", str(path)])
        else:
            out = _run_rust(["keygen", str(path)])
        keys[role] = {"secret_file": str(path), "pubkey": out["pubkey"]}
    if keys["user"]["pubkey"] == keys["hp"]["pubkey"]:
        raise Wp5Error("party keys are identical; refusing")
    return keys


def _save_state(state_path, state):
    tmp = state_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True))
    os.chmod(tmp, 0o600)
    os.replace(tmp, state_path)


def _verify_utxo_on_chain(spec, what, tx_status_fn):
    """Bound corroborated read of one funding UTXO spec.

    The UTXO spec (txid:vout:value:script) is operator-asserted,
    and every later gate verifies against that assertion: the
    PSBT carries the asserted value, the wallets sign the BIP 143
    sighash over it, and `record-funding` checks the finalized
    tx against the setup built from it. A value wrong by even
    100 sats therefore passes setup, signing and record-funding
    and is only rejected by the network at broadcast
    (mempool-script-verify-flag-failed, reproduced 2026-12-15
    building SATEUR against the SATUSD change: 129,915 asserted,
    129,815 on chain), stranding a vault whose funding can never
    broadcast. So setup first proves each spec against the chain:
    the previous transaction confirmed, its output at that vout
    paying exactly the asserted script and value, and that output
    still unspent."""
    prev_txid, prev_vout, value, script = _parse_utxo_spec(spec, what)
    read = tx_status_fn or chainview.tx_status
    try:
        view = read(prev_txid, require_unspent_vout=prev_vout,
                    expected_output=(prev_vout, script, value))
    except chainview.ChainViewError as exc:
        raise Wp5Error(
            f"{what} UTXO {spec!r} does not verify on chain: "
            f"{exc}") from exc
    _check_chain_view(view, f"{what} UTXO")
    if not view.get("ready"):
        raise Wp5Error(
            f"{what} UTXO {spec!r} is not a confirmed, unspent "
            "output paying the asserted script and value on the "
            "corroborated view (confirmed="
            f"{(view.get('status') or {}).get('confirmed')}, "
            f"corroborated={view.get('corroborated')}, "
            f"errors={view.get('endpoint_errors')}); refusing to "
            "build a setup against an unverified UTXO -- check "
            "the value/script against the chain view, not by hand")


def _cohort_journal(state, tier_pubkeys=None):
    """The replayed cohort pin journal in state, or None.

    Tier keys supplied by the caller win and must match the
    stored ones; with none supplied the stored keys are used,
    which detects a tampered record but not a wholesale rewrite
    of state plus keys -- the stated journal bound in
    cohort_driver.py, not a stronger claim."""
    import cohort_driver
    stored = state.get("cohort_pin_journal")
    if stored is None:
        return None
    keys = state.get("cohort_tier_pubkeys")
    if tier_pubkeys is not None:
        if keys is not None and keys != tier_pubkeys:
            raise Wp5Error("supplied tier pubkeys are not the ones "
                           "this run pinned its cohorts under")
        keys = tier_pubkeys
    try:
        return cohort_driver.CohortPinJournal.from_dict(stored, keys)
    except cohort_driver.CohortDriverError as exc:
        raise Wp5Error(f"cohort pin journal does not replay: {exc}; "
                       "refusing to act on this run") from exc


def pin_cohort(run_dir, *, currency, candidates, tier_pubkeys,
               now=None, leverage_class="2x"):
    """Choose and pin the cohort a mint funds against (A15).

    The choice itself is cohort_driver.choose_cohort: maturity
    derived from the mint time (first 00:00 UTC at least 7 days
    out), both tiers FROST-signed under the pinned tier keys, no
    vault id, equivocation refused. The pin lands in the
    hash-chained journal inside state.json before any vault
    exists, and `setup` for that currency then consumes the
    pin through the Rust `cohort-setup` mode -- the pinned
    two-tier set, a variable-length SFDC grid, no per-vault
    announcement and no oracle nonce file -- never the
    per-vault 301-step path, which would leak exactly the
    vault id the pin protects. What the pin does not buy yet
    is named where it bites: `complete` and the roll are
    still the single-oracle/per-vault-grid steps and refuse a
    cohort record by name. WP5 stays 2x only (slice B10): the
    1.5x cohort band exists in the oracle code, but this
    driver's collateral caps and setup do not carry the class,
    so a 1.5x pin refuses by name instead of recording a vault
    this driver cannot build."""
    import cohort_driver
    _check_currency(currency)
    if leverage_class != "2x":
        raise Wp5Error(
            f"the WP5 driver is 2x only (slice B10); a "
            f"{leverage_class!r} cohort pin would record a vault "
            "its setup cannot build, refusing by name")
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    state_path = run_dir / "state.json"
    state = _load_state(state_path) if state_path.exists() \
        else {"vaults": {}}
    if currency in state["vaults"]:
        raise Wp5Error(f"{currency} vault already set up; a cohort "
                       "is pinned at mint, before the vault exists")
    journal = _cohort_journal(state, tier_pubkeys) \
        or cohort_driver.CohortPinJournal()
    now = int(time.time()) if now is None else now
    try:
        pin = cohort_driver.choose_cohort(
            candidates, vault_key=currency, currency=currency,
            now=now, tier_pubkeys=tier_pubkeys)
        journal.record(pin, tier_pubkeys)
    except cohort_driver.CohortDriverError as exc:
        raise Wp5Error(str(exc)) from exc
    state["cohort_pin_journal"] = journal.to_dict()
    state["cohort_tier_pubkeys"] = dict(tier_pubkeys)
    _save_state(state_path, state)
    return {k: pin[k] for k in ("vault_key", "currency", "maturity",
                                "minted_at", "leverage_class",
                                "cohort_set_id")}


def load_cohort_pin(run_dir, *, currency, tier_pubkeys=None):
    """The pinned cohort for a currency, replayed and re-verified,
    or None. A tampered journal raises instead of returning a
    pin nobody should fund against."""
    _check_currency(currency)
    state_path = Path(run_dir) / "state.json"
    if not state_path.exists():
        return None
    journal = _cohort_journal(_load_state(state_path), tier_pubkeys)
    return journal.pin(currency) if journal is not None else None


def _cohort_rust_args(pin):
    """The pinned set as Rust cohort arguments, in protocol order.

    Only what the operators announced publicly -- maturity, both
    tiers' oracle/nonce points and announcement times -- plus
    the pinned cohort_set_id as the expected id, so the Rust
    side refuses if the points it was handed hash to any other
    cohort. No vault id, entry, notional or party rides in the
    oracle material; the terms travel as their own arguments,
    to the parties' own binary, never to a tier."""
    anns = {tier: pin["signed_announcements"][tier]["announcement"]
            for tier in ("normal", "stress")}
    args = [str(pin["maturity"])]
    for tier in ("normal", "stress"):
        args += [anns[tier]["oracle_pubkey"],
                 anns[tier]["nonce_pubkey"],
                 str(anns[tier]["announced_at"])]
    return args + [pin["cohort_set_id"]]


def _cohort_plan(p0_cents, mint_cents):
    """The Python cohort plan for these 2x terms, verified.

    The independent count/bucket expectation the Rust setup is
    judged against: cohort_attestation re-derives the band and
    proves completeness from the edges, so agreeing with it is
    a cross-language check, not the Rust binary grading its own
    homework. Conservation is asserted row by row here too."""
    import cohort_driver
    terms, plan = cohort_driver.cohort.cohort_plan_for_terms(
        p0_cents, mint_cents, "2x")
    for row in plan:
        assert row["user_sats"] + row["hp_sats"] == \
            terms["total_sats"], row
    return terms, plan


def _rust_int(out, name, what):
    try:
        return int(out[name])
    except (KeyError, TypeError, ValueError) as exc:
        raise Wp5Error(f"{what} reported no integer {name} "
                       f"({out.get(name)!r})") from exc


def _check_cohort_rust_out(out, *, what, pin, vault_id, created_at,
                           collateral, plan, funding_txid=None,
                           refund_txid=None):
    """Every figure a cohort Rust mode reports, against the pin,
    the terms and the independent Python plan. A mode that
    built a different cohort, band, total or timing than the
    one pinned refuses here even if its own gates passed."""
    expected = {
        "vault_id": vault_id,
        "cohort_set_id": pin["cohort_set_id"],
        "created_at": str(created_at),
        "maturity": str(pin["maturity"]),
        "collateral_sats": str(collateral),
        "total_sats": str(2 * collateral),
        "cet_count_per_tier": str(len(plan)),
        "normal_cet_count": str(len(plan)),
        "stress_cet_count": str(len(plan)),
        "cet_count": str(2 * len(plan)),
        "bucket_min": str(plan[0]["bucket"]),
        "bucket_max": str(plan[-1]["bucket"]),
        "refund_locktime":
            str(pin["maturity"] + REFUND_GRACE_SECONDS),
    }
    if funding_txid is not None:
        expected["funding_txid"] = funding_txid
    if refund_txid is not None:
        expected["refund_txid"] = refund_txid
    for name, value in expected.items():
        if out.get(name) != value:
            raise Wp5Error(
                f"{what} reported {name}={out.get(name)!r}, not "
                f"the {value!r} the pin, terms and independent "
                "Python cohort plan derive; refusing the setup")
    return out


def _refuse_cohort_record(record, what):
    """Named refusal for the steps a cohort vault has no driver
    for yet. Setup, funding and the refund are real; settlement
    completion in this driver is still the single-oracle
    attestation over the 301-step grid, and a roll spends that
    grid's payout -- running either against an SFDC record
    would crash on the missing announcement at best and invent
    a per-vault outcome at worst, so both refuse by name until
    their cohort steps are wired (cohort_driver.accept_reveal
    and the Rust complete_cohort_cet exist; the WP5 recording,
    broadcast/confirm binding and roll-from-cohort-CET do not)."""
    if record.get("oracle_mode") == "cohort" \
            or record.get("cohort_set_id"):
        raise Wp5Error(
            f"{what} is not wired for a cohort vault (cohort "
            f"{record.get('cohort_set_id')}); this driver's "
            "complete/roll are the single-oracle 301-step steps, "
            "and a cohort CET settles from the pinned tiers' "
            "reveal, not a per-vault attestation -- refusing by "
            "name rather than inventing one (the signed refund "
            "at its locktime remains the recorded exit)")


def verify_cohort_setup(run_dir, *, currency, tier_pubkeys=None):
    """Reopen a cohort vault and re-verify pin, record and blob.

    Nothing recorded is trusted: the journal replays and the
    pin re-verifies against the tier keys (the caller's when
    supplied, else the stored ones, the stated journal bound);
    the record must name that pin, the standardized terms
    (created exactly one week before the cohort maturity), the
    scaled mint inside this driver's cap and the vault id those
    terms hash to, and carry no per-vault announcement; the
    SFDC blob must be the recorded bytes by hash and length;
    and the Rust secret-free decoder re-derives the plan,
    points, transactions and fees and verifies both tier grids
    and the refund, its figures then judged against the
    independent Python plan and the recording. Tampering with
    the pin, the record or one signature byte refuses."""
    _check_currency(currency)
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = _load_state(state_path)
    record = _vault_record(state, currency, state_path)
    journal = _cohort_journal(state, tier_pubkeys)
    pin = journal.pin(currency) if journal is not None else None
    if pin is None:
        raise Wp5Error(f"no cohort pin for {currency}; this is "
                       "not a cohort vault to reopen")
    if record.get("oracle_mode") != "cohort" \
            or record.get("cohort_set_id") != pin["cohort_set_id"] \
            or record.get("leverage_class") != "2x" \
            or pin["leverage_class"] != "2x":
        raise Wp5Error(
            "vault record is not the 2x cohort vault of the "
            f"pinned cohort {pin['cohort_set_id']} (mode "
            f"{record.get('oracle_mode')!r}, set "
            f"{record.get('cohort_set_id')!r}, class "
            f"{record.get('leverage_class')!r}); refusing")
    if "announcement_file" in record:
        raise Wp5Error("cohort record carries a per-vault "
                       "announcement file; a cohort vault has "
                       "none, refusing the corrupted recording")
    p0 = _require_int("recorded P0", _field(record, "p0_cents"), 1)
    mint, collateral = scaled_mint(p0, currency)
    created_at = pin["maturity"] - lifecycle.MATURITY_SECONDS
    for name, value in (
            ("mint_cents", mint),
            ("collateral_sats_per_side", collateral),
            ("total_sats", 2 * collateral),
            ("created_at", created_at),
            ("maturity", pin["maturity"]),
            ("minted_at", pin["minted_at"]),
            ("cet_fee_sats", CET_FEE_SATS),
            ("refund_fee_each_sats", REFUND_FEE_EACH_SATS)):
        if not _is_int(record.get(name)) or record[name] != value:
            raise Wp5Error(
                f"recorded {name} is {record.get(name)!r}, not "
                f"the {value} the pin and this driver's caps "
                "derive; refusing a corrupted recording")
    try:
        vault_id = lifecycle.vault_id_hex(
            bytes.fromhex(record["user_pubkey"]),
            bytes.fromhex(record["hp_pubkey"]), currency, p0,
            mint, created_at)
    except (KeyError, TypeError, ValueError) as exc:
        raise Wp5Error(f"recorded party keys do not name a "
                       f"vault: {exc}") from exc
    if record.get("vault_id") != vault_id:
        raise Wp5Error("recorded vault id does not recompute "
                       "from the recorded terms; refusing")
    _terms, plan = _cohort_plan(p0, mint)
    if record.get("cet_count_per_tier") != len(plan) \
            or record.get("bucket_min") != plan[0]["bucket"] \
            or record.get("bucket_max") != plan[-1]["bucket"]:
        raise Wp5Error("recorded CET count/buckets are not the "
                       "independent Python cohort plan's; "
                       "refusing")
    setup_path = Path(_field(record, "setup_file"))
    try:
        blob = setup_path.read_bytes()
    except OSError as exc:
        raise Wp5Error(f"cohort setup blob unreadable: {exc}") \
            from exc
    # SFDC v1 layout (cohort_tx.rs): 74-byte header + 64 of
    # outpoint/fees/locktime + one 69-byte record per CET per
    # tier + the 64-byte refund signature. The exact length for
    # this plan, checked before the decoder sees it.
    expected_bytes = 74 + 64 + 2 * len(plan) * 69 + 64
    digest = hashlib.sha256(blob).hexdigest()
    if not blob.startswith(b"SFDC") \
            or len(blob) != expected_bytes \
            or record.get("setup_bytes") != len(blob) \
            or record.get("setup_sha256") != digest:
        raise Wp5Error(
            "cohort setup blob is not the recorded SFDC setup "
            f"({len(blob)} bytes, plan implies {expected_bytes}, "
            f"hash {'matches' if record.get('setup_sha256') == digest else 'differs'}"
            "); refusing a swapped or tampered blob")
    out = _run_rust([
        "verify-cohort-setup", currency.lower(), str(p0),
        str(mint), str(created_at), record["user_pubkey"],
        record["hp_pubkey"], *_cohort_rust_args(pin),
        str(setup_path)])
    if out.get("verified") != "true":
        raise Wp5Error("Rust cohort gate did not verify the blob")
    _check_cohort_rust_out(
        out, what="verify-cohort-setup", pin=pin,
        vault_id=vault_id, created_at=created_at,
        collateral=collateral, plan=plan,
        funding_txid=record.get("funding_txid"),
        refund_txid=record.get("refund_txid"))
    for name, value in (("funding_vout", 0),
                        ("cet_fee_sats", CET_FEE_SATS),
                        ("refund_user_fee_sats",
                         REFUND_FEE_EACH_SATS),
                        ("refund_hp_fee_sats",
                         REFUND_FEE_EACH_SATS),
                        ("setup_bytes", len(blob))):
        if _rust_int(out, name, "verify-cohort-setup") != value:
            raise Wp5Error(
                f"SFDC blob carries {name}={out.get(name)!r}, "
                f"not the recorded/agreed {value}; refusing")
    return {"currency": currency, "verified": True,
            "cohort_set_id": pin["cohort_set_id"],
            "vault_id": vault_id, "maturity": pin["maturity"],
            "created_at": created_at,
            "minted_at": pin["minted_at"],
            "cet_count_per_tier": len(plan),
            "cet_count": 2 * len(plan),
            "bucket_min": plan[0]["bucket"],
            "bucket_max": plan[-1]["bucket"],
            "total_sats": 2 * collateral,
            "funding_txid": record["funding_txid"],
            "refund_txid": record["refund_txid"],
            "setup_bytes": len(blob),
            "setup_sha256": record["setup_sha256"],
            "status": record.get("status")}


def setup_vault(run_dir, *, currency, p0_cents, user_utxo, hp_utxo,
                user_change_script, hp_change_script,
                created_at=None, oracle_secret=None,
                tx_status_fn=None, grid_version=1, insurance=None):
    """Build one vault's setup and record it in run_dir/state.json.

    Both funding UTXO specs are verified on chain first
    (`_verify_utxo_on_chain`); a spec the chain does not confirm
    exactly refuses before any nonce/announcement file exists."""
    _check_currency(currency)
    try:
        lifecycle.require_grid_version(grid_version)
    except ValueError as exc:
        raise Wp5Error(str(exc)) from exc
    if created_at is not None:
        _require_int("created_at", created_at, 0, 2 ** 64 - 1)
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    state_path = run_dir / "state.json"
    state = {"vaults": {}}
    if state_path.exists():
        state = _load_state(state_path)
    if currency in state["vaults"]:
        raise Wp5Error(f"{currency} vault already set up in "
                       f"{state_path}; refusing to replace it")
    journal = _cohort_journal(state)
    pin = journal.pin(currency) if journal is not None else None
    if insurance is not None and pin is None:
        raise Wp5Error(
            "insured terms v2 are a cohort epoch (DECISIONS.md "
            "section 43); without a cohort pin there is no epoch "
            "to insure into, refusing rather than attaching a "
            "fund output to a per-vault announcement")
    if pin is not None:
        # A15: the pin is consumed by the cohort path below,
        # never by the per-vault announcement further down --
        # that fallback would be the leak returning silently.
        # The cases the cohort path does not cover still refuse
        # by name, before any chain read or file: a 1.5x pin
        # (pin-cohort refuses one, but a journal written by
        # another tool could carry it; this driver's caps and
        # Rust modes are 2x), a single-oracle secret offered for
        # a threshold cohort, and a creation time that is not
        # the standardized terms time. That last one is the
        # price of the cohort, stated plainly: terms mature
        # exactly one week after creation (terms.rs), so a
        # cohort vault's created_at is its maturity minus a
        # week, at 00:00 UTC -- up to a day after the real mint
        # second the pin recorded as minted_at, never that
        # second itself. Both times are recorded; neither is
        # dressed as the other.
        if pin["leverage_class"] != "2x":
            raise Wp5Error(
                f"the WP5 driver is 2x only (slice B10); the "
                f"{currency} pin is {pin['leverage_class']!r} "
                "and its setup cannot be built here, refusing "
                "by name rather than building a 2x vault under "
                "a 1.5x pin")
        if grid_version == 2:
            raise Wp5Error(
                "grid v2 names the per-vault grid; the cohort "
                "table is its own already-geometric grid and the "
                "pin never named a version, refusing rather than "
                "renaming the vault under it")
        if oracle_secret is not None:
            raise Wp5Error(
                f"{currency} is pinned to threshold cohort "
                f"{pin['cohort_set_id']}; a single-oracle secret "
                "has no part in its setup, refusing rather than "
                "announcing a per-vault event beside the cohort")
        standardized = (pin["maturity"]
                        - lifecycle.MATURITY_SECONDS)
        if created_at is not None and created_at != standardized:
            raise Wp5Error(
                f"cohort terms are created exactly one week "
                f"before the cohort maturity ({standardized}, "
                f"00:00 UTC), not at {created_at}; the real "
                f"mint second is the pin's minted_at "
                f"({pin['minted_at']}), and a vault re-timed to "
                "it would have no cohort, refusing")
    nonce_path = run_dir / f"oracle-nonce-{currency.lower()}.key"
    ann_path = run_dir / f"announcement-{currency.lower()}.json"
    setup_path = run_dir / f"setup-{currency.lower()}.bin"
    orphans = [path.name for path in (nonce_path, ann_path,
                                      setup_path)
               if path.exists()]
    if orphans:
        # A partial setup from an interrupted/older run: its
        # announcement may already have been shared, so never
        # silently overwrite its oracle nonce -- the operator
        # inspects and removes the orphans by hand first.
        raise Wp5Error(
            f"orphaned partial {currency} setup files {orphans} "
            f"in {run_dir} with no vault in state; inspect and "
            "remove them manually before retrying setup")
    _verify_utxo_on_chain(user_utxo, "user", tx_status_fn)
    _verify_utxo_on_chain(hp_utxo, "hp", tx_status_fn)
    if pin is not None:
        # The cohort setup. No oracle nonce is generated, no
        # announcement is made or written, and nothing with the
        # vault id in it is oracle material: the tiers announced
        # this cohort before the vault existed and learn no
        # vault id, entry, notional or party from it (funding
        # amounts and timing stay public on chain --
        # non-singling-out by the oracle, not anonymity). The
        # Rust mode pre-signs both variable-length tier grids
        # and the one refund under the pinned points, passes its
        # secret-free reopening gate over the exact SFDC bytes
        # before writing them, and draws fresh MuSig2 session
        # seeds, because standardized terms can reproduce a
        # vault id a deterministic seed would reuse nonces
        # under. Caps and fees are this driver's, unchanged.
        created_at = pin["maturity"] - lifecycle.MATURITY_SECONDS
        maturity = pin["maturity"]
        mint, collateral = scaled_mint(p0_cents, currency)
        _terms, plan = _cohort_plan(p0_cents, mint)
        keys = _ensure_party_keys(run_dir)
        vault_id = lifecycle.vault_id_hex(
            bytes.fromhex(keys["user"]["pubkey"]),
            bytes.fromhex(keys["hp"]["pubkey"]), currency,
            p0_cents, mint, created_at)
        # Priced (and dust-refused) before Rust runs or any file
        # exists: the premium is the ledger's, and the builder
        # must agree with it below.
        insured = (_insurance_plan(insurance, p0_cents=p0_cents,
                                   mint_cents=mint,
                                   vault_id=vault_id)
                   if insurance is not None else None)
        try:
            out = _run_rust([
                "cohort-setup", currency.lower(), str(p0_cents),
                str(mint), str(created_at),
                keys["user"]["secret_file"],
                keys["hp"]["secret_file"], *_cohort_rust_args(pin),
                str(CET_FEE_SATS),
                str(maturity + REFUND_GRACE_SECONDS),
                str(REFUND_FEE_EACH_SATS),
                str(FUNDING_FEE_EACH_SATS),
                user_utxo, hp_utxo, user_change_script,
                hp_change_script, str(setup_path),
                *(_insured_rust_args(insured) if insured else [])])
            if insured is not None:
                _check_insured_rust_out(out, insured, "cohort-setup")
            _check_cohort_rust_out(
                out, what="cohort-setup", pin=pin,
                vault_id=vault_id, created_at=created_at,
                collateral=collateral, plan=plan)
            blob = setup_path.read_bytes()
            expected_bytes = 74 + 64 + 2 * len(plan) * 69 + 64
            if not blob.startswith(b"SFDC") \
                    or len(blob) != expected_bytes \
                    or _rust_int(out, "setup_bytes",
                                 "cohort-setup") != len(blob):
                raise Wp5Error(
                    "cohort setup file is not the SFDC blob this "
                    f"plan implies ({len(blob)} bytes, expected "
                    f"{expected_bytes}); refusing")
            record = {
                "currency": currency, "oracle_mode": "cohort",
                "leverage_class": "2x",
                "cohort_set_id": pin["cohort_set_id"],
                "p0_cents": p0_cents, "mint_cents": mint,
                "created_at": created_at,
                "minted_at": pin["minted_at"],
                "maturity": maturity, "vault_id": vault_id,
                "collateral_sats_per_side": collateral,
                "total_sats": 2 * collateral,
                "cet_count_per_tier": len(plan),
                "cet_count": 2 * len(plan),
                "bucket_min": plan[0]["bucket"],
                "bucket_max": plan[-1]["bucket"],
                "user_pubkey": keys["user"]["pubkey"],
                "hp_pubkey": keys["hp"]["pubkey"],
                "setup_file": str(setup_path),
                "setup_bytes": len(blob),
                "setup_sha256": hashlib.sha256(blob).hexdigest(),
                "funding_txid": out["funding_txid"],
                "funding_psbt": out["funding_psbt"],
                "vault_address": out["vault_address"],
                "vault_script_hex": out["vault_script_hex"],
                "user_payout_script_hex":
                    out["user_payout_script_hex"],
                "hp_payout_script_hex":
                    out["hp_payout_script_hex"],
                "refund_txid": out["refund_txid"],
                "refund_tx_hex": out["refund_tx_hex"],
                "cet_fee_sats": CET_FEE_SATS,
                "refund_fee_each_sats": REFUND_FEE_EACH_SATS,
                "funding_fee_each_sats": FUNDING_FEE_EACH_SATS,
                "user_utxo": user_utxo, "hp_utxo": hp_utxo,
                "user_change_script_hex": user_change_script,
                "hp_change_script_hex": hp_change_script,
                "status": "setup-built-not-broadcast",
            }
            if insured is not None:
                record["insurance"] = insured
            if currency == "BRL":
                record["p0_price_source"] = \
                    "live-btc-brl-spot-median (operator-supplied)"
                record["settlement_price_source"] = \
                    "ptax-derived-fix (operator-supplied at complete)"
            state["vaults"][currency] = record
            _save_state(state_path, state)
        except BaseException:
            # As the per-vault path: a failed build strands no
            # blob the exclusive write would then defend forever.
            # There is no nonce or announcement to remove.
            setup_path.unlink(missing_ok=True)
            raise
        return record
    created_at = int(time.time()) if created_at is None else created_at
    mint, collateral = scaled_mint(p0_cents, currency)
    keys = _ensure_party_keys(run_dir)
    user_pk = bytes.fromhex(keys["user"]["pubkey"])
    hp_pk = bytes.fromhex(keys["hp"]["pubkey"])
    vault_id = lifecycle.vault_id_hex(user_pk, hp_pk, currency,
                                      p0_cents, mint, created_at,
                                      grid_version=grid_version)
    maturity = created_at + lifecycle.MATURITY_SECONDS
    oracle_secret = load_oracle_secret() if oracle_secret is None \
        else oracle_secret
    # A failed setup (bad UTXO, Rust refusal, vault-id
    # disagreement) must not strand its nonce/announcement/
    # setup file: the exclusive writes would make every
    # retry die on FileExistsError and the vault could
    # never be built. None of the three existed before
    # this attempt (orphan check above), and nothing was
    # recorded or broadcast, so removing them on failure
    # leaves the operator free to fix the input and retry
    # with a fresh nonce. Party keys stay: they are reused
    # across vaults and carry no per-vault commitment.
    try:
        nonce_secret = dlc.generate_nonce_secret()
        _write_exclusive(nonce_path,
                         (nonce_secret.hex() + "\n").encode())
        ann = dlc.make_announcement(
            oracle_secret, nonce_secret,
            event_id=f"sfd-wp5-{currency.lower()}-{vault_id[:16]}",
            vault_id_hex=vault_id, currency=currency, maturity=maturity,
            now=created_at, grid_version=grid_version)
        failures = dlc.verify_announcement(ann)
        if failures:
            raise Wp5Error(f"announcement does not verify: {failures}")
        _write_exclusive(ann_path,
                         json.dumps(ann, indent=2, sort_keys=True).encode(),
                         mode=0o644)
        out = _run_rust([
            "setup", currency.lower(), str(p0_cents), str(mint),
            str(created_at), keys["user"]["secret_file"],
            keys["hp"]["secret_file"], ann["oracle_pubkey"],
            ann["nonce_pubkey"], str(CET_FEE_SATS),
            str(maturity + REFUND_GRACE_SECONDS),
            str(REFUND_FEE_EACH_SATS), str(FUNDING_FEE_EACH_SATS),
            user_utxo, hp_utxo, user_change_script, hp_change_script,
            str(setup_path), *_grid_rust_args(grid_version)])
        if out["vault_id"] != vault_id:
            raise Wp5Error("Rust vault id disagrees with the ledger's")
        if int(out["collateral_sats"]) != collateral:
            raise Wp5Error("Rust collateral disagrees with the plan")
        record = {
            "currency": currency, "p0_cents": p0_cents,
            "mint_cents": mint, "created_at": created_at,
            "maturity": maturity, "vault_id": vault_id,
            "collateral_sats_per_side": collateral,
            "user_pubkey": keys["user"]["pubkey"],
            "hp_pubkey": keys["hp"]["pubkey"],
            "announcement_file": str(ann_path),
            "setup_file": str(setup_path),
            "funding_txid": out["funding_txid"],
            "funding_psbt": out["funding_psbt"],
            "vault_address": out["vault_address"],
            "vault_script_hex": out["vault_script_hex"],
            "user_payout_script_hex": out["user_payout_script_hex"],
            "hp_payout_script_hex": out["hp_payout_script_hex"],
            "refund_txid": out["refund_txid"],
            "refund_tx_hex": out["refund_tx_hex"],
            "cet_fee_sats": CET_FEE_SATS,
            "refund_fee_each_sats": REFUND_FEE_EACH_SATS,
            "funding_fee_each_sats": FUNDING_FEE_EACH_SATS,
            "user_utxo": user_utxo, "hp_utxo": hp_utxo,
            "user_change_script_hex": user_change_script,
            "hp_change_script_hex": hp_change_script,
            "status": "setup-built-not-broadcast",
        }
        if grid_version == 2:
            record["grid_version"] = 2
        if currency == "BRL":
            # Section 3.5 price discipline, labelled on the
            # record so a later reader cannot mistake which
            # price P0 was: the live spot median at mint, with
            # settlement still owed at the PTAX-derived fix.
            # Operator-supplied, like every WP5 P0; this driver
            # verifies neither feed.
            record["p0_price_source"] = \
                "live-btc-brl-spot-median (operator-supplied)"
            record["settlement_price_source"] = \
                "ptax-derived-fix (operator-supplied at complete)"
        state["vaults"][currency] = record
        _save_state(state_path, state)
    except BaseException:
        for path in (nonce_path, ann_path, setup_path):
            path.unlink(missing_ok=True)
        raise
    return record


def discard_vault(run_dir, *, currency):
    """Discard a vault whose funding was never broadcast.

    A setup built against a wrong input (or at a stale price)
    could not be replaced: setup refuses a duplicate, and the
    only recovery was hand-editing state.json and deleting the
    nonce/announcement/setup files -- exactly the files whose
    careless deletion the orphan check guards. Discard is the
    explicit recovery, and it is narrow: only a vault still
    `setup-built-not-broadcast`, or `funding-verified-awaiting-
    broadcast` with no broadcast recorded, may go. Once a
    broadcast is recorded the funding may still confirm, and
    discarding would orphan a live vault and destroy the oracle
    nonce its CET grid needs; that refuses. The per-vault files
    are removed with the record (the announcement may have been
    shared, but with the nonce secret destroyed it can never be
    attested under); party keys stay, they are reused."""
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = _load_state(state_path)
    record = _vault_record(state, currency, state_path)
    if record.get("funding_broadcast_at") or record.get(
            "status") not in ("setup-built-not-broadcast",
                              "funding-verified-awaiting-broadcast"):
        raise Wp5Error(
            f"{currency} vault cannot be discarded (status "
            f"{record.get('status')}, funding broadcast "
            f"{'recorded' if record.get('funding_broadcast_at') else 'not recorded'}); "
            "only a never-broadcast setup may be discarded -- a "
            "broadcast funding may still confirm")
    del state["vaults"][currency]
    _save_state(state_path, state)
    removed = []
    for name in (f"oracle-nonce-{currency.lower()}.key",
                 f"announcement-{currency.lower()}.json",
                 f"setup-{currency.lower()}.bin"):
        path = run_dir / name
        if path.exists():
            path.unlink()
            removed.append(name)
    return {"currency": currency, "discarded_status":
            record.get("status"), "vault_id": record.get("vault_id"),
            "funding_txid": record.get("funding_txid"),
            "removed_files": removed}


def record_funding(run_dir, *, currency, tx_hex, user_utxo=None,
                   hp_utxo=None, user_change_script=None,
                   hp_change_script=None):
    """Verify the finalized funding tx against the agreed setup
    (Rust verify_final_funding_tx: exact inputs/outputs/fees and
    every witness) and mark it verified/ready in state. This is
    the pre-broadcast gate: it does not claim the tx reached the
    network (an Esplora /tx/<txid>/status read answers
    confirmed:false even for a txid that does not exist, so only
    a bound chain-tx read proves broadcast). Refuses a second
    recording; the txid must be the setup's."""
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = _load_state(state_path)
    record = _vault_record(state, currency, state_path)
    if record["status"] != "setup-built-not-broadcast":
        raise Wp5Error(
            f"{currency} funding already recorded "
            f"(status {record['status']}); refusing to replace it")
    if not isinstance(tx_hex, str) or not tx_hex.strip():
        raise Wp5Error("funding tx hex must be a non-empty string")
    user_utxo = user_utxo or record.get("user_utxo")
    hp_utxo = hp_utxo or record.get("hp_utxo")
    user_change_script = (user_change_script
                          or record.get("user_change_script_hex"))
    hp_change_script = (hp_change_script
                        or record.get("hp_change_script_hex"))
    if not all((user_utxo, hp_utxo, user_change_script,
                hp_change_script)):
        raise Wp5Error(
            "setup predates UTXO/change recording; pass "
            "--user-utxo/--hp-utxo/--user-change-script/"
            "--hp-change-script from the corroborated chain view")
    insured = _record_insurance(record)
    out = _run_rust([
        "verify-funding", currency.lower(), str(record["p0_cents"]),
        str(record["mint_cents"]), str(record["created_at"]),
        record["user_pubkey"], record["hp_pubkey"],
        str(record.get("funding_fee_each_sats",
                       FUNDING_FEE_EACH_SATS)),
        user_utxo, hp_utxo, user_change_script, hp_change_script,
        tx_hex.strip(),
        *(_insured_rust_args(insured) if insured else []),
        *_grid_rust_args(_record_grid_version(record))])
    if insured is not None:
        _check_insured_rust_out(out, insured, "verify-funding")
    if out.get("verified") != "true" \
            or out["funding_txid"] != record["funding_txid"]:
        raise Wp5Error("verified funding txid disagrees with setup")
    record.update({
        "user_utxo": user_utxo, "hp_utxo": hp_utxo,
        "user_change_script_hex": user_change_script,
        "hp_change_script_hex": hp_change_script,
        "funding_tx_hex": tx_hex.strip(),
        "funding_verified_at": int(time.time()),
        "status": "funding-verified-awaiting-broadcast",
    })
    _save_state(state_path, state)
    return record


def _parse_utxo_spec(spec, what):
    """Strict txid:vout:value:script gate for operator specs.

    Length-and-isdigit was not enough: a 64-character non-hex
    txid, an empty or non-hex script, a zero or over-21M-BTC
    value and a vout past u32 all parsed, and a Unicode digit
    leaked a raw ValueError from int(). The chain read would
    refuse most of these later, but the top-up builder turns a
    spec into transaction bytes (a non-hex txid or oversize
    vout crashed it with ValueError/OverflowError), and a spec
    this driver cannot even state must refuse by name here.
    Txid and script return canonical lowercase."""
    parts = spec.split(":") if isinstance(spec, str) else []
    if len(parts) != 4:
        raise Wp5Error(f"{what} UTXO spec is malformed: {spec!r}")
    txid, vout, value, script = parts
    def _hex(text):
        return bool(text) and len(text) % 2 == 0 and all(
            c in "0123456789abcdefABCDEF" for c in text)
    def _ascii_int(text):
        return bool(text) and all(c in "0123456789" for c in text)
    if len(txid) != 64 or not _hex(txid) \
            or not _ascii_int(vout) or not _ascii_int(value) \
            or not _hex(script) or len(script) > 20_000:
        raise Wp5Error(f"{what} UTXO spec is malformed: {spec!r}")
    vout, value = int(vout), int(value)
    if vout > 0xFFFFFFFE or not 1 <= value <= MAX_SATS:
        raise Wp5Error(
            f"{what} UTXO spec is out of range (vout {vout}, "
            f"value {value} sats): {spec!r}")
    return txid.lower(), vout, value, script.lower()


def confirm_funding(run_dir, *, currency, tx_status_fn=None):
    """Record corroborated on-chain confirmation of the funding.

    `record-funding` proves the signed tx matches the setup; it
    does not prove the tx reached the network, let alone
    confirmed -- a funding tx whose inputs were spent elsewhere,
    or that was simply never broadcast, verifies just as well.
    Completing a CET in that state burns the oracle nonce for
    one outcome against a vault that may never exist. This step
    runs the bound corroborated chain read (`chainview.tx_status`:
    quorum agreement, confirmed, complete input/output sets,
    header and sequences exact, funding output 0 still unspent)
    with every expectation derived from the recorded setup, and
    only then marks the vault `funding-confirmed`, which is what
    `complete` now requires. A not-ready view refuses and leaves
    the state untouched; repeating after confirmation returns
    the recording."""
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = _load_state(state_path)
    record = _vault_record(state, currency, state_path)
    if record.get("status") in ("funding-confirmed",
                                "cet-completed-awaiting-broadcast",
                                "cet-confirmed", "refund-confirmed"):
        return record
    if record.get("status") != "funding-verified-awaiting-broadcast":
        raise Wp5Error(
            f"{currency} funding is not verified (status "
            f"{record.get('status')}); run record-funding before "
            "confirm-funding")
    collateral = _require_int(
        "recorded collateral",
        _field(record, "collateral_sats_per_side"), 1, MAX_SATS)
    fee_each = _require_int(
        "recorded funding fee share",
        record.get("funding_fee_each_sats", FUNDING_FEE_EACH_SATS),
        0, MAX_SATS)
    expected_inputs = []
    expected_outputs = [(0, _field(record, "vault_script_hex"),
                         2 * collateral)]
    for vin, side in enumerate(("user", "hp")):
        prev_txid, prev_vout, value, script = _parse_utxo_spec(
            record.get(f"{side}_utxo"), side)
        expected_inputs.append((vin, prev_txid, prev_vout, script,
                                value))
        change = value - collateral - fee_each
        if change < 0:
            raise Wp5Error(
                f"recorded {side} UTXO does not cover collateral "
                "plus its fee share")
        if change > 0:
            expected_outputs.append(
                (len(expected_outputs),
                 _field(record, f"{side}_change_script_hex"),
                 change))
    read = tx_status_fn or chainview.tx_status
    try:
        view = read(
            _field(record, "funding_txid"), require_unspent_vout=0,
            expected_outputs=expected_outputs,
            expected_inputs=expected_inputs, expected_version=2,
            expected_locktime=0,
            expected_sequences=[0xFFFFFFFF, 0xFFFFFFFF])
    except chainview.ChainViewError as exc:
        raise Wp5Error(
            f"funding tx is not confirmed on chain: {exc}") from exc
    _check_chain_view(view, "funding", require_confirmation=True)
    if not view.get("ready"):
        raise Wp5Error(
            "funding tx is not confirmed on the corroborated "
            "view (confirmed="
            f"{(view.get('status') or {}).get('confirmed')}, "
            f"corroborated={view.get('corroborated')}, "
            f"errors={view.get('endpoint_errors')}); state "
            "unchanged, broadcast/wait and retry")
    record.update({
        "funding_confirmed_at": int(time.time()),
        "funding_confirmations": view["confirmations"],
        "funding_block_height": view["status"]["block_height"],
        "funding_block_hash": view["status"]["block_hash"],
        "funding_sources": view["sources"],
        "status": "funding-confirmed",
    })
    _save_state(state_path, state)
    return record


def _expected_cet_outputs(payout, total, agreed_fee=CET_FEE_SATS):
    """(user output, HP output, fee) the Rust CET must carry,
    derived here independently of Rust (cet_effective_fee_sats
    there): HP share covering fee + dust pays the agreed fee
    from its share, two outputs; otherwise one output, fee
    max(agreed, HP share) -- at the floor and tail 301 (HP 0)
    the user pays the 200-sat relay fee out of the whole vault,
    never a zero-fee transaction. Conservation by construction:
    outputs + fee == total."""
    if payout["hp_sats"] >= agreed_fee + TOPUP_MIN_CHANGE_SATS:
        return (payout["user_sats"],
                payout["hp_sats"] - agreed_fee, agreed_fee)
    fee = max(agreed_fee, payout["hp_sats"])
    return total - fee, 0, fee


def complete(run_dir, *, currency, p1_cents, oracle_secret=None):
    """Attest the settled step and complete its CET; returns hex.

    Refuses before the funding transaction is confirmed on
    chain (`confirm-funding`, which itself requires the
    `record-funding` verification): attesting burns the oracle
    nonce for one outcome forever, so completing against a
    setup whose funding was never broadcast/confirmed could
    strand the vault on that CET (or the refund) if the funding
    then never lands. The
    completed CET is recorded in state; repeating with the same
    settlement price returns the recording, a different price
    refuses instead of attempting a second outcome.

    For BRL, `p1_cents` must be the PTAX-derived settlement fix
    (WHITEPAPER.md section 3.5), never the live BTC/BRL spot
    median the mint executed at: the fix is what is owed, live
    spot is only where a mint/redeem executes. The driver
    cannot check the fix itself (the oracle leg / `attest
    --with-brl` is where it is derived and halted on), so it
    records the claimed source on the vault instead of letting
    a spot price pass unlabelled as a settlement."""
    # Strict before the repeat check too: an equal-valued float
    # settlement price is not the recorded integer outcome.
    _require_int("p1_cents", p1_cents, 1, 2 ** 64 - 1)
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = _load_state(state_path)
    record = _vault_record(state, currency, state_path)
    _refuse_cohort_record(record, "complete")
    if record.get("status") in ("cet-completed-awaiting-broadcast",
                                "cet-confirmed"):
        if record.get("settlement_p1_cents") != p1_cents:
            raise Wp5Error(
                f"{currency} CET already completed at settlement "
                f"{record.get('settlement_p1_cents')} cents; the "
                "oracle nonce is burned for that outcome, refusing "
                f"a second completion at {p1_cents} cents")
        return {"attestation": _field(record, "attestation"),
                "cet": _field(record, "cet"),
                "payout": _field(record, "payout")}
    if record.get("status") != "funding-confirmed":
        raise Wp5Error(
            f"{currency} funding is not confirmed on chain "
            f"(status {record.get('status')}); broadcast the "
            "verified funding tx and run confirm-funding before "
            "completing a CET -- attesting burns the oracle nonce")
    if record.get("refund_broadcast_at"):
        raise Wp5Error(
            f"{currency} refund was already broadcast "
            f"(at {record['refund_broadcast_at']} via "
            f"{record.get('refund_broadcast_via')}); completing a "
            "CET now would burn the oracle nonce for a settlement "
            "that conflicts with the refund spend -- run "
            "confirm-refund instead")
    total = 2 * _require_int(
        "recorded collateral",
        _field(record, "collateral_sats_per_side"), 1, MAX_SATS)
    # Tails included (C8 remainder 5a, 2026-12-17): 301 below
    # the floor, 302 above the cap, and the grid floor itself,
    # which this path used to refuse as a "zero-fee CET" -- it
    # never was one in Rust (the user pays the relay fee out of
    # the whole vault, regtest-confirmed on 301), and refusing
    # step 0 while settling the byte-identical 301 would be
    # incoherent. The order is the fix: the secret-free Rust
    # cross-check runs FIRST (decode re-derives and verifies the
    # whole setup; the row and actual outputs must match the
    # independently derived expectation), and only then does
    # dlc.attest burn the oracle nonce. A disagreement or a
    # tampered/pre-tail setup refuses with nothing attested.
    gv = _record_grid_version(record)
    # Every recorded field this gate needs is demanded by name
    # before anything runs: the tails made every positive price
    # reachable here, so a partial recording must refuse as a
    # Wp5Error, never leak a KeyError (hosted dispatch,
    # 2026-12-18), and never reach the nonce burn.
    p0_cents = _require_int("recorded p0_cents",
                            _field(record, "p0_cents"), 1, 2 ** 64 - 1)
    mint_cents = _require_int("recorded mint_cents",
                              _field(record, "mint_cents"),
                              1, 2 ** 64 - 1)
    created_at = _require_int("recorded created_at",
                              _field(record, "created_at"),
                              0, 2 ** 64 - 1)
    user_pubkey = _str_field(record, "user_pubkey")
    hp_pubkey = _str_field(record, "hp_pubkey")
    setup_file = _str_field(record, "setup_file")
    announcement_file = _str_field(record, "announcement_file")
    payout = lifecycle.outcome_for_price(p0_cents, mint_cents, total,
                                         p1_cents, grid_version=gv)
    rust_args = [currency.lower(), str(p0_cents), str(mint_cents),
                 str(created_at), user_pubkey, hp_pubkey, setup_file,
                 str(payout["step"]), *_grid_rust_args(gv)]
    checked = _run_rust(["check-cet", *rust_args])
    user_out, hp_out, fee = _expected_cet_outputs(payout, total)
    expected = {"step": payout["step"],
                "price_cents": payout["price_cents"],
                "user_sats": payout["user_sats"],
                "hp_sats": payout["hp_sats"],
                "outputs": 2 if hp_out else 1,
                "user_output_sats": user_out,
                "hp_output_sats": hp_out, "fee_sats": fee,
                "outcomes": lifecycle.OUTCOME_COUNT}
    got = {k: int(checked[k]) for k in expected
           if k in checked and checked[k].lstrip("-").isdigit()}
    if got != expected:
        raise Wp5Error(
            f"Rust pre-signed outcome {payout['step']} disagrees "
            f"with the derived payout ({got} != {expected}); "
            "nothing was attested, the oracle nonce is unburned")
    ann = _json_loads(Path(announcement_file).read_text(),
                      "announcement file")
    if dlc.announcement_grid(ann) != ("2x", gv):
        raise Wp5Error(
            f"announcement grid {ann.get('grid')!r} is not the "
            f"recorded vault's 2x grid v{gv}; nothing was attested, "
            "the oracle nonce is unburned")
    nonce_secret = bytes.fromhex(
        (run_dir / f"oracle-nonce-{currency.lower()}.key")
        .read_text().strip())
    oracle_secret = load_oracle_secret() if oracle_secret is None \
        else oracle_secret
    attestation = dlc.attest(
        ann, oracle_secret, nonce_secret, step=payout["step"],
        price_bps=payout["price_bps"], user_sats=payout["user_sats"],
        hp_sats=payout["hp_sats"],
        registry_path=str(run_dir / "used-nonces.json"))
    out = _run_rust(["complete", *rust_args],
                    stdin=attestation["secret"] + "\n")
    # Same expectation the pre-burn check proved (complete prints
    # the gross user row and the HP output); a mismatch now can
    # only be a driver/binary skew, and it still refuses loudly
    # instead of recording a settlement nobody derived.
    if int(out["user_sats"]) != payout["user_sats"] \
            or int(out["hp_sats"]) != hp_out \
            or int(out["user_output_sats"]) != user_out \
            or int(out["fee_sats"]) != fee:
        raise Wp5Error("completed CET payouts disagree with the "
                       "pre-checked outcome")
    if currency == "BRL":
        record["settlement_price_source"] = \
            "ptax-derived-fix (operator-supplied at complete)"
    record.update({
        "settlement_p1_cents": p1_cents,
        "attestation": attestation,
        "cet": out,
        "payout": payout,
        "cet_completed_at": int(time.time()),
        "status": "cet-completed-awaiting-broadcast",
    })
    _save_state(state_path, state)
    return {"attestation": attestation, "cet": out, "payout": payout}


def confirm_cet(run_dir, *, currency, tx_status_fn=None):
    """Record corroborated on-chain confirmation of the CET.

    `complete` proves the attested CET was built; it does not
    prove the CET reached the network, let alone confirmed --
    a completed CET that was never broadcast (or whose funding
    output was spent by the refund instead) leaves the vault
    unsettled while looking identical in state. This step runs
    the bound corroborated chain read (`chainview.tx_status`:
    quorum agreement, confirmed, complete input/output sets,
    header and sequence exact) with every expectation derived
    from the recorded setup and payout -- the single input is
    the funding outpoint paying the vault script 2*C, output 0
    pays the user payout script the grid's user share, output 1
    pays the HP payout script its share minus the CET fee --
    and only then marks the vault `cet-confirmed` (settled).
    A not-ready view refuses and leaves the state untouched;
    repeating after confirmation returns the recording."""
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = _load_state(state_path)
    record = _vault_record(state, currency, state_path)
    if record.get("status") == "cet-confirmed":
        return record
    if record.get("status") == "refund-confirmed":
        raise Wp5Error(
            f"{currency} vault already exited via refund "
            "(refund-confirmed); the CET can never confirm")
    if record.get("status") != "cet-completed-awaiting-broadcast":
        raise Wp5Error(
            f"{currency} CET is not completed (status "
            f"{record.get('status')}); run complete before "
            "confirm-cet")
    collateral = _require_int(
        "recorded collateral",
        _field(record, "collateral_sats_per_side"), 1, MAX_SATS)
    payout = _validated_payout(record)
    fee = _require_int("recorded CET fee",
                       record.get("cet_fee_sats", CET_FEE_SATS),
                       0, MAX_SATS)
    cet = _nested(record, "cet") or {}
    if payout["user_sats"] + payout["hp_sats"] != 2 * collateral:
        raise Wp5Error(
            "recorded payout does not conserve the vault total; "
            "refusing to confirm against it")
    # One output at the floor / tail 301 (user pays the relay
    # fee), two elsewhere -- the same derived expectation the
    # pre-burn cross-check proved, so a tail CET is confirmable
    # instead of stranded completed-but-unconfirmable.
    user_out, hp_out, _fee = _expected_cet_outputs(
        payout, 2 * collateral, fee)
    outputs = [(0, _field(record, "user_payout_script_hex"),
                user_out)]
    if hp_out:
        outputs.append((1, _field(record, "hp_payout_script_hex"),
                        hp_out))
    read = tx_status_fn or chainview.tx_status
    try:
        view = read(
            _field(cet, "cet_txid", "CET recording"),
            expected_outputs=outputs,
            expected_inputs=[
                (0, _field(record, "funding_txid"), 0,
                 _field(record, "vault_script_hex"),
                 2 * collateral)],
            expected_version=2, expected_locktime=0,
            expected_sequences=[0xFFFFFFFF])
    except chainview.ChainViewError as exc:
        raise Wp5Error(
            f"CET is not confirmed on chain: {exc}") from exc
    _check_chain_view(view, "CET", require_confirmation=True)
    if not view.get("ready"):
        raise Wp5Error(
            "CET is not confirmed on the corroborated view "
            "(confirmed="
            f"{(view.get('status') or {}).get('confirmed')}, "
            f"corroborated={view.get('corroborated')}, "
            f"errors={view.get('endpoint_errors')}); state "
            "unchanged, broadcast/wait and retry")
    record.update({
        "cet_confirmed_at": int(time.time()),
        "cet_confirmations": view["confirmations"],
        "cet_block_height": view["status"]["block_height"],
        "cet_block_hash": view["status"]["block_hash"],
        "cet_sources": view["sources"],
        "status": "cet-confirmed",
    })
    _save_state(state_path, state)
    return record


def confirm_refund(run_dir, *, currency, tx_status_fn=None):
    """Record corroborated on-chain confirmation of the refund.

    The refund was the one exit with no terminal recording:
    `broadcast --what refund` recorded the POST but left the
    vault `funding-confirmed` forever, so a refunded vault was
    indistinguishable from a live one and `complete` could still
    burn the oracle nonce completing a CET whose input the
    refund had already spent. This step runs the bound
    corroborated chain read (`chainview.tx_status`: quorum
    agreement, confirmed, complete input/output sets, header
    and sequence exact) with every expectation derived from the
    recorded setup -- the single input is the funding outpoint
    paying the vault script 2*C, outputs pay each payout script
    its collateral minus its refund fee share, locktime is
    maturity+grace, sequence 0xFFFFFFFE -- and only then marks
    the vault `refund-confirmed` (terminal). Allowed from
    `funding-confirmed` and from
    `cet-completed-awaiting-broadcast` (the refund can win the
    race against a completed-but-unconfirmed CET; whichever
    confirms first is the exit, and the other confirm then
    refuses). A not-ready view refuses and leaves the state
    untouched; repeating after confirmation returns the
    recording."""
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = _load_state(state_path)
    record = _vault_record(state, currency, state_path)
    if record.get("status") == "refund-confirmed":
        return record
    if record.get("status") == "cet-confirmed":
        raise Wp5Error(
            f"{currency} vault already settled via CET "
            "(cet-confirmed); the refund can never confirm")
    if record.get("status") not in (
            "funding-confirmed",
            "cet-completed-awaiting-broadcast"):
        raise Wp5Error(
            f"{currency} refund needs a confirmed funding "
            f"(status {record.get('status')}); run "
            "confirm-funding before confirm-refund")
    collateral = _require_int(
        "recorded collateral",
        _field(record, "collateral_sats_per_side"), 1, MAX_SATS)
    fee_each = _require_int(
        "recorded refund fee share",
        record.get("refund_fee_each_sats", REFUND_FEE_EACH_SATS),
        0, MAX_SATS)
    maturity = _require_int("recorded maturity",
                            _field(record, "maturity"), 0)
    if fee_each <= 0 or fee_each >= collateral:
        raise Wp5Error(
            "recorded refund fee share does not leave a positive "
            "payout per side; refusing to confirm against it")
    read = tx_status_fn or chainview.tx_status
    try:
        view = read(
            _field(record, "refund_txid"),
            expected_outputs=[
                (0, _field(record, "user_payout_script_hex"),
                 collateral - fee_each),
                (1, _field(record, "hp_payout_script_hex"),
                 collateral - fee_each)],
            expected_inputs=[
                (0, _field(record, "funding_txid"), 0,
                 _field(record, "vault_script_hex"),
                 2 * collateral)],
            expected_version=2,
            expected_locktime=maturity
            + REFUND_GRACE_SECONDS,
            expected_sequences=[0xFFFFFFFE])
    except chainview.ChainViewError as exc:
        raise Wp5Error(
            f"refund is not confirmed on chain: {exc}") from exc
    _check_chain_view(view, "refund", require_confirmation=True)
    if not view.get("ready"):
        raise Wp5Error(
            "refund is not confirmed on the corroborated view "
            "(confirmed="
            f"{(view.get('status') or {}).get('confirmed')}, "
            f"corroborated={view.get('corroborated')}, "
            f"errors={view.get('endpoint_errors')}); state "
            "unchanged, broadcast/wait and retry")
    record.update({
        "refund_confirmed_at": int(time.time()),
        "refund_confirmations": view["confirmations"],
        "refund_block_height": view["status"]["block_height"],
        "refund_block_hash": view["status"]["block_hash"],
        "refund_sources": view["sources"],
        "status": "refund-confirmed",
    })
    _save_state(state_path, state)
    return record


# Core's answers when the same signed tx is POSTed again -- the
# documented resolution after a broadcast whose outcome is unknown
# (timeout, dropped connection): the node already has it, in its
# mempool or in a block. Only these markers on an HTTP 400 count
# as already-known; any other 400 is a definitive rejection.
def _roll_plan_record(record, roll_fee_sats):
    """Exact WP6 roll arithmetic for a settled vault (pure).

    The reopened vault keeps the mint and reopens at the settled
    CET's grid price; its collateral is re-derived, never copied
    from the settled vault. The two CET payout outputs (HP share
    net of the CET fee) plus an HP top-up must fund the reopened
    total plus the explicit roll fee exactly -- a positive
    remainder is the top-up shape (`roll_tx`), a non-positive one
    is the withdrawal shape, named here so the operator funds the
    right UTXO (or none) instead of discovering it at signing."""
    _require_int("roll fee", roll_fee_sats, 1, MAX_SATS)
    _refuse_cohort_record(record, "a roll from a cohort CET")
    payout = _validated_payout(record)
    cet_fee = _require_int("recorded CET fee",
                           record.get("cet_fee_sats", CET_FEE_SATS),
                           0, MAX_SATS)
    maturity = _require_int("recorded maturity",
                            _field(record, "maturity"), 0)
    if lifecycle.is_tail_step(payout["step"]):
        raise Wp5Error(
            f"roll from a tail outcome ({payout['step']}) is "
            "refused: the tail carries no real reopening price "
            "(its price is the boundary, its bps a sentinel) -- "
            "the tail CET is the settlement; mint a fresh vault "
            "at a real price")
    if payout["hp_sats"] <= cet_fee:
        raise Wp5Error(
            "HP payout does not cover the CET fee; nothing to roll")
    reopened_p0 = payout["price_cents"]
    reopened_collateral = lifecycle.collateral_sats(
        reopened_p0, record["mint_cents"])
    user_in = payout["user_sats"]
    hp_in = payout["hp_sats"] - cet_fee
    required = (2 * reopened_collateral + roll_fee_sats
                - user_in - hp_in)
    # The trigger by STEP SET, never the bps label
    # (docs/early-v2-edge-council.md): on grid v2 a close at
    # exactly 0.7x P0 settles step 73, labelled 7,006 bps, and a
    # label test would call that settled trigger vault unrollable
    # until maturity. This driver is 2x only, judged above.
    trigger = lifecycle.is_trigger_step(
        payout["step"], "2x", _record_grid_version(record))
    return {
        "currency": record.get("currency"),
        "settled_vault_id": record.get("vault_id"),
        "step": payout["step"],
        "price_bps": payout["price_bps"],
        "reopened_p0_cents": reopened_p0,
        "mint_cents": record["mint_cents"],
        "reopened_collateral_sats_per_side": reopened_collateral,
        "reopened_total_sats": 2 * reopened_collateral,
        "user_payout_sats": user_in,
        "hp_payout_net_sats": hp_in,
        "cet_fee_sats": cet_fee,
        "roll_fee_sats": roll_fee_sats,
        "shape": "top-up" if required > 0 else "withdrawal",
        "hp_top_up_sats": required if required > 0 else 0,
        "hp_excess_sats": -required if required < 0 else 0,
        "trigger": trigger,
        "maturity": maturity,
        "due_at": None if trigger else maturity,
        "hp_payout_script_hex": record.get("hp_payout_script_hex"),
    }


def roll_plan(run_dir, *, currency, roll_fee_sats=ROLL_FEE_SATS,
              now=None):
    """Read-only WP6 roll plan for a cet-confirmed vault.

    Until now the exact top-up existed only inside the Rust roll
    builder, which refuses any top-up UTXO that is not already
    exactly right -- so the operator had to derive the amount by
    hand before funding the UTXO the builder would accept, the
    manual-roll operator error PHASE1_PLAN names as a risk. This
    prints the derived amount, the HP payout script it must pay,
    the shape, and when the roll is due (a +-30% trigger step, or
    maturity inside the band: both WP5 vaults settled near par,
    so their rolls are due only at maturity). Writes nothing."""
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = _load_state(state_path)
    record = _vault_record(state, currency, state_path)
    if record.get("status") != "cet-confirmed":
        raise Wp5Error(
            f"{currency} vault is not settled on chain (status "
            f"{record.get('status')}); confirm-cet before planning "
            "the roll -- the roll spends the CET payout outputs")
    plan = _roll_plan_record(record, roll_fee_sats)
    now = int(time.time()) if now is None else _require_int(
        "now", now, 0)
    plan["due"] = plan["trigger"] or now >= plan["maturity"]
    plan["now"] = now
    if _nested(record, "roll"):
        plan["roll_status"] = record["roll"].get("status")
        plan["roll_txid"] = record["roll"].get("roll_txid")
    return plan


def roll_setup(run_dir, *, currency, topup_utxo=None,
               roll_fee_sats=ROLL_FEE_SATS, reopened_created_at=None,
               oracle_secret=None, tx_status_fn=None):
    """Build the WP6 manual roll + reopened vault setup.

    Only a cet-confirmed vault rolls, only when due (trigger step
    or maturity -- the Rust builder enforces the same rule from
    the terms), in whichever shape the plan derives: top-up
    (price fell/par, HP funds the exact shortfall) or withdrawal
    (price rose, the HP excess returns as output 1 to the HP
    payout script -- the SATUSD leg settled at step 103 is this
    shape, and refusing it would strand the WP6 roll at
    maturity). A top-up UTXO passed for a withdrawal roll
    refuses by name. Both CET payout outputs -- the inputs every
    roll spends -- and the top-up UTXO (exact amount, HP payout
    script) verify on chain (bound corroborated read, confirmed
    and unspent) before any file exists, like setup's funding
    UTXOs: a payout already spent elsewhere must refuse here,
    not at broadcast.
    With no spec given, the confirmed recorded top-up's spec is
    used (topup-setup/record-topup/broadcast/confirm-topup);
    no confirmed top-up refuses by name instead of asking the
    operator to copy an outpoint by hand.
    The reopened vault gets a fresh oracle nonce/announcement
    (never the settled vault's: two attestations under one nonce
    leak the oracle secret), its whole CET grid and refund are
    pre-signed by the Rust `roll-setup` mode, and the signed
    roll passes the secret-free verify gate there. Records the
    roll under record["roll"]; broadcast/confirm are separate
    operator steps. A failed build removes the files it created,
    like setup; a second roll refuses."""
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = _load_state(state_path)
    record = _vault_record(state, currency, state_path)
    if record.get("roll"):
        raise Wp5Error(
            f"{currency} roll already built "
            f"({record['roll'].get('status')}, txid "
            f"{record['roll'].get('roll_txid')}); refusing a "
            "second roll setup")
    if record.get("status") != "cet-confirmed":
        raise Wp5Error(
            f"{currency} vault is not settled on chain (status "
            f"{record.get('status')}); confirm-cet before the "
            "roll -- the roll spends the CET payout outputs")
    plan = _roll_plan_record(record, roll_fee_sats)
    if plan["shape"] == "withdrawal" and topup_utxo is not None:
        raise Wp5Error(
            f"{currency} roll at step {plan['step']} is the "
            f"withdrawal shape (HP excess {plan['hp_excess_sats']} "
            "sats after the roll fee); there is no top-up input "
            "to pass -- run roll-setup without --topup-utxo")
    if plan["shape"] == "top-up" and topup_utxo is None:
        topup = _nested(record, "topup") or {}
        if topup.get("status") != "confirmed" \
                or not topup.get("utxo_spec"):
            raise Wp5Error(
                f"no confirmed {currency} top-up recorded "
                f"(top-up status {topup.get('status')}); fund it "
                "with topup-setup, record-topup, broadcast "
                "--what topup and confirm-topup, or pass "
                "--topup-utxo explicitly")
        topup_utxo = topup["utxo_spec"]
    reopened_created_at = (int(time.time())
                           if reopened_created_at is None
                           else _require_int(
                               "reopened_created_at",
                               reopened_created_at, 0, 2 ** 64 - 1))
    if not plan["trigger"] \
            and reopened_created_at < plan["maturity"]:
        raise Wp5Error(
            f"{currency} roll at step {plan['step']} "
            f"({plan['price_bps']} bps of P0) is not due before "
            f"maturity {plan['maturity']} (reopened_created_at "
            f"{reopened_created_at}); inside the +-30% band the "
            "vault rolls only at maturity -- run roll-plan for "
            "the exact shape to prepare meanwhile")
    if plan["shape"] == "top-up":
        _txid, _vout, value, script = _parse_utxo_spec(
            topup_utxo, "top-up")
        if value != plan["hp_top_up_sats"] \
                or script != record["hp_payout_script_hex"]:
            raise Wp5Error(
                f"top-up UTXO carries {value} sats to script "
                f"{script}; the roll needs exactly "
                f"{plan['hp_top_up_sats']} sats to the HP payout "
                f"script {record['hp_payout_script_hex']} -- fund "
                "that exact output first (roll-plan)")
        _verify_utxo_on_chain(topup_utxo, "top-up", tx_status_fn)
    cet_txid = record["cet"]["cet_txid"]
    _verify_utxo_on_chain(
        f"{cet_txid}:0:{plan['user_payout_sats']}:"
        f"{record['user_payout_script_hex']}",
        "user CET payout", tx_status_fn)
    _verify_utxo_on_chain(
        f"{cet_txid}:1:{plan['hp_payout_net_sats']}:"
        f"{record['hp_payout_script_hex']}",
        "HP CET payout", tx_status_fn)
    nonce_path = run_dir / f"roll-oracle-nonce-{currency.lower()}.key"
    ann_path = run_dir / f"roll-announcement-{currency.lower()}.json"
    setup_path = run_dir / f"roll-setup-{currency.lower()}.bin"
    orphans = [path.name for path in (nonce_path, ann_path,
                                      setup_path)
               if path.exists()]
    if orphans:
        raise Wp5Error(
            f"orphaned partial {currency} roll files {orphans} "
            f"in {run_dir} with no roll in state; inspect and "
            "remove them manually before retrying roll-setup")
    keys = _ensure_party_keys(run_dir)
    if keys["user"]["pubkey"] != record["user_pubkey"] \
            or keys["hp"]["pubkey"] != record["hp_pubkey"]:
        raise Wp5Error(
            "party keys in the run dir do not match the settled "
            "vault's keys; refusing to roll under other parties")
    user_pk = bytes.fromhex(record["user_pubkey"])
    hp_pk = bytes.fromhex(record["hp_pubkey"])
    gv = _record_grid_version(record)
    reopened_vault_id = lifecycle.vault_id_hex(
        user_pk, hp_pk, currency, plan["reopened_p0_cents"],
        record["mint_cents"], reopened_created_at,
        grid_version=gv)
    reopened_maturity = reopened_created_at \
        + lifecycle.MATURITY_SECONDS
    oracle_secret = (load_oracle_secret()
                     if oracle_secret is None else oracle_secret)
    try:
        nonce_secret = dlc.generate_nonce_secret()
        _write_exclusive(nonce_path,
                         (nonce_secret.hex() + "\n").encode())
        ann = dlc.make_announcement(
            oracle_secret, nonce_secret,
            event_id=f"sfd-wp6-roll-{currency.lower()}-"
                     f"{reopened_vault_id[:16]}",
            vault_id_hex=reopened_vault_id, currency=currency,
            maturity=reopened_maturity, now=reopened_created_at,
            grid_version=gv)
        failures = dlc.verify_announcement(ann)
        if failures:
            raise Wp5Error(
                f"announcement does not verify: {failures}")
        _write_exclusive(ann_path,
                         json.dumps(ann, indent=2,
                                    sort_keys=True).encode(),
                         mode=0o644)
        rust_args = [
            "roll-setup" if plan["shape"] == "top-up"
            else "roll-withdraw-setup",
            currency.lower(),
            str(record["p0_cents"]), str(record["mint_cents"]),
            str(record["created_at"]),
            keys["user"]["secret_file"], keys["hp"]["secret_file"],
            ann["oracle_pubkey"], ann["nonce_pubkey"],
            str(plan["cet_fee_sats"]), str(plan["step"]),
            record["cet"]["cet_txid"]]
        if plan["shape"] == "top-up":
            rust_args.append(topup_utxo)
        rust_args += [
            str(reopened_created_at), str(roll_fee_sats),
            str(reopened_maturity + REFUND_GRACE_SECONDS),
            str(REFUND_FEE_EACH_SATS), str(setup_path),
            *_grid_rust_args(gv)]
        out = _run_rust(rust_args)
        if out["reopened_vault_id"] != reopened_vault_id:
            raise Wp5Error(
                "Rust reopened vault id disagrees with the ledger's")
        if int(out["reopened_collateral_sats"]) \
                != plan["reopened_collateral_sats_per_side"] \
                or int(out["topup_sats"]) != plan["hp_top_up_sats"] \
                or out.get("shape") != plan["shape"] \
                or int(out.get("withdrawal_sats", -1)) \
                != plan["hp_excess_sats"]:
            raise Wp5Error(
                "Rust roll amounts disagree with the roll plan")
        roll = {
            "status": "roll-setup-built-not-broadcast",
            "settled_vault_id": record["vault_id"],
            "reopened_vault_id": reopened_vault_id,
            "reopened_p0_cents": plan["reopened_p0_cents"],
            "reopened_collateral_sats_per_side":
                plan["reopened_collateral_sats_per_side"],
            "reopened_created_at": reopened_created_at,
            "reopened_maturity": reopened_maturity,
            "step": plan["step"],
            "cet_txid": record["cet"]["cet_txid"],
            "shape": plan["shape"],
            "topup_utxo": topup_utxo if plan["shape"] == "top-up"
            else None,
            "hp_top_up_sats": plan["hp_top_up_sats"],
            "hp_excess_sats": plan["hp_excess_sats"],
            "user_payout_sats": plan["user_payout_sats"],
            "hp_payout_net_sats": plan["hp_payout_net_sats"],
            "roll_fee_sats": roll_fee_sats,
            "roll_txid": out["roll_txid"],
            "roll_tx_hex": out["roll_tx_hex"],
            "vault_address": out["vault_address"],
            "vault_script_hex": out["vault_script_hex"],
            "refund_txid": out["refund_txid"],
            "refund_tx_hex": out["refund_tx_hex"],
            "announcement_file": str(ann_path),
            "setup_file": str(setup_path),
            "built_at": int(time.time()),
        }
        record["roll"] = roll
        _save_state(state_path, state)
    except BaseException:
        for path in (nonce_path, ann_path, setup_path):
            path.unlink(missing_ok=True)
        raise
    return roll


def _script_bytes(script_hex, what):
    try:
        script = bytes.fromhex(str(script_hex))
    except ValueError:
        script = b""
    if not script or len(script) > 10_000 \
            or script.hex() != str(script_hex).lower():
        raise Wp5Error(f"{what} script is not valid hex: "
                       f"{script_hex!r}")
    return script


def _varint(value):
    if value < 0xFD:
        return bytes([value])
    if value <= 0xFFFF:
        return b"\xfd" + value.to_bytes(2, "little")
    if value <= 0xFFFFFFFF:
        return b"\xfe" + value.to_bytes(4, "little")
    return b"\xff" + value.to_bytes(8, "little")


def _txout_bytes(value_sats, script):
    return (value_sats.to_bytes(8, "little")
            + _varint(len(script)) + script)


def _topup_unsigned_tx(change_txid, change_vout, outputs):
    """Unsigned top-up tx bytes: version 2, locktime 0, the one
    change input at final sequence, outputs in recorded order."""
    tx = (2).to_bytes(4, "little") + _varint(1)
    tx += bytes.fromhex(change_txid)[::-1]
    tx += change_vout.to_bytes(4, "little")
    tx += _varint(0) + (0xFFFFFFFF).to_bytes(4, "little")
    tx += _varint(len(outputs))
    for value_sats, script in outputs:
        tx += _txout_bytes(value_sats, script)
    return tx + (0).to_bytes(4, "little")


def _topup_psbt_b64(unsigned_tx, change_value_sats, change_script):
    """BIP 174 PSBT carrying only the unsigned tx and the input's
    witnessUtxo, mirroring the funding PSBT: the wallet node sits
    at block 0 and does not know the change UTXO, so the
    witnessUtxo amount/script is what `walletprocesspsbt` signs
    against. Output maps are empty; no other global fields."""
    def key_value(key, value):
        return _varint(len(key)) + key + _varint(len(value)) + value

    psbt = b"psbt\xff"
    psbt += key_value(b"\x00", unsigned_tx) + b"\x00"
    psbt += key_value(
        b"\x01", _txout_bytes(change_value_sats, change_script))
    psbt += b"\x00"  # end of input map
    psbt += b"\x00\x00"  # two empty output maps
    return base64.b64encode(psbt).decode()


def _tx_txid(tx_hex):
    """Txid of a finalized tx hex, by locating the witness section.

    `chainview.parse_raw_tx` validates a tx against a txid it is
    given; record-topup must first derive the txid of the hex the
    operator hands back (and tell a repeat of the recorded tx
    from a different one), so this walks the input/output counts
    to strip marker/flag/witness and double-SHA256 the rest.
    Full validation stays with parse_raw_tx."""
    try:
        raw = bytes.fromhex(tx_hex) if isinstance(tx_hex, str) \
            else b""
    except ValueError:
        raw = b""
    if len(raw) < 10:
        raise Wp5Error(
            "top-up tx hex is not a parseable transaction")
    pos = 4
    segwit = raw[4:6] == b"\x00\x01"
    if segwit:
        pos = 6

    def varint():
        nonlocal pos
        first = raw[pos]
        pos += 1
        if first < 0xFD:
            return first
        size = {0xFD: 2, 0xFE: 4, 0xFF: 8}[first]
        if pos + size > len(raw):
            raise IndexError
        value = int.from_bytes(raw[pos:pos + size], "little")
        pos += size
        # Canonical varints only: a long-form count is a
        # different serialization of no real transaction, and
        # deriving a txid for it would name a tx no node accepts.
        if value < {2: 0xFD, 4: 0x10000, 8: 0x100000000}[size]:
            raise IndexError
        return value

    def skip(count):
        nonlocal pos
        pos += count
        if pos > len(raw):
            raise IndexError

    try:
        vin_start = pos
        input_count = varint()
        if input_count < 1:
            raise IndexError
        for _ in range(input_count):
            skip(36)
            skip(varint())
            skip(4)
        output_count = varint()
        if output_count < 1:
            raise IndexError
        for _ in range(output_count):
            skip(8)
            skip(varint())
        vin_vout_end = pos
        if segwit:
            for _ in range(input_count):
                for _ in range(varint()):
                    skip(varint())
        skip(4)
        if pos != len(raw):
            raise IndexError
    except (IndexError, KeyError) as exc:
        raise Wp5Error(
            "top-up tx hex is not a parseable transaction") from exc
    stripped = raw[:4] + raw[vin_start:vin_vout_end] + raw[-4:]
    digest = hashlib.sha256(hashlib.sha256(stripped).digest()).digest()
    return digest[::-1].hex()


def topup_setup(run_dir, *, currency, change_utxo,
                fee_sats=TOPUP_FEE_SATS, tx_status_fn=None):
    """Build the PSBT funding the exact HP top-up UTXO (WP6).

    roll-plan names the exact top-up and roll-setup refuses any
    UTXO that is not already exactly right, but until now nothing
    built the transaction that creates that UTXO: the operator
    hand-built it, the manual-roll operator error PHASE1_PLAN
    names. This builds it from the HP change UTXO (the EUR
    funding tx's HP change in the live run): output 0 pays the
    planned top-up (at the default roll fee) to the HP payout
    script, output 1 returns the remainder to the change script,
    the stated fee is the only difference. Only a cet-confirmed
    vault, only the top-up shape (the withdrawal shape refuses
    by name, never built as a top-up), and only once: a second
    topup-setup refuses naming the recorded status, same change
    UTXO or not, because two funded top-ups would strand one
    exact-amount UTXO the roll cannot spend. The change spec is
    verified on chain (`_verify_utxo_on_chain`: confirmed, exact
    script/value, unspent) before any state write, like setup's
    funding UTXOs -- a wrong asserted value would otherwise sign
    fine and fail only at broadcast. Change back must clear the
    330-sat dust limit; a remainder below it refuses with the
    numbers instead of folding dust into the fee. Records under
    record["topup"] and returns that summary, PSBT included: the
    operator signs it in the HP wallet (runbook section 5)."""
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = _load_state(state_path)
    record = _vault_record(state, currency, state_path)
    if record.get("status") != "cet-confirmed":
        raise Wp5Error(
            f"{currency} vault is not settled on chain (status "
            f"{record.get('status')}); confirm-cet before funding "
            "the roll top-up -- the amount derives from the "
            "settled payout")
    if record.get("topup"):
        raise Wp5Error(
            f"{currency} top-up already recorded (status "
            f"{record['topup'].get('status')}, amount "
            f"{record['topup'].get('amount_sats')} sats); "
            "refusing a second topup-setup -- two exact-amount "
            "UTXOs would strand one the roll cannot spend")
    plan = _roll_plan_record(record, ROLL_FEE_SATS)
    if plan["shape"] != "top-up":
        raise Wp5Error(
            f"{currency} roll at step {plan['step']} is the "
            f"withdrawal shape (HP excess {plan['hp_excess_sats']} "
            "sats after the roll fee); there is no top-up to fund")
    if not isinstance(fee_sats, int) or isinstance(fee_sats, bool) \
            or fee_sats <= 0:
        raise Wp5Error("top-up fee must be a positive integer of sats")
    change_txid, change_vout, change_value, change_script_hex = \
        _parse_utxo_spec(change_utxo, "top-up change")
    change_script = _script_bytes(change_script_hex,
                                  "top-up change")
    hp_script_hex = record["hp_payout_script_hex"]
    hp_script = _script_bytes(hp_script_hex, "HP payout")
    amount = plan["hp_top_up_sats"]
    change_sats = change_value - amount - fee_sats
    if change_sats < TOPUP_MIN_CHANGE_SATS:
        raise Wp5Error(
            f"top-up change UTXO carries {change_value} sats; "
            f"funding the {amount}-sat top-up plus the {fee_sats}-sat "
            f"fee leaves {change_sats} sats of change, below the "
            f"{TOPUP_MIN_CHANGE_SATS}-sat dust limit -- the change "
            f"UTXO must carry at least "
            f"{amount + fee_sats + TOPUP_MIN_CHANGE_SATS} sats")
    _verify_utxo_on_chain(change_utxo, "top-up change", tx_status_fn)
    unsigned = _topup_unsigned_tx(
        change_txid, change_vout,
        [(amount, hp_script), (change_sats, change_script)])
    topup = {
        "status": "psbt-built",
        "change_utxo": change_utxo,
        "fee_sats": fee_sats,
        "amount_sats": amount,
        "change_sats": change_sats,
        "hp_payout_script_hex": hp_script_hex,
        "psbt_b64": _topup_psbt_b64(unsigned, change_value,
                                    change_script),
        "txid": _tx_txid(unsigned.hex()),
        "built_at": int(time.time()),
    }
    record["topup"] = topup
    _save_state(state_path, state)
    return dict(topup)


def record_topup(run_dir, *, currency, tx_hex):
    """Verify the finalized top-up tx against the recorded setup.

    The HP wallet signs the PSBT and the operator finalizes it;
    what comes back is operator-handled hex, so nothing is
    recorded on trust: version 2, locktime 0, the single recorded
    change outpoint at final sequence, a non-empty witness, the
    implied fee exactly the recorded fee, and outputs exactly
    [top-up to the HP payout script, change to the change
    script] in order. Any mismatch refuses by name and leaves
    the state untouched -- a redirected or shaved output caught
    here is a re-sign; caught after broadcast it is a top-up
    UTXO the roll refuses. Repeating the same tx returns the
    recording; a different tx after recording refuses."""
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = _load_state(state_path)
    record = _vault_record(state, currency, state_path)
    topup = _nested(record, "topup")
    if not topup:
        raise Wp5Error(
            f"no {currency} top-up recorded; run topup-setup "
            "before record-topup")
    tx_hex = str(tx_hex).strip().lower()
    if not tx_hex or len(tx_hex) % 2 \
            or any(c not in "0123456789abcdef" for c in tx_hex):
        raise Wp5Error("top-up tx hex is not even-length hex")
    txid = _tx_txid(tx_hex)
    if topup.get("status") in ("recorded-awaiting-broadcast",
                               "confirmed"):
        if txid == topup.get("txid") and topup.get("tx_hex"):
            return dict(topup)
        raise Wp5Error(
            f"{currency} top-up already recorded (txid "
            f"{topup.get('txid')}, status {topup.get('status')}); "
            f"refusing a different top-up tx {txid}")
    if topup.get("status") != "psbt-built":
        raise Wp5Error(
            f"{currency} top-up is not awaiting its signed tx "
            f"(status {topup.get('status')}); refusing")
    try:
        parsed = chainview.parse_raw_tx(tx_hex, txid)
    except chainview.ChainViewError as exc:
        raise Wp5Error(
            f"top-up tx does not parse as {txid}: {exc}") from exc
    change_txid, change_vout, change_value, change_script_hex = \
        _parse_utxo_spec(topup["change_utxo"], "top-up change")
    if parsed["version"] != 2:
        raise Wp5Error(
            f"top-up tx version is {parsed['version']}, not 2; "
            "refusing")
    if parsed["locktime"] != 0:
        raise Wp5Error(
            f"top-up tx locktime is {parsed['locktime']}, not 0; "
            "refusing")
    inputs = parsed["inputs"]
    if len(inputs) != 1 or inputs[0].get("txid") != change_txid \
            or inputs[0].get("vout") != change_vout:
        raise Wp5Error(
            "top-up tx does not spend exactly the recorded "
            f"change outpoint {change_txid}:{change_vout} "
            f"(inputs {[(i.get('txid'), i.get('vout')) for i in inputs]}); "
            "refusing")
    if inputs[0]["sequence"] != 0xFFFFFFFF:
        raise Wp5Error(
            f"top-up tx input sequence is "
            f"{inputs[0]['sequence']:#010x}, not 0xffffffff; "
            "refusing")
    witness = inputs[0].get("witness")
    if not witness or not any(witness):
        raise Wp5Error(
            "top-up tx input carries no witness; the finalized "
            "tx must be signed (finalizepsbt) before recording")
    outputs = parsed["outputs"]
    implied_fee = change_value - sum(o["value_sats"]
                                     for o in outputs)
    if implied_fee != topup["fee_sats"]:
        raise Wp5Error(
            f"top-up tx implied fee is {implied_fee} sats, not "
            f"the recorded {topup['fee_sats']} sats; refusing")
    expected = [(topup["amount_sats"],
                 topup["hp_payout_script_hex"]),
                (topup["change_sats"], change_script_hex)]
    got = [(o["value_sats"], o["scriptpubkey"]) for o in outputs]
    if got != expected:
        raise Wp5Error(
            f"top-up tx outputs are {got}, not exactly "
            f"[({expected[0][0]} sats to the HP payout script), "
            f"({expected[1][0]} sats to the change script)] in "
            "order; refusing")
    if txid != topup.get("txid"):
        raise Wp5Error(
            f"top-up txid {txid} disagrees with the PSBT built "
            f"at topup-setup ({topup.get('txid')}); refusing")
    topup.update({
        "txid": txid,
        "tx_hex": tx_hex,
        "recorded_at": int(time.time()),
        "status": "recorded-awaiting-broadcast",
    })
    _save_state(state_path, state)
    return dict(topup)


def confirm_topup(run_dir, *, currency, tx_status_fn=None):
    """Record corroborated on-chain confirmation of the top-up.

    `record-topup` proves the signed tx matches the setup and
    `broadcast --what topup` records the POST; neither proves
    the exact-amount UTXO exists on chain. This runs the bound
    corroborated read (`chainview.tx_status`, like confirm-cet)
    with every expectation derived from the recording -- the
    single change outpoint in with its script/value, outputs
    exactly [top-up to the HP payout script, change back],
    version/locktime/sequence exact, output 0 still unspent --
    and only then marks the top-up `confirmed`, storing the
    UTXO spec roll-setup consumes by default. A not-ready view
    refuses and leaves the state untouched; repeating after
    confirmation returns the recording."""
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = _load_state(state_path)
    record = _vault_record(state, currency, state_path)
    topup = _nested(record, "topup")
    if not topup:
        raise Wp5Error(
            f"no {currency} top-up recorded; run topup-setup "
            "before confirm-topup")
    if topup.get("status") == "confirmed":
        return dict(topup)
    if topup.get("status") != "recorded-awaiting-broadcast":
        raise Wp5Error(
            f"{currency} top-up is not recorded (status "
            f"{topup.get('status')}); sign the PSBT and run "
            "record-topup, then broadcast --what topup, before "
            "confirm-topup")
    change_txid, change_vout, change_value, change_script_hex = \
        _parse_utxo_spec(_field(topup, "change_utxo",
                                "top-up recording"),
                         "top-up change")
    for name in ("amount_sats", "change_sats", "fee_sats"):
        _require_int(f"recorded top-up {name}",
                     _field(topup, name, "top-up recording"),
                     1, MAX_SATS)
    if topup["amount_sats"] + topup["change_sats"] \
            + topup["fee_sats"] != change_value:
        raise Wp5Error(
            "top-up recording does not conserve its change "
            "UTXO; refusing to confirm against it")
    read = tx_status_fn or chainview.tx_status
    try:
        view = read(
            topup["txid"], require_unspent_vout=0,
            expected_outputs=[
                (0, topup["hp_payout_script_hex"],
                 topup["amount_sats"]),
                (1, change_script_hex, topup["change_sats"])],
            expected_inputs=[
                (0, change_txid, change_vout, change_script_hex,
                 change_value)],
            expected_version=2, expected_locktime=0,
            expected_sequences=[0xFFFFFFFF])
    except chainview.ChainViewError as exc:
        raise Wp5Error(
            f"top-up tx is not confirmed on chain: {exc}") from exc
    _check_chain_view(view, "top-up", require_confirmation=True)
    if not view.get("ready"):
        raise Wp5Error(
            "top-up tx is not confirmed on the corroborated "
            "view (confirmed="
            f"{(view.get('status') or {}).get('confirmed')}, "
            f"corroborated={view.get('corroborated')}, "
            f"errors={view.get('endpoint_errors')}); state "
            "unchanged, broadcast/wait and retry")
    topup.update({
        "confirmed_at": int(time.time()),
        "confirmations": view["confirmations"],
        "block_height": view["status"]["block_height"],
        "block_hash": view["status"]["block_hash"],
        "sources": view["sources"],
        "utxo_spec": (f"{topup['txid']}:0:{topup['amount_sats']}:"
                      f"{topup['hp_payout_script_hex']}"),
        "status": "confirmed",
    })
    _save_state(state_path, state)
    return dict(topup)



def confirm_roll(run_dir, *, currency, tx_status_fn=None):
    """Record corroborated on-chain confirmation of the WP6 roll.

    `roll-setup` proves the signed roll matches the plan and
    `broadcast --what roll` records the POST; neither proves the
    reopened vault exists on chain. This runs the bound
    corroborated read with every expectation derived from the
    recording -- inputs exactly the two CET payouts (plus the
    exact top-up in that shape), outputs exactly the reopened
    vault funding output (plus the exact HP withdrawal in that
    shape), version/locktime/sequences exact, output 0 still
    unspent -- and only then marks the roll `roll-confirmed`:
    the reopened vault is live and its pre-signed CET grid /
    refund spend that output. A not-ready view refuses and
    leaves the state untouched; repeating after confirmation
    returns the recording."""
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = _load_state(state_path)
    record = _vault_record(state, currency, state_path)
    roll = _nested(record, "roll")
    if not roll:
        raise Wp5Error(
            f"no {currency} roll recorded; run roll-setup "
            "before confirm-roll")
    if roll.get("status") == "roll-confirmed":
        return dict(roll)
    if roll.get("status") != "roll-setup-built-not-broadcast" \
            or not roll.get("roll_tx_hex"):
        raise Wp5Error(
            f"{currency} roll is not built (status "
            f"{roll.get('status')}); run roll-setup, then "
            "broadcast --what roll, before confirm-roll")
    shape = roll.get("shape") or (
        "top-up" if roll.get("hp_top_up_sats") else "withdrawal")
    if shape not in ("top-up", "withdrawal"):
        # An unknown shape used to fall through both branches
        # and confirm against two inputs and one output, the
        # top-up or withdrawal leg simply dropped.
        raise Wp5Error(
            f"roll recording shape {shape!r} is not top-up or "
            "withdrawal; refusing to confirm against guessed "
            "expectations")
    payout = _nested(record, "payout") or {}
    user_in = roll.get("user_payout_sats", payout.get("user_sats"))
    hp_in = roll.get("hp_payout_net_sats")
    if hp_in is None and _is_int(payout.get("hp_sats")):
        hp_in = payout["hp_sats"] - _require_int(
            "recorded CET fee",
            record.get("cet_fee_sats", CET_FEE_SATS), 0, MAX_SATS)
    _require_int("recorded user CET payout", user_in, 1, MAX_SATS)
    _require_int("recorded HP CET payout", hp_in, 1, MAX_SATS)
    reopened = _require_int(
        "recorded reopened collateral",
        _field(roll, "reopened_collateral_sats_per_side",
               "roll recording"), 1, MAX_SATS)
    roll_fee = _require_int(
        "recorded roll fee",
        _field(roll, "roll_fee_sats", "roll recording"),
        1, MAX_SATS)
    inputs = [
        (0, _field(roll, "cet_txid", "roll recording"), 0,
         _field(record, "user_payout_script_hex"), user_in),
        (1, roll["cet_txid"], 1,
         _field(record, "hp_payout_script_hex"), hp_in)]
    if shape == "top-up":
        t_txid, t_vout, t_value, t_script = _parse_utxo_spec(
            _field(roll, "topup_utxo", "roll recording"), "top-up")
        inputs.append((2, t_txid, t_vout, t_script, t_value))
    outputs = [(0, _field(roll, "vault_script_hex",
                          "roll recording"), 2 * reopened)]
    if shape == "withdrawal":
        outputs.append((1, record["hp_payout_script_hex"],
                        _require_int(
                            "recorded HP excess",
                            _field(roll, "hp_excess_sats",
                                   "roll recording"),
                            0, MAX_SATS)))
    if sum(i[4] for i in inputs) - sum(o[2] for o in outputs) \
            != roll_fee:
        raise Wp5Error(
            "roll recording does not conserve its inputs minus "
            "the recorded roll fee; refusing to confirm against "
            "a corrupted recording")
    read = tx_status_fn or chainview.tx_status
    try:
        view = read(
            _field(roll, "roll_txid", "roll recording"),
            require_unspent_vout=0,
            expected_outputs=outputs, expected_inputs=inputs,
            expected_version=2, expected_locktime=0,
            expected_sequences=[0xFFFFFFFF] * len(inputs))
    except chainview.ChainViewError as exc:
        raise Wp5Error(
            f"roll tx is not confirmed on chain: {exc}") from exc
    _check_chain_view(view, "roll", require_confirmation=True)
    if not view.get("ready"):
        raise Wp5Error(
            "roll tx is not confirmed on the corroborated "
            "view (confirmed="
            f"{(view.get('status') or {}).get('confirmed')}, "
            f"corroborated={view.get('corroborated')}, "
            f"errors={view.get('endpoint_errors')}); state "
            "unchanged, broadcast/wait and retry")
    roll.update({
        "confirmed_at": int(time.time()),
        "confirmations": view["confirmations"],
        "block_height": view["status"]["block_height"],
        "block_hash": view["status"]["block_hash"],
        "sources": view["sources"],
        "status": "roll-confirmed",
    })
    _save_state(state_path, state)
    return dict(roll)


ALREADY_KNOWN_MARKERS = (
    "txn-already-in-mempool",
    "already in block chain",
    '"code":-27',
    '"code": -27',
)


def _post_tx(url, tx_hex):
    """POST one raw tx to an Esplora endpoint; (status, body).

    HTTP answers return normally (including 400 rejections);
    transport failures raise OSError so the caller can try the
    next endpoint -- the same signed tx is idempotent to re-POST.
    """
    request = urllib.request.Request(
        url, data=tx_hex.encode(), method="POST",
        headers={"User-Agent": chainview.FETCH_USER_AGENT,
                 "Content-Type": "text/plain"})
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            return resp.status, resp.read(8192).decode(
                "utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(8192).decode("utf-8", "replace")


def broadcast(run_dir, *, currency, what, post_fn=None, now=None):
    """Broadcast one recorded transaction (funding/CET/refund/top-up/roll).

    Until now broadcast was an ad-hoc operator POST of hex copied
    out of state: nothing recorded that it happened, a re-POST
    after an unknown outcome surfaced Core's already-known 400
    as a bare failure, and nothing stopped posting the refund
    before its locktime or a funding tx that had not passed
    `record-funding`. This command posts only the hex recorded
    in state, only from the status that proves its gate passed
    (funding verified, CET completed, refund at/after
    maturity+grace against a confirmed funding, top-up recorded
    against its PSBT, roll built by roll-setup), and records
    when/via which endpoint (nested in record["topup"] /
    record["roll"]) -- but never
    changes the vault status: only the bound corroborated reads
    (`confirm-funding` / `confirm-cet` / `confirm-refund` /
    `confirm-topup` / `confirm-roll`) prove confirmation, a
    lying or mistaken
    endpoint can record a broadcast, never settle a vault. An
    HTTP answer stops the attempt (a rejection or a pending
    approval on one endpoint is not rerouted around); only a
    transport failure (no answer) moves to the next endpoint,
    which is safe because re-posting the same signed tx is
    idempotent and Core's already-known answer is recorded as
    such. Repeating after confirmation returns the recording
    without posting."""
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    state = _load_state(state_path)
    record = _vault_record(state, currency, state_path)
    status = record.get("status")
    if what == "funding":
        if status in ("funding-confirmed",
                      "cet-completed-awaiting-broadcast",
                      "cet-confirmed", "refund-confirmed"):
            return record
        if status != "funding-verified-awaiting-broadcast" \
                or not record.get("funding_tx_hex"):
            raise Wp5Error(
                f"{currency} funding is not verified (status "
                f"{status}); run record-funding before broadcast")
        txid, tx_hex = record["funding_txid"], \
            record["funding_tx_hex"]
    elif what == "cet":
        if status == "cet-confirmed":
            return record
        if status != "cet-completed-awaiting-broadcast":
            raise Wp5Error(
                f"{currency} CET is not completed (status "
                f"{status}); run complete before broadcast")
        txid = record["cet"]["cet_txid"]
        tx_hex = record["cet"]["cet_tx_hex"]
    elif what == "refund":
        if status == "refund-confirmed":
            return record
        if status not in ("funding-confirmed",
                          "cet-completed-awaiting-broadcast"):
            raise Wp5Error(
                f"{currency} refund needs a confirmed, unsettled "
                f"vault (status {status}); refusing")
        locktime = _require_int("recorded maturity",
                                _field(record, "maturity"), 0) \
            + REFUND_GRACE_SECONDS
        now = int(time.time()) if now is None else _require_int(
            "now", now, 0)
        if now < locktime:
            raise Wp5Error(
                f"{currency} refund is timelocked until "
                f"{locktime} (now {now}); a node would reject it "
                "as non-final, refusing to post early")
        txid, tx_hex = record["refund_txid"], record["refund_tx_hex"]
    elif what == "topup":
        topup = _nested(record, "topup") or {}
        if topup.get("status") == "confirmed":
            return dict(topup)
        if topup.get("status") != "recorded-awaiting-broadcast" \
                or not topup.get("tx_hex"):
            raise Wp5Error(
                f"{currency} top-up is not recorded (top-up "
                f"status {topup.get('status')}); run topup-setup, "
                "sign/finalize, and record-topup before broadcast")
        txid, tx_hex = topup["txid"], topup["tx_hex"]
    elif what == "roll":
        roll = _nested(record, "roll") or {}
        if roll.get("status") == "roll-confirmed":
            return dict(roll)
        if roll.get("status") != "roll-setup-built-not-broadcast" \
                or not roll.get("roll_tx_hex"):
            raise Wp5Error(
                f"{currency} roll is not built (roll status "
                f"{roll.get('status')}); run roll-setup before "
                "broadcast --what roll")
        txid, tx_hex = roll["roll_txid"], roll["roll_tx_hex"]
    else:
        raise Wp5Error(f"unknown broadcast target {what!r}")
    post = post_fn or _post_tx
    failures = []
    for name, base in chainview.ENDPOINTS:
        try:
            code, body = post(f"{base}/tx", tx_hex)
        except OSError as exc:
            failures.append(f"{name}: {exc}")
            continue
        if not _is_int(code) or not isinstance(body, str):
            raise Wp5Error(
                f"{name} answered the {what} broadcast with a "
                "malformed response; outcome unknown, nothing "
                "recorded -- check the chain before retrying")
        already_known = code == 400 and any(
            marker in body.lower()
            for marker in ALREADY_KNOWN_MARKERS)
        if code == 200 and body.strip() != txid:
            raise Wp5Error(
                f"{name} answered 200 with {body.strip()[:80]!r}, "
                f"not the recorded {what} txid {txid}; outcome "
                "unknown, nothing recorded -- check the chain "
                "before retrying")
        if code != 200 and not already_known:
            raise Wp5Error(
                f"{name} rejected the {what} broadcast: HTTP "
                f"{code} {body.strip()[:300]!r}; nothing recorded")
        if what in ("topup", "roll"):
            record[what].update({
                "broadcast_at": int(time.time()),
                "broadcast_via": name,
                "broadcast_already_known": already_known,
            })
            _save_state(state_path, state)
            return dict(record[what])
        record.update({
            f"{what}_broadcast_at": int(time.time()),
            f"{what}_broadcast_via": name,
            f"{what}_broadcast_already_known": already_known,
        })
        _save_state(state_path, state)
        return record
    raise Wp5Error(
        f"no endpoint answered the {what} broadcast "
        f"({'; '.join(failures)}); outcome unknown, nothing "
        "recorded -- re-posting the same signed tx is safe")


# Fields `status` may print. State also holds raw transaction hex,
# the funding PSBT, scripts, file paths and the attestation (whose
# secret completes the CET); an operator summary must never echo
# those into a terminal log, so the summary is an allowlist, never
# a denylist over the record.
_STATUS_FIELDS = (
    "currency", "status", "vault_id", "p0_cents", "mint_cents",
    "collateral_sats_per_side", "created_at", "maturity",
    "vault_address", "funding_txid", "refund_txid",
    "funding_verified_at", "funding_broadcast_at",
    "funding_broadcast_via", "funding_broadcast_already_known",
    "funding_confirmed_at", "funding_confirmations",
    "funding_block_height", "funding_block_hash",
    "settlement_p1_cents", "cet_completed_at",
    "p0_price_source", "settlement_price_source",
    "cet_broadcast_at", "cet_broadcast_via",
    "cet_broadcast_already_known", "cet_confirmed_at",
    "cet_confirmations", "cet_block_height", "cet_block_hash",
    "refund_broadcast_at", "refund_broadcast_via",
    "refund_broadcast_already_known", "refund_confirmed_at",
    "refund_confirmations", "refund_block_height",
    "refund_block_hash",
    "oracle_mode", "leverage_class", "grid_version", "cohort_set_id",
    "minted_at", "total_sats", "cet_count_per_tier", "cet_count",
    "bucket_min", "bucket_max", "setup_bytes", "setup_sha256",
)


def _next_step(record):
    status = record.get("status")
    currency = record.get("currency")
    if status == "setup-built-not-broadcast":
        return ("sign the funding PSBT in both wallets, combine and "
                f"finalize, then record-funding --currency {currency}")
    if status == "funding-verified-awaiting-broadcast":
        if record.get("funding_broadcast_at"):
            return ("funding broadcast recorded; wait for "
                    f"confirmation, then confirm-funding "
                    f"--currency {currency}")
        return f"broadcast --currency {currency} --what funding"
    if status == "funding-confirmed":
        if record.get("refund_broadcast_at"):
            return ("refund broadcast recorded; wait for "
                    f"confirmation, then confirm-refund "
                    f"--currency {currency} (do not complete a CET "
                    "against the conflicting spend)")
        if record.get("oracle_mode") == "cohort":
            return ("cohort vault live; WP5 complete/roll are not "
                    "wired for the pinned tiers' reveal yet -- "
                    f"verify-cohort-setup --currency {currency} "
                    "re-checks the SFDC setup, and the signed "
                    "refund broadcasts at/after its locktime")
        return (f"complete --currency {currency} at the settlement "
                "price, or broadcast --what refund at/after the "
                "refund locktime if the oracle never attests")
    if status == "cet-completed-awaiting-broadcast":
        if record.get("cet_broadcast_at") \
                and record.get("refund_broadcast_at"):
            return ("both CET and refund broadcast; whichever "
                    "confirms first is the exit -- confirm-cet or "
                    f"confirm-refund --currency {currency}")
        if record.get("cet_broadcast_at"):
            return ("CET broadcast recorded; wait for confirmation, "
                    f"then confirm-cet --currency {currency}")
        if record.get("refund_broadcast_at"):
            return ("refund broadcast recorded against a completed "
                    "CET; wait for confirmation, then confirm-refund "
                    f"--currency {currency}")
        return f"broadcast --currency {currency} --what cet"
    if status == "cet-confirmed":
        roll = _nested(record, "roll") or {}
        if roll.get("status") == "roll-confirmed":
            return (f"roll confirmed ({roll.get('shape')} shape); "
                    "reopened vault live, WP6 roll complete")
        if roll.get("status") == "roll-setup-built-not-broadcast":
            if roll.get("broadcast_at"):
                return ("roll broadcast recorded; wait for "
                        "confirmation, then confirm-roll "
                        f"--currency {currency}")
            return f"broadcast --currency {currency} --what roll"
        topup = _nested(record, "topup") or {}
        topup_status = topup.get("status")
        if topup_status == "psbt-built":
            return ("sign the top-up PSBT in the HP wallet "
                    "(walletprocesspsbt sfd-hp), finalize, then "
                    f"record-topup --currency {currency}")
        if topup_status == "recorded-awaiting-broadcast":
            if topup.get("broadcast_at"):
                return ("top-up broadcast recorded; wait for "
                        "confirmation, then confirm-topup "
                        f"--currency {currency}")
            return f"broadcast --currency {currency} --what topup"
        if topup_status == "confirmed":
            return (f"top-up confirmed ({topup.get('amount_sats')} "
                    f"sats); roll-setup --currency {currency} "
                    "uses it by default, due at maturity "
                    f"{record.get('maturity')} (or now on a "
                    "trigger step)")
        if topup_status is not None:
            return (f"unknown top-up status {topup_status!r}; do "
                    "not act on this vault until the state is "
                    "understood")
        try:
            plan = _roll_plan_record(record, ROLL_FEE_SATS)
        except Wp5Error:
            return (f"settled; roll-plan --currency {currency} "
                    "for the exact HP top-up and when the roll "
                    "is due (trigger step or maturity)")
        if plan["shape"] != "top-up":
            return (f"settled; withdrawal shape (HP excess "
                    f"{plan['hp_excess_sats']} sats), no top-up "
                    f"to fund; roll-setup --currency {currency} "
                    "due at maturity "
                    f"{record.get('maturity')} (or now on a "
                    "trigger step)")
        return (f"settled; fund the exact HP top-up "
                f"{plan['hp_top_up_sats']} sats with topup-setup "
                f"--currency {currency} --change-utxo <HP change "
                "UTXO from the corroborated chain view>; roll "
                f"due at maturity {record.get('maturity')} (or "
                "now on a trigger step)")
    if status == "refund-confirmed":
        return "refund confirmed; terminal, nothing left"
    return (f"unknown status {status!r}; do not act on this vault "
            "until the state is understood")


def status_summary(run_dir, *, currency=None):
    """Read-only operator summary of the recorded vault(s).

    Until now the only way to see where a vault stood was reading
    state.json by hand -- the file that also holds raw tx hex, the
    funding PSBT and the attestation secret, exactly what should
    not be pasted into a terminal log -- or guessing which command
    to run next from the runbook. This prints an allowlisted
    summary per vault (status, txids, amounts, broadcast and
    confirmation recordings, refund locktime) plus the next
    operator step derived from the status and the broadcast
    recordings. It writes nothing and reads no secret file; a
    missing state file is an empty run, not an error, so a second
    operator can check before setup."""
    run_dir = Path(run_dir)
    state_path = run_dir / "state.json"
    if not state_path.exists():
        return {"vaults": {}, "next_step":
                "no vault set up yet; run setup (runbook section 5)"}
    state = _load_state(state_path)
    vaults = state.get("vaults") or {}
    if currency is not None and currency not in vaults:
        raise Wp5Error(f"no {currency} vault in {state_path}")
    summary = {}
    for name in sorted(vaults):
        if currency is not None and name != currency:
            continue
        record = vaults[name]
        entry = {field: record[field] for field in _STATUS_FIELDS
                 if field in record}
        if _is_int(record.get("maturity")):
            entry["refund_locktime"] = (record["maturity"]
                                         + REFUND_GRACE_SECONDS)
        cet = _nested(record, "cet") or {}
        if cet.get("cet_txid"):
            entry["cet_txid"] = cet["cet_txid"]
        payout = _nested(record, "payout") or {}
        for field in ("step", "user_sats", "hp_sats"):
            if field in payout:
                entry[f"payout_{field}"] = payout[field]
        topup = _nested(record, "topup") or {}
        for field in ("status", "txid", "amount_sats", "fee_sats",
                      "broadcast_at", "broadcast_via",
                      "broadcast_already_known", "confirmations",
                      "block_height", "block_hash"):
            if field in topup:
                entry[f"topup_{field}"] = topup[field]
        roll = _nested(record, "roll") or {}
        for field in ("status", "shape", "roll_txid",
                      "hp_top_up_sats", "hp_excess_sats",
                      "roll_fee_sats", "reopened_vault_id",
                      "reopened_p0_cents",
                      "reopened_collateral_sats_per_side",
                      "reopened_maturity", "broadcast_at",
                      "broadcast_via", "broadcast_already_known",
                      "confirmations", "block_height",
                      "block_hash"):
            if field in roll:
                entry[f"roll_{field}"] = roll[field]
        insurance = _nested(record, "insurance") or {}
        for field in ("version", "epoch_id", "premium_sats",
                      "fund_fee_vout", "insured_id"):
            if field in insurance:
                entry[f"insurance_{field}"] = insurance[field]
        entry["next_step"] = _next_step(record)
        summary[name] = entry
    return {"vaults": summary}


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="SFD WP5 Signet acceptance driver")
    parser.add_argument("--run-dir", default=str(DEFAULT_RUN_DIR))
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="scaled mint plan at attested P0s")
    p.add_argument("--p0-usd-cents", type=int, required=True)
    p.add_argument("--p0-eur-cents", type=int, required=True)
    p.add_argument("--p0-brl-cents", type=int,
                   help="optional SATBRL leg at the live BTC/BRL "
                        "spot median (WHITEPAPER 3.5)")
    s = sub.add_parser("setup", help="build one vault's setup")
    s.add_argument("--currency", choices=["USD", "EUR", "BRL"], required=True)
    s.add_argument("--p0-cents", type=int, required=True,
                   help="entry price; for BRL the live BTC/BRL "
                        "spot median (WHITEPAPER 3.5)")
    s.add_argument("--user-utxo", required=True,
                   help="txid:vout:value_sats:script_hex")
    s.add_argument("--hp-utxo", required=True)
    s.add_argument("--user-change-script", required=True)
    s.add_argument("--hp-change-script", required=True)
    s.add_argument("--insured-epoch-id",
                   help="insured terms v2 (DECISIONS 43): cohort "
                        "epoch id; requires a cohort pin and "
                        "--fund-script-hex. At the capped WP5 "
                        "scale the premium is dust and setup "
                        "refuses by name")
    s.add_argument("--fund-script-hex",
                   help="the epoch's n-of-n Taproot fund script")
    s.add_argument("--stability-rate-bps", type=int, default=300)
    s.add_argument("--recurring", action="store_true",
                   help="no mint slice (default: new vault)")
    s.add_argument("--roll-waived", action="store_true",
                   help="the section-5 ceiling does not charge "
                        "this epoch's roll")
    s.add_argument("--grid-version", type=int, choices=[1, 2],
                   default=1, help="1 = legacy linear grid "
                   "(default), 2 = geometric (DECISIONS 39); "
                   "per-vault only, a cohort pin refuses 2")
    d = sub.add_parser(
        "discard",
        help="discard a never-broadcast vault setup (wrong input/"
             "stale price recovery; refuses once broadcast)")
    d.add_argument("--currency", choices=["USD", "EUR", "BRL"], required=True)
    r = sub.add_parser("record-funding",
                       help="verify + record signed funding tx "
                            "(pre-broadcast gate)")
    r.add_argument("--currency", choices=["USD", "EUR", "BRL"], required=True)
    r.add_argument("--tx-hex", required=True)
    r.add_argument("--user-utxo")
    r.add_argument("--hp-utxo")
    r.add_argument("--user-change-script")
    r.add_argument("--hp-change-script")
    f = sub.add_parser(
        "confirm-funding",
        help="record corroborated on-chain funding confirmation "
             "(gate for complete)")
    f.add_argument("--currency", choices=["USD", "EUR", "BRL"], required=True)
    c = sub.add_parser("complete", help="attest + complete the CET")
    c.add_argument("--currency", choices=["USD", "EUR", "BRL"], required=True)
    c.add_argument("--p1-cents", type=int, required=True,
                   help="settlement price; for BRL the "
                        "PTAX-derived fix, not live spot "
                        "(WHITEPAPER 3.5)")
    k = sub.add_parser(
        "confirm-cet",
        help="record corroborated on-chain CET confirmation "
             "(settled)")
    k.add_argument("--currency", choices=["USD", "EUR", "BRL"], required=True)
    g = sub.add_parser(
        "confirm-refund",
        help="record corroborated on-chain refund confirmation "
             "(terminal exit)")
    g.add_argument("--currency", choices=["USD", "EUR", "BRL"], required=True)
    b = sub.add_parser(
        "broadcast",
        help="broadcast a recorded funding/CET/refund/top-up/roll tx "
             "(status-gated, idempotent re-post)")
    b.add_argument("--currency", choices=["USD", "EUR", "BRL"], required=True)
    b.add_argument("--what",
                   choices=["funding", "cet", "refund", "topup", "roll"],
                   required=True)
    rp = sub.add_parser(
        "roll-plan",
        help="read-only WP6 roll plan: exact HP top-up, shape, "
             "when due (trigger step or maturity)")
    rp.add_argument("--currency", choices=["USD", "EUR", "BRL"],
                    required=True)
    rp.add_argument("--roll-fee-sats", type=int,
                    default=ROLL_FEE_SATS)
    rs = sub.add_parser(
        "roll-setup",
        help="build WP6 manual roll + reopened vault setup "
             "(due-gated, top-up or withdrawal shape, CET "
             "payouts verified unspent on chain)")
    rs.add_argument("--currency", choices=["USD", "EUR", "BRL"],
                    required=True)
    rs.add_argument("--topup-utxo",
                    help="txid:vout:value_sats:script_hex "
                         "(default: the confirmed recorded top-up)")
    rs.add_argument("--roll-fee-sats", type=int,
                    default=ROLL_FEE_SATS)
    tu = sub.add_parser(
        "topup-setup",
        help="build the PSBT funding the exact HP roll top-up "
             "from the HP change UTXO (verified on chain first)")
    tu.add_argument("--currency", choices=["USD", "EUR", "BRL"],
                    required=True)
    tu.add_argument("--change-utxo", required=True,
                    help="txid:vout:value_sats:script_hex")
    tu.add_argument("--fee-sats", type=int, default=TOPUP_FEE_SATS)
    rt = sub.add_parser(
        "record-topup",
        help="verify + record the finalized top-up tx against "
             "the recorded PSBT setup (pre-broadcast gate)")
    rt.add_argument("--currency", choices=["USD", "EUR", "BRL"],
                    required=True)
    rt.add_argument("--tx-hex", required=True)
    ct = sub.add_parser(
        "confirm-topup",
        help="record corroborated on-chain top-up confirmation "
             "(stores the UTXO spec roll-setup uses by default)")
    ct.add_argument("--currency", choices=["USD", "EUR", "BRL"],
                    required=True)
    cr = sub.add_parser(
        "confirm-roll",
        help="record corroborated on-chain roll confirmation "
             "(reopened vault live)")
    cr.add_argument("--currency", choices=["USD", "EUR", "BRL"],
                    required=True)
    pc = sub.add_parser(
        "pin-cohort",
        help="choose + pin the vault-agnostic cohort a mint funds "
             "against (A15; setup then builds the cohort SFDC "
             "vault for that currency, never the per-vault path)")
    pc.add_argument("--currency", choices=["USD", "EUR", "BRL"],
                    required=True)
    pc.add_argument("--candidates-file", required=True,
                    help="JSON list of {tier: signed announcement} "
                         "pairs, however they arrived")
    pc.add_argument("--normal-tier-pubkey", required=True,
                    help="pinned compressed normal tier key, hex")
    pc.add_argument("--stress-tier-pubkey", required=True,
                    help="pinned compressed stress tier key, hex")
    vc = sub.add_parser(
        "verify-cohort-setup",
        help="reopen a cohort vault: replay the pin, re-derive "
             "the terms/plan, and run the Rust secret-free SFDC "
             "gate over both tier grids and the refund")
    vc.add_argument("--currency", choices=["USD", "EUR", "BRL"],
                    required=True)
    t = sub.add_parser(
        "status",
        help="read-only vault summary + next operator step "
             "(allowlisted; never prints tx hex/PSBT/secrets)")
    t.add_argument("--currency", choices=["USD", "EUR", "BRL"])
    args = parser.parse_args(argv)
    try:
        if args.cmd == "plan":
            result = plan(args.p0_usd_cents, args.p0_eur_cents,
                          args.p0_brl_cents)
        elif args.cmd == "setup":
            result = setup_vault(
                args.run_dir, currency=args.currency,
                p0_cents=args.p0_cents, user_utxo=args.user_utxo,
                hp_utxo=args.hp_utxo,
                user_change_script=args.user_change_script,
                hp_change_script=args.hp_change_script,
                grid_version=args.grid_version,
                insurance=(
                    {"epoch_id": args.insured_epoch_id,
                     "fund_script_hex": args.fund_script_hex,
                     "stability_rate_bps": args.stability_rate_bps,
                     "new_vault": not args.recurring,
                     "roll_charged": not args.roll_waived}
                    if args.insured_epoch_id is not None
                    or args.fund_script_hex is not None else None))
        elif args.cmd == "discard":
            result = discard_vault(args.run_dir,
                                   currency=args.currency)
        elif args.cmd == "record-funding":
            result = record_funding(
                args.run_dir, currency=args.currency,
                tx_hex=args.tx_hex, user_utxo=args.user_utxo,
                hp_utxo=args.hp_utxo,
                user_change_script=args.user_change_script,
                hp_change_script=args.hp_change_script)
        elif args.cmd == "confirm-funding":
            result = confirm_funding(args.run_dir,
                                     currency=args.currency)
        elif args.cmd == "complete":
            result = complete(args.run_dir, currency=args.currency,
                              p1_cents=args.p1_cents)
        elif args.cmd == "confirm-cet":
            result = confirm_cet(args.run_dir,
                                 currency=args.currency)
        elif args.cmd == "confirm-refund":
            result = confirm_refund(args.run_dir,
                                    currency=args.currency)
        elif args.cmd == "roll-plan":
            result = roll_plan(args.run_dir, currency=args.currency,
                               roll_fee_sats=args.roll_fee_sats)
        elif args.cmd == "roll-setup":
            result = roll_setup(args.run_dir, currency=args.currency,
                                topup_utxo=args.topup_utxo,
                                roll_fee_sats=args.roll_fee_sats)
        elif args.cmd == "topup-setup":
            result = topup_setup(args.run_dir,
                                 currency=args.currency,
                                 change_utxo=args.change_utxo,
                                 fee_sats=args.fee_sats)
        elif args.cmd == "record-topup":
            result = record_topup(args.run_dir,
                                  currency=args.currency,
                                  tx_hex=args.tx_hex)
        elif args.cmd == "confirm-topup":
            result = confirm_topup(args.run_dir,
                                   currency=args.currency)
        elif args.cmd == "confirm-roll":
            result = confirm_roll(args.run_dir,
                                  currency=args.currency)
        elif args.cmd == "pin-cohort":
            result = pin_cohort(
                args.run_dir, currency=args.currency,
                candidates=_json_loads(
                    Path(args.candidates_file).read_text(),
                    "candidates file"),
                tier_pubkeys={"normal": args.normal_tier_pubkey,
                              "stress": args.stress_tier_pubkey})
        elif args.cmd == "verify-cohort-setup":
            result = verify_cohort_setup(args.run_dir,
                                         currency=args.currency)
        elif args.cmd == "status":
            result = status_summary(args.run_dir,
                                    currency=args.currency)
        else:
            result = broadcast(args.run_dir, currency=args.currency,
                               what=args.what)
    except (Wp5Error, ValueError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
