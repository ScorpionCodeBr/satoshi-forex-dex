#!/usr/bin/env python3
"""Cohort early checkpoint spent under consensus (C8 remainder 2,
wiring round; docs/early-settlement-council.md).

The threshold rehearsal proved the per-vault first-passage event.
This one spends the other half of the decision for real: standing
six-hourly checkpoints attesting the TWAP bucket base-4, digit by
digit, under one stress key that never learns a vault. Two
prototype vaults (same terms, two funding outputs) each pre-sign
the whole three-checkpoint plan -- fine trigger buckets plus
dyadic tail prefixes, nothing in band -- and then:

- checkpoint 1 attests an in-band bucket: the verified reveal
  completes no row of either plan, because nothing was signed
  for it (checked row by row, not by adjective);
- checkpoint 2 attests about -40%: the fine-bucket CET is
  non-final before its checkpoint locktime, the same digit
  secret raw-adapted onto the neighbouring bucket is refused by
  consensus itself, and the attested CET confirms at the bucket
  representative's split, days before maturity;
- checkpoint 3 attests below the floor: the second vault spends
  a tail *prefix* row (fewer than seven digits fixed) as the
  single-output clamp, so the prefix shape is consensus-proved,
  not only the fine one;
- past the refund locktime, the first vault's refund is dead:
  one UTXO, one spend.

Honest limits: one process holds the operators' shares, the Rust
helper pre-signs with both party test secrets at setup (the
two-party sessions are library-tested in early_wire.rs, not
driven here), prices are chosen, and this depends on the 6-of-7
stress threshold attesting -- Bitcoin today has no covenant that
could do it without them. Regtest coins only, never mainnet.

Usage: python3 prototype/regtest/rehearse_cohort_early.py
"""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from prototype.oracle import cohort_attestation as cohort  # noqa: E402
from prototype.oracle import early_settlement as es  # noqa: E402
from prototype.oracle import frost  # noqa: E402
from rehearse_early_settlement import (  # noqa: E402
    BITCOIND, CHECKS, Node, check, example)

CREATED, MATURITY, TOTAL, FEE = 1_700_000_000, 1_700_604_800, 222_222, 200
P0, MINT = 9_000_000, 10_000
SIGNERS = [1, 2, 3, 4, 5, 6]


def rows_csv(plans):
    lines = []
    for index, plan in enumerate(plans):
        for row_index, row in enumerate(plan):
            lines.append(
                f"{index * 100_000 + row_index},{row['locktime']},"
                f"{row['price_cents']},{row['user_sats']},"
                f"{row['hp_sats']},{row['adaptor_point']}")
    return lines


def completing(plans, index, reveal):
    """[(id, row, secret)] of one checkpoint's plan that the
    verified reveal completes. The design says zero or one."""
    out = []
    for row_index, row in enumerate(plans[index]):
        secret = es.completion_secret(row, reveal)
        if secret is not None:
            out.append((index * 100_000 + row_index, row, secret))
    return out


def main():
    datadir = tempfile.mkdtemp(prefix="sfd-cohort-early-")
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

        checkpoints = es.checkpoints_for_vault(CREATED, MATURITY)[:3]
        check("three standing six-hourly checkpoints before maturity",
              len(checkpoints) == 3
              and all(t % 21_600 == 0 and t < MATURITY
                      for t in checkpoints), str(checkpoints))
        # One stress key, seven fresh digit nonces a checkpoint:
        # the operator price the council counted, run here.
        key_shares = frost.dkg(es.THRESHOLD, es.PARTICIPANTS)
        events = [es.CohortCheckpointEvent(
            currency="USD", checkpoint=t, now=CREATED - 8 * 86_400,
            key_shares=key_shares) for t in checkpoints]
        check("signed checkpoint announcements verify, one stress "
              "key, no vault named",
              all(es.verify_signed_checkpoint_announcement(
                      e.sign_announcement(SIGNERS)) == []
                  for e in events)
              and len({e.announcement["oracle_pubkey"]
                       for e in events}) == 1
              and all("vault" not in str(e.announcement)
                      for e in events))
        plans = [es.cohort_early_plan(e.announcement, P0, MINT, "2x")
                 for e in events]
        check("171 rows a checkpoint at 2x (fine buckets + tail "
              "prefixes, nothing in band)",
              [len(p) for p in plans] == [171, 171, 171]
              and all(any(len(r["digits"]) < 7 for r in p)
                      for p in plans))
        csv_lines = rows_csv(plans)

        info = example("early_cet", "info", 20)
        vaults = []
        for _ in range(2):
            txid = node.cli("sendtoaddress", info["address"],
                            f"{TOTAL / 1e8:.8f}", wallet="miner")
            node.rpc("generatetoaddress", 1, miner)
            raw = node.rpc("getrawtransaction", txid, "true")
            vout = next(i for i, o in enumerate(raw["vout"])
                        if o["scriptPubKey"].get("address")
                        == info["address"])
            vaults.append((txid, vout))
        check("two funding outputs, the vault total each",
              len({t for t, _ in vaults}) == 2)

        # Checkpoint 1: in band. Unconditional attestation, and
        # the reveal completes nothing that was signed.
        in_band = cohort.bucket_for_price(P0)
        reveal1 = events[0].attest_bucket(in_band, SIGNERS)
        check("in-band checkpoint reveal verifies digit by digit",
              es.verify_checkpoint_reveal(
                  events[0].announcement, reveal1) == [])
        check("in-band reveal completes no row of the plan",
              completing(plans, 0, reveal1) == [],
              f"bucket {in_band}")

        # Checkpoint 2: about -40%, a fine bucket.
        bucket = cohort.bucket_for_price(5_400_000)
        reveal2 = events[1].attest_bucket(bucket, SIGNERS)
        hits = completing(plans, 1, reveal2)
        check("trigger reveal completes exactly one fine row",
              es.verify_checkpoint_reveal(
                  events[1].announcement, reveal2) == []
              and len(hits) == 1 and hits[0][1]["kind"] == "bucket"
              and hits[0][1]["bucket_lo"] == bucket
              and len(hits[0][1]["digits"]) == 7,
              f"bucket {bucket} row {hits[0][1]['user_sats']}/"
              f"{hits[0][1]['hp_sats']}" if hits else "no hit")
        row_id, row, secret = hits[0]
        stdin = "\n".join([secret] + csv_lines)
        cet = example("early_cet", "generic", *vaults[0], row_id,
                      FEE, stdin=stdin)
        check("whole 513-row three-checkpoint plan pre-signed and "
              "gated; adaptor point is Python's digit sum",
              int(cet["outcomes"]) == 513
              and cet["adaptor_point"] == row["adaptor_point"]
              and int(cet["locktime"]) == checkpoints[1])
        verdict = node.accept(cet["tx_hex"])
        check("checkpoint CET is non-final before its checkpoint",
              not verdict["allowed"], verdict.get("reject-reason", ""))

        node.cli("setmocktime", checkpoints[1] + 600)
        node.rpc("generatetoaddress", 11, miner)
        neighbour = next(
            100_000 + i for i, r in enumerate(plans[1])
            if r["kind"] == "bucket"
            and r["bucket_lo"] == bucket + 1)
        bad = example("early_cet", "generic", *vaults[0], neighbour,
                      FEE, "raw-adapt", stdin=stdin)
        verdict = node.accept(bad["tx_hex"])
        check("consensus refuses this bucket's digit secret on the "
              "neighbouring bucket",
              not verdict["allowed"], verdict.get("reject-reason", ""))
        verdict = node.accept(cet["tx_hex"])
        check("attested checkpoint CET accepted days before maturity",
              verdict["allowed"], verdict.get("reject-reason", ""))
        cet_txid = node.cli("sendrawtransaction", cet["tx_hex"])
        node.rpc("generatetoaddress", 1, miner)
        raw = node.rpc("getrawtransaction", cet_txid, "true")
        outs = [round(o["value"] * 1e8) for o in raw["vout"]]
        check("confirmed at the bucket representative's split, fee "
              "from the HP share, funding UTXO gone",
              outs == [row["user_sats"], row["hp_sats"] - FEE]
              and sum(outs) + FEE == TOTAL
              and raw.get("confirmations", 0) >= 1
              and node.cli("gettxout", *vaults[0]) in ("", "null"),
              f"{outs} price {row['price_cents']}")

        # Checkpoint 3: below the floor, spent as a tail prefix
        # on the second vault.
        deep = cohort.bucket_for_price(2_700_000)   # -70%
        reveal3 = events[2].attest_bucket(deep, SIGNERS)
        hits = completing(plans, 2, reveal3)
        check("below-floor reveal completes exactly one prefix row",
              es.verify_checkpoint_reveal(
                  events[2].announcement, reveal3) == []
              and len(hits) == 1
              and hits[0][1]["kind"] == "below_floor"
              and len(hits[0][1]["digits"]) < 7
              and hits[0][1]["bucket_lo"] <= deep
              <= hits[0][1]["bucket_hi"],
              f"bucket {deep} digits "
              f"{len(hits[0][1]['digits']) if hits else '-'}")
        tail_id, tail, tail_secret = hits[0]
        tail_cet = example(
            "early_cet", "generic", *vaults[1], tail_id, FEE,
            stdin="\n".join([tail_secret] + csv_lines))
        node.cli("setmocktime", checkpoints[2] + 600)
        node.rpc("generatetoaddress", 11, miner)
        tail_txid = node.cli("sendrawtransaction", tail_cet["tx_hex"])
        node.rpc("generatetoaddress", 1, miner)
        raw = node.rpc("getrawtransaction", tail_txid, "true")
        outs = [round(o["value"] * 1e8) for o in raw["vout"]]
        check("tail prefix confirmed as the single-output clamp "
              "(whole vault minus fee, no HP output)",
              outs == [TOTAL - FEE]
              and raw.get("confirmations", 0) >= 1, str(outs))

        refund = example("regtest_cet", "refund", "usd", *vaults[0],
                         MATURITY + 86_400, 100)
        node.cli("setmocktime", MATURITY + 90_000)
        node.rpc("generatetoaddress", 11, miner)
        verdict = node.accept(refund["tx_hex"])
        check("refund after its locktime is refused: the checkpoint "
              "CET already spent the only output",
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
