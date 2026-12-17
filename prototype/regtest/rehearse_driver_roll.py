#!/usr/bin/env python3
"""V1_RULER slice A8: the WP6 roll end to end, driven by the
driver itself, on a local regtest node.

A3 proved the roll transaction shapes through a Rust example
with test keys, and A13 proved the keeper's due decision on a
chain. Neither ran the operator driver (`prototype/wp5.py`):
its state machine, its bound chain reads, its exact top-up PSBT
and its roll recording had only met fake UTXOs and stand-in
chain views in unit tests, while the live Signet rolls wait for
the 2026-12-22 maturity (DECISIONS.md section 4 -- a dated
observation, not a gate). This rehearsal closes that gap with
the driver's own functions, in the runbook's order, against a
throwaway regtest bitcoind:

    setup -> (both wallets sign the funding PSBT) ->
    record-funding -> broadcast funding -> confirm-funding ->
    complete -> broadcast CET -> confirm-cet -> roll-plan ->
    [topup-setup -> (HP wallet signs) -> record-topup ->
     broadcast top-up -> confirm-topup] ->
    roll-setup -> broadcast roll -> confirm-roll

Wallet signing stays the operator step the runbook says it is
(`walletprocesspsbt` in two real Core wallets, combine,
finalize); everything else is the driver. Its two injected
seams are bound to the node, unweakened: the chain read is
`regtest_chain.RegtestTxStatus` (chainview's readiness rules --
complete input/output sets, bound prevouts, header, sequences,
unspent -- over one local consensus node, corroborated=False by
name), and the broadcast POST is `sendrawtransaction`. A
``{"ready": True}`` stub appears nowhere.

Synthetic prices on exact grid steps, the pinned SATUSD
prototype vault ($100 at $90,000, 111,111 sats per side, each
wallet UTXO 300,000 sats). Hand literals, every amount read
back from the confirmed chain transaction:

1. Top-up roll at -30% (step 40). Funding 222,222 to the vault
   plus 188,689 change to each side, fee 400 (200 per side).
   CET user 158,730 / HP 63,292 (the 200-sat CET fee out of the
   HP share). The driver's roll-plan derives the exact HP
   top-up 95,738 = gross 95,238 + 200 CET fee + 300 roll fee;
   its top-up PSBT spends the HP funding change (188,689) into
   95,738 + 92,751 change back + 200 fee. The roll spends both
   CET payouts plus that UTXO into the reopened 317,460-sat
   vault, fee 300, all of it the HP's. Then the reopened
   vault's pre-signed grid is exercised against the roll
   output: a fresh attestation at par completes its step-100
   CET (158,730 / 158,530) and consensus confirms it -- the
   successor is a live vault, not a recording.
2. Withdrawal roll at +30% (step 160). CET user 85,470 / HP
   136,552 net; topup-setup refuses by name (there is no
   top-up to fund); the two payouts alone fund the reopened
   170,940-sat vault and 50,782 sats return to the HP payout
   script, the 300-sat roll fee out of the HP excess. The
   reopened pre-signed refund is non-final before its locktime
   and, after the chain clock passes it, confirms returning
   85,370 sats to each side.

Negative controls run against the real chain, not a mock: a
setup whose UTXO value is 100 sats richer than the chain (the
2026-12-15 operator error) refuses before any file exists;
confirm-funding before broadcast and confirm-roll before
mining refuse and leave state unchanged; a second roll-setup
refuses.

Honest limits: one local node is consensus, never the
corroborated public quorum Signet acceptance uses; the test
oracle attests synthetic exact-step prices, not a threshold
set or a feed; both party keys and both wallets live in this
one rehearsal, so co-signing is not an interactive MuSig2
session between strangers; the driver's fixed 200/300-sat fees
confirm in an empty regtest mempool, which proves nothing
about a fee market (A12 is that slice); the driver has no
second-cycle command, so the reopened CET and refund above are
consensus checks through the Rust binary and the recorded hex,
labelled as such, not driver commands; mocktime, regtest coins.
The Signet roll on 2026-12-22 stays a dated observation: if it
fails, A8 reopens. No mainnet, no real funds, no token.

Usage: python3 prototype/regtest/rehearse_driver_roll.py
       [--keep-datadir]
Needs the Rust driver binary: (cd prototype && cargo build
--offline --bin wp5_setup). Exit code 0 only if every check
passes.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
PROTOTYPE = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, PROTOTYPE)
sys.path.insert(0, os.path.join(PROTOTYPE, "oracle"))

import dlc  # noqa: E402
import lifecycle  # noqa: E402
import regtest_chain  # noqa: E402
import wp5  # noqa: E402

CHECKS = []
CREATED = 1_700_000_000
REOPENED_CREATED = CREATED + 3_600
P0 = 9_000_000
WALLET_UTXO_SATS = 300_000
# Rehearsal-only oracle key, as in the unit tests: it attests
# synthetic prices on a throwaway chain and holds nothing.
TEST_ORACLE_KEY = bytes([7]) * 32


def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}"
          + (f"  ({detail})" if detail else ""), flush=True)
    if not ok:
        raise SystemExit(f"rehearsal failed: {name} {detail}")


def refuses(name, fn, needle=""):
    try:
        fn()
    except wp5.Wp5Error as exc:
        check(name, needle in str(exc), str(exc)[:160])
        return
    check(name, False, "the driver did not refuse")


def find_tool(name, extra_dirs):
    path = shutil.which(name)
    if path:
        return path
    for d in extra_dirs:
        candidate = os.path.join(os.path.expanduser(d), name)
        if os.path.exists(candidate):
            return candidate
    raise SystemExit(f"error: {name} not found")


BITCOIND = find_tool("bitcoind", ["~/.local/bin",
                                  "~/workspace/.toolchain/bin"])
BITCOIN_CLI = find_tool("bitcoin-cli", ["~/.local/bin",
                                        "~/workspace/.toolchain/bin"])


class Node:
    def __init__(self, datadir, rpcport):
        self.datadir = datadir
        self.rpcport = rpcport

    def cli(self, *args, wallet=None):
        cmd = [BITCOIN_CLI, f"-datadir={self.datadir}", "-regtest",
               f"-rpcport={self.rpcport}"]
        if wallet:
            cmd.append(f"-rpcwallet={wallet}")
        cmd += [json.dumps(a) if isinstance(a, (bool, list, dict))
                else str(a) for a in args]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(
                f"{args[0]} failed: {proc.stderr.strip()[:300]}")
        return proc.stdout.strip()

    def rpc(self, *args, wallet=None):
        out = self.cli(*args, wallet=wallet)
        return json.loads(out) if out else None

    def mine(self, n, address):
        self.rpc("generatetoaddress", n, address)


def main():
    if not wp5.RUST_BIN.exists():
        raise SystemExit(
            f"error: {wp5.RUST_BIN} missing; build it with "
            "(cd prototype && cargo build --offline "
            "--bin wp5_setup)")
    keep = "--keep-datadir" in sys.argv
    root = tempfile.mkdtemp(prefix="sfd-a8-regtest-")
    datadir = os.path.join(root, "node")
    os.makedirs(datadir)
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
            except RuntimeError:
                time.sleep(0.5)
        else:
            raise SystemExit("regtest bitcoind did not come up")
        print(f"node: {node.rpc('getnetworkinfo')['subversion']} "
              "(regtest, mocktime, synthetic prices)")
        node.cli("setmocktime", CREATED)
        for wallet in ("miner", "user", "hp"):
            node.cli("createwallet", wallet)
        miner_addr = node.cli("getnewaddress", wallet="miner")
        node.mine(101, miner_addr)
        read = regtest_chain.RegtestTxStatus(node.rpc)

        def post(_url, tx_hex):
            """The driver's broadcast seam, bound to the node:
            consensus and mempool policy judge the hex, the
            driver records only what the node accepted."""
            return 200, node.cli("sendrawtransaction", tx_hex)

        def wallet_utxo(wallet):
            """A fresh 300,000-sat UTXO in one party wallet, as
            the txid:vout:value:script spec the driver verifies
            on chain before believing."""
            address = node.cli("getnewaddress", "", "bech32",
                               wallet=wallet)
            script = node.rpc("getaddressinfo", address,
                              wallet=wallet)["scriptPubKey"]
            txid = node.cli("sendtoaddress", address,
                            f"{WALLET_UTXO_SATS / 1e8:.8f}",
                            wallet="miner")
            node.mine(1, miner_addr)
            view = read(txid)
            vout = next(o["vout"] for o in view["outputs"]
                        if o["scriptpubkey"] == script)
            assert view["outputs"][vout]["value_sats"] \
                == WALLET_UTXO_SATS
            return f"{txid}:{vout}:{WALLET_UTXO_SATS}:{script}", script

        def sign_psbt(psbt, wallets):
            """The runbook's operator step, in real Core wallets."""
            signed = [node.rpc("walletprocesspsbt", psbt,
                               wallet=w)["psbt"] for w in wallets]
            combined = signed[0] if len(signed) == 1 \
                else node.cli("combinepsbt", signed)
            final = node.rpc("finalizepsbt", combined)
            assert final["complete"], final
            return final["hex"]

        def open_vault(name):
            run_dir = Path(root) / name
            user_utxo, user_script = wallet_utxo("user")
            hp_utxo, hp_script = wallet_utxo("hp")
            record = wp5.setup_vault(
                run_dir, currency="USD", p0_cents=P0,
                user_utxo=user_utxo, hp_utxo=hp_utxo,
                user_change_script=user_script,
                hp_change_script=hp_script, created_at=CREATED,
                oracle_secret=TEST_ORACLE_KEY, tx_status_fn=read)
            check(f"{name}: driver setup at the pinned scale "
                  "(mint 10,000, collateral 111,111/side)",
                  record["mint_cents"] == 10_000
                  and record["collateral_sats_per_side"] == 111_111
                  and record["status"]
                  == "setup-built-not-broadcast")
            hex_funding = sign_psbt(record["funding_psbt"],
                                    ("user", "hp"))
            wp5.record_funding(run_dir, currency="USD",
                               tx_hex=hex_funding)
            refuses(f"{name}: confirm-funding before broadcast "
                    "refuses (the chain has never seen it)",
                    lambda: wp5.confirm_funding(
                        run_dir, currency="USD", tx_status_fn=read),
                    "not confirmed")
            wp5.broadcast(run_dir, currency="USD", what="funding",
                          post_fn=post)
            node.mine(1, miner_addr)
            record = wp5.confirm_funding(run_dir, currency="USD",
                                         tx_status_fn=read)
            view = read(record["funding_txid"])
            check(f"{name}: funding confirmed on chain "
                  "222,222 + 188,689 + 188,689, fee 400 "
                  "(200 per side)",
                  [o["value_sats"] for o in view["outputs"]]
                  == [222_222, 188_689, 188_689]
                  and view["fee_sats"] == 400
                  and record["status"] == "funding-confirmed"
                  and record["funding_sources"]
                  == {"regtest": view["confirmations"]},
                  f"txid={record['funding_txid']} "
                  f"vsize={view['vsize']}")
            return run_dir, record

        def settle(name, run_dir, p1, step, user_sats, hp_net):
            result = wp5.complete(
                run_dir, currency="USD", p1_cents=p1,
                oracle_secret=TEST_ORACLE_KEY)
            check(f"{name}: driver completes the step-{step} CET",
                  result["payout"]["step"] == step
                  and result["payout"]["user_sats"] == user_sats)
            wp5.broadcast(run_dir, currency="USD", what="cet",
                          post_fn=post)
            node.mine(1, miner_addr)
            record = wp5.confirm_cet(run_dir, currency="USD",
                                     tx_status_fn=read)
            view = read(record["cet"]["cet_txid"])
            check(f"{name}: CET confirmed {user_sats:,} / "
                  f"{hp_net:,}, fee 200 out of the HP share",
                  [o["value_sats"] for o in view["outputs"]]
                  == [user_sats, hp_net]
                  and view["fee_sats"] == 200
                  and record["status"] == "cet-confirmed",
                  f"txid={record['cet']['cet_txid']} "
                  f"vsize={view['vsize']}")
            return record

        def finish_roll(name, run_dir, outputs, inputs_count):
            roll = wp5.roll_setup(
                run_dir, currency="USD",
                reopened_created_at=REOPENED_CREATED,
                oracle_secret=TEST_ORACLE_KEY, tx_status_fn=read)
            wp5.broadcast(run_dir, currency="USD", what="roll",
                          post_fn=post)
            refuses(f"{name}: confirm-roll before mining refuses "
                    "(broadcast is not confirmation)",
                    lambda: wp5.confirm_roll(
                        run_dir, currency="USD", tx_status_fn=read),
                    "not confirmed")
            node.mine(1, miner_addr)
            roll = wp5.confirm_roll(run_dir, currency="USD",
                                    tx_status_fn=read)
            view = read(roll["roll_txid"])
            check(f"{name}: roll confirmed by the driver, outputs "
                  f"{outputs}, {inputs_count} inputs, fee 300, "
                  "conservation exact from bound prevouts",
                  [o["value_sats"] for o in view["outputs"]]
                  == outputs
                  and len(view["inputs"]) == inputs_count
                  and view["fee_sats"] == 300
                  and sum(i["value_sats"] for i in view["inputs"])
                  == sum(outputs) + 300
                  and roll["status"] == "roll-confirmed",
                  f"txid={roll['roll_txid']} vsize={view['vsize']}")
            check(f"{name}: roll spends both CET payouts",
                  [(i["txid"], i["vout"]) for i in view["inputs"][:2]]
                  == [(roll["cet_txid"], 0), (roll["cet_txid"], 1)])
            refuses(f"{name}: a second roll-setup refuses",
                    lambda: wp5.roll_setup(
                        run_dir, currency="USD",
                        reopened_created_at=REOPENED_CREATED,
                        oracle_secret=TEST_ORACLE_KEY,
                        tx_status_fn=read),
                    "already built")
            summary = wp5.status_summary(
                run_dir, currency="USD")["vaults"]["USD"]
            check(f"{name}: driver status says the reopened vault "
                  "is live",
                  "roll confirmed" in summary["next_step"]
                  and summary["roll_status"] == "roll-confirmed",
                  summary["next_step"])
            return roll, view

        # --- Negative control: the 2026-12-15 operator error ---
        bad_dir = Path(root) / "wrong-value"
        user_utxo, user_script = wallet_utxo("user")
        hp_utxo, hp_script = wallet_utxo("hp")
        txid, vout, value, script = user_utxo.split(":")
        wrong = f"{txid}:{vout}:{int(value) + 100}:{script}"
        refuses("setup with a UTXO asserted 100 sats richer than "
                "the chain refuses before any file exists",
                lambda: wp5.setup_vault(
                    bad_dir, currency="USD", p0_cents=P0,
                    user_utxo=wrong, hp_utxo=hp_utxo,
                    user_change_script=user_script,
                    hp_change_script=hp_script,
                    created_at=CREATED,
                    oracle_secret=TEST_ORACLE_KEY,
                    tx_status_fn=read),
                "is not a confirmed, unspent output")
        check("the refused setup left no nonce, announcement, "
              "setup file or state",
              not any((bad_dir / n).exists() for n in (
                  "oracle-nonce-usd.key", "announcement-usd.json",
                  "setup-usd.bin", "state.json")))

        # --- Leg 1: driver top-up roll at -30% ---
        run_dir, _ = open_vault("driver-topup")
        record = settle("top-up", run_dir, 6_300_000, 40,
                        158_730, 63_292)
        plan = wp5.roll_plan(run_dir, currency="USD",
                             now=REOPENED_CREATED)
        check("top-up: roll-plan derives the exact top-up 95,738 "
              "= gross 95,238 + 200 CET fee + 300 roll fee, due "
              "on the trigger step",
              plan["shape"] == "top-up" and plan["due"]
              and plan["hp_top_up_sats"] == 95_738
              and plan["reopened_total_sats"] == 317_460
              and plan["hp_top_up_sats"]
              == (158_730 - 63_492) + 200 + 300, str(plan))
        # The HP funding change, output 2 of the funding tx --
        # the runbook's change UTXO, read from the chain.
        funding = read(record["funding_txid"])
        change = funding["outputs"][2]
        change_spec = (f"{record['funding_txid']}:2:"
                       f"{change['value_sats']}:"
                       f"{change['scriptpubkey']}")
        topup = wp5.topup_setup(run_dir, currency="USD",
                                change_utxo=change_spec,
                                tx_status_fn=read)
        check("top-up: driver PSBT funds exactly 95,738, change "
              "back 92,751, fee 200 (188,689 conserved)",
              topup["amount_sats"] == 95_738
              and topup["change_sats"] == 92_751
              and topup["fee_sats"] == 200
              and 95_738 + 92_751 + 200 == 188_689)
        wp5.record_topup(
            run_dir, currency="USD",
            tx_hex=sign_psbt(topup["psbt_b64"], ("hp",)))
        wp5.broadcast(run_dir, currency="USD", what="topup",
                      post_fn=post)
        node.mine(1, miner_addr)
        topup = wp5.confirm_topup(run_dir, currency="USD",
                                  tx_status_fn=read)
        view = read(topup["txid"])
        check("top-up: exact UTXO confirmed on chain, spec "
              "recorded for roll-setup to consume by default",
              [o["value_sats"] for o in view["outputs"]]
              == [95_738, 92_751] and view["fee_sats"] == 200
              and topup["utxo_spec"].startswith(
                  f"{topup['txid']}:0:95738:"),
              f"txid={topup['txid']} vsize={view['vsize']}")
        roll, roll_view = finish_roll("top-up", run_dir,
                                      [317_460], 3)
        check("top-up: third input is the driver's top-up UTXO; "
              "who pays -- funding 200 each, CET 200 HP, top-up "
              "tx 200 HP, roll 300 HP, user payout intact",
              (roll_view["inputs"][2]["txid"],
               roll_view["inputs"][2]["vout"])
              == (topup["txid"], 0)
              and roll["user_payout_sats"] == 158_730
              and roll["hp_top_up_sats"] == 95_738)

        # The reopened grid against the roll output (consensus
        # check through the Rust binary, not a driver command:
        # the driver has no second-cycle command, a named limit).
        ann = json.loads(
            Path(roll["announcement_file"]).read_text())
        nonce = bytes.fromhex(
            (run_dir / "roll-oracle-nonce-usd.key")
            .read_text().strip())
        payout = lifecycle.cet_payout(6_300_000, 10_000, 317_460,
                                      100)
        attestation = dlc.attest(
            ann, TEST_ORACLE_KEY, nonce, step=100,
            price_bps=payout["price_bps"],
            user_sats=payout["user_sats"],
            hp_sats=payout["hp_sats"],
            registry_path=str(run_dir / "used-nonces.json"))
        proc_cet = subprocess.run(
            [str(wp5.RUST_BIN), "complete", "usd", "6300000",
             "10000", str(REOPENED_CREATED), record["user_pubkey"],
             record["hp_pubkey"], roll["setup_file"], "100"],
            input=attestation["secret"] + "\n",
            capture_output=True, text=True)
        assert proc_cet.returncode == 0, proc_cet.stderr
        cet = dict(line.split("=", 1)
                   for line in proc_cet.stdout.splitlines()
                   if "=" in line)
        verdict = node.rpc("testmempoolaccept",
                           [cet["cet_tx_hex"]])[0]
        check("top-up: reopened vault's pre-signed step-100 CET "
              "accepted by consensus against the roll output",
              verdict["allowed"], verdict.get("reject-reason", ""))
        node.cli("sendrawtransaction", cet["cet_tx_hex"])
        node.mine(1, miner_addr)
        view = read(cet["cet_txid"])
        check("top-up: successor settles at par 158,730 / "
              "158,530, fee 200 -- a live vault, not a recording",
              [o["value_sats"] for o in view["outputs"]]
              == [158_730, 158_530] and view["fee_sats"] == 200
              and (view["inputs"][0]["txid"],
                   view["inputs"][0]["vout"])
              == (roll["roll_txid"], 0),
              f"txid={cet['cet_txid']}")

        # --- Leg 2: driver withdrawal roll at +30% ---
        run_dir, _ = open_vault("driver-withdraw")
        record = settle("withdrawal", run_dir, 11_700_000, 160,
                        85_470, 136_552)
        plan = wp5.roll_plan(run_dir, currency="USD",
                             now=REOPENED_CREATED)
        check("withdrawal: roll-plan names the HP excess 50,782 "
              "after the 300-sat roll fee, no top-up",
              plan["shape"] == "withdrawal" and plan["due"]
              and plan["hp_excess_sats"] == 50_782
              and plan["hp_top_up_sats"] == 0
              and plan["reopened_total_sats"] == 170_940,
              str(plan))
        funding = read(record["funding_txid"])
        change = funding["outputs"][2]
        refuses("withdrawal: topup-setup refuses by name",
                lambda: wp5.topup_setup(
                    run_dir, currency="USD",
                    change_utxo=(f"{record['funding_txid']}:2:"
                                 f"{change['value_sats']}:"
                                 f"{change['scriptpubkey']}"),
                    tx_status_fn=read),
                "no top-up to fund")
        roll, roll_view = finish_roll("withdrawal", run_dir,
                                      [170_940, 50_782], 2)
        check("withdrawal: excess pays the HP payout script; "
              "who pays -- the 300 roll fee comes out of the HP "
              "excess, the user payout intact",
              roll_view["outputs"][1]["scriptpubkey"]
              == record["hp_payout_script_hex"]
              and roll["user_payout_sats"] == 85_470
              and 85_470 + 136_552 == 170_940 + 50_782 + 300)

        # The reopened refund against the roll output (recorded
        # hex, consensus check -- same named limit as leg 1).
        locktime = (REOPENED_CREATED + lifecycle.MATURITY_SECONDS
                    + wp5.REFUND_GRACE_SECONDS)
        verdict = node.rpc("testmempoolaccept",
                           [roll["refund_tx_hex"]])[0]
        check("withdrawal: reopened refund is non-final before "
              "its locktime",
              not verdict["allowed"],
              verdict.get("reject-reason", ""))
        node.cli("setmocktime", locktime + 3_600)
        node.mine(11, miner_addr)  # median time past the locktime
        node.cli("sendrawtransaction", roll["refund_tx_hex"])
        node.mine(1, miner_addr)
        view = read(roll["refund_txid"])
        check("withdrawal: reopened refund confirms 85,370 to "
              "each side (85,470 - 100 fee share), spending the "
              "roll output",
              [o["value_sats"] for o in view["outputs"]]
              == [85_370, 85_370] and view["fee_sats"] == 200
              and view["locktime"] == locktime
              and (view["inputs"][0]["txid"],
                   view["inputs"][0]["vout"])
              == (roll["roll_txid"], 0),
              f"txid={roll['refund_txid']}")

        print(f"\nAll {len(CHECKS)} checks passed. The driver "
              "itself rolled both shapes in regtest; one local "
              "node, test oracle, synthetic exact-step prices, "
              "fixed fees in an empty mempool -- no Signet "
              "quorum, threshold set, fee market or real peg is "
              "proved. The 2026-12-22 Signet roll stays a dated "
              "observation.")
    finally:
        try:
            node.cli("stop")
            proc.wait(timeout=30)
        except Exception:
            proc.kill()
        if keep:
            print(f"datadir kept at {root}")
        else:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
