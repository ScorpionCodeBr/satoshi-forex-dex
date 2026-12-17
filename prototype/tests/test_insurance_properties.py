# Offline tests for the SFD insurance-math properties (Phase 3
# preparation, ROADMAP.md): whitepaper sections 7/8 and
# DECISIONS.md sections 5, 12, 18, 19 checked as spec-level
# invariants (exact-sum, bounds, monotonicity, conservation,
# refusal atomicity), never against a reimplementation of the
# formulas in insurance.py. The full grid lives in
# scripts/verify_insurance_properties.py; this wraps the same
# properties at a reduced grid plus hand-computed fixed
# vectors. Property verification over a grid is not a formal
# proof and not an independent audit.

import importlib.util
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import engine  # noqa: E402
import insurance  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "verify_insurance_properties",
    Path(__file__).resolve().parents[2]
    / "scripts" / "verify_insurance_properties.py")
verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify)

WEEK = 7 * 86_400
YEAR = 365 * 86_400


class TestInsurancePropertiesReducedGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = verify.run_all(reduced=True)

    def test_no_property_fails(self):
        self.assertEqual(self.results.failures, [])

    def test_every_property_actually_ran(self):
        # A property that silently ran zero checks proves nothing.
        expected = {
            "constants", "roll_fee_nonnegative",
            "roll_fee_free_inside_interval", "roll_fee_1bp_floor",
            "roll_fee_dust_floor", "roll_fee_monotonic_collateral",
            "roll_fee_splitting_bounds",
            "roll_fee_annual_charges_bounded",
            "roll_fee_rolling_window_cap_52",
            "stability_fee_floor", "stability_fee_zero_cases",
            "stability_fee_monotonic_elapsed",
            "stability_fee_monotonic_collateral",
            "stability_fee_monotonic_rate",
            "stability_fee_annual_apy",
            "stability_fee_whitepaper_example",
            "stability_accumulator_split_exact",
            "stability_hourly_accrual_loss_zero",
            "gap_owed_ceiling", "gap_owed_covers_face",
            "gap_deductible_floor_50bp",
            "gap_shortfall_conservation", "gap_shortfall_bounds",
            "gap_shortfall_monotonic_collateral",
            "gap_shortfall_monotonic_burned",
            "gap_shortfall_monotonic_price",
            "gap_zero_shortfall_threshold",
            "gap_vault_shape_conservation",
            "gap_deductible_absorbs_near_floor",
            "gap_malformed_refused",
            "haircut_exact_sum",
            "haircut_sorted_and_snapshot_unmutated",
            "haircut_within_one_sat", "haircut_residual_bound",
            "haircut_largest_remainder_order",
            "haircut_balance_monotonicity",
            "haircut_deterministic_order_independent",
            "haircut_draw_seq_moves_at_most_one",
            "haircut_scale_invariant", "haircut_additivity_bounded",
            "haircut_splitting_exact_sum", "haircut_zero_and_empty",
            "haircut_malformed_refused",
            "in_kind_credit_conservation",
            "in_kind_credit_segregated_no_sats_move",
            "in_kind_counted_zero",
            "in_kind_credit_journal_grows_by_one",
            "in_kind_credit_refusal_atomicity",
            "draw_unknown_ref_refusal_atomicity",
        }
        for name in expected:
            self.assertGreater(self.results.counts.get(name, 0), 0,
                               f"property {name} ran no checks")

    def test_refusals_counted_separately(self):
        for kind in ("gap_malformed", "haircut_malformed",
                     "in_kind_credit", "draw_unknown_ref"):
            self.assertGreater(self.results.refusals.get(kind, 0), 0)

    def test_measured_worst_values_within_spec_bounds(self):
        worst = self.results.worst
        worst_max = self.results.worst_max
        # Every floor/ceiling rounding is under 1 sat.
        for name in ("roll_fee_1bp_floor", "stability_fee_floor",
                     "gap_owed_ceiling", "gap_deductible_floor_50bp",
                     "haircut_within_one_sat"):
            self.assertLess(worst[name][0], 1, name)
        # The deductible never exceeds 50 bps of owed.
        self.assertLessEqual(worst_max["gap_deductible_share_bps"][0],
                             50)
        # Near the CET floor the deductible absorbs the
        # shortfall except a flooring residue of at most 2 sats
        # measured on the grid (bound asserted: 3).
        self.assertLessEqual(
            worst_max["gap_near_floor_shortfall_sats"][0], 3)
        # Splitting a haircut holder cannot escape it: measured
        # gain is at most 1 sat on the grid.
        self.assertLessEqual(
            worst_max["haircut_splitting_gain_sats"][0], 1)
        # Literal ceiling (audit P4): at most 52 roll charges
        # in the first year / any rolling 365-day window.
        self.assertLessEqual(worst_max["roll_fee_annual_charges"][0],
                             52)


class TestHandComputedVectors(unittest.TestCase):
    """Fixed vectors computed by hand from the specification."""

    def test_roll_fee_vectors(self):
        # DECISIONS.md section 5: 1 bp of successor collateral,
        # floor, 0-sat floor, at most one charge per 7 days.
        now = 1_800_000_000
        # 10,000,000 sats collateral: 1 bp is exactly 1,000 sats.
        self.assertEqual(
            insurance.roll_fee_sats(10_000_000, None, now), 1_000)
        # Dust: 9,999 sats owes 0.9999 sats, floored to 0;
        # 10,000 sats owes exactly 1.
        self.assertEqual(insurance.roll_fee_sats(9_999, None, now), 0)
        self.assertEqual(insurance.roll_fee_sats(10_000, None, now), 1)
        # Inside the 7-day interval the roll is free; at exactly
        # 7 days it charges again.
        self.assertEqual(
            insurance.roll_fee_sats(10_000_000, now - WEEK + 1, now), 0)
        self.assertEqual(
            insurance.roll_fee_sats(10_000_000, now - WEEK, now), 1_000)

    def test_stability_fee_whitepaper_example(self):
        # Whitepaper section 7: EUR 10,000 over 30 days at 3% is
        # EUR 24.66 (30/365 * 3% = 0.246575...% of collateral
        # value). On 1 BTC of collateral: exact 246,575.34 sats,
        # floored to 246,575.
        fee = insurance.stability_fee_sats(100_000_000, 300, 30 * 86_400)
        self.assertEqual(fee, 246_575)
        self.assertLess(
            abs(Fraction(fee, 100_000_000) - Fraction(2466, 1_000_000)),
            Fraction(1, 1_000_000))
        # One year at the 3% default is exactly 3% of collateral;
        # at the 1% / 8% band edges, exactly 1% / 8%.
        self.assertEqual(
            insurance.stability_fee_sats(100_000_000, 300, YEAR),
            3_000_000)
        self.assertEqual(
            insurance.stability_fee_sats(100_000_000, 100, YEAR),
            1_000_000)
        self.assertEqual(
            insurance.stability_fee_sats(100_000_000, 800, YEAR),
            8_000_000)

    def test_gap_obligation_council_vector(self):
        # DECISIONS.md section 19 council vector: mint 1,000,000
        # cents, total collateral 20,000,000 sats, p1 4,000,000:
        # owed 25,000,000, deductible 125,000 (50 bps), shortfall
        # 4,875,000.
        self.assertEqual(
            insurance.gap_obligation_sats(1_000_000, 4_000_000,
                                          20_000_000),
            (25_000_000, 125_000, 4_875_000))
        # Ceiling owed / floor deductible: burned 1, p1 3: owed
        # ceil(10^8/3) = 33,333,334; deductible
        # floor(33,333,334 / 200) = 166,666.
        self.assertEqual(
            insurance.gap_obligation_sats(1, 3, 0),
            (33_333_334, 166_666, 33_166_668))

    def test_haircut_council_vector(self):
        # DECISIONS.md section 18 base vector: U = 100,003 over
        # whale 50,000,000 / mid 30,000,000 / small 19,999,900 /
        # tiny 100 cents; exact shares 50,001.5 / 30,000.9 /
        # 20,000.499997 / 0.100003, residual 2 sats to mid and
        # whale.
        balances = {"whale": 50_000_000, "mid": 30_000_000,
                    "small": 19_999_900, "tiny": 100}
        self.assertEqual(
            insurance.allocate_haircut_sats(100_003, balances,
                                            100_000_000, 0),
            {"mid": 30_001, "small": 20_000, "tiny": 0,
             "whale": 50_002})

    def test_in_kind_credit_counts_zero(self):
        # DECISIONS.md section 12: in-kind cents are segregated,
        # count zero toward coverage, and never move sats.
        keeper = insurance.InsuranceKeeper(engine.Engine())
        keeper.credit_in_kind("USD", 100_000)
        self.assertEqual(keeper.in_kind_cents("USD"), 100_000)
        self.assertEqual(keeper.in_kind_credited_cents("USD"), 100_000)
        self.assertEqual(keeper.in_kind_counted_cents("USD"), 0)
        self.assertEqual(keeper.fund_sats("USD"), 0)
        self.assertEqual(keeper.in_kind_cents("EUR"), 0)
        with self.assertRaises(insurance.InsuranceError):
            keeper.credit_in_kind("USD", 0)
        self.assertEqual(keeper.in_kind_cents("USD"), 100_000)
        self.assertEqual(len(keeper.journal), 1)


class TestMeasuredFindings(unittest.TestCase):
    """Regression pins for measured findings from the full grid
    (scripts/verify_insurance_properties.py). These are observed
    implementation outputs recorded as evidence, not spec
    oracles: if they change, the finding must be re-examined,
    not silently updated."""

    def test_near_floor_gap_leaves_flooring_residue(self):
        # At p1 = 0.4975 * P0 the exact arithmetic cancels
        # (collateral covers owed net of the 50 bp deductible),
        # but the collateral floor, owed ceiling and deductible
        # floor leave a 2-sat shortfall on a 100,000,000-cent
        # mint at P0 9,000,000 -- a real, if dust-sized,
        # obligation where the exact math says none.
        mint, p0 = 100_000_000, 9_000_000
        coll = 2 * (mint * 100_000_000 // p0)
        p1 = p0 * 4_975 // 10_000
        owed, ded, shortfall = insurance.gap_obligation_sats(
            mint, p1, coll)
        self.assertEqual(shortfall, 2)
        self.assertEqual(coll + ded + shortfall, owed)

    def test_hourly_accrual_small_vault_accumulates_exactly(self):
        # Audit P2/G2 fixed: hourly accrual at 3% on 100,000
        # sats (exact 0.034 sats/hour, floored to 0 per piece
        # pre-fix) now accumulates the exact remainder, so a
        # year of hourly accrual collects the same 3,000 sats
        # as one annual accrual.
        remainder, total = 0, 0
        for _ in range(8_760):
            amount, remainder = insurance.stability_accrual(
                100_000, 300, 3_600, remainder)
            total += amount
        self.assertEqual(total, 3_000)
        self.assertEqual(
            insurance.stability_fee_sats(100_000, 300, YEAR), 3_000)

    def test_weekly_roll_fee_52_charges_in_first_year(self):
        # Audit P4 fixed: DECISIONS.md section 5's 52 bps/year
        # ceiling is literal -- a lineage charged at t=0 and
        # then every 7 days is charged 52 times in year one
        # (the t=364d charge is inside the rolling window and
        # free), i.e. exactly 52 bps of constant collateral.
        coll = 100_000_000
        last, charges, total, history = None, 0, 0, []
        t = 0
        while t < YEAR:
            fee = insurance.roll_fee_sats(
                coll, last, t, charge_history=history)
            if fee:
                charges += 1
                total += fee
                last = t
                history.append(t)
            t += 3_600
        self.assertEqual(charges, 52)
        self.assertEqual(total * 10_000 // coll, 52)


if __name__ == "__main__":
    unittest.main()
