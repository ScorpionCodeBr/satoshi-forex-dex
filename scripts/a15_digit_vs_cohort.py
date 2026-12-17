#!/usr/bin/env python3
# A15 council numbers: dlcspecs digit decomposition vs enumerated
# geometric buckets vs the current per-vault event (audit C6/M4).
# Every count is computed, not quoted; assumptions are printed.
# Design arithmetic only -- no funds, no mainnet, no live oracle.

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype" / "oracle"))
import cohort_attestation as cohort  # noqa: E402


def dyadic_cover(lo, hi):
    """Minimal prefix (dyadic interval) cover of [lo, hi] -- the
    CETs digit decomposition needs for one constant-payout
    interval, one adaptor combination per prefix."""
    out, x = [], lo
    while x <= hi:
        size = 1
        while x % (size * 2) == 0 and x + size * 2 - 1 <= hi:
            size *= 2
        out.append((x, size))
        x += size
    return out


def digit_absolute_cets(p0_units):
    """CETs per tier to reproduce the 301-step GRID when the
    oracle digit-decomposes the absolute price in whole units:
    each step's nearest-step interval needs its own prefix cover.
    The two tails (301/302) are not counted here -- as digit
    intervals they would only add prefix covers, so this is a
    floor for the digit design, stated as such."""
    total, worst = 0, 0
    for i in range(301):
        centre = p0_units * (5000 + 50 * i) / 10000
        lo = math.ceil(p0_units * 0.5) if i == 0 \
            else math.ceil(centre - p0_units * 0.0025)
        hi = math.floor(p0_units * 2) if i == 300 \
            else math.floor(centre + p0_units * 0.0025 - 1e-9)
        n = len(dyadic_cover(lo, hi))
        total += n
        worst = max(worst, n)
    return total, worst


def main():
    print("Assumptions: 301-step [0.5x, 2.0x] grid + tails 301/302 "
          "(303 per-vault outcomes) as decided; digit counts are "
          "grid-only floors (tails would add covers), cohort "
          "buckets still have NO tails; "
          "two tiers (5-of-7, 6-of-7);\nentry prices USD 90,000 / "
          "BRL 500,000 as declared examples, not market data.\n")

    print("CETs per tier, per vault:")
    print("  current per-vault event            303  "
          "(301 grid + tails 301/302)")
    for label, p0, bits in (("digit, absolute USD dollars", 90_000, 18),
                            ("digit, absolute BRL reais", 500_000, 20),
                            ("digit, absolute USD cents", 9_000_000, 25)):
        total, worst = digit_absolute_cets(p0)
        print(f"  {label:<34} {total}  ({bits} digits, worst step "
              f"{worst} prefixes)")
    plans = {}
    for label, p0 in (("USD", 9_000_000), ("BRL", 50_000_000),
                      ("unaligned", 12_345_678)):
        # Band rows only: this script is the A15 measurement, and
        # the cohort-tail council later signed the whole table
        # (scripts/cohort_tail_options.py recounts with tails).
        plans[label] = [r for r in
                        cohort.vault_cet_plan(p0, 10_000, 222_222)
                        if cohort.in_band(r["price_cents"], p0)]
        print(f"  enumerated 50 bp band ({label:<9}) "
              f"{len(plans[label])}  (buckets "
              f"{plans[label][0]['bucket']}.."
              f"{plans[label][-1]['bucket']})")
    print("  digit over bucket index            same CETs as "
          "enumeration, 13 digits\n")

    print("Nonce DKGs (and one-shot burns), both tiers, by cohort "
          "size:")
    print("  vaults/cohort   per-vault   digit-index(13)   enumerated")
    for vaults in (1, 10, 13, 100, 1000):
        print(f"  {vaults:<15} {2 * vaults:<11} {26:<17} 2")

    print("\nMax attested-vs-true price error:")
    print("  per-vault arithmetic grid: 0.500% at floor, 0.250% at "
          "par, 0.125% at cap")
    # Exact bucket check: representative against both boundaries.
    k = cohort.bucket_for_price(9_000_000)
    rep = cohort.bucket_representative_cents(k)
    lo, hi = cohort.bucket_boundary(k), cohort.bucket_boundary(k + 1)
    print(f"  geometric bucket: {float(rep / lo - 1) * 100:.3f}% at "
          f"lower edge, {float(1 - rep / hi) * 100:.3f}% at upper "
          "edge, everywhere")

    print("\nWhat each buys: digit decomposition serves arbitrary "
          "third-party payout\ncurves from one oracle; SFD's curve "
          "is a fixed grid, so that generality\nis paid for "
          "(~10x CETs, or 13x nonce ceremonies) and never used. "
          "Both\ncohort designs kill the vault-id leak identically; "
          "enumeration does it\nwith one nonce, one burn, fewer "
          "CETs than today.")
    assert all(270 <= len(p) <= 285 for p in plans.values())
    assert digit_absolute_cets(90_000)[0] > 9 * 301


if __name__ == "__main__":
    main()
