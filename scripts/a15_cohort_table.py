#!/usr/bin/env python3
"""Regenerate the pinned Rust cohort representative table (A15).

Bucket k settles at round-half-up((201/200)^k * 401/400) cents,
exact rationals in prototype/oracle/cohort_attestation.py. Rust
carries no big integers, so cohort.rs pins this table; run this
and diff to audit every entry. Buckets 0..=5500 (representative
up to 821,152,920,986 cents); a vault band beyond it refuses.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype" / "oracle"))
import cohort_attestation as cohort  # noqa: E402

values = [cohort.bucket_representative_cents(k) for k in range(5501)]
for i in range(0, len(values), 6):
    print("    " + " ".join(f"{v}," for v in values[i:i + 6]))
