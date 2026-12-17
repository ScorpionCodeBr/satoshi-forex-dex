#!/usr/bin/env python3
"""Exhaustive property verification of the SFD insurance math.

Phase 3 preparation (ROADMAP.md: formal verification), third
part, done locally ahead of that phase and mirroring
scripts/verify_payout_properties.py and
scripts/verify_amm_properties.py. This is property verification
over a broad deterministic grid -- it is NOT a formal proof and
NOT an independent audit; both Phase 3 audits and any mainnet
step remain future and owner-gated.

The oracle is the specification, not the implementation:

- WHITEPAPER.md section 7: insurance is per currency, each fund
  targets 5% of that currency's supply, funded by 50% of
  mint/redeem fees plus 20% of the stability fee; the stability
  fee to the hedge provider is 1-8% APY, default 3% (worked
  example: EUR 10,000 over 30 days at 3% is EUR 24.66); the
  protocol roll fee is 0.01% (1 bp) of successor collateral per
  roll, at most once per 7 days per vault lineage, floor-50% to
  the fund and the remainder to the executing keeper. Section 8
  restates the same parameters.
- DECISIONS.md section 5: the roll fee is 1 bp of the successor
  collateral per side, floor-rounded with a 0-sat floor (dust
  vaults pay nothing, no minimum), charged at most once per
  7 days per lineage and at most 52 charges in any rolling
  365-day window (literal 52 bps/year ceiling; 2026-12-17
  audit P4). The stability fee accumulates as an exact
  rational per vault (sub-satoshi remainder carried), so
  accrual cadence cannot floor it away (audit P2/G2).
- DECISIONS.md section 12: in-kind cents (the insured
  currency's own token) count zero toward coverage and the 5%
  target and are never converted into sats; they are spent
  only in kind, in the same currency.
- DECISIONS.md section 18: one draw's uncovered sats are
  allocated per holder by largest-remainder exact-sum over the
  event-time snapshot -- allocations sum to exactly the
  uncovered amount, every holder is within < 1 sat of the exact
  pro-rata share, the residual is 0 <= R < holder count, no
  minimum and no dust exemption; reporting only, nobody is
  debited. Note the allocation is in sats against balances in
  cents, so no "allocation <= balance" bound exists or is
  asserted; the bound is allocation <= uncovered (exact sum
  plus non-negativity).
- DECISIONS.md section 19: the only drawable sats obligation
  is the derived gap-settlement shortfall -- owed =
  ceil(burned * 10^8 / p1) (ceiling, so the holder is never
  short a fraction), deductible = floor(50 bps of owed)
  (holder first loss, floor so it never exceeds 50 bps of
  what is owed), shortfall = max(0, owed - total collateral -
  deductible); a zero shortfall creates no obligation.
  draw_in_kind pays only the uncovered residual, only after
  the same obligation's sats draw, single-shot, into escrow.

Where a spec formula itself is the oracle (the 1 bp roll fee,
the stability accrual floor(collateral * rate * elapsed /
(10000 * 365 * 86400)) stated in the insurance.py header for
whitepaper section 7, and the section 19 owed/deductible
rounding), it is asserted as exact-rational bounds
(fee <= exact < fee + 1, owed - 1 < exact <= owed), never by
copying the integer expression from prototype/insurance.py.
Everything else is a spec-level invariant: exact-sum,
non-negativity, monotonicity, bounds, rounding-remainder
bounds, conservation identities, refusal atomicity.

In-kind coverage here is partial, honestly: credit_in_kind is
exercised on a keeper over an empty engine (conservation,
per-currency segregation, no sats balance moves, counted zero,
refusal atomicity), and draw / draw_in_kind refusals on
malformed or unknown obligation references are checked for
atomicity. A successful draw_in_kind is NOT exercised: it
needs a journaled gap-settlement obligation, whose setup
(signed oracle rounds, mint, gap settlement) is the fixture of
prototype/tests/test_gap_draw_authorization.py, not a clean
reach from here. The pure functions (roll fee, stability fee,
gap obligation, haircut allocation) are verified over the
full grid.

Usage: python3 scripts/verify_insurance_properties.py
Exit 0 iff every property holds; nonzero with a counterexample
otherwise. Standard library only, deterministic.
"""

import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "prototype"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype" / "oracle"))

import engine  # noqa: E402
import insurance  # noqa: E402

SATS = 100_000_000
YEAR = 365 * 86_400
WEEK = 7 * 86_400


class Results:
    """Per-property check counts, worst measured values, failures.

    Refusals are counted separately (self.refusals) and never
    counted as passes of a property; only the atomicity of a
    refusal is a check."""

    def __init__(self):
        self.counts = {}
        self.worst = {}       # name -> (Fraction, description), max |.|
        self.worst_max = {}   # name -> (Fraction, description), signed max
        self.worst_min = {}   # name -> (Fraction, description), signed min
        self.refusals = {}    # kind -> count
        self.failures = []    # (property, counterexample text)

    def check(self, name, ok, counterexample=""):
        self.counts[name] = self.counts.get(name, 0) + 1
        if not ok and len(self.failures) < 20:
            self.failures.append((name, counterexample))
        return ok

    def measure(self, name, value, description):
        value = abs(Fraction(value))
        if name not in self.worst or value > self.worst[name][0]:
            self.worst[name] = (value, description)

    def measure_max(self, name, value, description):
        value = Fraction(value)
        if name not in self.worst_max or value > self.worst_max[name][0]:
            self.worst_max[name] = (value, description)

    def measure_min(self, name, value, description):
        value = Fraction(value)
        if name not in self.worst_min or value < self.worst_min[name][0]:
            self.worst_min[name] = (value, description)

    def refuse(self, kind):
        self.refusals[kind] = self.refusals.get(kind, 0) + 1


def check_constants(r):
    # Spec constants (whitepaper sections 7/8; DECISIONS.md
    # sections 5, 12, 19).
    r.check("constants", insurance.FUND_TARGET_BPS == 500)
    r.check("constants", insurance.FEE_FUND_PERCENT == 50)
    r.check("constants", insurance.STABILITY_FUND_PERCENT == 20)
    r.check("constants", insurance.STABILITY_MIN_BPS == 100
            and insurance.STABILITY_MAX_BPS == 800
            and insurance.STABILITY_DEFAULT_BPS == 300)
    r.check("constants", insurance.ROLL_FEE_BPS == 1
            and insurance.ROLL_FEE_FUND_PERCENT == 50)
    r.check("constants",
            insurance.ROLL_FEE_MIN_INTERVAL_SECONDS == WEEK)
    r.check("constants", insurance.SECONDS_PER_YEAR == YEAR)
    r.check("constants", insurance.GAP_DEDUCTIBLE_BPS == 50)
    r.check("constants", insurance.IN_KIND_COUNTED_PERCENT == 0)


# Collateral grid: dust around the 1 bp = 1 sat threshold
# (10,000 sats), round numbers, and up to the whole BTC supply.
COLLATERAL_FULL = [0, 1, 2, 99, 100, 999, 9_999, 10_000, 10_001,
                   19_999, 20_000, 99_999, 100_000, 111_111,
                   999_999, 1_000_000, 10_000_000, 123_456_789,
                   SATS, 21_000_000 * SATS]
COLLATERAL_REDUCED = [0, 1, 9_999, 10_000, 100_000, 1_000_000, SATS]


def check_roll_fee(r, reduced):
    """DECISIONS.md section 5 / whitepaper section 7: 1 bp of
    successor collateral, floor, 0-sat floor, at most one
    charge per 7 days per lineage."""
    now = 1_800_000_000
    collaterals = COLLATERAL_REDUCED if reduced else COLLATERAL_FULL
    # Gaps since the last charge, around the 7-day boundary.
    gaps = [None, -WEEK, -1, 0, 1, WEEK - 1, WEEK, WEEK + 1,
            2 * WEEK, 52 * WEEK]
    for coll in collaterals:
        exact = Fraction(coll, 10_000)  # 1 bp, spec rate
        for gap in gaps:
            last = None if gap is None else now - gap
            fee = insurance.roll_fee_sats(coll, last, now)
            where = f"coll={coll} gap={gap}"
            r.check("roll_fee_nonnegative", fee >= 0,
                    f"{where} fee={fee}")
            if gap is not None and gap < WEEK:
                # Inside the interval the roll is free, however
                # large the collateral (crisis rolls do not
                # compound the fee).
                r.check("roll_fee_free_inside_interval", fee == 0,
                        f"{where} fee={fee}")
            else:
                # Charged: floor of the exact 1 bp, never above
                # it, less than 1 sat below it.
                r.check("roll_fee_1bp_floor",
                        fee <= exact < fee + 1,
                        f"{where} fee={fee} exact={exact}")
                r.measure("roll_fee_1bp_floor", exact - fee, where)
        # Dust floor: below 10,000 sats the exact fee is under
        # 1 sat and the charge is 0; at 10,000 it is 1.
        fee = insurance.roll_fee_sats(coll, None, now)
        r.check("roll_fee_dust_floor",
                (fee == 0) == (coll < 10_000),
                f"coll={coll} fee={fee}")
    # Monotonicity in collateral (charged case).
    prev = None
    for coll in sorted(collaterals):
        fee = insurance.roll_fee_sats(coll, None, now)
        if prev is not None:
            r.check("roll_fee_monotonic_collateral", fee >= prev,
                    f"coll={coll} fee {prev}->{fee}")
        prev = fee
    # Splitting collateral across vaults never raises the total
    # fee, and loses less than 1 sat of flooring in aggregate
    # (floor subadditivity): fee(a)+fee(b) <= fee(a+b) <=
    # fee(a)+fee(b)+1.
    for a in collaterals:
        for b in collaterals:
            fa = insurance.roll_fee_sats(a, None, now)
            fb = insurance.roll_fee_sats(b, None, now)
            fab = insurance.roll_fee_sats(a + b, None, now)
            r.check("roll_fee_splitting_bounds",
                    fa + fb <= fab <= fa + fb + 1,
                    f"a={a} b={b} fa+fb={fa + fb} fab={fab}")
            r.measure_max("roll_fee_splitting_loss_sats",
                          fab - fa - fb, f"a={a} b={b}")
    # Annualised ceiling (section 5: literal 52 bps/year,
    # audit P4). Model the keeper's lineage rule -- charge
    # history recorded, last-charged moves only on a
    # positive fee -- under attempts every hour for three
    # years. No rolling (t-365d, t] window may hold more
    # than 52 charges (pre-fix weekly charges at t=0..364d
    # were 53 in the first year).
    coll = 100_000_000  # fee exactly 10,000 sats = 1 bp
    for attempt_step in (3_600, 86_400, WEEK):
        last = None
        history = []
        charges = 0
        total = 0
        t = 0
        while t < 3 * YEAR:
            fee = insurance.roll_fee_sats(
                coll, last, t, charge_history=history)
            if fee:
                charges += 1
                total += fee
                last = t
                history.append(t)
                in_window = sum(1 for c in history
                                if t - YEAR < c <= t)
                r.check("roll_fee_rolling_window_cap_52",
                        in_window <= 52,
                        f"step={attempt_step} t={t} "
                        f"in_window={in_window}")
            t += attempt_step
        first_year = sum(1 for c in history if c < YEAR)
        r.check("roll_fee_annual_charges_bounded",
                first_year <= 52,
                f"step={attempt_step} charges={first_year}")
        charges = first_year
        r.measure_max("roll_fee_annual_charges", charges,
                      f"attempt_step={attempt_step}s")
        r.measure_max("roll_fee_annual_bps",
                      Fraction(total * 10_000, coll),
                      f"attempt_step={attempt_step}s")


def check_stability_fee(r, reduced):
    """Whitepaper section 7: stability fee 1-8% APY, default
    3%; accrual is floor(collateral * rate * elapsed /
    (10000 * 365 * 86400)) on the user-side collateral (the
    stated rounding). The pure function does not validate the
    rate band -- accrue() does -- so monotonicity is checked
    across and beyond the band, and no refusal is asserted
    here."""
    collaterals = COLLATERAL_REDUCED if reduced else COLLATERAL_FULL
    rates = [100, 101, 300, 799, 800] if reduced else \
        [0, 1, 99, 100, 101, 250, 300, 500, 799, 800, 801, 10_000]
    elapsed_list = [0, 1, 3_600, 86_400, 30 * 86_400, YEAR] \
        if reduced else \
        [0, 1, 60, 3_600, 86_400, 7 * 86_400, 30 * 86_400,
         90 * 86_400, YEAR, 10 * YEAR]
    for coll in collaterals:
        for rate in rates:
            prev_elapsed_fee = None
            for elapsed in elapsed_list:
                fee = insurance.stability_fee_sats(coll, rate, elapsed)
                exact = Fraction(coll * rate * elapsed,
                                 10_000 * YEAR)
                where = f"coll={coll} rate={rate} elapsed={elapsed}"
                r.check("stability_fee_floor",
                        fee <= exact < fee + 1 and fee >= 0,
                        f"{where} fee={fee} exact={exact}")
                r.measure("stability_fee_floor", exact - fee, where)
                if prev_elapsed_fee is not None:
                    r.check("stability_fee_monotonic_elapsed",
                            fee >= prev_elapsed_fee,
                            f"{where} fee {prev_elapsed_fee}->{fee}")
                prev_elapsed_fee = fee
        # Zero collateral or zero elapsed pays zero at any rate.
        r.check("stability_fee_zero_cases",
                insurance.stability_fee_sats(0, 300, YEAR) == 0
                and insurance.stability_fee_sats(coll, 300, 0) == 0,
                f"coll={coll}")
    # Monotonicity in collateral and in rate.
    for rate in rates:
        prev = None
        for coll in sorted(collaterals):
            fee = insurance.stability_fee_sats(coll, rate, YEAR)
            if prev is not None:
                r.check("stability_fee_monotonic_collateral",
                        fee >= prev,
                        f"rate={rate} coll={coll} fee {prev}->{fee}")
            prev = fee
    for coll in collaterals:
        prev = None
        for rate in sorted(rates):
            fee = insurance.stability_fee_sats(coll, rate, YEAR)
            if prev is not None:
                r.check("stability_fee_monotonic_rate", fee >= prev,
                        f"coll={coll} rate={rate} fee {prev}->{fee}")
            prev = fee
    # One full year at rate R is R bps of collateral, floored:
    # the APY statement of section 7.
    for coll in collaterals:
        for rate in (100, 300, 800):
            fee = insurance.stability_fee_sats(coll, rate, YEAR)
            exact = Fraction(coll * rate, 10_000)
            r.check("stability_fee_annual_apy",
                    fee <= exact < fee + 1,
                    f"coll={coll} rate={rate} fee={fee} exact={exact}")
    # Whitepaper section 7 worked example, as a ratio: 30 days
    # at 3% on EUR 10,000 is EUR 24.66, i.e. 0.2466% of the
    # collateral value (30/365 * 3% = 0.246575...%). On a
    # 1 BTC collateral the floored fee must sit within 1 sat
    # of that exact share.
    fee = insurance.stability_fee_sats(SATS, 300, 30 * 86_400)
    exact = Fraction(SATS * 3 * 30, 100 * 365)
    r.check("stability_fee_whitepaper_example",
            fee <= exact < fee + 1
            and abs(Fraction(fee * 10_000, SATS)
                    - Fraction(2466, 100)) < Fraction(1, 100),
            f"fee={fee} exact={exact}")
    # Splitting an accrual interval through the exact
    # accumulator (audit P2/G2) equals the single interval
    # EXACTLY, whole sats and remainder: cadence and vault
    # fragmentation cannot floor the fee away.
    splits = [(86_400, 86_400), (3_600, 82_800), (1, YEAR - 1),
              (30 * 86_400, 60 * 86_400)]
    for coll in collaterals:
        for rate in (100, 300, 800):
            for t1, t2 in splits:
                f1, rem = insurance.stability_accrual(
                    coll, rate, t1)
                f2, rem2 = insurance.stability_accrual(
                    coll, rate, t2, rem)
                f12, rem12 = insurance.stability_accrual(
                    coll, rate, t1 + t2)
                r.check("stability_accumulator_split_exact",
                        f1 + f2 == f12 and rem2 == rem12
                        and 0 <= rem12
                        < insurance.STABILITY_REMAINDER_DENOMINATOR,
                        f"coll={coll} rate={rate} t=({t1},{t2}) "
                        f"f1+f2={f1 + f2} f12={f12}")
    # Hourly accrual for a year through the accumulator vs
    # one annual accrual: zero loss at every collateral,
    # including dust vaults that floored to 0 pre-fix.
    for coll in (10_000, 100_000, 111_111, 1_000_000,
                 10_000_000, SATS):
        remainder = 0
        hourly_total = 0
        for _ in range(8_760):
            amount, remainder = insurance.stability_accrual(
                coll, 300, 3_600, remainder)
            hourly_total += amount
        annual, annual_remainder = insurance.stability_accrual(
            coll, 300, YEAR)
        lost = annual - hourly_total
        r.check("stability_hourly_accrual_loss_zero",
                lost == 0 and remainder == annual_remainder,
                f"coll={coll} hourly_total={hourly_total} "
                f"annual={annual}")
        r.measure_max("stability_hourly_accrual_loss_sats", lost,
                      f"coll={coll} annual={annual}")


# Gap grid: burned face and attested price around realistic
# vaults (mint 10,000 cents at P0 9,000,000, gap at 0.4x) and
# extremes; collateral from 0 to well past the obligation.
BURNED_FULL = [1, 2, 100, 9_999, 10_000, 1_000_000, 10**9, 10**12]
BURNED_REDUCED = [1, 10_000, 1_000_000]
P1_FULL = [1, 3, 100, 999_999, 3_600_000, 4_000_000, 4_499_999,
           9_000_000, 10**12, 10**15]
P1_REDUCED = [3, 3_600_000, 9_000_000]


def check_gap_obligation(r, reduced):
    """DECISIONS.md section 19: owed = ceil(burned * 10^8 / p1),
    deductible = floor(50 bps of owed), shortfall = max(0,
    owed - collateral - deductible)."""
    burneds = BURNED_REDUCED if reduced else BURNED_FULL
    p1s = P1_REDUCED if reduced else P1_FULL
    for burned in burneds:
        for p1 in p1s:
            exact_owed = Fraction(burned * SATS, p1)
            # Collateral sweep relative to the exact obligation:
            # none, fractions, around the zero-shortfall point.
            owed_probe, ded_probe, _ = insurance.gap_obligation_sats(
                burned, p1, 0)
            collaterals = sorted({
                0, 1, owed_probe // 4, owed_probe // 2,
                max(0, owed_probe - ded_probe - 1),
                max(0, owed_probe - ded_probe),
                owed_probe, 2 * owed_probe, 10 * owed_probe})
            prev_shortfall = None
            for coll in collaterals:
                owed, ded, shortfall = insurance.gap_obligation_sats(
                    burned, p1, coll)
                where = f"burned={burned} p1={p1} coll={coll}"
                # Owed is the ceiling of the exact face value at
                # p1: never below it, less than 1 sat above.
                r.check("gap_owed_ceiling",
                        owed - 1 < exact_owed <= owed and owed >= 1,
                        f"{where} owed={owed} exact={exact_owed}")
                r.measure("gap_owed_ceiling", owed - exact_owed, where)
                # Peg restoration: owed sats valued at p1 cover
                # the burned face, overpaying by less than the
                # value of 1 sat at p1.
                overpay_cents = Fraction(owed * p1, SATS) - burned
                r.check("gap_owed_covers_face",
                        0 <= overpay_cents < Fraction(p1, SATS),
                        f"{where} overpay={overpay_cents} cents")
                r.measure("gap_owed_covers_face", overpay_cents, where)
                # Deductible is the floor of 50 bps of owed:
                # never above 50 bps of what is owed (section
                # 19), less than 1 sat below the exact share.
                exact_ded = Fraction(owed * 50, 10_000)
                r.check("gap_deductible_floor_50bp",
                        ded <= exact_ded < ded + 1 and ded >= 0,
                        f"{where} ded={ded} exact={exact_ded}")
                r.measure("gap_deductible_floor_50bp",
                          exact_ded - ded, where)
                if owed > 0:
                    r.measure_max("gap_deductible_share_bps",
                                  Fraction(ded * 10_000, owed), where)
                # Shortfall conservation: collateral + deductible
                # + shortfall covers owed exactly, or collateral
                # alone already exceeds it (shortfall 0, excess
                # stays with the user side).
                r.check("gap_shortfall_conservation",
                        shortfall >= 0
                        and coll + ded + shortfall >= owed
                        and (shortfall == 0
                             or coll + ded + shortfall == owed),
                        f"{where} owed={owed} ded={ded} "
                        f"shortfall={shortfall}")
                r.check("gap_shortfall_bounds",
                        shortfall <= owed
                        and (coll + ded >= owed) == (shortfall == 0),
                        f"{where} owed={owed} ded={ded} "
                        f"shortfall={shortfall}")
                # Monotonicity in collateral: more collateral
                # never raises the shortfall.
                if prev_shortfall is not None:
                    r.check("gap_shortfall_monotonic_collateral",
                            shortfall <= prev_shortfall,
                            f"{where} shortfall "
                            f"{prev_shortfall}->{shortfall}")
                prev_shortfall = shortfall
            # Zero-shortfall threshold is exact: collateral at
            # owed - deductible leaves nothing; 1 sat less
            # leaves exactly 1 sat of shortfall (when positive).
            threshold = owed_probe - ded_probe
            if threshold > 0:
                _, _, at = insurance.gap_obligation_sats(
                    burned, p1, threshold)
                _, _, below = insurance.gap_obligation_sats(
                    burned, p1, threshold - 1)
                r.check("gap_zero_shortfall_threshold",
                        at == 0 and below == 1,
                        f"burned={burned} p1={p1} threshold="
                        f"{threshold} at={at} below={below}")
    # Monotonicity in burned face (non-decreasing shortfall)
    # and in attested price (non-increasing: a higher p1 owes
    # fewer sats).
    for p1 in p1s:
        prev = None
        for burned in sorted(burneds):
            _, _, shortfall = insurance.gap_obligation_sats(
                burned, p1, 0)
            if prev is not None:
                r.check("gap_shortfall_monotonic_burned",
                        shortfall >= prev,
                        f"p1={p1} burned={burned} shortfall "
                        f"{prev}->{shortfall}")
            prev = shortfall
    for burned in burneds:
        prev = None
        for p1 in sorted(p1s):
            _, _, shortfall = insurance.gap_obligation_sats(
                burned, p1, 0)
            if prev is not None:
                r.check("gap_shortfall_monotonic_price",
                        shortfall <= prev,
                        f"burned={burned} p1={p1} shortfall "
                        f"{prev}->{shortfall}")
            prev = shortfall
    # Vault-shaped gaps: mint M at P0 locks floor(M/P0) per
    # side (whitepaper section 3.2), total collateral is twice
    # that, and a gap settlement attests p1 < 0.5 * P0. The
    # shortfall share of owed is measured against the price
    # ratio r = p1/P0: collateral covers 2r of owed, so the
    # shortfall starts only below r = 0.4975 (the 50 bp
    # deductible absorbs the first 0.25% below the floor).
    p0 = 9_000_000
    for mint in (10_000, 1_000_000, 100_000_000):
        coll = 2 * (mint * SATS // p0)
        for ratio_bps in (4_999, 4_990, 4_975, 4_900, 4_750,
                          4_500, 4_000, 2_500, 1_000, 100):
            p1 = p0 * ratio_bps // 10_000
            owed, ded, shortfall = insurance.gap_obligation_sats(
                mint, p1, coll)
            where = f"mint={mint} p1/P0={ratio_bps}bps"
            r.check("gap_vault_shape_conservation",
                    coll + ded + shortfall >= owed
                    and (shortfall == 0
                         or coll + ded + shortfall == owed),
                    f"{where} owed={owed} shortfall={shortfall}")
            r.measure_max(
                "gap_shortfall_share_of_owed_bps",
                Fraction(shortfall * 10_000, owed), where)
            if ratio_bps >= 4_975:
                # At r = 0.4975 the exact arithmetic cancels
                # (owed * 199/200 == collateral before flooring),
                # so only the three floorings remain: collateral
                # floor (< 2 sats), owed ceiling (< 1 sat) and
                # deductible floor (< 1 sat) leave a shortfall of
                # at most 3 sats -- measured 1-2 sats on this
                # grid, not exactly zero. Above 0.4975 it is 0.
                r.check("gap_deductible_absorbs_near_floor",
                        shortfall <= 3
                        and (ratio_bps == 4_975 or shortfall == 0),
                        f"{where} shortfall={shortfall}")
                r.measure_max("gap_near_floor_shortfall_sats",
                              shortfall, where)
    # Malformed inputs refuse (strict ints, positive burned
    # and price, non-negative collateral).
    for args in ((0, 3, 0), (1, 0, 0), (1, 3, -1), (-1, 3, 0),
                 (True, 3, 0), (1, True, 0), (1, 3, True),
                 (1.5, 3, 0), ("1", 3, 0), (1, None, 0)):
        try:
            insurance.gap_obligation_sats(*args)
            r.check("gap_malformed_refused", False,
                    f"args={args} did not refuse")
        except insurance.InsuranceError:
            r.refuse("gap_malformed")
            r.check("gap_malformed_refused", True)


def _lcg_snapshots(reduced):
    """Deterministic holder snapshots: (name, balances dict).
    Balances span dust to whale; some snapshots are all-equal
    (maximal ties), some geometric."""
    snapshots = [
        ("single", {"h0": 1}),
        ("single_large", {"h0": 100_000_000}),
        ("pair_equal", {"a": 500, "b": 500}),
        ("pair_unequal", {"a": 1, "b": 999_999}),
        ("council_vector", {"whale": 50_000_000, "mid": 30_000_000,
                            "small": 19_999_900, "tiny": 100}),
        ("equal_10", {f"h{i}": 1_000 for i in range(10)}),
        ("dust_and_whale", {**{f"d{i}": 1 for i in range(50)},
                            "whale": 10_000_000}),
    ]
    sizes = (3, 17) if reduced else (3, 17, 100, 1_000)
    state = 0x5FD
    for n in sizes:
        balances = {}
        for i in range(n):
            state = (state * 6364136223846793005
                     + 1442695040888963407) % (1 << 64)
            # 1 cent to ~10^7 cents, skewed small.
            balances[f"h{i}"] = 1 + (state >> 33) % 10_000_000 \
                // (1 + (state >> 50) % 100)
        snapshots.append((f"lcg_{n}", balances))
    if not reduced:
        snapshots.append(("equal_100000",
                          {f"h{i}": 1_000 for i in range(100_000)}))
    return snapshots


def check_haircut(r, reduced):
    """DECISIONS.md section 18: largest-remainder exact-sum
    allocation of one draw's uncovered sats over the event-time
    snapshot, reporting only."""
    uncovered_list = [0, 1, 2, 5, 500, 100_003] if reduced else \
        [0, 1, 2, 3, 5, 17, 100, 500, 999, 100_003, 1_000_000,
         10**9]
    for name, balances in _lcg_snapshots(reduced):
        supply = sum(balances.values())
        n = len(balances)
        snapshot_before = dict(balances)
        # The 100,000-holder snapshot runs a reduced uncovered
        # set: its per-holder checks would otherwise dominate
        # the grid count without adding property coverage.
        if n > 10_000:
            uncovered_iter = [u for u in uncovered_list
                              if u in (1, 500)]
            draw_seqs = (0,)
        else:
            uncovered_iter = uncovered_list
            draw_seqs = (0, 7)
        for uncovered in uncovered_iter:
            for draw_seq in draw_seqs:
                alloc = insurance.allocate_haircut_sats(
                    uncovered, balances, supply, draw_seq)
                where = f"{name} U={uncovered} seq={draw_seq}"
                # Exact sum and non-negativity; each allocation
                # is at most the whole uncovered amount.
                r.check("haircut_exact_sum",
                        sum(alloc.values()) == uncovered
                        and set(alloc) == set(balances)
                        and all(0 <= a <= uncovered
                                for a in alloc.values()),
                        f"{where} sum={sum(alloc.values())}")
                # Sorted keys, snapshot unmutated.
                r.check("haircut_sorted_and_snapshot_unmutated",
                        list(alloc) == sorted(balances)
                        and balances == snapshot_before,
                        f"{where} keys unsorted or snapshot mutated")
                # Every holder within < 1 sat of the exact
                # pro-rata share, i.e. allocation is the floor
                # or the ceiling of the exact share.
                rounded_up = 0
                floors_sum = 0
                worst_dev = Fraction(0)
                for holder, balance in balances.items():
                    exact = Fraction(uncovered * balance, supply)
                    floor = exact.numerator // exact.denominator
                    floors_sum += floor
                    if alloc[holder] > floor:
                        rounded_up += 1
                    dev = abs(alloc[holder] - exact)
                    if dev > worst_dev:
                        worst_dev = dev
                    r.check("haircut_within_one_sat",
                            dev < 1
                            and alloc[holder] in (floor, floor + 1),
                            f"{where} holder={holder} "
                            f"alloc={alloc[holder]} exact={exact}")
                r.measure("haircut_within_one_sat", worst_dev, where)
                # Residual bound: the number rounded up is the
                # residual R = U - sum(floors), 0 <= R < N.
                residual = uncovered - floors_sum
                r.check("haircut_residual_bound",
                        rounded_up == residual and 0 <= residual < n,
                        f"{where} rounded_up={rounded_up} "
                        f"residual={residual} n={n}")
                if n > 1:
                    r.measure_max("haircut_residual_frac_of_holders",
                                  Fraction(residual, n), where)
                if n <= 100:
                    # Largest-remainder ordering: a rounded-up
                    # holder's exact remainder is at least any
                    # not-rounded-up holder's (ties then break
                    # by balance and the seeded hash, which this
                    # weaker spec invariant does not need).
                    remainders = {
                        h: (uncovered * b) % supply
                        for h, b in balances.items()}
                    floors = {
                        h: (uncovered * b) // supply
                        for h, b in balances.items()}
                    up = [h for h in balances
                          if alloc[h] > floors[h]]
                    down = [h for h in balances
                            if alloc[h] == floors[h]]
                    ok = all(remainders[u] >= remainders[d]
                             for u in up for d in down)
                    r.check("haircut_largest_remainder_order", ok,
                            f"{where} a smaller remainder rounded "
                            "up over a larger one")
                    # Balance monotonicity: a larger balance
                    # never receives less; equal balances differ
                    # by at most 1 sat.
                    ok = True
                    holders = list(balances)
                    for i in holders:
                        for j in holders:
                            if balances[i] > balances[j] \
                                    and alloc[i] < alloc[j]:
                                ok = False
                            if balances[i] == balances[j] \
                                    and abs(alloc[i] - alloc[j]) > 1:
                                ok = False
                    r.check("haircut_balance_monotonicity", ok,
                            f"{where} larger balance allocated less")
        # Determinism and insertion-order independence; a
        # different draw_seq moves any holder by at most 1 sat
        # (tie-break only).
        reversed_balances = dict(reversed(list(balances.items())))
        for uncovered in (1, 500, 100_003):
            base = insurance.allocate_haircut_sats(
                uncovered, balances, supply, 0)
            again = insurance.allocate_haircut_sats(
                uncovered, reversed_balances, supply, 0)
            other_seq = insurance.allocate_haircut_sats(
                uncovered, balances, supply, 1)
            r.check("haircut_deterministic_order_independent",
                    base == again,
                    f"{name} U={uncovered} order changed result")
            r.check("haircut_draw_seq_moves_at_most_one",
                    all(abs(base[h] - other_seq[h]) <= 1
                        for h in balances)
                    and sum(other_seq.values()) == uncovered,
                    f"{name} U={uncovered} seq change moved >1 sat")
            # Scale invariance: scaling every balance and the
            # supply by the same factor changes nothing.
            scaled = {h: b * 37 for h, b in balances.items()}
            r.check("haircut_scale_invariant",
                    insurance.allocate_haircut_sats(
                        uncovered, scaled, supply * 37, 0) == base,
                    f"{name} U={uncovered} scaling changed result")
        # Additivity across draws is approximate only: each
        # allocation is within 1 sat of its exact share, so
        # alloc(U1+U2) differs from alloc(U1)+alloc(U2) by at
        # most 2 sats per holder. Measured.
        for u1, u2 in ((1, 1), (500, 500), (100_003, 999)):
            a1 = insurance.allocate_haircut_sats(u1, balances, supply, 0)
            a2 = insurance.allocate_haircut_sats(u2, balances, supply, 0)
            a12 = insurance.allocate_haircut_sats(
                u1 + u2, balances, supply, 0)
            worst = max(abs(a12[h] - a1[h] - a2[h]) for h in balances)
            r.check("haircut_additivity_bounded", worst <= 2,
                    f"{name} u=({u1},{u2}) worst diff={worst}")
            r.measure_max("haircut_additivity_diff_sats", worst,
                          f"{name} u=({u1},{u2})")
    # Splitting (Sybil) measurement: one holder splitting into
    # many dust holders. Exact-sum means the total allocated is
    # unchanged; the splitter's combined share stays within
    # the per-holder <1 sat band of the same exact share, so
    # splitting can neither escape the haircut (the floor-only
    # failure section 18 rejected) nor gain more than the
    # rounding band. Measured both ways.
    for uncovered, split_into in ((500, 10_000), (100_003, 1_000),
                                  (17, 100)):
        whole = {"splitter": 100_000, "rest": 900_000}
        split = {f"s{i}": 100_000 // split_into
                 for i in range(split_into)}
        split["rest"] = 900_000
        supply = sum(whole.values())
        assert sum(split.values()) == supply
        alloc_whole = insurance.allocate_haircut_sats(
            uncovered, whole, supply, 0)
        alloc_split = insurance.allocate_haircut_sats(
            uncovered, split, supply, 0)
        splitter_total = sum(a for h, a in alloc_split.items()
                             if h != "rest")
        gain = alloc_whole["splitter"] - splitter_total
        r.check("haircut_splitting_exact_sum",
                sum(alloc_split.values()) == uncovered
                and abs(gain) <= split_into,
                f"U={uncovered} split={split_into} gain={gain}")
        r.measure_max("haircut_splitting_gain_sats", gain,
                      f"U={uncovered} split_into={split_into}")
        r.measure_min("haircut_splitting_gain_sats", gain,
                      f"U={uncovered} split_into={split_into}")
    # Edge cases and the validation-refusal matrix (section
    # 18 point 5): refusals mutate nothing (the snapshot is
    # compared after each).
    r.check("haircut_zero_and_empty",
            insurance.allocate_haircut_sats(0, {}, 0, 0) == {}
            and insurance.allocate_haircut_sats(
                0, {"a": 5}, 5, 0) == {"a": 0})
    bad_calls = [
        (-1, {"a": 5}, 5, 0), (True, {"a": 5}, 5, 0),
        (1, {"a": 5}, -5, 0), (1, {"a": 5}, 5, -1),
        (1, {"a": 5}, 5, True), (1, [("a", 5)], 5, 0),
        (1, {None: 5}, 5, 0), (1, {"": 5}, 5, 0),
        (1, {"  ": 5}, 5, 0), (1, {"a": 0}, 0, 0),
        (1, {"a": -5}, -5, 0), (1, {"a": True}, 1, 0),
        (1, {"a": 5.0}, 5, 0), (1, {}, 0, 0),
        (1, {"a": 5}, 6, 0), (1, {"a": 5, "b": 5}, 9, 0),
    ]
    for args in bad_calls:
        snapshot = args[1]
        before = dict(snapshot) if isinstance(snapshot, dict) else None
        try:
            insurance.allocate_haircut_sats(*args)
            r.check("haircut_malformed_refused", False,
                    f"args={args} did not refuse")
        except insurance.InsuranceError:
            r.refuse("haircut_malformed")
            r.check("haircut_malformed_refused",
                    before is None or snapshot == before,
                    f"args={args} refusal mutated snapshot")


def check_in_kind_keeper(r, reduced):
    """DECISIONS.md sections 12/19, the cleanly reachable part:
    credit_in_kind conservation and segregation on a keeper
    over an empty engine, counted-zero, and refusal atomicity
    for credit and for draw / draw_in_kind on malformed or
    unknown obligation references. A successful draw_in_kind
    needs a journaled gap obligation (see module docstring)
    and is not exercised here."""
    keeper = insurance.InsuranceKeeper(engine.Engine())
    currencies = ("USD", "EUR")
    credits = [1, 2, 999, 100_000] if reduced else \
        [1, 2, 3, 999, 10_000, 100_000, 10**9]
    totals = {c: 0 for c in currencies}
    journal_len = 0
    for i, amount in enumerate(credits):
        currency = currencies[i % 2]
        other = currencies[1 - i % 2]
        before = {c: keeper.balances(c) for c in currencies}
        entry = keeper.credit_in_kind(currency, amount)
        totals[currency] += amount
        journal_len += 1
        where = f"credit {amount} {currency}"
        after = {c: keeper.balances(c) for c in currencies}
        # Conservation: credited == balance + drawn, balance is
        # exactly the sum of credits (nothing drawn here).
        r.check("in_kind_credit_conservation",
                keeper.in_kind_cents(currency) == totals[currency]
                and keeper.in_kind_credited_cents(currency)
                == keeper.in_kind_cents(currency)
                + keeper.in_kind_drawn_cents(currency)
                and entry["amount_cents"] == amount
                and entry["in_kind_balance_after"]
                == totals[currency],
                f"{where} balances={after[currency]}")
        # Segregation: the other currency is untouched, and no
        # sats field of either currency moves (no conversion,
        # section 12).
        sats_moved = [
            (c, k) for c in currencies for k in before[c]
            if not k.startswith("in_kind")
            and before[c][k] != after[c][k]]
        r.check("in_kind_credit_segregated_no_sats_move",
                after[other] == before[other] and not sats_moved,
                f"{where} sats_moved={sats_moved}")
        # Counted zero however large the balance grows, and
        # with zero supply the decided coverage figures stay
        # undefined (None) -- in-kind creates no coverage.
        r.check("in_kind_counted_zero",
                keeper.in_kind_counted_cents(currency) == 0
                and keeper.fund_sats(currency) == 0
                and keeper.decided_coverage_bps(currency, 9_000_000)
                is None
                and keeper.coverage_target_met(currency, 9_000_000)
                is None,
                f"{where} counted="
                f"{keeper.in_kind_counted_cents(currency)}")
        r.check("in_kind_credit_journal_grows_by_one",
                len(keeper.journal) == journal_len,
                f"{where} journal={len(keeper.journal)}")
    # Refusals are atomic: malformed amounts, unknown currency,
    # and draw / draw_in_kind on malformed or unknown
    # obligation references mutate and journal nothing.
    def state():
        return ({c: keeper.balances(c) for c in currencies},
                len(keeper.journal))
    # JPY is the unknown-currency case; BRL was, until the
    # 2026-12-17 lifecycle widening made it known to insurance
    # too (it validates against lifecycle.CURRENCIES).
    bad_credits = [("USD", 0), ("USD", -1), ("USD", True),
                   ("USD", 1.5), ("USD", "10"), ("USD", None),
                   ("JPY", 10), (None, 10), ("usd", 10)]
    for currency, amount in bad_credits:
        before = state()
        try:
            keeper.credit_in_kind(currency, amount)
            r.check("in_kind_credit_refusal_atomicity", False,
                    f"credit({currency!r}, {amount!r}) did not refuse")
        except insurance.InsuranceError:
            r.refuse("in_kind_credit")
            r.check("in_kind_credit_refusal_atomicity",
                    state() == before,
                    f"credit({currency!r}, {amount!r}) mutated state")
    for ref in (0, -1, True, 1.5, "0", None, 10**9):
        for call in (keeper.draw, keeper.draw_in_kind):
            before = state()
            try:
                call(ref)
                r.check("draw_unknown_ref_refusal_atomicity", False,
                        f"{call.__name__}({ref!r}) did not refuse")
            except insurance.InsuranceError:
                r.refuse("draw_unknown_ref")
                r.check("draw_unknown_ref_refusal_atomicity",
                        state() == before,
                        f"{call.__name__}({ref!r}) mutated state")


def run_all(reduced=False):
    r = Results()
    check_constants(r)
    check_roll_fee(r, reduced)
    check_stability_fee(r, reduced)
    check_gap_obligation(r, reduced)
    check_haircut(r, reduced)
    check_in_kind_keeper(r, reduced)
    return r


def _fmt(frac):
    return f"{float(frac):.6g} (exact {frac})"


def main():
    r = run_all()
    total = sum(r.counts.values())
    print("SFD insurance property verification "
          "(oracle: WHITEPAPER.md sections 7/8 and DECISIONS.md "
          "sections 5, 12, 18, 19, exact Fraction arithmetic; no "
          "insurance.py formula reimplemented as its own oracle)")
    for name in sorted(r.counts):
        line = f"  {name}: {r.counts[name]} checks"
        if name in r.worst:
            value, where = r.worst[name]
            line += f", worst measured {_fmt(value)} at {where}"
        if name in r.worst_max:
            value, where = r.worst_max[name]
            line += f", worst measured max {_fmt(value)} at {where}"
        if name in r.worst_min:
            value, where = r.worst_min[name]
            line += f", worst measured min {_fmt(value)} at {where}"
        print(line)
    measured_only = (set(r.worst) | set(r.worst_max) | set(r.worst_min)) \
        - set(r.counts)
    for name in sorted(measured_only):
        for label, table in (("worst measured", r.worst),
                             ("worst measured max", r.worst_max),
                             ("worst measured min", r.worst_min)):
            if name in table:
                value, where = table[name]
                print(f"  {name}: {label} {_fmt(value)} at {where}")
    for kind in sorted(r.refusals):
        print(f"  refusals[{kind}]: {r.refusals[kind]} "
              "(counted separately, not property passes)")
    print(f"  TOTAL: {total} checks, {len(r.failures)} failures")
    if r.failures:
        for name, counterexample in r.failures:
            print(f"FAIL {name}: {counterexample}", file=sys.stderr)
        return 1
    print("All properties hold on the grid. Honest limits: property "
          "verification over a grid is not a formal proof and not "
          "an independent audit (Phase 3); a successful "
          "draw_in_kind needs a journaled gap obligation and is "
          "not exercised here.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
