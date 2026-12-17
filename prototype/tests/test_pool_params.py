# Offline tests for the council-decided pool parameters
# (DECISIONS.md section 8, 2026-12-16, superseding
# section 7; reserve split section 9, same day):
# major-pair genesis defaults A = 25 and CL
# range 50 bps in amm.py / bound_amm.py / composed.py, the
# volatility-scaled genesis rule, the 50% CL genesis
# reserve share (amm.genesis_reserves), and the 80/20/0
# LP/insurance/protocol fee
# split allocating cumulative swap fees (amm.py) and the
# unallocated half of mint/redeem fees (insurance.py).
#
# Rounds are built and signed exactly as in
# test_bound_amm.py / test_insurance.py; no signing
# shortcut bypasses attestation_v2 validation.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import amm  # noqa: E402
import attestation_v2  # noqa: E402
import bound_amm  # noqa: E402
import engine  # noqa: E402
import insurance  # noqa: E402
import lifecycle  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

NOW = 1_796_990_000
ORACLE_SET_ID = "ab" * 32
TIER_SECRETS = {"normal": (11).to_bytes(32, "big"),
                "stress": (13).to_bytes(32, "big")}
TIER_PUBKEYS = {t: pubkey_from_secret(s)
                for t, s in TIER_SECRETS.items()}
USER_KEY = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5")
HP_KEY = bytes.fromhex(
    "02f9308a019258c31049344f85a89d5229b531c845836f99b08601f113bce036f9")

USD = 100
BASE = 90_000 * USD
EUR_CENTS = 46_296_296   # 500,000 / 1.08 EUR, floored
USD_CENTS = 50_000_000   # 500,000 USD
RESERVES = dict(cl_base_cents=EUR_CENTS, cl_quote_cents=USD_CENTS,
                ss_base_cents=EUR_CENTS, ss_quote_cents=USD_CENTS)


def signed(twap_end=NOW, amm=False):
    selection = stress_twap.select_attested_price(
        BASE, BASE, BASE, None, BASE)
    if amm:  # amm_rate attests the 5-minute TWAP (whitepaper s.5)
        # Real 300s selector over a flat per-minute grid window
        # at the hourly attested price; selections are
        # spec-shaped and refuse a forged window (see
        # oracle/tests/test_attestation_v2.py amm_selection).
        price = selection.attested_price_cents
        end = twap_end - (twap_end % 60)
        selection = stress_twap.select_amm_rate(
            [(end - 300 + 60 * i, price) for i in range(6)])
        # Sign the selection's own window: the builder refuses
        # an amm_rate price under any other twap_end.
        twap_end = selection.twap_end
    rnd, halts = attestation_v2.build_round_v2(
        selection=selection, twap_end=twap_end,
        btc_usd_spot_prices={"coinbase": 90_010.0,
                             "kraken": 89_990.0,
                             "bitstamp": 90_000.0},
        btc_eur_spot_prices={"coinbase": 83_340.0,
                             "kraken": 83_330.0,
                             "bitstamp": 83_333.33},
        eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                        "bitstamp": 1.0801},
        ecb_date="2026-12-10", threshold_tier="normal",
        oracle_set_id=ORACLE_SET_ID, now=NOW)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS["normal"])


def default_pool(**overrides):
    terms = dict(oracle_rate_num=108, oracle_rate_den=100,
                 **RESERVES)
    terms.update(overrides)
    return amm.HybridAmm("EUR", "USD", **terms)


class DecidedConstantsTest(unittest.TestCase):
    def test_constants_are_the_council_values(self):
        self.assertEqual(amm.GENESIS_SS_AMPLIFICATION, 25)
        self.assertEqual(amm.GENESIS_CL_RANGE_BPS, 50)
        self.assertEqual(amm.FEE_SPLIT_LP_PERCENT, 80)
        self.assertEqual(amm.FEE_SPLIT_INSURANCE_PERCENT, 20)
        self.assertEqual(amm.FEE_SPLIT_PROTOCOL_PERCENT, 0)

    def test_split_fee_amount_exact_sum(self):
        for total in (0, 1, 2, 3, 7, 100, 101, 999,
                      1_000_003):
            parts = amm.split_fee_amount(total)
            self.assertEqual(
                parts["lp"] + parts["insurance"]
                + parts["protocol"], total)
            self.assertEqual(parts["lp"], total * 80 // 100)
            self.assertEqual(parts["protocol"], 0)
            # Rounding remainder accrues to the fund.
            self.assertEqual(parts["insurance"],
                             total - total * 80 // 100)

    def test_genesis_params_scale_with_volatility(self):
        # DECISIONS.md section 8: range = 50 * (vol/8%)^2,
        # floored 25, capped 200; A = 25, or 10 above 11%.
        cases = {400: (25, 25),      # 4% vol -> floor
                 570: (25, 25),      # ~5.7% -> 25
                 800: (25, 50),      # EUR/USD reference
                 1131: (10, 100),    # ~11.3% -> 100, A drops
                 1600: (10, 200),    # 16% -> cap
                 2400: (10, 200)}    # above cap stays capped
        for vol, expected in cases.items():
            self.assertEqual(
                amm.genesis_params_for_volatility(vol),
                expected, vol)
        for bad in (0, -800, 8.0, True, "800"):
            with self.assertRaises(amm.AmmError):
                amm.genesis_params_for_volatility(bad)


class GenesisDefaultsTest(unittest.TestCase):
    def test_amm_defaults_apply_and_journal_records_them(self):
        pool = default_pool()
        self.assertEqual(pool.ss_amplification, 25)
        self.assertEqual(pool.cl_range_bps, 50)
        genesis = pool.journal[0]
        self.assertEqual(genesis["ss_amplification"], 25)
        self.assertEqual(genesis["cl_range_bps"], 50)
        loaded = amm.HybridAmm.from_dict(pool.to_dict())
        self.assertEqual(loaded.ss_amplification, 25)
        self.assertEqual(loaded.cl_range_bps, 50)

    def test_explicit_terms_still_override(self):
        pool = default_pool(cl_range_bps=10, ss_amplification=100)
        self.assertEqual(pool.ss_amplification, 100)
        self.assertEqual(pool.cl_range_bps, 10)
        loaded = amm.HybridAmm.from_dict(pool.to_dict())
        self.assertEqual(loaded.ss_amplification, 100)
        self.assertEqual(loaded.cl_range_bps, 10)

    def test_bound_open_defaults_apply(self):
        pool = bound_amm.BoundAmm(
            "pool-eur-usd", "EUR", "USD",
            oracle_set_id=ORACLE_SET_ID,
            tier_pubkeys=TIER_PUBKEYS)
        result = pool.open(signed(amm=True), stress_fired=False,
                           breaker_active=False, now=NOW,
                           **RESERVES)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(pool.ss_amplification, 25)
        self.assertEqual(pool.cl_range_bps, 50)
        self.assertEqual(pool.fee_split_balances["USD"],
                         {"lp": 0, "insurance": 0,
                          "protocol": 0})


class SwapFeeSplitTest(unittest.TestCase):
    def test_swap_fee_allocated_on_decided_split(self):
        pool = default_pool()
        quote = pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        fee = quote.fee_cents
        self.assertGreater(fee, 0)
        self.assertEqual(pool.swap_fee_balances,
                         {"EUR": 0, "USD": fee})
        self.assertEqual(pool.fee_balances["USD"], fee)
        split = pool.fee_split_balances["USD"]
        self.assertEqual(split["lp"], fee * 80 // 100)
        self.assertEqual(split["protocol"], 0)
        self.assertEqual(split["lp"] + split["insurance"], fee)
        # Replay recomputes the same allocation.
        loaded = amm.HybridAmm.from_dict(pool.to_dict())
        self.assertEqual(loaded.fee_split_balances,
                         pool.fee_split_balances)

    def test_recentre_dust_is_not_a_swap_fee(self):
        pool = default_pool()
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        before = pool.fee_split_balances
        pool.recentre(109, 100)
        # Dust may land in the fee balance; the split
        # allocation tracks swap fees only.
        self.assertEqual(pool.fee_split_balances, before)
        self.assertGreaterEqual(pool.fee_balances["USD"],
                                pool.swap_fee_balances["USD"])


class MintRedeemFeeSplitTest(unittest.TestCase):
    def test_unallocated_half_allocated_on_decided_split(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        keeper.engine.open_vault(
            "vault-1", currency="USD", mint_cents=10_000,
            user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
            oracle_set_id=ORACLE_SET_ID,
            tier_pubkeys=TIER_PUBKEYS)
        result = keeper.mint(
            "vault-1", signed(twap_end=NOW - 300),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        unallocated = keeper.unallocated_sats("USD")
        self.assertGreater(unallocated, 0)
        split = keeper.unallocated_split_sats("USD")
        self.assertEqual(split["lp"],
                         unallocated * 80 // 100)
        self.assertEqual(split["protocol"], 0)
        self.assertEqual(split["lp"] + split["insurance"],
                         unallocated)
        # The fund's already-decided 50% is untouched.
        coll = lifecycle.collateral_sats(BASE, 10_000)
        fee = lifecycle.fee_sats(coll, lifecycle.MINT_FEE_BPS)
        self.assertEqual(keeper.fund_sats("USD"), fee // 2)



class GenesisReserveSplitTest(unittest.TestCase):
    # DECISIONS.md section 9: CL takes 50% of genesis
    # reserves per currency by default, CL leg floored,
    # exact remainder to stableswap.

    def test_constant_is_the_council_value(self):
        self.assertEqual(
            amm.GENESIS_CL_RESERVE_SHARE_PERCENT, 50)

    def test_default_share_used_when_omitted(self):
        self.assertEqual(
            amm.genesis_reserves(101, 1_000_001),
            (50, 500_000, 51, 500_001))
        self.assertEqual(
            amm.genesis_reserves(101, 1_000_001),
            amm.genesis_reserves(101, 1_000_001, 50))

    def test_exact_sums_and_floor_remainder(self):
        for total_base, total_quote in (
                (200, 200), (301, 701), (101, 1_000_001),
                (92_592_592, 100_000_000),
                (999_999_937, 123_456_789)):
            for share in (1, 10, 40, 50, 60, 99):
                cl_base, cl_quote, ss_base, ss_quote = \
                    amm.genesis_reserves(
                        total_base, total_quote, share)
                self.assertEqual(cl_base + ss_base, total_base)
                self.assertEqual(
                    cl_quote + ss_quote, total_quote)
                # CL leg floored, remainder to stableswap.
                self.assertEqual(
                    cl_base, total_base * share // 100)
                self.assertEqual(
                    cl_quote, total_quote * share // 100)
                self.assertGreater(min(cl_base, cl_quote,
                                       ss_base, ss_quote), 0)

    def test_explicit_share_overrides_default(self):
        self.assertEqual(
            amm.genesis_reserves(101, 1_000_001, 40),
            (40, 400_000, 61, 600_001))
        self.assertEqual(
            amm.genesis_reserves(101, 1_000_001,
                                 cl_share_percent=80),
            (80, 800_000, 21, 200_001))

    def test_invalid_totals_refused(self):
        for bad in (0, -100, 1.5, True, "100", None):
            with self.assertRaises(amm.AmmError):
                amm.genesis_reserves(bad, 1_000_000)
            with self.assertRaises(amm.AmmError):
                amm.genesis_reserves(1_000_000, bad)

    def test_invalid_share_refused(self):
        # 0 and 100 would zero a sub-pool; outside [1, 99]
        # and non-integers refuse the same way.
        for bad in (0, 100, -10, 101, 50.0, True, "50", None):
            with self.assertRaises(amm.AmmError):
                amm.genesis_reserves(1_000_000, 1_000_000, bad)

    def test_dust_totals_that_zero_a_leg_refused(self):
        # Flooring 50% of 1 cent zeroes the CL leg, and a
        # 1% share of 50 cents floors the CL leg to zero.
        with self.assertRaises(amm.AmmError):
            amm.genesis_reserves(1, 1_000_000)
        with self.assertRaises(amm.AmmError):
            amm.genesis_reserves(1_000_000, 1)
        with self.assertRaises(amm.AmmError):
            amm.genesis_reserves(50, 1_000_000, 1)

    def test_pool_from_helper_swaps_and_replays(self):
        # $1M TVL at oracle 1.08, balanced totals, default
        # split: each sub-pool holds half of each currency.
        cl_base, cl_quote, ss_base, ss_quote = \
            amm.genesis_reserves(92_592_592, 100_000_000)
        pool = amm.HybridAmm(
            "EUR", "USD", oracle_rate_num=108,
            oracle_rate_den=100, cl_base_cents=cl_base,
            cl_quote_cents=cl_quote, ss_base_cents=ss_base,
            ss_quote_cents=ss_quote)
        self.assertEqual(pool.cl_reserves,
                         {"EUR": 46_296_296, "USD": 50_000_000})
        self.assertEqual(pool.ss_reserves,
                         {"EUR": 46_296_296, "USD": 50_000_000})
        quote = pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        self.assertGreater(quote.net_out_cents, 0)
        loaded = amm.HybridAmm.from_dict(pool.to_dict())
        self.assertEqual(loaded.journal, pool.journal)
        self.assertEqual(loaded.cl_reserves, pool.cl_reserves)
        self.assertEqual(loaded.ss_reserves, pool.ss_reserves)

    def test_pool_from_explicit_share_replays_as_itself(self):
        cl_base, cl_quote, ss_base, ss_quote = \
            amm.genesis_reserves(92_592_592, 100_000_000, 40)
        pool = amm.HybridAmm(
            "EUR", "USD", oracle_rate_num=108,
            oracle_rate_den=100, cl_base_cents=cl_base,
            cl_quote_cents=cl_quote, ss_base_cents=ss_base,
            ss_quote_cents=ss_quote)
        pool.swap(amm.QUOTE_TO_BASE, 1_000_000)
        loaded = amm.HybridAmm.from_dict(pool.to_dict())
        self.assertEqual(loaded.journal, pool.journal)
        genesis = loaded.journal[0]
        self.assertEqual(genesis["cl_base_cents"], cl_base)
        self.assertEqual(genesis["ss_base_cents"], ss_base)


if __name__ == "__main__":
    unittest.main()
