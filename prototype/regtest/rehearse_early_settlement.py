#!/usr/bin/env python3
"""Unilateral early settlement on a local regtest node (C8
remainder 2, threshold path; docs/early-settlement-council.md).

The SATUSD 2x prototype vault (111,111 sats a side, P0 $90,000)
falls 40% on an hourly TWAP close two hours into its life. The
counterparty refuses to roll -- and is never asked again: six of
seven stress operators attest the first-passage step from real
DKG shares (prototype/oracle/early_settlement.py), and the
pre-signed early CET is completed from that public reveal alone
(sfd-vault/src/early_settle.rs) and confirmed about seven days
before the maturity tiers could settle anything.

Checks, under real consensus: the CET is non-final before its
locktime; the same reveal raw-adapted onto the neighbouring step
is refused by consensus itself, not our guard; the attested CET
confirms at the exact -40% split (user 185,185, HP 37,037 minus
the 200-sat fee from the HP share); and after the refund locktime
passes, the co-signed refund is dead -- one UTXO, one spend, so
an early settlement can never co-confirm with a maturity CET or
a refund.

Honest limits: one process holds the operators' shares and the
example pre-signs with both party test secrets at setup (the
two-party sessions are a named remainder), the price path is
chosen, not a live feed, and this depends on the threshold
attesting -- Bitcoin today has no covenant that could do it
without them. The cohort checkpoint path is library-tested, not
spent here. Regtest coins only, never mainnet.

Usage: python3 prototype/regtest/rehearse_early_settlement.py
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROTOTYPE = os.path.dirname(HERE)
ROOT = os.path.dirname(PROTOTYPE)
sys.path.insert(0, ROOT)

from prototype.oracle import early_settlement as es  # noqa: E402

CHECKS = []
CREATED, MATURITY, TOTAL, FEE = 1_700_000_000, 1_700_604_800, 222_222, 200
STARTS = CREATED + 3_600
STEP, USER, HP = 20, 185_185, 37_037     # -40%: $54,000.00


def check(name, ok, detail=""):
    CHECKS.append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}"
          + (f"  ({detail})" if detail else ""), flush=True)
    if not ok:
        raise SystemExit(f"rehearsal failed: {name} {detail}")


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


def example(name, *args, stdin=None):
    out = run([CARGO, "run", "--quiet", "--offline", "--release",
               "--example", name, "--", *[str(a) for a in args]],
              cwd=PROTOTYPE, input=stdin)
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


def main():
    datadir = tempfile.mkdtemp(prefix="sfd-early-regtest-")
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

        info = example("early_cet", "info", STEP)
        check("prototype vault and -40% row recomputed",
              int(info["total_sats"]) == TOTAL
              and (int(info["user_sats"]), int(info["hp_sats"]))
              == (USER, HP) and int(info["maturity"]) == MATURITY
              and int(info["price_cents"]) == 5_400_000, str(info))

        # The early stress event, announced and signed before funding.
        event = es.EarlyThresholdEvent(
            event_id="satusd-early", vault_id_hex=info["vault_id"],
            currency="USD", starts_at=STARTS, maturity=MATURITY,
            now=CREATED - 60)
        signed = event.sign_announcement([1, 2, 3, 4, 5, 6])
        check("6-of-7 signed early announcement verifies",
              es.verify_signed_early_announcement(signed) == [])
        ann = event.announcement

        txid = node.cli("sendtoaddress", info["address"],
                        f"{TOTAL / 1e8:.8f}", wallet="miner")
        node.rpc("generatetoaddress", 1, miner)
        raw = node.rpc("getrawtransaction", txid, "true")
        vout = next(i for i, o in enumerate(raw["vout"])
                    if o["scriptPubKey"].get("address") == info["address"])
        check("funding output holds the vault total",
              round(raw["vout"][vout]["value"] * 1e8) == TOTAL)

        # Hourly closes: calm, -20%, then -40%. First passage names
        # step 20; the counterparty's refusal is not an input.
        hit = es.first_passage(ann, 9_000_000, [
            (STARTS, 9_000_000), (STARTS + 3_600, 7_200_000),
            (STARTS + 7_200, 5_400_000), (STARTS + 10_800, 4_000_000)])
        check("first passage is the -40% close, not the later crash",
              hit == {"observed_at": STARTS + 7_200,
                      "price_cents": 5_400_000, "step": STEP}, str(hit))
        signers = [1, 2, 3, 4, 5, 6]
        shares = {i: event.attestation_share(
            i, step=STEP, user_sats=USER, hp_sats=HP, signer_ids=signers)
            for i in signers}
        reveal = event.aggregate(shares, step=STEP, user_sats=USER,
                                 hp_sats=HP)
        check("six shares reveal exactly step 20",
              es.verify_early_attestation(ann, reveal, step=STEP,
                                          user_sats=USER, hp_sats=HP))

        cet = example("early_cet", "cet", txid, vout, STEP, FEE, STARTS,
                      ann["oracle_pubkey"], ann["nonce_pubkey"],
                      stdin=reveal)
        check("whole 184-outcome plan pre-signed and gated; Rust "
              "adaptor point equals Python's",
              int(cet["outcomes"]) == 184
              and int(cet["locktime"]) == STARTS
              and cet["adaptor_point"] == es.early_adaptor_point(
                  ann, step=STEP, user_sats=USER, hp_sats=HP))
        verdict = node.accept(cet["tx_hex"])
        check("early CET is non-final before its locktime",
              not verdict["allowed"], verdict.get("reject-reason", ""))

        # Chain time to the -40% close: mocktime plus enough blocks
        # for median-time-past to pass the locktime.
        node.cli("setmocktime", STARTS + 7_200)
        node.rpc("generatetoaddress", 11, miner)
        bad = example("early_cet", "cet", txid, vout, STEP - 1, FEE,
                      STARTS, ann["oracle_pubkey"], ann["nonce_pubkey"],
                      "raw-adapt", stdin=reveal)
        verdict = node.accept(bad["tx_hex"])
        check("consensus refuses the step-20 reveal on step 19",
              not verdict["allowed"], verdict.get("reject-reason", ""))
        verdict = node.accept(cet["tx_hex"])
        check("attested early CET accepted about seven days before "
              "maturity", verdict["allowed"],
              verdict.get("reject-reason", ""))
        cet_txid = node.cli("sendrawtransaction", cet["tx_hex"])
        node.rpc("generatetoaddress", 1, miner)
        raw = node.rpc("getrawtransaction", cet_txid, "true")
        outs = [round(o["value"] * 1e8) for o in raw["vout"]]
        check("confirmed at the -40% split, fee from the HP share, "
              "funding UTXO gone",
              outs == [USER, HP - FEE] and sum(outs) + FEE == TOTAL
              and raw.get("confirmations", 0) >= 1
              and node.cli("gettxout", txid, vout) in ("", "null"),
              f"{outs} txid={cet_txid}")

        # One UTXO, one spend: past the refund locktime the refund
        # the refusing counterparty was counting on is dead.
        refund = example("regtest_cet", "refund", "usd", txid, vout,
                         MATURITY + 86_400, 100)
        node.cli("setmocktime", MATURITY + 90_000)
        node.rpc("generatetoaddress", 11, miner)
        verdict = node.accept(refund["tx_hex"])
        check("refund after its locktime is refused: the early CET "
              "already spent the only output",
              not verdict["allowed"], verdict.get("reject-reason", ""))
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
