# Offline tests for the SFD Phase 2 emulated hybrid AMM
# (amm.py): CL primary with hard stop, stableswap fallback,
# atomic refusal as the mint/redeem backstop handoff, and a
# hash-chained journal that re-derives on load.
#
# Cross-checks replicate the simulate.py shoot-out pool exactly
# per sub-pool: $1M balanced at oracle 1.08 is 46,296,296 EUR
# cents (500,000 / 1.08 EUR, floored to cents) and 50,000,000
# USD cents. Slippage is gross of the 5 bps fee, as in
# WHITEPAPER.md section 4.5. Tolerance 0.02 bp covers the
# table's two-decimal rounding plus integer-cent flooring of
# the output (under 0.01 bp on a 10,000 EUR trade).

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import amm  # noqa: E402

EUR_CENTS = 46_296_296   # 500,000 / 1.08 EUR, floored to cents
USD_CENTS = 50_000_000   # 500,000 USD


def pool(cl=(EUR_CENTS, USD_CENTS), ss=(EUR_CENTS, USD_CENTS),
         amplification=100, range_bps=10):
    return amm.HybridAmm(
        "EUR", "USD", oracle_rate_num=108, oracle_rate_den=100,
        cl_base_cents=cl[0], cl_quote_cents=cl[1],
        cl_range_bps=range_bps, ss_base_cents=ss[0],
        ss_quote_cents=ss[1], ss_amplification=amplification)


def slippage_bp(priced):
    # Sell-EUR slippage vs oracle 1.08, gross of fee (section 4.5).
    return (1.08 - priced.gross_out_cents
            / priced.amount_in_cents) / 1.08 * 10_000


def totals(state):
    # Per-currency reserves + fees, from a pool's accessors.
    return {currency: state.cl_reserves[currency]
            + state.ss_reserves[currency]
            + state.fee_balances[currency]
            for currency in ("EUR", "USD")}


class AmmTest(unittest.TestCase):
    # -- section 4.5 shoot-out cross-checks -------------------------

    def test_cl_slippage_matches_shoot_out(self):
        # 10,000 EUR and 100,000 EUR, CL only (in range, the
        # stableswap leg is never touched): 0.11 bp, 1.08 bp.
        for amount, expected in ((1_000_000, 0.11),
                                 (10_000_000, 1.08)):
            priced = pool().quote(amm.BASE_TO_QUOTE, amount)
            self.assertEqual(priced.ss_in_cents, 0)
            self.assertAlmostEqual(slippage_bp(priced), expected,
                                   delta=0.02)

    def test_stableswap_slippage_matches_shoot_out(self):
        # CL exhausted at its edge (no USD left in range), so
        # the whole 10,000 EUR routes to stableswap: A=100 is
        # 1.08 bp, A=1000 is 0.11 bp. Neither A is adopted;
        # both are explicit parameters here.
        for amplification, expected in ((100, 1.08), (1000, 0.11)):
            priced = pool(cl=(EUR_CENTS, 0),
                          amplification=amplification).quote(
                              amm.BASE_TO_QUOTE, 1_000_000)
            self.assertEqual(priced.cl_in_cents, 0)
            self.assertEqual(priced.ss_in_cents, 1_000_000)
            self.assertAlmostEqual(slippage_bp(priced), expected,
                                   delta=0.02)

    # -- routing, fee, conservation ---------------------------------

    def test_trade_larger_than_cl_range_routes_remainder(self):
        # 500,000 EUR: CL fills to its edge (about 463,194 EUR,
        # section 4.5), the remainder fills on stableswap.
        state = pool()
        before = totals(state)
        priced = state.swap(amm.BASE_TO_QUOTE, 50_000_000)
        self.assertGreater(priced.cl_in_cents, 0)
        self.assertGreater(priced.ss_in_cents, 0)
        self.assertEqual(priced.cl_in_cents + priced.ss_in_cents,
                         50_000_000)
        self.assertAlmostEqual(priced.cl_in_cents / 100, 463_194,
                               delta=2)
        # Hard stop: the CL side is drained of USD to dust.
        self.assertLessEqual(state.cl_reserves["USD"], 5)
        # Fee is floor(5 bps of gross), net is gross minus fee.
        self.assertEqual(priced.fee_cents,
                         priced.gross_out_cents * 5 // 10_000)
        self.assertEqual(priced.net_out_cents,
                         priced.gross_out_cents - priced.fee_cents)
        self.assertEqual(state.fee_balances["USD"], priced.fee_cents)
        # Exact conservation per currency: reserves + fees +
        # net out = before + in.
        after = totals(state)
        self.assertEqual(after["EUR"], before["EUR"] + 50_000_000)
        self.assertEqual(after["USD"] + priced.net_out_cents,
                         before["USD"])

    def test_both_directions_price_near_oracle(self):
        sell_eur = pool().quote(amm.BASE_TO_QUOTE, 1_000_000)
        self.assertEqual(sell_eur.input_currency, "EUR")
        self.assertEqual(sell_eur.output_currency, "USD")
        sell_usd = pool().quote(amm.QUOTE_TO_BASE, 1_080_000)
        self.assertEqual(sell_usd.input_currency, "USD")
        self.assertEqual(sell_usd.output_currency, "EUR")
        # 10,800 USD buys back about 10,000 EUR gross.
        self.assertAlmostEqual(sell_usd.gross_out_cents, 1_000_000,
                               delta=200)

    def test_quote_matches_swap_and_mutates_nothing(self):
        state = pool()
        snapshot = state.to_dict()
        quoted = state.quote(amm.BASE_TO_QUOTE, 50_000_000)
        self.assertEqual(state.to_dict(), snapshot)
        applied = state.swap(amm.BASE_TO_QUOTE, 50_000_000)
        for field in ("direction", "amount_in_cents", "cl_in_cents",
                      "cl_out_cents", "ss_in_cents", "ss_out_cents",
                      "gross_out_cents", "fee_cents", "net_out_cents"):
            self.assertEqual(getattr(quoted, field),
                             getattr(applied, field), field)
        self.assertIsNone(quoted.journal_seq)
        self.assertEqual(applied.journal_seq, 1)

    # -- atomic refusal ----------------------------------------------

    def test_min_out_refusal_is_atomic(self):
        state = pool()
        snapshot = state.to_dict()
        with self.assertRaises(amm.AmmError):
            state.swap(amm.BASE_TO_QUOTE, 1_000_000,
                       min_amount_out_cents=2_000_000)
        self.assertEqual(state.to_dict(), snapshot)

    def test_swap_exceeding_both_pools_refuses_atomically(self):
        # 10^10 EUR against a $1M-per-sub-pool AMM: CL hard-stops
        # at its edge and the stableswap leg would drain its USD
        # reserve below one cent, so the whole swap refuses --
        # the mint/redeem backstop handoff, no partial fill.
        state = pool()
        snapshot = state.to_dict()
        with self.assertRaises(amm.AmmError):
            state.swap(amm.BASE_TO_QUOTE, 10 ** 12)
        self.assertEqual(state.to_dict(), snapshot)

    # -- recentre ------------------------------------------------------

    def test_recentre_preserves_value_and_moves_centre(self):
        state = pool()
        state.swap(amm.BASE_TO_QUOTE, 1_000_000)
        old_base = state.cl_reserves["EUR"]
        old_quote = state.cl_reserves["USD"]
        old_fees = state.fee_balances["USD"]
        entry = state.recentre(110, 100)
        self.assertEqual(state.oracle_rate, (110, 100))
        self.assertEqual(entry["old_cl_base_cents"], old_base)
        self.assertEqual(entry["old_cl_quote_cents"], old_quote)
        # Value at the new rate: pool + dust fee never exceeds
        # the old value and falls short by under one quote cent
        # of fractional rounding.
        old_value = old_quote + old_base * 1.10
        new_value = (state.cl_reserves["USD"]
                     + state.cl_reserves["EUR"] * 1.10
                     + state.fee_balances["USD"] - old_fees)
        self.assertLessEqual(new_value, old_value + 1e-9)
        self.assertGreater(new_value, old_value - 1)
        # New reserves sit at the new centre (quote = 1.10 * base
        # within rounding), and a swap now prices near 1.10.
        self.assertAlmostEqual(state.cl_reserves["USD"],
                               state.cl_reserves["EUR"] * 1.10,
                               delta=2)
        priced = state.quote(amm.BASE_TO_QUOTE, 1_000_000)
        self.assertAlmostEqual(
            priced.gross_out_cents / priced.amount_in_cents, 1.10,
            delta=0.001)

    def test_recentre_refuses_nonsensical_rates(self):
        state = pool()
        snapshot = state.to_dict()
        for num, den in ((0, 100), (-110, 100), (110, 0),
                         (True, 100), (110, 100.0)):
            with self.assertRaises(amm.AmmError):
                state.recentre(num, den)
        self.assertEqual(state.to_dict(), snapshot)

    # -- journal replay ------------------------------------------------

    def exercised(self):
        state = pool()
        state.swap(amm.BASE_TO_QUOTE, 50_000_000)   # routes to SS
        state.recentre(110, 100)
        state.swap(amm.QUOTE_TO_BASE, 1_100_000)
        return state

    def test_journal_round_trip(self):
        state = self.exercised()
        loaded = amm.HybridAmm.from_dict(state.to_dict())
        self.assertEqual(loaded.to_dict(), state.to_dict())
        self.assertEqual(loaded.cl_reserves, state.cl_reserves)
        self.assertEqual(loaded.ss_reserves, state.ss_reserves)
        self.assertEqual(loaded.fee_balances, state.fee_balances)
        self.assertEqual(loaded.oracle_rate, (110, 100))

    def rechain(self, data):
        # Recompute prev_hash/entry_hash over a tampered journal,
        # as a forger with the writer's algorithm would.
        prev = amm.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = amm._entry_hash(entry)
            prev = entry["entry_hash"]
        return data

    def test_tampered_amount_fails_load_even_rechained(self):
        data = self.exercised().to_dict()
        data["journal"][1]["gross_out_cents"] += 1
        data["journal"][1]["net_out_cents"] += 1
        with self.assertRaises(amm.AmmError):
            amm.HybridAmm.from_dict(self.rechain(data))

    def test_tampered_fee_fails_load_even_rechained(self):
        data = self.exercised().to_dict()
        data["journal"][1]["fee_cents"] = 0
        data["journal"][1]["fee_quote_cents"] = 0
        with self.assertRaises(amm.AmmError):
            amm.HybridAmm.from_dict(self.rechain(data))

    def test_tampered_genesis_terms_fail_load_even_rechained(self):
        # Rewriting A in genesis changes the stableswap leg of
        # the recorded routing swap, so replay disagrees.
        data = self.exercised().to_dict()
        data["journal"][0]["ss_amplification"] = 1000
        with self.assertRaises(amm.AmmError):
            amm.HybridAmm.from_dict(self.rechain(data))

    # -- edges ---------------------------------------------------------

    def test_bad_amounts_and_direction_refused(self):
        state = pool()
        snapshot = state.to_dict()
        for amount in (0, -1, True, 1.5, "100"):
            with self.assertRaises(amm.AmmError):
                state.swap(amm.BASE_TO_QUOTE, amount)
        with self.assertRaises(amm.AmmError):
            state.swap("eur_to_usd", 100)
        with self.assertRaises(amm.AmmError):
            state.swap(amm.BASE_TO_QUOTE, 100,
                       min_amount_out_cents=-1)
        self.assertEqual(state.to_dict(), snapshot)

    def test_dust_fee_floors_to_zero_explicitly(self):
        # 1,000 EUR cents gross about 1,079 USD cents; 5 bps of
        # that floors to a zero fee, recorded as zero, net=gross.
        priced = pool().swap(amm.BASE_TO_QUOTE, 1_000)
        self.assertEqual(priced.fee_cents, 0)
        self.assertEqual(priced.net_out_cents, priced.gross_out_cents)

    def test_dust_swap_paying_zero_refuses_whole(self):
        # 1 USD cent would buy a floored zero EUR cents; the
        # pool refuses rather than eating the dust.
        state = pool()
        snapshot = state.to_dict()
        with self.assertRaises(amm.AmmError):
            state.swap(amm.QUOTE_TO_BASE, 1)
        self.assertEqual(state.to_dict(), snapshot)

    def test_decided_parameters_default_to_council_values(self):
        # A = 25 and the 50 bp range were decided by the
        # council on 2026-12-16, revised the same day
        # (DECISIONS.md section 8):
        # omitting either takes the decided genesis default,
        # pinned here so a silent change fails; reserves
        # still have no default.
        kwargs = dict(oracle_rate_num=108, oracle_rate_den=100,
                      cl_base_cents=EUR_CENTS, cl_quote_cents=USD_CENTS,
                      ss_base_cents=EUR_CENTS, ss_quote_cents=USD_CENTS)
        state = amm.HybridAmm("EUR", "USD", **kwargs)
        self.assertEqual(state.ss_amplification, 25)
        self.assertEqual(state.cl_range_bps, 50)
        with self.assertRaises(TypeError):
            amm.HybridAmm("EUR", "USD", oracle_rate_num=108,
                          oracle_rate_den=100)

    def test_constructor_refuses_bad_terms(self):
        with self.assertRaises(amm.AmmError):
            pool(amplification=0)
        with self.assertRaises(amm.AmmError):
            pool(range_bps=0)
        with self.assertRaises(amm.AmmError):
            pool(ss=(EUR_CENTS, 0))
        with self.assertRaises(amm.AmmError):
            pool(cl=(True, USD_CENTS))
        # An empty CL pool holds no position at all.
        with self.assertRaises(amm.AmmError):
            pool(cl=(0, 0))


if __name__ == "__main__":
    unittest.main()
