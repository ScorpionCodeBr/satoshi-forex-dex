#!/usr/bin/env python3
"""Congestion rehearsal for A12 on a throwaway regtest node.

Real: Bitcoin Core mempool acceptance, RBF replacement, and miner
block assembly (ancestor-feerate selection) on this machine.
Emulated, and labelled so: the scale.  ``-blockmaxweight=7000``
shrinks a block to ~1,250 vB of transactions so twenty competing transactions are a
fee spike instead of twenty thousand; feerates, vsizes and the vault
shapes are the real ones (222,222-sat vault, 154 vB CET carrying the
200-sat agreed fee).  No claim is made about mainnet mempool depths,
arrival rates, or what feerate a future spike will reach.

Measured, in order:
1. The CET alone (200 sats / 154 vB) is left out of a block full of
   ~41 sat/vB competitors.  The pre-signed fee does not survive a
   spike -- the problem A12 exists for, shown not asserted.
2. ``fee_market.build_cpfp_bump`` builds the child spending the user
   payout at an 80 sat/vB package target; Core accepts it, and its
   signed vsize equals the builder's 111 vB prediction exactly.
3. The market moves again: a 100 sat/vB child RBF-replaces the first
   child (the parent is pre-signed and cannot be replaced; the
   single-party child can).
4. The next block contains CET + replacement child, ahead of the
   remaining competitors.
5. A cap too small for the target is refused by the builder before
   anything is signed, with the reachable feerate named.

Usage: python3 prototype/regtest/rehearse_fee_market.py
Exit 0 only if every measured verdict holds.  Regtest only; no real
money, no mainnet, no token.
"""
import json, os, shutil, struct, subprocess, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import fee_market as fm  # noqa: E402

BIN = os.path.expanduser("~/.local/bin")
d = tempfile.mkdtemp(prefix="feemarket-")
proc = subprocess.Popen(
    [f"{BIN}/bitcoind", f"-datadir={d}", "-regtest", "-server=1",
     "-listen=0", "-txindex=1", "-fallbackfee=0.0001",
     "-blockmaxweight=7000", "-blockreservedweight=2000",
     "-minrelaytxfee=0.00000100", "-rpcport=28743"],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def cli(*a, wallet=None):
    c = [f"{BIN}/bitcoin-cli", f"-datadir={d}", "-regtest", "-rpcport=28743"] + \
        ([f"-rpcwallet={wallet}"] if wallet else []) + [str(x) for x in a]
    r = subprocess.run(c, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{a}: {r.stderr.strip()}")
    return r.stdout.strip()


def rpc(*a, wallet=None):
    return json.loads(cli(*a, wallet=wallet))


def varint(n):
    return bytes([n]) if n < 253 else b"\xfd" + struct.pack("<H", n)


def raw_tx(ins, outs):
    b = struct.pack("<i", 2) + varint(len(ins))
    for t, v in ins:
        b += bytes.fromhex(t)[::-1] + struct.pack("<I", v) + b"\x00" \
            + struct.pack("<I", 0xFFFF_FFFD)
    b += varint(len(outs))
    for amt, sc in outs:
        b += struct.pack("<q", amt) + varint(len(sc)) + sc
    return (b + struct.pack("<I", 0)).hex()


def sign_and_send(unsigned, prevtxs=None):
    args = ["signrawtransactionwithwallet", unsigned]
    if prevtxs:
        args.append(json.dumps(prevtxs))
    signed = rpc(*args, wallet="m")
    assert signed["complete"], signed.get("errors")
    txid = cli("sendrawtransaction", signed["hex"])
    return txid, signed["hex"]


try:
    for _ in range(100):
        try:
            rpc("getblockchaininfo"); break
        except Exception:
            time.sleep(.2)
    print("version", rpc("getnetworkinfo")["subversion"],
          "| blockmaxweight 7000 WU (emulated scale, real selection)")
    cli("createwallet", "m")
    mine_addr = cli("getnewaddress", wallet="m")
    rpc("generatetoaddress", 140, mine_addr)

    def p2tr():
        a = cli("getnewaddress", "", "bech32m", wallet="m")
        return a, rpc("getaddressinfo", a, wallet="m")["scriptPubKey"]

    # The vault: one confirmed 222,222-sat P2TR output.
    vault_addr, _ = p2tr()
    cli("sendtoaddress", vault_addr, "0.00222222", wallet="m")
    rpc("generatetoaddress", 1, mine_addr)
    vault = next(u for u in rpc("listunspent", wallet="m")
                 if round(u["amount"] * 1e8) == 222_222)

    # The CET: 150,000 user + 72,022 HP + 200 agreed fee, 154 vB.
    _, user_script = p2tr()
    _, hp_script = p2tr()
    cet_unsigned = raw_tx(
        [(vault["txid"], vault["vout"])],
        [(150_000, bytes.fromhex(user_script)),
         (72_022, bytes.fromhex(hp_script))])
    cet_txid, cet_hex = sign_and_send(cet_unsigned)
    dec = rpc("decoderawtransaction", cet_hex)
    print(f"CET {cet_txid[:12]}.. vsize {dec['vsize']} fee 200 "
          f"({200/dec['vsize']:.2f} sat/vB)")
    assert dec["vsize"] == fm.CET_TWO_OUTPUT_VSIZE == 154

    # The spike: 20 competitors, 5,000 sats on ~122 vB each.
    _, sink = p2tr()
    coinbases = [u for u in rpc("listunspent", wallet="m")
                 if round(u["amount"] * 1e8) > 1_000_000][:20]
    assert len(coinbases) == 20
    rivals = []
    for u in coinbases:
        amt = round(u["amount"] * 1e8)
        txid, hx = sign_and_send(raw_tx([(u["txid"], u["vout"])],
                                        [(amt - 5_000, bytes.fromhex(sink))]))
        rivals.append(txid)
    rival_vsize = rpc("decoderawtransaction", hx)["vsize"]
    print(f"20 competitors at 5,000 sats / {rival_vsize} vB "
          f"= {5000/rival_vsize:.1f} sat/vB")

    block = rpc("generatetoaddress", 1, mine_addr)[0]
    in_block = rpc("getblock", block)["tx"]
    print(f"block 1: {len(in_block)-1} competitor txs, CET included: "
          f"{cet_txid in in_block}")
    assert cet_txid not in in_block, "stuck CET must be left out"
    assert cet_txid in rpc("getrawmempool")

    # Cap too small: refused before signing, reachable rate named.
    user_out = fm.Utxo(cet_txid, 0, 150_000, user_script, "user")
    _, dest = p2tr()
    common = dict(kind="cet", parent_output=user_out, parent_fee_sats=200,
                  parent_vsize=154, parent_state="mempool",
                  destination_script_hex=dest, parent_fee_payer="hp")
    try:
        fm.build_cpfp_bump(target_sat_per_vb=80, max_bump_fee_sats=5_000,
                           **common)
        raise AssertionError("small cap was not refused")
    except fm.FeeMarketError as e:
        print("cap refusal:", e)

    prev = [{"txid": cet_txid, "vout": 0, "scriptPubKey": user_script,
             "amount": 0.00150000}]
    child1 = fm.build_cpfp_bump(target_sat_per_vb=80,
                                max_bump_fee_sats=50_000, **common)
    c1_txid, c1_hex = sign_and_send(child1["unsigned_tx_hex"], prev)
    signed_vsize = rpc("decoderawtransaction", c1_hex)["vsize"]
    print(f"CPFP child at 80 sat/vB package: fee {child1['child_fee_sats']}, "
          f"predicted vsize {child1['child_vsize']}, signed {signed_vsize}")
    assert signed_vsize == child1["child_vsize"] == 111

    # Market moves: replace our own child at 100 sat/vB.
    child2 = fm.build_cpfp_bump(target_sat_per_vb=100,
                                max_bump_fee_sats=50_000, **common)
    c2_txid, _ = sign_and_send(child2["unsigned_tx_hex"], prev)
    mempool = rpc("getrawmempool")
    print(f"RBF: old child in mempool {c1_txid in mempool}, "
          f"new child {c2_txid in mempool} (fee {child2['child_fee_sats']})")
    assert c1_txid not in mempool and c2_txid in mempool

    block = rpc("generatetoaddress", 1, mine_addr)[0]
    in_block = rpc("getblock", block)["tx"]
    left = [r for r in rivals if r in rpc("getrawmempool")]
    print(f"block 2: CET {cet_txid in in_block}, child {c2_txid in in_block}, "
          f"{len(left)} competitors still waiting")
    assert cet_txid in in_block and c2_txid in in_block
    conf = rpc("getrawtransaction", cet_txid, "true")["confirmations"]
    assert conf >= 1
    print("who paid:", json.dumps(child2["ledger"]))
    print("All fee-market rehearsal verdicts hold.")
finally:
    try:
        cli("stop"); proc.wait(timeout=20)
    except Exception:
        proc.kill()
    shutil.rmtree(d, ignore_errors=True)
