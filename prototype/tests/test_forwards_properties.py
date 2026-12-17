# Offline tests for the SFD forwards-math properties (Phase 3
# preparation, ROADMAP.md): whitepaper section 4.4 and the
# forwards.py documented design checked as spec-level
# invariants (conservation, non-negative payouts at required
# collateral, clamping/cap flags, guaranteed amount,
# monotonicity, refusal matrix), never against a
# reimplementation of the formulas in forwards.py. The full
# grid lives in scripts/verify_forwards_properties.py; this
# wraps the same properties at a reduced grid plus
# hand-computed fixed vectors. Property verification over a
# grid is not a formal proof and not an independent audit;
# forwards launch in Phase 4, after spot is proven.

import importlib.util
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import forwards  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "verify_forwards_properties",
    Path(__file__).resolve().parents[2]
    / "scripts" / "verify_forwards_properties.py")
verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify)

# Section 4.4 shape: EUR 100,000 sold at strike 1.08, BTC/USD
# 90,000 at inception. Locked USD 108,000 is 120,000,000 sats
# at P0; hedger posts 2x, HP 1x.
STATE = {
    "eur_notional_cents": 10_000_000,
    "strike_micro": 1_080_000,
    "inception_btc_usd_cents": 9_000_000,
    "hedger_collateral_sats": 240_000_000,
    "hp_collateral_sats": 120_000_000,
}


class TestForwardsPropertiesReducedGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = verify.run_all(reduced=True)

    def test_no_property_fails(self):
        self.assertEqual(self.results.failures, [])

    def test_every_property_actually_ran(self):
        # A property that silently ran zero checks proves nothing.
        expected = {
            "constants", "collateral_hp_ceiling",
            "collateral_hedger_ceiling",
            "collateral_asymmetry_2_to_1",
            "collateral_total_3x_bounds", "collateral_dust_floor",
            "collateral_monotonic_notional",
            "collateral_monotonic_strike",
            "collateral_monotonic_p0",
            "collateral_splitting_bounds",
            "collateral_doubling_bounds",
            "settlement_conservation",
            "settlement_payouts_nonnegative",
            "settlement_pnl_bounds", "settlement_clamp_bounds",
            "settlement_cap_flags", "settlement_clamp_behaviour",
            "settlement_pnl_floor", "settlement_pnl_sign",
            "settlement_at_strike",
            "settlement_guaranteed_amount_usd",
            "settlement_guarantee_inside_range",
            "settlement_monotonic_spot",
            "settlement_monotonic_btc",
            "settlement_excess_passthrough",
            "settlement_splitting_bounds",
            "trigger_boundaries_exact", "trigger_due_reason",
            "roll_successor_funding_identity",
            "open_terms_valid_tenors",
            "open_terms_malformed_refused",
            "open_terms_boundary_valid",
            "pure_math_malformed_measured",
        }
        for name in expected:
            self.assertGreater(self.results.counts.get(name, 0), 0,
                               f"property {name} ran no checks")

    def test_refusals_counted_separately(self):
        self.assertGreater(
            self.results.refusals.get("open_terms_malformed", 0), 0)

    def test_measured_worst_values_within_spec_bounds(self):
        worst = self.results.worst
        worst_max = self.results.worst_max
        worst_min = self.results.worst_min
        # Every ceiling/floor rounding is under 1 sat.
        for name in ("collateral_hp_ceiling",
                     "collateral_hedger_ceiling",
                     "settlement_pnl_floor"):
            self.assertLess(worst[name][0], 1, name)
        # No payout is ever negative at required collateral,
        # and the zero bound is attained at the range corner.
        self.assertEqual(worst_min["settlement_min_payout_sats"][0],
                         0)
        # Splitting a notional costs at most 1 sat per side of
        # extra ceiling collateral; settlement pnl splitting
        # differs by at most 1 sat of flooring.
        self.assertLessEqual(
            worst_max["collateral_splitting_cost_sats"][0], 2)
        self.assertLessEqual(
            worst_max["settlement_splitting_diff_sats"][0], 1)
        # Capped guarantee ratio: at most the 10x-spot grid
        # extreme (9x locked), at least ~half the locked
        # amount as spot falls to zero.
        self.assertLessEqual(
            worst_max["settlement_guarantee_ratio_capped"][0], 9)
        self.assertGreaterEqual(
            worst_min["settlement_guarantee_ratio_capped"][0],
            Fraction(1, 2))


class TestHandComputedVectors(unittest.TestCase):
    """Fixed vectors computed by hand from the specification."""

    def test_required_collateral_vectors(self):
        # EUR 100,000 at 1.08 locks USD 108,000; at BTC/USD
        # 90,000 that is 1.2 BTC = 120,000,000 sats (HP 1x),
        # hedger 2x = 240,000,000.
        self.assertEqual(
            forwards.required_collateral_sats(
                10_000_000, 1_080_000, 9_000_000),
            (240_000_000, 120_000_000))
        # Ceiling: notional 3, strike 500,001, P0 7: locked
        # exact 3*500001*100/7 = 21,428,614.2857 sats, HP
        # ceiling 21,428,615; hedger exact 42,857,228.571,
        # ceiling 42,857,229.
        self.assertEqual(
            forwards.required_collateral_sats(3, 500_001, 7),
            (42_857_229, 21_428_615))
        # Dust: locked amount far under 1 sat still requires
        # 1 sat from each side.
        self.assertEqual(
            forwards.required_collateral_sats(1, 500_000, 10**12),
            (1, 1))

    def test_settlement_vectors(self):
        # At the strike: pnl 0, both sides recover collateral.
        amounts = forwards.settlement_amounts(
            STATE, 1_080_000, 9_000_000)
        self.assertEqual(amounts["pnl_sats"], 0)
        self.assertEqual(amounts["hedger_payout_sats"], 240_000_000)
        self.assertEqual(amounts["hp_payout_sats"], 120_000_000)
        self.assertIsNone(amounts["spot_capped"])
        self.assertIsNone(amounts["btc_capped"])
        # Spot halves to 0.54: hedger gains (1.08-0.54)*100,000
        # = USD 54,000 = 60,000,000 sats at BTC/USD 90,000.
        amounts = forwards.settlement_amounts(
            STATE, 540_000, 9_000_000)
        self.assertEqual(amounts["pnl_sats"], 60_000_000)
        self.assertEqual(amounts["hedger_payout_sats"], 300_000_000)
        self.assertEqual(amounts["hp_payout_sats"], 60_000_000)
        # Worst corner for the hedger: spot doubles to 2.16
        # and BTC halves to 45,000: loss USD 108,000 at
        # 45,000 = 240,000,000 sats, exactly its collateral --
        # payout 0, no margin call, HP takes the whole total.
        amounts = forwards.settlement_amounts(
            STATE, 2_160_000, 4_500_000)
        self.assertEqual(amounts["pnl_sats"], -240_000_000)
        self.assertEqual(amounts["hedger_payout_sats"], 0)
        self.assertEqual(amounts["hp_payout_sats"], 360_000_000)
        # Outside both legs: spot 10.80 and BTC/USD 900,000
        # clamp to 2.16 and 180,000; pnl is -USD 108,000 at
        # 180,000 = -60,000,000 sats, both flags "high".
        amounts = forwards.settlement_amounts(
            STATE, 10_800_000, 90_000_000)
        self.assertEqual(amounts["pnl_sats"], -60_000_000)
        self.assertEqual(amounts["hedger_payout_sats"], 180_000_000)
        self.assertEqual(amounts["hp_payout_sats"], 180_000_000)
        self.assertEqual(amounts["spot_capped"], "high")
        self.assertEqual(amounts["btc_capped"], "high")
        # Guaranteed amount in USD terms: locked
        # 10,000,000 * 1,080,000 microcents; proceeds plus
        # pnl equal it exactly at any attested spot.
        self.assertEqual(amounts["locked_usd_microcents"],
                         10_800_000_000_000)
        self.assertEqual(
            amounts["spot_proceeds_microcents"]
            + amounts["pnl_usd_microcents"],
            10_800_000_000_000)

    def test_trigger_boundary_vectors(self):
        # +-30% of 1.08 is 1.404 / 0.756, inclusive at the
        # boundary, not due 1 micro inside it.
        self.assertTrue(forwards._trigger_due(1_080_000, 1_404_000))
        self.assertFalse(forwards._trigger_due(1_080_000, 1_403_999))
        self.assertTrue(forwards._trigger_due(1_080_000, 756_000))
        self.assertFalse(forwards._trigger_due(1_080_000, 756_001))


class TestMeasuredFindings(unittest.TestCase):
    """Regression pins for measured findings from the full grid
    (scripts/verify_forwards_properties.py). These are observed
    implementation outputs recorded as evidence, not spec
    oracles: if they change, the finding must be re-examined,
    not silently updated."""

    def test_capped_guarantee_asymmetry(self):
        # Spot collapses to ~0: pnl caps at the 0.54 boundary
        # (+60,000,000 sats), so proceeds plus bounded profit
        # keep only ~half the locked USD 108,000. Spot rises
        # to 10x strike: proceeds are 10x locked and the loss
        # caps at 1x, so the hedger's total is 9x locked --
        # the cap protects the HP's loss, not the hedger's
        # windfall, and only the downside breaks the section
        # 4.4 guarantee against the hedger.
        amounts = forwards.settlement_amounts(STATE, 1, 9_000_000)
        self.assertEqual(amounts["spot_capped"], "low")
        self.assertEqual(amounts["pnl_sats"], 60_000_000)
        effective = Fraction(
            amounts["spot_proceeds_microcents"]
            + 10_000_000 * (1_080_000 - 540_000),
            amounts["locked_usd_microcents"])
        self.assertLess(effective, Fraction(51, 100))
        self.assertGreater(effective, Fraction(1, 2))

    def test_dust_forward_floor_takes_half_the_collateral(self):
        # 1-cent notional at strike 0.50, inception BTC/USD
        # 10^10: each side posts the 1-sat dust minimum (total
        # collateral 40,000x the locked amount in sats). A
        # 1-micro adverse spot move has exact pnl of
        # -5*10^-11 sats, floored to -1 sat -- half the total
        # collateral changes hands on a move worth nothing.
        # The floor systematically favours the HP by up to
        # <1 sat per settlement; on dust forwards that is the
        # whole contract.
        state = {"eur_notional_cents": 1, "strike_micro": 500_000,
                 "inception_btc_usd_cents": 10**12,
                 "hedger_collateral_sats": 1,
                 "hp_collateral_sats": 1}
        amounts = forwards.settlement_amounts(
            state, 500_001, 2 * 10**12)
        self.assertEqual(amounts["pnl_sats"], -1)
        self.assertEqual(amounts["hedger_payout_sats"], 0)
        self.assertEqual(amounts["hp_payout_sats"], 2)

    def test_roll_top_up_can_exceed_original_collateral(self):
        # Roll at spot 2.00 (past the +30% trigger) with BTC
        # halved to 45,000: hedger payout is 35,555,555 sats
        # but the successor re-anchored at 2.00/45,000 requires
        # 888,888,889 from the hedger -- a top-up of
        # 853,333,334 sats, 3.56x its original 240,000,000
        # posting. No margin call on the old forward, but
        # rolling through a combined FX+BTC move is a large
        # liquidity demand, measured not asserted away.
        amounts = forwards.settlement_amounts(
            STATE, 2_000_000, 4_500_000)
        self.assertEqual(amounts["hedger_payout_sats"], 35_555_555)
        succ_hedger, _ = forwards.required_collateral_sats(
            10_000_000, 2_000_000, 4_500_000)
        self.assertEqual(succ_hedger, 888_888_889)
        self.assertEqual(succ_hedger - amounts["hedger_payout_sats"],
                         853_333_334)

    def test_pure_math_assumes_validated_inputs(self):
        # The pure functions do not refuse malformed inputs:
        # zero inception price raises ZeroDivisionError (not
        # ForwardError), a negative notional returns negative
        # required collateral, and a zero settlement BTC price
        # is silently clamped to the 0.5x bound. Validation
        # lives in open_forward/booked rounds; this pins the
        # caller contract so it stays a known one.
        with self.assertRaises(ZeroDivisionError):
            forwards.required_collateral_sats(
                10_000_000, 1_080_000, 0)
        hedger, hp = forwards.required_collateral_sats(
            -10_000_000, 1_080_000, 9_000_000)
        self.assertEqual((hedger, hp), (-240_000_000, -120_000_000))
        amounts = forwards.settlement_amounts(
            STATE, 1_080_000, 0)
        self.assertEqual(amounts["btc_capped"], "low")
        self.assertEqual(amounts["btc_clamped_cents"], 4_500_000)


if __name__ == "__main__":
    unittest.main()
