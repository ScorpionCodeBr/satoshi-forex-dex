#!/usr/bin/env python3
"""Cohort early row counts against entry price (C8 wiring round).

The council named the regression: counts move with entry, so an
unpadded message length leaks roughly where the entry sat. This
sweeps entries in 0.5% steps over the pinned table and counts
rows exactly as cohort_early_plan builds them (fine trigger
buckets + dyadic tail prefixes), without the DKG/adaptor cost.
The padded caps in early_wire.rs (200 / 288 rows a checkpoint)
sit above every count here; a plan past its cap refuses there
rather than leaking by overflow. A 0.5% sweep is about one
bucket a step -- it can miss an alignment by a row or two, which
is why the caps carry margin instead of hugging the maximum.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prototype.oracle import cohort_attestation as cohort  # noqa: E402
from prototype.oracle import early_settlement as es  # noqa: E402


def main():
    for cls, cap in (("2x", 200), ("1.5x", 288)):
        counts = {}
        p0 = 1_000_000
        while cohort.bucket_representative_cents(cohort.MAX_BUCKET) \
                > cohort.CAP_MULTIPLE * p0:
            lo, hi = es._band_buckets(p0, cls)
            fine = sum(
                1 for k in range(lo, hi + 1)
                if (r := cohort.bucket_representative_cents(k)) * 10_000
                <= p0 * (10_000 - es.TRIGGER_BPS)
                or r * 10_000 >= p0 * (10_000 + es.TRIGGER_BPS))
            n = (len(es._prefix_cover(0, lo - 1)) + fine
                 + len(es._prefix_cover(hi + 1, 4 ** 7 - 1)))
            counts[n] = counts.get(n, 0) + 1
            p0 = int(p0 * 1.005) + 1
        print(f"{cls}: rows a checkpoint {sorted(counts)} over "
              f"{sum(counts.values())} entries; padded cap {cap} "
              f"(margin {cap - max(counts)})")
        assert max(counts) < cap


if __name__ == "__main__":
    main()
