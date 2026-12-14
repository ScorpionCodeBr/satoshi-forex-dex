# SFD Phase 1 WP5 preflight (PHASE1_PLAN.md WP7 runbook, step 0).
#
# One command that answers "can the WP5 acceptance run start?" with
# evidence instead of hand-copied state. Checks, in order:
#
#   1. tools      bitcoind / bitcoin-cli / cargo / rustc present
#                 (PATH, then ~/.local/bin and ~/.cargo/bin, same
#                 lookup as scripts/check_signet_env.py).
#   2. funding    both Signet wallets hold >= 241,111 confirmed sats
#                 (chainview.funding_status; mempool never counts).
#                 The verdict re-derives from the per-wallet
#                 figures -- exactly the two roles, each at its
#                 own WP1 address, from a known endpoint, against
#                 the exact funding need, shortfall the arithmetic
#                 of confirmed, and confirmed the minimum of the
#                 per-endpoint "sources" figures with "source"
#                 naming an endpoint that reported that minimum --
#                 never from the claimed "ready" flag alone.
#                 Readiness also re-derives full corroboration:
#                 "sources" must cover every known endpoint, so
#                 lone-endpoint figures at the full need report
#                 their balance but do not pass. (Figures for the
#                 same address in both roles, from an invented
#                 source, hiding a lower endpoint figure behind a
#                 higher confirmed, or standing on one endpoint
#                 while the other errored, passed before the
#                 identity / cross-endpoint re-derivations.)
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


def check_funding(funding_status=chainview.funding_status):
    try:
        result = funding_status()
        wallets = result["wallets"]
        if set(wallets) != set(chainview.DEFAULT_ADDRESSES):
            raise ValueError(
                f"wallets {sorted(wallets)} != sfd-user/sfd-hp")
        detail = {}
        known_sources = {label for label, _ in chainview.ENDPOINTS}
        for name, w in wallets.items():
            confirmed = w["confirmed_sats"]
            shortfall = w["shortfall_sats"]
            sources = w.get("sources")
            if not isinstance(confirmed, int) \
                    or isinstance(confirmed, bool) or confirmed < 0 \
                    or confirmed > chainview.MAX_MONEY_SATS \
                    or shortfall != max(
                        0, chainview.FUNDING_NEED_SATS - confirmed) \
                    or w.get("address") \
                    != chainview.DEFAULT_ADDRESSES[name] \
                    or w.get("funding_need_sats") \
                    != chainview.FUNDING_NEED_SATS \
                    or w.get("source") not in known_sources \
                    or not isinstance(sources, dict) or not sources \
                    or not set(sources) <= known_sources \
                    or any(not isinstance(v, int)
                           or isinstance(v, bool) or v < 0
                           or v > chainview.MAX_MONEY_SATS
                           for v in sources.values()) \
                    or confirmed != min(sources.values()) \
                    or sources.get(w.get("source")) != confirmed:
                raise ValueError(f"inconsistent figures for {name}")
            detail[name] = {"address": w["address"],
                            "confirmed_sats": confirmed,
                            "shortfall_sats": shortfall,
                            "source": w["source"],
                            "sources": dict(sources)}
    except Exception as exc:  # API down / malformed: fail closed
        return _check("funding", False, f"chain view failed: {exc}")
    ready = all(w["confirmed_sats"] >= chainview.FUNDING_NEED_SATS
                and set(w["sources"]) == known_sources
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
        funding_status=chainview.funding_status,
        oracle_key_path=ORACLE_KEY_PATH):
    checks = [check_tools()]
    if offline:
        checks.append(_check("funding", False,
                             "not checked (--offline); verdict is "
                             "not-ready by construction"))
    else:
        checks.append(check_funding(funding_status))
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
