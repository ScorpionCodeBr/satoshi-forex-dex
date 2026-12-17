# Offline tests for the SFD Phase 2 SATBRL oracle leg
# (prototype/oracle/brl_leg.py, WHITEPAPER.md section 3.5).
# No network: every price below is a hand-computed literal at
# the section 3.5 researched December 2026 design rates
# (BTC/USD 90,000, USD/BRL 5.68, BTC/BRL R$ 511,200), not a
# live quote and not the module's formula run backwards.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import brl_leg  # noqa: E402

# 2026-12-08 16:00 UTC, the section 3.5 design-rate date.
NOW = 1_796_745_600


def design_leg(**overrides):
    """Leg at the section 3.5 design rates: BTC/USD US$ 90,000
    (9_000_000 cents), PTAX USD/BRL 5.68 (5_680_000 micro),
    live BTC/BRL spot median R$ 511,200."""
    kwargs = dict(
        btc_usd_cents=9_000_000,
        ptax_usd_brl_micro=5_680_000,
        ptax_date="2026-12-08",
        btc_brl_spot_prices={"venue_a": 511_000.0,
                             "venue_b": 511_200.0,
                             "venue_c": 511_400.0},
        now=NOW)
    kwargs.update(overrides)
    return brl_leg.build_brl_leg(**kwargs)


class DerivedPriceTest(unittest.TestCase):
    def test_section_3_5_derivation_exact(self):
        # 90,000 x 5.68 = 511,200 -> 51,120,000 centavos.
        self.assertEqual(
            brl_leg.derived_btc_brl_cents(9_000_000, 5_680_000),
            51_120_000)

    def test_rounding_half_to_even_in_integers(self):
        # 1 x 1.50 = 1.5 centavos -> 2; 1 x 2.50 = 2.5 -> 2;
        # 3 x 1.50 = 4.5 -> 4 (half to even, no float).
        self.assertEqual(brl_leg.derived_btc_brl_cents(1, 1_500_000), 2)
        self.assertEqual(brl_leg.derived_btc_brl_cents(1, 2_500_000), 2)
        self.assertEqual(brl_leg.derived_btc_brl_cents(3, 1_500_000), 4)
        # 90,000.01 x 5.68 = 511,200.0568 -> 51,120,006 centavos.
        self.assertEqual(
            brl_leg.derived_btc_brl_cents(9_000_001, 5_680_000),
            51_120_006)

    def test_derived_refuses_malformed_inputs(self):
        for bad in (True, 0, -9_000_000, 9_000_000.0, "9000000", None):
            with self.assertRaises(ValueError):
                brl_leg.derived_btc_brl_cents(bad, 5_680_000)
            with self.assertRaises(ValueError):
                brl_leg.derived_btc_brl_cents(9_000_000, bad)


class DesignLegTest(unittest.TestCase):
    def test_design_leg_is_clean(self):
        leg, halts = design_leg()
        self.assertEqual(halts, [])
        self.assertEqual(leg["settlement_btc_brl_cents"], 51_120_000)
        self.assertEqual(leg["mint_redeem_btc_brl_cents"], 51_120_000)
        self.assertEqual(leg["cross_divergence_bps"], 0.0)
        self.assertEqual(leg["sources"],
                         {"btc_brl_spot": ["venue_a", "venue_b",
                                           "venue_c"]})
        self.assertEqual(leg["discarded"], {"btc_brl_spot": []})
        self.assertEqual(leg["ptax_date"], "2026-12-08")

    def test_ptax_fixes_settlement_live_quote_moves_mint_redeem(self):
        # Live median R$ 512,000 vs PTAX-derived R$ 511,200:
        # divergence 80,000 / 51,120,000 = 15.65 bps, inside
        # the 50 bps halt, so both prices stand -- and each
        # purpose selects its own, never the other.
        leg, halts = design_leg(btc_brl_spot_prices={
            "venue_a": 511_900.0, "venue_b": 512_000.0,
            "venue_c": 512_100.0})
        self.assertEqual(halts, [])
        self.assertEqual(leg["cross_divergence_bps"], 15.65)
        self.assertEqual(
            brl_leg.select_price_cents(leg, "settlement"), 51_120_000)
        self.assertEqual(
            brl_leg.select_price_cents(leg, "roll"), 51_120_000)
        self.assertEqual(
            brl_leg.select_price_cents(leg, "mint"), 51_200_000)
        self.assertEqual(
            brl_leg.select_price_cents(leg, "redeem"), 51_200_000)

    def test_unknown_purpose_refuses(self):
        leg, halts = design_leg()
        self.assertEqual(halts, [])
        with self.assertRaises(ValueError):
            brl_leg.select_price_cents(leg, "amm_rate")
        with self.assertRaises(ValueError):
            brl_leg.select_price_cents({"kind": "other"}, "mint")


class CrossDivergenceHaltTest(unittest.TestCase):
    def test_exactly_fifty_bps_does_not_halt(self):
        # R$ 513,756 is R$ 511,200 + 0.5% exactly: 50.00 bps,
        # at the threshold, not over it (strict > halt).
        leg, halts = design_leg(btc_brl_spot_prices={
            "venue_a": 513_700.0, "venue_b": 513_756.0,
            "venue_c": 513_800.0})
        self.assertEqual(halts, [])
        self.assertEqual(leg["cross_divergence_bps"], 50.0)
        # Same boundary below: R$ 508,644 = 511,200 - 0.5%.
        leg, halts = design_leg(btc_brl_spot_prices={
            "venue_a": 508_600.0, "venue_b": 508_644.0,
            "venue_c": 508_700.0})
        self.assertEqual(halts, [])
        self.assertEqual(leg["cross_divergence_bps"], 50.0)

    def test_one_centavo_past_fifty_bps_halts_whole(self):
        leg, halts = design_leg(btc_brl_spot_prices={
            "venue_a": 513_700.0, "venue_b": 513_756.01,
            "venue_c": 513_800.0})
        self.assertIsNotNone(leg)
        self.assertEqual(len(halts), 1)
        self.assertIn("cross divergence", halts[0])
        with self.assertRaises(ValueError):
            brl_leg.select_price_cents(leg, "settlement", halts)
        with self.assertRaises(ValueError):
            brl_leg.select_price_cents(leg, "mint", halts)

    def test_ptax_unit_error_is_caught_by_the_cross_check(self):
        # PTAX passed in units (5) instead of micro (5_680_000)
        # derives 45 centavos; the live cross-check halts it
        # rather than settling a vault at R$ 0.45.
        leg, halts = design_leg(ptax_usd_brl_micro=5)
        self.assertEqual(leg["settlement_btc_brl_cents"], 45)
        self.assertTrue(any("cross divergence" in h for h in halts))


class PtaxFreshnessTest(unittest.TestCase):
    def test_fresh_and_weekend_gap_dates_pass(self):
        # Same-day fix, and a fix 3 calendar days old (Friday
        # fix still in force Monday) are both fresh.
        self.assertIsNone(
            brl_leg.ptax_reference_failure("2026-12-08", NOW))
        self.assertIsNone(
            brl_leg.ptax_reference_failure("2026-12-05", NOW))
        # Exactly at the 7-day bound still passes.
        leg, halts = design_leg(ptax_date="2026-12-01")
        self.assertEqual(halts, [])
        self.assertIsNotNone(leg)

    def test_stale_ptax_halts(self):
        # 2026-11-30 is 8 days before 2026-12-08: over the bound.
        leg, halts = design_leg(ptax_date="2026-11-30")
        self.assertIsNone(leg)
        self.assertTrue(any("8 days old" in h for h in halts))

    def test_future_and_malformed_ptax_dates_halt(self):
        # One day of date-line slack passes; two days future
        # is not a fix that exists yet.
        leg, halts = design_leg(ptax_date="2026-12-09")
        self.assertEqual(halts, [])
        leg, halts = design_leg(ptax_date="2026-12-10")
        self.assertIsNone(leg)
        self.assertTrue(any("in the future" in h for h in halts))
        for bad in (None, "08/12/2026", "2026-13-01", 20261208):
            leg, halts = design_leg(ptax_date=bad)
            self.assertIsNone(leg, bad)
            self.assertTrue(any("ptax" in h for h in halts), bad)

    def test_missing_ptax_leg_halts(self):
        leg, halts = design_leg(ptax_usd_brl_micro=None)
        self.assertIsNone(leg)
        self.assertIn("ptax: PTAX reference leg missing", halts)


class SpotSourceTest(unittest.TestCase):
    def test_too_few_spot_sources_halt(self):
        leg, halts = design_leg(btc_brl_spot_prices={
            "venue_a": 511_200.0, "venue_b": 511_200.0})
        self.assertIsNone(leg)
        self.assertTrue(any("2 sources, need 3" in h for h in halts))

    def test_median_discard_drops_outlier_venue(self):
        # Median of the four is R$ 511,300; venue_d at
        # R$ 600,000 is over 1% away and discarded, leaving
        # the R$ 511,200 median of the three kept venues.
        leg, halts = design_leg(btc_brl_spot_prices={
            "venue_a": 511_000.0, "venue_b": 511_200.0,
            "venue_c": 511_400.0, "venue_d": 600_000.0})
        self.assertEqual(halts, [])
        self.assertEqual(leg["discarded"],
                         {"btc_brl_spot": ["venue_d"]})
        self.assertEqual(leg["mint_redeem_btc_brl_cents"], 51_120_000)

    def test_discard_fallback_halts(self):
        # Four venues so dispersed that the 1% discard empties
        # the set: a fallback median is a halt, not a price.
        leg, halts = design_leg(btc_brl_spot_prices={
            "venue_a": 100.0, "venue_b": 200.0,
            "venue_c": 300.0, "venue_d": 400.0})
        self.assertTrue(any("fallback" in h for h in halts))

    def test_malformed_spot_prices_halt_named(self):
        for bad in (True, 0, -511_200.0, float("nan"),
                    float("inf"), "511200"):
            leg, halts = design_leg(btc_brl_spot_prices={
                "venue_a": 511_200.0, "venue_b": bad,
                "venue_c": 511_200.0})
            self.assertIsNone(leg, bad)
            self.assertTrue(
                any("venue_b" in h for h in halts), (bad, halts))

    def test_malformed_btc_usd_cents_halt(self):
        for bad in (True, 0, -9_000_000, 9_000_000.0, None):
            leg, halts = design_leg(btc_usd_cents=bad)
            self.assertIsNone(leg, bad)
            self.assertTrue(
                any("btc_usd_cents" in h for h in halts), bad)


if __name__ == "__main__":
    unittest.main()
