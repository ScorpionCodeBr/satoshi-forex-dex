#!/usr/bin/env python3
"""V1_RULER slice A11: a SATBRL vault funded, settled and rolled
on a throwaway regtest node under real Bitcoin consensus rules.

Until this rehearsal the SATBRL leg, feeds and offline path were
ready and the vault had never been funded: BRL terms existed in
Rust, the PTAX-midpoint leg in Python, and consensus had only
ever seen SATUSD/SATEUR. This closes that gap for the pinned
prototype SATBRL vault (terms.rs `satbrl_prototype`, WHITEPAPER.md
section 3.5): a R$ 10,000 mint at the live spot median
R$ 513,000.00 a mint binds to, 1,949,317 sats per side,
3,898,634 sats total.

Prices are SYNTHETIC regtest prices, labelled as such -- not
market data, not a PTAX publication. They are chosen so the real
`prototype/oracle/brl_leg.py` path (both PTAX sides required,
exact midpoint, DECISIONS.md section 20; live-spot median;
0.5% cross-divergence halt) derives a settlement fix that lands
exactly on a grid step, so no quantization hides inside the
numbers below:

1. Top-up roll at -30%: synthetic BTC/USD $63,000 x synthetic
   PTAX midpoint 5.70 (buy 5.699660 / sell 5.700340) = fix
   R$ 359,100.00 = 0.70 x P0, grid step 40. Negative controls
   first: a cross-divergent leg halts and selects no price, and
   the step-40 CET adapted with the neighbouring step-41
   attestation secret is rejected by consensus itself. Then the
   correctly attested CET confirms (user 2,784,740 / HP
   1,113,694 sats, the 200-sat CET fee taken from the HP share)
   and the roll spends both payouts plus an HP top-up UTXO into
   the reopened vault (5,569,478 sats). Gross top-up exactly
   1,670,845 sats; HP wallet outlay 1,671,244 = top-up + 200 CET
   fee + 200 roll fee - the user's 1-sat rounding excess.
2. Withdrawal roll at +30%: synthetic BTC/USD $117,000 x the
   same synthetic PTAX midpoint = fix R$ 666,900.00 = 1.30 x P0,
   grid step 160. The CET confirms (user 1,499,475 / HP
   2,398,959 net of the CET fee); the two payouts alone fund the
   reopened vault (2,998,950 sats) and the HP excess leaves as a
   withdrawal of exactly 899,284 sats = gross HP excess 899,684
   + user excess 0 - 200 CET fee - 200 roll fee, paid to the HP
   payout address. Both signed rolls pass their secret-free
   receiving gate in Rust before any hex is emitted.

Who pays, every line: the CET fee comes out of the HP share; the
roll fee is carried by the HP (inside the top-up outlay in leg 1,
out of the withdrawal in leg 2), except the user's sub-dust
1-sat rounding excess in leg 1, which rides into the roll fee
instead of vanishing. The regtest miner pays the funding
transaction's own network fee outside the vault ledger. Integer
satoshis throughout; payouts are recomputed here from the
published formula and only then compared with Rust and chain.

Honest limits: the oracle attestation is the rehearsal test
oracle of `rehearse_wp5.py` (A3), not a threshold set (A9) and
not a signed price round wired to the step (A10) -- what is new
and proved here is BRL terms + the PTAX-midpoint leg selecting
the settlement/roll price + funding/CET/both roll shapes under
consensus. The synthetic fixes land exactly on steps; a real fix
generally quantizes to the nearest 0.5% CET (`cet_for_price`),
which the grid tests cover and this run deliberately does not
blur. One funding output paid by the miner, so the two parties'
separate contributions and pre-broadcast setup exchange are not
proved here. Test party keys, mocktime clock, regtest coins.
Nothing about Signet, live PTAX/spot feeds, liquidity or a real
peg follows. No mainnet, no real funds, no token.

Usage: python3 prototype/regtest/rehearse_satbrl.py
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
sys.path.insert(0, PROTOTYPE)
sys.path.insert(0, os.path.join(PROTOTYPE, "oracle"))

import brl_leg  # noqa: E402
import lifecycle  # noqa: E402

CHECKS = []
FEE = 200
CREATED_AT = 1_700_000_000
MATURITY = CREATED_AT + 604_800
P0 = 51_300_000          # centavos, live spot median a mint binds to
MINT = 1_000_000         # centavos, R$ 10,000
TOTAL = 3_898_634        # 2 x 1,949,317 sats
# SYNTHETIC regtest PTAX pair (midpoint 5.70 exactly); not a
# publication, not market data. See the module docstring.
PTAX_BUY_MICRO = 5_699_660
PTAX_SELL_MICRO = 5_700_340
PTAX_DATE = "2023-11-21"  # the mocktime maturity date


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
    out = run([CARGO, "run", "--quiet", "--example", "regtest_cet",
               "--", *[str(a) for a in args]], cwd=PROTOTYPE)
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


def synthetic_leg(btc_usd_cents, live_brl):
    """One SATBRL leg through the real brl_leg.py, synthetic inputs."""
    return brl_leg.build_brl_leg(
        btc_usd_cents=btc_usd_cents,
        ptax_buy_usd_brl_micro=PTAX_BUY_MICRO,
        ptax_sell_usd_brl_micro=PTAX_SELL_MICRO,
        ptax_date=PTAX_DATE,
        btc_brl_spot_prices={"venue-a": live_brl - 100.0,
                             "venue-b": float(live_brl),
                             "venue-c": live_brl + 100.0},
        now=MATURITY)


def expected(step):
    """Independent recomputation from the published formula: grid
    price P0 * (5000 + 50*step) bps to the nearest centavo, user
    round-half-up(notional * 1e8 / price) clamped, HP the rest,
    reopened collateral the floor. Exact fractions, no floats."""
    price = int(Fraction(P0 * (5_000 + 50 * step), 10_000)
                + Fraction(1, 2))
    user = min(TOTAL, int(Fraction(MINT * 100_000_000, price)
                          + Fraction(1, 2)))
    return price, user, TOTAL - user, MINT * 100_000_000 // price


def main():
    keep = "--keep-datadir" in sys.argv
    datadir = tempfile.mkdtemp(prefix="sfd-a11-regtest-")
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
              f"(regtest, mocktime, synthetic BRL prices)")
        node.cli("setmocktime", CREATED_AT)
        node.cli("createwallet", "miner")
        miner_addr = node.cli("getnewaddress", wallet="miner")
        node.mine(101, miner_addr)

        info = cargo_example("address", "brl")
        check("SATBRL terms are the pinned prototype vault "
              "(1,949,317 sats per side, 3,898,634 total)",
              int(info["collateral_sats"]) == 1_949_317
              and int(info["total_sats"]) == TOTAL, str(info))
        check("vault id is the cross-language pinned BRL vector",
              cargo_example("terms-info", "brl", 40)["vault_id"]
              == "fa601e61f604e028dbf18d47602d496d6088526733"
                 "d73a2dc4d0348869e0040b")

        def fund():
            txid = node.cli("sendtoaddress", info["address"],
                            f"{TOTAL / 1e8:.8f}", wallet="miner")
            node.mine(1, miner_addr)
            raw = node.rpc("getrawtransaction", txid, "true")
            vout = next(i for i, o in enumerate(raw["vout"])
                        if o["scriptPubKey"].get("address")
                        == info["address"])
            got = round(raw["vout"][vout]["value"] * 1e8)
            check("SATBRL funding output confirmed with 3,898,634 sats",
                  got == TOTAL and raw.get("confirmations", 0) >= 1,
                  f"{got} at {txid}:{vout} "
                  f"height={node.rpc('getblockcount')}")
            return txid, vout

        def settle(step, btc_usd_cents, live_brl, bad_step=None):
            leg, halts = synthetic_leg(btc_usd_cents, live_brl)
            fix = brl_leg.select_price_cents(leg, "settlement", halts)
            roll_fix = brl_leg.select_price_cents(leg, "roll", halts)
            price, user, hp, new_c = expected(step)
            row = lifecycle.cet_for_price(P0, MINT, TOTAL, fix)
            check(f"PTAX-midpoint fix {fix} centavos selects step "
                  f"{step} exactly, roll binds to the same fix, "
                  f"+-30% trigger due",
                  not halts and fix == price == roll_fix
                  and row["step"] == step
                  and (row["user_sats"], row["hp_sats"]) == (user, hp)
                  and lifecycle.roll_due(P0, fix, MATURITY, MATURITY),
                  f"fix={fix} row={row}")
            txid, vout = fund()
            if bad_step is not None:
                bad = cargo_example("cet", "brl", txid, vout, step,
                                    FEE, bad_step)
                verdict = node.rpc("testmempoolaccept",
                                   json.dumps([bad["tx_hex"]]))[0]
                check("neighbouring-step attestation rejected by "
                      "consensus", not verdict["allowed"],
                      verdict.get("reject-reason", ""))
            good = cargo_example("cet", "brl", txid, vout, step, FEE)
            check(f"step-{step} CET row matches the independent "
                  f"formula (user {user}, HP {hp} - {FEE} fee)",
                  int(good["price_cents"]) == price
                  and int(good["user_sats"]) == user
                  and int(good["hp_sats"]) == hp - FEE
                  and int(good["fee_sats"]) == FEE, str(good))
            verdict = node.rpc("testmempoolaccept",
                               json.dumps([good["tx_hex"]]))[0]
            check("attested SATBRL CET accepted by mempool",
                  verdict["allowed"], verdict.get("reject-reason", ""))
            cet_txid = node.cli("sendrawtransaction", good["tx_hex"])
            node.mine(1, miner_addr)
            raw = node.rpc("getrawtransaction", cet_txid, "true")
            outs = [round(o["value"] * 1e8) for o in raw["vout"]]
            check(f"step-{step} CET confirmed on chain",
                  outs == [user, hp - FEE]
                  and raw.get("confirmations", 0) >= 1,
                  f"{outs} txid={cet_txid} "
                  f"height={node.rpc('getblockcount')}")
            return cet_txid, user, hp, new_c

        # Halted-leg negative control, before any money moves: a
        # live median 2% from the PTAX fix halts the whole leg and
        # no settlement price may be selected from it.
        leg, halts = synthetic_leg(6_300_000, 366_282)
        try:
            brl_leg.select_price_cents(leg, "settlement", halts)
            selected = True
        except ValueError:
            selected = False
        check("cross-divergent BRL leg halts and selects no price",
              bool(halts) and not selected, "; ".join(halts))

        # --- Leg 1: -30% settle + top-up roll (step 40) ---
        cet_txid, user, hp, new_c = settle(40, 6_300_000, 359_100,
                                           bad_step=41)
        check("leg-1 literals: user 2,784,740 / HP gross 1,113,894 "
              "/ reopened 2,784,739 per side",
              (user, hp, new_c) == (2_784_740, 1_113_894, 2_784_739))
        gross_top_up = new_c - hp
        outlay = gross_top_up + FEE + FEE - (user - new_c)
        check("who pays leg 1: HP outlay 1,671,244 = gross top-up "
              "1,670,845 + 200 CET fee + 200 roll fee - 1-sat user "
              "excess", (gross_top_up, outlay) == (1_670_845, 1_671_244))
        hp_addr = cargo_example("payout-address", "hp")["address"]
        topup_txid = node.cli("sendtoaddress", hp_addr,
                              f"{outlay / 1e8:.8f}", wallet="miner")
        node.mine(1, miner_addr)
        raw = node.rpc("getrawtransaction", topup_txid, "true")
        topup_vout = next(i for i, o in enumerate(raw["vout"])
                          if o["scriptPubKey"].get("address") == hp_addr)
        roll = cargo_example("roll-at", "brl", 40, cet_txid, FEE,
                             topup_txid, topup_vout, outlay)
        check("roll ledger exact (gross top-up, reopened collateral, "
              "1-sat excess, 200-sat fee; conservation holds)",
              int(roll["gross_top_up_sats"]) == gross_top_up
              and int(roll["new_collateral_sats"]) == new_c
              and int(roll["user_excess_sats"]) == 1
              and int(roll["fee_sats"]) == FEE
              and user + (hp - FEE) + outlay == 2 * new_c + FEE,
              str(roll))
        verdict = node.rpc("testmempoolaccept",
                           json.dumps([roll["tx_hex"]]))[0]
        check("SATBRL top-up roll accepted by mempool",
              verdict["allowed"], verdict.get("reject-reason", ""))
        roll_txid = node.cli("sendrawtransaction", roll["tx_hex"])
        node.mine(1, miner_addr)
        raw = node.rpc("getrawtransaction", roll_txid, "true")
        outs = [round(o["value"] * 1e8) for o in raw["vout"]]
        spent = {(i["txid"], i["vout"]) for i in raw["vin"]}
        check("reopened SATBRL vault 5,569,478 sats confirmed, "
              "spending both CET payouts and the top-up UTXO",
              outs == [5_569_478]
              and raw.get("confirmations", 0) >= 1
              and spent == {(cet_txid, 0), (cet_txid, 1),
                            (topup_txid, topup_vout)},
              f"{outs} txid={roll_txid} "
              f"height={node.rpc('getblockcount')}")

        # --- Leg 2: +30% settle + withdrawal roll (step 160) ---
        cet_txid, user, hp, new_c = settle(160, 11_700_000, 666_900)
        withdrawal = (hp - new_c) + (user - new_c) - FEE - FEE
        check("leg-2 literals and who pays: user 1,499,475 / HP "
              "gross 2,399,159 / reopened 1,499,475 per side; "
              "withdrawal 899,284 = HP excess 899,684 + user "
              "excess 0 - 200 CET fee - 200 roll fee",
              (user, hp, new_c, withdrawal)
              == (1_499_475, 2_399_159, 1_499_475, 899_284))
        roll = cargo_example("roll-withdraw-at", "brl", 160,
                             cet_txid, FEE)
        check("withdrawal-roll ledger exact; conservation holds",
              int(roll["new_collateral_sats"]) == new_c
              and int(roll["withdrawal_sats"]) == withdrawal
              and int(roll["user_excess_sats"]) == 0
              and int(roll["fee_sats"]) == FEE
              and user + (hp - FEE) == 2 * new_c + withdrawal + FEE,
              str(roll))
        verdict = node.rpc("testmempoolaccept",
                           json.dumps([roll["tx_hex"]]))[0]
        check("SATBRL withdrawal roll accepted by mempool",
              verdict["allowed"], verdict.get("reject-reason", ""))
        roll_txid = node.cli("sendrawtransaction", roll["tx_hex"])
        node.mine(1, miner_addr)
        raw = node.rpc("getrawtransaction", roll_txid, "true")
        outs = [round(o["value"] * 1e8) for o in raw["vout"]]
        spent = {(i["txid"], i["vout"]) for i in raw["vin"]}
        check("reopened SATBRL vault 2,998,950 + HP withdrawal "
              "899,284 confirmed, withdrawal to the HP payout "
              "address, spending exactly the two CET payouts",
              outs == [2_998_950, 899_284]
              and raw.get("confirmations", 0) >= 1
              and raw["vout"][1]["scriptPubKey"].get("address")
              == hp_addr
              and spent == {(cet_txid, 0), (cet_txid, 1)},
              f"{outs} txid={roll_txid} "
              f"height={node.rpc('getblockcount')}")

        print(f"\nAll {len(CHECKS)} checks passed. Regtest only, "
              f"synthetic BRL prices -- no Signet, live feed, "
              f"liquidity or real peg is proved.")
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
