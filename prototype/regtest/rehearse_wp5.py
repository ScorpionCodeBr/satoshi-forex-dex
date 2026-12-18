#!/usr/bin/env python3
"""WP5/WP6 rehearsal on a local regtest node (PHASE1_PLAN.md).

Signet acceptance is blocked on faucet coins, so this rehearses
the exact on-chain legs where coins are free: a throwaway regtest
bitcoind in a temp datadir.

1. SATUSD vault funded with 222,222 sats (2 x 111,111). Negative
   control first: the step-120 (+10%) CET adapted with the
   neighbouring step-121 attestation secret must be rejected by
   testmempoolaccept — consensus, not our guard, refuses it.
   Then the correctly attested CET settles: user 101,010 sats
   (the WHITEPAPER section 3.3 +10% row exactly), HP 121,212
   minus the 200-sat fee taken from the HP share.
1b. Tier priority window (audit C2/P0-3): at maturity + 30 min
   of chain time, the normal 5-of-7 CET is non-final (consensus
   rejects it) while the stress 6-of-7 CET for the same funding
   output is accepted and confirms. A relative CSV from funding
   would have delayed nothing; this is the absolute-locktime
   mechanism under real consensus rules.
2. SATEUR vault funded with 240,000 sats (2 x 120,000), refund
   path: the co-signed timelocked refund is non-final before its
   locktime (rejected), and after the chain clock passes it returns
   120,000 - 100 sats to each side with no oracle attestation. The
   locktime is a Unix timestamp after maturity (the library refuses
   block-height locktimes and any timestamp at or before maturity),
   so the node runs on mocktime anchored at the terms' created_at
   and is advanced past the locktime for this leg.
3. WP6 manual roll: a fresh SATEUR vault settles at grid step 40
   (-30%, P1 = EUR 58,333.33): user 171,429 sats, HP 68,571 minus
   the 200-sat CET fee. The roll transaction spends both payout
   outputs plus an HP top-up UTXO into the reopened vault's
   funding output (2 x 171,428 = 342,856 sats). The gross top-up
   is the plan's exact 102,857 sats (0.00102857 BTC); the HP's
   wallet outlay is 103,256 = 102,857 + 200 CET fee + 200 roll fee
   - the user's 1-sat rounding excess (user share 171,429 vs new
   collateral floor 171,428; below dust as change, so it rides
   into the roll fee instead of vanishing silently).
4. WP6 withdrawal-shape roll: a fresh SATEUR vault settles at grid
   step 160 (+30%, P1 = EUR 108,333.33): user 92,308 sats, HP
   147,692 minus the 200-sat CET fee. The two payout outputs alone
   fund the reopened vault (2 x 92,307 = 184,614 sats) and the HP
   excess leaves as a withdrawal output of exactly 54,986 sats =
   gross HP excess 55,385 + the user's 1-sat rounding excess
   - 200 CET fee - 200 roll fee. Until this leg, the withdrawal
   shape was library-tested only; consensus had never seen it.
   The example also runs the secret-free
   verify_signed_roll_withdraw gate before emitting the hex.
5. Floor settlement (adversarial audit 2026-12-17 C1/P0-1,
   TASK-03): a fresh SATUSD vault settles at grid step 0 (-50%),
   where the HP share is 0. Before the fix this CET carried fee 0
   and a zero-value HP output and could not relay at all; it must
   now be a single-output transaction paying the user
   222,222 - 200 agreed fee = 222,022 sats, accepted by the
   mempool and confirmed under real consensus rules.

Both vaults share the test party keys, so both funding outputs
pay the same Taproot address (the MuSig2 aggregate is a pure
function of the two party keys) — the Phase 1 shape, recorded in
PHASE1_PLAN.md. This proves the transaction shapes and witnesses
validate and confirm under real consensus rules. It does NOT
prove anything about Signet: different chain, test keys, no
faucet, no public broadcast. WP5 itself still needs Signet coins.

Usage: python3 prototype/regtest/rehearse_wp5.py [--keep-datadir]
Exit code 0 only if every check passes.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROTOTYPE = os.path.dirname(HERE)

CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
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
    raise SystemExit(f"error: {name} not found (run scripts/check_signet_env.py)")


BITCOIND = find_tool("bitcoind", ["~/.local/bin", "~/workspace/.toolchain/bin"])
BITCOIN_CLI = find_tool("bitcoin-cli", ["~/.local/bin", "~/workspace/.toolchain/bin"])
CARGO = find_tool("cargo", ["~/.cargo/bin", "~/workspace/.toolchain/bin"])


def run(cmd, **kw):
    proc = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if proc.returncode != 0:
        raise SystemExit(
            f"error: {' '.join(cmd)} failed ({proc.returncode})\n"
            f"{proc.stdout}\n{proc.stderr}"
        )
    return proc.stdout.strip()


def cargo_example(*args):
    out = run(
        [CARGO, "run", "--quiet", "--example", "regtest_cet", "--",
         *[str(a) for a in args]],
        cwd=PROTOTYPE,
    )
    return dict(line.split("=", 1) for line in out.splitlines() if "=" in line)


class Node:
    def __init__(self, datadir):
        self.datadir = datadir

    def cli(self, *args, wallet=None):
        cmd = [BITCOIN_CLI, f"-datadir={self.datadir}", "-regtest"]
        if wallet:
            cmd.append(f"-rpcwallet={wallet}")
        cmd += [str(a) for a in args]
        return run(cmd)

    def rpc(self, *args, wallet=None):
        return json.loads(self.cli(*args, wallet=wallet))

    def mine(self, n, address):
        self.rpc("generatetoaddress", n, address)


def main():
    keep = "--keep-datadir" in sys.argv
    datadir = tempfile.mkdtemp(prefix="sfd-regtest-")
    proc = subprocess.Popen(
        [BITCOIND, f"-datadir={datadir}", "-regtest", "-server=1",
         "-listen=0", "-txindex=1", "-fallbackfee=0.0001"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    node = Node(datadir)
    try:
        for _ in range(100):
            try:
                node.rpc("getblockchaininfo")
                break
            except SystemExit:
                time.sleep(0.2)
        else:
            raise SystemExit("regtest bitcoind did not come up")

        # Anchor the chain clock at the prototype terms' created_at
        # (1,700,000,000 in the example) so the refund leg's
        # timestamp locktime (maturity + 1 day) starts in the
        # future, as it would on Signet.
        node.cli("setmocktime", 1_700_000_000)
        node.cli("createwallet", "miner")
        miner_addr = node.cli("getnewaddress", wallet="miner")
        node.mine(101, miner_addr)

        def fund(currency, total_sats):
            info = cargo_example("address", currency)
            check(f"{currency} total is {total_sats} sats",
                  int(info["total_sats"]) == total_sats, info["total_sats"])
            txid = node.cli("sendtoaddress", info["address"],
                            f"{total_sats / 1e8:.8f}", wallet="miner")
            node.mine(1, miner_addr)
            raw = node.rpc("getrawtransaction", txid, "true")
            vout = next(i for i, o in enumerate(raw["vout"])
                        if o["scriptPubKey"].get("address") == info["address"])
            got = round(raw["vout"][vout]["value"] * 1e8)
            check(f"{currency} funding output holds {total_sats} sats",
                  got == total_sats, f"{got} at {txid}:{vout}")
            return txid, vout

        # --- Leg 1: SATUSD settlement at the +10% CET (step 120) ---
        txid, vout = fund("usd", 222_222)
        bad = cargo_example("cet", "usd", txid, vout, 120, 200, 121)
        verdict = node.rpc("testmempoolaccept", json.dumps([bad["tx_hex"]]))[0]
        check("neighbouring-step attestation rejected by consensus",
              not verdict["allowed"], verdict.get("reject-reason", ""))

        good = cargo_example("cet", "usd", txid, vout, 120, 200)
        check("CET user payout is the section 3.3 row (101,010)",
              int(good["user_sats"]) == 101_010, good["user_sats"])
        check("CET HP payout is 121,212 - 200 fee",
              int(good["hp_sats"]) == 121_012, good["hp_sats"])
        verdict = node.rpc("testmempoolaccept", json.dumps([good["tx_hex"]]))[0]
        check("attested CET accepted by mempool", verdict["allowed"],
              verdict.get("reject-reason", ""))
        cet_txid = node.cli("sendrawtransaction", good["tx_hex"])
        node.mine(1, miner_addr)
        raw = node.rpc("getrawtransaction", cet_txid, "true")
        outs = [round(o["value"] * 1e8) for o in raw["vout"]]
        check("CET confirmed with payouts 101,010 / 121,012",
              outs == [101_010, 121_012] and raw.get("confirmations", 0) >= 1,
              str(outs))

        # --- Leg 1b: tier priority window (audit C2/P0-3) ---
        txid, vout = fund("usd", 222_222)
        maturity = 1_700_604_800
        normal = cargo_example("tier-cet", "normal", txid, vout, 100, 200)
        stress = cargo_example("tier-cet", "stress", txid, vout, 100, 200)
        check("stress CET locktime is maturity, normal is maturity + 3600",
              int(stress["locktime"]) == maturity
              and int(normal["locktime"]) == maturity + 3_600,
              f'stress={stress["locktime"]} normal={normal["locktime"]}')
        # Chain time maturity + 30 min: inside the stress window.
        node.cli("setmocktime", maturity + 1_800)
        node.mine(11, miner_addr)
        verdict = node.rpc("testmempoolaccept",
                           json.dumps([normal["tx_hex"]]))[0]
        check("normal 5-of-7 CET is non-final inside the stress window",
              not verdict["allowed"], verdict.get("reject-reason", ""))
        verdict = node.rpc("testmempoolaccept",
                           json.dumps([stress["tx_hex"]]))[0]
        check("stress 6-of-7 CET accepted inside its window",
              verdict["allowed"], verdict.get("reject-reason", ""))
        stress_txid = node.cli("sendrawtransaction", stress["tx_hex"])
        node.mine(1, miner_addr)
        raw = node.rpc("getrawtransaction", stress_txid, "true")
        check("stress CET confirmed; the funding output is spent",
              raw.get("confirmations", 0) >= 1, str(raw.get("confirmations")))

        # --- Leg 2: SATEUR refund after locktime, no attestation ---
        txid, vout = fund("eur", 240_000)
        # Maturity is created_at + 7 days = 1,700,604,800; the refund
        # locktime sits the builder's minimum grace (one day) past it.
        locktime = 1_700_604_800 + 86_400
        refund = cargo_example("refund", "eur", txid, vout, locktime, 100)
        check("refund returns 120,000 - 100 to each side",
              int(refund["each_sats"]) == 119_900, refund["each_sats"])
        verdict = node.rpc("testmempoolaccept", json.dumps([refund["tx_hex"]]))[0]
        check("refund before locktime is non-final (rejected)",
              not verdict["allowed"], verdict.get("reject-reason", ""))
        # Advance the chain clock past the locktime and mine enough
        # blocks for the median time past to pass it too.
        node.cli("setmocktime", locktime + 3_600)
        node.mine(11, miner_addr)
        verdict = node.rpc("testmempoolaccept", json.dumps([refund["tx_hex"]]))[0]
        check("refund at locktime accepted", verdict["allowed"],
              verdict.get("reject-reason", ""))
        refund_txid = node.cli("sendrawtransaction", refund["tx_hex"])
        node.mine(1, miner_addr)
        raw = node.rpc("getrawtransaction", refund_txid, "true")
        outs = [round(o["value"] * 1e8) for o in raw["vout"]]
        check("refund confirmed with 119,900 / 119,900",
              outs == [119_900, 119_900] and raw.get("confirmations", 0) >= 1,
              str(outs))

        # --- Leg 3: WP6 manual roll at -30% (step 40) ---
        txid, vout = fund("eur", 240_000)
        settle = cargo_example("cet", "eur", txid, vout, 40, 200)
        check("roll CET user payout is 171,429",
              int(settle["user_sats"]) == 171_429, settle["user_sats"])
        check("roll CET HP payout is 68,571 - 200 fee",
              int(settle["hp_sats"]) == 68_371, settle["hp_sats"])
        check("roll CET price is EUR 58,333.33",
              int(settle["price_cents"]) == 5_833_333, settle["price_cents"])
        cet_txid = node.cli("sendrawtransaction", settle["tx_hex"])
        node.mine(1, miner_addr)

        hp_addr = cargo_example("payout-address", "hp")["address"]
        topup_outlay = 103_256
        topup_txid = node.cli("sendtoaddress", hp_addr,
                              f"{topup_outlay / 1e8:.8f}", wallet="miner")
        node.mine(1, miner_addr)
        raw = node.rpc("getrawtransaction", topup_txid, "true")
        topup_vout = next(i for i, o in enumerate(raw["vout"])
                          if o["scriptPubKey"].get("address") == hp_addr)

        roll = cargo_example("roll", cet_txid, 200, topup_txid,
                             topup_vout, topup_outlay)
        check("gross HP top-up is the plan's exact 102,857 sats",
              int(roll["gross_top_up_sats"]) == 102_857,
              roll["gross_top_up_sats"])
        check("reopened collateral is 171,428 sats per side",
              int(roll["new_collateral_sats"]) == 171_428,
              roll["new_collateral_sats"])
        check("user rounding excess is exactly 1 sat",
              int(roll["user_excess_sats"]) == 1, roll["user_excess_sats"])
        check("roll fee is 200 sats (outlay = top-up + CET fee + roll "
              "fee - user excess)",
              int(roll["fee_sats"]) == 200
              and topup_outlay == 102_857 + 200 + 200 - 1,
              roll["fee_sats"])
        verdict = node.rpc("testmempoolaccept",
                           json.dumps([roll["tx_hex"]]))[0]
        check("roll transaction accepted by mempool", verdict["allowed"],
              verdict.get("reject-reason", ""))
        roll_txid = node.cli("sendrawtransaction", roll["tx_hex"])
        node.mine(1, miner_addr)
        raw = node.rpc("getrawtransaction", roll_txid, "true")
        outs = [round(o["value"] * 1e8) for o in raw["vout"]]
        check("reopened vault funded with 342,856 sats on chain",
              outs == [342_856] and raw.get("confirmations", 0) >= 1,
              str(outs))
        spent = {(i["txid"], i["vout"]) for i in raw["vin"]}
        check("roll spends both CET payouts and the top-up UTXO",
              spent == {(cet_txid, 0), (cet_txid, 1),
                        (topup_txid, topup_vout)},
              str(spent))

        # --- Leg 4: WP6 withdrawal-shape roll at +30% (step 160) ---
        txid, vout = fund("eur", 240_000)
        settle = cargo_example("cet", "eur", txid, vout, 160, 200)
        check("withdrawal-roll CET user payout is 92,308",
              int(settle["user_sats"]) == 92_308, settle["user_sats"])
        check("withdrawal-roll CET HP payout is 147,692 - 200 fee",
              int(settle["hp_sats"]) == 147_492, settle["hp_sats"])
        check("withdrawal-roll CET price is EUR 108,333.33",
              int(settle["price_cents"]) == 10_833_333,
              settle["price_cents"])
        cet_txid = node.cli("sendrawtransaction", settle["tx_hex"])
        node.mine(1, miner_addr)

        roll = cargo_example("roll-withdraw", cet_txid, 200)
        check("reopened collateral is 92,307 sats per side",
              int(roll["new_collateral_sats"]) == 92_307,
              roll["new_collateral_sats"])
        check("HP withdrawal is exactly 54,986 sats (gross excess "
              "55,385 + user excess 1 - CET fee 200 - roll fee 200)",
              int(roll["withdrawal_sats"]) == 54_986
              and int(roll["user_excess_sats"]) == 1
              and int(roll["fee_sats"]) == 200,
              roll["withdrawal_sats"])
        verdict = node.rpc("testmempoolaccept",
                           json.dumps([roll["tx_hex"]]))[0]
        check("withdrawal-roll transaction accepted by mempool",
              verdict["allowed"], verdict.get("reject-reason", ""))
        roll_txid = node.cli("sendrawtransaction", roll["tx_hex"])
        node.mine(1, miner_addr)
        raw = node.rpc("getrawtransaction", roll_txid, "true")
        outs = [round(o["value"] * 1e8) for o in raw["vout"]]
        check("reopened vault 184,614 + HP withdrawal 54,986 "
              "confirmed on chain",
              outs == [184_614, 54_986]
              and raw.get("confirmations", 0) >= 1,
              str(outs))
        spent = {(i["txid"], i["vout"]) for i in raw["vin"]}
        check("withdrawal roll spends exactly the two CET payouts",
              spent == {(cet_txid, 0), (cet_txid, 1)}, str(spent))
        hp_addr = cargo_example("payout-address", "hp")["address"]
        check("withdrawal output pays the HP payout address",
              raw["vout"][1]["scriptPubKey"].get("address") == hp_addr,
              str(raw["vout"][1]["scriptPubKey"].get("address")))

        # --- Leg 5: floor settlement at -50% (step 0, audit C1) ---
        txid, vout = fund("usd", 222_222)
        floor = cargo_example("cet", "usd", txid, vout, 0, 200)
        check("floor CET is single-output, HP output omitted",
              int(floor["outputs"]) == 1 and int(floor["hp_sats"]) == 0,
              f'outputs={floor["outputs"]} hp={floor["hp_sats"]}')
        check("floor CET pays the user 2C - agreed fee (222,022) "
              "with a positive fee",
              int(floor["user_output_sats"]) == 222_022
              and int(floor["fee_sats"]) == 200,
              f'user={floor["user_output_sats"]} fee={floor["fee_sats"]}')
        verdict = node.rpc("testmempoolaccept",
                           json.dumps([floor["tx_hex"]]))[0]
        check("floor CET accepted by mempool (relayable, no dust)",
              verdict["allowed"], verdict.get("reject-reason", ""))
        floor_txid = node.cli("sendrawtransaction", floor["tx_hex"])
        node.mine(1, miner_addr)
        raw = node.rpc("getrawtransaction", floor_txid, "true")
        outs = [round(o["value"] * 1e8) for o in raw["vout"]]
        check("floor CET confirmed with the single 222,022-sat output",
              outs == [222_022] and raw.get("confirmations", 0) >= 1,
              str(outs))
        user_addr = cargo_example("payout-address", "user")["address"]
        check("floor output pays the user payout address",
              raw["vout"][0]["scriptPubKey"].get("address") == user_addr,
              str(raw["vout"][0]["scriptPubKey"].get("address")))

        print(f"\nAll {len(CHECKS)} checks passed. "
              "Regtest only — WP5 ran on Signet 2026-12-15 (block 335268); the WP6 roll due 2026-12-22 is a dated observation, not this rehearsal.")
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
