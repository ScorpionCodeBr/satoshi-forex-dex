# Offline tests for fractional backstop routing
# (fractional_router.py, audit M11 / ruler B13): a binary
# denomination ladder of Tier-1 bilateral vaults plus exact
# subset selection over the existing Router, explicit
# remainders, a who-pays ledger, and fail-closed types/plans.
# Signed-round fixtures are test_router.py's, unchanged: no
# signing shortcut bypasses attestation validation.

import copy
import dataclasses
import itertools
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import amm  # noqa: E402
import bound_amm  # noqa: E402
import engine  # noqa: E402
import fractional_router as fr  # noqa: E402
import router  # noqa: E402
import test_router as fx  # noqa: E402

NOW = fx.NOW
NETWORK = 1_000  # sats per vault operation, explicit estimate


def make(sizes, out_percent=107):
    """Unopened pool (pure backstop), one minted EUR input and
    one pre-opened USD output vault per size, distinct signed
    rounds for every mint and every candidate leg."""
    offsets = itertools.count(10, 10)
    fresh = lambda: fx.signed(twap_end=NOW - next(offsets))
    pool = bound_amm.BoundAmm(
        "pool-eur-usd", "EUR", "USD", oracle_set_id=fx.ORACLE_SET_ID,
        tier_pubkeys=fx.TIER_PUBKEYS)
    eng = engine.Engine()
    candidates = []
    for i, size in enumerate(sizes):
        for vid, currency, mint in (
                (f"in-{i}", "EUR", size),
                (f"out-{i}", "USD", size * out_percent // 100)):
            eng.open_vault(vid, currency=currency, mint_cents=mint,
                           user_pubkey=fx.USER_KEY,
                           hp_pubkey=fx.HP_KEY,
                           oracle_set_id=fx.ORACLE_SET_ID,
                           tier_pubkeys=fx.TIER_PUBKEYS)
        minted = eng.mint(f"in-{i}", fresh(), stress_fired=False,
                          breaker_active=False, now=NOW)
        assert minted.applied, minted.failures
        candidates.append(fr.Candidate(f"in-{i}", f"out-{i}",
                                       fresh(), fresh()))
    base = router.Router(pool, eng)
    return fr.FractionalBackstopRouter(base), candidates


def plan(frac, amount, candidates, **overrides):
    kwargs = dict(now=NOW, network_fee_sats_per_operation=NETWORK)
    kwargs.update(overrides)
    return frac.plan(amm.BASE_TO_QUOTE, amount, candidates, **kwargs)


class LadderTest(unittest.TestCase):
    def test_every_multiple_of_unit_is_an_exact_subset(self):
        for total, unit in ((1_000_000, 10_000), (700, 100),
                            (1_000, 100), (100, 100),
                            (123_000, 1_000)):
            sizes = fr.denomination_ladder(total, unit)
            self.assertEqual(sum(sizes), total)
            reachable = {0}
            for s in sizes:
                reachable |= {r + s for r in list(reachable)}
            for amount in range(0, total + 1, unit):
                self.assertIn(amount, reachable, (total, unit, amount))
        # Logarithmic, not total/unit vaults.
        self.assertEqual(len(fr.denomination_ladder(1_000_000, 10_000)), 7)

    def test_ladder_fail_closed(self):
        for total, unit in ((1_000, 300), (100, 200), (0, 100),
                            (1_000, 0), (True, 1), (1_000.0, 100),
                            ("1000", 100), (1_000, -100)):
            with self.assertRaises(fr.FractionalRouterError,
                                   msg=(total, unit)):
                fr.denomination_ladder(total, unit)


class FractionalRouterTest(unittest.TestCase):
    def laddered(self):
        return make(fr.denomination_ladder(1_000_000, 10_000))

    def test_exact_multi_vault_fill_conserves_and_reloads(self):
        frac, candidates = self.laddered()
        fees_before = frac.router.engine.fees_sats
        p = plan(frac, 430_000, candidates)
        self.assertTrue(p.complete)
        self.assertGreater(len(p.slices), 1)
        led = p.ledger
        self.assertEqual(led.filled_cents + led.remainder_cents, 430_000)
        self.assertEqual(
            led.redeem_user_sats,
            led.redeem_fee_sats + led.user_collateral_sats
            + led.mint_fee_sats + led.leftover_sats)
        self.assertEqual(led.hp_collateral_sats, led.user_collateral_sats)
        self.assertEqual(led.network_fee_sats,
                         2 * NETWORK * len(p.slices))
        self.assertEqual(led.protocol_fees_sats,
                         led.redeem_fee_sats + led.mint_fee_sats)
        self.assertIsNone(led.stability_paid_sats)  # plain, not fake 0
        result = frac.execute(p)
        self.assertTrue(result.complete, result.stopped_reason)
        self.assertEqual(result.remainder_cents, 0)
        self.assertEqual(result.net_out_applied_cents, led.net_out_cents)
        self.assertEqual(len(frac.router.journal), len(p.slices))
        self.assertEqual(frac.router.engine.supply_cents("EUR"), 570_000)
        self.assertEqual(frac.router.engine.supply_cents("USD"),
                         led.net_out_cents)
        # Protocol fees in the ledger are the engine's real delta.
        self.assertEqual(frac.router.engine.fees_sats - fees_before,
                         led.protocol_fees_sats)
        loaded = router.Router.from_dict(copy.deepcopy(frac.router.to_dict()))
        self.assertEqual(loaded.to_dict(), frac.router.to_dict())

    def test_fraction_of_holding_and_exact_single_vault(self):
        frac, candidates = self.laddered()
        p = plan(frac, 30_000, candidates)  # no 30k vault exists
        self.assertTrue(p.complete)
        self.assertEqual(sorted(s.quote.amount_in_cents
                                for s in p.slices), [10_000, 20_000])
        frac, candidates = self.laddered()
        p = plan(frac, 370_000, candidates)
        self.assertTrue(p.complete)
        self.assertTrue(frac.execute(p).complete)

    def test_order_below_smallest_vault_is_explicit_remainder(self):
        frac, candidates = self.laddered()
        snapshot = copy.deepcopy(frac.router.to_dict())
        p = plan(frac, 5_000, candidates)
        self.assertEqual((p.ledger.filled_cents,
                          p.ledger.remainder_cents), (0, 5_000))
        with self.assertRaises(fr.FractionalRouterError):
            frac.execute(p)
        result = frac.execute(p, allow_partial=True)
        self.assertFalse(result.complete)
        self.assertEqual((result.applied, result.remainder_cents),
                         ((), 5_000))
        self.assertEqual(frac.router.to_dict(), snapshot)

    def test_non_multiple_and_insufficient_liquidity_partial(self):
        frac, candidates = self.laddered()
        p = plan(frac, 435_000, candidates)
        self.assertEqual((p.ledger.filled_cents,
                          p.ledger.remainder_cents), (430_000, 5_000))
        with self.assertRaises(fr.FractionalRouterError) as ctx:
            frac.execute(p)
        self.assertIn("remainder 5000", str(ctx.exception))
        result = frac.execute(p, allow_partial=True)
        self.assertEqual((result.filled_applied_cents,
                          result.remainder_cents), (430_000, 5_000))
        frac, candidates = self.laddered()
        p = plan(frac, 1_250_000, candidates)
        self.assertEqual((p.ledger.filled_cents,
                          p.ledger.remainder_cents),
                         (1_000_000, 250_000))
        result = frac.execute(p, allow_partial=True)
        self.assertFalse(result.complete)
        self.assertEqual(result.remainder_cents, 250_000)
        self.assertEqual(frac.router.engine.supply_cents("EUR"), 0)

    def test_selection_is_exact_not_greedy_and_never_overfills(self):
        # Greedy largest-first takes 60k and stalls at 60k.
        frac, candidates = make([60_000, 50_000, 50_000])
        p = plan(frac, 100_000, candidates)
        self.assertTrue(p.complete)
        self.assertEqual(sorted(s.quote.amount_in_cents
                                for s in p.slices), [50_000, 50_000])
        frac, candidates = make([60_000, 60_000])
        p = plan(frac, 100_000, candidates)
        self.assertEqual((p.ledger.filled_cents,
                          p.ledger.remainder_cents), (60_000, 40_000))

    def test_network_fees_enter_the_objective(self):
        frac, candidates = make([100_000, 50_000, 50_000])
        p = plan(frac, 100_000, candidates,
                 network_fee_sats_per_operation=50_000)
        self.assertEqual(len(p.slices), 1)
        self.assertEqual(p.ledger.network_fee_sats, 100_000)

    def test_exclusions_carry_reasons(self):
        frac, candidates = make([100_000], out_percent=120)
        ghost = fr.Candidate("ghost", "ghost-out",
                             fx.signed(twap_end=NOW - 500),
                             fx.signed(twap_end=NOW - 510))
        p = plan(frac, 100_000, candidates + [ghost])
        self.assertEqual(p.ledger.filled_cents, 0)
        reasons = {e.input_vault_id: e.reason for e in p.exclusions}
        self.assertIn("cannot fund", reasons["in-0"])
        self.assertIn("not open", reasons["ghost"])

    def test_amm_winner_is_excluded_not_sliced(self):
        base = fx.make_router()  # deep pool: AMM beats backstop
        frac = fr.FractionalBackstopRouter(base)
        candidate = fr.Candidate("in-vault", "out-vault",
                                 fx.signed(twap_end=NOW - 60),
                                 fx.signed(twap_end=NOW - 120))
        p = plan(frac, fx.AMOUNT, [candidate])
        self.assertEqual(p.ledger.filled_cents, 0)
        self.assertIn("AMM route wins", p.exclusions[0].reason)

    def test_duplicate_vault_or_round_and_bad_types_refuse(self):
        frac, candidates = make([50_000, 50_000])
        with self.assertRaises(fr.FractionalRouterError):
            plan(frac, 50_000, candidates + candidates[:1])
        reused = dataclasses.replace(
            candidates[1], redeem_round=candidates[0].redeem_round)
        with self.assertRaises(fr.FractionalRouterError) as ctx:
            plan(frac, 50_000, [candidates[0], reused])
        self.assertIn("books once", str(ctx.exception))
        for bad in (True, 50_000.0, "50000", 0, -1):
            with self.assertRaises(fr.FractionalRouterError, msg=bad):
                plan(frac, bad, candidates)
        with self.assertRaises(fr.FractionalRouterError):
            plan(frac, 50_000, candidates,
                 network_fee_sats_per_operation=1.5)
        with self.assertRaises(fr.FractionalRouterError):
            plan(frac, 50_000, ["in-0"])
        with self.assertRaises(fr.FractionalRouterError):
            plan(frac, 50_000, candidates, breaker_active=1)
        with self.assertRaises(TypeError):  # no silent fee default
            frac.plan(amm.BASE_TO_QUOTE, 50_000, candidates, now=NOW)
        with self.assertRaises(fr.FractionalRouterError):
            fr.FractionalBackstopRouter(object())

    def test_tampered_plan_and_minimum_refuse_before_booking(self):
        frac, candidates = self.laddered()
        p = plan(frac, 430_000, candidates)
        snapshot = copy.deepcopy(frac.router.to_dict())
        object.__setattr__(p, "ledger", dataclasses.replace(
            p.ledger, leftover_sats=p.ledger.leftover_sats + 1))
        with self.assertRaises(fr.FractionalRouterError):
            frac.execute(p)
        self.assertEqual(frac.router.to_dict(), snapshot)
        frac, candidates = self.laddered()
        p = plan(frac, 430_000, candidates,
                 min_total_out_cents=10_000_000)
        with self.assertRaises(fr.FractionalRouterError):
            frac.execute(p)
        self.assertEqual(frac.router.journal, [])

    def test_stale_slice_stops_with_true_remainder(self):
        frac, candidates = self.laddered()
        p = plan(frac, 430_000, candidates)
        first = p.slices[0]
        # Someone settles the first planned vault directly.
        done = frac.router.swap(
            amm.BASE_TO_QUOTE, first.quote.amount_in_cents,
            input_vault_id=first.candidate.input_vault_id,
            output_vault_id=first.candidate.output_vault_id,
            redeem_round=first.candidate.redeem_round,
            mint_round=first.candidate.mint_round,
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(done.applied)
        result = frac.execute(p)
        self.assertIsNotNone(result.stopped_reason)
        self.assertEqual(result.applied, ())
        self.assertEqual(result.remainder_cents, 430_000)
        self.assertEqual(len(result.unexecuted_vault_ids), len(p.slices))


if __name__ == "__main__":
    unittest.main()
