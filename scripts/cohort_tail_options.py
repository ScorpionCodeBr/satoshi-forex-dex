# Cohort tail options, counted exactly (docs/cohort-tail-council.md).
#
# The defect: a cohort vault pre-signs only the buckets whose
# representative lies in its class band, so an attested bucket
# outside the band completes nothing and the refund returns each
# side its own collateral -- a cliff of about half the vault at
# the floor edge, and a bribe worth the whole counterparty share.
# This script counts every candidate shape on the real grid
# (prototype/oracle/cohort_attestation.py, exact rationals) and
# prices it with the measured per-CET costs of
# prototype/sfd-vault/examples/cohort_tail_bench.rs (release,
# process CPU on the shared reference machine, 2026-12-17:
# 3.489-3.500 ms/CET two-party MuSig2 pre-signing including
# aggregation, 0.324-0.347 ms/CET receiving gate; the constants
# below are the worse end of each pair, and wall clock on an
# unloaded core is a different, smaller number).
#
# Counts are per tier unless said; a vault has two tiers and one
# refund. Storage is the real SFDC encoding: 69 bytes per CET
# record (4 bucket + 65 adaptor signature) plus 202 bytes of
# header, parameters and refund signature (38,566 bytes measured
# for 556 CETs). Wire per party is 66 bytes of public nonces plus
# 32 bytes of partial signature per CET, headers excluded.
# On-chain, exactly one CET ever confirms in every shape: 154 vB
# with two outputs, 111 vB for the single-output floor tail
# (measured by the bench), so shapes do not differ in network
# fees and the table does not pretend they do.
#
# Signet/test only. No mainnet, no real funds.

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototype"))
from oracle import cohort_attestation as c  # noqa: E402

MAX_BUCKET = 5500          # cohort.rs pinned table, buckets 0..=5500
PRESIGN_MS = 3.500         # measured, both parties + aggregation
GATE_MS = 0.347            # measured, secret-free receiving gate
RECORD_BYTES = 69
SETUP_FIXED_BYTES = 202
WIRE_BYTES_PER_CET = 66 + 32

VAULTS = {  # prototype USD vaults: US$ 100 at BTC/USD 90,000
    "2x": dict(p0=9_000_000, mint=10_000, total=222_222, cls="2x"),
    "1.5x": dict(p0=9_000_000, mint=10_000, total=333_333, cls="1.5x"),
}


def band(v):
    # The plan is the whole table since the decision this script
    # priced; the band is read back out of it by the class test.
    plan = [r for r in c.vault_cet_plan(v["p0"], v["mint"],
                                        v["total"], v["cls"])
            if c.in_band(r["price_cents"], v["p0"], v["cls"])]
    return plan[0]["bucket"], plan[-1]["bucket"], len(plan)


def prefix_cover(lo, hi, bits=13):
    """Dyadic prefix intervals covering [lo, hi] inclusive --
    the CETs a digit-decomposed bucket index needs for a range."""
    count, k = 0, lo
    while k <= hi:
        size = 1
        while (k % (size * 2) == 0 and k + size * 2 - 1 <= hi
               and size * 2 <= 2 ** bits):
            size *= 2
        count += 1
        k += size
    return count


def coarse_count(lo, hi, m):
    """Fine buckets from the coarse boundary below the band to the
    one above it, plus every coarse bucket outside: coarse bucket
    j covers fine [j*m, j*m+m), clamped to the pinned table."""
    fine_lo = (lo // m) * m
    fine_hi = min(MAX_BUCKET, (hi // m + 1) * m - 1)
    coarse_total = MAX_BUCKET // m + 1
    coarse_inside = hi // m - lo // m + 1
    return (fine_hi - fine_lo + 1) + (coarse_total - coarse_inside)


def extended_count(v, factor=10):
    """Buckets whose representative lies in [P0/factor, factor*P0]."""
    n = 0
    for k in range(MAX_BUCKET + 1):
        rep = c.bucket_representative_cents(k)
        if factor * rep >= v["p0"] and rep <= factor * v["p0"]:
            n += 1
    return n


def price(name, per_tier, dkgs_per_tier, complete):
    total = 2 * per_tier
    return (f"{name:34} {per_tier:6} {total:6} "
            f"{total * PRESIGN_MS / 1000:7.2f} "
            f"{total * GATE_MS / 1000:6.2f} "
            f"{SETUP_FIXED_BYTES + total * RECORD_BYTES:8} "
            f"{total * WIRE_BYTES_PER_CET:8} {dkgs_per_tier:4}  {complete}")


def main():
    print("Measured unit costs: presign 3.500 ms/CET CPU (both parties),")
    print("gate 0.347 ms/CET; 69 B/CET stored, 98 B/CET/party on the wire.")
    print("One CET confirms in every shape: 154 vB, floor tail 111 vB")
    print("(3,080 / 2,220 sats at 20 sat/vB; fee from the HP share,")
    print("from the user's total only where the HP share is dust).")
    for label, v in VAULTS.items():
        lo, hi, n = band(v)
        cap_user, cap_hp = c.settle_sats(v["total"], v["mint"], 2 * v["p0"])
        print(f"\n{label} prototype: band buckets {lo}..{hi} ({n}), "
              f"total {v['total']} sats, cap split {cap_user}/{cap_hp}")
        # The cliff, in sats, at the floor edge of this vault.
        own = v["total"] // (2 if label == "2x" else 3)
        print(f"  bucket {lo - 1} attested before the council: no CET, refund pays "
              f"the user {own} sats; bucket {lo} pays "
              f"{c.settle_sats(v['total'], v['mint'], c.bucket_representative_cents(lo))[0]}"
              f"; a clamped tail pays {v['total']}. "
              f"Bribe at the edge then: {v['total'] - own} sats "
              f"({(v['total'] - own) / v['total']:.1%} of the vault).")
        print(f"  {'shape':34} {'/tier':6} {'total':6} {'sign s':7} "
              f"{'gate s':6} {'stored B':8} {'wire B':8} {'DKG':4}  complete?")
        print("  " + price("status quo (band only)", n, 1,
                           "no: refund cliff"))
        print("  " + price("extended band [P0/10, 10 P0]",
                           extended_count(v), 1,
                           "no: same cliff, moved"))
        print("  " + price("full enumeration 0..5500", MAX_BUCKET + 1, 1,
                           "yes, bucket clamped to table"))
        # Window: reference bucket at announcement, fine buckets
        # [ref-417, ref+278] (about ref/8 to 4*ref) plus two
        # aggregated tail outcomes in the same event.
        print("  " + price("window [ref/8, 4 ref] + 2 tails",
                           417 + 278 + 1 + 2, 1,
                           "yes if band fits the window"))
        # m is a protocol constant, so it is judged by the worst
        # band position, not by this vault's alignment luck (the
        # prototype alone would flatter m=305).
        width = hi - lo
        def worst(m):
            return max(coarse_count(a, a + width, m)
                       for a in range(0, MAX_BUCKET - width, 7))
        best = min(range(8, 400), key=worst)
        print("  " + price(f"coarse second event (m={best}, worst)",
                           worst(best), 2,
                           "yes, two events to reconcile"))
        print(f"    coarse here {coarse_count(lo, hi, best)}; worst by m: "
              + ", ".join(f"m={m}:{worst(m)}" for m in (26, 39, 52, 78, 139)))
        digits = n + prefix_cover(0, lo - 1) + prefix_cover(hi + 1, MAX_BUCKET)
        print("  " + price("digit decomposition, 13 bits", digits, 13,
                           "yes, 13 nonce DKGs/tier"))
        print(f"    tail prefix CETs: below {prefix_cover(0, lo - 1)}, "
              f"above {prefix_cover(hi + 1, MAX_BUCKET)}")
        m = best
        print(f"    threshold ladder at m={m}: same order of CETs as "
              f"coarse, but {MAX_BUCKET // m + 1} threshold nonces/tier "
              f"instead of 1 coarse nonce -- dominated")
    # Window fit margins, exact in buckets.
    print("\nWindow [ref-417, ref+278] fit: a 2x band spans about "
          f"{round(2 * math.log(2) / math.log(1.005))} buckets, 1.5x "
          f"{round(math.log(6) / math.log(1.005))}; entry may sit at "
          "ref/4..2*ref (2x) or 3*ref/8..2*ref (1.5x). The cohort a "
          "weekly vault funds was announced 8-22 days before maturity, "
          "so a fall past those margins since announcement refuses "
          "the cohort in exactly the volatile week it is wanted.")
    print(f"Table edges: bucket 0 representative "
          f"{c.bucket_representative_cents(0)} cent, bucket {MAX_BUCKET} "
          f"{c.bucket_representative_cents(MAX_BUCKET)} cents; clamping "
          "the attested bucket to the table aggregates only prices "
          "past those edges, at the clamped split.")


if __name__ == "__main__":
    main()
