# Router quote v2 (C8 remainder 5): tail 302 admitted at
# exactly the cap split, tail 301 refused by name as
# gap_settle's exit, version-1 journals replayed byte for
# byte, hostile stored tails refused fail closed.
#
# Rounds are signed exactly as in test_router.py; no caller
# price, step or version exists to present. Offline
# emulation only: test keys, no real funds, no mainnet.

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import amm  # noqa: E402
import bound_amm  # noqa: E402
import engine  # noqa: E402
import lifecycle  # noqa: E402
import router  # noqa: E402
import stress_twap  # noqa: E402
import composed  # noqa: E402
import test_composed_router as C  # noqa: E402
import test_router as T  # noqa: E402


def priced(usd_cents, twap_end):
    """A signed round whose attested BTC/USD TWAP is exactly
    usd_cents (flat hour, no stress, no breaker)."""
    sel = stress_twap.select_attested_price(
        usd_cents, usd_cents + 100_000, usd_cents, None,
        usd_cents)
    return T.signed(sel, twap_end=twap_end)


def quote(r, redeem, mint, direction=amm.BASE_TO_QUOTE,
          amount=T.AMOUNT, **kw):
    return r.quote(direction, amount, input_vault_id="in-vault",
                   output_vault_id="out-vault",
                   redeem_round=redeem, mint_round=mint,
                   now=T.NOW, **kw)


class Tail302Test(unittest.TestCase):
    def test_302_executes_exact_cap_split_and_replays(self):
        r = T.make_router(terms=T.SMALL_TERMS)
        state = r.engine.vault("in-vault")
        result = r.swap(
            amm.BASE_TO_QUOTE, T.AMOUNT,
            **T.swap_kwargs(
                redeem_round=priced(20_000_000, T.NOW - 60),
                mint_round=priced(20_000_000, T.NOW - 120)))
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)
        b = result.quote.backstop
        # The attested EUR price crossed the cap; cet_price is
        # the boundary, named as such, never an attested price.
        self.assertEqual(
            (b.quote_version, b.cet_step, b.outcome_kind),
            (2, 302, "tail_above_cap_302"))
        self.assertEqual(b.boundary_price_cents, 16_850_292)
        self.assertEqual(b.cet_price_cents, b.boundary_price_cents)
        self.assertGreater(b.redeem_price_cents,
                           b.boundary_price_cents)
        cap = lifecycle.cet_payout(state["p0_cents"],
                                   state["mint_cents"],
                                   state["total_sats"], 300)
        self.assertEqual((b.redeem_user_sats, b.redeem_hp_sats),
                         (cap["user_sats"], cap["hp_sats"]))
        self.assertEqual((b.redeem_user_sats, b.redeem_hp_sats,
                          b.redeem_fee_sats),
                         (5_934_615, 17_803_845, 5_934))
        self.assertEqual(b.redeem_user_net_sats + b.redeem_hp_sats
                         + b.redeem_fee_sats, state["total_sats"])
        entry = result.entry
        self.assertEqual(
            (entry["quote_version"], entry["backstop_cet_step"],
             entry["backstop_outcome"],
             entry["backstop_boundary_price_cents"]),
            (2, 302, "tail_above_cap_302", 16_850_292))
        redeem = [e for e in r.engine.journal
                  if e["kind"] == "redeem"][0]
        self.assertEqual(redeem["cet_step"], 302)
        self.assertEqual(redeem["p1_cents"], b.redeem_price_cents)
        reloaded = router.Router.from_dict(r.to_dict())
        self.assertEqual(reloaded.journal, r.journal)
        self.assertEqual(reloaded.engine.vault("out-vault")["status"],
                         "open")

    def test_boundary_is_flat_nothing_to_grind_or_bribe(self):
        # USD input, so the attested cent is exact: cap, cap+1,
        # 1.5x the cap and 5x the cap all pay the same sats.
        # Pushing a print across the cap, or shopping signed
        # rounds for a higher above-cap price, gains 0 sats.
        r = T.make_router(terms=T.SMALL_TERMS, in_currency="USD",
                          out_currency="EUR", out_mint=900_000)
        p0 = r.engine.vault("in-vault")["p0_cents"]
        self.assertEqual(p0, 9_100_000)
        seen = []
        for price in (2 * p0, 2 * p0 + 1, 3 * p0, 10 * p0):
            q = quote(r, priced(price, T.NOW - 60),
                      priced(20_000_000, T.NOW - 120),
                      direction=amm.QUOTE_TO_BASE)
            self.assertIsNone(q.backstop_refusal, price)
            b = q.backstop
            seen.append((b.cet_step, b.redeem_user_sats,
                         b.redeem_hp_sats, b.redeem_fee_sats,
                         b.redeem_user_net_sats, b.leftover_sats))
        self.assertEqual([row[0] for row in seen],
                         [300, 302, 302, 302])
        self.assertEqual(len({row[1:] for row in seen}), 1)
        self.assertEqual(seen[0][1:], (5_494_505, 16_483_515,
                                       5_494, 5_489_011, 623_702))

    def test_301_refused_by_name_nothing_burned(self):
        r = T.make_router(terms=T.SMALL_TERMS)
        before = copy.deepcopy(r.to_dict())
        low, mint = priced(3_000_000, T.NOW - 60), \
            priced(3_000_000, T.NOW - 120)
        q = quote(r, low, mint)
        self.assertIsNone(q.backstop)
        for needle in ("tail outcome 301", "gap_settle",
                       "no redeem fee", "insurance obligation"):
            self.assertIn(needle, q.backstop_refusal)
        self.assertNotIn("no CET exists", q.backstop_refusal)
        with self.assertRaises(router.RouterError):
            r.swap(amm.BASE_TO_QUOTE, T.AMOUNT,
                   **T.swap_kwargs(redeem_round=low,
                                   mint_round=mint))
        self.assertEqual(r.to_dict(), before)
        # The same round still gap-settles in the engine: the
        # refusal routed the holder to the real exit, and did
        # not burn the round on the way.
        result = r.engine.gap_settle(
            "in-vault", low, stress_fired=False,
            breaker_active=False, now=T.NOW)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.entry["hp_sats"], 0)

    def test_1_5x_tail_302_same_cap_rule(self):
        pool = bound_amm.BoundAmm(
            "pool-eur-usd", "EUR", "USD",
            oracle_set_id=T.ORACLE_SET_ID,
            tier_pubkeys=T.TIER_PUBKEYS)
        eng = engine.Engine()
        eng.open_vault("in-vault", currency="USD",
                       mint_cents=T.AMOUNT, user_pubkey=T.USER_KEY,
                       hp_pubkey=T.HP_KEY,
                       oracle_set_id=T.ORACLE_SET_ID,
                       tier_pubkeys=T.TIER_PUBKEYS,
                       leverage_class="1.5x")
        minted = eng.mint("in-vault", T.signed(twap_end=T.NOW - 300),
                          stress_fired=False, breaker_active=False,
                          now=T.NOW)
        self.assertTrue(minted.applied, minted.failures)
        eng.open_vault("out-vault", currency="EUR",
                       mint_cents=900_000, user_pubkey=T.USER_KEY,
                       hp_pubkey=T.HP_KEY,
                       oracle_set_id=T.ORACLE_SET_ID,
                       tier_pubkeys=T.TIER_PUBKEYS)
        r = router.Router(pool, eng)
        state = eng.vault("in-vault")
        self.assertEqual(state["total_sats"],
                         3 * state["collateral_sats_per_side"])
        p0 = state["p0_cents"]
        q = quote(r, priced(2 * p0 + 1, T.NOW - 60),
                  priced(20_000_000, T.NOW - 120),
                  direction=amm.QUOTE_TO_BASE)
        b = q.backstop
        self.assertIsNotNone(b, q.backstop_refusal)
        cap = lifecycle.cet_payout(p0, T.AMOUNT,
                                   state["total_sats"], 300,
                                   "1.5x")
        self.assertEqual((b.cet_step, b.boundary_price_cents,
                          b.redeem_user_sats, b.redeem_hp_sats),
                         (302, 2 * p0, cap["user_sats"],
                          cap["hp_sats"]))
        # And 301 at 1.5x is the P0/3 floor, not the 2x one.
        q = quote(r, priced(p0 // 3 - 100_000, T.NOW - 60),
                  priced(20_000_000, T.NOW - 120),
                  direction=amm.QUOTE_TO_BASE)
        self.assertIn("tail outcome 301", q.backstop_refusal)

    def test_hostile_quotes_still_refuse(self):
        r = T.make_router(terms=T.SMALL_TERMS)
        high = priced(20_000_000, T.NOW - 60)
        # Forged signature above the cap: booking preview
        # refuses before the tail prices anything.
        forged = dict(high, signature="00" * 64)
        q = quote(r, forged, priced(20_000_000, T.NOW - 120))
        self.assertIsNone(q.backstop)
        self.assertIn("would not book", q.backstop_refusal)
        # A tail does not conjure fundability: at a low mint
        # price the capped proceeds cannot fund the output.
        q = quote(r, high, priced(9_100_000, T.NOW - 120))
        self.assertIsNone(q.backstop)
        self.assertIn("cannot fund", q.backstop_refusal)
        # The caller's minimum still binds a tail route.
        q = quote(r, high, priced(20_000_000, T.NOW - 120),
                  min_amount_out_cents=T.OUT_MINT + 1)
        self.assertEqual(q.backstop.cet_step, 302)
        self.assertIsNone(q.chosen_route)
        # No caller version, step or price exists to downgrade
        # or grind with.
        with self.assertRaises(TypeError):
            quote(r, high, priced(20_000_000, T.NOW - 120),
                  quote_version=1)
        with self.assertRaises(router.RouterError):
            r._quote(amm.BASE_TO_QUOTE, T.AMOUNT,
                     input_vault_id="in-vault",
                     output_vault_id="out-vault",
                     redeem_round=high,
                     mint_round=priced(20_000_000, T.NOW - 120),
                     min_amount_out_cents=0, now=T.NOW,
                     quote_version=3)


class JournalVersionTest(unittest.TestCase):
    def _amm_entry_above_cap(self):
        # Big pool wins; the backstop quoted tail 302 and the
        # entry says so.
        r = T.make_router(out_mint=950_000)
        result = r.swap(
            amm.BASE_TO_QUOTE, T.AMOUNT,
            **T.swap_kwargs(
                redeem_round=priced(20_000_000, T.NOW - 60),
                mint_round=priced(17_000_000, T.NOW - 120)))
        self.assertEqual(result.route, router.ROUTE_AMM)
        self.assertEqual(result.entry["backstop_cet_step"], 302)
        return r

    def test_v1_journal_replays_its_own_refusal(self):
        r = self._amm_entry_above_cap()
        data = r.to_dict()
        entry = data["journal"][-1]
        # Rewrite as a version-1 router wrote it: no v2 fields,
        # the grid-only refusal, chain recomputed. It must load
        # under version 1 -- under v2 the backstop quotes 302,
        # so this only passes if absence really means v1.
        for field in router._V2_FIELDS:
            del entry[field]
        entry["backstop_net_out_cents"] = None
        entry["backstop_refusal"] = (
            "redeem price 18516804 cents is outside the input "
            "vault's CET range [0.5x, 2.0x] of P0 8425146; "
            "no CET exists for this round")
        entry["entry_hash"] = router._entry_hash(entry)
        reloaded = router.Router.from_dict(data)
        self.assertEqual(reloaded.journal[-1]["backstop_refusal"],
                         entry["backstop_refusal"])
        # Any other stored refusal text is a forgery.
        entry["backstop_refusal"] = "forged refusal"
        entry["entry_hash"] = router._entry_hash(entry)
        with self.assertRaises(router.RouterError):
            router.Router.from_dict(data)

    def test_tampered_v2_tail_fails_closed(self):
        r = self._amm_entry_above_cap()
        for field, value in (
                ("backstop_cet_step", 300),
                ("backstop_cet_step", None),
                ("backstop_outcome", "grid"),
                ("backstop_boundary_price_cents", None),
                ("backstop_boundary_price_cents", 16_850_293),
                ("quote_version", 3),
                ("quote_version", 1),
                ("quote_version", True),
                ("quote_version", "2")):
            data = r.to_dict()
            entry = data["journal"][-1]
            entry[field] = value
            entry["entry_hash"] = router._entry_hash(entry)
            with self.assertRaises(router.RouterError,
                                   msg=f"{field}={value!r}"):
                router.Router.from_dict(data)

    def test_grid_swap_cannot_claim_a_tail(self):
        r = T.make_router()
        result = r.swap(amm.BASE_TO_QUOTE, T.AMOUNT,
                        **T.swap_kwargs())
        self.assertEqual(result.entry["backstop_outcome"], "grid")
        self.assertIsNone(
            result.entry["backstop_boundary_price_cents"])
        data = r.to_dict()
        entry = data["journal"][-1]
        entry.update(backstop_cet_step=302,
                     backstop_outcome="tail_above_cap_302",
                     backstop_boundary_price_cents=16_850_292)
        entry["entry_hash"] = router._entry_hash(entry)
        with self.assertRaises(router.RouterError):
            router.Router.from_dict(data)


class ComposedTailTest(unittest.TestCase):
    def test_302_through_insurance_keeper_replays(self):
        # Hook mode: the tail proceeds settle the accrued
        # stability payable, both fees route, and the composed
        # loader re-quotes the tail under the linked router
        # entry's version.
        keeper, minted = C.make_keeper()
        kwargs = C.swap_kwargs(
            redeem_round=C.signed_at(C.SWAP_AT, 20_000_000,
                                     offset=60),
            mint_round=C.signed_at(C.SWAP_AT, 20_000_000,
                                   offset=120))
        result = keeper.swap(amm.BASE_TO_QUOTE, C.AMOUNT, **kwargs)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)
        self.assertEqual(result.quote.backstop.cet_step, 302)
        self.assertGreater(
            result.quote.backstop.stability.payable_sats, 0)
        self.assertEqual(result.entry["backstop_outcome"],
                         "tail_above_cap_302")
        reloaded = composed.ComposedKeeper.from_dict(
            keeper.to_dict())
        self.assertEqual(reloaded.to_dict(), keeper.to_dict())


class GridV2QuoteV2IntegrationTest(unittest.TestCase):
    def test_v2_vault_quotes_its_own_rows_and_the_shared_cap(self):
        # Cycle-2 integration seam: quote v2 and grid v2 landed
        # on parallel fronts. In band the quote must be the
        # geometric row (not the legacy row at the same price);
        # above the cap, tail 302 at the boundary both versions
        # share, cent for cent.
        pool = bound_amm.BoundAmm(
            "pool-eur-usd", "EUR", "USD",
            oracle_set_id=T.ORACLE_SET_ID,
            tier_pubkeys=T.TIER_PUBKEYS)
        eng = engine.Engine()
        eng.open_vault("in-vault", currency="USD",
                       mint_cents=T.AMOUNT, user_pubkey=T.USER_KEY,
                       hp_pubkey=T.HP_KEY,
                       oracle_set_id=T.ORACLE_SET_ID,
                       tier_pubkeys=T.TIER_PUBKEYS, grid_version=2)
        minted = eng.mint("in-vault", T.signed(twap_end=T.NOW - 300),
                          stress_fired=False, breaker_active=False,
                          now=T.NOW)
        self.assertTrue(minted.applied, minted.failures)
        eng.open_vault("out-vault", currency="EUR",
                       mint_cents=900_000, user_pubkey=T.USER_KEY,
                       hp_pubkey=T.HP_KEY,
                       oracle_set_id=T.ORACLE_SET_ID,
                       tier_pubkeys=T.TIER_PUBKEYS)
        r = router.Router(pool, eng)
        state = eng.vault("in-vault")
        self.assertEqual(state["grid_version"], 2)
        p0, total = state["p0_cents"], state["total_sats"]
        price = p0 * 6 // 5
        v1 = lifecycle.cet_for_price(p0, T.AMOUNT, total, price,
                                     "2x", 1)
        v2 = lifecycle.cet_for_price(p0, T.AMOUNT, total, price,
                                     "2x", 2)
        self.assertNotEqual((v1["step"], v1["user_sats"]),
                            (v2["step"], v2["user_sats"]))
        q = quote(r, priced(price, T.NOW - 60),
                  priced(20_000_000, T.NOW - 120),
                  direction=amm.QUOTE_TO_BASE)
        b = q.backstop
        self.assertIsNotNone(b, q.backstop_refusal)
        self.assertEqual((b.cet_step, b.cet_price_cents,
                          b.redeem_user_sats, b.redeem_hp_sats),
                         (v2["step"], v2["price_cents"],
                          v2["user_sats"], v2["hp_sats"]))
        q = quote(r, priced(2 * p0 + 1, T.NOW - 60),
                  priced(20_000_000, T.NOW - 120),
                  direction=amm.QUOTE_TO_BASE)
        b = q.backstop
        self.assertIsNotNone(b, q.backstop_refusal)
        cap = lifecycle.cet_payout(p0, T.AMOUNT, total, 300,
                                   "2x", 2)
        self.assertEqual((b.cet_step, b.boundary_price_cents,
                          b.redeem_user_sats, b.redeem_hp_sats),
                         (302, 2 * p0, cap["user_sats"],
                          cap["hp_sats"]))
        self.assertEqual(b.redeem_user_net_sats + b.redeem_hp_sats
                         + b.redeem_fee_sats, total)


if __name__ == "__main__":
    unittest.main()
