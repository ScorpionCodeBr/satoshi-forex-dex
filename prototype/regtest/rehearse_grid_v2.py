#!/usr/bin/env python3
"""Geometric grid v2 spent in consensus (cycle 3;
docs/early-v2-edge-council.md). The two settlements the grid v2
wiring slice named and did not spend, on one throwaway regtest
node, both from real threshold DKG shares (no oracle secret on
the Rust side, reveals on stdin):

1. Unilateral early v2 at the council's edge itself. The 2x
   prototype vault's hourly TWAP closes at exactly 0.7x P0,
   which the exact-midpoint selector names step 73 -- priced
   700,602 ppm, 6.02 bp of P0 inside the line, in the outcome
   set because the trigger is a property of the observed price.
   Six stress shares attest it, the whole 170-outcome plan is
   pre-signed and gated, consensus refuses the CET before its
   locktime and the same reveal raw-adapted onto step 72, then
   confirms step 73 about seven days before maturity at the
   exact v2 split (user 158,594, HP 63,628 minus the 200 fee).
2. Maturity threshold v2 near the 1.5x floor, where the legacy
   grid's worst deviation sat. Both tier grids (303 CETs each,
   tails included) are pre-signed and gated under the announced
   v2 descriptor; six stress shares attest step 1 (335,330 ppm,
   3,017,970 cents against the 3,000,000 floor). Consensus
   refuses it before maturity and its reveal raw-adapted onto
   step 2, then confirms user 331,349 / HP 1,984 minus the fee
   -- a split no v1 row carries (v1 step 1 pays 327,869).

Non-circular: bitcoind is the verifier; rows are recomputed here
from the pinned ppm literals and only then compared with Rust;
adaptor points and the oracle set id must equal the Python
modules' independently derived values.

Honest limits: one process holds the operators' shares, the
example pre-signs with both party test secrets at setup (the
two-party sessions are library-tested, not re-spent here), the
price path is chosen, mocktime, regtest coins only. Design,
motor and simulations -- not a product, no live oracle, no
mainnet, no real funds.

Usage: python3 prototype/regtest/rehearse_grid_v2.py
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
ROOT = os.path.dirname(PROTOTYPE)
sys.path.insert(0, ROOT)

from prototype.oracle import early_settlement as es  # noqa: E402
from prototype.oracle import threshold_dlc as td  # noqa: E402

CHECKS = []
CREATED, MATURITY, FEE = 1_700_000_000, 1_700_604_800, 200
STARTS = CREATED + 3_600
P0, MINT = 9_000_000, 10_000
SIGNERS = [1, 2, 3, 4, 5, 6]


def check(name, ok, detail=""):
    CHECKS.append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}"
          + (f"  ({detail})" if detail else ""), flush=True)
    if not ok:
        raise SystemExit(f"rehearsal failed: {name} {detail}")


def row_from_ppm(ppm, total):
    """Independent v2 row: round-half-up cents from the pinned
    ppm, round-half-up user share clamped to the total."""
    price = int(Fraction(P0 * ppm, 1_000_000) + Fraction(1, 2))
    user = min(total, int(Fraction(MINT * 100_000_000, price)
                          + Fraction(1, 2)))
    return price, user, total - user


def find_tool(name):
    found = shutil.which(name)
    for extra in ("~/.local/bin", "~/.cargo/bin",
                  "~/workspace/.toolchain/bin"):
        candidate = os.path.join(os.path.expanduser(extra), name)
        if found or os.path.exists(candidate):
            return found or candidate
    raise SystemExit(f"error: {name} not found")


BITCOIND, BITCOIN_CLI, CARGO = (find_tool(n) for n in
                                ("bitcoind", "bitcoin-cli", "cargo"))


def run(cmd, **kw):
    proc = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if proc.returncode != 0:
        raise SystemExit(f"error: {' '.join(cmd)} failed\n"
                         f"{proc.stdout}\n{proc.stderr}")
    return proc.stdout.strip()


def example(*args, stdin=None):
    out = run([CARGO, "run", "--quiet", "--offline", "--release",
               "--example", "grid_v2_cet", "--",
               *[str(a) for a in args]], cwd=PROTOTYPE, input=stdin)
    return dict(line.split("=", 1) for line in out.splitlines()
                if "=" in line)


class Node:
    def __init__(self, datadir, rpcport):
        self.datadir, self.rpcport = datadir, rpcport

    def cli(self, *args, wallet=None):
        cmd = [BITCOIN_CLI, f"-datadir={self.datadir}", "-regtest",
               f"-rpcport={self.rpcport}"]
        if wallet:
            cmd.append(f"-rpcwallet={wallet}")
        return run(cmd + [str(a) for a in args])

    def rpc(self, *args, wallet=None):
        return json.loads(self.cli(*args, wallet=wallet))

    def accept(self, tx_hex):
        return self.rpc("testmempoolaccept", json.dumps([tx_hex]))[0]

    def fund(self, address, total, miner):
        txid = self.cli("sendtoaddress", address, f"{total / 1e8:.8f}",
                        wallet="miner")
        self.rpc("generatetoaddress", 1, miner)
        raw = self.rpc("getrawtransaction", txid, "true")
        vout = next(i for i, o in enumerate(raw["vout"])
                    if o["scriptPubKey"].get("address") == address)
        return txid, vout

    def confirm(self, tx_hex, miner):
        txid = self.cli("sendrawtransaction", tx_hex)
        self.rpc("generatetoaddress", 1, miner)
        raw = self.rpc("getrawtransaction", txid, "true")
        return txid, [round(o["value"] * 1e8) for o in raw["vout"]], raw


def main():
    datadir = tempfile.mkdtemp(prefix="sfd-grid-v2-regtest-")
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
        node.cli("setmocktime", CREATED)
        node.cli("createwallet", "miner")
        miner = node.cli("getnewaddress", wallet="miner")
        node.rpc("generatetoaddress", 101, miner)

        early_info = example("info", "2x", 73)
        floor_info = example("info", "1.5x", 1)
        check("v2 rows recomputed from the pinned ppm equal Rust",
              row_from_ppm(700_602, 222_222)
              == (6_305_418, 158_594, 63_628)
              and row_from_ppm(335_330, 333_333)
              == (3_017_970, 331_349, 1_984)
              and (int(early_info["price_cents"]),
                   int(early_info["user_sats"]),
                   int(early_info["hp_sats"]),
                   int(early_info["price_bps"]))
              == (6_305_418, 158_594, 63_628, 7_006)
              and (int(floor_info["price_cents"]),
                   int(floor_info["user_sats"]),
                   int(floor_info["hp_sats"]),
                   int(floor_info["total_sats"]))
              == (3_017_970, 331_349, 1_984, 333_333)
              and early_info["vault_id"] != floor_info["vault_id"])

        # Both events announced before funding: the early stress
        # event with its signed v2 grid field, and the 1.5x
        # maturity tiers under the v2 descriptor.
        event = es.EarlyThresholdEvent(
            event_id="satusd-v2-early",
            vault_id_hex=early_info["vault_id"], currency="USD",
            starts_at=STARTS, maturity=MATURITY, now=CREATED - 60,
            grid_version=2)
        signed = event.sign_announcement(SIGNERS)
        ann = event.announcement
        check("6-of-7 signed v2 early announcement verifies, grid "
              "field pinned",
              es.verify_signed_early_announcement(signed) == []
              and ann["grid"] == td.GRIDS_V2["2x"])
        tiers = td.make_oracle_set(
            event_id="satusd-v2-maturity",
            vault_id_hex=floor_info["vault_id"], currency="USD",
            maturity=MATURITY, now=CREATED - 60,
            leverage_class="1.5x", grid_version=2)
        anns = {t: ev.announcement for t, ev in tiers.items()}
        check("1.5x v2 oracle set verifies",
              td.verify_oracle_set(anns) == []
              and anns["stress"]["grid"] == td.GRIDS_V2["1.5x"])

        early_txid, early_vout = node.fund(
            early_info["address"], 222_222, miner)
        floor_txid, floor_vout = node.fund(
            floor_info["address"], 333_333, miner)

        # Leg 1: the edge itself. One cent inside the line is no
        # passage; exactly 0.7x P0 names step 73.
        hit = es.first_passage(ann, P0, [
            (STARTS, P0), (STARTS + 3_600, 6_300_001),
            (STARTS + 7_200, 6_300_000), (STARTS + 10_800, 4_000_000)])
        check("first passage is the exact-line close, step 73",
              hit == {"observed_at": STARTS + 7_200,
                      "price_cents": 6_300_000, "step": 73}, str(hit))
        shares = {i: event.attestation_share(
            i, step=73, user_sats=158_594, hp_sats=63_628,
            signer_ids=SIGNERS) for i in SIGNERS}
        reveal = event.aggregate(shares, step=73, user_sats=158_594,
                                 hp_sats=63_628)

        def early_cet(step, raw=False):
            args = ["early", "2x", early_txid, early_vout, step, FEE,
                    STARTS, ann["oracle_pubkey"], ann["nonce_pubkey"]]
            return example(*(args + ["raw-adapt"] if raw else args),
                           stdin=reveal)

        cet = early_cet(73)
        check("whole 170-outcome v2 plan pre-signed and gated; "
              "Rust adaptor point equals Python's",
              int(cet["outcomes"]) == 170
              and int(cet["locktime"]) == STARTS
              and cet["adaptor_point"] == es.early_adaptor_point(
                  ann, step=73, user_sats=158_594, hp_sats=63_628))
        verdict = node.accept(cet["tx_hex"])
        check("early v2 CET is non-final before its locktime",
              not verdict["allowed"], verdict.get("reject-reason", ""))
        node.cli("setmocktime", STARTS + 7_200)
        node.rpc("generatetoaddress", 11, miner)
        verdict = node.accept(early_cet(72, raw=True)["tx_hex"])
        check("consensus refuses the step-73 reveal on step 72",
              not verdict["allowed"], verdict.get("reject-reason", ""))
        txid, outs, raw = node.confirm(cet["tx_hex"], miner)
        check("early v2 step 73 confirmed about seven days before "
              "maturity, exact split, funding UTXO gone",
              outs == [158_594, 63_628 - FEE]
              and sum(outs) + FEE == 222_222
              and raw.get("confirmations", 0) >= 1
              and node.cli("gettxout", early_txid, early_vout)
              in ("", "null"), f"{outs} txid={txid}")

        # Leg 2: maturity stress step 1 near the 1.5x floor.
        stress = tiers["stress"]
        shares = {i: stress.participants[i].attestation_share(
            anns["stress"], step=1, user_sats=331_349, hp_sats=1_984,
            signer_ids=SIGNERS) for i in SIGNERS}
        floor_reveal = td.aggregate_attestation(
            anns["stress"], shares, step=1, user_sats=331_349,
            hp_sats=1_984,
            verification_shares=stress.verification_shares())

        def tier_cet(step, raw=False):
            args = ["tier", "1.5x", "stress", floor_txid, floor_vout,
                    step, FEE, "satusd-v2-maturity", CREATED - 60,
                    anns["normal"]["oracle_pubkey"],
                    anns["normal"]["nonce_pubkey"],
                    anns["stress"]["oracle_pubkey"],
                    anns["stress"]["nonce_pubkey"]]
            return example(*(args + ["raw-adapt"] if raw else args),
                           stdin=floor_reveal)

        cet = tier_cet(1)
        check("both 303-CET v2 tier grids gated; set id and "
              "adaptor point equal Python's",
              int(cet["outcomes"]) == 303
              and int(cet["locktime"]) == MATURITY
              and cet["oracle_set_id"] == td.oracle_set_id(anns)
              and cet["adaptor_point"] == td.outcome_adaptor_point(
                  anns["stress"], step=1, user_sats=331_349,
                  hp_sats=1_984))
        verdict = node.accept(cet["tx_hex"])
        check("stress v2 CET is non-final before maturity",
              not verdict["allowed"], verdict.get("reject-reason", ""))
        node.cli("setmocktime", MATURITY + 1_800)
        node.rpc("generatetoaddress", 11, miner)
        verdict = node.accept(tier_cet(2, raw=True)["tx_hex"])
        check("consensus refuses the step-1 reveal on step 2",
              not verdict["allowed"], verdict.get("reject-reason", ""))
        txid, outs, raw = node.confirm(cet["tx_hex"], miner)
        check("1.5x v2 step 1 confirmed near the floor, exact "
              "split no v1 row carries, funding UTXO gone",
              outs == [331_349, 1_984 - FEE]
              and sum(outs) + FEE == 333_333
              and raw.get("confirmations", 0) >= 1
              and node.cli("gettxout", floor_txid, floor_vout)
              in ("", "null"), f"{outs} txid={txid}")
        print(f"\n{len(CHECKS)}/{len(CHECKS)} checks passed "
              "(regtest, mocktime, test keys only)")
    finally:
        try:
            node.cli("stop")
        except SystemExit:
            proc.terminate()
        if "--keep-datadir" not in sys.argv:
            shutil.rmtree(datadir, ignore_errors=True)


if __name__ == "__main__":
    main()
