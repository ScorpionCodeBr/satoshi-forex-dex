# SFD Phase 1 lifecycle CLI (PHASE1_PLAN.md WP4, first slice).
#
# Commands: mint / status / settle / roll over the append-only
# ledger in lifecycle.py. Dry-run only: this CLI builds no
# transaction, signs nothing, and broadcasts nothing. Funding and
# settlement on Signet are WP5, gated on faucet coins; --broadcast
# is refused explicitly rather than silently ignored, so nobody can
# mistake a ledger entry for an on-chain event. Settle and roll
# require a signed oracle attestation file (prototype/oracle/) and
# the oracle public key; the round is verified before anything is
# recorded. Mint is bound the same way: pass --attestation +
# --oracle-pubkey and P0 must equal the attested price, or pass
# --operator-p0 to record an explicitly labelled fixture mint.
# An unlabelled operator P0 is refused. `cross-check` runs the
# WP6 implied-cross arithmetic over the ledger (offline harness;
# the on-chain WP6 run is still gated on faucet coins). The
# The oracle key must be pinned in the ledger first (`pin-oracle`);
# a per-call --oracle-pubkey that differs from the pin is refused.
# The ledger holds no private keys.
#
# Signet only. No mainnet, no token, no real funds.
#
# Examples:
#   python3 cli.py --ledger ledger/sfd.jsonl mint --currency EUR \
#       --p0-cents 8333333 --mint-cents 10000 --operator-p0 \
#       --user-pubkey <66 hex> --hp-pubkey <66 hex>
#   python3 cli.py --ledger ledger/sfd.jsonl mint --currency USD \
#       --p0-cents <attested cents> \
#       --attestation oracle/runs/<file>.json \
#       --oracle-pubkey <64 hex> \
#       --user-pubkey <66 hex> --hp-pubkey <66 hex>
#   python3 cli.py --ledger ledger/sfd.jsonl status
#   python3 cli.py --ledger ledger/sfd.jsonl settle \
#       --vault-id <64 hex> --attestation oracle/runs/<file>.json \
#       --oracle-pubkey <64 hex>
#   python3 cli.py --ledger ledger/sfd.jsonl roll ... (same flags)
#   python3 cli.py --ledger ledger/sfd.jsonl cross-check

import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import chainview  # noqa: E402
import lifecycle  # noqa: E402


# The command line is judged as strictly as the ledger it
# writes (scripts/verify_cli_properties.py reproduced every
# case below against the earlier parser). Python's int()
# accepts "10_000", "+100", " 100 ", "0100" and non-ASCII
# decimal digits, and bytes.fromhex() accepts embedded
# spaces, so a money field or a key could be spelled several
# ways and only one spelling was ever reviewed; argparse
# guessed option abbreviations (--p0, --broad) and took the
# last of a repeated single-value option, so
# "--p0-cents A --p0-cents B" minted at B with no flag -- the
# ambiguity strict_json_loads already refuses for duplicate
# JSON names; a missing attestation file crashed with a
# traceback; an empty string passed as an absent
# --attestation; a hostile 100 kB value was echoed whole,
# control characters included; and `status` exited 0 over a
# rechained ledger whose mint record did not re-derive, so
# automation reading only the exit code saw a sound ledger.
# Now: canonical ASCII numbers and hex only, no
# abbreviations, no repeated single-value option, refusals
# bounded and control-free, OSError refused like every other
# refusal, and status exits 5 when any soundness flag is set
# (0 sound, 1 refused operation, 2 refused command line,
# 3 chain view not ready, 4 cross-check outside tolerance).
_INT = re.compile(r"0|-?[1-9][0-9]{0,19}")
_UINT = re.compile(r"0|[1-9][0-9]{0,19}")
_SEQUENCE = re.compile(r"0|[1-9][0-9]{0,9}|0x[0-9a-fA-F]{1,8}")
_HEX = re.compile(r"([0-9a-fA-F]{2})+")
_REPEATABLE = {"--expect-output", "--expect-input",
               "--expect-sequence"}
_UNSOUND = ("invalid_party_key_vaults",
            "mint_record_mismatch_vaults",
            "close_record_mismatch_vaults",
            "oracle_pin_mismatch_entries",
            "unknown_record_entries",
            "unaudited_field_entries",
            "oracle_unpinned_vaults",
            "oracle_key_mismatch_vaults")


def _canonical_int(value):
    if not _INT.fullmatch(value):
        raise argparse.ArgumentTypeError(
            "not a canonical decimal integer: "
            f"{_short(value)!r}")
    return int(value)


def _canonical_sequence(value):
    if not _SEQUENCE.fullmatch(value):
        raise argparse.ArgumentTypeError(
            "not a canonical sequence (decimal or 0x hex): "
            f"{_short(value)!r}")
    return int(value, 16) if value.startswith("0x") else int(value)


def _short(value, limit=80):
    # Truncate before sanitizing: the map is character-for-
    # character and length-preserving, so the output is
    # identical, and a hostile multi-megabyte echo costs the
    # limit, not its own size (5 MB was ~1.25 s, 2026-12-18).
    raw = str(value)
    truncated = len(raw) > limit
    if truncated:
        raw = raw[:limit - 3]
    text = "".join(c if c >= " " else "?" for c in raw)
    return text + "..." if truncated else text


def _hex_bytes(value, what):
    if not _HEX.fullmatch(value or ""):
        raise ValueError(
            f"{what} must be canonical even-length hex, "
            f"got {_short(value)!r}")
    return bytes.fromhex(value)


class _Parser(argparse.ArgumentParser):
    """No guessed abbreviations; refusals echo no raw input."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("allow_abbrev", False)
        super().__init__(*args, **kwargs)

    def error(self, message):
        clean = "".join(c if c in "\n\t" or c >= " " else "?"
                        for c in message)
        super().error(clean if len(clean) <= 500
                      else clean[:497] + "...")


def _repeated_option(argv):
    """First single-value option given twice, or None.

    Tokens after "--" are positionals, and the three
    --expect-* set options repeat by design. A value that
    itself starts with "--" can only arrive in --opt=value
    form, which is one token, so this scan cannot mistake a
    value for an option argparse would have accepted.
    """
    seen = set()
    for token in argv or []:
        if token == "--":
            break
        if token.startswith("--") and len(token) > 2:
            name = token.split("=", 1)[0]
            if name in seen and name not in _REPEATABLE:
                return name
            seen.add(name)
    return None


def _print(obj):
    print(json.dumps(obj, indent=2, sort_keys=True))


def main(argv=None):
    parser = _Parser(
        description="SFD Phase 1 lifecycle driver (WP4, dry-run only)")
    parser.add_argument("--ledger", default="ledger/sfd.jsonl",
                        help="append-only JSONL ledger path")
    parser.add_argument("--broadcast", action="store_true",
                        help="refused: on-chain funding/settlement is "
                             "WP5, gated on faucet coins")
    sub = parser.add_subparsers(dest="cmd", required=True,
                                parser_class=_Parser)

    mint = sub.add_parser("mint", help="record a new vault (dry-run)")
    mint.add_argument("--currency", choices=["USD", "EUR", "BRL"],
                      required=True)
    mint.add_argument("--p0-cents", type=_canonical_int, required=True)
    mint.add_argument("--mint-cents", type=_canonical_int, default=10_000)
    mint.add_argument("--user-pubkey", required=True, help="33-byte hex")
    mint.add_argument("--hp-pubkey", required=True, help="33-byte hex")
    mint.add_argument("--created-at", type=_canonical_int, default=None)
    mint.add_argument("--attestation", default=None,
                      help="signed oracle round JSON file; P0 must "
                           "equal its attested price")
    mint.add_argument("--oracle-pubkey", default=None,
                      help="32-byte hex (with --attestation)")
    mint.add_argument("--operator-p0", action="store_true",
                      help="record an operator-asserted fixture P0, "
                           "labelled as such in the ledger")
    mint.add_argument("--grid-version", type=_canonical_int,
                      choices=[1, 2], default=1,
                      help="1 = legacy linear grid (default), "
                           "2 = geometric grid (DECISIONS 39)")
    mint.add_argument("--now", type=_canonical_int, default=None,
                      help="verification time (default: current time)")

    pin = sub.add_parser(
        "pin-oracle", help="pin the Phase 1 oracle key in the ledger")
    pin.add_argument("--oracle-pubkey", required=True, help="32-byte hex")
    sub.add_parser("status", help="reconstruct vault states from the ledger")
    sub.add_parser("cross-check",
                   help="WP6 implied-cross check over closed vaults "
                        "(offline ledger arithmetic)")

    chain = sub.add_parser(
        "chain-status",
        help="read-only Signet funding check via public API (WP5 gate)")
    chain.add_argument("--user-address",
                       default=chainview.DEFAULT_ADDRESSES["sfd-user"])
    chain.add_argument("--hp-address",
                       default=chainview.DEFAULT_ADDRESSES["sfd-hp"])
    utxos = sub.add_parser(
        "chain-utxos",
        help="corroborated Signet UTXO sets for both wallets "
             "(funding-PSBT inputs; WP5 gate)")
    utxos.add_argument("--user-address",
                       default=chainview.DEFAULT_ADDRESSES["sfd-user"])
    utxos.add_argument("--hp-address",
                       default=chainview.DEFAULT_ADDRESSES["sfd-hp"])
    tx = sub.add_parser(
        "chain-tx",
        help="corroborated Signet transaction view: confirmation, "
             "fee re-derivation, outspends (WP5 acceptance)")
    tx.add_argument("txid", help="64-hex transaction id")
    tx.add_argument("--require-unspent-vout",
                    type=_canonical_int, default=None,
                    help="exit 0 only if this output is also "
                         "unspent (0 for a vault funding output)")
    tx.add_argument("--expect-vout", type=_canonical_int, default=None,
                    help="bind this output to --expect-script and "
                         "--expect-value-sats (all three together)")
    tx.add_argument("--expect-script", default=None,
                    help="agreed scriptPubKey hex for --expect-vout")
    tx.add_argument("--expect-value-sats", type=_canonical_int, default=None,
                    help="agreed value in sats for --expect-vout")
    tx.add_argument("--expect-output", action="append", default=None,
                    metavar="VOUT:SCRIPT:VALUE_SATS",
                    help="bind the complete output set: repeat once "
                         "per output (CET/refund/roll payouts, "
                         "funding plus change); an unnamed extra "
                         "output is never ready. May not be combined "
                         "with --expect-vout/--expect-script/"
                         "--expect-value-sats")
    tx.add_argument("--expect-input", action="append", default=None,
                    metavar="VIN:PREV_TXID:PREV_VOUT:SCRIPT:VALUE_SATS",
                    help="bind the complete input set: repeat once "
                         "per input (CET/refund spend the funding "
                         "outpoint; funding spends the agreed "
                         "wallet UTXOs); a wrong or unnamed extra "
                         "input is never ready")
    tx.add_argument("--expect-version", type=_canonical_int, default=None,
                    help="bind the transaction version exactly "
                         "(2 for every agreed SFD transaction)")
    tx.add_argument("--expect-locktime", type=_canonical_int, default=None,
                    help="bind nLockTime exactly (0 for funding/"
                         "CET/roll; the maturity locktime for a "
                         "refund)")
    tx.add_argument("--expect-sequence", action="append",
                    default=None, metavar="SEQUENCE",
                    type=_canonical_sequence,
                    help="bind the complete input-sequence set: "
                         "repeat once per input in vin order, "
                         "decimal or 0x hex (0xffffffff funding/"
                         "CET/roll; 0xfffffffe refund -- a final "
                         "sequence disables the refund locktime)")

    for name in ("settle", "roll"):
        cmd = sub.add_parser(name, help=f"{name} a vault at an attested price")
        cmd.add_argument("--vault-id", required=True)
        cmd.add_argument("--attestation", required=True,
                         help="signed oracle round JSON file")
        cmd.add_argument("--oracle-pubkey", required=True, help="32-byte hex")
        cmd.add_argument("--now", type=_canonical_int, default=None,
                         help="verification time (default: current time)")

    repeated = _repeated_option(
        sys.argv[1:] if argv is None else argv)
    if repeated is not None:
        print(f"refused: {repeated} was given twice; a "
              "single-value option is never last-wins",
              file=sys.stderr)
        return 2
    args = parser.parse_args(argv)
    if args.broadcast:
        print("refused: --broadcast is WP5 (Signet funding/settlement), "
              "gated on faucet coins; this CLI is dry-run only",
              file=sys.stderr)
        return 2
    try:
        if args.cmd == "chain-status":
            result = chainview.funding_status(
                {"sfd-user": args.user_address, "sfd-hp": args.hp_address})
            _print(result)
            return 0 if result["ready"] else 3
        if args.cmd == "chain-utxos":
            result = chainview.utxo_status(
                {"sfd-user": args.user_address, "sfd-hp": args.hp_address})
            _print(result)
            return 0 if result["ready"] else 3
        if args.cmd == "chain-tx":
            expect = (args.expect_vout, args.expect_script,
                      args.expect_value_sats)
            if any(v is not None for v in expect) \
                    and not all(v is not None for v in expect):
                print("refused: --expect-vout, --expect-script and "
                      "--expect-value-sats must be given together",
                      file=sys.stderr)
                return 2
            if args.expect_output and expect[0] is not None:
                print("refused: --expect-output (complete set) may "
                      "not be combined with --expect-vout/"
                      "--expect-script/--expect-value-sats",
                      file=sys.stderr)
                return 2
            expected_outputs = None
            if args.expect_output:
                expected_outputs = []
                for item in args.expect_output:
                    parts = item.split(":")
                    try:
                        vout_s, script, value_s = parts
                        if not (_UINT.fullmatch(vout_s)
                                and _UINT.fullmatch(value_s)):
                            raise ValueError
                        expected_outputs.append(
                            (int(vout_s), script, int(value_s)))
                    except ValueError:
                        print("refused: --expect-output must be "
                              "VOUT:SCRIPT:VALUE_SATS, got "
                              f"{_short(item)!r}", file=sys.stderr)
                        return 2
            expected_inputs = None
            if args.expect_input:
                expected_inputs = []
                for item in args.expect_input:
                    parts = item.split(":")
                    try:
                        (vin_s, prev_txid, prev_vout_s,
                         script, value_s) = parts
                        if not (_UINT.fullmatch(vin_s)
                                and _UINT.fullmatch(prev_vout_s)
                                and _UINT.fullmatch(value_s)):
                            raise ValueError
                        expected_inputs.append(
                            (int(vin_s), prev_txid,
                             int(prev_vout_s), script,
                             int(value_s)))
                    except ValueError:
                        print("refused: --expect-input must be "
                              "VIN:PREV_TXID:PREV_VOUT:SCRIPT:"
                              f"VALUE_SATS, got {_short(item)!r}",
                              file=sys.stderr)
                        return 2
            result = chainview.tx_status(
                args.txid,
                require_unspent_vout=args.require_unspent_vout,
                expected_output=(expect if expect[0] is not None
                                 else None),
                expected_outputs=expected_outputs,
                expected_inputs=expected_inputs,
                expected_version=args.expect_version,
                expected_locktime=args.expect_locktime,
                expected_sequences=args.expect_sequence)
            _print(result)
            return 0 if result["ready"] else 3
        if args.cmd in ("status", "cross-check", "settle", "roll") \
                and not Path(args.ledger).exists():
            # Hidden clients, 2026-12-18: a typo'd ledger path used
            # to exit 0 with an empty book. Only pin-oracle/mint may
            # create a ledger; reading one that does not exist is a
            # refusal, never an empty success.
            print(f"refused: ledger {args.ledger} does not exist; "
                  "only pin-oracle or mint creates one -- check the "
                  "path", file=sys.stderr)
            return 1
        ledger = lifecycle.Ledger(args.ledger)
        if args.cmd == "pin-oracle":
            _print(ledger.pin_oracle(
                _hex_bytes(args.oracle_pubkey, "oracle pubkey")))
        elif args.cmd == "mint":
            if (args.attestation is None) != (args.oracle_pubkey is None):
                print("refused: --attestation and --oracle-pubkey "
                      "must be given together", file=sys.stderr)
                return 2
            if args.attestation is None and not args.operator_p0:
                print("refused: mint needs a verified attestation "
                      "(--attestation + --oracle-pubkey) or an "
                      "explicit --operator-p0 fixture label",
                      file=sys.stderr)
                return 2
            if args.attestation is not None and args.operator_p0:
                print("refused: --operator-p0 contradicts "
                      "--attestation", file=sys.stderr)
                return 2
            entry = lifecycle.mint(
                ledger, currency=args.currency, p0_cents=args.p0_cents,
                mint_cents=args.mint_cents,
                user_pubkey=_hex_bytes(args.user_pubkey, "user pubkey"),
                hp_pubkey=_hex_bytes(args.hp_pubkey, "HP pubkey"),
                created_at=int(time.time()) if args.created_at is None
                else args.created_at,
                attestation=(lifecycle.strict_json_loads(
                    Path(args.attestation).read_text(),
                    "attestation file")
                    if args.attestation is not None else None),
                oracle_pubkey=(_hex_bytes(args.oracle_pubkey,
                                          "oracle pubkey")
                               if args.oracle_pubkey is not None else None),
                now=args.now, grid_version=args.grid_version)
            _print(entry)
        elif args.cmd == "cross-check":
            result = lifecycle.cross_check(ledger)
            _print(result)
            return 0 if result["within_tolerance"] else 4
        elif args.cmd == "status":
            result = ledger.status()
            _print(result)
            return 5 if any(result[flag] for flag in _UNSOUND) else 0
        else:
            attestation = lifecycle.strict_json_loads(
                Path(args.attestation).read_text(), "attestation file")
            fn = lifecycle.settle if args.cmd == "settle" else lifecycle.roll
            entry = fn(ledger, vault_id=args.vault_id,
                       attestation=attestation,
                       oracle_pubkey=_hex_bytes(
                           args.oracle_pubkey, "oracle pubkey"),
                       now=args.now)
            _print(entry)
            if args.cmd == "roll":
                print(f"HP top-up before signing: "
                      f"{entry['hp_top_up_sats']} sats "
                      f"(excess {entry['hp_excess_sats']} sats); "
                      f"new vault {entry['new_vault_id']}",
                      file=sys.stderr)
    except (lifecycle.LifecycleError, chainview.ChainViewError,
            ValueError, KeyError, OSError) as exc:
        print(f"refused: {_short(exc, 500)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
