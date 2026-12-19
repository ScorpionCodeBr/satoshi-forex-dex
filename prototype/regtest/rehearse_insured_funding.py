#!/usr/bin/env python3
"""Insured terms v2 spent on chain, through the Rust builder
(DECISIONS.md section 43 remainder).

rehearse_fund_l1.py proved the epoch fund with placeholder
collateral, because the Rust vault builder did not emit the v2
fee output. It does now (sfd-vault/src/fund_fee.rs), and this
short rehearsal removes the placeholder:

1. Two heterogeneous members (2x US$ 10,000 at 90,000, premium
   8,500 sats; 2x US$ 5,000 at 72,000, premium 5,313). Each
   vault's funding PSBT comes from the Rust binary's secret-free
   `insured-funding-psbt` mode -- output 0 the real MuSig2 vault
   total, output 1 the exact ledger premium to the epoch's n-of-n
   script, the user side carrying it -- the wallet signs it, and
   the Rust `verify-funding` gate re-derives the v2 transaction
   and accepts the finalized hex, while the same gate without
   the insured block refuses it: v1 and v2 fundings are never
   each other's transaction.
2. Before any broadcast the consolidation (both fee outpoints
   plus a carryover) and one NORMAL-tier draw are fixed and
   pre-signed: locktime maturity + 3,600, adaptor-locked to the
   cohort bucket. The draw table is enumerated whole (3,071
   buckets) and the spent bucket is in it; the whole normal
   table is deliberately NOT re-signed here -- measured at about
   0.13 s a bucket in pure Python, some six minutes of signing
   plus as much verifying, for a table whose stress twin was
   already signed and verified whole in rehearse_fund_l1.py and
   which differs only in announcement and locktime. Only the
   spent bucket is chain evidence either way, and this script
   says so instead of implying the rest.
3. The chain: both fundings confirm with the fee output exact,
   anyone broadcasts the consolidation, the normal draw is
   non-final at maturity itself (where a stress draw would
   already be final -- the tier delay, proved by consensus, not
   asserted), the neighbouring bucket's genuine secret is
   refused, and after maturity + 3,600 the attested crash draw
   confirms paying both holders the pro-rata haircut exact.

Honest limits: one process holds the members, the HP keys and
the single test oracle; the funding inputs sit in one rehearsal
wallet (two wallets signing their own inputs is the operator
flow, the PSBT and the gate are the same bytes); the carryover
is minted by the miner, not accumulated; the vault collateral
is never settled here -- the cohort grids against these funding
txids are the driver tests' evidence, not this script's;
mocktime, regtest coins, chosen prices, a fixed miner fee no
fee market contested, no transport. One epoch of premiums is
0.078% of a -55% shortfall. No mainnet, no real funds, no token.

Usage: python3 prototype/regtest/rehearse_insured_funding.py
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

HERE = os.path.dirname(os.path.abspath(__file__))
PROTOTYPE = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, PROTOTYPE)
sys.path.insert(0, os.path.join(PROTOTYPE, "oracle"))

import bip340  # noqa: E402
import cohort_attestation as cohort  # noqa: E402
import fund_l1 as f  # noqa: E402
from rehearse_fund_l1 import (  # noqa: E402
    BITCOIND, CHECKS, Node, check, genuine_secret)

MATURITY = 1_800_000_000
CREATED = MATURITY - 604_800
REFUND = MATURITY + 30 * 86_400
FUND_SATS = 200_000
CONSOLIDATION_FEE = 1_000
SECRETS = [i.to_bytes(32, "big") for i in (3, 5)]
HP_SECRETS = [i.to_bytes(32, "big") for i in (21, 23)]
KEYS = [bip340.pubkey_from_secret(s) for s in SECRETS]
ORACLE_SECRET = (11).to_bytes(32, "big")
NONCE = (13).to_bytes(32, "big")
RUST_BIN = os.path.join(PROTOTYPE, "target", "debug", "wp5_setup")
# (name, face cents, p0 cents, each funding UTXO)
VAULTS = [("a", 1_000_000, 9_000_000, 11_200_000),
          ("b", 500_000, 7_200_000, 7_000_000)]


def rust(args, ok=True):
    proc = subprocess.run([RUST_BIN, *args],
                          capture_output=True, text=True)
    if ok and proc.returncode != 0:
        raise SystemExit(f"wp5_setup {args[0]} failed: {proc.stderr}")
    return proc, dict(line.split("=", 1)
                      for line in proc.stdout.splitlines()
                      if "=" in line)


def main():
    keep = "--keep-datadir" in sys.argv
    if not os.path.exists(RUST_BIN):
        raise SystemExit("wp5_setup binary not built; (cd prototype "
                         "&& cargo build --offline --bin wp5_setup)")
    datadir = tempfile.mkdtemp(prefix="sfd-insured-funding-")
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
        print(f"node: {node.rpc('getnetworkinfo')['subversion']} "
              "(regtest, mocktime)", flush=True)
        node.cli("setmocktime", CREATED)
        node.cli("createwallet", "miner")
        miner = node.cli("getnewaddress", wallet="miner")
        node.mine(130, miner)

        def script_of(address):
            return node.rpc("getaddressinfo", address,
                            wallet="miner")["scriptPubKey"]

        def wallet_utxo(sats):
            """One confirmed wallet UTXO of exactly `sats`, as the
            driver's txid:vout:value:script spec."""
            address = node.cli("getnewaddress", "x", "bech32",
                               wallet="miner")
            txid = node.cli("sendtoaddress", address,
                            f"{sats / 1e8:.8f}", wallet="miner")
            node.mine(1, miner)
            raw = node.rpc("getrawtransaction", txid, "true")
            script = script_of(address)
            vout = next(o["n"] for o in raw["vout"]
                        if o["scriptPubKey"]["hex"] == script
                        and round(o["value"] * 1e8) == sats)
            # Locked at once: an unbroadcast funding PSBT names
            # this coin, and the next wallet send must not spend
            # it out from under the pre-signed chain.
            node.cli("lockunspent", "false", json.dumps(
                [{"txid": txid, "vout": vout}]), wallet="miner")
            return f"{txid}:{vout}:{sats}:{script}"

        def outputs_of(raw):
            return [(round(o["value"] * 1e8),
                     o["scriptPubKey"]["hex"]) for o in raw["vout"]]

        def broadcast(name, tx_hex):
            verdict = node.rpc("testmempoolaccept",
                               json.dumps([tx_hex]))[0]
            check(f"{name}: accepted by mempool", verdict["allowed"],
                  verdict.get("reject-reason", ""))
            txid = node.cli("sendrawtransaction", tx_hex)
            node.mine(1, miner)
            return txid, node.rpc("getrawtransaction", txid, "true")

        def refused(name, tx_hex, what):
            verdict = node.rpc("testmempoolaccept",
                               json.dumps([tx_hex]))[0]
            check(f"{name}: {what} rejected by consensus",
                  not verdict["allowed"],
                  verdict.get("reject-reason", ""))

        members = []
        for i, (name, face, p0, _sats) in enumerate(VAULTS):
            premium = f.epoch_premium_sats(
                face, p0, "2x", epoch_seconds=604_800)["total_sats"]
            members.append(f.Member(
                name, KEYS[i], b"\x51\x20" + KEYS[i], face, p0, "2x",
                premium_sats=premium,
                cumulative_contribution_sats=100_000))
        epoch = f.EpochFund("USD", MATURITY, tuple(members),
                            FUND_SATS, draw_fee_sats=1_000,
                            refund_fee_sats=1_000,
                            refund_locktime=REFUND,
                            epoch_id=f"usd-{MATURITY}")
        ann = cohort.make_announcement(
            ORACLE_SECRET, NONCE, event_id=f"usd-{MATURITY}",
            currency="USD", maturity=MATURITY, now=CREATED)
        block = ["insured-v2", epoch.epoch_id,
                 epoch.script_pubkey.hex(), "604800", "300", "new",
                 "roll-charged"]

        # Both fundings from the Rust builder, signed by the
        # wallet, gated by Rust, none broadcast yet.
        pending, fee_outpoints = [], []
        for i, (name, face, p0, sats) in enumerate(VAULTS):
            user_pk = bip340.compressed_pubkey(SECRETS[i]).hex()
            hp_pk = bip340.compressed_pubkey(HP_SECRETS[i]).hex()
            user_utxo, hp_utxo = wallet_utxo(sats), wallet_utxo(sats)
            changes = [script_of(node.cli("getnewaddress", "x",
                                          "bech32", wallet="miner"))
                       for _ in range(2)]
            common = ["usd", str(p0), str(face), str(CREATED),
                      user_pk, hp_pk, "500", user_utxo, hp_utxo,
                      *changes]
            _p, out = rust(["insured-funding-psbt", *common, *block])
            member = members[i]
            check(f"{name}: Rust premium {out['premium_sats']} is "
                  "the ledger's, fee vout 1, insured id the "
                  "ledger's",
                  int(out["premium_sats"]) == member.premium_sats
                  and out["fund_fee_vout"] == "1"
                  and out["insured_id"] == f.insured_vault_id(
                      out["vault_id"], epoch.epoch_id,
                      epoch.script_pubkey, epoch_seconds=604_800,
                      stability_rate_bps=300, new_vault=True,
                      roll_charged=True,
                      premium_total_sats=member.premium_sats))
            processed = node.rpc("walletprocesspsbt",
                                 out["funding_psbt"], wallet="miner")
            final = node.rpc("finalizepsbt", processed["psbt"])
            assert final["complete"], final
            _p, verified = rust(["verify-funding", *common,
                                 final["hex"], *block])
            check(f"{name}: Rust v2 gate accepts the finalized "
                  "funding, same txid",
                  verified.get("verified") == "true"
                  and verified["funding_txid"]
                  == out["funding_txid"])
            proc_v1, _ = rust(["verify-funding", *common,
                               final["hex"]], ok=False)
            check(f"{name}: the v1 gate refuses the v2 transaction",
                  proc_v1.returncode != 0,
                  proc_v1.stderr.strip().splitlines()[-1][:90])
            pending.append((name, final["hex"], out,
                            member.premium_sats,
                            member.total_collateral_sats))
            fee_outpoints.append((out["funding_txid"], 1,
                                  member.premium_sats))

        # Carryover, signed not broadcast, its inputs locked.
        carryover = FUND_SATS + CONSOLIDATION_FEE \
            - sum(m.premium_sats for m in members)
        address = node.rpc("decodescript",
                           epoch.script_pubkey.hex())["address"]
        raw = node.cli("createrawtransaction", "[]", json.dumps(
            {address: f"{carryover / 1e8:.8f}"}))
        funded = node.rpc("fundrawtransaction", raw,
                          wallet="miner")["hex"]
        signed = node.rpc("signrawtransactionwithwallet", funded,
                          wallet="miner")
        assert signed["complete"]
        decoded = node.rpc("decoderawtransaction", signed["hex"])
        vout = next(o["n"] for o in decoded["vout"]
                    if o["scriptPubKey"]["hex"]
                    == epoch.script_pubkey.hex())
        fee_outpoints.append((decoded["txid"], vout, carryover))

        consolidation = epoch.consolidation_tx(fee_outpoints,
                                               CONSOLIDATION_FEE)
        fund_outpoint = (f.txid_of(consolidation), 0)
        buckets = epoch.draw_buckets()
        bucket = cohort.bucket_for_price(2_700_000)
        normal_locktime = MATURITY + 3_600
        draw, plan = epoch.draw_tx(fund_outpoint, bucket,
                                   normal_locktime)
        point = f.bucket_adaptor(ann, bucket)
        presigs = [epoch.sign_draw(s, fund_outpoint, bucket,
                                   normal_locktime, point)
                   for s in SECRETS]
        check(f"normal table enumerated whole ({len(buckets):,} "
              f"buckets), crash bucket {bucket} in it, its draw "
              "pre-signed before any broadcast (whole table not "
              "re-signed: declared in the header)",
              bucket in buckets
              and all(f.adaptor_verify(m.holder_xonly,
                                       f.tapscript_sighash(
                                           draw, 0,
                                           epoch.leaf_script),
                                       point, p)
                      for m, p in zip(members, presigs, strict=True))
              and plan["uncovered_sats"] > 0)

        def adapted(secret):
            return f.serialize_signed(draw, [f.witness_stack(
                [f.adaptor_adapt(p, secret) for p in presigs],
                epoch.leaf_script, epoch.control_block)])

        # The chain.
        for name, tx_hex, out, premium, total in pending:
            txid, raw_tx = broadcast(f"{name} insured funding",
                                     tx_hex)
            outputs = outputs_of(raw_tx)
            check(f"{name}: funding confirmed -- vault {total:,} "
                  f"sats at 0, premium {premium:,} to the n-of-n "
                  "fund at 1",
                  txid == out["funding_txid"]
                  and outputs[0] == (total, out["vault_script_hex"])
                  and outputs[1] == (premium,
                                     epoch.script_pubkey.hex()))
        node.cli("sendrawtransaction", signed["hex"])
        node.mine(1, miner)
        witnesses = [f.witness_stack(
            [epoch.sign_plain(s, consolidation, i) for s in SECRETS],
            epoch.leaf_script, epoch.control_block)
            for i in range(len(consolidation["inputs"]))]
        txid, raw_tx = broadcast(
            "consolidation",
            f.serialize_signed(consolidation, witnesses))
        check(f"fund UTXO confirmed as pre-signed ({FUND_SATS:,} "
              "sats from both Rust fee outputs plus carryover)",
              txid == fund_outpoint[0]
              and outputs_of(raw_tx) == [(FUND_SATS,
                                          epoch.script_pubkey.hex())]
              and len(raw_tx["vin"]) == 3)

        genuine = genuine_secret(ann, NONCE, bucket)
        node.cli("setmocktime", MATURITY + 1_800)
        node.mine(11, miner)
        refused("normal draw at maturity + 1,800",
                adapted(genuine),
                "non-final normal-tier draw (the 3,600 s delay)")
        node.cli("setmocktime", MATURITY + 3_600 + 1_800)
        node.mine(11, miner)
        att = cohort.attest(
            ann, ORACLE_SECRET, NONCE, price_cents=2_700_000,
            registry_path=os.path.join(datadir, "used.json"))
        check("cohort attestation names the crash bucket",
              att["bucket"] == bucket)
        refused("neighbouring bucket secret",
                adapted(genuine_secret(ann, NONCE, bucket + 1)),
                "genuine secret for the wrong bucket")
        _txid, raw_tx = broadcast("normal draw",
                                  adapted(int(att["secret"], 16)))
        expected = [(amount, m.payout_script.hex())
                    for m, amount in zip(members,
                                         plan["payouts_sats"], strict=True)
                    if amount]
        check(f"normal draw confirmed after maturity + 3,600, "
              f"haircut {plan['payouts_sats']} exact, fund gone",
              outputs_of(raw_tx) == expected
              and sum(plan["payouts_sats"]) + 1_000 == FUND_SATS
              and node.cli("gettxout", fund_outpoint[0], 0)
              in ("", "null"))

        print(f"\n{sum(ok for _n, ok in CHECKS)}/{len(CHECKS)} "
              "checks passed")
        return 0
    finally:
        try:
            node.cli("stop")
        except SystemExit:
            proc.terminate()
        proc.wait(timeout=30)
        if not keep:
            shutil.rmtree(datadir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
