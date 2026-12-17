# SFD Phase 1 WP5 preflight (PHASE1_PLAN.md WP7 runbook, step 0).
#
# One command that answers "can the WP5 acceptance run start?" with
# evidence instead of hand-copied state. Checks, in order:
#
#   1. tools      bitcoind / bitcoin-cli / cargo / rustc present
#                 (PATH, then ~/.local/bin and ~/.cargo/bin, same
#                 lookup as scripts/check_signet_env.py).
#   2. funding    both Signet wallets hold >= 241,111 confirmed sats
#                 in corroborated UTXOs (chainview.utxo_status;
#                 mempool never counts). The verdict re-derives
#                 from the per-wallet figures and UTXO set --
#                 exactly the two roles, each at its own WP1
#                 address and script, from a known endpoint,
#                 against the exact funding need, shortfall the
#                 arithmetic of confirmed, confirmed the sum of
#                 the confirmed UTXOs and the minimum of the
#                 per-endpoint "sources" figures with "source"
#                 naming an endpoint that reported that minimum,
#                 every confirmed UTXO counted in the contents
#                 (consensus-valid raw transaction: no duplicate
#                 inputs, no null prevout beside other inputs,
#                 coinbase scriptSig 2..100 bytes, outputs at
#                 most MAX_MONEY in total) and inclusion
#                 bindings, every listed UTXO
#                 counted spendable at the tip (no immature
#                 coinbase, none committing a different height
#                 than claimed -- BIP 34) and final in its
#                 claimed block (no
#                 locktime at or above that block), no outpoint
#                 in both
#                 wallets, one block identity across both, and
#                 no confirmed UTXO above any answering tip --
#                 never from the claimed "ready" flag alone.
#                 Readiness also re-derives corroboration:
#                 "sources" must name at least
#                 MIN_CORROBORATING_SOURCES known endpoints (the
#                 two-of-three quorum) and "bound_sources" at
#                 least one of them that completed the binding
#                 reads, so lone-endpoint figures
#                 at the full need report their balance but do
#                 not pass, and neither does agreement between
#                 endpoints none of which bound the set. The
#                 per-wallet "endpoint_errors" travel in the
#                 detail: a not-ready verdict that hid why the
#                 other endpoints did not answer (2026-12-15:
#                 mempool.space timing out, rbitcoin.space /tx/*
#                 hanging) left the operator blind. (Figures for the
#                 same address in both roles, from an invented
#                 source, hiding a lower endpoint figure behind a
#                 higher confirmed, or standing on one endpoint
#                 while the other errored, passed before the
#                 identity / cross-endpoint re-derivations; and
#                 the balance-only funding_status read ready on
#                 stats both endpoints invented over an empty
#                 UTXO set -- reproduced 2026-12-14 -- so the
#                 preflight now stands on the bound UTXO view
#                 the funding PSBT is built from.)
#   3. ledger     the local ledger, if it exists, replays cleanly
#                 (hash chain intact) AND re-derives: every
#                 status() flag empty. The chain alone does not
#                 make a record true -- a hand-appended live-mode
#                 "transfer" (chain recomputed) replayed cleanly
#                 while every lifecycle transition refused the
#                 ledger, so a chain-only check could call WP5
#                 ready on a ledger nothing may act on. Absent is
#                 fine before the first mint and is reported as
#                 absent, not as ok -- but a dangling symlink at
#                 the ledger path is not absent: exists() follows
#                 the link and read it as fine-before-first-mint
#                 while the first append refuses the symlink
#                 (reproduced 2026-12-14). A symlink or a
#                 non-regular file (a FIFO would block the load)
#                 fails here, mirroring the load/append gates.
#   4. oracle-key the oracle test key file exists outside the repo
#                 with mode 0600. Existence and mode only: this
#                 script never reads the secret. The check is by
#                 lstat, not exists()+stat(): those follow links,
#                 so a symlink to a 0600 file -- and even a FIFO
#                 at mode 0600 -- passed while load_secret
#                 refuses the symlink with O_NOFOLLOW and would
#                 block on the FIFO (reproduced 2026-12-14).
#                 Preflight must not call WP5 ready on a key the
#                 signer will not load.
#
# Corroboration is agreement, not merely attendance: readiness
# requires every answering endpoint to report the same confirmed
# figure and the bound view's own corroborated flag to hold (the
# flag alone never passes anything). Endpoints that disagreed on
# the confirmed set -- the minimum at the need, another endpoint
# higher, corroborated False -- passed before, because only the
# source count and one bound source were re-derived (reproduced
# 2026-12-17). One outpoint (confirmed or mempool) and one
# transaction status hold across both wallets, and every figure
# is a strict int: a bool or float count/shortfall travelled as
# a figure before. The verdict itself is shape-checked: exactly
# the four named checks, in order, each with a strict bool, so
# an empty, partial, duplicated, reordered or forged check list
# can never read ready (all([]) read ready before).
#
# Fail closed: any check that errors is a failed check with the
# error in its detail, never a crash and never a silent pass.
# Error details are bounded and failure-proof: a hostile
# exception whose __str__ raises, or a malformed UTXO carrying a
# huge value rendered with a bare repr, crashed or flooded the
# verdict before (reproduced 2026-12-17).
# Exit 0 only when every check passes (ready for WP5); exit 3 when
# not ready, mirroring `cli.py chain-status`.
#
# Signet only. No mainnet, no token, no real funds. Read-only: this
# script builds, signs, and broadcasts nothing.
#
# Run:  python3 preflight.py [--ledger ledger/sfd.jsonl]
#       python3 preflight.py --offline   (skip the funding API call;
#                                         funding reports not-checked
#                                         and the verdict is not-ready)

import argparse
import json
import os
import shutil
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import chainview  # noqa: E402
import lifecycle  # noqa: E402

REQUIRED_TOOLS = ("bitcoind", "bitcoin-cli", "cargo", "rustc")
EXTRA_DIRS = (os.path.expanduser("~/.local/bin"),
              os.path.expanduser("~/.cargo/bin"))
ORACLE_KEY_PATH = Path.home() / ".config" / "sfd-oracle" / "oracle_key.json"


CHECK_NAMES = ("tools", "funding", "ledger", "oracle-key")
MAX_ERROR_LEN = 512


def _check(name, ok, detail):
    return {"name": name, "ok": ok is True, "detail": detail}


def _safe_error(exc):
    """Bounded, failure-proof rendering of an exception."""
    try:
        text = str(exc)
    except Exception:
        text = "<unrenderable error>"
    if len(text) > MAX_ERROR_LEN:
        text = text[:MAX_ERROR_LEN] + "..."
    return text


def _as_path(value):
    """Path for a str/Path argument, else None (never a crash)."""
    if type(value) is str or isinstance(value, Path):
        return Path(value)
    return None


def check_tools(which=shutil.which, extra_dirs=EXTRA_DIRS):
    try:
        if type(extra_dirs) not in (tuple, list) or any(
                type(d) is not str for d in extra_dirs):
            raise ValueError("extra_dirs must be a tuple/list of str")
        missing, found = [], {}
        for tool in REQUIRED_TOOLS:
            path = which(tool)
            # Only a real executable file counts: an empty string
            # or a directory from a broken lookup read as found
            # before.
            if not (type(path) is str and path
                    and os.path.isfile(path)
                    and os.access(path, os.X_OK)):
                path = None
                for d in extra_dirs:
                    cand = os.path.join(d, tool)
                    if os.path.isfile(cand) \
                            and os.access(cand, os.X_OK):
                        path = cand
                        break
            if path is None:
                missing.append(tool)
            else:
                found[tool] = path
    except Exception as exc:  # lookup error: fail closed
        return _check("tools", False,
                      f"tool lookup failed: {_safe_error(exc)}")
    if missing:
        return _check("tools", False, f"missing: {', '.join(missing)}")
    return _check("tools", True, found)


def _is_int(value, lo, hi):
    # Strict int: bool, float and int subclasses are not figures.
    return type(value) is int and lo <= value <= hi


def _check_utxo_set(name, wallet):
    """Re-derive one wallet's confirmed sum from its UTXO set.

    Returns (confirmed_utxos, mempool_utxos); raises ValueError
    on any shape the bound chain view could not have produced.
    """
    confirmed = wallet.get("confirmed_utxos")
    mempool = wallet.get("mempool_utxos")
    if type(confirmed) is not list \
            or type(mempool) is not list \
            or len(confirmed) > chainview.MAX_UTXOS \
            or len(mempool) > chainview.MAX_UTXOS:
        raise ValueError(f"bad utxo lists for {name}")
    seen = set()
    for utxo in confirmed:
        if type(utxo) is not dict or set(utxo) != {
                "txid", "vout", "value_sats", "block_height",
                "block_hash", "block_time"} \
                or type(utxo["txid"]) is not str \
                or not chainview._is_hex64(utxo["txid"]) \
                or not _is_int(utxo["vout"], 0, 2**32 - 1) \
                or not _is_int(utxo["value_sats"], 0,
                               chainview.MAX_MONEY_SATS) \
                or not _is_int(utxo["block_height"], 0, 10_000_000) \
                or type(utxo["block_hash"]) is not str \
                or not chainview._is_hex64(utxo["block_hash"]) \
                or not _is_int(utxo["block_time"], 1, 2**32 - 1) \
                or (utxo["txid"], utxo["vout"]) in seen:
            raise ValueError(f"bad confirmed utxo for {name}")
        seen.add((utxo["txid"], utxo["vout"]))
    for utxo in mempool:
        if type(utxo) is not dict or set(utxo) != {
                "txid", "vout", "value_sats"} \
                or type(utxo["txid"]) is not str \
                or not chainview._is_hex64(utxo["txid"]) \
                or not _is_int(utxo["vout"], 0, 2**32 - 1) \
                or not _is_int(utxo["value_sats"], 0,
                               chainview.MAX_MONEY_SATS) \
                or (utxo["txid"], utxo["vout"]) in seen:
            raise ValueError(f"bad mempool utxo for {name}")
        seen.add((utxo["txid"], utxo["vout"]))
    return confirmed, mempool


def check_funding(utxo_status=chainview.utxo_status):
    try:
        result = utxo_status()
        wallets = result["wallets"] if type(result) is dict else None
        if type(wallets) is not dict \
                or set(wallets) != set(chainview.DEFAULT_ADDRESSES):
            raise ValueError("wallets != sfd-user/sfd-hp")
        detail = {}
        known_sources = {label for label, _ in chainview.ENDPOINTS}
        all_outpoints = {}
        identity_records = []
        for name, w in wallets.items():
            if type(w) is not dict:
                raise ValueError(f"bad wallet view for {name}")
            confirmed_utxos, mempool_utxos = _check_utxo_set(name, w)
            # One outpoint across both wallets, confirmed or
            # mempool, and one status per transaction (the
            # identity check below sees the mempool records too):
            # a mempool outpoint claimed by both sides, and a
            # transaction confirmed here and mempool there,
            # passed before.
            for utxo in confirmed_utxos + mempool_utxos:
                outpoint = (utxo["txid"], utxo["vout"])
                if outpoint in all_outpoints:
                    raise ValueError(
                        f"utxo {outpoint[0]}:{outpoint[1]} claimed "
                        f"by both {all_outpoints[outpoint]} and "
                        f"{name}; one utxo cannot fund both sides")
                all_outpoints[outpoint] = name
            for utxo in confirmed_utxos:
                identity_records.append((utxo["txid"], {
                    "confirmed": True,
                    "block_height": utxo["block_height"],
                    "block_hash": utxo["block_hash"],
                    "block_time": utxo["block_time"]}))
            for utxo in mempool_utxos:
                identity_records.append(
                    (utxo["txid"], {"confirmed": False}))
            confirmed = w["confirmed_sats"]
            shortfall = w["shortfall_sats"]
            sources = w.get("sources")
            tips = w.get("tip_heights")
            bound_sources = w.get("bound_sources")
            endpoint_errors = w.get("endpoint_errors")
            # Bound counts are either the full proofs for the
            # reported set (the conservative source completed the
            # binding reads) or all zero with no bound source at
            # all (agreement only -- reported, never ready). A
            # partial count, or counts claimed with no bound
            # source, is a view no chain read produces.
            count_keys = ("utxos_bound", "utxo_inclusions_bound",
                          "utxos_unspent_bound",
                          "utxos_mature_bound", "utxos_final_bound",
                          "utxos_value_bound",
                          "utxos_spend_shape_bound")
            counts_strict = all(
                _is_int(w.get(k), 0, chainview.MAX_UTXOS)
                for k in count_keys)
            counts_full = counts_strict \
                and w["utxo_inclusions_bound"] \
                == len(confirmed_utxos) \
                and w["utxos_final_bound"] == len(confirmed_utxos) \
                and all(w[k] >= len(confirmed_utxos)
                        + len(mempool_utxos)
                        for k in count_keys
                        if k not in ("utxo_inclusions_bound",
                                     "utxos_final_bound"))
            counts_none = counts_strict and all(
                w[k] == 0 for k in count_keys)
            if not _is_int(confirmed, 0, chainview.MAX_MONEY_SATS) \
                    or confirmed != sum(
                        u["value_sats"] for u in confirmed_utxos) \
                    or not _is_int(shortfall, 0,
                                   chainview.FUNDING_NEED_SATS) \
                    or shortfall != max(
                        0, chainview.FUNDING_NEED_SATS - confirmed) \
                    or type(w.get("address")) is not str \
                    or type(w.get("script_pubkey_hex")) is not str \
                    or type(w.get("source")) is not str \
                    or type(w.get("corroborated")) is not bool \
                    or not _is_int(w.get("funding_need_sats"), 0,
                                   chainview.MAX_MONEY_SATS) \
                    or w.get("address") \
                    != chainview.DEFAULT_ADDRESSES[name] \
                    or w.get("script_pubkey_hex") \
                    != chainview.script_pubkey_hex(
                        chainview.DEFAULT_ADDRESSES[name]) \
                    or w.get("funding_need_sats") \
                    != chainview.FUNDING_NEED_SATS \
                    or w.get("source") not in known_sources \
                    or type(sources) is not dict or not sources \
                    or not set(sources) <= known_sources \
                    or any(not _is_int(v, 0,
                                       chainview.MAX_MONEY_SATS)
                           for v in sources.values()) \
                    or confirmed != min(sources.values()) \
                    or sources.get(w.get("source")) != confirmed \
                    or type(tips) is not dict \
                    or set(tips) != set(sources) \
                    or any(not _is_int(t, 0, 10_000_000)
                           for t in tips.values()) \
                    or any(u["block_height"] > t
                           for u in confirmed_utxos
                           for t in tips.values()) \
                    or type(bound_sources) is not list \
                    or any(type(b) is not str
                           for b in bound_sources) \
                    or len(bound_sources) != len(set(bound_sources)) \
                    or not set(bound_sources) <= set(sources) \
                    or type(endpoint_errors) is not list \
                    or len(endpoint_errors) > 16 \
                    or any(type(e) is not str or len(e) > 512
                           for e in endpoint_errors) \
                    or not ((counts_full and bound_sources
                             and w.get("source") in bound_sources)
                            or (counts_none and not bound_sources)):
                raise ValueError(f"inconsistent figures for {name}")
            detail[name] = {"address": w["address"],
                            "confirmed_sats": confirmed,
                            "confirmed_utxo_count":
                                len(confirmed_utxos),
                            "utxos_bound": w["utxos_bound"],
                            "utxo_inclusions_bound":
                                w["utxo_inclusions_bound"],
                            "utxos_unspent_bound":
                                w["utxos_unspent_bound"],
                            "utxos_mature_bound":
                                w["utxos_mature_bound"],
                            "utxos_final_bound":
                                w["utxos_final_bound"],
                            "utxos_value_bound":
                                w["utxos_value_bound"],
                            "utxos_spend_shape_bound":
                                w["utxos_spend_shape_bound"],
                            "shortfall_sats": shortfall,
                            "source": w["source"],
                            "sources": dict(sources),
                            "bound_sources": list(bound_sources),
                            "corroborated": w["corroborated"],
                            "endpoint_errors":
                                list(endpoint_errors),
                            "tip_heights": dict(tips)}
        chainview._check_block_identity(
            identity_records, "both wallets' confirmed utxos")
        # The identity check pins one block per height; the
        # converse holds too -- one block hash sits at one height
        # with one time, so the same hash claimed at two heights
        # is a view no chain produces.
        by_hash = {}
        for _, status in identity_records:
            if not status["confirmed"]:
                continue
            seen = by_hash.setdefault(
                status["block_hash"],
                (status["block_height"], status["block_time"]))
            if seen != (status["block_height"],
                        status["block_time"]):
                raise ValueError(
                    "one block hash claimed at two heights/times")
    except Exception as exc:  # API down / malformed: fail closed
        return _check("funding", False,
                      f"chain view failed: {_safe_error(exc)}")
    # Agreement, not attendance: every answering endpoint must
    # report the same confirmed figure, and the bound view's own
    # corroborated flag (same confirmed set, which figures alone
    # cannot show) must hold as a necessary condition -- never
    # as a sufficient one.
    ready = all(w["confirmed_sats"] >= chainview.FUNDING_NEED_SATS
                and len(w["sources"])
                >= chainview.MIN_CORROBORATING_SOURCES
                and all(v == w["confirmed_sats"]
                        for v in w["sources"].values())
                and w["corroborated"]
                and w["bound_sources"]
                for w in detail.values())
    return _check("funding", ready, detail)


# Every list-valued flag lifecycle.status() reports. Any of them
# non-empty means a record does not re-derive (or a signer does
# not match the pin), and the lifecycle transitions refuse the
# ledger -- so WP5 cannot start on it either.
_LEDGER_FLAGS = ("invalid_party_key_vaults",
                 "mint_record_mismatch_vaults",
                 "close_record_mismatch_vaults",
                 "oracle_pin_mismatch_entries",
                 "unknown_record_entries",
                 "unaudited_field_entries",
                 "oracle_unpinned_vaults",
                 "oracle_key_mismatch_vaults")


def check_ledger(ledger_path):
    path = _as_path(ledger_path)
    if path is None:
        return _check("ledger", False,
                      "ledger path must be a str or Path")
    try:
        st = path.lstat()
    except FileNotFoundError:
        return _check("ledger", True,
                      f"absent ({ledger_path}); fine before first mint")
    except OSError as exc:
        return _check("ledger", False,
                      f"cannot stat ledger: {_safe_error(exc)}")
    if stat.S_ISLNK(st.st_mode):
        return _check("ledger", False,
                      f"ledger path is a symlink ({ledger_path}); "
                      "the load/append gates refuse it")
    if not stat.S_ISREG(st.st_mode):
        return _check("ledger", False,
                      f"ledger path is not a regular file "
                      f"({ledger_path})")
    try:
        ledger = lifecycle.Ledger(path)
        status = ledger.status()
        flags = {name: status[name] for name in _LEDGER_FLAGS
                 if status[name]}
        entries, vaults = len(ledger.entries), len(status["vaults"])
    except Exception as exc:  # tampered / corrupt: fail closed
        return _check("ledger", False,
                      f"replay failed: {_safe_error(exc)}")
    if flags:
        return _check("ledger", False,
                      {"entries": entries, "vaults": vaults,
                       "flags": flags})
    return _check("ledger", True,
                  {"entries": entries, "vaults": vaults})


def check_oracle_key(key_path=ORACLE_KEY_PATH):
    path = _as_path(key_path)
    if path is None:
        return _check("oracle-key", False,
                      "oracle key path must be a str or Path")
    try:
        st = path.lstat()
    except FileNotFoundError:
        return _check("oracle-key", False,
                      f"absent ({path}); run oracle/attest.py keygen")
    except OSError as exc:
        return _check("oracle-key", False,
                      f"cannot stat oracle key: {_safe_error(exc)}")
    if stat.S_ISLNK(st.st_mode):
        return _check("oracle-key", False,
                      f"oracle key path is a symlink ({path}); "
                      "load_secret refuses it (O_NOFOLLOW)")
    if not stat.S_ISREG(st.st_mode):
        return _check("oracle-key", False,
                      f"oracle key path is not a regular file ({path})")
    mode = stat.S_IMODE(st.st_mode)
    if mode != 0o600:
        return _check("oracle-key", False,
                      f"mode {oct(mode)} != 0o600 ({path}); chmod 600")
    return _check("oracle-key", True, f"present, mode 0600 ({path})")


def evaluate(checks):
    """Verdict over check dicts: ready only if every check passed.

    The list itself is shape-checked -- exactly the four named
    checks, in order, each exactly {name, ok, detail} with a
    strict bool -- so an empty (all([]) read ready), partial,
    duplicated, reordered or forged list fails closed instead
    of passing or crashing.
    """
    try:
        valid = type(checks) is list \
            and len(checks) == len(CHECK_NAMES) \
            and all(type(c) is dict
                    and set(c) == {"name", "ok", "detail"}
                    and type(c["ok"]) is bool
                    for c in checks) \
            and tuple(c["name"] for c in checks) == CHECK_NAMES
    except Exception:
        valid = False
    return {"ready_for_wp5": bool(valid
                                  and all(c["ok"] for c in checks)),
            "checks": checks}


def run(ledger_path="ledger/sfd.jsonl", offline=False,
        utxo_status=chainview.utxo_status,
        oracle_key_path=ORACLE_KEY_PATH):
    checks = [check_tools()]
    if type(offline) is not bool:
        checks.append(_check("funding", False,
                             "offline flag must be a bool"))
    elif offline:
        checks.append(_check("funding", False,
                             "not checked (--offline); verdict is "
                             "not-ready by construction"))
    else:
        checks.append(check_funding(utxo_status))
    checks.append(check_ledger(ledger_path))
    checks.append(check_oracle_key(oracle_key_path))
    return evaluate(checks)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="SFD Phase 1 WP5 preflight (read-only)")
    parser.add_argument("--ledger", default="ledger/sfd.jsonl")
    parser.add_argument("--offline", action="store_true",
                        help="skip the public-API funding check")
    args = parser.parse_args(argv)
    result = run(ledger_path=args.ledger, offline=args.offline)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ready_for_wp5"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
