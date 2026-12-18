#!/usr/bin/env python3
"""Tail CET rehearsal on a local regtest node: the two enumerated
outcomes beyond the price grid, under real Bitcoin consensus rules.

The 301-step grid alone left a cliff at both ends of a vault
(`prototype/sfd-vault/src/cet.rs`): one cent outside the band no
CET existed, so the only exit was the refund -- each side's own
collateral back -- a windfall to the HP exactly when the hedge
mattered most below the floor, and mirrored above the cap. The
oracle event is an enumerated-outcome DLC, so the fix is two more
announced outcomes, pre-signed with the grid (303 CETs): step 301,
"price strictly below the step-0 price", paying the floor split,
and step 302, "price strictly above the step-300 price", paying
the cap split. Their `price_bps` are sentinels (0 and `u32::MAX`),
not prices, and their `price_cents` carry the boundary only: the
attestation says which side of the boundary the price fell on,
never what it was.

This spends both tails on a throwaway regtest bitcoind, on the
SATUSD 2x prototype vault (111,111 sats per side, 222,222 total,
P0 $90,000.00, $100 mint; floor $45,000.00, cap $180,000.00).
Payout rows are recomputed here from the published formula and
only then compared with Rust and chain. Integer satoshis
throughout.

1. Below-floor tail (step 301). The co-signed timelocked refund
   is built first, through the secret-free receiving gate, and
   shown non-final: it still exists, and it is not what settles
   this vault -- before the tails it was the only exit out here.
   Negative control: the tail CET adapted with the step-0 (floor)
   attestation secret must be rejected by testmempoolaccept. The
   two transactions carry identical outputs, so this is the sharp
   check: the outcome message (step and sentinel label), and
   therefore the adaptor point, differ, and consensus itself --
   not our guard -- refuses the floor secret on the tail. Then the
   correctly attested tail CET confirms as a single output: the
   user takes the whole total minus the 200-sat agreed fee
   (222,022 sats; the HP row is 0, so the shortfall fee rule of
   audit C1/P0-1 takes the fee from the user, never a zero-fee or
   dust transaction), and the HP gets no output at all.
2. Above-cap tail (step 302), a fresh funding output to the same
   prototype address (the MuSig2 aggregate is a pure function of
   the two test party keys, as in `rehearse_wp5.py`). Refund again
   built and non-final, the step-300 (cap) secret again refused
   by consensus on the tail, and the attested tail CET confirms
   the cap split: user 55,556 sats, HP 166,666 minus the 200-sat
   fee taken from the HP share (166,466).

Who pays, every line: below the floor the HP share is 0, so the
user carries the whole 200-sat CET fee and still receives the
total minus only that fee; above the cap the fee comes out of the
HP share and the user row is exact. The regtest miner pays each
funding transaction's own network fee outside the vault ledger.
Outputs plus fee equal the funding value exactly in both legs.

Honest limits: the tails remove the cliff and the refund windfall,
they do not create collateral -- below the floor the whole total
is still worth less than the mint at the actual price, and above
the cap the user keeps the cap split, so the HP's gain is capped
at the cap. No actual price appears here at all: the script
attests a named outcome with the rehearsal test oracle, so the
strict-boundary price map (`cet_for_price`: boundary cent to the
grid, one cent beyond to the tail), the oracle price round that
would select it, and the refusal to roll from a tail are
library-tested, not proved on chain here. Single test oracle, not
a threshold tier set or a cohort, and the plain CET carries
locktime 0 (the tier priority window is `rehearse_wp5.py` leg 1b);
2x USD only -- the 1.5x, EUR and BRL tail rows are library tests.
The refunds are built and shown non-final, never broadcast: the
refund path confirming after its locktime is `rehearse_wp5.py`
leg 2. One funding output paid by the miner per leg, test party
keys, mocktime clock, regtest coins. Nothing about Signet, live
fees, liquidity or a real peg follows. No mainnet, no real funds,
no token.

Usage: python3 prototype/regtest/rehearse_tail_cets.py
       [--keep-datadir]
Exit code 0 only if every check passes.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
PROTOTYPE = os.path.dirname(HERE)

CHECKS = []
FEE = 200
CREATED_AT = 1_700_000_000
MATURITY = CREATED_AT + 604_800
P0 = 9_000_000           # cents, $90,000.00
MINT = 10_000            # cents, $100
COLLATERAL = 111_111     # sats per side
TOTAL = 222_222          # 2 x 111,111 sats
FLOOR = P0 // 2          # step 0, 0.5x P0 = $45,000.00
CAP = P0 * 2             # step 300, 2.0x P0 = $180,000.00


def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}"
          + (f"  ({detail})" if detail else ""), flush=True)
    if not ok:
        raise SystemExit(f"rehearsal failed: {name} {detail}")


def find_tool(name, extra_dirs):
    path = shutil.which(name)
    if path:
        return path
    for d in extra_dirs:
        candidate = os.path.join(os.path.expanduser(d), name)
        if os.path.exists(candidate):
            return candidate
    raise SystemExit(f"error: {name} not found "
                     f"(run scripts/check_signet_env.py)")


BITCOIND = find_tool("bitcoind", ["~/.local/bin",
                                  "~/workspace/.toolchain/bin"])
BITCOIN_CLI = find_tool("bitcoin-cli", ["~/.local/bin",
                                        "~/workspace/.toolchain/bin"])
CARGO = find_tool("cargo", ["~/.cargo/bin", "~/workspace/.toolchain/bin"])


def run(cmd, **kw):
    proc = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if proc.returncode != 0:
        raise SystemExit(
            f"error: {' '.join(cmd)} failed ({proc.returncode})\n"
            f"{proc.stdout}\n{proc.stderr}")
    return proc.stdout.strip()


def cargo_example(*args):
    # --release because every `cet` call pre-signs the whole
    # 303-CET set before completing the named step; the other
    # rehearsals' debug build would make that the slow part here.
    out = run([CARGO, "run", "--quiet", "--release", "--example",
               "regtest_cet", "--", *[str(a) for a in args]],
              cwd=PROTOTYPE)
    return dict(line.split("=", 1) for line in out.splitlines()
                if "=" in line)


class Node:
    def __init__(self, datadir, rpcport):
        self.datadir = datadir
        self.rpcport = rpcport

    def cli(self, *args, wallet=None):
        cmd = [BITCOIN_CLI, f"-datadir={self.datadir}", "-regtest",
               f"-rpcport={self.rpcport}"]
        if wallet:
            cmd.append(f"-rpcwallet={wallet}")
        cmd += [str(a) for a in args]
        return run(cmd)

    def rpc(self, *args, wallet=None):
        return json.loads(self.cli(*args, wallet=wallet))

    def mine(self, n, address):
        self.rpc("generatetoaddress", n, address)


def split_at(price_cents):
    """Independent recomputation from the published formula: user
    round-half-up(notional * 1e8 / price) clamped to the total,
    HP the rest. Exact fractions, no floats."""
    user = min(TOTAL, int(Fraction(MINT * 100_000_000, price_cents)
                          + Fraction(1, 2)))
    return user, TOTAL - user


def main():
    keep = "--keep-datadir" in sys.argv
    datadir = tempfile.mkdtemp(prefix="sfd-tail-regtest-")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        rpcport = probe.getsockname()[1]
    proc = subprocess.Popen(
        [BITCOIND, f"-datadir={datadir}", "-regtest", "-server=1",
         "-listen=0", "-txindex=1", "-fallbackfee=0.0001",
         f"-rpcport={rpcport}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    node = Node(datadir, rpcport)
    try:
        for _ in range(600):
            if proc.poll() is not None:
                raise SystemExit("regtest bitcoind exited at startup")
            try:
                node.rpc("getblockchaininfo")
                break
            except SystemExit:
                time.sleep(0.5)
        else:
            raise SystemExit("regtest bitcoind did not come up")
        print(f"node: {node.rpc('getnetworkinfo')['subversion']} "
              f"(regtest, mocktime, test keys only)")
        # Anchor the chain clock at the prototype terms' created_at
        # so each refund's timestamp locktime (maturity + 1 day)
        # starts in the future, as it would on a live chain.
        node.cli("setmocktime", CREATED_AT)
        node.cli("createwallet", "miner")
        miner_addr = node.cli("getnewaddress", wallet="miner")
        node.mine(101, miner_addr)

        info = cargo_example("address", "usd")
        vault_addr = info["address"]
        user_addr = cargo_example("payout-address", "user")["address"]
        hp_addr = cargo_example("payout-address", "hp")["address"]
        check("SATUSD terms are the 2x prototype vault (111,111 sats "
              "per side, 222,222 total)",
              int(info["collateral_sats"]) == COLLATERAL
              and int(info["total_sats"]) == TOTAL, str(info))

        # The tail rows against the formula and the boundary grid
        # rows, before any coin moves: same split and boundary
        # price as the floor/cap, a sentinel label that is not a
        # price, and a step of its own.
        floor = cargo_example("terms-info", "usd", 0)
        below = cargo_example("terms-info", "usd", 301)
        check("step 301 row is the floor split under the "
              "unbounded-below sentinel (user 222,222 / HP 0, "
              "boundary 4,500,000 cents, price_bps 0)",
              (int(below["user_sats"]), int(below["hp_sats"]))
              == split_at(FLOOR) == (TOTAL, 0)
              and int(below["price_cents"]) == FLOOR
              == int(floor["price_cents"])
              and int(below["price_bps"]) == 0
              and int(floor["price_bps"]) == 5_000
              and int(below["total_sats"]) == TOTAL
              and int(below["maturity"]) == MATURITY,
              f'user={below["user_sats"]} hp={below["hp_sats"]} '
              f'bps={below["price_bps"]}')
        cap = cargo_example("terms-info", "usd", 300)
        above = cargo_example("terms-info", "usd", 302)
        check("step 302 row is the cap split under the "
              "unbounded-above sentinel (user 55,556 / HP 166,666, "
              "boundary 18,000,000 cents, price_bps u32::MAX)",
              (int(above["user_sats"]), int(above["hp_sats"]))
              == split_at(CAP) == (55_556, 166_666)
              and int(above["price_cents"]) == CAP
              == int(cap["price_cents"])
              and int(above["price_bps"]) == 2**32 - 1
              and int(cap["price_bps"]) == 20_000,
              f'user={above["user_sats"]} hp={above["hp_sats"]} '
              f'bps={above["price_bps"]}')

        def fund(leg):
            txid = node.cli("sendtoaddress", vault_addr,
                            f"{TOTAL / 1e8:.8f}", wallet="miner")
            node.mine(1, miner_addr)
            raw = node.rpc("getrawtransaction", txid, "true")
            vout = next(i for i, o in enumerate(raw["vout"])
                        if o["scriptPubKey"].get("address")
                        == vault_addr)
            got = round(raw["vout"][vout]["value"] * 1e8)
            check(f"{leg}: funding output holds {TOTAL:,} sats",
                  got == TOTAL, f"{got} at {txid}:{vout}")
            return txid, vout

        def refund_exists_but_unused(leg, txid, vout):
            # The exit the tails replace out here: co-signed,
            # through the secret-free receiving gate in Rust, and
            # non-final until the one-day grace past maturity.
            # Built and shown, never broadcast -- the tail CET settles.
            refund = cargo_example("refund", "usd", txid, vout,
                                   MATURITY + 86_400, 100)
            check(f"{leg}: refund still exists (111,111 - 100 sats "
                  f"to each side)",
                  int(refund["each_sats"]) == COLLATERAL - 100,
                  refund["each_sats"])
            verdict = node.rpc("testmempoolaccept",
                               json.dumps([refund["tx_hex"]]))[0]
            check(f"{leg}: refund is non-final before its locktime "
                  f"and is not used",
                  not verdict["allowed"],
                  verdict.get("reject-reason", ""))

        def settle(leg, txid, vout, cet, expected_outs,
                   expected_addrs):
            verdict = node.rpc("testmempoolaccept",
                               json.dumps([cet["tx_hex"]]))[0]
            check(f"{leg}: attested tail CET accepted by mempool",
                  verdict["allowed"], verdict.get("reject-reason", ""))
            cet_txid = node.cli("sendrawtransaction", cet["tx_hex"])
            node.mine(1, miner_addr)
            raw = node.rpc("getrawtransaction", cet_txid, "true")
            outs = [round(o["value"] * 1e8) for o in raw["vout"]]
            addrs = [o["scriptPubKey"].get("address")
                     for o in raw["vout"]]
            spent = {(i["txid"], i["vout"]) for i in raw["vin"]}
            check(f"{leg}: tail CET confirmed spending the funding "
                  f"output, outputs {expected_outs} "
                  f"(+ {FEE} fee = {TOTAL:,})",
                  outs == expected_outs
                  and sum(outs) + FEE == TOTAL
                  and spent == {(txid, vout)}
                  and raw.get("confirmations", 0) >= 1,
                  f"{outs} txid={cet_txid}")
            check(f"{leg}: outputs pay exactly the expected payout "
                  f"addresses, and the funding UTXO is gone",
                  addrs == expected_addrs
                  and node.cli("gettxout", txid, vout) in ("", "null"),
                  str(addrs))
            return cet_txid

        # --- Leg 1: below-floor tail, step 301 ---
        txid, vout = fund("step 301")
        refund_exists_but_unused("step 301", txid, vout)
        bad = cargo_example("cet", "usd", txid, vout, 301, FEE, 0)
        verdict = node.rpc("testmempoolaccept",
                           json.dumps([bad["tx_hex"]]))[0]
        check("step 301: floor (step-0) attestation secret rejected "
              "by consensus on the tail, identical outputs or not",
              not verdict["allowed"]
              and int(bad["user_output_sats"]) == TOTAL - FEE,
              verdict.get("reject-reason", ""))

        tail = cargo_example("cet", "usd", txid, vout, 301, FEE)
        check("step 301: single-output CET, user row the whole "
              "222,222, output 222,022 after the 200-sat fee the "
              "zero HP share cannot carry, HP output omitted",
              int(tail["outputs"]) == 1
              and int(tail["user_sats"]) == TOTAL
              and int(tail["user_output_sats"]) == TOTAL - FEE
              and int(tail["hp_sats"]) == 0
              and int(tail["fee_sats"]) == FEE
              and int(tail["price_cents"]) == FLOOR,
              f'outputs={tail["outputs"]} '
              f'user={tail["user_output_sats"]} hp={tail["hp_sats"]}')
        # [user_addr] alone is also the "HP gets nothing" check:
        # there is no second output for the HP address to be.
        settle("step 301", txid, vout, tail, [TOTAL - FEE],
               [user_addr])

        # --- Leg 2: above-cap tail, step 302 ---
        txid, vout = fund("step 302")
        refund_exists_but_unused("step 302", txid, vout)
        bad = cargo_example("cet", "usd", txid, vout, 302, FEE, 300)
        verdict = node.rpc("testmempoolaccept",
                           json.dumps([bad["tx_hex"]]))[0]
        check("step 302: cap (step-300) attestation secret rejected "
              "by consensus on the tail, identical outputs or not",
              not verdict["allowed"]
              and int(bad["user_output_sats"]) == 55_556,
              verdict.get("reject-reason", ""))

        tail = cargo_example("cet", "usd", txid, vout, 302, FEE)
        # The helper prints hp_sats as the HP output value, i.e.
        # already net of the fee taken from the HP share.
        check("step 302: cap-split CET, user 55,556 exact, HP "
              "output 166,666 - 200 fee = 166,466",
              int(tail["outputs"]) == 2
              and int(tail["user_sats"]) == 55_556
              and int(tail["user_output_sats"]) == 55_556
              and int(tail["hp_sats"]) == 166_666 - FEE
              and int(tail["fee_sats"]) == FEE
              and int(tail["price_cents"]) == CAP,
              f'user={tail["user_output_sats"]} hp={tail["hp_sats"]}')
        settle("step 302", txid, vout, tail, [55_556, 166_666 - FEE],
               [user_addr, hp_addr])

        print(f"\nAll {len(CHECKS)}/{len(CHECKS)} checks passed. "
              "Regtest only, test keys, named outcomes attested "
              "directly: the tails settle under consensus and the "
              "boundary secrets do not open them. Nothing about "
              "the price round, threshold tiers, Signet or a real "
              "peg follows.")
    finally:
        try:
            node.cli("stop")
            proc.wait(timeout=30)
        except Exception:
            proc.kill()
        if keep:
            print(f"datadir kept at {datadir}")
        else:
            shutil.rmtree(datadir, ignore_errors=True)


if __name__ == "__main__":
    main()
