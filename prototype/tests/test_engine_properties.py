# Offline tests for the SFD engine properties (Phase 3
# preparation, ROADMAP.md): mint/redeem/gap_settle/roll_check/
# roll (whitepaper sections 3.2/4; DECISIONS.md sections 5,
# 10, 19) checked as spec-level relations -- accounting
# identities, exact rational floor bounds, CET grid
# relations, monotonicity, boundary flips, refusal atomicity,
# booking gates, journal replay -- never against a
# reimplementation of the engine. The full grid lives in
# scripts/verify_engine_properties.py; this wraps the same
# properties at a reduced grid plus hand-computed fixed
# vectors. Property verification over a grid is not a formal
# proof and not an independent audit; balances are ledger
# numbers in one process, with no rollup, token or real
# funds.

import copy
import importlib.util
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "oracle"))

import engine  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "verify_engine_properties",
    Path(__file__).resolve().parents[2]
    / "scripts" / "verify_engine_properties.py")
verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify)


class TestEnginePropertiesReducedGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = verify.run_all(reduced=True)

    def test_no_property_fails(self):
        self.assertEqual(self.results.failures, [])

    def test_every_property_actually_ran(self):
        # A property that silently ran zero checks proves nothing.
        expected = {
            "constants",
            "open_entry_shape",
            "open_idempotent_reopen",
            "mint_applies_and_prices_from_round",
            "mint_collateral_is_spec_floor",
            "mint_fee_is_spec_floor",
            "mint_accounting",
            "mint_collateral_antitone_in_price",
            "mint_collateral_monotone_in_mint_size",
            "mint_zero_collateral_boundary_applies",
            "redeem_applies_and_prices_from_round",
            "redeem_cet_step_in_range",
            "redeem_cet_price_on_grid",
            "redeem_cet_nearest",
            "redeem_cet_split_exhausts_total",
            "redeem_cet_peg_within_half_sat",
            "redeem_fee_is_spec_floor",
            "redeem_accounting",
            "redeem_sweep_step_monotone",
            "redeem_sweep_user_antitone",
            "redeem_sweep_hp_monotone",
            "redeem_at_floor_step_zero",
            "redeem_at_cap_last_step",
            "gap_applies_below_floor",
            "gap_whole_collateral_to_user",
            "gap_accounting",
            "gap_recovery_below_peg_face",
            "gap_recovery_monotone_in_price",
            "gap_one_cent_below_floor_applies",
            "roll_check_records_price_and_due",
            "roll_check_moves_nothing",
            "roll_check_trigger_flip",
            "roll_check_maturity_flip",
            "roll_applies_and_prices_from_round",
            "roll_conservation",
            "roll_side_top_up_excess_identity",
            "roll_fees_recorded_not_charged",
            "roll_successor_inherits_terms",
            "roll_accounting",
            "roll_chained_supply_constant",
            "roll_successor_double_mint_supply_intact",
            "status_matrix_applied_cell",
            "gate_mint_pause_burns_no_round",
            "gate_breaker_stress_redeem_applies",
            "gate_breaker_stress_gap_settle_applies",
            "gate_breaker_stress_roll_applies_despite_mint_pause",
            "gate_replay_single_use_intact",
            "brl_mint_prices_at_live",
            "brl_redeem_prices_at_live",
            "brl_roll_prices_at_settlement",
            "brl_gap_prices_at_settlement",
            "brl_roll_check_prices_at_settlement",
            "brl_refusals_burn_no_single_use",
            "journal_chain_linkage",
            "journal_round_trip",
            "journal_forgery_refused",
            "journal_forgery_alternative_history",
            "measured_journal_prefix_loads_as_earlier_state",
            "supply_is_open_vault_mint_sum",
            "fees_are_journal_mint_plus_redeem_fees",
            "redeem_above_cap_settles_tail_302",
            "redeem_tail_302_cap_split_exact",
            "redeem_tail_302_dense_one_split",
            "gap_split_is_tail_301",
        }
        for name in expected:
            self.assertGreater(self.results.counts.get(name, 0), 0,
                               f"property {name} ran no checks")

    def test_refusals_counted_separately(self):
        refusals = self.results.refusals
        for kind in ("open_malformed_terms",
                     "open_reopen_different_terms",
                     "open_reopen_different_oracle",
                     "mint_zero_collateral_refused",
                     "mint_zero_collateral_dense",
                     "redeem_below_floor_refused",
                     "redeem_after_tail_302_refused",
                     "redeem_below_floor_dense",
                     "gap_at_floor_refused",
                     "gap_at_or_above_floor_dense",
                     "roll_not_due_refused",
                     "roll_not_due_dense",
                     "roll_bad_successor_id",
                     "roll_successor_double_mint_refused",
                     "gate_mint_paused",
                     "gate_breaker_normal_redeem",
                     "gate_breaker_normal_roll",
                     "gate_replay_other_vault",
                     "gate_replay_other_purpose",
                     "gate_forged_signature",
                     "malformed_redeem_negative",
                     "malformed_mint_negative",
                     "brl_mint_without_leg_refused",
                     "brl_malformed_leg_refused",
                     "journal_single_field_forgery",
                     "journal_unconsumed_booking",
                     "journal_version_float"):
            self.assertGreater(refusals.get(kind, 0), 0, kind)

    def test_measured_values_within_spec_bounds(self):
        results = self.results
        # Every floor remainder is under 1 sat.
        for name, (value, _where) in results.worst.items():
            if name.endswith("_remainder"):
                self.assertLess(value, 1, name)
        # CET peg error within half a satoshi, nearest-CET
        # distance within half a grid step.
        self.assertLessEqual(
            results.worst["redeem_cet_peg_error_sats"][0],
            Fraction(1, 2))
        self.assertLessEqual(
            results.worst_max["redeem_cet_nearest_ratio"][0], 1)
        # Gap recovery: 2% of peg face at 1% of P0, just under
        # the whole peg one cent below the floor.
        self.assertEqual(
            results.worst_min["measured_gap_recovery_ratio"][0],
            Fraction(999_999, 50_000_000))
        self.assertEqual(
            results.worst_max[
                "measured_gap_recovery_just_below_floor"][0],
            Fraction(999_999, 1_000_000))
        # Roll would-be redeem+mint fees are about 10x the
        # 1 bp protocol roll fee (10 bp on each half), and
        # the largest top-up is half the new total (at the
        # CET floor, where the HP share is 0).
        self.assertGreater(
            results.worst_max[
                "measured_roll_would_be_fees_over_1bp"][0], 9)
        self.assertEqual(
            results.worst_max[
                "measured_roll_top_up_share_of_new_total"][0],
            Fraction(1, 2))
        # Zero collateral starts one cent above mint * 1e8.
        self.assertEqual(
            results.worst_max[
                "measured_zero_collateral_mint_price_cents"][0],
            10_000 * 100_000_000 + 1)


class TestHandComputedVectors(unittest.TestCase):
    """Fixed vectors computed by hand from the specification.

    Vault: 100.00 SATUSD (10,000 cents) minted at P0
    9,000,000 cents. Collateral per side floor(10,000 x 1e8 /
    9,000,000) = floor(111,111.11) = 111,111 sats; total
    222,222; mint fee 0.10% floor(111.111) = 111 sats."""

    def test_mint_literals(self):
        eng = verify.minted()
        entry = eng.journal[-1]
        self.assertEqual(entry["collateral_sats_per_side"], 111_111)
        self.assertEqual(entry["total_sats"], 222_222)
        self.assertEqual(entry["mint_fee_sats"], 111)
        self.assertEqual(entry["issued_cents"], 10_000)
        self.assertEqual(eng.supply_cents("USD"), 10_000)
        self.assertEqual(eng.fees_sats, 111)

    def test_redeem_literals(self):
        # At P0: CET step 100, user round-half-up(111,111.11)
        # = 111,111, HP 111,111, fee 111, net 111,000.
        # At the 0.5x floor: step 0, exact claim 222,222.22
        # clamped to the 222,222 total, HP 0, fee 222.
        # At the 2.0x cap: step 300, user round(55,555.55)
        # = 55,556, HP 166,666, fee floor(55.556) = 55.
        for p1, step, user, hp, fee, net in (
                (9_000_000, 100, 111_111, 111_111, 111, 111_000),
                (4_500_000, 0, 222_222, 0, 222, 222_000),
                (18_000_000, 300, 55_556, 166_666, 55, 55_501)):
            eng = verify.minted()
            result = eng.redeem(
                "vault-1", verify.calm(p1, offset=60),
                stress_fired=False, breaker_active=False,
                now=verify.NOW)
            entry = result.entry
            self.assertEqual(
                (entry["cet_step"], entry["user_sats"],
                 entry["hp_sats"], entry["redeem_fee_sats"],
                 entry["user_net_sats"]),
                (step, user, hp, fee, net), f"p1={p1}")
            self.assertEqual(eng.supply_cents("USD"), 0)

    def test_gap_and_roll_literals(self):
        # Gap at 0.25x P0: whole 222,222 to the user, HP 0,
        # no fee charged (fees stay at the 111 mint fee).
        eng = verify.minted()
        gap = eng.gap_settle(
            "vault-1", verify.calm(2_250_000, offset=60),
            stress_fired=False, breaker_active=False,
            now=verify.NOW)
        self.assertEqual(
            (gap.entry["user_sats"], gap.entry["hp_sats"]),
            (222_222, 0))
        self.assertEqual(eng.fees_sats, 111)
        # Roll at 2.0x P0: new collateral floor(55,555.55)
        # = 55,555/side; user excess 55,556 - 55,555 = 1, HP
        # excess 111,111; would-be fees 55 + 55, none charged.
        eng = verify.minted()
        roll = eng.roll(
            "vault-1", "vault-2", verify.calm(18_000_000,
                                              offset=60),
            stress_fired=False, breaker_active=False,
            now=verify.NOW)
        entry = roll.entry
        self.assertEqual(
            (entry["new_collateral_sats_per_side"],
             entry["user_top_up_sats"], entry["user_excess_sats"],
             entry["hp_top_up_sats"], entry["hp_excess_sats"],
             entry["would_be_redeem_fee_sats"],
             entry["would_be_mint_fee_sats"]),
            (55_555, 0, 1, 0, 111_111, 55, 55))
        self.assertEqual(eng.fees_sats, 111)
        self.assertEqual(eng.supply_cents("USD"), 10_000)
        # Roll at the 0.5x floor: HP share 0, so the HP
        # top-up is the whole new per-side collateral
        # 222,222 -- half the 444,444 new total.
        eng = verify.minted()
        roll = eng.roll(
            "vault-1", "vault-2", verify.calm(4_500_000,
                                              offset=60),
            stress_fired=False, breaker_active=False,
            now=verify.NOW)
        self.assertEqual(roll.entry["hp_top_up_sats"], 222_222)
        self.assertEqual(roll.entry["new_total_sats"], 444_444)

    def test_boundary_partition_odd_p0(self):
        # P0 = 9,000,001: gap and redeem partition the prices
        # at 4,500,000 / 4,500,001 with no overlap or hole.
        eng = verify.minted(rnd=verify.calm(9_000_001))
        with self.assertRaises(engine.EngineError):
            eng.redeem("vault-1", verify.calm(4_500_000, offset=60),
                       stress_fired=False, breaker_active=False,
                       now=verify.NOW)
        gap = eng.gap_settle(
            "vault-1", verify.calm(4_500_000, offset=60),
            stress_fired=False, breaker_active=False,
            now=verify.NOW)
        self.assertTrue(gap.applied)
        eng = verify.minted(rnd=verify.calm(9_000_001))
        with self.assertRaises(engine.EngineError):
            eng.gap_settle(
                "vault-1", verify.calm(4_500_001, offset=60),
                stress_fired=False, breaker_active=False,
                now=verify.NOW)
        redeem = eng.redeem(
            "vault-1", verify.calm(4_500_001, offset=60),
            stress_fired=False, breaker_active=False,
            now=verify.NOW)
        self.assertTrue(redeem.applied)
        self.assertEqual(redeem.entry["cet_step"], 0)


class TestMeasuredFindings(unittest.TestCase):
    """Regression pins for measured findings from the full
    grid (scripts/verify_engine_properties.py). These are
    observed implementation outputs recorded as evidence,
    not spec oracles: if they change, the finding must be
    re-examined, not silently updated."""

    def test_party_key_substitution_loads_as_alternative(self):
        # The booking pin anchors the oracle set, not the
        # party keys: substituting another valid party key in
        # the open entry and rechaining loads, with amounts
        # and supply unchanged. Every derived field refuses.
        eng = verify.rich_engine()
        data = copy.deepcopy(eng.to_dict())
        data["journal"][0]["user_pubkey"] = verify.GEN_KEY.hex()
        verify.rechain(data["journal"])
        loaded = engine.Engine.from_dict(data)
        self.assertEqual(loaded.supply_cents("USD"),
                         eng.supply_cents("USD"))
        self.assertEqual(loaded.vault("vault-1")["user_pubkey"],
                         verify.GEN_KEY.hex())

    def test_prefix_truncation_loads_as_earlier_state(self):
        eng = verify.rich_engine()
        data = copy.deepcopy(eng.to_dict())
        data["journal"] = data["journal"][:2]
        data["booking"]["entries"] = data["booking"]["entries"][:2]
        loaded = engine.Engine.from_dict(data)
        self.assertEqual(loaded.vault("vault-1")["status"],
                         "open")
        self.assertEqual(loaded.supply_cents("USD"), 10_000)

    def test_roll_due_judged_on_signed_at_not_now(self):
        eng = verify.minted()
        maturity = eng.vault("vault-1")["maturity"]
        result = eng.roll_check(
            "vault-1",
            verify.calm(verify.P0, offset=1, now=maturity - 1,
                        ecb_date="2026-12-17"),
            stress_fired=False, breaker_active=False,
            now=maturity)
        self.assertTrue(result.applied)
        self.assertFalse(result.entry["roll_due"])


if __name__ == "__main__":
    unittest.main()
