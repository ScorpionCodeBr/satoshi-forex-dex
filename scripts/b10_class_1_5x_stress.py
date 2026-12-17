# B10 1.5x class stress ledger: who pays, in integer satoshis.
#
# EMULATION / DECLARED SCENARIOS, offline. No real funds, no
# mainnet, no market price is claimed: P0 = 90,000 and a 10,000
# notional are the design scenario the other council scripts use,
# and every crash below is a stated scenario, not a measurement.
# Amounts come from the wired code (lifecycle CET grid, insurance
# gap obligation, mining pass-through shapes), never re-derived
# floats, and conservation is asserted on every line.
#
# What the class is (DECISIONS.md section 21): the 1.5x vault has
# MORE cushion than the 2x, not less. The user locks C = notional
# in BTC either way; the hedge provider locks C in the 2x class
# (floor -50%) and 2C in the 1.5x class (floor -66.7%). The cost
# is HP capital efficiency: funding is charged on notional in
# both classes, so the same funding sats sit on double the lock.
# This script prices exactly that trade under stress: where each
# class stops paying the peg, who absorbs the rest (HP, fund,
# holder deductible, holder haircut), what a roll top-up demands
# from the HP, and what the 301-step grid choice costs in
# settlement deviation against a 50 bp grid.

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype"))

import insurance  # noqa: E402
import lifecycle  # noqa: E402
import mining_fee_pass_through as mfp  # noqa: E402

P0 = 9_000_000            # 90,000.00 per BTC, design scenario
MINT = 1_000_000          # 10,000.00 notional, cents
C = lifecycle.collateral_sats(P0, MINT)
TOTAL = {"2x": 2 * C, "1.5x": 3 * C}
HP_LOCK = {"2x": C, "1.5x": 2 * C}
FUND_SATS = C * 500 // 10_000   # fund at the 5% target, held in BTC
WEEK = lifecycle.MATURITY_SECONDS


def cents(sats, price_cents):
    """Value of sats at a price, cents, floored."""
    return sats * price_cents // lifecycle.SATS_PER_BTC


def bp_of_notional(value_cents):
    return value_cents * 10_000 // MINT


def gap_row(cls, drop_bps):
    """Instant gap inside one cycle, no roll got in first."""
    p1 = P0 * (10_000 - drop_bps) // 10_000
    cet = lifecycle.cet_for_price(P0, MINT, TOTAL[cls], p1,
                                  leverage_class=cls)
    if cet is not None:
        assert cet["user_sats"] + cet["hp_sats"] == TOTAL[cls]
        return {"class": cls, "drop_bps": drop_bps, "path": "CET",
                "holder_cents": cents(cet["user_sats"], p1),
                "hp_cents": cents(cet["hp_sats"], p1),
                "fund_sats": 0, "deductible_sats": 0,
                "residual_sats": 0}
    # Below the floor: tail CET 301 pays the whole vault on
    # L1 (TOTAL below); the fund/deductible/haircut lines are
    # the insurance obligation on top of it, not a substitute
    # for a missing CET.
    owed, deductible, shortfall = insurance.gap_obligation_sats(
        MINT, p1, TOTAL[cls])
    fund_pays = min(shortfall, FUND_SATS)
    residual = shortfall - fund_pays
    if shortfall > 0:
        # Every satoshi owed is named: collateral, holder first
        # loss, fund, or the holder haircut. Nothing vanishes.
        assert TOTAL[cls] + deductible + fund_pays + residual == owed
    return {"class": cls, "drop_bps": drop_bps, "path": "gap",
            "holder_cents": cents(TOTAL[cls] + fund_pays, p1),
            "hp_cents": 0, "fund_sats": fund_pays,
            "deductible_sats": deductible,
            "residual_sats": residual}


def roll_row(cls, drop_bps, fee_rate=20, cap=20, funding_bps=300):
    """One weekly roll at a stated move, full who-pays lines."""
    p1 = P0 * (10_000 - drop_bps) // 10_000
    cet = lifecycle.cet_for_price(P0, MINT, TOTAL[cls], p1,
                                  leverage_class=cls)
    if cet is None:
        return None
    new_c = lifecycle.collateral_sats(p1, MINT)
    hp_side = new_c if cls == "2x" else 2 * new_c
    user_top = max(0, new_c - cet["user_sats"])
    user_excess = max(0, cet["user_sats"] - new_c)
    hp_top = max(0, hp_side - cet["hp_sats"])
    hp_excess = max(0, cet["hp_sats"] - hp_side)
    # The successor is funded exactly, from shares plus top-ups.
    assert cet["user_sats"] + user_top - user_excess == new_c
    assert cet["hp_sats"] + hp_top - hp_excess == hp_side
    funding, _ = insurance.stability_accrual(C, funding_bps, WEEK)
    fund_share = funding * 20 // 100
    shape = "roll_topup_3in_1out" if (user_top or hp_top) \
        else "roll_withdraw_2in_2out"
    cet_shape = "cet_floor_1in_1out" if cet["hp_sats"] == 0 \
        else "cet_1in_2out"
    lines = [mfp.mining_surcharge(s, fee_rate, cap)
             for s in (cet_shape, shape)]
    for line in lines:
        assert line["holder_reimburses_hp_sats"] \
            + line["hp_bears_above_cap_sats"] \
            == line["miner_fee_sats"]
    return {"class": cls, "drop_bps": drop_bps, "p1": p1,
            "user_top_up": user_top, "user_excess": user_excess,
            "hp_top_up": hp_top, "hp_excess": hp_excess,
            "funding_sats": funding, "funding_to_fund": fund_share,
            "funding_to_hp": funding - fund_share,
            "roll_fee_sats": insurance.roll_fee_sats(new_c, None, 0),
            "mining_holder": sum(x["holder_reimburses_hp_sats"] for x in lines),
            "mining_hp_above_cap": sum(x["hp_bears_above_cap_sats"] for x in lines),
            "mining_miners": sum(x["miner_fee_sats"] for x in lines)}


def grid_deviation(cls):
    """Worst holder settlement deviation over the CET band: the
    CET pays at the grid price, the holder lives at the true one.
    Scanned every 10 bp of P0; deviation in bp of notional."""
    worst = 0
    for bps in range(3_000, 20_001, 10):
        p1 = P0 * bps // 10_000
        cet = lifecycle.cet_for_price(P0, MINT, TOTAL[cls], p1,
                                      leverage_class=cls)
        if cet is None:
            continue
        dev = abs(bp_of_notional(cents(cet["user_sats"], p1))
                  - 10_000)
        worst = max(worst, dev)
    return worst


def main():
    print(f"scenario P0={P0} cents mint={MINT} cents C={C} sats "
          f"fund_at_target={FUND_SATS} sats (5% of notional, BTC)")
    print("\n== instant gap, no roll first (holder recovery and "
          "who absorbs) ==")
    for drop in (5_000, 6_000, 6_500, 7_000, 8_000):
        for cls in ("2x", "1.5x"):
            r = gap_row(cls, drop)
            print(f"-{drop/100:.0f}% {cls:4s} {r['path']:3s} "
                  f"holder {r['holder_cents']/MINT*100:6.2f}% of "
                  f"notional  HP {r['hp_cents']/MINT*100:6.2f}%  "
                  f"fund {r['fund_sats']} sats  deductible "
                  f"{r['deductible_sats']}  haircut "
                  f"{r['residual_sats']} sats")
    print("\n== weekly roll who-pays (3% funding, 20 sat/vB, "
          "cap 20; spike line at 100) ==")
    for drop in (3_000, 5_000, 6_000):
        for cls in ("2x", "1.5x"):
            r = roll_row(cls, drop)
            if r is None:
                print(f"-{drop/100:.0f}% {cls:4s} no grid CET: "
                      f"roll refused, tail 301 / gap path")
                continue
            spike = roll_row(cls, drop, fee_rate=100)
            print(f"-{drop/100:.0f}% {cls:4s} HP top-up "
                  f"{r['hp_top_up']} sats "
                  f"({cents(r['hp_top_up'], r['p1'])/MINT*100:.1f}% "
                  f"of notional at P1)  user top-up "
                  f"{r['user_top_up']} excess {r['user_excess']}  "
                  f"funding {r['funding_sats']} (fund "
                  f"{r['funding_to_fund']} / HP {r['funding_to_hp']})"
                  f"  roll fee {r['roll_fee_sats']}  mining holder "
                  f"{r['mining_holder']} miners {r['mining_miners']}"
                  f"; at 100 sat/vB holder still "
                  f"{spike['mining_holder']}, HP above cap "
                  f"{spike['mining_hp_above_cap']}")
    print("\n== grid deviation, worst holder error in band ==")
    for cls in ("2x", "1.5x"):
        print(f"{cls}: {grid_deviation(cls)} bp of notional "
              f"(301 grid CETs + tails 301/302 = 303 outcomes "
              f"both classes; 2x step 50 bp, "
              f"1.5x step 500/9 = 55.6 bp)")
    print("\n== HP capital efficiency, flat price ==")
    for funding_bps in (300, 1_200):
        year, _ = insurance.stability_accrual(
            C, funding_bps, 365 * 86_400)
        hp_share = year - year * 20 // 100
        for cls in ("2x", "1.5x"):
            print(f"funding {funding_bps} bp/yr {cls:4s} HP share "
                  f"{hp_share} sats/yr on lock {HP_LOCK[cls]} = "
                  f"{hp_share/HP_LOCK[cls]*100:.2f}% of lock "
                  f"(before BTC risk, mining reimbursed to cap)")
    print("\n== HP top-up capital, -30% rolls in a row ==")
    for cls in ("2x", "1.5x"):
        p, total_c, tops = P0, C, []
        for _ in range(3):
            p1 = p * 7_000 // 10_000
            total = 2 * total_c if cls == "2x" else 3 * total_c
            cet = lifecycle.cet_for_price(p, MINT, total, p1,
                                          leverage_class=cls)
            new_c = lifecycle.collateral_sats(p1, MINT)
            side = new_c if cls == "2x" else 2 * new_c
            tops.append(max(0, side - cet["hp_sats"]))
            p, total_c = p1, new_c
        print(f"{cls}: top-ups {tops} sats, price ends at "
              f"{p/P0*100:.1f}% of P0, peg intact each roll, "
              f"HP lock now "
              f"{total_c if cls == '2x' else 2 * total_c} sats")


if __name__ == "__main__":
    main()
