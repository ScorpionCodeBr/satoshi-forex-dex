# Offline tests for the SFD Phase 2 router composition
# (composed.py + router.py hooks): a swap through the
# composed keeper quotes the backstop net of the input
# vault's stability settlement, routes both backstop fees
# through the insurance keeper, settles the payable and
# tracks the output vault open, while the AMM route and
# its pool fee stay untouched, and every subsystem reloads
# strictly.
#
# Rounds are built and signed exactly as in test_router.py /
# test_composed.py (attestation_v2.build_round_v2 +
# oracle.sign_round under the tier keys): no signing
# shortcut bypasses validation. A calm selection attests
# exactly the price named.

import copy
import datetime
import sys
from dataclasses import replace
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import amm  # noqa: E402
import attestation_v2  # noqa: E402
import autoroll  # noqa: E402
import bound_amm  # noqa: E402
import composed  # noqa: E402
import engine  # noqa: E402
import insurance  # noqa: E402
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
TRIGGER = 63_000 * USD  # exactly -30% of BASE
DAY = 86_400
RATE = 500  # explicit caller rate, inside [100, 800]
EUR_CENTS = 46_296_296   # 500,000 / 1.08 EUR, floored (test_amm.py)
USD_CENTS = 50_000_000   # 500,000 USD
TERMS = dict(cl_base_cents=EUR_CENTS, cl_quote_cents=USD_CENTS,
             cl_range_bps=10, ss_base_cents=EUR_CENTS,
             ss_quote_cents=USD_CENTS, ss_amplification=100)
SMALL_TERMS = dict(cl_base_cents=925, cl_quote_cents=1_000,
                   cl_range_bps=10, ss_base_cents=925,
                   ss_quote_cents=1_000, ss_amplification=100)
AMOUNT = 1_000_000       # 10,000.00 SATEUR, the input vault size
OUT_MINT = 1_070_000     # 10,700.00 SATUSD output vault size
SWAP_AT = NOW + 30 * DAY


def signed(price_cents=BASE, tier="normal", twap_end=NOW, now=NOW,
           ecb_date="2026-12-10", amm=False):
    """A calm signed round attesting exactly price_cents."""
    selection = stress_twap.select_attested_price(
        price_cents, price_cents, price_cents, None, price_cents)
    if amm:  # amm_rate: 5-minute TWAP (whitepaper s.5)
        selection = replace(selection, window_seconds=300)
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
        ecb_date=ecb_date, threshold_tier=tier,
        oracle_set_id=ORACLE_SET_ID, now=now)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS[tier])


def signed_at(epoch, price_cents=BASE, tier="normal", offset=60):
    """A calm signed round fresh at a future epoch."""
    ecb_date = datetime.datetime.fromtimestamp(
        epoch, datetime.timezone.utc).date().isoformat()
    return signed(price_cents, tier=tier,
                  twap_end=epoch - offset, now=epoch,
                  ecb_date=ecb_date)


def stability(collateral, rate_bps, elapsed):
    return collateral * rate_bps * elapsed // (10_000 * 365 * DAY)


def open_vault(keeper, vault_id, currency, mint_cents):
    keeper.engine.open_vault(
        vault_id, currency=currency, mint_cents=mint_cents,
        user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
        oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)


def make_keeper(terms=SMALL_TERMS, out_mint=OUT_MINT,
                open_pool=True):
    pool = bound_amm.BoundAmm(
        "pool-eur-usd", "EUR", "USD",
        oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)
    keeper = composed.ComposedKeeper(engine.Engine(), pool)
    if open_pool:
        opened = keeper.open_pool(
            signed(amm=True), stress_fired=False, breaker_active=False,
            now=NOW, **terms)
        assert opened.applied, opened.failures
    open_vault(keeper, "in-vault", "EUR", AMOUNT)
    minted = keeper.mint(
        "in-vault", signed(twap_end=NOW - 300),
        stress_fired=False, breaker_active=False, now=NOW)
    assert minted.applied, minted.failures
    open_vault(keeper, "out-vault", "USD", out_mint)
    return keeper, minted


def swap_kwargs(now=SWAP_AT, **overrides):
    kwargs = dict(
        input_vault_id="in-vault", output_vault_id="out-vault",
        redeem_round=signed_at(now, offset=60),
        mint_round=signed_at(now, offset=120),
        stress_fired=False, breaker_active=False, now=now,
        rate_bps=RATE)
    kwargs.update(overrides)
    return kwargs


def quote_kwargs(now=SWAP_AT, **overrides):
    kwargs = swap_kwargs(now, **overrides)
    for field in ("stress_fired", "breaker_active"):
        del kwargs[field]
    return kwargs


class ComposedRouterTest(unittest.TestCase):
    def test_backstop_routes_fees_settles_stability_exact(self):
        keeper, minted = make_keeper()
        coll_in = minted.engine_entry["collateral_sats_per_side"]
        in_mint_fee = minted.engine_entry["mint_fee_sats"]
        payable = stability(coll_in, RATE, 30 * DAY)
        self.assertGreater(payable, 0)
        self.assertEqual(keeper.fund_sats("EUR"), in_mint_fee // 2)

        # The quote prices the payable after accruing to now
        # and mutates, accrues and journals nothing.
        snapshot = copy.deepcopy(keeper.to_dict())
        quoted = keeper.quote_swap(
            amm.BASE_TO_QUOTE, AMOUNT, **quote_kwargs())
        self.assertEqual(keeper.to_dict(), snapshot)
        self.assertIsNotNone(quoted.amm_refusal)
        backstop = quoted.backstop
        self.assertEqual(quoted.chosen_route,
                         router.ROUTE_BACKSTOP)
        self.assertEqual(backstop.stability.payable_sats, payable)
        self.assertEqual(backstop.stability.paid_sats, payable)
        self.assertEqual(
            backstop.stability.user_net_after_stability_sats,
            backstop.redeem_user_net_sats - payable)
        self.assertEqual(
            backstop.leftover_sats,
            backstop.stability.user_net_after_stability_sats
            - backstop.mint_collateral_sats_per_side
            - backstop.mint_fee_sats)
        self.assertGreaterEqual(backstop.leftover_sats, 0)
        # Without the stability settlement the leftover
        # would be exactly the payable larger.
        self.assertEqual(
            backstop.redeem_user_net_sats
            - backstop.mint_collateral_sats_per_side
            - backstop.mint_fee_sats,
            backstop.leftover_sats + payable)

        result = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                             **swap_kwargs())
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)
        entry = result.entry
        self.assertEqual(entry["stability_payable_sats"], payable)
        self.assertEqual(entry["stability_paid_sats"], payable)
        self.assertEqual(entry["leftover_sats"],
                         backstop.leftover_sats)
        self.assertEqual(entry["rate_bps"], RATE)
        self.assertEqual(entry["now"], SWAP_AT)
        # Both fees routed floor-50%, stability split floor
        # 20% fund / remainder HP-claimable, per currency.
        self.assertEqual(
            keeper.fund_sats("EUR"),
            in_mint_fee // 2 + entry["redeem_fee_sats"] // 2
            + payable // 5)
        self.assertEqual(keeper.hp_claimable_sats("EUR"),
                         payable - payable // 5)
        self.assertEqual(keeper.fund_sats("USD"),
                         entry["mint_fee_sats"] // 2)
        self.assertEqual(
            [e["kind"] for e in keeper.insurance_journal],
            ["mint_fee", "accrual", "redeem", "mint_fee"])
        redeem_entry = keeper.insurance_journal[2]
        self.assertEqual(redeem_entry["stability_paid_sats"],
                         payable)
        self.assertEqual(
            redeem_entry["user_net_after_stability_sats"],
            backstop.stability.user_net_after_stability_sats)
        # Input settled, output tracked open for later use.
        self.assertEqual(keeper.stability("in-vault")["status"],
                         "settled")
        out_state = keeper.stability("out-vault")
        self.assertEqual(out_state["status"], "open")
        self.assertEqual(out_state["checkpoint"], SWAP_AT)
        self.assertEqual(out_state["payable_sats"], 0)
        self.assertEqual(keeper.engine.supply_cents("EUR"), 0)
        self.assertEqual(keeper.engine.supply_cents("USD"),
                         OUT_MINT)
        swap_entry = keeper.journal[-1]
        self.assertEqual(swap_entry["kind"], "swap")
        self.assertEqual(swap_entry["route"], "mint_redeem")
        self.assertEqual(swap_entry["leftover_sats"],
                         backstop.leftover_sats)

        # Reload strictly, then redeem the output vault
        # through the loaded keeper: its own stability
        # accrues from the swap and settles.
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertIs(loaded.engine, loaded._router.engine)
        redeem_at = SWAP_AT + 7 * DAY
        out_coll = out_state["collateral_sats_per_side"]
        redeemed = loaded.redeem(
            "out-vault", signed_at(redeem_at),
            stress_fired=False, breaker_active=False,
            now=redeem_at, rate_bps=RATE)
        self.assertTrue(redeemed.applied, redeemed.failures)
        self.assertEqual(
            redeemed.entry["stability_paid_sats"],
            stability(out_coll, RATE, 7 * DAY))
        reloaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(loaded.to_dict()))
        self.assertEqual(reloaded.to_dict(), loaded.to_dict())

    def test_amm_wins_routes_nothing_to_insurance(self):
        keeper, minted = make_keeper(terms=TERMS)
        insurance_before = keeper.insurance_journal
        quoted = keeper.quote_swap(
            amm.BASE_TO_QUOTE, AMOUNT, **quote_kwargs())
        self.assertEqual(quoted.chosen_route, router.ROUTE_AMM)
        self.assertGreater(quoted.amm.net_out_cents, OUT_MINT)
        # The backstop was still priced net of stability.
        self.assertIsNotNone(quoted.backstop_stability)
        result = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                             **swap_kwargs())
        self.assertTrue(result.applied)
        self.assertEqual(result.route, router.ROUTE_AMM)
        # Nothing accrued, routed or settled; the AMM fee
        # stays in the pool.
        self.assertEqual(keeper.insurance_journal,
                         insurance_before)
        self.assertEqual(keeper.payable_sats("in-vault"), 0)
        self.assertEqual(
            keeper.stability("in-vault")["checkpoint"], NOW)
        self.assertEqual(keeper.stability("in-vault")["status"],
                         "open")
        self.assertIsNone(keeper.stability("out-vault"))
        self.assertEqual(keeper.pool_fee_balances()["USD"],
                         quoted.amm.fee_cents)
        self.assertEqual(keeper.fund_sats("USD"), 0)
        self.assertEqual(keeper.journal[-1]["route"], "amm")
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_stability_unfundable_amm_fallback_and_no_route(self):
        # Output size 1,075,000 is fundable from the plain
        # proceeds but not after settling 30 days of
        # stability at the explicit rate.
        keeper, _ = make_keeper(terms=TERMS, out_mint=1_075_000)
        quoted = keeper.quote_swap(
            amm.BASE_TO_QUOTE, AMOUNT, **quote_kwargs())
        self.assertIsNone(quoted.backstop)
        self.assertIn("after settling the stability payable",
                      quoted.backstop_refusal)
        self.assertEqual(quoted.chosen_route, router.ROUTE_AMM)
        result = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                             **swap_kwargs())
        self.assertTrue(result.applied)
        self.assertEqual(result.route, router.ROUTE_AMM)
        self.assertEqual(
            [e["kind"] for e in keeper.insurance_journal],
            ["mint_fee"])
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

        # With no AMM route either, the swap raises and
        # changes, accrues and journals nothing.
        keeper, _ = make_keeper(out_mint=1_075_000)
        snapshot = copy.deepcopy(keeper.to_dict())
        with self.assertRaises(composed.ComposedError) as ctx:
            keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                        **swap_kwargs())
        self.assertIn("after settling the stability payable",
                      str(ctx.exception))
        self.assertEqual(keeper.to_dict(), snapshot)

    def test_mint_leg_refusal_atomic_then_retry(self):
        keeper, _ = make_keeper()
        kwargs = swap_kwargs(
            redeem_round=signed_at(SWAP_AT, tier="stress",
                                   offset=60),
            breaker_active=True)
        result = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT, **kwargs)
        self.assertFalse(result.applied)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)
        self.assertEqual(result.rejected_leg, "mint")
        self.assertTrue(any("paused" in f for f in result.failures),
                        result.failures)
        # Input open and unburned, nothing accrued or routed,
        # output unminted and untracked, no router entry; the
        # refusal is recorded in the composed journal.
        self.assertEqual(keeper.engine.vault("in-vault")["status"],
                         "open")
        self.assertEqual(keeper.payable_sats("in-vault"), 0)
        self.assertEqual(
            keeper.stability("in-vault")["checkpoint"], NOW)
        self.assertEqual(
            [e["kind"] for e in keeper.insurance_journal],
            ["mint_fee"])
        self.assertIsNone(keeper.stability("out-vault"))
        self.assertEqual(keeper.router_journal, [])
        self.assertEqual(keeper.journal[-1]["kind"], "swap")
        self.assertEqual(keeper.journal[-1]["rejected_leg"],
                         "mint")
        self.assertFalse(keeper.journal[-1]["applied"])
        # No silent fallback: the pool was never swapped.
        self.assertEqual(
            [e["kind"] for e in keeper.bound_journal],
            ["genesis"])
        # The same rounds execute once the breaker clears.
        retry = keeper.swap(
            amm.BASE_TO_QUOTE, AMOUNT,
            **swap_kwargs(redeem_round=kwargs["redeem_round"],
                          mint_round=kwargs["mint_round"]))
        self.assertTrue(retry.applied, retry.failures)
        self.assertEqual(retry.route, router.ROUTE_BACKSTOP)
        self.assertEqual(
            [e["kind"] for e in keeper.insurance_journal],
            ["mint_fee", "accrual", "redeem", "mint_fee"])
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_redeem_leg_refusal_accrual_stands_then_retry(self):
        keeper, minted = make_keeper()
        coll_in = minted.engine_entry["collateral_sats_per_side"]
        result = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                             **swap_kwargs(breaker_active=True))
        self.assertFalse(result.applied)
        self.assertEqual(result.rejected_leg, "redeem")
        self.assertTrue(any("6-of-7" in f for f in result.failures),
                        result.failures)
        # The accrual to now stands; nothing settled, routed
        # or minted, and the mint leg was never presented.
        payable = stability(coll_in, RATE, 30 * DAY)
        self.assertEqual(keeper.payable_sats("in-vault"), payable)
        self.assertEqual(
            keeper.stability("in-vault")["checkpoint"], SWAP_AT)
        self.assertEqual(
            [e["kind"] for e in keeper.insurance_journal],
            ["mint_fee", "accrual"])
        self.assertEqual(keeper.engine.vault("out-vault")["status"],
                         "unminted")
        self.assertIsNone(keeper.stability("out-vault"))
        self.assertEqual(keeper.router_journal, [])
        self.assertEqual(keeper.journal[-1]["rejected_leg"],
                         "redeem")
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.payable_sats("in-vault"), payable)
        # Retry at the same now once the breaker clears: no
        # further accrual, the standing payable settles.
        retry = loaded.swap(amm.BASE_TO_QUOTE, AMOUNT,
                            **swap_kwargs())
        self.assertTrue(retry.applied, retry.failures)
        self.assertEqual(retry.entry["stability_paid_sats"],
                         payable)
        reloaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(loaded.to_dict()))
        self.assertEqual(reloaded.to_dict(), loaded.to_dict())

    def test_caller_errors_raise_changing_nothing(self):
        keeper, _ = make_keeper()
        snapshot = copy.deepcopy(keeper.to_dict())
        for overrides in (dict(rate_bps=900), dict(rate_bps=99),
                          dict(rate_bps="500"),
                          dict(now=NOW - 1),
                          dict(input_vault_id="out-vault"),
                          dict(input_vault_id="ghost"),
                          dict(stress_fired="yes")):
            with self.assertRaises(composed.ComposedError,
                                   msg=str(overrides)):
                keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                            **swap_kwargs(**overrides))
            self.assertEqual(keeper.to_dict(), snapshot)
        with self.assertRaises(composed.ComposedError):
            keeper.quote_swap(amm.BASE_TO_QUOTE, AMOUNT,
                              **quote_kwargs(rate_bps=900))
        self.assertEqual(keeper.to_dict(), snapshot)
        # Without a composed pool there is no router, and the
        # serialized shape carries no router state.
        plain = composed.ComposedKeeper(engine.Engine())
        self.assertNotIn("router", plain.to_dict())
        self.assertIsNone(plain.router_journal)
        with self.assertRaises(composed.ComposedError):
            plain.swap(amm.BASE_TO_QUOTE, AMOUNT, **swap_kwargs())
        with self.assertRaises(composed.ComposedError):
            plain.open_pool(signed(amm=True), stress_fired=False,
                            breaker_active=False, now=NOW, **TERMS)
        # A pre-opened pool cannot be composed mid-life.
        pool = bound_amm.BoundAmm(
            "pool-eur-usd", "EUR", "USD",
            oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)
        opened = pool.open(signed(amm=True), stress_fired=False,
                           breaker_active=False, now=NOW, **TERMS)
        self.assertTrue(opened.applied)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper(engine.Engine(), pool)

    def test_output_vault_watch_step_after_backstop(self):
        keeper, _ = make_keeper()
        result = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                             **swap_kwargs())
        self.assertTrue(result.applied, result.failures)
        keeper.watch("out-vault")
        flag_at = SWAP_AT + 3 * DAY
        flagged = keeper.step(
            "out-vault", signed_at(flag_at, TRIGGER),
            stress_fired=False, breaker_active=False, now=flag_at,
            rate_bps=RATE)
        self.assertEqual(flagged.action,
                         autoroll.ACTION_DUE_FLAGGED)
        roll_at = SWAP_AT + 4 * DAY
        rolled = keeper.step(
            "out-vault", signed_at(roll_at, TRIGGER),
            stress_fired=False, breaker_active=False, now=roll_at,
            rate_bps=RATE)
        self.assertEqual(rolled.action, autoroll.ACTION_ROLLED)
        out_coll = keeper.stability("out-vault")[
            "collateral_sats_per_side"]
        self.assertEqual(
            keeper.payable_sats("out-vault#r1"),
            stability(out_coll, RATE, 4 * DAY))
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_reverse_direction_backstop_currency_isolation(self):
        pool = bound_amm.BoundAmm(
            "pool-eur-usd", "EUR", "USD",
            oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)
        keeper = composed.ComposedKeeper(engine.Engine(), pool)
        opened = keeper.open_pool(
            signed(amm=True), stress_fired=False, breaker_active=False,
            now=NOW, **SMALL_TERMS)
        self.assertTrue(opened.applied, opened.failures)
        open_vault(keeper, "usd-in", "USD", 1_080_000)
        minted = keeper.mint(
            "usd-in", signed(twap_end=NOW - 300),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(minted.applied, minted.failures)
        open_vault(keeper, "eur-out", "EUR", 990_000)
        result = keeper.swap(
            amm.QUOTE_TO_BASE, 1_080_000,
            input_vault_id="usd-in", output_vault_id="eur-out",
            redeem_round=signed_at(SWAP_AT, offset=60),
            mint_round=signed_at(SWAP_AT, offset=120),
            stress_fired=False, breaker_active=False, now=SWAP_AT,
            rate_bps=RATE)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)
        coll_in = minted.engine_entry["collateral_sats_per_side"]
        payable = stability(coll_in, RATE, 30 * DAY)
        self.assertEqual(result.entry["stability_paid_sats"],
                         payable)
        self.assertEqual(
            keeper.fund_sats("USD"),
            minted.engine_entry["mint_fee_sats"] // 2
            + result.entry["redeem_fee_sats"] // 2 + payable // 5)
        self.assertEqual(keeper.fund_sats("EUR"),
                         result.entry["mint_fee_sats"] // 2)
        self.assertEqual(keeper.stability("eur-out")["status"],
                         "open")
        self.assertEqual(keeper.engine.supply_cents("EUR"),
                         990_000)
        self.assertEqual(keeper.engine.supply_cents("USD"), 0)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_watched_input_exits_via_backstop_watch_stranded(self):
        keeper, _ = make_keeper()
        keeper.watch("in-vault")
        result = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                             **swap_kwargs())
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(keeper.stability("in-vault")["status"],
                         "settled")
        with self.assertRaises(composed.ComposedError):
            keeper.step(
                "in-vault", signed_at(SWAP_AT + DAY),
                stress_fired=False, breaker_active=False,
                now=SWAP_AT + DAY, rate_bps=RATE)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_pool_open_refusal_recentre_and_unopened_backstop(self):
        keeper, _ = make_keeper(open_pool=False)
        self.assertFalse(keeper.pool_opened)
        # Unopened pool: AMM refuses, backstop executes
        # (section 4.1).
        result = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                             **swap_kwargs())
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)
        self.assertIn("not open", result.quote.amm_refusal)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

        keeper, _ = make_keeper(open_pool=False)
        refused = keeper.open_pool(
            signed(amm=True, twap_end=NOW - 60), stress_fired=False,
            breaker_active=True, now=NOW, **TERMS)
        self.assertFalse(refused.applied)
        self.assertFalse(keeper.pool_opened)
        opened = keeper.open_pool(
            signed(amm=True), stress_fired=False, breaker_active=False,
            now=NOW, **TERMS)
        self.assertTrue(opened.applied, opened.failures)
        # Past the 30-minute minimum interval: a flat
        # re-centring inside it is refused by partial
        # cadence enforcement (DECISIONS.md section 15).
        recentred = keeper.recentre_pool(
            signed(amm=True, twap_end=NOW + 1740, now=NOW + 1800),
            stress_fired=False, breaker_active=False,
            now=NOW + 1800)
        self.assertTrue(recentred.applied, recentred.failures)
        self.assertEqual(
            [e["kind"] for e in keeper.journal],
            ["mint", "pool_open", "pool_open", "pool_recentre"])
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertTrue(loaded.pool_opened)

    @staticmethod
    def rechain(journal, module):
        prev = module.GENESIS_PREV_HASH
        for entry in journal:
            entry["prev_hash"] = prev
            entry["entry_hash"] = module._entry_hash(entry)
            prev = entry["entry_hash"]

    def test_forgery_fails_load_even_rechained(self):
        keeper, _ = make_keeper()
        result = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                             **swap_kwargs())
        assert result.applied
        swap_index = len(keeper.journal) - 1
        self.assertEqual(keeper.journal[swap_index]["kind"],
                         "swap")
        for field, value in (
                ("leftover_sats",
                 keeper.journal[swap_index]["leftover_sats"] + 1),
                ("rate_bps", 800),
                ("route", "amm"),
                ("stability_paid_sats",
                 keeper.journal[swap_index]
                 ["stability_paid_sats"] + 1),
                ("stability_payable_sats",
                 keeper.journal[swap_index]
                 ["stability_payable_sats"] + 1),
                ("net_out_cents",
                 keeper.journal[swap_index]["net_out_cents"] + 1),
                ("now", SWAP_AT + DAY),
                ("rejected_leg", "mint")):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][swap_index][field] = value
            self.rechain(data["journal"], composed)
            with self.assertRaises(composed.ComposedError,
                                   msg=f"composed {field}"):
                composed.ComposedKeeper.from_dict(data)
        # Router journal forgery.
        data = copy.deepcopy(keeper.to_dict())
        data["router"]["journal"][0]["leftover_sats"] += 1
        self.rechain(data["router"]["journal"], router)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        data = copy.deepcopy(keeper.to_dict())
        data["router"]["journal"][0]["rate_bps"] = 800
        self.rechain(data["router"]["journal"], router)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # Insurance settlement forgery.
        data = copy.deepcopy(keeper.to_dict())
        data["insurance"]["journal"][2][
            "stability_paid_sats"] += 1
        self.rechain(data["insurance"]["journal"], insurance)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # Bound genesis terms forgery.
        data = copy.deepcopy(keeper.to_dict())
        data["router"]["bound_amm"]["journal"][0][
            "cl_range_bps"] += 1
        self.rechain(data["router"]["bound_amm"]["journal"],
                     bound_amm)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # Dropping the composed swap entry breaks tiling.
        data = copy.deepcopy(keeper.to_dict())
        del data["journal"][swap_index]
        self.rechain(data["journal"], composed)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_bypass_transitions_fail_load(self):
        # Swapping the retained pool reference directly.
        keeper, _ = make_keeper(terms=TERMS)
        priced = keeper._router.bound_amm.swap(
            amm.BASE_TO_QUOTE, AMOUNT)
        self.assertGreater(priced.net_out_cents, 0)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))
        # Opening the retained pool reference directly.
        pool = bound_amm.BoundAmm(
            "pool-eur-usd", "EUR", "USD",
            oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)
        keeper = composed.ComposedKeeper(engine.Engine(), pool)
        opened = pool.open(signed(amm=True), stress_fired=False,
                           breaker_active=False, now=NOW, **TERMS)
        self.assertTrue(opened.applied)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))
        # Minting the output vault through the engine
        # directly, bypassing insurance tracking.
        keeper, _ = make_keeper()
        bypassed = keeper.engine.mint(
            "out-vault", signed(twap_end=NOW - 120),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(bypassed.applied)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))


if __name__ == "__main__":
    unittest.main()
