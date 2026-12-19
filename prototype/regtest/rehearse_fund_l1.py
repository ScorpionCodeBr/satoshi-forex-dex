#!/usr/bin/env python3
"""The cohort epoch fund spent on chain in regtest (C8 remainder 3).

fund_l1.py built the L1 carrier the ledger never had: a closed
insured cohort, n-of-n Taproot custody with a dead key path,
protocol fees collected upfront as a versioned fee output of the
vault funding transaction, one pre-signed draw per cohort bucket
that leaves anybody short -- adaptor-locked to the same bucket
attestation that settles the vaults, the pro-rata haircut in the
signed outputs -- the cap at enrollment, and a timelocked
dissolution. This rehearsal spends it under real consensus.

Two cohorts of the same three heterogeneous holders (2x US$ 10,000
at US$ 90,000; 2x US$ 5,000 at US$ 72,000; 1.5x US$ 10,000 at
US$ 90,000), one throwaway regtest bitcoind, mocktime:

1. Setup before broadcast, in the order the design promises. The
   vault funding transactions (collateral output plus the v2 fee
   output, the ledger's exact premium) and a carryover UTXO are
   created and signed but NOT broadcast; every txid is therefore
   known, the consolidation into the single 400,000-sat fund UTXO
   is fixed, and cohort 1 pre-signs its WHOLE draw table (every
   bucket from the deepest to the last below the highest floor,
   thousands of draws, three adaptor pre-signatures each) plus
   the dissolution, and the secret-free package verifier
   recomputes all of it. Only then does anything reach the chain.
   Cohort 2 signs its spent bucket and that draw's remainder
   dissolution; only spent buckets are chain evidence either way.
2. Controls before maturity: the deep draw is non-final, the
   dissolution is non-final, a 2-of-3 theft and a theft with a
   reused signature are refused by consensus.
3. The crash. The cohort oracle attests US$ 27,000 -- every
   member short, the fund insufficient. The neighbouring
   bucket's genuine secret (computed from the test keys, our
   registry guard bypassed, as in the tail rehearsals) does not
   open the draw; the attested secret does, and the draw confirms
   paying all three holders the pro-rata haircut exactly, fund
   exhausted, no claim, no queue. A second bucket's draw, adapted
   with its own genuine secret, is refused: the UTXO is gone.
4. The shallow crash and the exit. Cohort 2 attests US$ 44,100,
   where only the highest floor is short: the draw pays that
   member whole and returns the remainder to the same n-of-n
   script. The remainder's pre-signed dissolution is non-final
   until its locktime, then confirms pro-rata by cumulative
   contributions. Refusal to roll over strands nothing.

Honest limits, stated not hidden: one process holds the members
and the single test oracle (the threshold tiers aggregate to the
same scalar form and the same bucket message, proved where they
live; no DKG is re-run here); the vault collateral outputs are
placeholder Taproot outputs, because the Rust vault builder does
not yet emit the v2 fee output -- what is proved is the fee
output's shape, amount and destination on chain, not tx.rs
wiring; the carryover UTXO is minted by the rehearsal miner
instead of accumulated over years, which is exactly the
accumulation problem the council document prices; mocktime,
regtest coins, chosen prices, a fixed pre-signed miner fee no fee
market contested, and no transport for the setup session.
Nothing here proves demand, that members will assemble, or that
uninsured strangers can be capped or charged -- the council
document proves they cannot. No mainnet, no real funds, no token.

Usage: python3 prototype/regtest/rehearse_fund_l1.py [--keep-datadir]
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
sys.path.insert(0, PROTOTYPE)
sys.path.insert(0, os.path.join(PROTOTYPE, "oracle"))

import bip340  # noqa: E402
import cap_ladder  # noqa: E402
import cohort_attestation as cohort  # noqa: E402
import dlc  # noqa: E402
import fund_l1 as f  # noqa: E402

CHECKS = []
MATURITY = 1_800_000_000
CREATED = MATURITY - 7 * 86_400
REFUND = MATURITY + 30 * 86_400
FUND_SATS = 400_000
CONSOLIDATION_FEE = 2_000
SECRETS = [(i).to_bytes(32, "big") for i in (3, 5, 7)]
KEYS = [bip340.pubkey_from_secret(s) for s in SECRETS]
ORACLE_SECRET = (11).to_bytes(32, "big")


def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}"
          + (f"  ({detail})" if detail else ""), flush=True)
    if not ok:
        raise SystemExit(f"rehearsal failed: {name} {detail}")


def find_tool(name):
    path = shutil.which(name)
    if path:
        return path
    for d in ("~/.local/bin", "~/workspace/.toolchain/bin"):
        candidate = os.path.join(os.path.expanduser(d), name)
        if os.path.exists(candidate):
            return candidate
    raise SystemExit(f"error: {name} not found")


BITCOIND = find_tool("bitcoind")
BITCOIN_CLI = find_tool("bitcoin-cli")


def run(cmd, **kw):
    proc = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if proc.returncode != 0:
        raise SystemExit(f"error: {' '.join(cmd)} failed "
                         f"({proc.returncode})\n{proc.stdout}\n"
                         f"{proc.stderr}")
    return proc.stdout.strip()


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

    def mine(self, n, address):
        self.rpc("generatetoaddress", n, address)


def members():
    terms = [("a", 1_000_000, 9_000_000, "2x", 200_000),
             ("b", 500_000, 7_200_000, "2x", 100_000),
             ("c", 1_000_000, 9_000_000, "1.5x", 100_000)]
    out = []
    for i, (name, face, p0, cls, cumulative) in enumerate(terms):
        premium = f.member_contribution_sats(
            face, p0, cls, epoch_seconds=7 * 86_400,
            reference_price_cents=9_000_000)["total_sats"]
        out.append(f.Member(name, KEYS[i], b"\x51\x20" + KEYS[i],
                            face, p0, cls, premium_sats=premium,
                            cumulative_contribution_sats=cumulative))
    return tuple(out)


def genuine_secret(ann, nonce_secret, bucket):
    """A bucket secret computed straight from the test keys: the
    adversary control that bypasses our own one-reveal registry,
    so consensus -- not our guard -- is what refuses it."""
    x, _ = dlc._even_secret(ORACLE_SECRET)
    k, _ = dlc._even_secret(nonce_secret)
    message = cohort.bucket_message(ann["event_id"], ann["currency"],
                                    ann["maturity"], bucket)
    return (k + dlc.outcome_challenge(ann, message) * x) % bip340._N


def main():
    keep = "--keep-datadir" in sys.argv
    datadir = tempfile.mkdtemp(prefix="sfd-fund-l1-regtest-")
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
        node.mine(130, miner)  # many mature coins: pending txs lock theirs

        def address_of(script):
            return node.rpc("decodescript", script.hex())["address"]

        def wallet_tx(outputs):
            """Created, funded and signed, NOT broadcast: the txid
            the pre-signed chain needs, before the chain sees it.
            outputs is [(script, sats), ...]."""
            raw = node.cli("createrawtransaction", "[]", json.dumps(
                {address_of(s): f"{a / 1e8:.8f}" for s, a in outputs}))
            funded = node.rpc("fundrawtransaction", raw,
                              wallet="miner")["hex"]
            signed = node.rpc("signrawtransactionwithwallet", funded,
                              wallet="miner")
            assert signed["complete"]
            decoded = node.rpc("decoderawtransaction", signed["hex"])
            # Unbroadcast transactions must not share coins: lock
            # this one's inputs before funding the next.
            node.cli("lockunspent", "false", json.dumps(
                [{"txid": i["txid"], "vout": i["vout"]}
                 for i in decoded["vin"]]), wallet="miner")
            found = {}
            for script, amount in outputs:
                found[script] = next(
                    o["n"] for o in decoded["vout"]
                    if o["scriptPubKey"]["hex"] == script.hex()
                    and round(o["value"] * 1e8) == amount)
            return signed["hex"], decoded["txid"], found

        def verdict(tx_hex):
            return node.rpc("testmempoolaccept",
                            json.dumps([tx_hex]))[0]

        def broadcast(name, tx_hex):
            v = verdict(tx_hex)
            check(f"{name}: accepted by mempool", v["allowed"],
                  v.get("reject-reason", ""))
            txid = node.cli("sendrawtransaction", tx_hex)
            node.mine(1, miner)
            return txid, node.rpc("getrawtransaction", txid, "true")

        def refused(name, tx_hex, what):
            v = verdict(tx_hex)
            check(f"{name}: {what} rejected by consensus",
                  not v["allowed"], v.get("reject-reason", ""))

        def outputs_of(raw):
            return [(round(o["value"] * 1e8),
                     o["scriptPubKey"]["hex"]) for o in raw["vout"]]

        epochs = {}
        for label, nonce in (("deep", (13).to_bytes(32, "big")),
                             ("shallow", (17).to_bytes(32, "big"))):
            epoch = f.EpochFund("USD", MATURITY, members(), FUND_SATS,
                                draw_fee_sats=1_000,
                                refund_fee_sats=1_000,
                                refund_locktime=REFUND,
                                epoch_id=f"usd-{label}")
            ann = cohort.make_announcement(
                ORACLE_SECRET, nonce, event_id=f"usd-{label}",
                currency="USD", maturity=MATURITY, now=CREATED)
            # Vault funding: collateral placeholder + the v2 fee
            # output, exact premium, to the n-of-n script itself.
            pending, fee_outpoints = [], []
            for i, m in enumerate(epoch.members):
                collateral = b"\x51\x20" + bip340.pubkey_from_secret(
                    (50 + i).to_bytes(32, "big"))
                terms = f.insured_terms(
                    m.face_cents, m.p0_cents, m.leverage_class,
                    member_xonly_keys=[m.holder_xonly
                                       for m in epoch.members],
                    fund_script_pubkey=epoch.script_pubkey,
                    premium_sats=m.premium_sats,
                    epoch_id=epoch.epoch_id)
                hex_tx, txid, found = wallet_tx([
                    (collateral, terms["total_collateral_sats"]),
                    (epoch.script_pubkey, m.premium_sats)])
                pending.append(hex_tx)
                fee_outpoints.append(
                    (txid, found[epoch.script_pubkey], m.premium_sats))
            carryover = FUND_SATS + CONSOLIDATION_FEE \
                - sum(m.premium_sats for m in epoch.members)
            hex_tx, txid, found = wallet_tx(
                [(epoch.script_pubkey, carryover)])
            pending.append(hex_tx)
            fee_outpoints.append(
                (txid, found[epoch.script_pubkey], carryover))
            consolidation = epoch.consolidation_tx(
                fee_outpoints, CONSOLIDATION_FEE)
            fund_outpoint = (f.txid_of(consolidation), 0)
            epochs[label] = {"epoch": epoch, "ann": ann, "nonce": nonce,
                             "pending": pending,
                             "consolidation": consolidation,
                             "outpoint": fund_outpoint,
                             "carryover": carryover,
                             "fee_outpoints": fee_outpoints}
            check(f"{label}: premiums "
                  f"{[m.premium_sats for m in epoch.members]} plus "
                  f"carryover {carryover:,} fix the fund UTXO "
                  "before any broadcast",
                  carryover > 0 and len(fund_outpoint[0]) == 64)

        deep, shallow = epochs["deep"], epochs["shallow"]
        epoch = deep["epoch"]

        # The cap binds enrollment, with the fund figure from the
        # actual UTXO: this cohort fits tier 0, the same cohort on
        # top of a full cap does not form.
        ladder = cap_ladder.CapLadder(CREATED - 86_400)
        cap0 = cap_ladder.CAP_TIERS_USD_CENTS[0]
        fund_cents = FUND_SATS * 9_000_000 // 100_000_000
        check("cap: cohort forms under tier 0 and is refused on "
              "top of a full insured cap",
              epoch.check_cap(ladder, other_insured_supply_usd_cents=0,
                              cohort_supply_usd_cents=epoch.supply_cents,
                              fund_usd_cents=fund_cents)
              and not epoch.check_cap(
                  ladder, other_insured_supply_usd_cents=cap0,
                  cohort_supply_usd_cents=epoch.supply_cents,
                  fund_usd_cents=fund_cents))

        # Cohort 1 signs its whole table and the verifier
        # recomputes it, timed -- the setup cost, measured in
        # pure Python, not estimated.
        started = time.time()
        buckets = epoch.draw_buckets()
        package = {}
        for bucket in buckets:
            point = f.bucket_adaptor(deep["ann"], bucket)
            package[("stress", bucket)] = [
                epoch.sign_draw(s, deep["outpoint"], bucket, MATURITY,
                                point) for s in SECRETS]
        for bucket in buckets:      # H4: every remainder exits
            tx, plan = epoch.draw_tx(deep["outpoint"], bucket, MATURITY)
            if plan["remainder_sats"]:
                rem, _ = epoch.dissolution_tx(
                    (f.txid_of(tx), len(tx["outputs"]) - 1),
                    plan["remainder_sats"])
                package[("remainder", "stress", bucket)] = [
                    epoch.sign_plain(s, rem) for s in SECRETS]
        package["consolidation"] = [
            [epoch.sign_plain(s, deep["consolidation"], i)
             for s in SECRETS]
            for i in range(len(deep["consolidation"]["inputs"]))]
        epoch_terms = {
            "epoch_seconds": 7 * 86_400, "stability_rate_bps": 300,
            "reference_price_cents": 9_000_000, "early_cover": False,
            "members": {m.member_id: {
                "new_vault": True, "roll_charged": True,
                "contribution_outpoints": [deep["fee_outpoints"][i]]}
                for i, m in enumerate(epoch.members)},
            "carryover_outpoint": deep["fee_outpoints"][-1][:2],
            "carryover_sats": deep["carryover"],
            "consolidation_fee_sats": CONSOLIDATION_FEE,
            "cap": {"ladder": ladder,
                    "other_insured_supply_usd_cents": 0,
                    "cohort_supply_usd_cents": epoch.supply_cents,
                    "fund_usd_cents": fund_cents}}
        dissolution, _ = epoch.dissolution_tx(deep["outpoint"],
                                              FUND_SATS)
        package["dissolution"] = [epoch.sign_plain(s, dissolution)
                                  for s in SECRETS]
        sign_seconds = time.time() - started
        started = time.time()
        failures = f.verify_epoch_package(
            epoch, deep["outpoint"],
            [("stress", deep["ann"], MATURITY)], package,
            epoch_terms)
        verify_seconds = time.time() - started
        check(f"deep: whole draw table pre-signed and verified "
              f"secret-free ({len(buckets):,} buckets x 3 members, "
              f"buckets {buckets[0]}..{buckets[-1]})",
              failures == [],
              f"sign {sign_seconds:.1f}s verify {verify_seconds:.1f}s "
              f"pure Python; {failures[:2]}")

        # Cohort 2: its spent bucket and the remainder dissolution.
        s_epoch = shallow["epoch"]
        s_bucket = cohort.bucket_for_price(4_410_000)
        s_tx, s_plan = s_epoch.draw_tx(shallow["outpoint"], s_bucket,
                                       MATURITY)
        s_point = f.bucket_adaptor(shallow["ann"], s_bucket)
        s_presigs = [s_epoch.sign_draw(s, shallow["outpoint"],
                                       s_bucket, MATURITY, s_point)
                     for s in SECRETS]
        remainder_outpoint = (f.txid_of(s_tx),
                              len(s_tx["outputs"]) - 1)
        s_dissolution, s_payouts = s_epoch.dissolution_tx(
            remainder_outpoint, s_plan["remainder_sats"])
        s_dissolution_sigs = [s_epoch.sign_plain(s, s_dissolution)
                              for s in SECRETS]
        check(f"shallow: US$ 44,100 bucket {s_bucket} shorts only "
              f"the highest floor, remainder "
              f"{s_plan['remainder_sats']:,} sats pre-signed to "
              "its dissolution",
              s_plan["payouts_sats"][0] > 0
              and s_plan["payouts_sats"][1:] == [0, 0]
              and s_plan["uncovered_sats"] == 0)

        # Now the chain. Funding, then anyone broadcasts the
        # pre-signed consolidations.
        for label, item in epochs.items():
            for hex_tx in item["pending"]:
                node.cli("sendrawtransaction", hex_tx)
            node.mine(1, miner)
            ep, tx = item["epoch"], item["consolidation"]
            witnesses = [f.witness_stack(
                [ep.sign_plain(s, tx, i) for s in SECRETS],
                ep.leaf_script, ep.control_block)
                for i in range(len(tx["inputs"]))]
            txid, raw = broadcast(f"{label} consolidation",
                                  f.serialize_signed(tx, witnesses))
            check(f"{label}: fund UTXO confirmed exactly as "
                  f"pre-signed ({FUND_SATS:,} sats, n-of-n script, "
                  "txid known since setup)",
                  txid == item["outpoint"][0]
                  and outputs_of(raw) == [(FUND_SATS,
                                           ep.script_pubkey.hex())]
                  and len(raw["vin"]) == 4)

        deep_bucket = cohort.bucket_for_price(2_700_000)
        deep_tx, deep_plan = epoch.draw_tx(deep["outpoint"],
                                           deep_bucket, MATURITY)
        check(f"deep: US$ 27,000 bucket {deep_bucket} shorts all "
              f"three, shortfall "
              f"{deep_plan['total_shortfall_sats']:,} sats against "
              f"a {FUND_SATS:,}-sat fund, haircut pro-rata",
              all(deep_plan["shortfalls_sats"])
              and deep_plan["uncovered_sats"] > 0
              and sum(deep_plan["payouts_sats"]) == FUND_SATS - 1_000)

        def adapted_hex(ep, tx, presigs, secret):
            return f.serialize_signed(tx, [f.witness_stack(
                [f.adaptor_adapt(p, secret) for p in presigs],
                ep.leaf_script, ep.control_block)])

        # Before maturity: time itself refuses, and so does the
        # script against every theft a subset can write.
        genuine = genuine_secret(deep["ann"], deep["nonce"], deep_bucket)
        refused("deep draw before maturity",
                adapted_hex(epoch, deep_tx,
                            package[("stress", deep_bucket)], genuine),
                "non-final draw")
        refused("dissolution before its locktime",
                f.serialize_signed(dissolution, [f.witness_stack(
                    package["dissolution"], epoch.leaf_script,
                    epoch.control_block)]),
                "non-final dissolution")
        theft = {"version": 2, "locktime": 0,
                 "inputs": [dict(deep_tx["inputs"][0])],
                 "outputs": [{"amount": FUND_SATS - 1_000,
                              "script_pubkey": b"\x51\x20" + KEYS[0]}]}
        two = [epoch.sign_plain(s, theft) for s in SECRETS[:2]]
        refused("2-of-3 theft",
                f.serialize_signed(theft, [f.witness_stack(
                    two + [b""], epoch.leaf_script,
                    epoch.control_block)]),
                "subset spend")
        refused("theft with a reused signature",
                f.serialize_signed(theft, [f.witness_stack(
                    two + [two[0]], epoch.leaf_script,
                    epoch.control_block)]),
                "forged third signature")

        node.cli("setmocktime", MATURITY + 1_800)
        node.mine(11, miner)
        att = cohort.attest(
            deep["ann"], ORACLE_SECRET, deep["nonce"],
            price_cents=2_700_000,
            registry_path=os.path.join(datadir, "deep-used.json"))
        check("deep: cohort attestation names the crash bucket",
              att["bucket"] == deep_bucket)
        refused("neighbouring bucket secret",
                adapted_hex(epoch, deep_tx,
                            package[("stress", deep_bucket)],
                            genuine_secret(deep["ann"], deep["nonce"],
                                           deep_bucket + 1)),
                "genuine secret for the wrong bucket")
        _txid, raw = broadcast(
            "deep draw",
            adapted_hex(epoch, deep_tx,
                        package[("stress", deep_bucket)],
                        int(att["secret"], 16)))
        expected = [(amount, m.payout_script.hex())
                    for m, amount in zip(epoch.members,
                                         deep_plan["payouts_sats"], strict=True)
                    if amount]
        check(f"deep: draw confirmed, all three holders paid the "
              f"haircut {deep_plan['payouts_sats']} (+1,000 fee = "
              f"{FUND_SATS:,}), fund UTXO gone",
              outputs_of(raw) == expected
              and node.cli("gettxout", deep["outpoint"][0], 0)
              in ("", "null"),
              f"{outputs_of(raw)}")
        other_bucket = deep_bucket - 50
        other_tx, _ = epoch.draw_tx(deep["outpoint"], other_bucket,
                                    MATURITY)
        refused("double draw",
                adapted_hex(epoch, other_tx,
                            package[("stress", other_bucket)],
                            genuine_secret(deep["ann"], deep["nonce"],
                                           other_bucket)),
                "second spend of the same fund UTXO")

        # The shallow crash, the remainder, and the exit.
        s_att = cohort.attest(
            shallow["ann"], ORACLE_SECRET, shallow["nonce"],
            price_cents=4_410_000,
            registry_path=os.path.join(datadir, "shallow-used.json"))
        _txid, raw = broadcast(
            "shallow draw",
            adapted_hex(s_epoch, s_tx, s_presigs,
                        int(s_att["secret"], 16)))
        check(f"shallow: short member paid whole "
              f"({s_plan['payouts_sats'][0]:,} sats), remainder "
              f"{s_plan['remainder_sats']:,} back to the n-of-n",
              outputs_of(raw) == [
                  (s_plan["payouts_sats"][0],
                   s_epoch.members[0].payout_script.hex()),
                  (s_plan["remainder_sats"],
                   s_epoch.script_pubkey.hex())])
        refused("remainder dissolution before its locktime",
                f.serialize_signed(s_dissolution, [f.witness_stack(
                    s_dissolution_sigs, s_epoch.leaf_script,
                    s_epoch.control_block)]),
                "early dissolution")
        node.cli("setmocktime", REFUND + 3_600)
        node.mine(11, miner)
        _txid, raw = broadcast(
            "remainder dissolution",
            f.serialize_signed(s_dissolution, [f.witness_stack(
                s_dissolution_sigs, s_epoch.leaf_script,
                s_epoch.control_block)]))
        check(f"shallow: dissolution confirmed pro-rata by "
              f"contributions {s_payouts}, nothing stranded by a "
              "refused rollover",
              outputs_of(raw) == [(a, m.payout_script.hex())
                                  for m, a in zip(s_epoch.members,
                                                  s_payouts, strict=True) if a]
              and sum(s_payouts) + 1_000
              == s_plan["remainder_sats"])

        print(f"\n{sum(ok for _n, ok in CHECKS)}/{len(CHECKS)} checks "
              "passed")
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
