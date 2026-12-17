#!/usr/bin/env python3
"""V1_RULER slice A9: actual threshold shares complete real CETs.

The earlier tier rehearsal (`rehearse_wp5.py` leg 1b) proved the
absolute-locktime priority window under consensus, but its tier
keys were test secrets held whole on the Rust side -- exactly what
Phase 2 says nobody ever holds. This rehearsal removes that
shortcut. Every tier key and every event nonce here comes from the
real DKGs in `prototype/oracle/threshold_dlc.py` / `frost.py`
(Joint-Feldman, 7 operators, normal 5-of-7 and stress 6-of-7, key
and fresh event-nonce DKG per tier); the Rust side
(`regtest_cet tier-cet-external`) receives only the four pinned
public points and, on stdin, the attestation secret aggregated
from actual per-operator shares -- a secret that is public by
design once revealed. No test tier secret exists anywhere in the
run, so a CET that confirms here confirms because a threshold of
share holders attested, not because a rehearsal key signed.

Legs, on a throwaway regtest node (real Bitcoin consensus rules,
mocktime clock; regtest coins, never mainnet):

1. Stress window, SATUSD, grid step 50 (0.75x, -25%): both tiers
   attest the same step for the same funding output -- five named
   normal operators and six named stress operators, per-share
   verified before aggregation. Below-threshold stress signing is
   refused before any nonce share burns. Inside the window
   (maturity + 30 min of chain time) consensus rejects the normal
   CET as non-final, rejects the stress CET raw-adapted with the
   *normal* tier's secret (cross-tier negative control, guard
   bypassed so consensus, not our code, refuses), and accepts and
   confirms the stress CET completed from the six stress shares.
2. Normal tier, SATEUR, grid step 120 (+10%), a fresh oracle set
   (fresh DKGs): after maturity + 3,600 s the CET completed from
   five normal shares is accepted and confirms. A second share
   from a burned signer is refused.

Non-circular checks: the confirming verifier is bitcoind itself;
payouts are recomputed here from the published terms formula
(round-half-up notional/price, integer cents) and only then
compared with the Rust grid row and the confirmed outputs; the
Rust adaptor point and oracle_set_id must equal the Python
threshold module's independently derived point and set id; the
Rust side additionally runs its secret-free presigned-grid and
completed-CET gates before emitting any hex.

Honest limits, stated not hidden: one process holds all seven
operators' shares (`TierEvent`); per-operator transport is slice
A7/A14 territory and is not re-proved here, so this proves the
cryptography-to-consensus path, not operator independence.
Announcements are made before funding; grids are pre-signed once
the funding outpoint is known, as in the earlier rehearsal, so
pre-broadcast setup exchange is not proved here (that is the
setup/PSBT slices). Party keys are the prototype test keys, the
clock is mocktime, and the priority window remains a window, not
absolute 6-of-7 L1 enforcement (post-v1.0 limit in V1_RULER.md).
The stress step is chosen, not measured from a live feed: wiring
a signed v2 price round to the step is slice A10.

Usage: python3 prototype/regtest/rehearse_threshold_cet.py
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
    out = run([CARGO, "run", "--quiet", "--example", "regtest_cet",
               "--", *[str(a) for a in args]],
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


def expected_payout(info, step):
    """Independent recomputation from the published formula:
    grid price = P0 * (5000 + 50*step) bps rounded to the nearest
    cent; user = round-half-up(notional * 1e8 / price), clamped to
    the vault total; HP keeps the rest. Exact fractions, no floats,
    nothing read from the Rust grid row."""
    bps = 5_000 + 50 * step
    price = int(Fraction(int(info["p0_cents"]) * bps, 10_000)
                + Fraction(1, 2))
    user = int(Fraction(int(info["mint_cents"]) * 100_000_000, price)
               + Fraction(1, 2))
    user = min(user, int(info["total_sats"]))
    return price, user, int(info["total_sats"]) - user


def attest(event, signer_ids, step, user_sats, hp_sats):
    """One share per named operator, each verified against the DKG
    verification shares inside aggregate_attestation."""
    shares = {
        i: event.participants[i].attestation_share(
            event.announcement, step=step, user_sats=user_sats,
            hp_sats=hp_sats, signer_ids=signer_ids)
        for i in signer_ids
    }
    return td.aggregate_attestation(
        event.announcement, shares, step=step, user_sats=user_sats,
        hp_sats=hp_sats, verification_shares=event.verification_shares())


def tier_cet(currency, tier, txid, vout, step, events, secret_hex,
             raw=False):
    anns = {t: ev.announcement for t, ev in events.items()}
    args = ["tier-cet-external", currency, tier, txid, vout, step, FEE,
            anns[tier]["event_id"], anns[tier]["announced_at"],
            anns["normal"]["oracle_pubkey"], anns["normal"]["nonce_pubkey"],
            anns["stress"]["oracle_pubkey"], anns["stress"]["nonce_pubkey"]]
    if raw:
        args.append("raw-adapt")
    return cargo_example(*args, stdin=secret_hex + "\n")


def main():
    keep = "--keep-datadir" in sys.argv
    datadir = tempfile.mkdtemp(prefix="sfd-a9-regtest-")
    # A free RPC port of our own: parallel rehearsals on one machine
    # must not collide on the regtest default.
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
        # Generous: a shared, throttled machine can take well over
        # the earlier rehearsal's 20 s just to start the node.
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
        print(f"node: {version} (regtest, mocktime)")

        usd = cargo_example("terms-info", "usd", 50)
        created, maturity = int(usd["created_at"]), int(usd["maturity"])
        node.cli("setmocktime", created)
        node.cli("createwallet", "miner")
        miner_addr = node.cli("getnewaddress", wallet="miner")
        node.mine(101, miner_addr)

        def fund(currency, total_sats):
            info = cargo_example("address", currency)
            check(f"{currency} total is {total_sats} sats",
                  int(info["total_sats"]) == total_sats,
                  info["total_sats"])
            txid = node.cli("sendtoaddress", info["address"],
                            f"{total_sats / 1e8:.8f}", wallet="miner")
            node.mine(1, miner_addr)
            raw = node.rpc("getrawtransaction", txid, "true")
            vout = next(i for i, o in enumerate(raw["vout"])
                        if o["scriptPubKey"].get("address")
                        == info["address"])
            return txid, vout

        def verdict(tx_hex):
            return node.rpc("testmempoolaccept",
                            json.dumps([tx_hex]))[0]

        # --- Leg 1: stress window from real shares (SATUSD, -25%) --
        step = 50
        price, user, hp = expected_payout(usd, step)
        check("independent step-50 payout is 148,148 / 74,074 at "
              "6,750,000 cents and equals the Rust grid row",
              (price, user, hp) == (6_750_000, 148_148, 74_074)
              and int(usd["price_cents"]) == price
              and int(usd["user_sats"]) == user
              and int(usd["hp_sats"]) == hp,
              f"price={price} user={user} hp={hp}")
        # DKGs and announcements BEFORE funding: the pinned points
        # exist before any coin moves.
        events = td.make_oracle_set(
            event_id="sfd-a9-stress-window", vault_id_hex=usd["vault_id"],
            currency="USD", maturity=maturity, now=created)
        anns = {t: ev.announcement for t, ev in events.items()}
        check("oracle set valid: 5-of-7 normal, 6-of-7 stress, four "
              "distinct DKG points",
              td.verify_oracle_set(anns) == []
              and anns["normal"]["threshold"] == 5
              and anns["stress"]["threshold"] == 6)
        txid, vout = fund("usd", 222_222)

        # Five stress operators are not a stress quorum, and the
        # refusal must come before any nonce share burns.
        try:
            events["stress"].participants[1].attestation_share(
                anns["stress"], step=step, user_sats=user, hp_sats=hp,
                signer_ids=[1, 2, 3, 4, 5])
            refused = False
        except td.ThresholdDlcError:
            refused = True
        check("5 stress signers refused below the 6-of-7 threshold, "
              "nonce share unburned",
              refused and not events["stress"].participants[1].burned)

        normal_ids = [2, 3, 5, 6, 7]
        stress_ids = [1, 2, 4, 5, 6, 7]
        normal_secret = attest(events["normal"], normal_ids, step,
                               user, hp)
        stress_secret = attest(events["stress"], stress_ids, step,
                               user, hp)
        check("both aggregates verify as their own tier's attestation "
              "and not the other tier's",
              td.verify_attestation(anns["normal"], normal_secret,
                                    step=step, user_sats=user,
                                    hp_sats=hp)
              and td.verify_attestation(anns["stress"], stress_secret,
                                        step=step, user_sats=user,
                                        hp_sats=hp)
              and not td.verify_attestation(anns["stress"],
                                            normal_secret, step=step,
                                            user_sats=user, hp_sats=hp))

        normal = tier_cet("usd", "normal", txid, vout, step, events,
                          normal_secret)
        stress = tier_cet("usd", "stress", txid, vout, step, events,
                          stress_secret)
        check("Rust oracle_set_id equals the Python threshold set id",
              normal["oracle_set_id"] == stress["oracle_set_id"]
              == td.oracle_set_id(anns), normal["oracle_set_id"][:16])
        check("Rust adaptor points equal the Python-derived tier "
              "points for this step",
              normal["adaptor_point"] == td.outcome_adaptor_point(
                  anns["normal"], step=step, user_sats=user, hp_sats=hp)
              and stress["adaptor_point"] == td.outcome_adaptor_point(
                  anns["stress"], step=step, user_sats=user, hp_sats=hp))
        check("stress locktime is maturity, normal is maturity + 3600",
              int(stress["locktime"]) == maturity
              and int(normal["locktime"]) == maturity + 3_600,
              f"stress={stress['locktime']} normal={normal['locktime']}")

        # Cross-tier negative control: the stress CET raw-adapted
        # with the normal tier's real secret, our guard bypassed.
        cross = tier_cet("usd", "stress", txid, vout, step, events,
                         normal_secret, raw=True)


        # Second vault set up while the chain clock is still at
        # creation: fresh DKGs, announcement before funding, five
        # normal shares. Its CET is judged after the window below.
        e_step = 120
        eur = cargo_example("terms-info", "eur", e_step)
        e_price, e_user, e_hp = expected_payout(eur, e_step)
        check("independent EUR step-120 payout equals the Rust grid row",
              int(eur["price_cents"]) == e_price
              and int(eur["user_sats"]) == e_user
              and int(eur["hp_sats"]) == e_hp
              and e_user + e_hp == int(eur["total_sats"]),
              f"price={e_price} user={e_user} hp={e_hp}")
        e_events = td.make_oracle_set(
            event_id="sfd-a9-normal-after-window",
            vault_id_hex=eur["vault_id"], currency="EUR",
            maturity=maturity, now=created)
        e_anns = {t: ev.announcement for t, ev in e_events.items()}
        check("fresh EUR oracle set valid, distinct vault",
              td.verify_oracle_set(e_anns) == []
              and eur["vault_id"] != usd["vault_id"])
        e_txid, e_vout = fund("eur", int(eur["total_sats"]))
        e_ids = [1, 3, 4, 6, 7]
        e_secret = attest(e_events["normal"], e_ids, e_step, e_user, e_hp)
        try:
            e_events["normal"].participants[1].attestation_share(
                e_anns["normal"], step=e_step + 1, user_sats=e_user,
                hp_sats=e_hp, signer_ids=e_ids)
            refused = False
        except td.ThresholdDlcError:
            refused = True
        check("burned normal signer refuses a second share", refused)
        e_normal = tier_cet("eur", "normal", e_txid, e_vout, e_step,
                            e_events, e_secret)
        check("EUR Rust set id and adaptor point equal Python's",
              e_normal["oracle_set_id"] == td.oracle_set_id(e_anns)
              and e_normal["adaptor_point"] == td.outcome_adaptor_point(
                  e_anns["normal"], step=e_step, user_sats=e_user,
                  hp_sats=e_hp))

        node.cli("setmocktime", maturity + 1_800)
        node.mine(11, miner_addr)
        v = verdict(normal["tx_hex"])
        check("real 5-of-7 normal CET is non-final inside the stress "
              "window (consensus)",
              not v["allowed"], v.get("reject-reason", ""))
        v = verdict(cross["tx_hex"])
        check("stress CET adapted with the normal tier's secret "
              "rejected by consensus",
              not v["allowed"], v.get("reject-reason", ""))
        v = verdict(stress["tx_hex"])
        check("real 6-of-7 stress CET accepted inside its window",
              v["allowed"], v.get("reject-reason", ""))
        stress_txid = node.cli("sendrawtransaction", stress["tx_hex"])
        node.mine(1, miner_addr)
        raw = node.rpc("getrawtransaction", stress_txid, "true")
        outs = [round(o["value"] * 1e8) for o in raw["vout"]]
        check("stress CET confirmed paying 148,148 / 74,074 - 200 fee",
              outs == [user, hp - FEE]
              and raw.get("confirmations", 0) >= 1,
              f"{outs} txid={stress_txid}")
        check("stress CET spends exactly the funding output",
              [(i["txid"], i["vout"]) for i in raw["vin"]]
              == [(txid, vout)])

        # --- Leg 2: normal tier confirms after the window (SATEUR) -
        # Still inside the window on chain time: non-final first.
        v = verdict(e_normal["tx_hex"])
        check("normal EUR CET non-final before maturity + 3600",
              not v["allowed"], v.get("reject-reason", ""))
        node.cli("setmocktime", maturity + 3_600 + 3_600)
        node.mine(11, miner_addr)
        v = verdict(e_normal["tx_hex"])
        check("real 5-of-7 normal CET accepted after the window",
              v["allowed"], v.get("reject-reason", ""))
        normal_txid = node.cli("sendrawtransaction", e_normal["tx_hex"])
        node.mine(1, miner_addr)
        raw = node.rpc("getrawtransaction", normal_txid, "true")
        outs = [round(o["value"] * 1e8) for o in raw["vout"]]
        check("normal CET confirmed paying the independent payout "
              "minus the 200-sat fee from the HP share",
              outs == [e_user, e_hp - FEE]
              and raw.get("confirmations", 0) >= 1,
              f"{outs} txid={normal_txid}")

        print(f"\nAll {len(CHECKS)} checks passed. Actual 5-of-7 and "
              "6-of-7 DKG shares completed both tier CETs under real "
              "regtest consensus; one process held the operators, "
              "so operator independence is not proved here.")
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
