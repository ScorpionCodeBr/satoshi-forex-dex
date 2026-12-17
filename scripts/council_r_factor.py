# SOL-03 corrected R factor council numbers (slice B12).
# Emulation, offline, no real funds. Amounts come from the real
# code -- lifecycle collateral/CET, insurance.gap_obligation_sats
# (owed, 50 bp deductible, shortfall) and the disabled candidate
# cap_ladder.corrected_redemption_factor -- never from algebra
# restated here. Declared scenario, not market data:
#
#   100 vaults x US$ 1,000 = US$ 100,000 supply (the tier-0 cap),
#   2x class, insurance fund 5% of supply held in BTC and valued
#   at the US$ 100,000 reference price before the crash, so the
#   fund falls with BTC exactly as the real sats balance would.
#
# Options priced:
#   A status quo (DECISIONS 18-19, 23): the gap vault burns, its
#     holder takes all collateral plus what the fund covers, and
#     bears the deductible and the uncovered residual. Other
#     bilateral vaults are untouched.
#   B global R (SOL-03, corrected form): the uncovered residual
#     is cut from the redemption value of the REMAINING supply.
#     For that cut to help anyone it must be a transfer to the
#     gap holders; a cut nobody receives is a pure penalty.
#   C ex-ante mutualisation: a fund big enough to pay the same
#     bill up front, priced so B is not compared with nothing.
#
# The agent cascade is incentive arithmetic, not a behavioural
# prediction: declared exit costs, holders who can act in a
# window act if staying costs more. Its point is the size of
# the gap between the haircut and the cost of leaving, in a
# Tier-1 system where no transaction spans independent 2-of-2
# CETs (DECISIONS 23), so the audit's atomic O(1) update has
# no carrier and a window always exists.

import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype" / "oracle"))

import cap_ladder  # noqa: E402
import insurance  # noqa: E402
import lifecycle  # noqa: E402

FACE_CENTS = 1_000_00        # US$ 1,000 per vault
VAULTS = 100                 # US$ 100,000 supply, tier-0 cap
P_REF = 100_000_00           # reference BTC price, cents
# 5% of supply at the reference price, in sats: US$ 5,000.
FUND_SATS = (VAULTS * FACE_CENTS * 5 // 100) \
    * lifecycle.SATS_PER_BTC // P_REF


def usd(sats, price_cents):
    return Fraction(sats * price_cents,
                    lifecycle.SATS_PER_BTC * 100)


def gap_ledger(gap_vaults, p0_cents, p1_cents, fund_sats=FUND_SATS):
    """Real-code gap bill for one cohort, conservation asserted.

    owed == collateral + deductible + fund_covered + uncovered
    whenever the shortfall is positive (insurance.py formula).
    Who pays, per line: hedge providers lose their whole side
    (HP leg 0, inside collateral), gap holders pay the
    deductible and, under A, the uncovered residual; the fund
    pays covered, out of fees past users paid in."""
    total = 2 * lifecycle.collateral_sats(p0_cents, FACE_CENTS)
    owed, deductible, shortfall = insurance.gap_obligation_sats(
        FACE_CENTS, p1_cents, total)
    owed, deductible, shortfall, total = (
        x * gap_vaults for x in (owed, deductible, shortfall, total))
    covered = min(fund_sats, shortfall)
    uncovered = shortfall - covered
    if shortfall > 0:
        assert owed == total + deductible + covered + uncovered
    return {"owed_sats": owed, "collateral_sats": total,
            "deductible_sats": deductible,
            "shortfall_sats": shortfall, "covered_sats": covered,
            "uncovered_sats": uncovered,
            "fund_sats": fund_sats, "p1_cents": p1_cents}


def homogeneous(r_bps):
    """Every vault opened at P_REF gaps together (correlated)."""
    p1 = P_REF * r_bps // 10_000
    led = gap_ledger(VAULTS, P_REF, p1)
    led["r"] = Fraction(r_bps, 10_000)
    led["supply_after_cents"] = 0   # every vault burned
    return led


def mixed(gap_vaults=25, p1_cents=40_000_00, safe_p0=70_000_00):
    """Staggered P0s: an old cohort gaps, a newer cohort is safe.

    Safe vaults at P0 US$ 70,000 sit at 0.571x -- above the 0.5x
    floor, CET user leg at peg (grid-quantised, read from the
    real CET code). Option B taxes exactly those vaults."""
    led = gap_ledger(gap_vaults, P_REF, p1_cents)
    safe_vaults = VAULTS - gap_vaults
    safe_total = 2 * lifecycle.collateral_sats(safe_p0, FACE_CENTS)
    cet = lifecycle.cet_for_price(safe_p0, FACE_CENTS, safe_total,
                                  p1_cents)
    assert cet is not None and cet["user_sats"] + cet["hp_sats"] \
        == safe_total
    remaining_cents = safe_vaults * FACE_CENTS
    upd = cap_ladder.corrected_redemption_factor(
        1, led["uncovered_sats"], remaining_cents, p1_cents)
    assert upd.liability_cut_units \
        + upd.uncovered_shortfall_units == upd.uncovered_value_units
    haircut_usd = upd.liability_cut_units / 100
    redeem_fee_sats = lifecycle.fee_sats(
        cet["user_sats"], lifecycle.REDEEM_FEE_BPS)
    led.update({
        "gap_vaults": gap_vaults, "safe_vaults": safe_vaults,
        "safe_cet_user_sats": cet["user_sats"],
        "safe_cet_hp_sats": cet["hp_sats"],
        "safe_collateral_sats": safe_total,
        "remaining_cents": remaining_cents,
        "r_new": upd.r_new,
        "haircut_usd": haircut_usd,
        "haircut_per_safe_usd": haircut_usd / safe_vaults,
        "redeem_fee_usd": usd(redeem_fee_sats, p1_cents),
        # Network fee at which leaving stops paying, per vault.
        "breakeven_network_sats": Fraction(
            (haircut_usd / safe_vaults
             - usd(redeem_fee_sats, p1_cents)) * 100
            * lifecycle.SATS_PER_BTC, p1_cents),
        # C: fund that would have paid the whole shortfall,
        # as % of supply at the reference price.
        "fund_needed_pct_ref": Fraction(
            led["shortfall_sats"] * P_REF * 100,
            lifecycle.SATS_PER_BTC * VAULTS * FACE_CENTS),
    })
    # B as a transfer conserves: safe holders pay exactly what
    # gap holders receive; nobody else is in the ledger.
    assert led["haircut_usd"] == usd(led["uncovered_sats"], p1_cents) \
        - upd.uncovered_shortfall_units / 100
    return led


def cascade(led, per_round=25):
    """Safe agents leave while staying costs more than leaving.

    Declared exit costs: the decided 0.10% redeem fee (real
    code, in `led`) plus a network fee spread deterministically
    from 0.02% to 0.50% of face -- a declared stress spread,
    not a measured fee market. Each round `per_round` holders
    can act (no atomic carrier in Tier 1); the same uncovered
    bill is then re-spread over whoever remains, which is the
    bank-run arithmetic R was supposed to remove."""
    safe = led["safe_vaults"]
    costs = [led["redeem_fee_usd"]
             + Fraction(FACE_CENTS, 100)
             * Fraction(2 + 48 * i // max(1, safe - 1), 10_000)
             for i in range(safe)]
    remaining, rounds = list(range(safe)), []
    while remaining:
        haircut = led["haircut_usd"] / len(remaining)
        actors = remaining[:per_round]
        leaving = [i for i in actors if costs[i] < haircut]
        rounds.append({"remaining_before": len(remaining),
                       "haircut_per_holder_usd": haircut,
                       "left": len(leaving)})
        if not leaving:
            break
        remaining = [i for i in remaining if i not in set(leaving)]
    return {"rounds": rounds, "remaining": len(remaining),
            "max_exit_cost_usd": max(costs)}


def main():
    print("100 vaults x US$1,000, 2x, fund 5% in BTC at US$100k "
          f"({FUND_SATS:,} sats), real CET/insurance/R code")
    print("\nHomogeneous gap (all P0 = 100k; supply after = 0):")
    print("r      collateral  deductible  fund-pays  uncovered  "
          "holder-gets  fund-needed-pre")
    for r_bps in (4_850, 4_000, 3_000, 2_500):
        x = homogeneous(r_bps)
        p1 = x["p1_cents"]
        need = Fraction(x["shortfall_sats"] * P_REF * 100,
                        lifecycle.SATS_PER_BTC * VAULTS * FACE_CENTS)
        print(f"{float(x['r']):.3f}  "
              f"{float(usd(x['collateral_sats'], p1)):10.0f}  "
              f"{float(usd(x['deductible_sats'], p1)):10.0f}  "
              f"{float(usd(x['covered_sats'], p1)):9.0f}  "
              f"{float(usd(x['uncovered_sats'], p1)):9.0f}  "
              f"{float(usd(x['collateral_sats'] + x['covered_sats'], p1)):11.0f}  "
              f"{float(need):13.2f}%")
    print("R has no base here: remaining supply is 0 and the "
          "candidate refuses supply <= 0; applied pre-burn it "
          "re-cuts a liability the burn already extinguished.")

    m = mixed()
    p1 = m["p1_cents"]
    print("\nMixed cohorts: 25 gap (P0 100k), 75 safe (P0 70k, "
          "0.571x), P1 = 40k")
    print(f"  gap bill US$: collateral "
          f"{float(usd(m['collateral_sats'], p1)):.0f}, deductible "
          f"{float(usd(m['deductible_sats'], p1)):.0f}, fund pays "
          f"{float(usd(m['covered_sats'], p1)):.0f}, uncovered "
          f"{float(usd(m['uncovered_sats'], p1)):.0f} "
          f"(owed {float(usd(m['owed_sats'], p1)):.0f})")
    print(f"  safe CET user leg per vault: "
          f"US$ {float(usd(m['safe_cet_user_sats'], p1)):.2f} "
          f"(peg, grid-quantised); safe collateral "
          f"US$ {float(usd(m['safe_collateral_sats'], p1)):.0f}")
    print(f"  B: R = {float(m['r_new']):.6f}; haircut per safe "
          f"vault US$ {float(m['haircut_per_safe_usd']):.2f} "
          f"({float(m['haircut_per_safe_usd'] / 10):.3f}% of face) "
          f"vs redeem fee US$ {float(m['redeem_fee_usd']):.2f}; "
          f"leaving pays until the network fee alone reaches "
          f"{float(m['breakeven_network_sats']):,.0f} sats/vault")
    print(f"  B permanent: R never restores, so a new US$1,000 "
          f"vault minted after the event carries a US$ "
          f"{float(m['r_new'] * 1000):.2f} claim at par cost, or "
          f"new vaults are exempt and R is not global")
    print(f"  B recipient problem: a CET total is fixed, so "
          f"cutting the user leg by US$ "
          f"{float(m['haircut_per_safe_usd']):.2f} pays that "
          f"vault's hedge provider, not the gap holder; paying "
          f"the gap holder needs a third output no pre-signed "
          f"CET has")
    print(f"  C: fund that pays this bill ex ante = "
          f"{float(m['fund_needed_pct_ref']):.2f}% of supply "
          f"pre-crash (5% target today; 1.86/yr income, "
          f"DECISIONS 22 scenario)")
    c = cascade(m)
    print(f"  cascade (max declared exit cost US$ "
          f"{float(c['max_exit_cost_usd']):.2f}/vault):")
    for rnd in c["rounds"]:
        print(f"    remaining {rnd['remaining_before']:3d}, "
              f"haircut/holder US$ "
              f"{float(rnd['haircut_per_holder_usd']):8.2f}, "
              f"left {rnd['left']}")
    print(f"    remaining at end: {c['remaining']} -- the bill "
          f"concentrates on whoever is slowest, the exact "
          f"outcome DECISIONS 18 rejected for snapshots")
    print("\nNot proved: behaviour, fee markets, or that any "
          "keeper could collect B at all -- pre-signed CETs fix "
          "the user leg, so keeper-side R is bypassed on L1.")


if __name__ == "__main__":
    main()
