#!/usr/bin/env python3
"""C8 remainder 1a: cohort tail CETs spent for real in regtest.

DECISIONS 38 closed the cohort refund cliff by full enumeration --
every cohort vault pre-signs all 5,501 buckets a tier, clamped
below the floor (the whole total to the user) and above the cap
(the cap split) -- but it closed it in emulation and library tests.
`GATES_C7_C8.md` kept the gate open on exactly this: "no cohort
tail spend in regtest". The A15 rehearsal
(`rehearse_cohort_cet.py`) spends band and cushion rows; this one
spends the rows the adversarial pass was about, under real Bitcoin
consensus rules on a throwaway regtest node (regtest coins, never
mainnet, no token, no deploy). The clock is regtest mocktime, an
emulated clock: no real time elapses.

Nothing is reduced to make this cheap. Every Rust call
(`regtest_cet cohort-cet-external`, the A15 bridge, unchanged)
pre-signs the real complete table -- both tiers, 5,501 buckets
each, plus the refund -- through the real two-party sessions and
the secret-free receiving gate, then completes the one named bucket
from the threshold reveal on stdin. The only economy is the one
DECISIONS 38 itself recommends: `--release`, because a debug setup
costs about 293 CPU-seconds against about 38.5 in release. Five
such calls are made (four spends, one negative control), so a run
takes minutes, not seconds, and the script prints each call's wall
time instead of hiding it.

Tier keys and cohort nonces come from the real DKGs in
`prototype/oracle/threshold_cohort.py` (Joint-Feldman, 7 operators,
normal 5-of-7, stress 6-of-7); each leg is its own USD cohort at
its own 00:00 UTC maturity, announced 9 days ahead (the decided
lead is at least 8), no vault named in anything the oracle signs,
and the vault is funded one week before maturity, after the
announcements exist. No tier secret exists whole anywhere in the
run; the Rust side receives the four pinned public points and the
revealed bucket secret aggregated from actual per-operator shares
(public by design once revealed).

Legs, USD prototype terms (US$ 100 at P0 9,000,000 cents), agreed
CET fee 200 sats throughout:

1. Lower tail, 2x, bucket 3026 (representative 3,594,076 cents,
   about 0.399x P0, the -60% print the adversarial pass priced):
   before DECISIONS 38 no CET existed here and the refund paid the
   user 111,111 of 222,222 sats. Negative control first, in the
   stress window so finality cannot be the reason: the stress tier
   attests the neighbouring bucket 3027 purely to build the
   control (a stated control construction -- its own 3027 CET
   would have been valid, pays byte-identical outputs because both
   buckets clamp to the whole vault, and is deliberately not
   broadcast), and the bucket-3026 stress CET raw-adapted with that
   real 6-of-7 neighbour secret, our guard bypassed, must be
   refused by consensus itself. Identical outputs are what makes
   it sharp: only the adaptor point differs. Then the normal CET,
   from five named normal shares, confirms after maturity + 3,600 s
   as a single output of 222,022 sats: the whole 222,222 minus the
   200-sat fee the zero provider share cannot carry, so the user
   pays it, and the provider gets no output at all.
2. Upper tail, 2x, bucket 3488 (36,000,438 cents, about 4.000x P0,
   twice the cap): the stress CET from six named stress shares
   confirms inside the stress window at the cap split, user 55,556
   exact, provider 166,666 minus the 200-sat fee taken from the
   provider share = 166,466. Before the tails the refund handed
   the user the whole upside the provider had bought.
3. Floor boundary, 2x, bucket 3072 (4,520,912 cents), the first
   band bucket: user 221,194, provider 1,028 minus 200 fee = 828,
   two outputs. Against leg 1 this is continuity on chain, not in
   a table: bucket 3071 clamps to the whole 222,222 gross and
   3072 pays 221,194 gross, a 1,028-sat step (0.46% of the vault)
   where the old cliff was 110,083 sats for one bucket edge.
4. 1.5x floor boundary, bucket 2990 (3,003,371 cents, just above
   P0/3): the provider row is 374 sats, below agreed fee plus the
   330-sat P2TR dust threshold, so the dust rule omits the provider
   output and the effective fee is 374, not 200 -- the dust share
   rides into the fee and the user row stays exact at 332,959 of
   333,333. This is the one leg where effective and agreed fee
   differ, and it is asserted, not assumed.

Every leg also shows its CET non-final at funding time (consensus),
accepted in its window (consensus), and confirmed spending exactly
its funding output with outputs plus the effective fee equal to the
funding value read back from the chain, to the user and provider
payout addresses, at the tier locktime. Who pays, every line: leg 1
the user carries the whole 200 because the provider share is 0;
legs 2-3 the fee comes out of the provider share and the user row
is exact; leg 4 miners take the 374-sat dust share, neither party
does; the regtest miner pays each funding transaction's own network
fee outside the vault ledger. Pre-signing CPU is each party's own
(DECISIONS 38); here one process pays it all.

Non-circular checks: the confirming verifier is bitcoind itself;
both class plans are re-derived here from the published grid (50 bp
geometric buckets, midpoint representative, round-half-up, clamp,
exact integers -- nothing imported from the plan code under test)
and pinned to the exact rows above before any Rust row is read; the
Rust adaptor points must equal the Python threshold module's bucket
points, the Rust cohort set id the pinned Python cohort, and the
emitted plan count 5,501 a tier.

Honest limits, stated not hidden: one process holds all seven
operators' shares, so this proves the cryptography-to-consensus
path, not operator independence. Party keys are the prototype test
keys and every vault shares them, hence one funding address; grids
are pre-signed once the funding outpoint is known, as in the earlier
rehearsals; buckets are chosen, not measured from a live feed, and
no price round selects them here. USD only, and of the tails only
these buckets spend: that every one of the 5,501 rows conserves and
clamps is the library regression, not 5,501 regtest spends. The
tails remove the cliff, they do not create collateral -- at bucket
3026 the whole vault is still worth about 80% of face at the actual
price, before any fund, and the fund still has no L1 carrier. The
priority window remains a window, not absolute 6-of-7 L1
enforcement; unilateral early settlement on the cohort path stays
open (C8 remainder 2). Nothing about Signet, live fees, liquidity,
adoption or a real peg follows.

Usage: python3 prototype/regtest/rehearse_cohort_tails.py
       [--keep-datadir]
Needs bitcoind/bitcoin-cli (PATH, ~/.local/bin or the workspace
toolchain) and cargo; it says what is missing rather than passing
quietly. Exit code 0 only if every check passes. The pure plan and
fee functions import without those tools, which is what
`test_rehearse_cohort_tails.py` beside this file locks.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
PROTOTYPE = os.path.dirname(HERE)
ROOT = os.path.dirname(PROTOTYPE)
sys.path.insert(0, ROOT)

from prototype.oracle import threshold_cohort as tc  # noqa: E402

CHECKS = []
FEE = 200                 # agreed CET fee, every leg
DUST = 330                # P2TR dust threshold, sats
DAY = 86_400
FIRST_MATURITY = 1_799_971_200    # 2027-01-15 00:00 UTC
P0_CENTS = 9_000_000
MINT_CENTS = 10_000
# Leverage class -> provider lock as a multiple of the user
# collateral C. The floor divisor needs no pin here: the clamp
# falls out of the total, which is the point of re-deriving it.
CLASSES = {"2x": 1, "1.5x": 2}

# The legs, pinned to exact rows before anything runs. `outputs`
# and `effective_fee` are what consensus must confirm; the script
# re-derives them from the row and the fee rule and refuses to
# start a leg whose pin and derivation disagree.
LEGS = (
    {"name": "lower tail", "class": "2x", "bucket": 3_026,
     "tier": "normal", "signers": (2, 3, 5, 6, 7),
     "control_bucket": 3_027, "control_signers": (1, 2, 4, 5, 6, 7),
     "row": (3_594_076, 222_222, 0),
     "outputs": (222_022,), "effective_fee": 200},
    {"name": "upper tail", "class": "2x", "bucket": 3_488,
     "tier": "stress", "signers": (1, 2, 3, 5, 6, 7),
     "row": (36_000_438, 55_556, 166_666),
     "outputs": (55_556, 166_466), "effective_fee": 200},
    {"name": "floor boundary", "class": "2x", "bucket": 3_072,
     "tier": "stress", "signers": (1, 3, 4, 5, 6, 7),
     "row": (4_520_912, 221_194, 1_028),
     "outputs": (221_194, 828), "effective_fee": 200},
    {"name": "1.5x floor boundary (dust)", "class": "1.5x",
     "bucket": 2_990, "tier": "normal", "signers": (1, 3, 4, 6, 7),
     "row": (3_003_371, 332_959, 374),
     "outputs": (332_959,), "effective_fee": 374},
)

BITCOIND = BITCOIN_CLI = CARGO = None    # resolved in main()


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
                     "(run scripts/check_signet_env.py)")


def run(cmd, **kw):
    proc = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if proc.returncode != 0:
        # Never echo stdin: it may carry the bucket secret.
        raise SystemExit(
            f"error: {' '.join(cmd)} failed ({proc.returncode})\n"
            f"{proc.stdout}\n{proc.stderr}")
    return proc.stdout.strip()


def cargo_example(*args, stdin=None):
    # --release because every cohort-cet-external call pre-signs
    # both complete 5,501-bucket tiers: about 38.5 CPU-seconds a
    # vault in release against about 293 in debug (DECISIONS 38).
    # The table is not shrunk to save the time; the build is.
    out = run([CARGO, "run", "--quiet", "--release", "--example",
               "regtest_cet", "--", *[str(a) for a in args]],
              cwd=PROTOTYPE, input=stdin)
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


def sats(value):
    exact = Decimal(str(value)) * 100_000_000
    assert exact == exact.to_integral_value(), value
    return int(exact)


def independent_plan(leverage_class):
    """The whole CET plan re-derived from the published grid,
    exact integers throughout, importing no plan code (the A15
    rehearsal's derivation, USD terms): bucket k covers
    [(201/200)^k, (201/200)^(k+1)) cents and settles at its
    midpoint representative (401/400 of the lower boundary,
    round-half-up); every bucket of the pinned table 0..5500 is
    pre-signed since DECISIONS 38, the band at its representatives
    and the tails clamped (the user row is round-half-up
    notional/price, capped at the class total below the floor and
    priced at 2*P0 above the cap); C = floor(M*1e8/P0), the
    provider locks the class multiple of C and keeps the rest."""
    collateral = MINT_CENTS * 100_000_000 // P0_CENTS
    total = collateral * (1 + CLASSES[leverage_class])
    rows = {}
    num = den = 1                     # (201/200)^k, unreduced
    for bucket in range(5_501):
        rep = max(1, (2 * num * 401 + den * 400) // (2 * den * 400))
        notional = MINT_CENTS * 100_000_000
        price = min(rep, 2 * P0_CENTS)
        user = min((2 * notional + price) // (2 * price), total)
        rows[bucket] = (rep, user, total - user)
        num *= 201
        den *= 200
    return collateral, total, rows


def expected_shape(total, user, hp, agreed_fee=FEE):
    """Outputs and effective fee under the published dust rule,
    re-derived here: two outputs only when the provider share
    covers the agreed fee plus dust, fee from that share;
    otherwise the provider output is omitted and the effective
    fee is max(agreed fee, provider share) -- a dust share rides
    into the fee, a zero share leaves the user paying the agreed
    fee out of the whole vault."""
    if hp >= agreed_fee + DUST:
        return (user, hp - agreed_fee), agreed_fee
    effective = max(agreed_fee, hp)
    return (total - effective,), effective


def attest(event, signer_ids, bucket):
    """One share per named operator, each verified against the DKG
    verification shares inside aggregate_attestation."""
    shares = {
        i: event.participants[i].cohort_share(
            event.announcement, bucket=bucket,
            signer_ids=list(signer_ids))
        for i in signer_ids
    }
    return tc.aggregate_attestation(
        event.announcement, shares, bucket=bucket,
        verification_shares=event.verification_shares())


def cohort_cet(leg, tier, maturity, txid, vout, anns, secret_hex,
               raw=False):
    args = ["cohort-cet-external", "usd", leg["class"], tier,
            maturity, txid, vout, leg["bucket"], FEE,
            anns["normal"]["announced_at"],
            anns["stress"]["announced_at"],
            anns["normal"]["oracle_pubkey"],
            anns["normal"]["nonce_pubkey"],
            anns["stress"]["oracle_pubkey"],
            anns["stress"]["nonce_pubkey"]]
    if raw:
        args.append("raw-adapt")
    started = time.time()
    emitted = cargo_example(*args, stdin=secret_hex + "\n")
    print(f"  pre-signed both 5,501-bucket tiers and completed "
          f"bucket {leg['bucket']} ({tier}"
          f"{', raw control' if raw else ''}) in "
          f"{time.time() - started:.0f} s wall, release",
          flush=True)
    return emitted


def main():
    global BITCOIND, BITCOIN_CLI, CARGO
    BITCOIND = find_tool("bitcoind", ["~/.local/bin",
                                      "~/workspace/.toolchain/bin"])
    BITCOIN_CLI = find_tool("bitcoin-cli",
                            ["~/.local/bin",
                             "~/workspace/.toolchain/bin"])
    CARGO = find_tool("cargo", ["~/.cargo/bin",
                                "~/workspace/.toolchain/bin"])
    started = time.time()
    keep = "--keep-datadir" in sys.argv
    datadir = tempfile.mkdtemp(prefix="sfd-cohort-tails-regtest-")
    # A free RPC port of our own: parallel rehearsals on one
    # machine must not collide on the regtest default.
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
        version = node.rpc("getnetworkinfo")["subversion"]
        print(f"node: {version} (regtest, emulated mocktime clock, "
              f"rpcport {rpcport})")

        # --- Independent plans, before any Rust row is read --------
        plans = {c: independent_plan(c) for c in CLASSES}
        c2, total2, rows2 = plans["2x"]
        _, total15, rows15 = plans["1.5x"]
        check("independent 2x plan: 5,501 buckets, every row "
              "conserves 222,222, buckets 0..3071 clamp to the "
              "whole vault, 3350..5500 to the 55,556/166,666 cap "
              "split, no one-bucket step reaches 1% of the total",
              len(rows2) == 5_501 and c2 == 111_111
              and total2 == 222_222
              and all(u + h == total2 for _, u, h in rows2.values())
              and all(rows2[k][1:] == (total2, 0)
                      for k in range(3_072))
              and all(rows2[k][1:] == (55_556, 166_666)
                      for k in range(3_350, 5_501))
              and all(abs(rows2[k][1] - rows2[k + 1][1]) * 100
                      < total2 for k in range(5_500)),
              f"3071={rows2[3071]} 3072={rows2[3072]} "
              f"3349={rows2[3349]} 3350={rows2[3350]}")
        check("independent 1.5x plan: 5,501 buckets, every row "
              "conserves 333,333, buckets 0..2989 clamp to the "
              "whole vault, 3350..5500 to 55,556/277,777",
              len(rows15) == 5_501 and total15 == 333_333
              and all(u + h == total15 for _, u, h in rows15.values())
              and all(rows15[k][1:] == (total15, 0)
                      for k in range(2_990))
              and all(rows15[k][1:] == (55_556, 277_777)
                      for k in range(3_350, 5_501)),
              f"2989={rows15[2989]} 2990={rows15[2990]}")
        check("continuity where the cliff was: 3071 to 3072 steps "
              "1,028 sats gross, not the old 110,083-sat refund "
              "cliff; 3349 to 3350 steps 6",
              rows2[3071][1] - rows2[3072][1] == 1_028
              and rows2[3072][1] - c2 == 110_083
              and rows2[3349][1] - rows2[3350][1] == 6)
        for leg in LEGS:
            _, total, rows = plans[leg["class"]]
            shape = expected_shape(total, leg["row"][1], leg["row"][2])
            check(f"{leg['name']}: pinned row is the independent "
                  f"bucket-{leg['bucket']} row and the pinned "
                  "outputs/fee are the dust rule applied to it",
                  rows[leg["bucket"]] == leg["row"]
                  and shape == (leg["outputs"],
                                leg["effective_fee"])
                  and sum(leg["outputs"]) + leg["effective_fee"]
                  == total,
                  f"row={leg['row']} outputs={leg['outputs']} "
                  f"fee={leg['effective_fee']}")

        payout = {party: cargo_example("payout-address",
                                       party)["address"]
                  for party in ("user", "hp")}
        node.cli("setmocktime", FIRST_MATURITY - 9 * DAY)
        node.cli("createwallet", "miner")
        miner_addr = node.cli("getnewaddress", wallet="miner")
        node.mine(101, miner_addr)

        def verdict(tx_hex):
            return node.rpc("testmempoolaccept",
                            json.dumps([tx_hex]))[0]

        # --- One cohort, one vault, one spend a leg ----------------
        for index, leg in enumerate(LEGS):
            # Two weeks apart, so each announcement, funding and
            # settlement happens at its own chain time, in order.
            maturity = FIRST_MATURITY + index * 14 * DAY
            announced = maturity - 9 * DAY
            created = maturity - 7 * DAY
            collateral, total, rows = plans[leg["class"]]
            rep, user, hp = leg["row"]
            bucket, tier = leg["bucket"], leg["tier"]
            locktime = maturity if tier == "stress" \
                else maturity + 3_600
            print(f"\nleg {index + 1}: {leg['name']}, {leg['class']} "
                  f"bucket {bucket}, {tier} tier, maturity "
                  f"{maturity}", flush=True)

            info = cargo_example("cohort-info", "usd", leg["class"],
                                 maturity, bucket)
            check(f"{leg['name']}: Rust cohort-info equals the "
                  "independent plan (5,501 CETs, 0..5500) and row, "
                  "created one week before maturity",
                  int(info["plan_cets"]) == 5_501
                  and int(info["first_bucket"]) == 0
                  and int(info["last_bucket"]) == 5_500
                  and int(info["total_sats"]) == total
                  and int(info["collateral_sats"]) == collateral
                  and int(info["p0_cents"]) == P0_CENTS
                  and (int(info["price_cents"]),
                       int(info["user_sats"]),
                       int(info["hp_sats"])) == leg["row"]
                  and int(info["created_at"]) == created
                  and int(info["maturity"]) == maturity)

            events = tc.make_cohort_set(currency="USD",
                                        maturity=maturity,
                                        now=announced)
            anns = {t: e.announcement for t, e in events.items()}
            pinned = {t: anns[t]["oracle_pubkey"] for t in anns}
            signed = {t: tc.sign_announcement(
                          events[t],
                          list(range(1, anns[t]["threshold"] + 1)))
                      for t in anns}
            check(f"{leg['name']}: cohort announced 9 days ahead "
                  "of a 00:00 UTC maturity, 5-of-7 / 6-of-7, no "
                  "vault named, FROST signatures verify under the "
                  "pinned tier keys",
                  tc.verify_cohort_set(anns) == []
                  and tc.verify_signed_cohort_set(signed, pinned)
                  == []
                  and maturity % DAY == 0
                  and anns["normal"]["threshold"] == 5
                  and anns["stress"]["threshold"] == 6
                  and all("vault_id" not in a for a in anns.values())
                  and anns["normal"]["event_id"]
                  == f"sfd-cohort-USD-{maturity}",
                  f"cohort_set_id={tc.cohort_set_id(anns)[:16]}...")

            node.cli("setmocktime", created)
            txid = node.cli("sendtoaddress", info["address"],
                            f"{total / 1e8:.8f}", wallet="miner")
            node.mine(1, miner_addr)
            raw = node.rpc("getrawtransaction", txid, "true")
            vout = next(i for i, o in enumerate(raw["vout"])
                        if o["scriptPubKey"].get("address")
                        == info["address"])
            utxo = node.rpc("gettxout", txid, vout)
            check(f"{leg['name']}: funding UTXO on chain is "
                  f"exactly {total} sats at the cohort funding "
                  "address",
                  sats(utxo["value"]) == total
                  and utxo["scriptPubKey"].get("address")
                  == info["address"], f"{txid}:{vout}")

            secret = attest(events[tier], leg["signers"], bucket)
            reveal = tc.make_reveal(anns, tier, bucket, secret)
            check(f"{leg['name']}: the aggregate of the named "
                  f"{tier} shares verifies as bucket {bucket} "
                  "only, and its wire reveal verifies against the "
                  "pinned cohort",
                  tc.verify_attestation(anns[tier], secret,
                                        bucket=bucket)
                  and not tc.verify_attestation(anns[tier], secret,
                                                bucket=bucket + 1)
                  and tc.verify_cohort_reveal(reveal, anns) == [])

            control = None
            if "control_bucket" in leg:
                control_bucket = leg["control_bucket"]
                control_secret = attest(events["stress"],
                                        leg["control_signers"],
                                        control_bucket)
                check(f"{leg['name']}: control secret is a real "
                      f"6-of-7 stress attestation of neighbour "
                      f"bucket {control_bucket}, not of {bucket}, "
                      "and both buckets clamp to identical rows",
                      tc.verify_attestation(anns["stress"],
                                            control_secret,
                                            bucket=control_bucket)
                      and not tc.verify_attestation(
                          anns["stress"], control_secret,
                          bucket=bucket)
                      and rows[control_bucket][1:] == (user, hp))
                control = cohort_cet(leg, "stress", maturity, txid,
                                     vout, anns, control_secret,
                                     raw=True)
                check(f"{leg['name']}: control transaction is the "
                      f"bucket-{bucket} stress CET itself (same "
                      "single output, stress locktime, bucket-"
                      f"{bucket} adaptor point), only the secret "
                      "is the neighbour's",
                      int(control["plan_cets"]) == 5_501
                      and int(control["bucket"]) == bucket
                      and int(control["outputs"]) == 1
                      and int(control["user_output_sats"])
                      == leg["outputs"][0]
                      and int(control["locktime"]) == maturity
                      and control["adaptor_point"]
                      == tc.bucket_adaptor_point(anns["stress"],
                                                 bucket))

            emitted = cohort_cet(leg, tier, maturity, txid, vout,
                                 anns, secret)
            check(f"{leg['name']}: Rust pre-signed 5,501 CETs a "
                  "tier under the pinned cohort and emitted the "
                  "independent row, outputs, effective fee, "
                  "locktime and adaptor point",
                  int(emitted["plan_cets"]) == 5_501
                  and emitted["cohort_set_id"]
                  == tc.cohort_set_id(anns)
                  and emitted["event_id"]
                  == f"sfd-cohort-USD-{maturity}"
                  and int(emitted["bucket"]) == bucket
                  and (int(emitted["price_cents"]),
                       int(emitted["user_sats"]),
                       int(emitted["hp_sats"])) == leg["row"]
                  and int(emitted["outputs"]) == len(leg["outputs"])
                  and int(emitted["user_output_sats"])
                  == leg["outputs"][0]
                  and int(emitted["hp_output_sats"])
                  == (leg["outputs"][1] if len(leg["outputs"]) > 1
                      else 0)
                  and int(emitted["fee_sats"]) == leg["effective_fee"]
                  and int(emitted["locktime"]) == locktime
                  and int(emitted["refund_locktime"])
                  == maturity + DAY
                  and emitted["adaptor_point"]
                  == tc.bucket_adaptor_point(anns[tier], bucket),
                  f"outputs={emitted['outputs']} "
                  f"fee={emitted['fee_sats']}")

            v = verdict(emitted["tx_hex"])
            check(f"{leg['name']}: completed CET is non-final at "
                  "funding time, a week before its locktime "
                  "(consensus)",
                  not v["allowed"], v.get("reject-reason", ""))

            if control is not None:
                # Inside the stress window the control is final,
                # so the only thing left to refuse it is the
                # witness.
                node.cli("setmocktime", maturity + 1_800)
                node.mine(11, miner_addr)
                v = verdict(control["tx_hex"])
                reason = v.get("reject-reason", "")
                check(f"{leg['name']}: bucket-{bucket} stress CET "
                      "adapted with the real neighbour-bucket "
                      f"{leg['control_bucket']} threshold secret "
                      "rejected in its own window, identical "
                      "outputs or not (consensus, guard bypassed)",
                      not v["allowed"]
                      and "non-final" not in reason
                      and "locktime" not in reason.lower(), reason)
                v = verdict(emitted["tx_hex"])
                check(f"{leg['name']}: the normal CET is still "
                      "non-final inside the stress window "
                      "(consensus)",
                      not v["allowed"], v.get("reject-reason", ""))

            node.cli("setmocktime",
                     maturity + 1_800 if tier == "stress"
                     else maturity + 7_200)
            node.mine(11, miner_addr)
            v = verdict(emitted["tx_hex"])
            check(f"{leg['name']}: {tier} CET accepted in its "
                  "window (consensus)",
                  v["allowed"], v.get("reject-reason", ""))
            cet_txid = node.cli("sendrawtransaction",
                                emitted["tx_hex"])
            node.mine(1, miner_addr)
            raw = node.rpc("getrawtransaction", cet_txid, "true")
            outs = tuple(sats(o["value"]) for o in raw["vout"])
            addrs = [o["scriptPubKey"].get("address")
                     for o in raw["vout"]]
            expected_addrs = [payout["user"]] + \
                ([payout["hp"]] if len(leg["outputs"]) > 1 else [])
            check(f"{leg['name']}: confirmed paying "
                  f"{list(leg['outputs'])} sats to exactly the "
                  + ("user address alone, no provider output"
                     if len(leg["outputs"]) == 1 else
                     "user and provider payout addresses")
                  + f", locktime {locktime}",
                  outs == leg["outputs"]
                  and addrs == expected_addrs
                  and raw.get("confirmations", 0) >= 1
                  and raw["locktime"] == locktime,
                  f"{list(outs)} confirmations="
                  f"{raw.get('confirmations')} txid={cet_txid}")
            check(f"{leg['name']}: spends exactly its funding "
                  "output and conserves to the sat: outputs + "
                  f"{leg['effective_fee']} effective fee == "
                  f"{total} funding, and the funding UTXO is gone",
                  [(i["txid"], i["vout"]) for i in raw["vin"]]
                  == [(txid, vout)]
                  and sum(outs) + leg["effective_fee"] == total
                  and total - sum(outs) == leg["effective_fee"]
                  and node.cli("gettxout", txid, vout)
                  in ("", "null"))

        print(f"\nAll {len(CHECKS)}/{len(CHECKS)} checks passed "
              f"in {time.time() - started:.0f} s. Actual 5-of-7 "
              "and 6-of-7 cohort DKG shares spent the lower tail "
              "(bucket 3026, whole vault to the user), the upper "
              "tail (3488, cap split) and both floor boundaries "
              "(3072 and the 1.5x dust bucket 2990) under real "
              "regtest consensus on an emulated mocktime clock, "
              "each from the complete 5,501-bucket table "
              "pre-signed in release, and consensus refused the "
              "neighbour-bucket secret on the tail. One process "
              "held the operators, so operator independence is "
              "not proved here; no fund, Signet, live fee or peg "
              "claim follows.")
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
