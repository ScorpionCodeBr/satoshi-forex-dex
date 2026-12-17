#!/usr/bin/env python3
"""Exhaustive property verification of the SFD vault payout math.

Phase 3 preparation (ROADMAP.md: "formal verification of the payout
and cross-rate formulas"), done locally ahead of that phase. This is
property verification over a broad deterministic grid -- it is NOT a
formal proof and NOT an independent audit; both Phase 3 audits and
any mainnet step remain future and owner-gated.

The oracle is the WHITEPAPER.md section 3.2 specification, computed
independently in exact rational arithmetic (fractions.Fraction):

  mint M (cents) at entry price P0 (cents/BTC) locks C = M/P0 BTC
  per side, total T = 2C; at settlement price P1 the user receives
  M/P1 BTC (worth M), the hedge provider (HP) receives the rest,
  and the HP return is 2*(P1/P0 - 1). Range [0.5x, 2.0x] P0 on a
  301-step, 0.5% CET grid; early roll at +-30% or at maturity.

No expected value below is produced by copying an integer formula
from prototype/lifecycle.py; every bound is derived from the spec
plus the stated rounding rule (floor collateral, round-half-up
settlement clamped to the vault total, floor fee), and the worst
measured error is printed for each property.

Usage: python3 scripts/verify_payout_properties.py
Exit 0 iff every property holds; nonzero with a counterexample
otherwise. Standard library only, deterministic.
"""

import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "prototype"))

import lifecycle  # noqa: E402

SATS = lifecycle.SATS_PER_BTC


class Results:
    """Per-property check counts, worst measured errors, failures."""

    def __init__(self):
        self.counts = {}
        self.worst = {}      # name -> (Fraction value, description)
        self.failures = []   # (property, counterexample text)

    def check(self, name, ok, counterexample=""):
        self.counts[name] = self.counts.get(name, 0) + 1
        if not ok and len(self.failures) < 20:
            self.failures.append((name, counterexample))
        return ok

    def measure(self, name, value, description):
        value = abs(Fraction(value))
        if name not in self.worst or value > self.worst[name][0]:
            self.worst[name] = (value, description)


def ceil_frac(x):
    return -((-x.numerator) // x.denominator)


def floor_frac(x):
    return x.numerator // x.denominator


# Grids: entry prices from 1 cent to 10^13 currency units per BTC,
# mints from 1 cent to 10^10 units. Vaults whose collateral floors
# to 0 sats are refused by lifecycle.mint itself, so the payout
# properties run on vaults with collateral >= 1 sat; the dust cases
# are counted separately.
P0_FULL = [1, 2, 3, 5, 7, 10, 17, 99, 100, 101, 999, 1_000, 12_345,
           100_000, 8_333_333, 9_000_000, 123_456_789, 10**12, 10**15]
MINT_FULL = [1, 2, 3, 7, 100, 9_999, 10_000, 1_000_000, 10**9, 10**12]
P0_REDUCED = [1, 3, 100, 8_333_333, 9_000_000, 10**12]
MINT_REDUCED = [1, 100, 1_000_000, 10**9]

# Settlement-price ratios (bps of P0) sweeping inside, on, and far
# beyond the [0.5x, 2.0x] range.
RATIO_BPS = [100, 500, 1_000, 2_500, 4_000, 4_900, 4_999, 5_000,
             5_001, 6_000, 6_900, 6_999, 7_000, 7_001, 9_000,
             10_000, 11_000, 12_900, 12_999, 13_000, 13_001, 15_000,
             19_000, 19_999, 20_000, 20_001, 25_000, 40_000, 100_000]


def p1_candidates(p0):
    """Deterministic settlement prices: ratio sweep plus the exact
    boundary prices 0.5x / 0.7x / 1.3x / 2.0x and +-1 cent."""
    prices = {max(1, (p0 * bps + 5_000) // 10_000) for bps in RATIO_BPS}
    for num, den in ((1, 2), (7, 10), (13, 10), (2, 1)):
        exact = Fraction(p0 * num, den)
        for base in (floor_frac(exact), ceil_frac(exact)):
            for delta in (-1, 0, 1):
                if base + delta >= 1:
                    prices.add(base + delta)
    return sorted(prices)


def check_constants(r):
    # Spec constants (whitepaper sections 3.2/4.1): 301 grid
    # CETs of 0.5% from 0.5x reach exactly 2.0x, plus the
    # enumerated tails 301/302 (303 outcomes; their splits
    # are verified in verify_lifecycle_properties.py); roll
    # trigger +-30%.
    r.check("constants", lifecycle.CET_COUNT == 301)
    r.check("constants", lifecycle.TAIL_BELOW_FLOOR_STEP == 301
            and lifecycle.TAIL_ABOVE_CAP_STEP == 302
            and lifecycle.OUTCOME_COUNT == 303)
    r.check("constants", lifecycle.RANGE_MIN_BPS == 5_000)
    r.check("constants", lifecycle.CET_STEP_BPS == 50)
    r.check("constants",
            lifecycle.RANGE_MIN_BPS
            + (lifecycle.CET_COUNT - 1) * lifecycle.CET_STEP_BPS
            == 20_000)
    r.check("constants", lifecycle.ROLL_TRIGGER_BPS == 3_000)
    r.check("constants", SATS == 100_000_000)


def check_vault(r, p0, mint):
    """Collateral, settlement, clamp, monotonicity, HP 2x."""
    exact_coll = Fraction(mint * SATS, p0)   # C = M/P0, in sats
    coll = lifecycle.collateral_sats(p0, mint)
    if coll == 0:
        # Dust vault: mint() refuses it; count and move on.
        r.check("dust_collateral_refused_at_mint_layer", exact_coll < 1,
                f"p0={p0} mint={mint} coll=0 but exact C={exact_coll}")
        return
    total = 2 * coll

    # 6. Collateral is the floor of exact M/P0: never above exact,
    #    less than 1 sat below it.
    r.check("collateral_floor", 0 <= exact_coll - coll < 1,
            f"p0={p0} mint={mint} coll={coll} exact={exact_coll}")
    r.measure("collateral_floor", exact_coll - coll,
              f"p0={p0} mint={mint}")

    # 6b. At the floor price P1 = P0/2 the exact user claim is
    #     M/(P0/2) = 2C_exact; the locked total is 2*floor(C_exact),
    #     so the worst possible shortfall is 2*frac(C_exact) < 2
    #     sats. Measure the actual worst over the grid.
    exact_user_at_floor = Fraction(mint * SATS, 1) / Fraction(p0, 2)
    shortfall = exact_user_at_floor - total
    r.check("floor_shortfall_lt_2_sats", 0 <= shortfall < 2,
            f"p0={p0} mint={mint} shortfall={shortfall} sats")
    r.measure("floor_shortfall_lt_2_sats", shortfall,
              f"p0={p0} mint={mint}")

    prev_user = prev_hp = None
    for p1 in p1_candidates(p0):
        user, hp = lifecycle.settle_sats(total, mint, p1)
        exact_user = Fraction(mint * SATS, p1)   # M/P1 in sats

        # 1. Conservation and non-negativity, at every price.
        r.check("conservation", user + hp == total and user >= 0
                and hp >= 0,
                f"p0={p0} mint={mint} p1={p1} user={user} hp={hp} "
                f"total={total}")

        # 4. Monotonicity in P1.
        if prev_user is not None:
            r.check("monotonicity", user <= prev_user
                    and hp >= prev_hp,
                    f"p0={p0} mint={mint} p1={p1} user {prev_user}"
                    f"->{user} hp {prev_hp}->{hp}")
        prev_user, prev_hp = user, hp

        # 3. Clamp: whenever the exact claim reaches the vault
        #    total the user gets the whole vault and HP gets 0;
        #    the user never exceeds the total.
        r.check("clamp_never_above_total", user <= total,
                f"p0={p0} mint={mint} p1={p1} user={user} "
                f"total={total}")
        if exact_user >= total:
            r.check("clamp_at_floor", user == total and hp == 0,
                    f"p0={p0} mint={mint} p1={p1} user={user} "
                    f"hp={hp} total={total} exact={exact_user}")

        # 2. Peg accuracy when unclamped: round-half-up of the
        #    exact claim is within 1/2 sat; the bound asserted is
        #    the looser 1 sat. The user value at P1 is then within
        #    (1 sat * P1) of M cents.
        if exact_user < total:
            err = abs(user - exact_user)
            r.check("peg_accuracy_sats", err <= 1,
                    f"p0={p0} mint={mint} p1={p1} user={user} "
                    f"exact={exact_user} err={err}")
            r.measure("peg_accuracy_sats", err,
                      f"p0={p0} mint={mint} p1={p1}")
            value_err_cents = abs(Fraction(user * p1, SATS) - mint)
            r.check("peg_accuracy_value",
                    value_err_cents <= Fraction(p1, SATS),
                    f"p0={p0} mint={mint} p1={p1} value err "
                    f"{value_err_cents} cents")
            r.measure("peg_accuracy_value", value_err_cents,
                      f"p0={p0} mint={mint} p1={p1}")
        elif Fraction(p0, 2) <= p1:
            # Clamped inside the range: the peg shortfall is the
            # collateral-floor shortfall, < 2 sats (see 6b).
            err = exact_user - user
            r.check("peg_clamped_shortfall", 0 <= err < 2,
                    f"p0={p0} mint={mint} p1={p1} shortfall={err}")
            r.measure("peg_clamped_shortfall", err,
                      f"p0={p0} mint={mint} p1={p1}")

        # 5. HP 2x return inside the range. The HP sats error vs
        #    the exact spec share 2C_exact - M/P1 is bounded by
        #    2*frac(C_exact) (collateral floor) + 1/2 sat (user
        #    rounding) < 2.5 sats, so the return error is bounded
        #    by 2.5 sats valued at P1, relative to the M invested.
        if Fraction(p0, 2) <= p1 <= 2 * p0:
            hp_return = Fraction(hp * p1, SATS * mint) - 1
            spec_return = 2 * (Fraction(p1, p0) - 1)
            err = abs(hp_return - spec_return)
            bound = Fraction(5, 2) * p1 / (SATS * mint)
            r.check("hp_2x_return", err <= bound,
                    f"p0={p0} mint={mint} p1={p1} return={hp_return} "
                    f"spec={spec_return} err={err} bound={bound}")
            r.measure("hp_2x_return", err,
                      f"p0={p0} mint={mint} p1={p1}")
            if bound > 0:
                r.measure("hp_2x_return_frac_of_bound", err / bound,
                          f"p0={p0} mint={mint} p1={p1}")


def check_cet_grid(r, p0, mint):
    """7. Every CET step: price, conservation, monotonicity, peg."""
    coll = lifecycle.collateral_sats(p0, mint)
    if coll == 0:
        return
    total = 2 * coll
    prev_user = None
    for step in range(lifecycle.CET_COUNT):
        cet = lifecycle.cet_payout(p0, mint, total, step)
        exact_price = Fraction(p0 * cet["price_bps"], 10_000)
        # CET price in cents is the exact grid price rounded to a
        # whole cent: within 1 cent (in fact within 1/2).
        err = abs(cet["price_cents"] - exact_price)
        r.check("cet_price_cents", err <= 1,
                f"p0={p0} step={step} price_cents="
                f"{cet['price_cents']} exact={exact_price}")
        r.measure("cet_price_cents", err, f"p0={p0} step={step}")
        r.check("cet_conservation",
                cet["user_sats"] + cet["hp_sats"] == total
                and cet["user_sats"] >= 0 and cet["hp_sats"] >= 0,
                f"p0={p0} mint={mint} step={step} cet={cet}")
        if prev_user is not None:
            r.check("cet_monotonicity",
                    cet["user_sats"] <= prev_user,
                    f"p0={p0} mint={mint} step={step} user "
                    f"{prev_user}->{cet['user_sats']}")
        prev_user = cet["user_sats"]
        # Peg at the CET's own price (spec claim M/price_cents).
        exact_user = Fraction(mint * SATS, cet["price_cents"])
        if exact_user < total:
            err = abs(cet["user_sats"] - exact_user)
            r.check("cet_peg_accuracy", err <= 1,
                    f"p0={p0} mint={mint} step={step} user="
                    f"{cet['user_sats']} exact={exact_user}")
            r.measure("cet_peg_accuracy", err,
                      f"p0={p0} mint={mint} step={step}")


def check_cet_selection(r, p0, mint):
    """7b. cet_for_price, GRID-only on purpose: None outside
    [0.5x, 2.0x] (outcome_for_price maps those prices to tails
    301/302), nearest step inside. Bound: half a step (25 bps)
    plus <1 bp of integer-bps quantisation of the price ratio before step rounding."""
    coll = lifecycle.collateral_sats(p0, mint)
    if coll == 0:
        return
    total = 2 * coll
    for p1 in p1_candidates(p0):
        cet = lifecycle.cet_for_price(p0, mint, total, p1)
        inside = Fraction(p0, 2) <= p1 <= 2 * p0
        if not inside:
            r.check("cet_selection_outside_none", cet is None,
                    f"p0={p0} mint={mint} p1={p1} cet={cet}")
            continue
        if not r.check("cet_selection_inside", cet is not None,
                       f"p0={p0} mint={mint} p1={p1} cet=None"):
            continue
        exact_bps = Fraction(p1 * 10_000, p0)
        err = abs(cet["price_bps"] - exact_bps)
        r.check("cet_selection_nearest", err <= 26,
                f"p0={p0} mint={mint} p1={p1} step_bps="
                f"{cet['price_bps']} exact_bps={exact_bps} "
                f"err={err}")
        r.measure("cet_selection_nearest", err,
                  f"p0={p0} mint={mint} p1={p1}")


def check_roll_trigger(r, p0s):
    """8. Roll due exactly at >=1.30x / <=0.70x (Fraction-exact
    boundaries, +-1 cent) or at/after maturity; false strictly
    inside before maturity."""
    maturity = 1_800_000_000
    for p0 in p0s:
        for p1 in p1_candidates(p0):
            spec_due = (Fraction(p1) >= Fraction(13, 10) * p0
                        or Fraction(p1) <= Fraction(7, 10) * p0)
            for signed_at, matured in ((maturity - 1, False),
                                       (maturity, True),
                                       (maturity + 86_400, True)):
                got = lifecycle.roll_due(p0, p1, signed_at, maturity)
                r.check("roll_trigger", got == (spec_due or matured),
                        f"p0={p0} p1={p1} signed_at={signed_at} "
                        f"got={got} spec={spec_due or matured}")


def check_fees(r):
    """9. Fee is the floor of amount*bps/10000: at most the exact
    fee, more than exact-1, zero cases included."""
    amounts = [0, 1, 2, 99, 100, 9_999, 10_000, 1_000_000, 10**9,
               10**12, 21_000_000 * SATS]
    for amount in amounts:
        for bps in (0, 1, 10, 50, 100, 9_999, 10_000, 20_000):
            fee = lifecycle.fee_sats(amount, bps)
            exact = Fraction(amount * bps, 10_000)
            r.check("fee_floor", fee <= exact < fee + 1,
                    f"amount={amount} bps={bps} fee={fee} "
                    f"exact={exact}")
            r.measure("fee_floor", exact - fee,
                      f"amount={amount} bps={bps}")


def check_cross_rate(r):
    """10. Cross-rate arithmetic (whitepaper section 3.4): the
    SATEUR/SATUSD rate is (BTC/USD)/(BTC/EUR). Constructed from the
    spec, since the code has no cross function: a user payout that
    holds the EUR peg is worth mint_eur * cross in USD cents, up to
    the half-satoshi payout rounding valued at the USD price (and
    symmetrically). This is the arithmetic the AMM centre relies
    on."""
    price_pairs = [(9_000_000, 8_333_333), (100, 99), (1, 3),
                   (123_456_789, 98_765_432), (10**12, 9 * 10**11),
                   (9_000_000, 9_000_000)]
    for p_usd, p_eur in price_pairs:
        cross = Fraction(p_usd, p_eur)  # USD cents per EUR cent
        r.check("cross_rate_identity", cross * p_eur == p_usd,
                f"p_usd={p_usd} p_eur={p_eur} cross={cross}")
        for mint_eur in (1, 100, 10_000, 1_000_000, 10**9):
            coll = lifecycle.collateral_sats(p_eur, mint_eur)
            if coll == 0:
                continue
            user, _hp = lifecycle.settle_sats(2 * coll, mint_eur,
                                              p_eur)
            value_usd_cents = Fraction(user * p_usd, SATS)
            err = abs(value_usd_cents - mint_eur * cross)
            bound = Fraction(p_usd, 2 * SATS)  # half a sat at P_usd
            r.check("cross_rate_peg_consistency", err <= bound,
                    f"p_usd={p_usd} p_eur={p_eur} mint_eur="
                    f"{mint_eur} err={err} bound={bound}")
            r.measure("cross_rate_peg_consistency", err,
                      f"p_usd={p_usd} p_eur={p_eur} "
                      f"mint_eur={mint_eur}")
        for mint_usd in (1, 100, 10_000, 1_000_000, 10**9):
            coll = lifecycle.collateral_sats(p_usd, mint_usd)
            if coll == 0:
                continue
            user, _hp = lifecycle.settle_sats(2 * coll, mint_usd,
                                              p_usd)
            value_eur_cents = Fraction(user * p_eur, SATS)
            err = abs(value_eur_cents - mint_usd / cross)
            bound = Fraction(p_eur, 2 * SATS)
            r.check("cross_rate_peg_consistency", err <= bound,
                    f"p_usd={p_usd} p_eur={p_eur} mint_usd="
                    f"{mint_usd} err={err} bound={bound}")
            r.measure("cross_rate_peg_consistency", err,
                      f"p_usd={p_usd} p_eur={p_eur} "
                      f"mint_usd={mint_usd}")


def run_all(reduced=False):
    r = Results()
    p0s = P0_REDUCED if reduced else P0_FULL
    mints = MINT_REDUCED if reduced else MINT_FULL
    check_constants(r)
    for p0 in p0s:
        for mint in mints:
            check_vault(r, p0, mint)
            check_cet_grid(r, p0, mint)
            check_cet_selection(r, p0, mint)
    check_roll_trigger(r, p0s)
    check_fees(r)
    check_cross_rate(r)
    return r


def _fmt(frac):
    return f"{float(frac):.6g} (exact {frac})"


def main():
    r = run_all()
    total = sum(r.counts.values())
    print("SFD payout property verification "
          "(oracle: WHITEPAPER.md section 3.2, exact Fraction "
          "arithmetic)")
    for name in sorted(r.counts):
        line = f"  {name}: {r.counts[name]} checks"
        if name in r.worst:
            value, where = r.worst[name]
            line += f", worst measured error {_fmt(value)} at {where}"
        print(line)
    for name in sorted(set(r.worst) - set(r.counts)):
        value, where = r.worst[name]
        print(f"  {name}: worst measured {_fmt(value)} at {where}")
    print(f"  TOTAL: {total} checks, {len(r.failures)} failures")
    if r.failures:
        for name, counterexample in r.failures:
            print(f"FAIL {name}: {counterexample}", file=sys.stderr)
        return 1
    print("All properties hold on the grid. Honest limit: property "
          "verification over a grid is not a formal proof and not "
          "an independent audit (Phase 3).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
