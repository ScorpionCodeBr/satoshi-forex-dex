# Offline tests for the SFD Phase 2 stress-TWAP selection
# (DECISIONS.md section 3). Pure module, no network, not wired into
# signing: Phase 1 still attests the plain 1-hour TWAP.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stress_twap  # noqa: E402
from stress_twap import (  # noqa: E402
    StressWindowDataMissing,
    circuit_breaker_fires,
    select_amm_rate,
    select_attested_price,
    select_from_samples,
    stress_window_fires,
)

# Design base $90,000 in cents; helpers keep the arithmetic visible.
USD = 100
BASE = 90_000 * USD


def linear_hour_samples(start_cents, end_cents, hour_end=3600):
    """61 per-minute samples, linear from start to end over the hour.

    Per-minute medians are the Phase 1 sample shape. A linear path
    makes the trapezoid TWAPs exact midpoints, so expected values
    below are arithmetic, not fitted.
    """
    hour_start = hour_end - 3600
    return [(hour_start + 60 * i,
             start_cents + (end_cents - start_cents) * i // 60)
            for i in range(61)]


class NormalHourTest(unittest.TestCase):
    def test_normal_hour_attests_1h_twap(self):
        sel = select_attested_price(
            BASE, 95_000 * USD, 92_500 * USD, 94_000 * USD, BASE)
        self.assertEqual(sel.window_seconds, 3600)
        self.assertEqual(sel.attested_price_cents, 92_500 * USD)
        self.assertFalse(sel.stress)
        self.assertFalse(sel.breaker_active)

    def test_normal_hour_needs_no_quarter_twap(self):
        sel = select_attested_price(BASE, 95_000 * USD, 92_500 * USD,
                                    None, BASE)
        self.assertEqual(sel.window_seconds, 3600)
        self.assertIsNone(sel.quarter_hour_twap_cents)


class StressBoundaryTest(unittest.TestCase):
    def test_exactly_plus_and_minus_20pct_do_not_fire(self):
        # DECISIONS.md section 3: strictly greater; exactly +/-20%
        # keeps the 1-hour TWAP even with a 15-minute TWAP present.
        for end in (108_000 * USD, 72_000 * USD):
            self.assertFalse(stress_window_fires(BASE, end), end)
            sel = select_attested_price(
                BASE, end, 99_000 * USD, 107_000 * USD, BASE)
            self.assertEqual(sel.window_seconds, 3600, end)
            self.assertEqual(sel.attested_price_cents, 99_000 * USD, end)

    def test_one_cent_past_20pct_fires_both_directions(self):
        for end in (108_000 * USD + 1, 72_000 * USD - 1):
            self.assertTrue(stress_window_fires(BASE, end), end)
            sel = select_attested_price(
                BASE, end, 99_000 * USD, 107_000 * USD, BASE)
            self.assertEqual(sel.window_seconds, 900, end)
            self.assertTrue(sel.stress, end)
            self.assertEqual(sel.attested_price_cents, 107_000 * USD, end)

    def test_one_cent_inside_20pct_does_not_fire(self):
        for end in (108_000 * USD - 1, 72_000 * USD + 1):
            self.assertFalse(stress_window_fires(BASE, end), end)


class CircuitBreakerTest(unittest.TestCase):
    def test_first_crash_hour_shortens_without_breaker(self):
        # -30% hour, linear: 1h TWAP $76,500 (-15% hour-over-hour),
        # last-15m TWAP $66,375. Shortening fires, breaker does not:
        # the breaker never reads the shortened attested price
        # ($66,375 vs $90,000 would be -26.25%).
        sel = select_attested_price(
            BASE, 63_000 * USD, 76_500 * USD, 66_375 * USD, BASE)
        self.assertTrue(sel.stress)
        self.assertEqual(sel.window_seconds, 900)
        self.assertEqual(sel.attested_price_cents, 66_375 * USD)
        self.assertFalse(sel.breaker_active)

    def test_second_crash_hour_trips_breaker(self):
        # Second -30% hour ($63,000 -> $44,100): 1h TWAP $53,550 is
        # -30% against the previous hour's $76,500.
        sel = select_attested_price(
            63_000 * USD, 44_100 * USD, 53_550 * USD,
            46_462_50, 76_500 * USD)
        self.assertTrue(sel.stress)
        self.assertTrue(sel.breaker_active)
        self.assertIn("circuit breaker", sel.detail)

    def test_breaker_without_stress_keeps_1h_window(self):
        # Slow drift: within-hour +5%, but the 1h TWAP is >20% below
        # the previous hour's. Breaker reports; window stays 3600.
        sel = select_attested_price(
            80_000 * USD, 84_000 * USD, 82_000 * USD, None,
            110_000 * USD)
        self.assertFalse(sel.stress)
        self.assertTrue(sel.breaker_active)
        self.assertEqual(sel.window_seconds, 3600)
        self.assertEqual(sel.attested_price_cents, 82_000 * USD)

    def test_breaker_boundary_is_strict(self):
        self.assertFalse(circuit_breaker_fires(BASE, 108_000 * USD))
        self.assertFalse(circuit_breaker_fires(BASE, 72_000 * USD))
        self.assertTrue(circuit_breaker_fires(BASE, 108_000 * USD + 1))
        self.assertTrue(circuit_breaker_fires(BASE, 72_000 * USD - 1))


class FailClosedTest(unittest.TestCase):
    def test_stress_without_quarter_twap_refuses_by_name(self):
        with self.assertRaises(StressWindowDataMissing):
            select_attested_price(BASE, 63_000 * USD, 76_500 * USD,
                                  None, BASE)

    def test_stress_with_gapped_last_15_minutes_refuses_by_name(self):
        samples = [s for s in linear_hour_samples(BASE, 63_000 * USD)
                   if not 2700 < s[0] < 3600]
        with self.assertRaises(StressWindowDataMissing):
            select_from_samples(samples, 3600, BASE)

    def test_gapped_hour_refuses_even_without_stress(self):
        samples = [s for s in linear_hour_samples(BASE, 95_000 * USD)
                   if not 600 < s[0] < 1800]
        with self.assertRaises(ValueError) as ctx:
            select_from_samples(samples, 3600, BASE)
        self.assertNotIsInstance(ctx.exception, StressWindowDataMissing)

    def test_missing_boundary_sample_refuses(self):
        samples = linear_hour_samples(BASE, 63_000 * USD)[1:]
        with self.assertRaisesRegex(ValueError, "hour_start"):
            select_from_samples(samples, 3600, BASE)
        samples = linear_hour_samples(BASE, 63_000 * USD)[:-1]
        with self.assertRaisesRegex(ValueError, "hour_end"):
            select_from_samples(samples, 3600, BASE)


class WorkedExampleTest(unittest.TestCase):
    def test_minus_30pct_crash_hour_from_samples(self):
        # Assumption stated: linear per-minute path $90,000 ->
        # $63,000 over the hour, previous hour flat at $90,000.
        # Trapezoid midpoints: 1h TWAP (90,000+63,000)/2 = $76,500;
        # last 15 minutes run $69,750 -> $63,000, midpoint $66,375.
        sel = select_from_samples(
            linear_hour_samples(BASE, 63_000 * USD), 3600, BASE)
        self.assertEqual(sel.hour_twap_cents, 76_500 * USD)
        self.assertEqual(sel.quarter_hour_twap_cents, 66_375 * USD)
        self.assertEqual(sel.attested_price_cents, 66_375 * USD)
        self.assertEqual(sel.window_seconds, 900)
        self.assertTrue(sel.stress)
        self.assertFalse(sel.breaker_active)

    def test_second_crash_hour_from_samples_trips_breaker(self):
        # $63,000 -> $44,100 linear: 1h TWAP $53,550; last 15
        # minutes $48,825 -> $44,100, midpoint $46,462.50.
        sel = select_from_samples(
            linear_hour_samples(63_000 * USD, 44_100 * USD),
            3600, 76_500 * USD)
        self.assertEqual(sel.hour_twap_cents, 53_550 * USD)
        self.assertEqual(sel.attested_price_cents, 46_462_50)
        self.assertTrue(sel.stress)
        self.assertTrue(sel.breaker_active)

    def test_flat_hour_from_samples(self):
        sel = select_from_samples(
            linear_hour_samples(BASE, BASE), 3600, BASE)
        self.assertEqual(
            (sel.window_seconds, sel.attested_price_cents,
             sel.stress, sel.breaker_active),
            (3600, BASE, False, False))


class InvalidInputTest(unittest.TestCase):
    def test_precomputed_inputs_refuse_non_positive_ints(self):
        good = dict(hour_start_cents=BASE, hour_end_cents=BASE,
                    hour_twap_cents=BASE, quarter_hour_twap_cents=BASE,
                    previous_hour_twap_cents=BASE)
        for field in good:
            for bad in (0, -1, 90_000.0, True, "90000"):
                kwargs = dict(good, **{field: bad})
                with self.assertRaises(ValueError, msg=(field, bad)):
                    select_attested_price(**kwargs)
        # previous_hour_twap_cents omitted: breaker state unknown is
        # not "inactive".
        with self.assertRaises(ValueError):
            select_attested_price(BASE, BASE, BASE, BASE, None)

    def test_helpers_refuse_invalid(self):
        for bad in (0, -5, 1.5, False, None):
            with self.assertRaises(ValueError, msg=bad):
                stress_window_fires(bad, BASE)
            with self.assertRaises(ValueError, msg=bad):
                circuit_breaker_fires(BASE, bad)

    def test_samples_refuse_malformed_series(self):
        good = linear_hour_samples(BASE, BASE)
        cases = [
            [],
            [(0, BASE), (0, BASE)],                    # duplicate ts
            [(3600, BASE), (0, BASE)],                 # decreasing
            [(0, BASE), (3600, 90_000.0)],             # float cents
            [(0, BASE), (3600, True)],                 # bool cents
            [(0, BASE), (3600, 0)],                    # zero price
            [(0.0, BASE), (3600, BASE)],               # float ts
            [(0, BASE), (3600,)],                      # not a pair
        ]
        for samples in cases:
            with self.assertRaises(ValueError, msg=samples):
                select_from_samples(samples, 3600, BASE)
        with self.assertRaises(ValueError):
            select_from_samples(good, True, BASE)
        with self.assertRaises(ValueError):
            select_from_samples(good, 3600, None)

    def test_phase1_signing_window_unchanged(self):
        # Selection is Phase 2 only: the Phase 1 round still pins
        # the 3600-second window this module can shorten past.
        import oracle
        self.assertEqual(oracle.TWAP_WINDOW_SECONDS, 3600)
        self.assertEqual(stress_twap.STRESS_WINDOW_SECONDS, 900)


class AmmRateSelectionTest(unittest.TestCase):
    """Whitepaper section 5 five-minute TWAP producer."""

    def test_latest_full_5min_window_exact_twap(self):
        # Linear $90,000 -> $96,000 over the hour: the last
        # 5 minutes run $95,500 -> $96,000, trapezoid midpoint
        # $95,750 exactly.
        sel = select_amm_rate(linear_hour_samples(BASE, 96_000 * USD))
        self.assertEqual(sel.window_seconds, 300)
        self.assertEqual((sel.twap_start, sel.twap_end), (3300, 3600))
        self.assertEqual(sel.attested_price_cents, 95_750 * USD)

    def test_missing_minute_refuses_no_shortening(self):
        samples = [(60 * i, BASE) for i in range(6)]  # 0..300
        del samples[3]
        with self.assertRaises(ValueError):
            select_amm_rate(samples)
        with self.assertRaises(ValueError):
            select_amm_rate([(0, BASE), (60, BASE)])

    def test_malformed_samples_refuse(self):
        for samples in ([], [(0, BASE), (0, BASE)],
                        [(0, BASE), (60, 90_000.0)],
                        [(0.0, BASE), (60, BASE)]):
            with self.assertRaises(ValueError, msg=samples):
                select_amm_rate(samples)


class ExactArithmeticRegressionTest(unittest.TestCase):
    """Defects from scripts/verify_stress_twap_properties.py
    (Phase 3 preparation): float dollars decided exact
    half-cent TWAPs by noise, a generator series was consumed
    twice, the amm_rate search was span-linear, malformed
    series leaked foreign exceptions or unpacked dicts, and
    selections could be forged into shapes no selector makes.
    """

    def test_half_cent_hour_twap_rounds_exactly(self):
        # Flat $50,377.77 with one interior minute 30 cents
        # higher: the hour TWAP is base + 1/2 cent exactly
        # (weight 60/3600), so round() half-even gives base+1.
        # Float dollars attested base.
        base = 5_037_777
        samples = [(60 * i, base) for i in range(61)]
        samples[30] = (1800, base + 30)
        sel = select_from_samples(samples, 3600, base)
        self.assertEqual(sel.hour_twap_cents, base + 1)

    def test_half_cent_quarter_and_amm_round_exactly(self):
        base = 5_113_331
        samples = [(60 * i, base) for i in range(61)]
        samples[45] = (2700, base + 15)  # quarter weight 30/900
        sel = select_from_samples(samples, 3600, base)
        self.assertEqual(sel.quarter_hour_twap_cents, base + 1)
        amm = [(60 * i, 5_037_777) for i in range(6)]
        amm[0] = (0, 5_037_777 + 5)  # bound weight 30/300
        self.assertEqual(select_amm_rate(amm).attested_price_cents,
                         5_037_778)

    def test_flat_huge_prices_keep_their_cent(self):
        for price in (10 ** 18 + 1, 10 ** 400):
            sel = select_from_samples(
                [(60 * i, price) for i in range(61)], 3600, price)
            self.assertEqual(sel.attested_price_cents, price)
            self.assertEqual(
                select_amm_rate([(60 * i, price) for i in range(6)])
                .attested_price_cents, price)

    def test_generator_series_is_materialized_once(self):
        amm = [(60 * i, BASE + i * 777) for i in range(11)]
        self.assertEqual(select_amm_rate(iter(amm)),
                         select_amm_rate(amm))
        self.assertEqual(select_amm_rate(s for s in amm),
                         select_amm_rate(amm))

    def test_sparse_amm_span_refuses_at_once(self):
        import signal

        def handler(signum, frame):
            raise TimeoutError("span-linear search")

        old = signal.signal(signal.SIGALRM, handler)
        signal.setitimer(signal.ITIMER_REAL, 5)
        try:
            with self.assertRaises(ValueError):
                select_amm_rate([(0, BASE), (10 ** 12, BASE)])
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)

    def test_malformed_series_refuse_with_module_error(self):
        class BadRepr:
            def __repr__(self):
                raise RuntimeError("hostile repr")

        class IntSub(int):
            pass

        cases = [
            123, True, "abcdef",
            {(60 * i, BASE): 1 for i in range(6)},      # dict series
            [{60 * i: 1, BASE: 2} for i in range(6)],   # dict pairs
            [BadRepr()],
            [(BadRepr(), BASE)],
            [(IntSub(60 * i), BASE) for i in range(6)],
            [(60 * i, IntSub(BASE)) for i in range(6)],
            [(10 ** 5000, BASE), (0, BASE)],
        ]
        for samples in cases:
            with self.assertRaises(ValueError, msg=type(samples)):
                select_amm_rate(samples)
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            select_amm_rate([(10 ** 5000, BASE), (0, BASE)])
        with self.assertRaises(ValueError):
            stress_window_fires(IntSub(BASE), BASE)

    def test_forged_selections_refuse(self):
        forged = [
            # stress with the normal window and no quarter TWAP
            dict(attested_price_cents=1, window_seconds=3600,
                 stress=True, breaker_active=False,
                 hour_twap_cents=BASE, quarter_hour_twap_cents=None),
            # normal hour attesting something other than its TWAP
            dict(attested_price_cents=1, window_seconds=3600,
                 stress=False, breaker_active=False,
                 hour_twap_cents=BASE, quarter_hour_twap_cents=None),
            dict(attested_price_cents=BASE, window_seconds=3600.0,
                 stress=False, breaker_active=False,
                 hour_twap_cents=BASE, quarter_hour_twap_cents=None),
        ]
        for kwargs in forged:
            with self.assertRaises(ValueError, msg=kwargs):
                stress_twap.StressTwapSelection(**kwargs)
        for kwargs in (
                dict(attested_price_cents=-5, window_seconds=3600,
                     twap_start=10, twap_end=0),
                dict(attested_price_cents=BASE, window_seconds=300,
                     twap_start=3330, twap_end=3630)):  # off grid
            with self.assertRaises(ValueError, msg=kwargs):
                stress_twap.AmmRateSelection(**kwargs)

    def test_huge_valid_selection_repr_is_bounded(self):
        sel = select_attested_price(10 ** 5000, 10 ** 5000,
                                    10 ** 5000, None, 10 ** 5000)
        self.assertLessEqual(len(repr(sel)), 400)


if __name__ == "__main__":
    unittest.main()
