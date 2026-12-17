# Offline tests for the SFD router properties (Phase 3
# preparation, ROADMAP.md): route choice (better net wins,
# tie to the AMM, caller minimum), backstop pricing from the
# two presented rounds (whitepaper sections 4.1/4.2: 0.10%
# mint and redeem fees, fixed output mint size, leftover
# sats uncounted), pre-check refusals, hook-mode stability
# pricing and the breaker-paused AMM quote (DECISIONS.md
# section 10) checked as spec-level relations -- accounting
# identities, exact rational bounds, monotonicity, boundary
# flips -- never against a reimplementation of the router.
# The full grid lives in scripts/verify_router_properties.py;
# this wraps the same properties at a reduced grid plus
# hand-computed fixed vectors. Property verification over a
# grid is not a formal proof and not an independent audit;
# public quoting validates signature, tier and
# freshness (audit P6); the price grids use the unvalidated
# math surface and say so.

import importlib.util
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "oracle"))

import amm  # noqa: E402
import router  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "verify_router_properties",
    Path(__file__).resolve().parents[2]
    / "scripts" / "verify_router_properties.py")
verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify)


class TestRouterPropertiesReducedGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = verify.run_all(reduced=True)

    def test_no_property_fails(self):
        self.assertEqual(self.results.failures, [])

    def test_every_property_actually_ran(self):
        # A property that silently ran zero checks proves nothing.
        expected = {
            "constants",
            "choose_choice_candidate_set",
            "choose_choice_net_is_chosen_route",
            "choose_choice_net_is_best_candidate",
            "choose_choice_tie_to_amm",
            "choose_monotone_in_amm_net",
            "choose_antitone_in_minimum",
            "choose_minimum_boundary_flip",
            "price_cents_reads_leg_field",
            "price_cents_ignores_other_field",
            "price_cents_refuses_malformed",
            "price_cents_refuses_missing",
            "price_cents_refuses_non_dict",
            "is_int_rejects_bool_and_non_int",
            "quote_exactly_one_verdict_per_route",
            "quote_echoes_inputs",
            "quote_choice_candidate_set",
            "quote_choice_net_is_chosen_route",
            "quote_choice_net_is_best_candidate",
            # No exact effective-value tie occurs in the
            # leftover-aware quote grid; the tie rule is judged
            # exhaustively at _choose (choose_choice_tie_to_amm)
            # and at the quote level by quote_tie_takes_amm.
            "backstop_net_is_fixed_mint_size",
            "backstop_redeem_accounting",
            "backstop_fee_is_spec_floor",
            "backstop_collateral_is_spec_floor",
            "backstop_cet_in_spec_range",
            "backstop_fundability_accounting",
            "backstop_stability_accounting",
            "quote_amm_net_independent_of_rounds",
            "quote_backstop_net_price_independent",
            "quote_grid_refusal_class_known",
            "quote_cet_refusal_implies_outside_range",
            "redeem_sweep_step_monotone",
            "redeem_sweep_user_sats_antitone",
            "redeem_sweep_refusal_only_outside_or_unfunded",
            "cet_range_boundary_flip",
            "mint_sweep_collateral_antitone",
            "mint_sweep_leftover_monotone",
            "mint_sweep_no_unquote_after_quote",
            "mint_sweep_fundability_single_flip",
            "zero_collateral_boundary_flip",
            "minimum_boundary_exact",
            "quote_tie_takes_amm",
            "quote_one_cent_better_takes_backstop",
            "quote_purity_state_unchanged",
            "quote_deterministic",
            "reverse_grid_refusal_class_known",
            "out_mint_sweep_leftover_antitone",
            "out_mint_sweep_no_refund_after_refusal",
            "out_mint_sweep_refusal_is_unfundable",
            "out_mint_sweep_single_flip",
            "hook_stability_priced_at_fundability",
            "hook_fundable_up_to_leftover",
            "hook_leftover_antitone_in_payable",
            "hook_unfundable_above_leftover",
            "hook_paid_capped_at_user_net",
            "hook_early_refusal_prices_no_stability",
            "precheck_refusal_class",
            "precheck_refusals_book_nothing",
            "breaker_amm_quotes_as_pause_refusal",
            "breaker_choice_is_backstop_or_none",
            "no_pool_backstop_quotes",
            "execution_amm_applies_quote",
            "execution_backstop_applies_quote",
            "execution_no_route_books_nothing",
            "execution_rejected_mint_atomic",
            "execution_rejection_burns_no_round",
            "measured_base_quote_routes",
            "measured_minimum_never_promotes_worse_route",
            "measured_price_cents_unknown_currency_reads_eur",
            "measured_quote_judges_no_signature_or_freshness",
        }
        for name in expected:
            self.assertGreater(self.results.counts.get(name, 0), 0,
                               f"property {name} ran no checks")

    def test_refusals_counted_separately(self):
        refusals = self.results.refusals
        for kind in ("quote_grid_cet_out_of_range",
                     "quote_grid_unfundable",
                     "mint_sweep_unfundable",
                     "hook_unfundable",
                     "precheck_vault_ids",
                     "precheck_vault_unknown",
                     "precheck_vault_currency",
                     "precheck_amount_not_mint_size",
                     "precheck_same_round",
                     "precheck_round_not_json",
                     "precheck_unreadable_price",
                     "precheck_cet_out_of_range",
                     "precheck_zero_collateral",
                     "precheck_unfundable",
                     "quote_direction_malformed",
                     "quote_amount_malformed",
                     "quote_minimum_malformed",
                     "quote_breaker_flag_malformed",
                     "constructor_hook_pairing",
                     "hook_quote_inputs_malformed",
                     "hook_payable_malformed",
                     "breaker_amm_paused",
                     "execution_no_route",
                     "execution_mint_paused"):
            self.assertGreater(refusals.get(kind, 0), 0, kind)

    def test_measured_values_within_spec_bounds(self):
        worst_max = self.results.worst_max
        # Hook fundability flips exactly at the plain leftover.
        self.assertEqual(
            worst_max["measured_hook_max_fundable_payable_sats"][0],
            87_363)
        # Zero collateral starts one cent above out_mint * 1e8.
        self.assertEqual(
            worst_max["measured_zero_collateral_mint_price_cents"][0],
            1_070_000 * 100_000_000 + 1)
        # Leftover at the base cross is under 1% of proceeds.
        self.assertLess(
            worst_max["measured_leftover_share_of_proceeds"][0],
            Fraction(1, 100))


class TestHandComputedVectors(unittest.TestCase):
    """Fixed vectors computed by hand from the specification."""

    def test_route_choice_literals(self):
        choose = router.Router._choose
        self.assertEqual(choose(100, 99, 0), (router.ROUTE_AMM, 100))
        self.assertEqual(choose(99, 100, 0),
                         (router.ROUTE_BACKSTOP, 100))
        # Tie takes the AMM; the minimum is inclusive.
        self.assertEqual(choose(100, 100, 100),
                         (router.ROUTE_AMM, 100))
        self.assertEqual(choose(100, 100, 101), (None, None))
        self.assertEqual(choose(None, 100, 100),
                         (router.ROUTE_BACKSTOP, 100))
        self.assertEqual(choose(100, None, 101), (None, None))
        self.assertEqual(choose(None, None, 0), (None, None))
        self.assertEqual(choose(0, 0, 0), (router.ROUTE_AMM, 0))

    def test_base_cross_quote_amounts(self):
        # 10,000.00 SATEUR in, 10,700.00 SATUSD output vault,
        # redeem at P0 8,425,146 EUR cents, mint at 9,100,000
        # USD cents. By hand: user CET share 11,869,231 sats,
        # 0.10% redeem fee floor(11,869.231) = 11,869, user net
        # 11,857,362; collateral floor(1,070,000 * 1e8 /
        # 9,100,000) = 11,758,241, mint fee 11,758, leftover
        # 11,857,362 - 11,758,241 - 11,758 = 87,363 sats. The
        # pool nets 1,079,548 cents, so the AMM wins.
        rt = verify.make_router()
        quoted = rt.quote(
            amm.BASE_TO_QUOTE, verify.AMOUNT,
            input_vault_id="in-vault", output_vault_id="out-vault",
            redeem_round=verify.REDEEM_ROUND,
            mint_round=verify.MINT_ROUND, now=verify.NOW)
        # The signed base rounds carry exactly the hand prices
        # above; a public quote now validates signature, tier
        # and freshness (audit P6) before pricing them.
        backstop = quoted.backstop
        self.assertEqual(backstop.redeem_user_sats, 11_869_231)
        self.assertEqual(backstop.redeem_fee_sats, 11_869)
        self.assertEqual(backstop.redeem_user_net_sats, 11_857_362)
        self.assertEqual(backstop.mint_collateral_sats_per_side,
                         11_758_241)
        self.assertEqual(backstop.mint_fee_sats, 11_758)
        self.assertEqual(backstop.leftover_sats, 87_363)
        self.assertEqual(backstop.net_out_cents, 1_070_000)
        self.assertEqual(quoted.amm.net_out_cents, 1_079_548)
        self.assertEqual(quoted.chosen_route, router.ROUTE_AMM)
        # Leftover counted (audit P6): floor(87,363 * 9,100,000
        # / 1e8) = 7,950 cents, effective 1,077,950 < AMM net.
        self.assertEqual(backstop.leftover_value_cents, 7_950)
        self.assertEqual(backstop.effective_value_cents, 1_077_950)


class TestMeasuredFindings(unittest.TestCase):
    """Regression pins for measured findings from the full grid
    (scripts/verify_router_properties.py). These are observed
    implementation outputs recorded as evidence, not spec
    oracles: if they change, the finding must be re-examined,
    not silently updated."""

    def test_quote_refuses_forged_or_stale_round(self):
        # Audit P6, inverted finding: a garbage signature and a
        # zero signed_at no longer price a backstop. The public
        # quote previews booking and refuses the leg by name,
        # booking and burning nothing.
        rt = verify.make_router()
        forged = dict(verify.REDEEM_ROUND)
        forged["signature"] = "00" * 64
        forged["signed_at"] = 0
        before = rt.to_dict()
        quoted = rt.quote(
            amm.BASE_TO_QUOTE, verify.AMOUNT,
            input_vault_id="in-vault", output_vault_id="out-vault",
            redeem_round=forged, mint_round=verify.MINT_ROUND,
            now=verify.NOW)
        self.assertIsNone(quoted.backstop)
        self.assertIn("would not book", quoted.backstop_refusal)
        self.assertEqual(rt.to_dict(), before)
        # Without now, freshness cannot be judged: also refused.
        quoted = rt.quote(
            amm.BASE_TO_QUOTE, verify.AMOUNT,
            input_vault_id="in-vault", output_vault_id="out-vault",
            redeem_round=verify.REDEEM_ROUND,
            mint_round=verify.MINT_ROUND)
        self.assertIsNone(quoted.backstop)
        self.assertIn("requires now", quoted.backstop_refusal)

    def test_minimum_cannot_promote_worse_route(self):
        # At the base cross the AMM nets 1,079,548 and the
        # backstop 1,070,000: a minimum between them still
        # takes the AMM, and above the AMM net no route is
        # chosen -- raising the minimum never selects the
        # worse route.
        rt = verify.make_router()
        for minimum, want in ((1_070_001, router.ROUTE_AMM),
                              (1_079_548, router.ROUTE_AMM),
                              (1_079_549, None)):
            quoted = rt.quote(
                amm.BASE_TO_QUOTE, verify.AMOUNT,
                input_vault_id="in-vault",
                output_vault_id="out-vault",
                redeem_round=verify.REDEEM_ROUND,
                mint_round=verify.MINT_ROUND,
                min_amount_out_cents=minimum)
            self.assertEqual(quoted.chosen_route, want,
                             f"min={minimum}")

    def test_unknown_currency_has_no_eur_fallback(self):
        # Audit SOL-12.4, inverted finding: the price map is
        # explicit; a currency with no named field in the round
        # reads nothing, never the EUR field.
        self.assertIsNone(
            router._price_cents(
                "BRL", {"btc_eur_derived_cents": 123,
                        "btc_usd_twap_cents": 456}))


if __name__ == "__main__":
    unittest.main()
