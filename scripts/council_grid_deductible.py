# C8 remainder 4 council: grid deviation vs the fund deductible.
#
# EMULATION / DECLARED SCENARIOS, offline. No real funds, no
# mainnet. P0 = 90,000, notional 10,000 (the design scenario the
# other council scripts use). Wired numbers come from lifecycle.py
# and insurance.py; candidates are labelled emulation.
#
# CRITERIA, FIXED BEFORE COUNTING:
#  K1 the mechanism must act where the loss occurs (a gap-only
#     charge cannot repair an in-band settlement, and vice versa);
#  K2 worst in-band holder deviation <= 50 bp of face, both
#     classes, the tolerance the design already publishes;
#  K3 no systematic unpriced transfer: signed mean deviation
#     near zero under the declared uniform sweeps, or the payer
#     and bp/year named and priced against funding;
#  K4 no new trust or L1 carrier (the fund has none between
#     bilateral strangers, DECISIONS 35 / C8 remainder 3);
#  K5 CET count and setup cost not materially up; exact
#     conservation; deterministic integer table a second
#     language can pin;
#  K6 legacy vaults keep settling on their own grid (versioned,
#     never a silent redefinition under one version).
#
# Options counted: A per-class deductible, B deductible =
# measured deviation + cap, C finer linear grid, D declared
# bilateral tolerance only, E constant-ratio (geometric) grid,
# same CET count, F holder-favourable rounding, G fund reimburses
# in-band losses.

import bisect
import hashlib
import math
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype"))

import insurance  # noqa: E402
import lifecycle  # noqa: E402

P0 = 9_000_000
MINT = 1_000_000
C = lifecycle.collateral_sats(P0, MINT)
TOTAL = {"2x": 2 * C, "1.5x": 3 * C}
FLOOR = {"2x": Fraction(1, 2), "1.5x": Fraction(1, 3)}
# Geometric v2 candidate: 301 steps, peg exact, endpoints exact.
# Intervals below/above the peg split by log share: 2x 150/150,
# 1.5x 184/116 (ln3/ln6 of 300 = 183.9). Prices pinned in ppm of
# P0, generated once and locked by hash in the regression test;
# no float ever decides a settlement.
GEO_INTERVALS = {"2x": (150, 150), "1.5x": (184, 116)}


def geo_ppm_table(cls):
    below, above = GEO_INTERVALS[cls]
    lo = float(FLOOR[cls])
    rows = []
    for i in range(below + 1):
        rows.append(round(1_000_000 * lo ** (1 - i / below)))
    for i in range(1, above + 1):
        rows.append(round(1_000_000 * 2 ** (i / above)))
    rows[0] = round(1_000_000 * lo)
    rows[below] = 1_000_000
    rows[-1] = 2_000_000
    assert len(rows) == 301 and all(
        a < b for a, b in zip(rows, rows[1:], strict=False))
    return rows


def geo_table_hash(cls):
    return hashlib.sha256(
        ",".join(map(str, geo_ppm_table(cls))).encode()).hexdigest()


def user_sats_at(total, price_cents):
    return lifecycle.settle_sats(total, MINT, price_cents)[0]


def deviation_bp(user_sats, p1_cents):
    """Signed holder deviation, bp of face, exact Fraction."""
    value = Fraction(user_sats * p1_cents,
                     lifecycle.SATS_PER_BTC)
    return (value - MINT) * 10_000 / MINT


def wired_rows(cls):
    return [lifecycle.cet_payout(P0, MINT, TOTAL[cls], s, cls)
            for s in range(lifecycle.CET_COUNT)]


def candidate_rows(cls, prices):
    return [{"price_cents": p,
             "user_sats": user_sats_at(TOTAL[cls], p)}
            for p in prices]


def geo_rows(cls):
    prices = [(P0 * ppm + 500_000) // 1_000_000
              for ppm in geo_ppm_table(cls)]
    prices[0] = lifecycle.cet_floor_price_cents(P0, cls)
    prices[-1] = 2 * P0
    return candidate_rows(cls, prices)


def linear_rows(cls, intervals):
    lo = lifecycle.cet_floor_price_cents(P0, cls)
    prices = [lo + (2 * P0 - lo) * i // intervals
              for i in range(intervals + 1)]
    return candidate_rows(cls, prices)


def nearest(rows, p):
    prices = [r["price_cents"] for r in rows]
    i = bisect.bisect_left(prices, p)
    cands = rows[max(0, i - 1):i + 1]
    return min(cands, key=lambda r: abs(r["price_cents"] - p))


def worst_exact(rows):
    """Exact worst |deviation|: deviation is linear in price for
    a fixed CET, so each interval's worst is at a midpoint edge."""
    worst = Fraction(0)
    for a, b in zip(rows, rows[1:], strict=False):
        mid = Fraction(a["price_cents"] + b["price_cents"], 2)
        for r in (a, b):
            dev = (Fraction(r["user_sats"]) * mid
                   / lifecycle.SATS_PER_BTC - MINT) * 10_000 / MINT
            worst = max(worst, abs(dev))
    return worst


def sweep(rows, lo, hi, step=100, pick=nearest):
    devs, p = [], lo
    while p <= hi:
        devs.append(float(deviation_bp(pick(rows, p)["user_sats"], p)))
        p += step
    return devs


def stats(devs):
    n = len(devs)
    return {"n": n, "worst": max(devs, key=abs),
            "mean": sum(devs) / n,
            "mean_abs": sum(map(abs, devs)) / n,
            "loss_only": sum(-d for d in devs if d < 0) / n}


def wired_sweep_1usd(cls):
    """Reproduction through the wired selector, every US$ 1."""
    devs, worst = [], (0.0, None)
    p = lifecycle.cet_floor_price_cents(P0, cls)
    while p <= 2 * P0:
        cet = lifecycle.cet_for_price(P0, MINT, TOTAL[cls], p,
                                      leverage_class=cls)
        if cet is not None:
            assert cet["user_sats"] + cet["hp_sats"] == TOTAL[cls]
            d = float(deviation_bp(cet["user_sats"], p))
            devs.append(d)
            if abs(d) > abs(worst[0]):
                worst = (d, p, cet["step"])
        p += 100
    return stats(devs), worst


def min_linear_intervals(cls, cap_bp=50):
    n = 300
    while float(worst_exact(linear_rows(cls, n))) > cap_bp:
        n += 1
    return n


def holder_favourable(rows, p):
    prices = [r["price_cents"] for r in rows]
    return rows[max(0, bisect.bisect_right(prices, p) - 1)]


def gap_line(cls, drop_bps, deductible_bps):
    """Who pays below the floor, integer sats, conservation."""
    p1 = P0 * (10_000 - drop_bps) // 10_000
    owed = -(-MINT * lifecycle.SATS_PER_BTC // p1)
    ded = owed * deductible_bps // 10_000
    shortfall = max(0, owed - TOTAL[cls] - ded)
    fund = min(shortfall, C * 500 // 10_000)
    residual = shortfall - fund
    if shortfall:
        assert TOTAL[cls] + ded + fund + residual == owed
    return p1, owed, ded, fund, residual


def main():
    print(f"P0={P0} mint={MINT} C={C} deductible_bps="
          f"{insurance.GAP_DEDUCTIBLE_BPS} (gap only: "
          f"gap_obligation_sats, below the floor, tail 301 pays "
          f"the whole vault -- no grid CET is chosen there)")
    for cls in ("2x", "1.5x"):
        s, w = wired_sweep_1usd(cls)
        rows = wired_rows(cls)
        print(f"\n{cls} wired, every US$1: n={s['n']} worst "
              f"{w[0]:.1f} bp at p1={w[1]} step {w[2]}; mean "
              f"{s['mean']:+.2f} mean|d| {s['mean_abs']:.2f} "
              f"loss-only {s['loss_only']:.2f} bp/settlement; "
              f"exact interval worst {float(worst_exact(rows)):.1f}")
        roll = stats(sweep(rows, P0 * 7 // 10, P0 * 13 // 10))
        print(f"  roll band [0.7,1.3]P0: worst {roll['worst']:.1f} "
              f"mean {roll['mean']:+.2f} loss-only "
              f"{roll['loss_only']:.2f} bp/settlement")
        g = geo_rows(cls)
        gs = stats(sweep(g, g[0]["price_cents"], 2 * P0))
        gr = stats(sweep(g, P0 * 7 // 10, P0 * 13 // 10))
        peg = [r for r in g if r["price_cents"] == P0]
        print(f"  E geometric 301+2: exact worst "
              f"{float(worst_exact(g)):.1f} bp, sweep mean "
              f"{gs['mean']:+.2f} mean|d| {gs['mean_abs']:.2f}; "
              f"roll band worst {gr['worst']:.1f}; peg rows "
              f"{len(peg)} peg deviation "
              f"{float(deviation_bp(peg[0]['user_sats'], P0)):.2f} bp; "
              f"table sha256 {geo_table_hash(cls)}")
        n = min_linear_intervals(cls)
        print(f"  C finer linear <=50 bp: {n} intervals = {n+1} "
              f"grid CETs (+{n+1-301} vs 301), exact worst "
              f"{float(worst_exact(linear_rows(cls, n))):.1f} bp")
        fav = stats(sweep(rows, P0 * 7 // 10, P0 * 13 // 10,
                          pick=holder_favourable))
        print(f"  F holder-favourable rounding, roll band: mean "
              f"{fav['mean']:+.2f} bp/settlement to the holder, "
              f"paid by the HP; x52 weekly = {fav['mean']*52:.0f} "
              f"bp/year against 240 bp/year HP funding share "
              f"(80% of 300)")
        print(f"  G fund reimburses in-band losses, roll band: "
              f"{roll['loss_only']:.2f} bp/settlement, holder keeps "
              f"the gains; x52 = {roll['loss_only']*52:.0f} bp/year "
              f"against 60 bp/year fund funding share (20% of 300); "
              f"and no L1 carrier exists (K4)")
        for ded_bps in (50, 84 if cls == "1.5x" else 51):
            drop = 7_000 if cls == "1.5x" else 6_000
            p1, owed, ded, fund, res = gap_line(cls, drop, ded_bps)
            print(f"  A/B gap -{drop//100}% deductible {ded_bps} bp: "
                  f"owed {owed} collateral {TOTAL[cls]} deductible "
                  f"{ded} fund {fund} haircut {res} sats "
                  f"(in-band worst unchanged)")
    print("\ncohort precedent: BUCKET_RATIO 201/200 geometric, "
          "representative +25 bp, worst about 25 bp at every "
          "price (prototype/oracle/cohort_attestation.py)")


if __name__ == "__main__":
    main()
