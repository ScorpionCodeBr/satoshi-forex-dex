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
# Fail closed: any check that errors is a failed check with the
# error in its detail, never a crash and never a silent pass.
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


def _check(name, ok, detail):
    return {"name": name, "ok": bool(ok), "detail": detail}


def check_tools(which=shutil.which, extra_dirs=EXTRA_DIRS):
    missing, found = [], {}
    for tool in REQUIRED_TOOLS:
        path = which(tool)
        if path is None:
            for d in extra_dirs:
                cand = os.path.join(d, tool)
                if os.path.isfile(cand) and os.access(cand, os.X_OK):
                    path = cand
                    break
        if path is None:
            missing.append(tool)
        else:
            found[tool] = path
    if missing:
        return _check("tools", False, f"missing: {', '.join(missing)}")
    return _check("tools", True, found)


def _is_int(value, lo, hi):
    return isinstance(value, int) and not isinstance(value, bool) \
        and lo <= value <= hi


def _check_utxo_set(name, wallet):
    """Re-derive one wallet's confirmed sum from its UTXO set.

    Returns (confirmed_utxos, mempool_utxos); raises ValueError
    on any shape the bound chain view could not have produced.
    """
    confirmed = wallet.get("confirmed_utxos")
    mempool = wallet.get("mempool_utxos")
    if not isinstance(confirmed, list) \
            or not isinstance(mempool, list) \
            or len(confirmed) > chainview.MAX_UTXOS \
            or len(mempool) > chainview.MAX_UTXOS:
        raise ValueError(f"bad utxo lists for {name}")
    seen = set()
    for utxo in confirmed:
        if not isinstance(utxo, dict) or set(utxo) != {
                "txid", "vout", "value_sats", "block_height",
                "block_hash", "block_time"} \
                or not chainview._is_hex64(utxo["txid"]) \
                or not _is_int(utxo["vout"], 0, 2**32 - 1) \
                or not _is_int(utxo["value_sats"], 0,
                               chainview.MAX_MONEY_SATS) \
                or not _is_int(utxo["block_height"], 0, 10_000_000) \
                or not chainview._is_hex64(utxo["block_hash"]) \
                or not _is_int(utxo["block_time"], 1, 2**32 - 1) \
                or (utxo["txid"], utxo["vout"]) in seen:
            raise ValueError(f"bad confirmed utxo for {name}: {utxo!r}")
        seen.add((utxo["txid"], utxo["vout"]))
    for utxo in mempool:
        if not isinstance(utxo, dict) or set(utxo) != {
                "txid", "vout", "value_sats"} \
                or not chainview._is_hex64(utxo["txid"]) \
                or not _is_int(utxo["vout"], 0, 2**32 - 1) \
                or not _is_int(utxo["value_sats"], 0,
                               chainview.MAX_MONEY_SATS) \
                or (utxo["txid"], utxo["vout"]) in seen:
            raise ValueError(f"bad mempool utxo for {name}: {utxo!r}")
        seen.add((utxo["txid"], utxo["vout"]))
    return confirmed, mempool


def check_funding(utxo_status=chainview.utxo_status):
    try:
        result = utxo_status()
        wallets = result["wallets"]
        if set(wallets) != set(chainview.DEFAULT_ADDRESSES):
            raise ValueError(
                f"wallets {sorted(wallets)} != sfd-user/sfd-hp")
        detail = {}
        known_sources = {label for label, _ in chainview.ENDPOINTS}
        all_outpoints = {}
        identity_records = []
        for name, w in wallets.items():
            if not isinstance(w, dict):
                raise ValueError(f"bad wallet view for {name}")
            confirmed_utxos, mempool_utxos = _check_utxo_set(name, w)
            for utxo in confirmed_utxos:
                outpoint = (utxo["txid"], utxo["vout"])
                if outpoint in all_outpoints:
                    raise ValueError(
                        f"utxo {outpoint[0]}:{outpoint[1]} claimed "
                        f"by both {all_outpoints[outpoint]} and "
                        f"{name}; one utxo cannot fund both sides")
                all_outpoints[outpoint] = name
                identity_records.append((utxo["txid"], {
                    "confirmed": True,
                    "block_height": utxo["block_height"],
                    "block_hash": utxo["block_hash"],
                    "block_time": utxo["block_time"]}))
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
            counts_full = \
                w.get("utxo_inclusions_bound") \
                == len(confirmed_utxos) \
                and w.get("utxos_final_bound") \
                == len(confirmed_utxos) \
                and all(_is_int(w.get(k), 0, chainview.MAX_UTXOS)
                        and w[k] >= len(confirmed_utxos)
                        + len(mempool_utxos)
                        for k in count_keys
                        if k not in ("utxo_inclusions_bound",
                                     "utxos_final_bound"))
            counts_none = all(w.get(k) == 0 for k in count_keys)
            if not _is_int(confirmed, 0, chainview.MAX_MONEY_SATS) \
                    or confirmed != sum(
                        u["value_sats"] for u in confirmed_utxos) \
                    or shortfall != max(
                        0, chainview.FUNDING_NEED_SATS - confirmed) \
                    or w.get("address") \
                    != chainview.DEFAULT_ADDRESSES[name] \
                    or w.get("script_pubkey_hex") \
                    != chainview.script_pubkey_hex(
                        chainview.DEFAULT_ADDRESSES[name]) \
                    or w.get("funding_need_sats") \
                    != chainview.FUNDING_NEED_SATS \
                    or w.get("source") not in known_sources \
                    or not isinstance(sources, dict) or not sources \
                    or not set(sources) <= known_sources \
                    or any(not _is_int(v, 0,
                                       chainview.MAX_MONEY_SATS)
                           for v in sources.values()) \
                    or confirmed != min(sources.values()) \
                    or sources.get(w.get("source")) != confirmed \
                    or not isinstance(tips, dict) \
                    or set(tips) != set(sources) \
                    or any(not _is_int(t, 0, 10_000_000)
                           for t in tips.values()) \
                    or any(u["block_height"] > t
                           for u in confirmed_utxos
                           for t in tips.values()) \
                    or not isinstance(bound_sources, list) \
                    or len(bound_sources) != len(set(bound_sources)) \
                    or not set(bound_sources) <= set(sources) \
                    or not isinstance(endpoint_errors, list) \
                    or len(endpoint_errors) > 16 \
                    or any(not isinstance(e, str) or len(e) > 512
                           for e in endpoint_errors) \
                    or not (counts_full and bound_sources
                            and w.get("source") in bound_sources
                            or counts_none and not bound_sources):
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
                            "endpoint_errors":
                                list(endpoint_errors),
                            "tip_heights": dict(tips)}
        chainview._check_block_identity(
            identity_records, "both wallets' confirmed utxos")
    except Exception as exc:  # API down / malformed: fail closed
        return _check("funding", False, f"chain view failed: {exc}")
    ready = all(w["confirmed_sats"] >= chainview.FUNDING_NEED_SATS
                and len(w["sources"])
                >= chainview.MIN_CORROBORATING_SOURCES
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
    path = Path(ledger_path)
    try:
        st = path.lstat()
    except FileNotFoundError:
        return _check("ledger", True,
                      f"absent ({ledger_path}); fine before first mint")
    except OSError as exc:
        return _check("ledger", False, f"cannot stat ledger: {exc}")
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
    except Exception as exc:  # tampered / corrupt: fail closed
        return _check("ledger", False, f"replay failed: {exc}")
    flags = {name: status[name] for name in _LEDGER_FLAGS
             if status[name]}
    if flags:
        return _check("ledger", False,
                      {"entries": len(ledger.entries),
                       "vaults": len(status["vaults"]),
                       "flags": flags})
    return _check("ledger", True,
                  {"entries": len(ledger.entries),
                   "vaults": len(status["vaults"])})


def check_oracle_key(key_path=ORACLE_KEY_PATH):
    path = Path(key_path)
    try:
        st = path.lstat()
    except FileNotFoundError:
        return _check("oracle-key", False,
                      f"absent ({path}); run oracle/attest.py keygen")
    except OSError as exc:
        return _check("oracle-key", False,
                      f"cannot stat oracle key: {exc}")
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
    """Verdict over check dicts: ready only if every check passed."""
    return {"ready_for_wp5": all(c["ok"] for c in checks),
            "checks": checks}


def run(ledger_path="ledger/sfd.jsonl", offline=False,
        utxo_status=chainview.utxo_status,
        oracle_key_path=ORACLE_KEY_PATH):
    checks = [check_tools()]
    if offline:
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
