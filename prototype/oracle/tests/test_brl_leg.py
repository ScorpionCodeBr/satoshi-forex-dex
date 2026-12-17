# Offline tests for the SFD Phase 2 SATBRL oracle leg
# (prototype/oracle/brl_leg.py, WHITEPAPER.md section 3.5).
# No network: every price below is a hand-computed literal at
# the section 3.5 researched December 2026 design rates
# (BTC/USD 90,000, USD/BRL 5.68, BTC/BRL R$ 511,200), not a
# live quote and not the module's formula run backwards.
# PTAX sides straddle the design rate at the section 3.5
# average gap: buy 5.679660, sell 5.680340 (spread 0.000680
# = 1.20 bps), midpoint 5.68 exactly (DECISIONS.md
# section 20), so every R$ 511,200 literal below stands.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import brl_leg  # noqa: E402

# 2026-12-08 16:00 UTC, the section 3.5 design-rate date.
NOW = 1_796_745_600


def design_leg(**overrides):
    """Leg at the section 3.5 design rates: BTC/USD US$ 90,000
    (9_000_000 cents), PTAX buy 5.679660 / sell 5.680340
    (midpoint 5.68), live BTC/BRL spot median R$ 511,200."""
    kwargs = dict(
        btc_usd_cents=9_000_000,
        ptax_buy_usd_brl_micro=5_679_660,
        ptax_sell_usd_brl_micro=5_680_340,
        ptax_date="2026-12-08",
        btc_brl_spot_prices={"venue_a": 511_000.0,
                             "venue_b": 511_200.0,
                             "venue_c": 511_400.0},
        now=NOW)
    kwargs.update(overrides)
    return brl_leg.build_brl_leg(**kwargs)


class DerivedPriceTest(unittest.TestCase):
    def test_section_3_5_derivation_exact(self):
        # Midpoint of buy 5.679660 / sell 5.680340 is 5.68;
        # 90,000 x 5.68 = 511,200 -> 51,120,000 centavos.
        self.assertEqual(
            brl_leg.derived_btc_brl_cents(
                9_000_000, 5_679_660, 5_680_340),
            51_120_000)
        # Either side alone would move the fix by the
        # half-spread: buy-only 90,000 x 5.679660 =
        # R$ 511,169.40, sell-only 90,000 x 5.680340 =
        # R$ 511,230.60 -- R$ 30.60 each way, 0.60 bps.
        self.assertEqual(
            brl_leg.derived_btc_brl_cents(
                9_000_000, 5_679_660, 5_679_660),
            51_116_940)
        self.assertEqual(
            brl_leg.derived_btc_brl_cents(
                9_000_000, 5_680_340, 5_680_340),
            51_123_060)

    def test_rounding_half_to_even_in_integers(self):
        # 1 x 1.50 = 1.5 centavos -> 2; 1 x 2.50 = 2.5 -> 2;
        # 3 x 1.50 = 4.5 -> 4 (half to even, no float).
        self.assertEqual(
            brl_leg.derived_btc_brl_cents(1, 1_500_000, 1_500_000), 2)
        self.assertEqual(
            brl_leg.derived_btc_brl_cents(1, 2_500_000, 2_500_000), 2)
        self.assertEqual(
            brl_leg.derived_btc_brl_cents(3, 1_500_000, 1_500_000), 4)
        # 90,000.01 x 5.68 = 511,200.0568 -> 51,120,006 centavos.
        self.assertEqual(
            brl_leg.derived_btc_brl_cents(
                9_000_001, 5_679_660, 5_680_340),
            51_120_006)
        # Odd buy+sell sum = exact half-micro midpoint, never
        # pre-rounded: buy 5.679660 / sell 5.680341 midpoint
        # 5.6800005; 90,000 x 5.6800005 = R$ 511,200.045 =
        # 51,120,004.5 centavos -> half-to-even 51,120,004.
        self.assertEqual(
            brl_leg.derived_btc_brl_cents(
                9_000_000, 5_679_660, 5_680_341),
            51_120_004)

    def test_derived_refuses_malformed_inputs(self):
        for bad in (True, 0, -9_000_000, 9_000_000.0, "9000000", None):
            with self.assertRaises(ValueError):
                brl_leg.derived_btc_brl_cents(
                    bad, 5_679_660, 5_680_340)
            with self.assertRaises(ValueError):
                brl_leg.derived_btc_brl_cents(
                    9_000_000, bad, 5_680_340)
            with self.assertRaises(ValueError):
                brl_leg.derived_btc_brl_cents(
                    9_000_000, 5_679_660, bad)
        # Inverted pair: buy above sell is not a dealer market.
        with self.assertRaises(ValueError):
            brl_leg.derived_btc_brl_cents(
                9_000_000, 5_680_340, 5_679_660)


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
        self.assertEqual(leg["ptax_buy_usd_brl_micro"], 5_679_660)
        self.assertEqual(leg["ptax_sell_usd_brl_micro"], 5_680_340)
        # Twice the midpoint in micro: 5,679,660 + 5,680,340.
        self.assertEqual(leg["ptax_midpoint_twice_micro"], 11_360_000)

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
        leg, halts = design_leg(ptax_buy_usd_brl_micro=5,
                                ptax_sell_usd_brl_micro=5)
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
        # Each side missing halts by name; the midpoint is
        # never silently replaced by the surviving side.
        leg, halts = design_leg(ptax_buy_usd_brl_micro=None)
        self.assertIsNone(leg)
        self.assertTrue(any("ptax_buy_usd_brl_micro missing" in h
                            for h in halts), halts)
        leg, halts = design_leg(ptax_sell_usd_brl_micro=None)
        self.assertIsNone(leg)
        self.assertTrue(any("ptax_sell_usd_brl_micro missing" in h
                            for h in halts), halts)
        leg, halts = design_leg(ptax_buy_usd_brl_micro=None,
                                ptax_sell_usd_brl_micro=None)
        self.assertIsNone(leg)
        self.assertTrue(any("ptax_buy_usd_brl_micro missing" in h
                            for h in halts), halts)

    def test_inverted_or_malformed_ptax_pair_halts(self):
        # Buy above sell: swapped/corrupted feed, refused.
        leg, halts = design_leg(ptax_buy_usd_brl_micro=5_680_340,
                                ptax_sell_usd_brl_micro=5_679_660)
        self.assertIsNone(leg)
        self.assertTrue(any("inverted pair" in h for h in halts),
                        halts)
        for field in ("ptax_buy_usd_brl_micro",
                      "ptax_sell_usd_brl_micro"):
            for bad in (True, 0, -5_680_000, 5.68, "5.68"):
                leg, halts = design_leg(**{field: bad})
                self.assertIsNone(leg, (field, bad))
                self.assertTrue(any(field in h for h in halts),
                                (field, bad, halts))

    def test_legacy_single_micro_leg_refuses_selection(self):
        # Pre-section-20 leg: one micro value, side unrecorded.
        # Selection refuses by name instead of reinterpreting
        # it as buy, sell or midpoint.
        leg, halts = design_leg()
        self.assertEqual(halts, [])
        legacy = dict(leg)
        del legacy["ptax_buy_usd_brl_micro"]
        del legacy["ptax_sell_usd_brl_micro"]
        del legacy["ptax_midpoint_twice_micro"]
        legacy["ptax_usd_brl_micro"] = 5_680_000
        for purpose in ("settlement", "roll", "mint", "redeem"):
            with self.assertRaises(ValueError) as ctx:
                brl_leg.select_price_cents(legacy, purpose)
            self.assertIn("legacy", str(ctx.exception))
        # A tampered midpoint field or inverted pair in a
        # presented leg refuses the same way.
        for mutate in (
                lambda l: l.update(ptax_midpoint_twice_micro=11_360_002),
                lambda l: l.update(ptax_buy_usd_brl_micro=5_680_340,
                                   ptax_sell_usd_brl_micro=5_679_660),
                lambda l: l.pop("ptax_sell_usd_brl_micro")):
            bad = dict(leg)
            mutate(bad)
            with self.assertRaises(ValueError):
                brl_leg.select_price_cents(bad, "settlement")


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
