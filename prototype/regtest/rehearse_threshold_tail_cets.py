#!/usr/bin/env python3
"""Threshold-tier tail CETs spent on chain in regtest (C8 remainder 1).

DECISIONS.md section 37 built the two enumerated tail outcomes --
step 301, price strictly below the step-0 price, the whole vault to
the user; step 302, price strictly above the step-300 price, exactly
the cap split; sentinel ``price_bps`` 0 / 4,294,967,295, never
prices -- and ``rehearse_tail_cets.py`` confirmed both under real
consensus on the *single-oracle* path. The threshold-tier tails were
library-tested only (GATES_C7_C8.md, C8 remainder 1). This rehearsal
closes exactly that gap: both tails, in both tiers, spent for real.

No shortcut key exists anywhere in the run. Every tier key and every
event nonce comes from the real DKGs in
``prototype/oracle/threshold_dlc.py`` (Joint-Feldman, 7 operators,
normal 5-of-7, stress 6-of-7, fresh key and event-nonce DKGs per
tier per vault); the Rust side (``regtest_cet tier-cet-external``)
receives only the four pinned public points and, on stdin, the
attestation secret aggregated from actual per-operator shares, each
share verified against the DKG verification shares before
aggregation. Both 303-CET tier grids (301 steps plus the two tails)
are pre-signed and run through the secret-free receiving gates on
the Rust side before any hex is emitted. A CET that confirms here
confirms because a threshold of share holders attested that tail.

Six funded SATUSD 2x prototype vaults (111,111 sats per side,
222,222 total, P0 $90,000.00, $100 mint; floor $45,000.00, cap
$180,000.00; agreed CET fee 200 sats), one throwaway regtest
bitcoind, mocktime clock, announcements always before funding:

1. Stress 301. Both tiers attest the below-floor tail (five named
   normal operators, six named stress operators). Five stress
   signers are refused below threshold before any nonce share
   burns, and the aggregator refuses five of the six actual stress
   shares. Inside the stress window (maturity + 30 min of chain
   time) consensus rejects the real 5-of-7 normal tail CET as
   non-final, rejects the stress tail raw-adapted with the normal
   tier's secret (cross-tier control, our guard bypassed), and
   rejects the stress tail raw-adapted with the sum of only five
   of the six stress shares (below-threshold material does not
   open the tail on chain). Then the 6-of-7 stress tail confirms
   as a single 222,022-sat output to the user: the HP row is 0, so
   the user carries the 200-sat fee and the HP gets no output.
2. Stress 302. Both tiers attest the above-cap tail; the cross-tier
   secret is again refused by consensus; the 6-of-7 stress tail
   confirms the cap split, user 55,556 exact, HP 166,666 - 200 fee
   = 166,466.
3. Boundary controls, the sharp ones (two vaults). In one, six
   stress operators attest step 0 (the floor) under that vault's
   own event nonce: the step-301 tail CET raw-adapted with that
   genuine floor secret is rejected by consensus although the two
   transactions carry identical outputs -- the sentinel outcome
   message differs -- and the floor CET itself then confirms with
   the same secret, proving the secret was real and only the
   outcome was wrong. Mirrored at the cap: a genuine step-300
   stress secret does not open step 302, and step 300 confirms.
4. Normal 301 and normal 302 (two vaults, five normal operators
   each). The 301 CET is non-final inside the stress window and,
   after maturity + 3,600 s, the sum of only four of its five
   shares is refused by consensus before the real 5-of-7 tail
   confirms the single 222,022-sat user output; the 5-of-7 302
   tail confirms 55,556 / 166,466 after the window.

Locktimes are the design's, checked in the emitted transactions
and enforced by the chain clock: stress CETs carry
``lock_time = maturity``, normal CETs ``maturity + 3,600``; nothing
here settles early, and unilateral pre-maturity settlement on the
threshold path stays the separate named C8 remainder 2. Payouts are
recomputed here from the published formula (exact fractions) before
being compared with the Rust rows and the confirmed outputs; the
Rust adaptor point and oracle_set_id must equal the Python threshold
module's independently derived point and set id for every spent
tail. Outputs plus the 200-sat fee equal the 222,222-sat funding
value exactly in every leg; the regtest miner pays each funding
transaction's own network fee outside the vault ledger.

Honest limits, stated not hidden: one process holds all seven
operators' shares (``TierEvent``), so this proves the
cryptography-to-consensus path for the tails, not operator
independence, per-operator transport, or the signed price round
that would select a tail (no actual price appears; named outcomes
are attested directly, and the strict-boundary price map stays
library-tested). The Joint-Feldman DKG bias limit and the absence
of a vetted Noise_XX transport remain real, declared limits
(GATES_C7_C8.md remainder 7); nothing here hides or closes them.
The below-threshold on-chain controls are dropped-share sums of
actual shares (plus the library refusing below-threshold signer
sets and share sets outright); they show consensus accepts only
the full aggregate, they are not a rogue-operator protocol run.
2x USD only -- the 1.5x, EUR and BRL threshold tail rows stay
library tests. Boundary-secret controls run on the stress tier;
the normal tier's boundary/tail point separation is locked in
``prototype/oracle/tests/test_threshold_tail_attestation.py``.
Party keys are the prototype test keys, the clock is mocktime, the
coins are regtest, the priority window remains a window, not
absolute 6-of-7 L1 enforcement, and a tail is a capped split, not
the peg: below the floor the whole vault is still worth less than
face, and the insurance fund still has no L1 carrier (C8 remainder
3). No cohort tail is spent here (the other half of remainder 1),
and nothing about Signet, live fees, liquidity or a real peg
follows. No mainnet, no real funds, no token.

Usage: python3 prototype/regtest/rehearse_threshold_tail_cets.py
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
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
PROTOTYPE = os.path.dirname(HERE)
ROOT = os.path.dirname(PROTOTYPE)
sys.path.insert(0, ROOT)

from prototype.oracle import threshold_dlc as td  # noqa: E402

CHECKS = []
FEE = 200
TOTAL = 222_222          # 2 x 111,111 sats, SATUSD 2x prototype
P0 = 9_000_000           # cents, $90,000.00
MINT = 10_000            # cents, $100
FLOOR = P0 // 2          # step 0, 0.5x P0
CAP = P0 * 2             # step 300, 2.0x P0
# secp256k1 group order, for the dropped-share sums only.
ORDER_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
# step -> (user_sats, hp_sats, boundary_cents, sentinel or grid bps)
ROWS = {
    0: (TOTAL, 0, FLOOR, 5_000),
    300: (55_556, 166_666, CAP, 20_000),
    301: (TOTAL, 0, FLOOR, 0),
    302: (55_556, 166_666, CAP, 2**32 - 1),
}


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


BITCOIND = find_tool("bitcoind", ["~/.local/bin",
                                  "~/workspace/.toolchain/bin"])
BITCOIN_CLI = find_tool("bitcoin-cli", ["~/.local/bin",
                                        "~/workspace/.toolchain/bin"])
CARGO = find_tool("cargo", ["~/.cargo/bin", "~/workspace/.toolchain/bin"])


def run(cmd, **kw):
    proc = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if proc.returncode != 0:
        # Never echo stdin: it may carry the attestation secret.
        raise SystemExit(
            f"error: {' '.join(cmd)} failed ({proc.returncode})\n"
            f"{proc.stdout}\n{proc.stderr}")
    return proc.stdout.strip()


def cargo_example(*args, stdin=None):
    # --release because every tier call pre-signs both 303-CET tier
    # grids and runs the secret-free gates before completing one CET.
    out = run([CARGO, "run", "--quiet", "--release", "--offline",
               "--example", "regtest_cet", "--",
               *[str(a) for a in args]],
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


def split_at(price_cents):
    """Independent recomputation from the published formula: user
    round-half-up(notional * 1e8 / price) clamped to the total,
    HP the rest. Exact fractions, no floats."""
    user = min(TOTAL, int(Fraction(MINT * 100_000_000, price_cents)
                          + Fraction(1, 2)))
    return user, TOTAL - user


def attest(event, signer_ids, step):
    """One share per named operator, each verified against the DKG
    verification shares inside aggregate_attestation. Returns the
    shares and the aggregated secret, so the caller can also build
    the dropped-share below-threshold control from actual shares."""
    user, hp = ROWS[step][:2]
    shares = {
        i: event.participants[i].attestation_share(
            event.announcement, step=step, user_sats=user,
            hp_sats=hp, signer_ids=signer_ids)
        for i in signer_ids
    }
    secret = td.aggregate_attestation(
        event.announcement, shares, step=step, user_sats=user,
        hp_sats=hp, verification_shares=event.verification_shares())
    return shares, secret


def dropped_share_secret(shares, drop_id):
    """Sum of every actual share except one: below-threshold
    material, one operator short of the aggregate."""
    s = sum(z for i, z in shares.items() if i != drop_id) % ORDER_N
    return s.to_bytes(32, "big").hex()


def tier_cet(tier, txid, vout, step, events, secret_hex, raw=False):
    anns = {t: ev.announcement for t, ev in events.items()}
    args = ["tier-cet-external", "usd", tier, txid, vout, step, FEE,
            anns[tier]["event_id"], anns[tier]["announced_at"],
            anns["normal"]["oracle_pubkey"],
            anns["normal"]["nonce_pubkey"],
            anns["stress"]["oracle_pubkey"],
            anns["stress"]["nonce_pubkey"]]
    if raw:
        args.append("raw-adapt")
    return cargo_example(*args, stdin=secret_hex + "\n")


def main():
    keep = "--keep-datadir" in sys.argv
    datadir = tempfile.mkdtemp(prefix="sfd-threshold-tail-regtest-")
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
              "(regtest, mocktime, threshold shares only)", flush=True)

        info = cargo_example("terms-info", "usd", 301)
        created, maturity = int(info["created_at"]), int(info["maturity"])
        node.cli("setmocktime", created)
        node.cli("createwallet", "miner")
        miner_addr = node.cli("getnewaddress", wallet="miner")
        node.mine(101, miner_addr)
        vault_addr = cargo_example("address", "usd")["address"]
        user_addr = cargo_example("payout-address", "user")["address"]
        hp_addr = cargo_example("payout-address", "hp")["address"]

        # Every row against the formula and Rust, before any coin
        # moves: tails carry the boundary split under a sentinel
        # that is not a price, and conserve exactly.
        check("independent boundary splits are 222,222/0 at the "
              "floor and 55,556/166,666 at the cap",
              split_at(FLOOR) == ROWS[301][:2] == (TOTAL, 0)
              and split_at(CAP) == ROWS[302][:2] == (55_556, 166_666)
              and all(u + h == TOTAL for u, h, _, _ in ROWS.values()))
        for step, (user, hp, boundary, bps) in sorted(ROWS.items()):
            row = cargo_example("terms-info", "usd", step)
            check(f"Rust step-{step} row equals the independent row "
                  f"({user:,}/{hp:,}, boundary {boundary:,} cents, "
                  f"price_bps {bps:,})",
                  (int(row["user_sats"]), int(row["hp_sats"]),
                   int(row["price_cents"]), int(row["price_bps"]))
                  == (user, hp, boundary, bps)
                  and int(row["total_sats"]) == TOTAL
                  and int(row["maturity"]) == maturity)

        def new_vault(name):
            """Fresh DKGs and announcements BEFORE funding, then one
            funded output. The MuSig2 aggregate is a pure function
            of the two test party keys, so every vault pays the same
            prototype address; the oracle set is what differs."""
            events = td.make_oracle_set(
                event_id=f"sfd-c8-threshold-tail-{name}",
                vault_id_hex=info["vault_id"], currency="USD",
                maturity=maturity, now=created)
            anns = {t: ev.announcement for t, ev in events.items()}
            check(f"{name}: oracle set valid, 5-of-7 normal and "
                  "6-of-7 stress, tail descriptor committed",
                  td.verify_oracle_set(anns) == []
                  and anns["normal"]["threshold"] == 5
                  and anns["stress"]["threshold"] == 6
                  and all(anns[t]["grid"]["tail_outcomes"] == 2
                          for t in anns))
            txid = node.cli("sendtoaddress", vault_addr,
                            f"{TOTAL / 1e8:.8f}", wallet="miner")
            node.mine(1, miner_addr)
            raw = node.rpc("getrawtransaction", txid, "true")
            vout = next(i for i, o in enumerate(raw["vout"])
                        if o["scriptPubKey"].get("address")
                        == vault_addr)
            got = round(raw["vout"][vout]["value"] * 1e8)
            check(f"{name}: funding output holds {TOTAL:,} sats",
                  got == TOTAL, f"{got} at {txid}:{vout}")
            return events, anns, txid, vout

        def verdict(tx_hex):
            return node.rpc("testmempoolaccept",
                            json.dumps([tx_hex]))[0]

        def check_cet_shape(name, cet, tier, step, anns):
            user, hp = ROWS[step][:2]
            locktime = maturity if tier == "stress" else maturity + 3_600
            # Fee rule: off the HP share, off the user when HP is 0.
            outs = [TOTAL - FEE] if hp == 0 else [user, hp - FEE]
            check(f"{name}: Rust {tier} step-{step} CET row, outputs "
                  f"{outs}, fee {FEE}, locktime {locktime}, set id "
                  "and adaptor point equal Python's",
                  int(cet["user_sats"]) == user
                  and int(cet["hp_sats"]) == hp
                  and int(cet["outputs"]) == len(outs)
                  and int(cet["user_output_sats"]) == outs[0]
                  and int(cet["hp_output_sats"])
                  == (outs[1] if len(outs) > 1 else 0)
                  and int(cet["fee_sats"]) == FEE
                  and int(cet["locktime"]) == locktime
                  and cet["oracle_set_id"] == td.oracle_set_id(anns)
                  and cet["adaptor_point"] == td.outcome_adaptor_point(
                      anns[tier], step=step, user_sats=user,
                      hp_sats=hp),
                  f"outputs={cet['outputs']} "
                  f"locktime={cet['locktime']}")
            return outs

        def settle(name, txid, vout, cet, expected_outs):
            v = verdict(cet["tx_hex"])
            check(f"{name}: threshold CET accepted by mempool",
                  v["allowed"], v.get("reject-reason", ""))
            cet_txid = node.cli("sendrawtransaction", cet["tx_hex"])
            node.mine(1, miner_addr)
            raw = node.rpc("getrawtransaction", cet_txid, "true")
            outs = [round(o["value"] * 1e8) for o in raw["vout"]]
            addrs = [o["scriptPubKey"].get("address")
                     for o in raw["vout"]]
            expected_addrs = ([user_addr] if len(outs) == 1
                              else [user_addr, hp_addr])
            check(f"{name}: confirmed spending exactly the funding "
                  f"output, outputs {expected_outs} "
                  f"(+ {FEE} fee = {TOTAL:,}), payout addresses "
                  "exact, funding UTXO gone",
                  outs == expected_outs
                  and sum(outs) + FEE == TOTAL
                  and [(i["txid"], i["vout"]) for i in raw["vin"]]
                  == [(txid, vout)]
                  and addrs == expected_addrs
                  and raw.get("confirmations", 0) >= 1
                  and node.cli("gettxout", txid, vout) in ("", "null"),
                  f"{outs} txid={cet_txid}")
            return cet_txid

        def refused(name, tx_hex, what):
            v = verdict(tx_hex)
            check(f"{name}: {what} rejected by consensus",
                  not v["allowed"], v.get("reject-reason", ""))

        # ---- Setup: all six vaults announced and funded while the
        # chain clock is still at creation, attestations collected
        # from named operators, CETs completed by Rust. Judging
        # happens at the two chain times below.
        normal_ids = [2, 3, 5, 6, 7]
        stress_ids = [1, 2, 4, 5, 6, 7]

        # 1. Stress 301, both tiers attest the tail.
        ev, anns, s301_txid, s301_vout = new_vault("stress-301")
        try:
            ev["stress"].participants[1].attestation_share(
                anns["stress"], step=301, user_sats=TOTAL, hp_sats=0,
                signer_ids=[1, 2, 3, 4, 5])
            below_refused = False
        except td.ThresholdDlcError:
            below_refused = True
        check("stress-301: 5 stress signers refused below the 6-of-7 "
              "threshold, nonce share unburned",
              below_refused and not ev["stress"].participants[1].burned)
        _, s301_normal_secret = attest(ev["normal"], normal_ids, 301)
        s301_shares, s301_secret = attest(ev["stress"], stress_ids, 301)
        try:
            td.aggregate_attestation(
                anns["stress"],
                {i: z for i, z in s301_shares.items() if i != 7},
                step=301, user_sats=TOTAL, hp_sats=0)
            agg_refused = False
        except td.ThresholdDlcError:
            agg_refused = True
        check("stress-301: aggregator refuses 5 of the 6 actual "
              "stress shares; each full aggregate verifies as its "
              "own tier's tail and not the other tier's",
              agg_refused
              and td.verify_attestation(anns["stress"], s301_secret,
                                        step=301, user_sats=TOTAL,
                                        hp_sats=0)
              and td.verify_attestation(anns["normal"],
                                        s301_normal_secret, step=301,
                                        user_sats=TOTAL, hp_sats=0)
              and not td.verify_attestation(anns["stress"],
                                            s301_normal_secret,
                                            step=301, user_sats=TOTAL,
                                            hp_sats=0))
        s301 = tier_cet("stress", s301_txid, s301_vout, 301, ev,
                        s301_secret)
        s301_outs = check_cet_shape("stress-301", s301, "stress", 301,
                                    anns)
        s301_normal = tier_cet("normal", s301_txid, s301_vout, 301, ev,
                               s301_normal_secret)
        check_cet_shape("stress-301", s301_normal, "normal", 301, anns)
        s301_cross = tier_cet("stress", s301_txid, s301_vout, 301, ev,
                              s301_normal_secret, raw=True)
        s301_dropped = tier_cet(
            "stress", s301_txid, s301_vout, 301, ev,
            dropped_share_secret(s301_shares, 7), raw=True)

        # 2. Stress 302, both tiers attest the tail.
        ev, anns, s302_txid, s302_vout = new_vault("stress-302")
        _, s302_normal_secret = attest(ev["normal"], normal_ids, 302)
        _, s302_secret = attest(ev["stress"], stress_ids, 302)
        s302 = tier_cet("stress", s302_txid, s302_vout, 302, ev,
                        s302_secret)
        s302_outs = check_cet_shape("stress-302", s302, "stress", 302,
                                    anns)
        s302_cross = tier_cet("stress", s302_txid, s302_vout, 302, ev,
                              s302_normal_secret, raw=True)

        # 3a. Boundary control: genuine stress step-0 secret.
        ev, anns, b0_txid, b0_vout = new_vault("boundary-floor")
        _, b0_secret = attest(ev["stress"], stress_ids, 0)
        check("boundary-floor: the step-0 aggregate verifies for "
              "step 0 and not for tail 301, identical payout or not",
              td.verify_attestation(anns["stress"], b0_secret, step=0,
                                    user_sats=TOTAL, hp_sats=0)
              and not td.verify_attestation(anns["stress"], b0_secret,
                                            step=301, user_sats=TOTAL,
                                            hp_sats=0))
        b0_on_tail = tier_cet("stress", b0_txid, b0_vout, 301, ev,
                              b0_secret, raw=True)
        b0 = tier_cet("stress", b0_txid, b0_vout, 0, ev, b0_secret)
        b0_outs = check_cet_shape("boundary-floor", b0, "stress", 0,
                                  anns)

        # 3b. Boundary control: genuine stress step-300 secret.
        ev, anns, b300_txid, b300_vout = new_vault("boundary-cap")
        _, b300_secret = attest(ev["stress"], stress_ids, 300)
        check("boundary-cap: the step-300 aggregate verifies for "
              "step 300 and not for tail 302, identical payout or not",
              td.verify_attestation(anns["stress"], b300_secret,
                                    step=300, user_sats=55_556,
                                    hp_sats=166_666)
              and not td.verify_attestation(anns["stress"], b300_secret,
                                            step=302, user_sats=55_556,
                                            hp_sats=166_666))
        b300_on_tail = tier_cet("stress", b300_txid, b300_vout, 302, ev,
                                b300_secret, raw=True)
        b300 = tier_cet("stress", b300_txid, b300_vout, 300, ev,
                        b300_secret)
        b300_outs = check_cet_shape("boundary-cap", b300, "stress", 300,
                                    anns)

        # 4. Normal 301 and 302, five normal operators each.
        ev, anns, n301_txid, n301_vout = new_vault("normal-301")
        n301_shares, n301_secret = attest(ev["normal"], normal_ids, 301)
        n301 = tier_cet("normal", n301_txid, n301_vout, 301, ev,
                        n301_secret)
        n301_outs = check_cet_shape("normal-301", n301, "normal", 301,
                                    anns)
        n301_dropped = tier_cet(
            "normal", n301_txid, n301_vout, 301, ev,
            dropped_share_secret(n301_shares, 7), raw=True)

        ev, anns, n302_txid, n302_vout = new_vault("normal-302")
        _, n302_secret = attest(ev["normal"], [1, 3, 4, 6, 7], 302)
        n302 = tier_cet("normal", n302_txid, n302_vout, 302, ev,
                        n302_secret)
        n302_outs = check_cet_shape("normal-302", n302, "normal", 302,
                                    anns)

        # ---- Inside the stress window: maturity + 30 min. Normal
        # tails are non-final; stress tails and boundary controls
        # are judged now.
        node.cli("setmocktime", maturity + 1_800)
        node.mine(11, miner_addr)
        refused("stress-301", s301_normal["tx_hex"],
                "real 5-of-7 normal tail CET inside the stress "
                "window (non-final)")
        refused("stress-301", s301_cross["tx_hex"],
                "stress tail adapted with the normal tier's secret")
        refused("stress-301", s301_dropped["tx_hex"],
                "stress tail adapted with only 5 of the 6 stress "
                "shares summed (below threshold)")
        settle("stress-301", s301_txid, s301_vout, s301, s301_outs)

        refused("stress-302", s302_cross["tx_hex"],
                "stress tail adapted with the normal tier's secret")
        settle("stress-302", s302_txid, s302_vout, s302, s302_outs)

        refused("boundary-floor", b0_on_tail["tx_hex"],
                "tail 301 adapted with the genuine 6-of-7 step-0 "
                "secret, identical outputs or not")
        settle("boundary-floor", b0_txid, b0_vout, b0, b0_outs)
        refused("boundary-cap", b300_on_tail["tx_hex"],
                "tail 302 adapted with the genuine 6-of-7 step-300 "
                "secret, identical outputs or not")
        settle("boundary-cap", b300_txid, b300_vout, b300, b300_outs)

        refused("normal-301", n301["tx_hex"],
                "5-of-7 normal tail before maturity + 3600 "
                "(non-final)")
        refused("normal-302", n302["tx_hex"],
                "5-of-7 normal tail before maturity + 3600 "
                "(non-final)")

        # ---- After the window: the normal tails settle.
        node.cli("setmocktime", maturity + 3_600 + 3_600)
        node.mine(11, miner_addr)
        refused("normal-301", n301_dropped["tx_hex"],
                "normal tail adapted with only 4 of the 5 normal "
                "shares summed (below threshold)")
        settle("normal-301", n301_txid, n301_vout, n301, n301_outs)
        settle("normal-302", n302_txid, n302_vout, n302, n302_outs)

        print(f"\nAll {len(CHECKS)}/{len(CHECKS)} checks passed. "
              "Both threshold tails spent in both tiers under real "
              "regtest consensus from actual 5-of-7 / 6-of-7 DKG "
              "shares; cross-tier, below-threshold and genuine "
              "boundary secrets do not open them. One process held "
              "the operators, so operator independence, transport, "
              "the price round, cohort tails and a real peg are "
              "not proved here.")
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
