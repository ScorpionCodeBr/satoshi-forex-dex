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
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import chainview  # noqa: E402
import lifecycle  # noqa: E402


def _print(obj):
    print(json.dumps(obj, indent=2, sort_keys=True))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="SFD Phase 1 lifecycle driver (WP4, dry-run only)")
    parser.add_argument("--ledger", default="ledger/sfd.jsonl",
                        help="append-only JSONL ledger path")
    parser.add_argument("--broadcast", action="store_true",
                        help="refused: on-chain funding/settlement is "
                             "WP5, gated on faucet coins")
    sub = parser.add_subparsers(dest="cmd", required=True)

    mint = sub.add_parser("mint", help="record a new vault (dry-run)")
    mint.add_argument("--currency", choices=["USD", "EUR", "BRL"],
                      required=True)
    mint.add_argument("--p0-cents", type=int, required=True)
    mint.add_argument("--mint-cents", type=int, default=10_000)
    mint.add_argument("--user-pubkey", required=True, help="33-byte hex")
    mint.add_argument("--hp-pubkey", required=True, help="33-byte hex")
    mint.add_argument("--created-at", type=int, default=None)
    mint.add_argument("--attestation", default=None,
                      help="signed oracle round JSON file; P0 must "
                           "equal its attested price")
    mint.add_argument("--oracle-pubkey", default=None,
                      help="32-byte hex (with --attestation)")
    mint.add_argument("--operator-p0", action="store_true",
                      help="record an operator-asserted fixture P0, "
                           "labelled as such in the ledger")
    mint.add_argument("--now", type=int, default=None,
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
    tx.add_argument("--require-unspent-vout", type=int, default=None,
                    help="exit 0 only if this output is also "
                         "unspent (0 for a vault funding output)")
    tx.add_argument("--expect-vout", type=int, default=None,
                    help="bind this output to --expect-script and "
                         "--expect-value-sats (all three together)")
    tx.add_argument("--expect-script", default=None,
                    help="agreed scriptPubKey hex for --expect-vout")
    tx.add_argument("--expect-value-sats", type=int, default=None,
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
    tx.add_argument("--expect-version", type=int, default=None,
                    help="bind the transaction version exactly "
                         "(2 for every agreed SFD transaction)")
    tx.add_argument("--expect-locktime", type=int, default=None,
                    help="bind nLockTime exactly (0 for funding/"
                         "CET/roll; the maturity locktime for a "
                         "refund)")
    tx.add_argument("--expect-sequence", action="append",
                    default=None, metavar="SEQUENCE",
                    type=lambda v: int(v, 0),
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
        cmd.add_argument("--now", type=int, default=None,
                         help="verification time (default: current time)")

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
                        if not (vout_s.isdigit()
                                and value_s.isdigit()):
                            raise ValueError
                        expected_outputs.append(
                            (int(vout_s), script, int(value_s)))
                    except ValueError:
                        print("refused: --expect-output must be "
                              "VOUT:SCRIPT:VALUE_SATS, got "
                              f"{item!r}", file=sys.stderr)
                        return 2
            expected_inputs = None
            if args.expect_input:
                expected_inputs = []
                for item in args.expect_input:
                    parts = item.split(":")
                    try:
                        (vin_s, prev_txid, prev_vout_s,
                         script, value_s) = parts
                        if not (vin_s.isdigit()
                                and prev_vout_s.isdigit()
                                and value_s.isdigit()):
                            raise ValueError
                        expected_inputs.append(
                            (int(vin_s), prev_txid,
                             int(prev_vout_s), script,
                             int(value_s)))
                    except ValueError:
                        print("refused: --expect-input must be "
                              "VIN:PREV_TXID:PREV_VOUT:SCRIPT:"
                              f"VALUE_SATS, got {item!r}",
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
        ledger = lifecycle.Ledger(args.ledger)
        if args.cmd == "pin-oracle":
            _print(ledger.pin_oracle(bytes.fromhex(args.oracle_pubkey)))
        elif args.cmd == "mint":
            if bool(args.attestation) != bool(args.oracle_pubkey):
                print("refused: --attestation and --oracle-pubkey "
                      "must be given together", file=sys.stderr)
                return 2
            if not args.attestation and not args.operator_p0:
                print("refused: mint needs a verified attestation "
                      "(--attestation + --oracle-pubkey) or an "
                      "explicit --operator-p0 fixture label",
                      file=sys.stderr)
                return 2
            if args.attestation and args.operator_p0:
                print("refused: --operator-p0 contradicts "
                      "--attestation", file=sys.stderr)
                return 2
            entry = lifecycle.mint(
                ledger, currency=args.currency, p0_cents=args.p0_cents,
                mint_cents=args.mint_cents,
                user_pubkey=bytes.fromhex(args.user_pubkey),
                hp_pubkey=bytes.fromhex(args.hp_pubkey),
                created_at=int(time.time()) if args.created_at is None
                else args.created_at,
                attestation=(lifecycle.strict_json_loads(
                    Path(args.attestation).read_text(),
                    "attestation file")
                    if args.attestation else None),
                oracle_pubkey=(bytes.fromhex(args.oracle_pubkey)
                               if args.oracle_pubkey else None),
                now=args.now)
            _print(entry)
        elif args.cmd == "cross-check":
            result = lifecycle.cross_check(ledger)
            _print(result)
            return 0 if result["within_tolerance"] else 4
        elif args.cmd == "status":
            _print(ledger.status())
        else:
            attestation = lifecycle.strict_json_loads(
                Path(args.attestation).read_text(), "attestation file")
            fn = lifecycle.settle if args.cmd == "settle" else lifecycle.roll
            entry = fn(ledger, vault_id=args.vault_id,
                       attestation=attestation,
                       oracle_pubkey=bytes.fromhex(args.oracle_pubkey),
                       now=args.now)
            _print(entry)
            if args.cmd == "roll":
                print(f"HP top-up before signing: "
                      f"{entry['hp_top_up_sats']} sats "
                      f"(excess {entry['hp_excess_sats']} sats); "
                      f"new vault {entry['new_vault_id']}",
                      file=sys.stderr)
    except (lifecycle.LifecycleError, chainview.ChainViewError,
            ValueError, KeyError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
