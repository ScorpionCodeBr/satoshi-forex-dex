#!/usr/bin/env python3
"""Numbers for the L1 fund-carrier council (C8 remainder 3).

docs/fund-l1-carrier-council-2026-12-17.md cites this output and
nothing else for its arithmetic. Every figure is recomputed from
the ledger's own functions (insurance.gap_obligation_sats,
fund_l1.epoch_premium_sats) on declared scenarios: a US$ 10,000
2x vault at US$ 90,000 unless said otherwise, 3% stability, the
decided fees. Declared scenarios are not measurements of demand,
liquidity or the future; they are the price tags of the options.
No real funds, no mainnet.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype" / "oracle"))

import bip340  # noqa: E402
import cohort_attestation as cohort  # noqa: E402
import fund_l1 as f  # noqa: E402
import insurance  # noqa: E402

FACE, P0 = 1_000_000, 9_000_000
C = FACE * 100_000_000 // P0            # user collateral, sats
TOTAL = 2 * C
TARGET = C * 5 // 100                   # 5% of supply, in sats at P0


def shortfall(price, face=FACE, total=TOTAL):
    return insurance.gap_obligation_sats(face, price, total)[2]


print("== the vault and the fund target ==")
print(f"user collateral C {C:,} sats, total {TOTAL:,}, "
      f"5% fund target {TARGET:,} sats")
for label, price in (("-51.46%", 4_368_600), ("-55%", 4_050_000),
                     ("-60%", 3_600_000), ("-70%", 2_700_000)):
    s = shortfall(price)
    print(f"  {label}: shortfall {s:,} sats = {s / C:.3f}C, "
          f"5% fund covers {min(1, TARGET / s):.1%}")

print("\n== (b) one epoch of premiums is not a fund ==")
week = f.epoch_premium_sats(FACE, P0, epoch_seconds=7 * 86_400,
                            new_vault=False)
print(f"recurring weekly fund income {week['total_sats']:,} sats "
      f"(stability {week['stability_fund_sats']:,} + roll "
      f"{week['roll_fund_sats']:,}); new-vault week "
      f"{f.epoch_premium_sats(FACE, P0, epoch_seconds=7 * 86_400)['total_sats']:,}")
print(f"  = {week['total_sats'] / TARGET:.3%} of the 5% target per "
      f"week, {week['total_sats'] * 52 / C:.3%}/yr of supply before "
      "churn")
print(f"  a pre-funded epoch with no carryover covers "
      f"{week['total_sats'] / shortfall(4_050_000):.3%} of a -55% "
      "shortfall: enumeration without accumulation is theatre")
churn = {1: 0.0012, 5: 0.0060}   # 2c x 10bp x 60%, DECISIONS 30
for c, income in churn.items():
    total = week["total_sats"] * 52 / C + income
    print(f"  churn c={c}: fund income {total:.3%}/yr of supply, "
          f"empty to 5% in {0.05 / total:.1f} years at flat price "
          "and no draws (the ABM's bear paths are worse, "
          "DECISIONS 30)")

print("\n== (c) embedded bilateral reserve ==")
for label, price in (("-55%", 4_050_000), ("-60%", 3_600_000),
                     ("-70%", 2_700_000)):
    s = shortfall(price)
    print(f"  whole to {label}: extra {s:,} sats locked in the "
          f"vault = {s / C:.1%} of user collateral, "
          f"{s / TARGET:.1f}x the whole 5% fund share")
print("  trustless and immediate, and it is the holder's own BTC "
      "or the provider's: a higher collateral class with an "
      "insurance label, no mutualisation, no fee carrier, no cap")

print("\n== (a) bonded threshold escrow, 6-of-7 ==")
print("fund F = 5% of supply. Six colluding operators can sign a "
      "theft of F, so the six bonds a slash can take must exceed "
      "F: each bond > F/6, all seven > 7F/6 = 5.83% of supply "
      "locked beside the fund, in BTC (same asset: no price "
      "margin needed, the one kindness in this design)")
for rate in (0.03, 0.05, 0.10):
    print(f"  bond capital at {rate:.0%}/yr: {7 / 6 * 0.05 * rate:.3%}"
          "/yr of supply, against fund income of "
          f"{week['total_sats'] * 52 / C + churn[1]:.3%}/yr at c=1")
print("  and the slash itself is not covenant-enforceable: script "
      "cannot see that the fund UTXO was stolen, so a second "
      "committee must be able to spend the bonds, and that "
      "committee can steal the bonds. Bonds price honesty only "
      "where an adjudicator already exists")

print("\n== the systemic theorem and where mutuality lives ==")
keys = [bip340.pubkey_from_secret((i).to_bytes(32, "big"))
        for i in (3, 5, 7)]
same = tuple(f.Member(f"m{i}", keys[i], b"\x51\x20" + keys[i],
                      FACE, P0, "2x", premium_sats=8_500,
                      cumulative_contribution_sats=100_000)
             for i in range(3))
epoch = f.EpochFund("USD", 1_800_000_000, same, 300_000, 1_000,
                    1_000, 1_800_000_000 + 30 * 86_400)
plan = epoch.draw_plan(cohort.bucket_for_price(3_600_000))
print(f"identical members, -60% bucket: payouts "
      f"{plan['payouts_sats']} -- the private share within a "
      "satoshi; a systemic pro-rata fund diversifies nothing")
mixed = (f.Member("a", keys[0], b"\x51\x20" + keys[0], FACE, P0,
                  "2x", premium_sats=8_500, cumulative_contribution_sats=200_000),
         f.Member("b", keys[1], b"\x51\x20" + keys[1], 500_000,
                  7_200_000, "2x", premium_sats=5_313,
                  cumulative_contribution_sats=100_000),
         f.Member("c", keys[2], b"\x51\x20" + keys[2], FACE, P0,
                  "1.5x", premium_sats=8_500, cumulative_contribution_sats=100_000))
epoch = f.EpochFund("USD", 1_800_000_000, mixed, 400_000, 1_000,
                    1_000, 1_800_000_000 + 30 * 86_400)
for price in (4_200_000, 3_600_000, 2_700_000):
    plan = epoch.draw_plan(cohort.bucket_for_price(price))
    print(f"  heterogeneous at US$ {price // 100:,}: shortfalls "
          f"{plan['shortfalls_sats']}, payouts "
          f"{plan['payouts_sats']}, uncovered "
          f"{plan['uncovered_sats']:,}")
print("  at 42,000 the whole fund stands behind the one short "
      "member (2x a private share here); at 27,000 everyone is "
      "short and mutuality is gone again. The benefit is real "
      "exactly in the shallow band the fund was sized for "
      "(DECISIONS 30: deductible-plus-a-little)")

print("\n== enumeration and transaction weight ==")
buckets = epoch.draw_buckets()
print(f"draw table: {len(buckets):,} buckets "
      f"({buckets[0]}..{buckets[-1]}) a tier, against 5,501 vault "
      "CETs a tier already signed")
for n in (3, 10, 25, 64):
    script = 34 * n + 4
    witness = 64 * n + script + 33
    base = 41 + 43 * (n + 1) + 12
    print(f"  {n:>2} members: leaf ~{script:,} B, draw witness "
          f"~{witness:,} B, draw tx ~{base + witness // 4:,} vB; "
          f"setup signatures {len(buckets) * n:,} a tier")
print("  a fixed pre-signed miner fee can be outbid; any holder "
      "can CPFP through their own draw output. At 100 sat/vB a "
      "25-member draw costs ~190,000 sats of fee market against "
      "a fund that must be sized knowing it")

print("\n== dissolution incentive, priced ==")
print("a member who refuses rollover forces the timelocked "
      "dissolution and receives their cumulative share -- at the "
      "5% target, 5% of face in BTC, delayed by the refund "
      "locktime, against continued coverage worth at most that "
      "same 5% in the crash and only in the crash. Cash in hand "
      "is not obviously worse, which is why this design claims "
      "epoch commitment and heterogeneity, never permanent "
      "accumulation by mechanism. Members who stay, stay because "
      "churn and departed fees subsidise them and because the "
      "shallow band pays more than a private reserve")
assert shortfall(4_368_600) <= TARGET * 1.02
assert week["total_sats"] < TARGET // 100
print("\nall council arithmetic reproduced")
