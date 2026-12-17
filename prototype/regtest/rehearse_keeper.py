#!/usr/bin/env python3
"""V1_RULER slice A13: the auto-roll keeper drives a real regtest
roll, and the co-sign fallback table runs under consensus.

The decision is the existing keeper's, not this script's: each
leg mints the pinned SATUSD prototype vault ($100 at $90,000,
111,111 sats per side) in the emulated engine, watches it with
autoroll.AutoRollKeeper, books a signed roll-check round that
flags it due, and hands a fresh signed settlement round to
keeper_chain.ChainKeeper, whose injected actions below are a
throwaway bitcoind plus the existing Rust builders
(sfd-vault/examples/regtest_cet.rs). Prices are SYNTHETIC and
land exactly on grid steps, as in A11, so no quantization hides
inside the numbers.

1. Co-signed top-up roll at -30% (step 40): CET confirms paying
   user 158,730 / HP 63,292 sats (200-sat CET fee out of the HP
   share), the keeper's plan prices the HP top-up outlay at
   exactly 95,638 = gross top-up 95,238 + 200 CET fee + 200 roll
   fee, and the roll spends both payouts plus that UTXO into the
   reopened 317,460-sat vault. The engine successor books at the
   same amounts; supply is unchanged.
2. Co-signed withdrawal roll at +30% (step 160): the two payouts
   alone fund the reopened 170,940-sat vault and 50,882 sats
   leave to the HP payout address.
3. Co-sign silence at -30%: before the deadline the keeper
   waits and broadcasts nothing; past it the attested CET
   settles alone and supply burns. No refund is sent -- and
   consensus then rejects the pre-signed refund, whose funding
   output the CET spent. The numbers are the reason: the CET
   pays the user 158,730 sats, the refund would have paid
   111,011, so answering silence with a refund would pay the
   silent party 47,719 sats for being silent (DECISIONS.md
   section 25; keeper_chain.py header).
4. Oracle silence: no attestation ever arrives, the keeper
   refuses to move before the refund locktime (maturity plus
   one day), and at it the pre-signed co-signed refund confirms
   returning 111,011 sats to each side.

Honest limits: the co-sign response is a caller-supplied status,
not an interactive MuSig2 session over a transport, and both
test keys sign inside the Rust example, as in A3/A11. The CET
attestation is the rehearsal test oracle, not a threshold set,
and the signed engine round and the DLC attestation are two
artefacts of the same synthetic price, not one wired to the
other. Exact grid steps only here; off-grid the chain successor
(step price) and the engine successor (exact price) diverge and
keeper_chain records that by name, unit-tested, not rehearsed.
One miner-paid funding output, mocktime, regtest coins, no
mempool watching or fee bumping. Nothing about Signet, live
feeds, liquidity or a real peg follows. No mainnet, no real
funds, no token.

Usage: python3 prototype/regtest/rehearse_keeper.py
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
sys.path.insert(0, os.path.join(PROTOTYPE, "oracle"))
sys.path.insert(0, PROTOTYPE)  # prototype/tests, not oracle/tests

import autoroll  # noqa: E402
import engine  # noqa: E402
import keeper_chain  # noqa: E402
# The unit-test fixture, loaded by path: prototype/tests and
# prototype/oracle/tests share a package name, and the modules
# above put oracle first on sys.path.
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "keeper_fixture",
    os.path.join(PROTOTYPE, "tests", "test_keeper_chain.py"))
_fixture = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_fixture)
HP_KEY, NOW = _fixture.HP_KEY, _fixture.NOW
ORACLE_SET_ID, REFUND_LOCKTIME = (_fixture.ORACLE_SET_ID,
                                  _fixture.REFUND_LOCKTIME)
TIER_PUBKEYS, USER_KEY = _fixture.TIER_PUBKEYS, _fixture.USER_KEY
signed = _fixture.signed

CHECKS = []
TOTAL = 222_222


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
    raise SystemExit(f"error: {name} not found")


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


class RegtestActions:
    """keeper_chain actions bound to the node and the Rust
    builders. Amounts returned are read back from the confirmed
    chain transaction, never copied from the plan."""

    def __init__(self, node, miner_addr):
        self.node = node
        self.miner_addr = miner_addr
        self.sent = []

    def _confirm(self, tx_hex, what):
        verdict = self.node.rpc("testmempoolaccept",
                                json.dumps([tx_hex]))[0]
        check(f"{what} accepted by mempool", verdict["allowed"],
              verdict.get("reject-reason", ""))
        txid = self.node.cli("sendrawtransaction", tx_hex)
        self.node.mine(1, self.miner_addr)
        raw = self.node.rpc("getrawtransaction", txid, "true")
        check(f"{what} confirmed", raw.get("confirmations", 0) >= 1,
              f"txid={txid} height={self.node.rpc('getblockcount')}")
        self.sent.append(what)
        return {"txid": txid,
                "outputs_sats": [round(o["value"] * 1e8)
                                 for o in raw["vout"]],
                "inputs": sorted(f"{i['txid']}:{i['vout']}"
                                 for i in raw["vin"])}

    def settle_cet(self, registration, plan):
        cet = cargo_example("cet", "usd", registration["funding_txid"],
                            registration["funding_vout"], plan["step"],
                            plan["cet_fee_sats"])
        check("Rust CET row matches the keeper plan",
              int(cet["user_sats"]) == plan["user_sats"]
              and int(cet["hp_sats"]) == plan["hp_output_sats"]
              and int(cet["price_cents"]) == plan["step_price_cents"],
              str({k: cet[k] for k in ("user_sats", "hp_sats",
                                       "price_cents")}))
        return self._confirm(cet["tx_hex"], "keeper CET")

    def roll(self, registration, plan, cet):
        if plan["shape"] == "top_up":
            hp_addr = cargo_example("payout-address", "hp")["address"]
            outlay = plan["top_up_outlay_sats"]
            txid = self.node.cli("sendtoaddress", hp_addr,
                                 f"{outlay / 1e8:.8f}", wallet="miner")
            self.node.mine(1, self.miner_addr)
            raw = self.node.rpc("getrawtransaction", txid, "true")
            vout = next(i for i, o in enumerate(raw["vout"])
                        if o["scriptPubKey"].get("address") == hp_addr)
            rolled = cargo_example("roll-at", "usd", plan["step"],
                                   cet["txid"], plan["cet_fee_sats"],
                                   txid, vout, outlay)
        else:
            rolled = cargo_example("roll-withdraw-at", "usd",
                                   plan["step"], cet["txid"],
                                   plan["cet_fee_sats"])
        check("Rust roll ledger matches the keeper plan "
              "(secret-free receiving gate inside the example)",
              int(rolled["new_total_sats"]) == plan["new_total_sats"]
              and int(rolled["fee_sats"]) == plan["roll_fee_sats"]
              and int(rolled.get("withdrawal_sats", 0))
              == plan["withdrawal_sats"], str(rolled))
        return self._confirm(rolled["tx_hex"],
                             f"keeper {plan['shape']} roll")

    def refund(self, registration):
        refund = cargo_example("refund", "usd",
                               registration["funding_txid"],
                               registration["funding_vout"],
                               registration["refund_locktime"],
                               registration["refund_fee_each_sats"])
        return self._confirm(refund["tx_hex"], "keeper refund")


def main():
    keep = "--keep-datadir" in sys.argv
    datadir = tempfile.mkdtemp(prefix="sfd-a13-regtest-")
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
              f"(regtest, mocktime, synthetic prices)")
        node.cli("setmocktime", NOW)
        node.cli("createwallet", "miner")
        miner_addr = node.cli("getnewaddress", wallet="miner")
        node.mine(101, miner_addr)
        info = cargo_example("address", "usd")
        check("SATUSD terms are the pinned prototype vault",
              int(info["total_sats"]) == TOTAL
              and int(info["collateral_sats"]) == 111_111, str(info))
        actions = RegtestActions(node, miner_addr)

        def new_vault(name):
            """One funded chain vault plus its own engine, keeper
            and registration -- the keeper decides, not the leg."""
            txid = node.cli("sendtoaddress", info["address"],
                            f"{TOTAL / 1e8:.8f}", wallet="miner")
            node.mine(1, miner_addr)
            raw = node.rpc("getrawtransaction", txid, "true")
            vout = next(i for i, o in enumerate(raw["vout"])
                        if o["scriptPubKey"].get("address")
                        == info["address"])
            eng = engine.Engine()
            eng.open_vault(name, currency="USD", mint_cents=10_000,
                           user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
                           oracle_set_id=ORACLE_SET_ID,
                           tier_pubkeys=TIER_PUBKEYS)
            minted = eng.mint(name, signed(twap_end=NOW - 300),
                              stress_fired=False, breaker_active=False,
                              now=NOW)
            assert minted.applied, minted.failures
            keeper = autoroll.AutoRollKeeper(eng)
            keeper.watch(name)
            chain = keeper_chain.ChainKeeper(keeper, actions)
            chain.register(name, funding_txid=txid, funding_vout=vout)
            return chain, txid, vout

        def due(chain, name, price):
            result = chain.check(name, signed(price),
                                 stress_fired=False,
                                 breaker_active=False, now=NOW)
            check(f"{name}: booked check round flags the vault due",
                  result.action == autoroll.ACTION_DUE_FLAGGED,
                  f"price={price}")
            pending = chain.begin(
                name, signed(price, twap_end=NOW + 60, now=NOW + 120),
                stress_fired=False, breaker_active=False, now=NOW + 120)
            check(f"{name}: co-sign requested, nothing broadcast",
                  pending["action"] == "cosign_requested")
            return pending

        # --- Leg 1: co-signed top-up roll at -30% ---
        chain, funding, vout = new_vault("keeper-topup")
        pending = due(chain, "keeper-topup", 6_300_000)
        check("plan: top-up outlay 95,638 = 95,238 + 200 + 200, "
              "deadline inside round freshness",
              pending["plan"]["top_up_outlay_sats"] == 95_638
              and pending["deadline"] == NOW + 360, str(pending["plan"]))
        result = chain.resolve("keeper-topup", "signed", now=NOW + 180)
        check("keeper rolled the vault on chain: CET 158,730/63,292, "
              "reopened 317,460, engine sync exact, supply unchanged",
              result["action"] == "rolled"
              and result["cet"]["outputs_sats"] == [158_730, 63_292]
              and result["roll"]["outputs_sats"] == [317_460]
              and result["ledger_sync"] == "exact"
              and chain.keeper.engine.supply_cents("USD") == 10_000
              and chain.registration(result["successor_vault_id"])
              ["funding_txid"] == result["roll"]["txid"],
              f"roll={result['roll']['txid']}")
        check("roll spends both CET payouts plus the top-up UTXO",
              f"{result['cet']['txid']}:0" in result["roll"]["inputs"]
              and f"{result['cet']['txid']}:1" in result["roll"]["inputs"]
              and len(result["roll"]["inputs"]) == 3)

        # --- Leg 2: co-signed withdrawal roll at +30% ---
        chain, funding, vout = new_vault("keeper-withdraw")
        due(chain, "keeper-withdraw", 11_700_000)
        result = chain.resolve("keeper-withdraw", "signed",
                               now=NOW + 180)
        hp_addr = cargo_example("payout-address", "hp")["address"]
        raw = node.rpc("getrawtransaction", result["roll"]["txid"],
                       "true")
        check("keeper withdrawal roll: reopened 170,940 plus 50,882 "
              "to the HP payout address, engine sync exact",
              result["roll"]["outputs_sats"] == [170_940, 50_882]
              and raw["vout"][1]["scriptPubKey"].get("address")
              == hp_addr and result["ledger_sync"] == "exact",
              f"roll={result['roll']['txid']}")

        # --- Leg 3: co-sign silence settles the CET, never refund ---
        chain, funding, vout = new_vault("keeper-timeout")
        pending = due(chain, "keeper-timeout", 6_300_000)
        before = list(actions.sent)
        waiting = chain.resolve("keeper-timeout", None,
                                now=pending["deadline"] - 1)
        check("silence before the deadline waits, broadcasts nothing",
              waiting["action"] == "waiting"
              and actions.sent == before)
        result = chain.resolve("keeper-timeout", None,
                               now=pending["deadline"] + 1)
        check("timeout settles the attested CET alone: user 158,730 "
              "(not the refund's 111,011), supply burns, no refund sent",
              result["action"] == "settled_without_roll"
              and result["cause"] == "timeout"
              and result["cet"]["outputs_sats"] == [158_730, 63_292]
              and chain.keeper.engine.supply_cents("USD") == 0
              and actions.sent == before + ["keeper CET"])
        # Kept for leg 4: only after its locktime does a rejection
        # prove the funding is spent, not merely non-final.
        timeout_refund_hex = cargo_example(
            "refund", "usd", funding, vout,
            REFUND_LOCKTIME, 100)["tx_hex"]

        # --- Leg 4: oracle silence refunds at the locktime ---
        chain, funding, vout = new_vault("keeper-refund")
        waiting = chain.expire("keeper-refund", now=REFUND_LOCKTIME - 1)
        check("no attestation, before the locktime: keeper waits",
              waiting["action"] == "waiting_for_refund_locktime")
        refund = cargo_example("refund", "usd", funding, vout,
                               REFUND_LOCKTIME, 100)
        verdict = node.rpc("testmempoolaccept",
                           json.dumps([refund["tx_hex"]]))[0]
        check("refund is non-final before its locktime",
              not verdict["allowed"], verdict.get("reject-reason", ""))
        node.cli("setmocktime", REFUND_LOCKTIME + 3_600)
        node.mine(11, miner_addr)  # median time past the locktime
        verdict = node.rpc("testmempoolaccept",
                           json.dumps([timeout_refund_hex]))[0]
        check("after the locktime consensus still rejects leg 3's "
              "pre-signed refund (the CET spent the funding; "
              "silence bought nothing)",
              not verdict["allowed"]
              and verdict.get("reject-reason") != "non-final",
              verdict.get("reject-reason", ""))
        result = chain.expire("keeper-refund", now=REFUND_LOCKTIME)
        check("oracle silence refunds 111,011 to each side at the "
              "locktime, terminal in the keeper journal",
              result["action"] == "refunded"
              and result["refund"]["outputs_sats"] == [111_011, 111_011]
              and chain.journal[-1]["kind"] == "refunded",
              f"refund={result['refund']['txid']}")

        print(f"\nAll {len(CHECKS)} checks passed. Regtest only, "
              f"synthetic exact-step prices, test oracle and "
              f"caller-supplied co-sign status -- no transport "
              f"session, Signet, live feed or real peg is proved.")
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
