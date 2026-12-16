# Offline tests for the SFD Phase 2 swap router (router.py):
# both routes quoted, better net executed, AMM refusal falls
# back to the mint/redeem backstop, execution atomic across
# pool and engine, rejected bookings recorded without burning
# rounds or half-applying, and the journal re-derives on load.
#
# Rounds are built and signed exactly as in test_engine.py /
# test_bound_amm.py (attestation_v2.build_round_v2 +
# oracle.sign_round under the tier keys): no signing shortcut
# bypasses attestation_v2 validation.

import copy
import sys
from dataclasses import replace
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import amm  # noqa: E402
import attestation_v2  # noqa: E402
import bound_amm  # noqa: E402
import engine  # noqa: E402
import lifecycle  # noqa: E402
import oracle  # noqa: E402
import router  # noqa: E402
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
EUR_CENTS = 46_296_296   # 500,000 / 1.08 EUR, floored (test_amm.py)
USD_CENTS = 50_000_000   # 500,000 USD
TERMS = dict(cl_base_cents=EUR_CENTS, cl_quote_cents=USD_CENTS,
             cl_range_bps=10, ss_base_cents=EUR_CENTS,
             ss_quote_cents=USD_CENTS, ss_amplification=100)
# A pool far too small for a 10,000 EUR swap: the AMM route
# refuses whole, which is the backstop handoff.
SMALL_TERMS = dict(cl_base_cents=925, cl_quote_cents=1_000,
                   cl_range_bps=10, ss_base_cents=925,
                   ss_quote_cents=1_000, ss_amplification=100)

AMOUNT = 1_000_000       # 10,000.00 SATEUR, the input vault size
OUT_MINT = 1_070_000     # 10,700.00 SATUSD output vault size


def selection(stress=False, breaker=False):
    if stress and breaker:
        return stress_twap.select_attested_price(
            63_000 * USD, 44_100 * USD, 53_550 * USD, 4_646_250,
            76_500 * USD)
    if stress:
        return stress_twap.select_attested_price(
            BASE, 63_000 * USD, 76_500 * USD, 66_375 * USD, BASE)
    return stress_twap.select_attested_price(
        BASE, 92_000 * USD, 91_000 * USD, None,
        70_000 * USD if breaker else BASE)


def signed(sel=None, tier="normal", **overrides):
    kwargs = dict(
        selection=sel if sel is not None else selection(),
        twap_end=NOW,
        btc_usd_spot_prices={"coinbase": 90_010.0, "kraken": 89_990.0,
                             "bitstamp": 90_000.0},
        btc_eur_spot_prices={"coinbase": 83_340.0, "kraken": 83_330.0,
                             "bitstamp": 83_333.33},
        eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                        "bitstamp": 1.0801},
        ecb_date="2026-12-10", threshold_tier=tier,
        oracle_set_id=ORACLE_SET_ID, now=NOW)
    kwargs.update(overrides)
    rnd, halts = attestation_v2.build_round_v2(**kwargs)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS[tier])


def amm_selection(stress=False, breaker=False):
    # amm_rate: 5-minute TWAP window (whitepaper section 5).
    return replace(selection(stress, breaker),
                   window_seconds=300)


def signed_at_eur_usd_110(twap_end, amm=False):
    # A distinct calm round whose EUR/USD median is 1.1001, so
    # the backstop cross beats the pool's booked centre.
    return signed(
        amm_selection() if amm else None,
        twap_end=twap_end,
        btc_eur_spot_prices={"coinbase": 81_820.0, "kraken": 81_800.0,
                             "bitstamp": 81_810.0},
        eur_usd_prices={"ecb": 1.1055, "kraken": 1.1000,
                        "bitstamp": 1.1001})


def make_router(terms=TERMS, out_mint=OUT_MINT, open_pool=True,
                in_currency="EUR", in_mint=AMOUNT,
                out_currency="USD"):
    pool = bound_amm.BoundAmm(
        "pool-eur-usd", "EUR", "USD", oracle_set_id=ORACLE_SET_ID,
        tier_pubkeys=TIER_PUBKEYS)
    if open_pool:
        result = pool.open(signed(amm_selection()), stress_fired=False,
                           breaker_active=False, now=NOW, **terms)
        assert result.applied, result.failures
    eng = engine.Engine()
    eng.open_vault("in-vault", currency=in_currency,
                   mint_cents=in_mint, user_pubkey=USER_KEY,
                   hp_pubkey=HP_KEY, oracle_set_id=ORACLE_SET_ID,
                   tier_pubkeys=TIER_PUBKEYS)
    minted = eng.mint("in-vault", signed(twap_end=NOW - 300),
                      stress_fired=False, breaker_active=False,
                      now=NOW)
    assert minted.applied, minted.failures
    eng.open_vault("out-vault", currency=out_currency,
                   mint_cents=out_mint, user_pubkey=USER_KEY,
                   hp_pubkey=HP_KEY, oracle_set_id=ORACLE_SET_ID,
                   tier_pubkeys=TIER_PUBKEYS)
    return router.Router(pool, eng)


def swap_kwargs(**overrides):
    kwargs = dict(
        input_vault_id="in-vault", output_vault_id="out-vault",
        redeem_round=signed(twap_end=NOW - 60),
        mint_round=signed(twap_end=NOW - 120),
        stress_fired=False, breaker_active=False, now=NOW)
    kwargs.update(overrides)
    return kwargs


class RouterTest(unittest.TestCase):
    def test_quote_both_routes_amm_wins_and_mutates_nothing(self):
        r = make_router()
        snapshot = copy.deepcopy(r.to_dict())
        quoted = r.quote(amm.BASE_TO_QUOTE, AMOUNT, **{
            k: v for k, v in swap_kwargs().items()
            if k not in ("stress_fired", "breaker_active", "now")})
        self.assertIsNone(quoted.amm_refusal)
        self.assertIsNone(quoted.backstop_refusal)
        # AMM 0.05% beats mint/redeem 0.20% at the same cross
        # (whitepaper section 4.2): the pool nets more.
        self.assertGreater(quoted.amm.net_out_cents, OUT_MINT)
        self.assertEqual(quoted.backstop.net_out_cents, OUT_MINT)
        self.assertEqual(quoted.chosen_route, router.ROUTE_AMM)
        self.assertEqual(quoted.net_out_cents,
                         quoted.amm.net_out_cents)
        # Backstop amounts recompute from the vault terms.
        backstop = quoted.backstop
        self.assertEqual(
            backstop.redeem_fee_sats,
            lifecycle.fee_sats(backstop.redeem_user_sats,
                               lifecycle.REDEEM_FEE_BPS))
        self.assertEqual(
            backstop.mint_collateral_sats_per_side,
            lifecycle.collateral_sats(backstop.mint_price_cents,
                                      OUT_MINT))
        self.assertEqual(
            backstop.leftover_sats,
            backstop.redeem_user_net_sats
            - backstop.mint_collateral_sats_per_side
            - backstop.mint_fee_sats)
        self.assertGreaterEqual(backstop.leftover_sats, 0)
        # A quote books and mutates nothing anywhere.
        self.assertEqual(r.to_dict(), snapshot)

    def test_amm_route_executes_vaults_and_rounds_untouched(self):
        r = make_router()
        engine_before = copy.deepcopy(r.engine.to_dict())
        result = r.swap(amm.BASE_TO_QUOTE, AMOUNT, **swap_kwargs())
        self.assertTrue(result.applied)
        self.assertEqual(result.route, router.ROUTE_AMM)
        self.assertEqual(result.entry["kind"], "amm_swap")
        self.assertEqual(result.entry["net_out_cents"],
                         result.quote.amm.net_out_cents)
        self.assertEqual(r.bound_amm.fee_balances["USD"],
                         result.quote.amm.fee_cents)
        # The backstop rounds were never presented or burned.
        self.assertEqual(r.engine.to_dict(), engine_before)
        self.assertEqual(r.engine.vault("in-vault")["status"],
                         "open")
        self.assertEqual(r.engine.supply_cents("EUR"), AMOUNT)

    def test_backstop_wins_when_cross_beats_pool_centre(self):
        r = make_router(out_mint=1_085_000)
        result = r.swap(
            amm.BASE_TO_QUOTE, AMOUNT,
            **swap_kwargs(
                redeem_round=signed_at_eur_usd_110(NOW - 60),
                mint_round=signed_at_eur_usd_110(NOW - 120)))
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)
        self.assertGreater(result.quote.backstop.net_out_cents,
                           result.quote.amm.net_out_cents)
        self.assertEqual(result.entry["kind"], "backstop_swap")
        self.assertEqual(result.entry["burned_cents"], AMOUNT)
        self.assertEqual(result.entry["issued_cents"], 1_085_000)
        self.assertEqual(r.engine.vault("in-vault")["status"],
                         "settled")
        self.assertEqual(r.engine.vault("out-vault")["status"],
                         "open")
        self.assertEqual(r.engine.supply_cents("EUR"), 0)
        self.assertEqual(r.engine.supply_cents("USD"), 1_085_000)
        self.assertEqual(
            r.engine.fees_sats,
            result.entry["redeem_fee_sats"]
            + result.entry["mint_fee_sats"]
            + lifecycle.fee_sats(
                r.engine.vault("in-vault")
                ["collateral_sats_per_side"],
                lifecycle.MINT_FEE_BPS))

    def test_amm_refusal_falls_back_to_backstop(self):
        r = make_router(terms=SMALL_TERMS)
        pool_before = copy.deepcopy(r.bound_amm.to_dict())
        result = r.swap(amm.BASE_TO_QUOTE, AMOUNT, **swap_kwargs())
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)
        self.assertIsNotNone(result.quote.amm_refusal)
        self.assertEqual(result.entry["amm_refusal"],
                         result.quote.amm_refusal)
        # The refused pool is completely unchanged.
        self.assertEqual(r.bound_amm.to_dict(), pool_before)
        self.assertEqual(r.engine.supply_cents("USD"), OUT_MINT)

    def test_amm_below_minimum_falls_back_to_backstop(self):
        r = make_router(out_mint=1_085_000)
        quoted = r.quote(
            amm.BASE_TO_QUOTE, AMOUNT, input_vault_id="in-vault",
            output_vault_id="out-vault",
            redeem_round=signed_at_eur_usd_110(NOW - 60),
            mint_round=signed_at_eur_usd_110(NOW - 120),
            min_amount_out_cents=1_082_000)
        self.assertLess(quoted.amm.net_out_cents, 1_082_000)
        self.assertEqual(quoted.chosen_route,
                         router.ROUTE_BACKSTOP)
        result = r.swap(
            amm.BASE_TO_QUOTE, AMOUNT,
            **swap_kwargs(
                redeem_round=signed_at_eur_usd_110(NOW - 60),
                mint_round=signed_at_eur_usd_110(NOW - 120),
                min_amount_out_cents=1_082_000))
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)

    def test_no_pool_backstop_still_executes(self):
        # Section 4.1: mint/redeem works for a pair with no
        # pool at all.
        r = make_router(open_pool=False)
        result = r.swap(amm.BASE_TO_QUOTE, AMOUNT, **swap_kwargs())
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)
        self.assertIn("not open", result.quote.amm_refusal)
        self.assertFalse(r.bound_amm.opened)

    def test_reverse_direction_backstop(self):
        r = make_router(terms=SMALL_TERMS, in_currency="USD",
                        in_mint=1_080_000, out_currency="EUR",
                        out_mint=990_000)
        result = r.swap(amm.QUOTE_TO_BASE, 1_080_000,
                        **swap_kwargs())
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)
        self.assertEqual(result.entry["input_currency"], "USD")
        self.assertEqual(result.entry["output_currency"], "EUR")
        self.assertEqual(r.engine.supply_cents("EUR"), 990_000)
        self.assertEqual(r.engine.supply_cents("USD"), 0)

    def test_mint_pause_rejection_atomic_then_retry_books(self):
        r = make_router(terms=SMALL_TERMS)
        snapshot = copy.deepcopy(r.to_dict())
        kwargs = swap_kwargs(
            redeem_round=signed(tier="stress", twap_end=NOW - 60),
            mint_round=signed(twap_end=NOW - 120),
            breaker_active=True)
        result = r.swap(amm.BASE_TO_QUOTE, AMOUNT, **kwargs)
        self.assertFalse(result.applied)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)
        self.assertTrue(any("paused" in f for f in result.failures),
                        result.failures)
        self.assertIsNone(result.journal_seq)
        # Nothing applied anywhere; exactly one recorded
        # rejection (the mint leg) was added to the engine
        # booking ledger, and the redeem was never presented.
        after = r.to_dict()
        self.assertEqual(after["bound_amm"], snapshot["bound_amm"])
        self.assertEqual(after["journal"], snapshot["journal"])
        self.assertEqual(after["engine"]["journal"],
                         snapshot["engine"]["journal"])
        added = after["engine"]["booking"]["entries"][
            len(snapshot["engine"]["booking"]["entries"]):]
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0]["purpose"], "mint")
        self.assertEqual(added[0]["outcome"], "rejected")
        self.assertEqual(result.booking_seq, added[0]["seq"])
        self.assertEqual(r.engine.vault("in-vault")["status"],
                         "open")
        self.assertEqual(r.engine.vault("out-vault")["status"],
                         "unminted")
        self.assertEqual(r.engine.supply_cents("EUR"), AMOUNT)
        # The rejection burned neither round: the same rounds
        # execute once the breaker clears.
        retry = r.swap(amm.BASE_TO_QUOTE, AMOUNT,
                       **swap_kwargs(
                           redeem_round=kwargs["redeem_round"],
                           mint_round=kwargs["mint_round"]))
        self.assertTrue(retry.applied, retry.failures)
        self.assertEqual(retry.route, router.ROUTE_BACKSTOP)

    def test_redeem_tier_rejection_atomic_mint_never_presented(self):
        r = make_router(terms=SMALL_TERMS)
        engine_journal_before = copy.deepcopy(r.engine.journal)
        result = r.swap(amm.BASE_TO_QUOTE, AMOUNT,
                        **swap_kwargs(breaker_active=True))
        self.assertFalse(result.applied)
        self.assertTrue(any("6-of-7" in f for f in result.failures),
                        result.failures)
        self.assertEqual(r.engine.journal, engine_journal_before)
        added = [e for e in r.engine.booking_ledger.entries
                 if e["kind"] == "booking"
                 and e["outcome"] == "rejected"]
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0]["purpose"], "settlement")
        self.assertEqual(r.engine.vault("out-vault")["status"],
                         "unminted")
        self.assertEqual(r.journal, [])

    def test_no_route_meets_minimum_raises_books_nothing(self):
        r = make_router()
        snapshot = copy.deepcopy(r.to_dict())
        with self.assertRaises(router.RouterError):
            r.swap(amm.BASE_TO_QUOTE, AMOUNT,
                   **swap_kwargs(min_amount_out_cents=2_000_000))
        self.assertEqual(r.to_dict(), snapshot)

    def test_backstop_precheck_refusals_book_nothing(self):
        # Amount is not the input vault's mint size.
        r = make_router(terms=SMALL_TERMS)
        snapshot = copy.deepcopy(r.to_dict())
        with self.assertRaises(router.RouterError) as ctx:
            r.swap(amm.BASE_TO_QUOTE, AMOUNT - 1, **swap_kwargs())
        self.assertIn("whole vaults only", str(ctx.exception))
        self.assertEqual(r.to_dict(), snapshot)
        # Output mint too large for the redeem proceeds.
        r = make_router(terms=SMALL_TERMS, out_mint=1_090_000)
        snapshot = copy.deepcopy(r.to_dict())
        with self.assertRaises(router.RouterError) as ctx:
            r.swap(amm.BASE_TO_QUOTE, AMOUNT, **swap_kwargs())
        self.assertIn("cannot fund", str(ctx.exception))
        self.assertEqual(r.to_dict(), snapshot)
        # The same round presented for both legs.
        r = make_router(terms=SMALL_TERMS)
        snapshot = copy.deepcopy(r.to_dict())
        same = signed(twap_end=NOW - 60)
        with self.assertRaises(router.RouterError) as ctx:
            r.swap(amm.BASE_TO_QUOTE, AMOUNT,
                   **swap_kwargs(redeem_round=same, mint_round=same))
        self.assertIn("distinct rounds", str(ctx.exception))
        self.assertEqual(r.to_dict(), snapshot)

    def exercised(self):
        # AMM route first (vaults untouched), then a backstop
        # route that beats the pool centre, then direct
        # subsystem activity after the routed swaps.
        r = make_router(out_mint=1_085_000)
        first = r.swap(amm.BASE_TO_QUOTE, AMOUNT, **swap_kwargs())
        assert first.applied and first.route == router.ROUTE_AMM
        second = r.swap(
            amm.BASE_TO_QUOTE, AMOUNT,
            **swap_kwargs(
                redeem_round=signed_at_eur_usd_110(NOW - 60),
                mint_round=signed_at_eur_usd_110(NOW - 120)))
        assert second.applied \
            and second.route == router.ROUTE_BACKSTOP
        recentred = r.bound_amm.recentre(
            signed_at_eur_usd_110(NOW - 180, amm=True), stress_fired=False,
            breaker_active=False, now=NOW)
        assert recentred.applied, recentred.failures
        checked = r.engine.roll_check(
            "out-vault", signed(twap_end=NOW - 240),
            stress_fired=False, breaker_active=False, now=NOW)
        assert checked.applied, checked.failures
        return r

    def test_round_trip(self):
        r = self.exercised()
        loaded = router.Router.from_dict(copy.deepcopy(r.to_dict()))
        self.assertEqual(loaded.to_dict(), r.to_dict())
        self.assertEqual(len(loaded.journal), 2)
        # A recorded rejection with no routed swap round-trips.
        r = make_router(terms=SMALL_TERMS)
        refused = r.swap(
            amm.BASE_TO_QUOTE, AMOUNT,
            **swap_kwargs(
                redeem_round=signed(tier="stress",
                                    twap_end=NOW - 60),
                breaker_active=True))
        assert not refused.applied
        loaded = router.Router.from_dict(copy.deepcopy(r.to_dict()))
        self.assertEqual(loaded.to_dict(), r.to_dict())
        self.assertEqual(loaded.journal, [])

    def rechain(self, data):
        prev = router.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = router._entry_hash(entry)
            prev = entry["entry_hash"]
        return data

    def test_forged_amounts_fail_load_even_rechained(self):
        for index, field in ((0, "net_out_cents"),
                             (0, "amm_fee_cents"),
                             (0, "amm_gross_out_cents"),
                             (1, "leftover_sats"),
                             (1, "redeem_user_net_sats"),
                             (1, "issued_cents")):
            data = copy.deepcopy(self.exercised().to_dict())
            data["journal"][index][field] += 1
            with self.assertRaises(router.RouterError,
                                   msg=f"{index} {field}"):
                router.Router.from_dict(self.rechain(data))

    def test_forged_route_and_refusal_fail_load_even_rechained(self):
        # Claim the AMM swap's backstop route was refused.
        data = copy.deepcopy(self.exercised().to_dict())
        data["journal"][0]["backstop_net_out_cents"] = None
        data["journal"][0]["backstop_refusal"] = "forged refusal"
        with self.assertRaises(router.RouterError):
            router.Router.from_dict(self.rechain(data))
        # Claim the backstop swap consumed other engine entries.
        data = copy.deepcopy(self.exercised().to_dict())
        data["journal"][1]["redeem_journal_seq"] += 1
        data["journal"][1]["mint_journal_seq"] += 1
        with self.assertRaises(router.RouterError):
            router.Router.from_dict(self.rechain(data))
        # Tamper with a recorded round: the recomputed quote
        # no longer matches the stored amounts.
        data = copy.deepcopy(self.exercised().to_dict())
        data["journal"][1]["mint_round"]["btc_usd_twap_cents"] += 1
        with self.assertRaises(router.RouterError):
            router.Router.from_dict(self.rechain(data))


    def test_breaker_pauses_amm_until_stress_recentre(self):
        # DECISIONS.md section 10: during a breaker on a
        # calm-booked centre the AMM leg quotes as the
        # recorded pause refusal, the backstop is chosen,
        # and its mint leg's breaker rejection is returned
        # -- never a silent fall back to the paused pool.
        r = make_router()
        stress_round = lambda offset: signed(
            selection(stress=True, breaker=True), tier="stress",
            twap_end=NOW - offset)
        quoted = r.quote(
            amm.BASE_TO_QUOTE, AMOUNT,
            input_vault_id="in-vault",
            output_vault_id="out-vault",
            redeem_round=stress_round(60),
            mint_round=stress_round(120),
            now=NOW, breaker_active=True)
        self.assertIsNone(quoted.amm)
        self.assertIn("paused during the circuit breaker",
                      quoted.amm_refusal)
        self.assertEqual(quoted.chosen_route,
                         router.ROUTE_BACKSTOP)
        result = r.swap(
            amm.BASE_TO_QUOTE, AMOUNT,
            **swap_kwargs(redeem_round=stress_round(60),
                          mint_round=stress_round(120),
                          stress_fired=True, breaker_active=True))
        self.assertFalse(result.applied)
        self.assertEqual(result.rejected_leg, "mint")
        # A stress-tier re-centring booked during the
        # breaker resumes the pool route.
        recentred = r.bound_amm.recentre(
            signed(amm_selection(stress=True, breaker=True),
                   tier="stress", twap_end=NOW - 30),
            stress_fired=True, breaker_active=True, now=NOW)
        self.assertTrue(recentred.applied, recentred.failures)
        resumed = r.swap(
            amm.BASE_TO_QUOTE, AMOUNT,
            **swap_kwargs(redeem_round=stress_round(180),
                          mint_round=stress_round(240),
                          stress_fired=True, breaker_active=True))
        self.assertTrue(resumed.applied, resumed.failures)
        self.assertEqual(resumed.route, router.ROUTE_AMM)
        self.assertTrue(resumed.entry["breaker_active"])
        loaded = router.Router.from_dict(
            copy.deepcopy(r.to_dict()))
        self.assertEqual(loaded.to_dict(), r.to_dict())


if __name__ == "__main__":
    unittest.main()
