# Exact-rational property tests for the SOL-01/02/05/06/13 candidate
# economics (sol_economics.py, forwards_satx.py). Each audit proof is
# either reproduced over an exhaustive rational grid or refuted by a
# pinned exact counterexample; see
# docs/council-2026-12-17-sol-economics.md for the verdicts.

import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import forwards_satx as fs  # noqa: E402
import sol_economics as se  # noqa: E402

F = Fraction
KS = [F(1), F(3, 2), F(2), F(3), F(5)]
RATIOS = [F(n, 100) for n in range(0, 301, 3)] + [F(1, 3), F(1, 2), F(2, 3)]


class Sol01Algebra(unittest.TestCase):
    def test_return_identity_and_floor_above_floor_only(self):
        for k in KS:
            for ratio in RATIOS:
                p = se.hp_position(k, 90_000, 90_000 * ratio, 100)
                self.assertEqual(p["leverage"], 1 + 1 / k)
                self.assertEqual(p["floor_ratio"], 1 / (1 + k))
                # Conservation always: user + HP == collateral.
                self.assertEqual(p["user_value"] + p["hp_value"],
                                 p["collateral_value"])
                if ratio >= 1 / (1 + k):
                    self.assertEqual(p["hp_return"], (1 + 1 / k) * (ratio - 1))
                    self.assertEqual(p["holder_shortfall"], 0)
                else:
                    # The audit identity leaves its domain: it promises
                    # a return below -100% where liability truncates.
                    self.assertLess(p["hp_return_untruncated"], -1)
                    self.assertEqual(p["hp_value"], 0)
                    self.assertEqual(p["hp_return"], -1)
                    self.assertGreater(p["holder_shortfall"], 0)

    def test_audit_headline_classes(self):
        self.assertEqual(se.hp_position(2, 100, 100)["leverage"], F(3, 2))
        self.assertEqual(se.hp_position(2, 100, 100)["floor_ratio"], F(1, 3))
        self.assertEqual(se.hp_position(3, 100, 100)["leverage"], F(4, 3))
        self.assertEqual(se.hp_position(3, 100, 100)["floor_ratio"], F(1, 4))

    def test_kappa1_audit_undercompensates_by_factor_k_on_notional(self):
        for k in KS:
            self.assertEqual(se.kappa1_on_notional(k), k * se.kappa1_audit(k))
            for sigma in (F(30, 100), F(60, 100), F(80, 100)):
                drag = se.volatility_drag(k, sigma)
                # HP keeps 80% of a notional-charged term, on capital kM.
                got_audit = F(80, 100) * se.kappa1_audit(k) * sigma ** 2 / k
                got_fixed = F(80, 100) * se.kappa1_on_notional(k) * sigma ** 2 / k
                self.assertEqual(got_fixed, drag)
                self.assertEqual(got_audit * k, drag)

    def test_full_drag_compensation_does_not_fit_the_12pct_cap(self):
        # sigma=60%: vol term alone is 45% (k=1) / 33.75% (k=2).
        self.assertEqual(se.funding_rate(0, F(60, 100), k=1)["vol_term"],
                         F(45, 100))
        self.assertEqual(se.funding_rate(0, F(60, 100), k=2)["vol_term"],
                         F(135, 400))
        for k in (1, 2, 3):
            for sigma in (F(40, 100), F(60, 100), F(80, 100)):
                r = se.funding_rate(F(1, 2), sigma, k=k)
                self.assertEqual(r["rate"], se.FUNDING_CAP)
                self.assertGreater(r["cap_shortfall"], 0)
        # Even the audit's own (too small) kappa1 at k=2, sigma=60%
        # is 16.875% before r_base -- hence its rmax >= 35%.
        self.assertEqual(se.kappa1_audit(2) * F(60, 100) ** 2, F(27, 160))

    def test_curve_cap_pause_and_divergence_of_utilisation_term(self):
        r = se.funding_rate(F(99, 100), 0, k=1)
        self.assertEqual(r["utilisation_term"], F(2, 100) * 19)
        self.assertEqual(r["rate"], se.FUNDING_CAP)
        paused = se.funding_rate(1, F(60, 100))
        self.assertTrue(paused["mint_paused"])
        self.assertIsNone(paused["uncapped_rate"])
        self.assertEqual(paused["rate"], se.FUNDING_CAP)
        calm = se.funding_rate(F(1, 2), F(20, 100), k=2,
                               kappa1=F(1, 4))
        self.assertLess(calm["rate"], se.FUNDING_CAP)
        self.assertEqual(calm["hp_share"] + calm["fund_share"], calm["rate"])

    def test_issuance_discount_conserves_and_prices_the_subsidy(self):
        for k in KS:
            for delta in (F(0), F(1, 20), F(1, 10), k - F(1, 100)):
                d = se.issuance_discount(k, delta, 100)
                self.assertEqual(d["issuer_lock"] + d["hp_lock"],
                                 d["total_lock"])
                self.assertEqual(d["hp_instant_profit_at_p0"], delta * 100)
                self.assertEqual(d["floor_ratio"], 1 / (1 + k))
        with self.assertRaises(ValueError):
            se.issuance_discount(2, 2)


class Sol02WorstOf(unittest.TestCase):
    def test_arbitrage_profit_never_above_minus_fee(self):
        fee = F(10, 10_000)
        prices = [F(n) for n in range(40, 161, 4)]
        for spot in prices:
            for twap in prices:
                self.assertLessEqual(se.mint_profit(spot, twap, fee), -100 * fee)
                self.assertLessEqual(se.redeem_profit(spot, twap, fee), -100 * fee)
                # The same construction taxes the honest user by the
                # full divergence on one side whenever prices differ.
                cost = se.honest_worst_of_cost(spot, twap)
                if spot != twap:
                    self.assertGreater(max(cost.values()), 0)
                else:
                    self.assertEqual(max(cost.values()), 0)

    def test_twap_only_pricing_is_the_hole_being_closed(self):
        # Crash: spot 70, TWAP 85. Minting at TWAP profits; worst-of
        # and the decided threshold fee are two ways to close it.
        self.assertGreater(se.mint_profit(70, 85, price=F(85)), 0)
        self.assertLess(se.mint_profit(70, 85), 0)

    def test_commit_and_settle_ev_is_not_zero_under_a_martingale(self):
        # P0=100; P_end 50 or 150 with equal probability (martingale);
        # future TWAP (P0+P_end)/2 = 75 or 125. Audit claims EV = face.
        ev = se.commit_and_settle_expected_value(
            [(F(1, 2), 75, 50), (F(1, 2), 125, 150)], 100)
        self.assertEqual(ev, F(1400, 15))  # 14/15 of face, not face
        self.assertNotEqual(ev, 100)

    def test_real_band_is_an_identity(self):
        b = se.real_peg_band(100, 102, l1_cost=F(1, 2), notional=100,
                             capital_rate=F(12, 100),
                             settlement_years=F(1, 52))
        self.assertEqual(b["divergence"], F(2, 100))
        self.assertEqual(b["band"], b["fees"] + b["divergence"]
                         + b["fixed_costs"] + b["capital"])
        self.assertGreater(b["band"], F(20, 10_000))  # not the 0.20% claim


class Sol05Collar(unittest.TestCase):
    def test_solvency_and_conservation_exhaustive(self):
        for delta in (F(1, 10), F(30, 100), F(1, 2), F(1)):
            t = fs.collar_terms(10_000, F(11, 10), delta)
            for n in range(1, 400):
                s = fs.collar_settlement(t, F(n, 100))
                self.assertLessEqual(abs(s["payoff_hedger"]),
                                     t["collateral_per_party"])
                self.assertGreaterEqual(s["hedger_payout"], 0)
                self.assertGreaterEqual(s["writer_payout"], 0)
                self.assertEqual(s["hedger_payout"] + s["writer_payout"],
                                 t["total_locked"])
                self.assertEqual(s["capped"] is None,
                                 s["unhedged_beyond_band"] == 0)

    def test_thirty_percent_per_party_is_sixty_locked(self):
        t = fs.collar_terms(100, 1, F(30, 100))
        self.assertEqual(t["collateral_per_party"], 30)
        self.assertEqual(t["total_locked"], 60)

    def test_cents_round_half_even_and_conserve(self):
        self.assertEqual([fs.round_half_even(F(n, 2)) for n in range(6)],
                         [0, 0, 1, 2, 2, 2])
        t = fs.collar_terms(10_000, F(11, 10), F(30, 100))
        for n in range(1, 300):
            s = fs.collar_settlement_cents(t, F(n, 97))
            self.assertEqual(s["hedger_payout_cents"] + s["writer_payout_cents"],
                             2 * int(t["collateral_per_party"]))
            self.assertGreaterEqual(min(s["hedger_payout_cents"],
                                        s["writer_payout_cents"]), 0)

    def test_cip_and_satx_carry_dominates_fiat_differential(self):
        fiat = fs.cip_forward(F(11, 10), F(4, 100), F(2, 100), 365)
        # Effective rates net of a 3% stability carry on the quote leg
        # only: the forward moves more than the fiat differential did.
        satx = fs.cip_forward(F(11, 10), F(1, 100), F(2, 100), 365)
        self.assertGreater(fiat, F(11, 10))
        self.assertLess(satx, F(11, 10))
        with self.assertRaises(ValueError):
            fs.collar_terms(0, 1)
        with self.assertRaises(ValueError):
            fs.collar_terms(100, 1, F(0))


class Sol06L1(unittest.TestCase):
    def test_mmin_reproduces_audit_only_at_its_stale_price(self):
        stale = se.minimum_l1_vault(20, 47_500)
        self.assertTrue(103_000 < stale["m_min"] < 105_000)
        current = se.minimum_l1_vault(20, 90_000)
        self.assertTrue(196_000 < current["m_min"] < 197_500)
        self.assertEqual(current["m_min"] / stale["m_min"], F(90_000, 47_500))
        # A US$ 1,000 vault at the stale price: the audit's 25.96%/yr.
        self.assertTrue(F(259, 1000) < stale["annual_l1_cost"] / 1000
                        < F(261, 1000))

    def test_52_window_semi_open_exact_closed_admits_53(self):
        day = se.SECONDS_PER_DAY
        history, t = [], 0
        while t <= 365 * day:
            if se.roll_fee_allowed(history, t):
                history.append(t)
            t += day
        # Greedy daily attempts: days 0,7,...,357 then 365 = 53 charges
        # in the CLOSED interval [0, 365d]; every semi-open window <= 52.
        self.assertEqual(len(history), 53)
        self.assertEqual(history[-1], 365 * day)
        for end in history:
            n = sum(1 for x in history if end - 365 * day < x <= end)
            self.assertLessEqual(n, 52)
        # The live 7-day rule alone allows 53 inside 364 days.
        self.assertEqual(len(range(0, 365, 7)), 53)

    def test_fee_block_is_not_a_roll_block_and_validation(self):
        self.assertFalse(se.roll_fee_allowed([0], 6 * se.SECONDS_PER_DAY))
        self.assertTrue(se.roll_fee_allowed([0], 7 * se.SECONDS_PER_DAY))
        with self.assertRaises(ValueError):
            se.roll_fee_allowed([10], 5)


class Sol13Routing(unittest.TestCase):
    def test_splits_conserve_in_integer_sats(self):
        for amount in list(range(0, 500)) + [10_001, 999_999]:
            for scheme in se.MINT_REDEEM_SCHEMES:
                self.assertEqual(
                    sum(se.split_mint_redeem_fee(amount, scheme).values()), amount)
            for scheme in se.SWAP_SCHEMES:
                for regime in ("low", "high"):
                    self.assertEqual(
                        sum(se.split_swap_fee(amount, regime, scheme).values()),
                        amount)

    def test_who_pays_per_100_supply_at_abm_volumes(self):
        # 10x churn: mint/redeem fees = 1.00/yr per 100 supply.
        decided = se.MINT_REDEEM_SCHEMES["decided"]
        sol13, council = se.MINT_REDEEM_SCHEMES["sol13"], se.MINT_REDEEM_SCHEMES["council"]
        self.assertEqual(decided["fund"] - sol13["fund"], F(10, 100))
        self.assertEqual(decided["lp"], F(40, 100))  # SOL-13 zeroes the LP
        self.assertNotIn("lp", sol13)
        self.assertEqual(council["oracles"], F(25, 100))
        self.assertEqual(decided["lp"] - council["lp"], F(15, 100))

    def test_hysteresis_reduces_chatter_but_gaps_still_oscillate(self):
        regime, seen = "low", []
        for coverage in (500, 450, 499, 401, 399, 450, 499, 500, 380, 520):
            regime = se.next_swap_regime(regime, coverage)
            seen.append(regime)
        self.assertEqual(seen, ["high", "high", "high", "high", "low",
                                "low", "low", "high", "low", "high"])

    def test_strict_inputs(self):
        for bad in (lambda: se.hp_position(0, 100, 100),
                    lambda: se.hp_position(1.5, 100, 100),
                    lambda: se.split_mint_redeem_fee(True),
                    lambda: se.next_swap_regime("low", -1),
                    lambda: fs.collar_terms(100, 1.1)):
            with self.assertRaises(ValueError):
                bad()
        self.assertFalse(se.ENABLED_BY_DEFAULT)
        self.assertFalse(fs.ENABLED_BY_DEFAULT)


if __name__ == "__main__":
    unittest.main()
