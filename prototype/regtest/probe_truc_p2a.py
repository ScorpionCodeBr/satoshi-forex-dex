#!/usr/bin/env python3
"""Empirical TRUC v3 + Pay-to-Anchor probe (audit SOL-07), regtest.

SOL-07 proposed fixing the floor CET with nVersion=3 (BIP 431
TRUC), zero base fee, a 0-sat Pay-to-Anchor output (OP_1 <0x4e73>)
and a CPFP child submitted via submitpackage. Before adopting or
rejecting that, this probe measures what the Bitcoin Core on this
machine actually does, on a throwaway regtest node:

1. A v3 zero-fee parent with a P2A output, alone: rejected
   (min relay fee not met).
2. The same parent plus a v3 CPFP child spending the anchor,
   via submitpackage: accepted and confirmed. TRUC/P2A is real
   and available here (Core 32.1.0).
3. A v3 FEE-PAYING parent whose anchor is left unspent, alone:
   rejected as dust. The ephemeral anchor must be spent in the
   same package, so a hybrid "self-relaying CET plus optional
   anchor for fee-bumping" is not relayable policy -- a CET is
   either package-only (SOL-07) or self-relaying (the fee-shortfall
   rule in sfd-vault tx.rs), never both.
4. A v2 transaction with a 0-value P2A output: rejected as dust.

Decision recorded in tx.rs module docs: the shortfall CET stays
the default. SOL-07's "peg error 0 sats" is accounting, not
economics -- whoever funds the CPFP child pays the market fee
plus the child's own ~150 vB, and if that is the user (the only
party guaranteed to care at the floor) the net is worse than
paying the agreed fee inside the CET, besides requiring the user
to hold a separate fee UTXO exactly in the crash state, TRUC
topology limits (one unconfirmed parent/child, child <= 1,000 vB),
and package-relay policy (not consensus) on every hop. The real
SOL-07 advantage, fee adaptivity, is also available to the
shortfall CET: its single user output can be CPFP-bumped by the
user without TRUC limits. A keeper-paid P2A variant remains a
documented option if a keeper market ever exists.

Usage: python3 prototype/regtest/probe_truc_p2a.py
Exit 0 only if every measured verdict matches the record above.
"""
import json,os,shutil,struct,subprocess,tempfile,time,hashlib
BIN=os.path.expanduser("~/.local/bin")
d=tempfile.mkdtemp(prefix="truc-")
proc=subprocess.Popen([f"{BIN}/bitcoind",f"-datadir={d}","-regtest","-server=1","-listen=0","-txindex=1","-fallbackfee=0.0001"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def cli(*a,wallet=None):
    c=[f"{BIN}/bitcoin-cli",f"-datadir={d}","-regtest"]+([f"-rpcwallet={wallet}"] if wallet else [])+[str(x) for x in a]
    r=subprocess.run(c,capture_output=True,text=True)
    if r.returncode: raise RuntimeError(f"{a}: {r.stderr.strip()}")
    return r.stdout.strip()
def rpc(*a,wallet=None): return json.loads(cli(*a,wallet=wallet))
def varint(n):
    return bytes([n]) if n<253 else b'\xfd'+struct.pack('<H',n)
def tx(version,ins,outs,lock=0):
    # ins: (txid,vout,seq) outs:(sats,scriptbytes) ; non-witness serialization
    b=struct.pack('<i',version)+varint(len(ins))
    for t,v,seq in ins: b+=bytes.fromhex(t)[::-1]+struct.pack('<I',v)+b'\x00'+struct.pack('<I',seq)
    b+=varint(len(outs))
    for amt,sc in outs: b+=struct.pack('<q',amt)+varint(len(sc))+sc
    return (b+struct.pack('<I',lock)).hex()
try:
    for _ in range(100):
        try: rpc("getblockchaininfo"); break
        except Exception: time.sleep(.2)
    print("version", rpc("getnetworkinfo")["subversion"])
    cli("createwallet","m"); addr=cli("getnewaddress",wallet="m")
    rpc("generatetoaddress",115,addr)
    utxos=rpc("listunspent",wallet="m")
    u1,u2=utxos[0],utxos[1]
    script=bytes.fromhex(rpc("getaddressinfo",addr,wallet="m")["scriptPubKey"])
    p2a=bytes.fromhex("51024e73")
    amt1=round(u1["amount"]*1e8)
    parent=tx(3,[(u1["txid"],u1["vout"],0xfffffffd)],[(amt1,script),(0,p2a)])
    signed=rpc("signrawtransactionwithwallet",parent,wallet="m")
    print("parent signed complete:",signed["complete"],signed.get("errors"))
    parent=signed["hex"]
    dec=rpc("decoderawtransaction",parent); print("parent v",dec["version"],"vsize",dec["vsize"],"txid",dec["txid"])
    v=rpc("testmempoolaccept",json.dumps([parent]))[0]; print("v3 zero-fee P2A parent alone:",v.get("reject-reason"))
    assert not v["allowed"] and "min relay fee" in v["reject-reason"]
    amt2=round(u2["amount"]*1e8); fee=20000
    child=tx(3,[(dec["txid"],1,0xfffffffd),(u2["txid"],u2["vout"],0xfffffffd)],[(amt2-fee,script)])
    prev=json.dumps([{"txid":dec["txid"],"vout":1,"scriptPubKey":"51024e73","amount":0}])
    signed2=rpc("signrawtransactionwithwallet",child,prev,wallet="m")
    print("child signed complete:",signed2["complete"],signed2.get("errors"))
    child=signed2["hex"]; dec2=rpc("decoderawtransaction",child); print("child vsize",dec2["vsize"])
    res=rpc("submitpackage",json.dumps([parent,child]))
    print("submitpackage:",res["package_msg"]); assert res["package_msg"]=="success"
    print("mempool:",rpc("getrawmempool"))
    # v3 parent WITH fee but unspent ephemeral anchor, alone
    u3=utxos[2]; amt3=round(u3["amount"]*1e8)
    p3=tx(3,[(u3["txid"],u3["vout"],0xfffffffd)],[(amt3-5000,script),(0,p2a)])
    p3=rpc("signrawtransactionwithwallet",p3,wallet="m")["hex"]
    v=rpc("testmempoolaccept",json.dumps([p3]))[0]; print("v3 fee-paying, anchor unspent, alone:",v.get("reject-reason","allowed"))
    assert not v["allowed"] and v["reject-reason"]=="dust"
    # v2 tx with P2A 0-value
    u4=utxos[3]; amt4=round(u4["amount"]*1e8)
    p4=tx(2,[(u4["txid"],u4["vout"],0xfffffffd)],[(amt4-5000,script),(0,p2a)])
    p4=rpc("signrawtransactionwithwallet",p4,wallet="m")["hex"]
    v=rpc("testmempoolaccept",json.dumps([p4]))[0]; print("v2 with 0-value P2A:",v.get("reject-reason","allowed"))
    assert not v["allowed"]
    rpc("generatetoaddress",1,addr)
    c=rpc("getrawtransaction",dec["txid"],"true").get("confirmations",0); print("package parent confirmations:",c); assert c>=1
    print("All TRUC/P2A probe verdicts match the recorded decision.")
finally:
    try: cli("stop"); proc.wait(timeout=20)
    except Exception: proc.kill()
    shutil.rmtree(d,ignore_errors=True)
