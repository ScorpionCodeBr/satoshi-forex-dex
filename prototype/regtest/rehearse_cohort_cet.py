#!/usr/bin/env python3
"""V1_RULER slice A15 sub-item (2): a cohort CET spends on chain,
completed from actual threshold shares.

The A9 rehearsal (`rehearse_threshold_cet.py`) proved per-vault
tier CETs from real 5-of-7 / 6-of-7 shares. This is the cohort
twin, and it exists because the cohort claim is different: one
vault-agnostic announcement pair per (currency, maturity), no
vault id anywhere in what the oracle signs, one revealed bucket
secret per tier, and a 1.5x vault whose cushion buckets below the
2x floor have never spent under consensus. Every tier key and
cohort nonce here comes from the real DKGs in
`prototype/oracle/threshold_cohort.py` (Joint-Feldman, 7
operators, normal 5-of-7 and stress 6-of-7); the Rust side
(`regtest_cet cohort-cet-external`) receives only the four pinned
public points and, on stdin, the bucket secret aggregated from
actual per-operator shares -- public by design once revealed. No
tier secret exists whole anywhere in the run.

Legs, on a throwaway regtest node (real Bitcoin consensus rules;
regtest coins, never mainnet, no token, no deploy). The clock is
regtest mocktime, an emulated clock: no real time elapses, and
"inside the stress window" means chain median time set there,
never a claim that days passed.

1. Cushion, USD 1.5x, bucket 3000 (representative 3,156,964
   cents, about 0.351x the 9,000,000-cent entry): below the 2x
   floor -- where a 2x vault now holds the clamped tail CET of
   the full 5,501-bucket table (DECISIONS 38; this docstring
   predated the tails and once said no 2x CET existed here) --
   and inside the
   1.5x band [P0/3, 2.0x]. Both tiers of the USD cohort attest
   bucket 3000 -- five named normal operators, six named stress
   operators, every share verified before aggregation. Inside
   the stress window (maturity + 30 min of chain time) consensus
   rejects the normal CET as non-final and accepts and confirms
   the stress CET completed from the six stress shares. This is
   the consensus proof of the new band: cushion money actually
   moves, split by the cushion row, not by a clamped tail.
2. Common bucket, EUR 2x, bucket 3150 (6,670,815 cents, about
   0.800x entry), a fresh cohort with fresh DKGs: the EUR stress
   tier attests the neighbouring bucket 3151 purely to build the
   negative control -- the bucket-3150 stress CET raw-adapted
   with the 3151 secret, our guard bypassed, must be rejected by
   consensus itself. That divergent stress attestation is a
   control construction, stated plainly: its own 3151 CET would
   have been valid in the window and is deliberately not
   broadcast, so the leg isolates witness binding, then the
   normal CET from five normal shares confirms after
   maturity + 3,600 s.

Negative controls, with the layer that refuses each one named,
never dressed up as consensus where a gate did the work:
consensus (bitcoind testmempoolaccept) refuses the non-final
normal CETs inside the window and the neighbour-secret witness;
the Python reveal gate (`verify_cohort_reveal`) refuses the EUR
cohort's reveal against the pinned USD announcements; the share
layer refuses five stress signers before any nonce share burns
and refuses to aggregate four normal shares.

Schedule is DECISIONS.md section 33, checked not assumed:
maturity at 00:00 UTC, both tiers announced 9 days ahead (at
least the decided 8), FROST-signed announcements verified
against the pinned tier keys, `cohort_set_id` pinned before
funding and required to equal the Rust side's independently
hashed id. Vaults are created exactly one week before maturity
(the Rust cohort terms) and funded at that chain time, after the
announcements exist.

Non-circular checks: the confirming verifier is bitcoind itself;
both CET plans are re-derived here from the published grid
(50 bp geometric buckets, midpoint representative, round-half-up
notional/price, exact integers -- nothing imported from the plan
code under test) and only then compared with the Rust rows and
the confirmed outputs; outputs plus the effective fee must equal
the funding value read back from the chain; the Rust adaptor
points must equal the Python threshold module's bucket points;
the Rust side additionally runs its secret-free presigned-setup
and completed-CET gates before emitting any hex.

Honest limits, stated not hidden: one process holds all seven
operators' shares, so this proves the cryptography-to-consensus
path, not operator independence (per-operator transport is its
own A15 sub-item). Party keys are the prototype test keys, both
vaults share them and therefore one funding address, grids are
pre-signed once the funding outpoint is known as in the earlier
rehearsals, the buckets are chosen, not measured from a live
feed, and the priority window remains a window, not absolute
6-of-7 L1 enforcement. Privacy, precisely: the oracle tiers
learn no vault id, entry price, notional or party and cannot
single one vault out; funding amounts and timing stay public on
chain. That is non-singling-out by the oracle, not anonymity.

Usage: python3 prototype/regtest/rehearse_cohort_cet.py
       [--keep-datadir]
Needs bitcoind/bitcoin-cli (PATH, ~/.local/bin or the workspace
toolchain) and cargo; it says what is missing rather than
passing quietly. Each cohort-cet-external call pre-signs both
full tier grids through the real two-party sessions, so a run
takes minutes, not seconds. Exit code 0 only if every check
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
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
PROTOTYPE = os.path.dirname(HERE)
ROOT = os.path.dirname(PROTOTYPE)
sys.path.insert(0, ROOT)

from prototype.oracle import threshold_cohort as tc  # noqa: E402

CHECKS = []
FEE = 200
DAY = 86_400
MATURITY = 1_799_971_200          # 2027-01-15 00:00 UTC
ANNOUNCED = MATURITY - 9 * DAY    # decided lead is at least 8 days
CREATED = MATURITY - 7 * DAY      # weekly vault cycle
# Prototype terms, pinned here so the Rust rows are judged against
# this script's numbers, not their own: (P0 cents, mint cents,
# HP lock multiple of C, floor divisor).
CLASSES = {"2x": (1, 2), "1.5x": (2, 3)}
PROTOTYPE_TERMS = {"usd": (9_000_000, 10_000),
                   "eur": (8_333_333, 10_000)}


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
        # Never echo stdin: it may carry the bucket secret.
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


def sats(value):
    exact = Decimal(str(value)) * 100_000_000
    assert exact == exact.to_integral_value(), value
    return int(exact)


def independent_plan(currency, leverage_class):
    """The whole CET plan re-derived from the published grid,
    exact integers throughout, importing no plan code: bucket k
    covers [(201/200)^k, (201/200)^(k+1)) cents and settles at
    its midpoint representative (401/400 of the lower boundary,
    round-half-up); every bucket of the pinned table 0..5500 is
    pre-signed since the cohort-tail council, the band
    [P0/divisor, 2*P0] at its representatives and the tails
    clamped (whole total below, cap split above 2*P0); the user
    share is round-half-up notional/price clamped to the class
    total (C = floor(M*1e8/P0), HP the class multiple of C) and
    the HP keeps the rest."""
    p0, mint = PROTOTYPE_TERMS[currency]
    hp_multiple, divisor = CLASSES[leverage_class]
    collateral = mint * 100_000_000 // p0
    total = collateral * (1 + hp_multiple)
    rows = {}
    num = den = 1                     # (201/200)^k, unreduced
    for bucket in range(5_501):
        # round-half-up(num/den * 401/400)
        rep = max(1, (2 * num * 401 + den * 400) // (2 * den * 400))
        notional = mint * 100_000_000
        price = min(rep, 2 * p0)   # cap clamp; floor clamps by total
        user = min((2 * notional + price) // (2 * price), total)
        rows[bucket] = (rep, user, total - user)
        num *= 201
        den *= 200
    return collateral, total, rows


def attest(event, signer_ids, bucket):
    """One share per named operator, each verified against the DKG
    verification shares inside aggregate_attestation."""
    shares = {
        i: event.participants[i].cohort_share(
            event.announcement, bucket=bucket, signer_ids=signer_ids)
        for i in signer_ids
    }
    secret = tc.aggregate_attestation(
        event.announcement, shares, bucket=bucket,
        verification_shares=event.verification_shares())
    return shares, secret


def cohort_cet(currency, leverage_class, tier, txid, vout, bucket,
               anns, secret_hex, raw=False):
    args = ["cohort-cet-external", currency, leverage_class, tier,
            MATURITY, txid, vout, bucket, FEE,
            anns["normal"]["announced_at"],
            anns["stress"]["announced_at"],
            anns["normal"]["oracle_pubkey"],
            anns["normal"]["nonce_pubkey"],
            anns["stress"]["oracle_pubkey"],
            anns["stress"]["nonce_pubkey"]]
    if raw:
        args.append("raw-adapt")
    return cargo_example(*args, stdin=secret_hex + "\n")


def main():
    started = time.time()
    keep = "--keep-datadir" in sys.argv
    datadir = tempfile.mkdtemp(prefix="sfd-a15-cohort-regtest-")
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
        usd_c, usd_total, usd_plan = independent_plan("usd", "1.5x")
        _, _, usd_2x = independent_plan("usd", "2x")
        eur_c, eur_total, eur_plan = independent_plan("eur", "2x")
        cushion, common = 3_000, 3_150
        u_price, u_user, u_hp = usd_plan[cushion]
        e_price, e_user, e_hp = eur_plan[common]
        check("independent USD 1.5x plan: 5,501 CETs, the whole "
              "table, total 333,333 sats; bucket 3000 is a cushion "
              "row the 2x plan only clamps",
              len(usd_plan) == 5_501 and min(usd_plan) == 0
              and max(usd_plan) == 5_500 and usd_total == 333_333
              and usd_c == 111_111 and usd_2x[cushion][1] == 222_222
              and 2 * u_price < 9_000_000 <= 3 * u_price
              and (u_price, u_user, u_hp)
              == (3_156_964, 316_760, 16_573),
              f"price={u_price} user={u_user} hp={u_hp} "
              f"2x={len(usd_2x)} CETs {min(usd_2x)}-{max(usd_2x)}")
        check("independent EUR 2x plan: 5,501 CETs, the whole "
              "table, total 240,000 sats, bucket 3150 common",
              len(eur_plan) == 5_501 and min(eur_plan) == 0
              and max(eur_plan) == 5_500 and eur_total == 240_000
              and eur_c == 120_000
              and (e_price, e_user, e_hp)
              == (6_670_815, 149_907, 90_093),
              f"price={e_price} user={e_user} hp={e_hp}")
        # Both rows pay the HP well over fee plus P2TR dust (330),
        # so the agreed fee is the effective fee and no output is
        # dropped; asserted, not assumed, before outputs are judged.
        check("both rows clear fee + dust, so effective fee is the "
              "agreed 200 sats and both outputs exist",
              u_hp >= FEE + 330 and e_hp >= FEE + 330)

        usd = cargo_example("cohort-info", "usd", "1.5x", MATURITY,
                            cushion)
        eur = cargo_example("cohort-info", "eur", "2x", MATURITY,
                            common)
        check("Rust cohort-info equals the independent plans and "
              "terms (created one week before maturity)",
              int(usd["plan_cets"]) == 5_501
              and int(usd["first_bucket"]) == 0
              and int(usd["last_bucket"]) == 5_500
              and int(usd["total_sats"]) == usd_total
              and int(usd["collateral_sats"]) == usd_c
              and int(usd["p0_cents"]) == 9_000_000
              and (int(usd["price_cents"]), int(usd["user_sats"]),
                   int(usd["hp_sats"])) == (u_price, u_user, u_hp)
              and int(eur["plan_cets"]) == 5_501
              and int(eur["first_bucket"]) == 0
              and int(eur["last_bucket"]) == 5_500
              and int(eur["total_sats"]) == eur_total
              and int(eur["p0_cents"]) == 8_333_333
              and (int(eur["price_cents"]), int(eur["user_sats"]),
                   int(eur["hp_sats"])) == (e_price, e_user, e_hp)
              and int(usd["created_at"]) == int(eur["created_at"])
              == CREATED and int(usd["maturity"]) == MATURITY)

        # --- DKGs and signed announcements BEFORE funding ----------
        cohorts = {}
        for currency in ("USD", "EUR"):
            events = tc.make_cohort_set(currency=currency,
                                        maturity=MATURITY,
                                        now=ANNOUNCED)
            anns = {t: e.announcement for t, e in events.items()}
            pinned = {t: anns[t]["oracle_pubkey"] for t in anns}
            signed = {t: tc.sign_announcement(
                          events[t],
                          list(range(1, anns[t]["threshold"] + 1)))
                      for t in anns}
            cohorts[currency] = (events, anns)
            check(f"{currency} cohort announced 9 days ahead of a "
                  "00:00 UTC maturity, 5-of-7 / 6-of-7, four "
                  "distinct DKG points, no vault named, FROST "
                  "signatures verify under the pinned tier keys",
                  tc.verify_cohort_set(anns) == []
                  and tc.verify_signed_cohort_set(signed, pinned) == []
                  and MATURITY % DAY == 0
                  and MATURITY - ANNOUNCED >= 8 * DAY
                  and anns["normal"]["threshold"] == 5
                  and anns["stress"]["threshold"] == 6
                  and all("vault_id" not in a for a in anns.values())
                  and anns["normal"]["event_id"]
                  == f"sfd-cohort-{currency}-{MATURITY}",
                  f"cohort_set_id={tc.cohort_set_id(anns)[:16]}...")
        usd_events, usd_anns = cohorts["USD"]
        eur_events, eur_anns = cohorts["EUR"]
        check("the two cohorts pin different set ids",
              tc.cohort_set_id(usd_anns) != tc.cohort_set_id(eur_anns))

        node.cli("setmocktime", ANNOUNCED)
        node.cli("createwallet", "miner")
        miner_addr = node.cli("getnewaddress", wallet="miner")
        node.mine(101, miner_addr)
        node.cli("setmocktime", CREATED)

        def fund(info, total_sats):
            txid = node.cli("sendtoaddress", info["address"],
                            f"{total_sats / 1e8:.8f}", wallet="miner")
            node.mine(1, miner_addr)
            raw = node.rpc("getrawtransaction", txid, "true")
            vout = next(i for i, o in enumerate(raw["vout"])
                        if o["scriptPubKey"].get("address")
                        == info["address"])
            utxo = node.rpc("gettxout", txid, vout)
            check(f"funding UTXO on chain is exactly {total_sats} "
                  "sats at the cohort funding address",
                  sats(utxo["value"]) == total_sats
                  and utxo["scriptPubKey"].get("address")
                  == info["address"], f"{txid}:{vout}")
            return txid, vout

        def verdict(tx_hex):
            return node.rpc("testmempoolaccept",
                            json.dumps([tx_hex]))[0]

        u_txid, u_vout = fund(usd, usd_total)
        e_txid, e_vout = fund(eur, eur_total)

        # --- Below threshold, nothing aggregates (share layer) -----
        try:
            usd_events["stress"].participants[1].cohort_share(
                usd_anns["stress"], bucket=cushion,
                signer_ids=[1, 2, 3, 4, 5])
            refused = False
        except tc.ThresholdCohortError:
            refused = True
        check("5 stress signers refused below the 6-of-7 threshold "
              "before the burn (share layer, not consensus)",
              refused
              and not usd_events["stress"].participants[1].burned)

        # --- Real shares: USD both tiers at 3000, EUR normal at
        # 3150 and EUR stress at the neighbour 3151 (control) -------
        _, u_normal_secret = attest(usd_events["normal"],
                                    [2, 3, 5, 6, 7], cushion)
        _, u_stress_secret = attest(usd_events["stress"],
                                    [1, 2, 4, 5, 6, 7], cushion)
        e_shares, e_normal_secret = attest(eur_events["normal"],
                                           [1, 3, 4, 6, 7], common)
        _, e_neighbour_secret = attest(eur_events["stress"],
                                       [1, 2, 3, 5, 6, 7], common + 1)
        try:
            tc.aggregate_attestation(
                eur_anns["normal"],
                {i: e_shares[i] for i in list(e_shares)[:4]},
                bucket=common)
            refused = False
        except tc.ThresholdCohortError:
            refused = True
        check("four normal shares do not aggregate below the 5-of-7 "
              "threshold (share layer)", refused)
        check("each aggregate verifies as its own tier and bucket "
              "only -- not the other tier, not the neighbour bucket",
              tc.verify_attestation(usd_anns["normal"],
                                    u_normal_secret, bucket=cushion)
              and tc.verify_attestation(usd_anns["stress"],
                                        u_stress_secret, bucket=cushion)
              and not tc.verify_attestation(usd_anns["stress"],
                                            u_normal_secret,
                                            bucket=cushion)
              and not tc.verify_attestation(usd_anns["stress"],
                                            u_stress_secret,
                                            bucket=cushion + 1)
              and tc.verify_attestation(eur_anns["stress"],
                                        e_neighbour_secret,
                                        bucket=common + 1)
              and not tc.verify_attestation(eur_anns["stress"],
                                            e_neighbour_secret,
                                            bucket=common))
        u_reveal = tc.make_reveal(usd_anns, "stress", cushion,
                                  u_stress_secret)
        e_reveal = tc.make_reveal(eur_anns, "normal", common,
                                  e_normal_secret)
        check("wire reveals verify against their pinned cohort; the "
              "EUR reveal against the pinned USD cohort is refused "
              "(reveal gate, not consensus)",
              tc.verify_cohort_reveal(u_reveal, usd_anns) == []
              and tc.verify_cohort_reveal(e_reveal, eur_anns) == []
              and tc.verify_cohort_reveal(e_reveal, usd_anns) != [],
              "; ".join(tc.verify_cohort_reveal(e_reveal,
                                                usd_anns))[:120])

        # --- Rust: both full grids pre-signed per call, secret-free
        # gates inside, one bucket completed from the shares --------
        print("pre-signing cohort grids in Rust (minutes, by "
              "design: both full tier grids per call)...", flush=True)
        u_normal = cohort_cet("usd", "1.5x", "normal", u_txid, u_vout,
                              cushion, usd_anns, u_normal_secret)
        u_stress = cohort_cet("usd", "1.5x", "stress", u_txid, u_vout,
                              cushion, usd_anns, u_stress_secret)
        e_normal = cohort_cet("eur", "2x", "normal", e_txid, e_vout,
                              common, eur_anns, e_normal_secret)
        # Neighbour control: bucket-3150 stress CET raw-adapted with
        # the real 3151 threshold secret, the Rust guard bypassed so
        # consensus itself must refuse the witness.
        e_neighbour = cohort_cet("eur", "2x", "stress", e_txid,
                                 e_vout, common, eur_anns,
                                 e_neighbour_secret, raw=True)
        check("Rust cohort_set_id and event id equal the pinned "
              "Python cohort, both currencies",
              u_normal["cohort_set_id"] == u_stress["cohort_set_id"]
              == tc.cohort_set_id(usd_anns)
              and e_normal["cohort_set_id"]
              == tc.cohort_set_id(eur_anns)
              and u_stress["event_id"]
              == f"sfd-cohort-USD-{MATURITY}"
              and e_normal["event_id"]
              == f"sfd-cohort-EUR-{MATURITY}")
        check("Rust adaptor points equal the Python bucket points",
              u_normal["adaptor_point"] == tc.bucket_adaptor_point(
                  usd_anns["normal"], cushion)
              and u_stress["adaptor_point"] == tc.bucket_adaptor_point(
                  usd_anns["stress"], cushion)
              and e_normal["adaptor_point"] == tc.bucket_adaptor_point(
                  eur_anns["normal"], common))
        check("stress locktime is maturity, normal is maturity + "
              "3600, refund maturity + 1 day",
              int(u_stress["locktime"]) == MATURITY
              and int(u_normal["locktime"])
              == int(e_normal["locktime"]) == MATURITY + 3_600
              and int(u_stress["refund_locktime"]) == MATURITY + DAY)
        check("emitted rows are the independent rows, fee from the "
              "HP share only",
              int(u_stress["plan_cets"]) == 5_501
              and int(e_normal["plan_cets"]) == 5_501
              and (int(u_stress["user_output_sats"]),
                   int(u_stress["hp_output_sats"]),
                   int(u_stress["fee_sats"]))
              == (u_user, u_hp - FEE, FEE)
              and (int(e_normal["user_output_sats"]),
                   int(e_normal["hp_output_sats"]),
                   int(e_normal["fee_sats"]))
              == (e_user, e_hp - FEE, FEE))

        payout = {party: cargo_example("payout-address",
                                       party)["address"]
                  for party in ("user", "hp")}

        def confirmed(tx_hex, funding, total, user, hp, locktime,
                      label):
            txid = node.cli("sendrawtransaction", tx_hex)
            node.mine(1, miner_addr)
            raw = node.rpc("getrawtransaction", txid, "true")
            outs = [sats(o["value"]) for o in raw["vout"]]
            addrs = [o["scriptPubKey"].get("address")
                     for o in raw["vout"]]
            check(f"{label} confirmed paying the independent row "
                  f"{user} / {hp} - {FEE} fee to the user and HP "
                  "payout addresses",
                  outs == [user, hp - FEE]
                  and addrs == [payout["user"], payout["hp"]]
                  and raw.get("confirmations", 0) >= 1
                  and raw["locktime"] == locktime,
                  f"{outs} confirmations="
                  f"{raw.get('confirmations')} txid={txid}")
            check(f"{label} spends exactly its funding output and "
                  "conserves: outputs + effective fee == funding",
                  [(i["txid"], i["vout"]) for i in raw["vin"]]
                  == [funding]
                  and sum(outs) + FEE == total
                  and total - sum(outs) == FEE)
            return txid

        # --- Leg 1: the cushion spends inside the stress window ---
        node.cli("setmocktime", MATURITY + 1_800)
        node.mine(11, miner_addr)
        for label, tx in (("USD cushion normal", u_normal),
                          ("EUR normal", e_normal)):
            v = verdict(tx["tx_hex"])
            check(f"real 5-of-7 {label} CET is non-final inside the "
                  "stress window (consensus)",
                  not v["allowed"], v.get("reject-reason", ""))
        v = verdict(e_neighbour["tx_hex"])
        check("bucket-3150 stress CET adapted with the real "
              "neighbour-bucket 3151 threshold secret rejected "
              "(consensus, guard bypassed)",
              not v["allowed"], v.get("reject-reason", ""))
        v = verdict(u_stress["tx_hex"])
        check("real 6-of-7 cushion stress CET accepted inside its "
              "window (consensus)",
              v["allowed"], v.get("reject-reason", ""))
        confirmed(u_stress["tx_hex"], (u_txid, u_vout), usd_total,
                  u_user, u_hp, MATURITY,
                  "USD 1.5x cushion bucket-3000 stress CET")

        # --- Leg 2: normal confirms after the window ---------------
        node.cli("setmocktime", MATURITY + 3_600 + 3_600)
        node.mine(11, miner_addr)
        v = verdict(e_normal["tx_hex"])
        check("real 5-of-7 EUR normal CET accepted after the window "
              "(consensus)", v["allowed"], v.get("reject-reason", ""))
        confirmed(e_normal["tx_hex"], (e_txid, e_vout), eur_total,
                  e_user, e_hp, MATURITY + 3_600,
                  "EUR 2x bucket-3150 normal CET")

        print(f"\nAll {len(CHECKS)} checks passed in "
              f"{time.time() - started:.0f} s. Actual 5-of-7 and "
              "6-of-7 cohort DKG shares completed a 1.5x cushion "
              "CET and a 2x common-bucket CET under real regtest "
              "consensus on an emulated mocktime clock; one process "
              "held the operators, so operator independence is not "
              "proved here.")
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
