# Offline tests for the SFD hybrid AMM swap properties (Phase 3
# preparation, ROADMAP.md): the whitepaper sections 4.2/4.5 and
# DECISIONS.md sections 8-10 specification checked as spec-level
# invariants (conservation, reserve bounds, CL price inside its
# range, no free money at the oracle rate from a balanced pool,
# round-trip and splitting bounds, refusal atomicity, 80/20/0
# fee-split conservation), never against a reimplementation of
# the CL or stableswap formulas in amm.py. The full grid lives in
# scripts/verify_amm_properties.py; this wraps the same
# properties at a reduced grid plus hand-computed fixed vectors.
# Property verification over a grid is not a formal proof and not
# an independent audit.

import importlib.util
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import amm  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "verify_amm_properties",
    Path(__file__).resolve().parents[2]
    / "scripts" / "verify_amm_properties.py")
verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify)


def genesis_pool():
    # Balanced at the 1.08 oracle rate, decided genesis defaults
    # (A = 25, CL range 50 bps): each sub-pool holds EUR
    # 231,481.48 / USD 250,000.00.
    return amm.HybridAmm(
        "EUR", "USD", oracle_rate_num=108, oracle_rate_den=100,
        cl_base_cents=23_148_148, cl_quote_cents=25_000_000,
        ss_base_cents=23_148_148, ss_quote_cents=25_000_000)


class TestAmmPropertiesReducedGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = verify.run_all(reduced=True)

    def test_no_property_fails(self):
        self.assertEqual(self.results.failures, [])

    def test_every_property_actually_ran(self):
        # A property that silently ran zero checks proves nothing.
        expected = {
            "constants", "genesis_params_for_volatility",
            "genesis_reserve_split", "invalid_input_refused",
            "quote_purity", "refusal_atomicity",
            "conservation_input_split", "conservation_gross",
            "conservation_net_fee", "fee_spec_5bp_floor",
            "dust_leg_rule", "output_within_reserves",
            "cl_hard_stop_before_stableswap",
            "cl_leg_price_within_range",
            "no_free_money_balanced_gross",
            "no_free_money_balanced_net", "min_amount_out_boundary",
            "quote_equals_swap", "swap_reserve_accounting",
            "swap_fee_accounting", "swap_pool_accounting",
            "reserves_nonnegative_after_swap", "journal_grows_by_one",
            "fee_split_conservation", "fee_claim_conservation",
            "monotonicity_net_out",
            "average_price_increase_bounded_balanced",
            "round_trip_never_profits_balanced",
            "round_trip_never_profits_reachable",
            "splitting_gain_at_most_two_cents",
            "split_never_succeeds_where_single_refuses",
            "sequence_cumulative_fees",
            "pool_value_never_below_genesis_balanced",
        }
        for name in expected:
            self.assertGreater(self.results.counts.get(name, 0), 0,
                               f"property {name} ran no checks")

    def test_refusals_counted_separately(self):
        # Refusals (dust, drain, min_amount_out) are counted, and
        # are not property passes.
        self.assertGreater(self.results.refusals.get("quote", 0), 0)
        self.assertGreater(
            self.results.refusals.get("min_amount_out", 0), 0)

    def test_measured_worst_values_within_spec_bounds(self):
        worst_max = self.results.worst_max
        worst_min = self.results.worst_min
        # Balanced pool: gross output value at the oracle rate
        # never exceeds the input value (measured worst is in
        # fact negative on the grid).
        self.assertLessEqual(worst_max["balanced_gross_gain_cents"][0], 0)
        # Round trips from balanced and reachable states never
        # profit; the best measured outcome loses 1 cent.
        self.assertLessEqual(worst_max["round_trip_gain_balanced"][0], 0)
        self.assertLessEqual(worst_max["round_trip_gain_reachable"][0], 0)
        # Splitting gains at most the 2-cent flooring bound.
        self.assertLessEqual(worst_max["splitting_gain_cents"][0], 2)
        # Pool oracle value never falls below genesis (script
        # asserts >= -1 cent of flooring; measured min is
        # positive).
        self.assertGreaterEqual(
            worst_min["pool_value_delta_cents_balanced"][0], -1)
        # CL leg value ratio stays inside the 50 bp range bound
        # (1.005) up to one output cent of flooring.
        self.assertLessEqual(worst_max["cl_leg_value_ratio"][0],
                             Fraction(101, 100))
        # The imbalanced-pool oracle gain is a measured finding,
        # not asserted away: it is positive on the grid
        # (arbitrage toward balance).
        self.assertGreater(worst_max["imbalanced_oracle_gain_bps"][0], 0)
        self.assertGreater(
            worst_max["round_trip_gain_imbalanced"][0], 0)


class TestHandComputedVectors(unittest.TestCase):
    """Fixed vectors computed by hand from the specification."""

    def test_whitepaper_4_2_fee_table(self):
        # WHITEPAPER.md section 4.2 worked swaps, in cents:
        # gross, fee 0.05% floored, net.
        for gross, fee, net in ((1_080_000, 540, 1_079_460),
                                (5_400_000, 2_700, 5_397_300),
                                (5_832_000, 2_916, 5_829_084)):
            self.assertEqual(gross * 5 // 10_000, fee)
            self.assertEqual(gross - fee, net)

    def test_fee_split_vectors(self):
        # DECISIONS.md section 8: 80/20/0, LP floored, insurance
        # takes the remainder, protocol zero.
        for total, expected in (
                (0, {"lp": 0, "insurance": 0, "protocol": 0}),
                (1, {"lp": 0, "insurance": 1, "protocol": 0}),
                (5, {"lp": 4, "insurance": 1, "protocol": 0}),
                (100, {"lp": 80, "insurance": 20, "protocol": 0}),
                (101, {"lp": 80, "insurance": 21, "protocol": 0}),
                (1_000_001,
                 {"lp": 800_000, "insurance": 200_001, "protocol": 0})):
            self.assertEqual(amm.split_fee_amount(total), expected)

    def test_genesis_reserve_split_vector(self):
        # DECISIONS.md section 9: CL leg floored at 50%,
        # stableswap takes the exact remainder.
        self.assertEqual(amm.genesis_reserves(101, 203),
                         (50, 101, 51, 102))

    def test_genesis_params_vectors(self):
        # DECISIONS.md section 8: range =
        # clamp(25, round(50 * (vol/8%)^2), 200) bps, A = 10
        # above 11% vol.
        self.assertEqual(amm.genesis_params_for_volatility(800), (25, 50))
        self.assertEqual(amm.genesis_params_for_volatility(400), (25, 25))
        self.assertEqual(
            amm.genesis_params_for_volatility(1600), (10, 200))

    def test_dust_refusal_and_one_cent_swap(self):
        # At rate 1.08 one USD cent buys less than one EUR cent
        # at any price inside the CL range (best price is the
        # range low edge 1.08/1.005, so at most 0.9307 EUR
        # cents, flooring to zero): the dust swap refuses whole.
        pool = genesis_pool()
        with self.assertRaises(amm.AmmError):
            pool.swap(amm.QUOTE_TO_BASE, 1)
        # One EUR cent sells for floor(1.08-ish) = 1 USD cent,
        # fee floor(1 * 5 / 10000) = 0.
        applied = pool.swap(amm.BASE_TO_QUOTE, 1)
        self.assertEqual(applied.gross_out_cents, 1)
        self.assertEqual(applied.fee_cents, 0)
        self.assertEqual(applied.net_out_cents, 1)

    def test_balanced_quote_against_oracle_value(self):
        # Selling EUR 10,000.00 (1,000,000 cents) into the
        # balanced genesis pool: gross cannot exceed the oracle
        # value USD 10,800.00 (no free money), the fee is the
        # spec floor of 5 bps of gross, and the net is within
        # 20 bps all-in of the oracle value (5 bps fee plus
        # small in-range slippage at ~2% of pool input reserves).
        q = genesis_pool().quote(amm.BASE_TO_QUOTE, 1_000_000)
        self.assertLessEqual(q.gross_out_cents, 1_080_000)
        self.assertEqual(q.fee_cents, q.gross_out_cents * 5 // 10_000)
        self.assertEqual(q.net_out_cents,
                         q.gross_out_cents - q.fee_cents)
        self.assertGreater(q.net_out_cents,
                           1_080_000 * (10_000 - 20) // 10_000)

    def test_round_trip_loses_at_least_the_fees(self):
        # EUR 1,000.00 -> USD -> EUR on the balanced genesis
        # pool returns less than it started with (two 5 bp fees
        # alone cost ~10 bps), but not catastrophically less.
        pool = genesis_pool()
        first = pool.swap(amm.BASE_TO_QUOTE, 100_000)
        back = pool.swap(amm.QUOTE_TO_BASE, first.net_out_cents)
        self.assertLess(back.net_out_cents, 100_000)
        self.assertGreater(back.net_out_cents, 99_800)


class TestMeasuredCounterexamples(unittest.TestCase):
    """Regression pins for measured findings from the full grid
    (scripts/verify_amm_properties.py). These are observed
    implementation outputs recorded as evidence, not spec
    oracles: if they change, the finding must be re-examined,
    not silently updated."""

    def test_imbalanced_genesis_round_trip_profits(self):
        # Centred CL leg beside a heavily base-heavy stableswap
        # leg: buy base cheap from the stableswap leg, sell it
        # back into the CL leg near the centre. Measured gain
        # 262,344 cents on 38,500,000 in. This genesis shape is
        # not reachable by swaps from balanced genesis (CL
        # routes first); see the script docstring.
        pool = amm.HybridAmm(
            "EUR", "USD", oracle_rate_num=108, oracle_rate_den=100,
            cl_base_cents=23_148_148, cl_quote_cents=25_000_000,
            ss_base_cents=40_000_000, ss_quote_cents=10_000_000)
        first = pool.swap(amm.QUOTE_TO_BASE, 38_500_000)
        back = pool.swap(amm.BASE_TO_QUOTE, first.net_out_cents)
        self.assertEqual(back.net_out_cents - 38_500_000, 262_344)

    def test_splitting_gain_attains_two_cent_bound(self):
        # A = 50, range 100 bps, amount beyond reserves:
        # two halves beat the single swap by exactly the
        # 2-cent flooring bound.
        def pool():
            return amm.HybridAmm(
                "EUR", "USD", oracle_rate_num=108, oracle_rate_den=100,
                cl_base_cents=23_148_148, cl_quote_cents=25_000_000,
                cl_range_bps=100, ss_base_cents=23_148_148,
                ss_quote_cents=25_000_000, ss_amplification=50)
        amount = 57_870_370
        single = pool().swap(amm.BASE_TO_QUOTE, amount).net_out_cents
        split_pool = pool()
        split = (split_pool.swap(amm.BASE_TO_QUOTE,
                                 amount // 2).net_out_cents
                 + split_pool.swap(amm.BASE_TO_QUOTE,
                                   amount - amount // 2).net_out_cents)
        self.assertEqual(split - single, 2)


if __name__ == "__main__":
    unittest.main()
