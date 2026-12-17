# Supply-shrink council numbers (DECISIONS.md section 25).
# Emulation, offline, no real funds. Every amount comes from the
# real lifecycle CET code (nearest grid step, integer sats), not
# from algebra restated here; the script only prices the options.
#
# Question: when HP capital is scarce (funding at the 12% cap, or
# an HP that will not top up at a roll), does supply shrink, or
# does something pay for continuity? The audit-economics council
# left a continuity reserve (~30 per 100) plus a shrink rule as a
# Phase-2 pool candidate; DECISIONS 23 then made v1.0 Tier-1
# bilateral, so there is no pool to hold a reserve. Priced here,
# per US$ 100 notional, 2x class, at price ratios r = P1/P0:
#   A settle-not-roll: user takes the CET leg, supply burns.
#   B roll: HP top-up needed to restore collateral per side.
#   C continuity reserve: BTC that must sit idle pre-crash so B
#      can be paid after the crash.
# Who pays, per line, with the decided 0.10% redeem fee.

import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype"))

import lifecycle  # noqa: E402

P0 = 100_000_00          # US$ 100,000 per BTC, cents
MINT = 100_00            # US$ 100 notional, cents


def usd(sats, price_cents):
    return Fraction(sats * price_cents, lifecycle.SATS_PER_BTC * 100)


def row(r_bps):
    p1 = P0 * r_bps // 10_000
    side = lifecycle.collateral_sats(P0, MINT)
    total = 2 * side
    cet = lifecycle.cet_for_price(P0, MINT, total, p1)
    assert cet is not None, r_bps
    assert cet["user_sats"] + cet["hp_sats"] == total  # conservation
    fee = lifecycle.fee_sats(cet["user_sats"],
                             lifecycle.REDEEM_FEE_BPS)
    new_side = lifecycle.collateral_sats(p1, MINT)
    hp_topup = max(0, new_side - cet["hp_sats"])
    user_topup = max(0, new_side - cet["user_sats"])
    # BTC reserve held pre-crash, in pre-crash dollars: the same
    # sats, priced at P0.
    return {
        "r": Fraction(r_bps, 10_000),
        "user_settle_usd": usd(cet["user_sats"] - fee, p1),
        "redeem_fee_usd": usd(fee, p1),
        "hp_leg_usd": usd(cet["hp_sats"], p1),
        "hp_topup_usd": usd(hp_topup, p1),
        "user_topup_usd": usd(user_topup, p1),
        "reserve_precrash_usd": usd(hp_topup, P0),
    }


def main():
    print("per US$100 notional, 2x, CET grid, redeem fee 0.10%")
    print("r     user-settles  fee    HP-leg  HP-topup  "
          "user-topup  BTC-reserve-pre-crash")
    for r_bps in (5_000, 6_000, 7_000, 8_500, 10_000, 13_000):
        x = row(r_bps)
        print(f"{float(x['r']):.2f}  "
              f"{float(x['user_settle_usd']):10.2f}  "
              f"{float(x['redeem_fee_usd']):5.2f}  "
              f"{float(x['hp_leg_usd']):6.2f}  "
              f"{float(x['hp_topup_usd']):8.2f}  "
              f"{float(x['user_topup_usd']):10.2f}  "
              f"{float(x['reserve_precrash_usd']):10.2f}")
    print()
    print("Reading: above the 0.5x floor the user settles at peg "
          "minus the 0.10 fee at every r, so shrink costs the "
          "holder continuity, not principal. Continuity is the "
          "expensive side: at the -30% trigger the HP top-up is "
          "the printed figure per 100, and a BTC reserve able to "
          "pay it after the crash must idle at the pre-crash "
          "figure -- for a correlated trigger across all vaults, "
          "with no pool in Tier 1 to hold it (DECISIONS 23).")


if __name__ == "__main__":
    main()
