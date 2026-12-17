# Offline tests for scripts/who_pays_abm.py (V1_RULER slice B8):
# L1 mining fees from the real tx.rs shapes, whole-journey ledger,
# fixed churn definition, time-to-target, haircut beyond the fund,
# and integer-satoshi conservation on every simulated path.

import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts"))

import abm_stress_sim as abm  # noqa: E402
import who_pays_abm as w  # noqa: E402


class TestTxShapes(unittest.TestCase):
    def test_cet_matches_rust_measurement(self):
        # tx.rs cet_size_is_measured...: signed CET 154 vB.
        self.assertEqual(w.TX_SHAPES["cet_1in_2out"], 154)
        self.assertEqual(w.p2tr_vsize(1, 2), 154)

    def test_roll_shapes_and_whitepaper_budget(self):
        self.assertEqual(w.TX_SHAPES["roll_topup_3in_1out"], 226)
        self.assertEqual(w.TX_SHAPES["roll_withdraw_2in_2out"], 212)
        self.assertEqual(w.TX_SHAPES["funding_2in_3out"], 255)
        self.assertEqual(w.TX_SHAPES["cet_floor_1in_1out"], 111)
        # CET + roll brackets the whitepaper's ~370 vB/roll budget.
        self.assertEqual(154 + 226, 380)
        self.assertEqual(154 + 212, 366)


class TestLedgerConservation(unittest.TestCase):
    def test_flat_year_conserves_and_hp_pays_roll_miners(self):
        events = [(7, 1.0, 1.0, False)] * 52 + [(1, 1.0, 1.0, True)]
        led, s = w.simulate_vault(events, 10_000, fee_rate=20)
        self.assertEqual(sum(led.balances.values()), 0)
        self.assertEqual(led.balance("vault"), 0)
        for label, payer, payee, sats, _ in led.lines:
            self.assertTrue(label and payer and payee and sats > 0)
            if label in ("miner_cet", "miner_roll"):
                self.assertEqual(payer, "hp")   # as tx.rs charges
        # Flat price: holder pays funding 3% + 52 bp roll protocol
        # (capped weekly) + 20 bp mint/redeem + own miner share.
        self.assertAlmostEqual(-s["user_pnl_ccy"] / 10_000 * 10_000,
                               374.5, delta=1.0)
        # HP: +240 bp funding share, mining fees exceed it at 10k/20.
        self.assertLess(s["hp_pnl_ccy"], 0)
        self.assertGreater(s["hp_miner_ccy"], 0.024 * 10_000)

    def test_stochastic_paths_conserve(self):
        rng = random.Random(7)
        for name in ("base", "bear", "bull"):
            for _ in range(8):
                events, _t, _m = abm.gen_events(rng, abm.SCENARIOS[name])
                led, s = w.simulate_vault(events, 10_000, fee_rate=100,
                                          funding_rate=0.08)
                led.assert_conserved()
                self.assertEqual(led.balance("vault"), 0)
                self.assertGreater(s["miners_ccy"], 0)

    def test_floor_gap_draw_and_haircut_in_ledger(self):
        # -60% in one cycle, then redeem: fund pays what it has,
        # user bears deductible + residual, sats still conserve.
        events = [(7, 0.40, 0.40, True)]
        led, s = w.simulate_vault(events, 100_000, fee_rate=20)
        self.assertEqual(s["out_of_range_settlements"], 1)
        self.assertEqual(s["fund_draws"], 1)
        self.assertGreater(s["haircut_ccy"], 0)
        # Table haircut 17.50 per 100, plus/minus mining-fee detail.
        self.assertAlmostEqual(s["haircut_ccy"] / 100_000, 0.175,
                               delta=0.002)
        labels = [x[0] for x in led.lines]
        self.assertIn("fund_gap_draw", labels)
        self.assertIn("miner_cet_floor_shortfall", labels)

    def test_grid(self):
        self.assertEqual(w.grid_ratio(1.0), (1.0, False))
        self.assertEqual(w.grid_ratio(0.40), (0.5, True))
        self.assertEqual(w.grid_ratio(2.5), (2.0, True))
        r, out = w.grid_ratio(1.0024)
        self.assertFalse(out)
        self.assertLessEqual(abs(r - 1.0024), 0.0025)


class TestChurnAndFund(unittest.TestCase):
    def test_churn_one_way_and_fund_60pct(self):
        # c=5 one-way = the base ABM's two-way "10x": volume 1000
        # per 100 supply, 10 bp fees = 1.00, fund 60% = 0.60 (the
        # base ABM credited only the direct 50% = 0.50).
        lines = w.fund_income_annual(5.0, swap_multiple=50)
        mr = [v for k, v in lines.items() if k.startswith("mint")][0]
        self.assertAlmostEqual(mr, 0.60)
        self.assertAlmostEqual(sum(lines.values()), 1.96, delta=1e-9)
        # Reading 10x as one-way would double that line: the bug the
        # definition fixes.
        lines10 = w.fund_income_annual(10.0, swap_multiple=50)
        self.assertAlmostEqual(
            [v for k, v in lines10.items() if k.startswith("mint")][0],
            1.20)

    def test_time_to_target_deterministic_and_ordered(self):
        a = w.time_to_target("base", 1, 10, paths=40, seed=3)
        b = w.time_to_target("base", 1, 10, paths=40, seed=3)
        self.assertEqual(a["frac_reached"], b["frac_reached"])
        self.assertAlmostEqual(a["no_draws_no_price_move_years"],
                               5.0 / 1.08, delta=0.01)
        rich = w.time_to_target("base", 10, 50, paths=40, seed=3)
        self.assertLess(rich["no_draws_no_price_move_years"],
                        a["no_draws_no_price_move_years"])
        self.assertGreaterEqual(rich["frac_reached"], a["frac_reached"])


class TestHaircut(unittest.TestCase):
    def test_exhaustion_gap_51_46(self):
        self.assertAlmostEqual(w.fund_exhaustion_gap(0.05, 1.0),
                               0.5146, delta=0.0005)
        self.assertAlmostEqual(w.fund_exhaustion_gap(0.05, 2.0),
                               0.6738, delta=0.0005)

    def test_table_values(self):
        r = w.haircut_row(0.60, 0.05, 1.0)
        self.assertAlmostEqual(r["shortfall"], 19.50)
        self.assertAlmostEqual(r["fund_post_gap"], 2.00)
        self.assertAlmostEqual(r["haircut"], 17.50)
        self.assertAlmostEqual(r["holder_recovery"], 0.82)
        # A 5% fund is not gap insurance at -60%: 48.8% would be.
        self.assertAlmostEqual(r["fund_frac_needed"], 0.4875, delta=1e-4)
        self.assertEqual(w.haircut_row(0.50)["haircut"], 0.0)
        # Doubling the fund to 10% buys only ~1.2 points of gap.
        self.assertLess(w.fund_exhaustion_gap(0.10) -
                        w.fund_exhaustion_gap(0.05), 0.015)


class TestJourneyAndAmm(unittest.TestCase):
    def test_amm_exit_real_pool(self):
        rows = w.amm_exit_table()
        self.assertAlmostEqual(rows[0]["total_cost_bps"], 5.0, delta=0.2)
        self.assertGreater(rows[-1]["total_cost_bps"], 50)
        costs = [r["total_cost_bps"] for r in rows]
        self.assertEqual(costs, sorted(costs))

    def test_breakeven_notional_scales_with_fee_rate(self):
        b20 = w.hp_miner_breakeven_notional(20, 0.03)
        b100 = w.hp_miner_breakeven_notional(100, 0.03)
        self.assertAlmostEqual(b100 / b20, 5.0, delta=0.05)
        # At 3% funding / 20 sat/vB / scenario price a 10k vault is
        # below breakeven, a 100k vault above it.
        self.assertGreater(b20, 10_000)
        self.assertLess(b20, 100_000)
        # Higher funding lowers it.
        self.assertLess(w.hp_miner_breakeven_notional(20, 0.12), b20)


if __name__ == "__main__":
    unittest.main()
