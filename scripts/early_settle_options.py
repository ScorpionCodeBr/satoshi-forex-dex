#!/usr/bin/env python3
"""Numbers behind docs/early-settlement-council.md (C8 remainder 2).

Counts every shape the council judged, from the real outcome sets
(prototype/oracle/early_settlement.py) and the unit costs measured
in docs/cohort-tail-council.md: MuSig2 pre-signing 3.5 ms a CET
both parties, receiving gate 0.35 ms, 69 stored bytes a CET, 98
wire bytes a CET a party. Declared examples: USD prototypes,
US$ 100 at BTC/USD 90,000, 7-day vault. No live price, no forecast:
the crash scenarios are arithmetic on stated paths, labelled as
such in the council record.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from prototype.oracle import cohort_attestation as cohort  # noqa: E402
from prototype.oracle import early_settlement as es  # noqa: E402

P0, MINT = 9_000_000, 10_000
SIGN_MS, GATE_MS, STORED, WIRE = 3.5, 0.35, 69, 98


def cost(label, cets, dkgs):
    print(f"{label:58} CETs {cets:7,}  sign {cets * SIGN_MS / 1000:7.2f} s"
          f"  gate {cets * GATE_MS / 1000:5.2f} s"
          f"  stored {cets * STORED:9,} B  wire/party {cets * WIRE:9,} B"
          f"  nonce DKGs {dkgs}")


def main():
    print("== per-vault threshold, one vault, 7 days ==")
    for cls in ("2x", "1.5x"):
        n = len(es.trigger_steps(cls))
        cost(f"{cls} unlock stress maturity grid (no new CETs)", 0, 0)
        cost(f"{cls} first-passage early event (chosen)", n, "1 a vault")
        for hours, checkpoints in ((24, 6), (12, 13), (6, 27), (1, 167)):
            cost(f"{cls} checkpoint-bound messages every {hours} h",
                 n * checkpoints, "1 a vault (one nonce, many outcomes)")
            cost(f"{cls} separate nonce a checkpoint every {hours} h",
                 n * checkpoints, f"{checkpoints} a vault")
        # UTXO-advance chain, six-hourly: every state needs its early
        # set and a refund; maturity grids only on the final state,
        # reached by confirming every advance. 28 states.
        cost(f"{cls} UTXO-advance chain 6 h (early+refund a state)",
             27 * n + 28, "1-27 a vault, +27 on-chain advances if walked")

    print("\n== cohort, one vault ==")
    trigger_buckets = sum(
        1 for k in range(cohort.MAX_BUCKET + 1)
        if not 7_000 * P0 < cohort.bucket_representative_cents(k) * 10_000
        < 13_000 * P0)
    print(f"enumerated trigger buckets of the pinned table: "
          f"{trigger_buckets:,} of {cohort.MAX_BUCKET + 1:,}")
    # Row counts from the plan geometry itself.
    for cls in ("2x", "1.5x"):
        lo, hi = es._band_buckets(P0, cls)
        fine = sum(1 for k in range(lo, hi + 1)
                   if not 7_000 * P0
                   < cohort.bucket_representative_cents(k) * 10_000
                   < 13_000 * P0)
        prefixes = (len(es._prefix_cover(0, lo - 1))
                    + len(es._prefix_cover(hi + 1, 4 ** 7 - 1)))
        rows = fine + prefixes
        print(f"{cls}: band buckets {lo}..{hi}, fine trigger {fine}, "
              f"tail prefixes {prefixes}, rows a checkpoint {rows}")
        cost(f"{cls} intermediate cohort events enumerated, daily x6",
             trigger_buckets * 6, "0 new (existing daily events)")
        for hours, checkpoints in ((24, 7), (12, 14), (6, 28), (1, 167)):
            cost(f"{cls} digit checkpoints every {hours} h x{checkpoints}",
                 rows * checkpoints,
                 f"7 a checkpoint a currency ({7 * 24 // hours * 3}/day, "
                 "3 currencies)")

    print("\n== what delay costs, stated paths (arithmetic, no forecast) ==")
    # Log-linear fall from the -30% trigger to -50% (the 2x floor) in
    # T hours; settlement at the first observation after the trigger,
    # worst-case phasing. User value in % of face at that price.
    import math
    for total_hours in (6, 12, 24, 72):
        line = []
        for delay in (1, 6, 12, 24):
            t = min(delay, total_hours)
            ratio = 0.7 * (0.5 / 0.7) ** (t / total_hours)
            line.append(f"+{delay} h: {ratio:.3f} P0")
        print(f"-30% to -50% in {total_hours:2} h, worst phasing: "
              + "  ".join(line))
    print("at the floor the user still takes the whole vault (100% of "
          "face at -50%, 80% at -60%, 60% at -70%); delay past the "
          "floor is what early settlement bounds")

    print("\n== bribe surface, prototype vault ==")
    print("fabricated early tail vs true in-band: at most the HP share, "
          "111,111 sats (2x) / 222,222 (1.5x) -- the same ceiling as a "
          "fabricated maturity attestation, 6-of-7 in both; the early "
          "event adds timing, not amount, and names no in-band step")


if __name__ == "__main__":
    main()
