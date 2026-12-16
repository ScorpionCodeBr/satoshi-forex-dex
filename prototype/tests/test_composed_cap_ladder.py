# Offline tests for the opt-in supply-cap ladder wiring
# into the composed mint path (composed.py + cap_ladder.py,
# ROADMAP.md Phases 3-4): a handed-in clean-start ladder
# gates mint and the backstop mint leg of a swap on
# caller-supplied USD-equivalent figures, the cap facts
# are journaled and re-judged on replay against the
# ladder journal the composed journal tiles, and without
# a ladder every shape is exactly the legacy one.
#
# Expected values are hand-computed literals: tier caps
# are US$ 100,000 / 1,000,000 / 10,000,000 in cents and
# the clean period is 182.5 days = 15,768,000 seconds.
# Rounds are built and signed exactly as in
# test_composed.py / test_composed_router.py.

import copy
import datetime
import hashlib
import json
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import amm  # noqa: E402
import attestation_v2  # noqa: E402
import bound_amm  # noqa: E402
import cap_ladder  # noqa: E402
import composed  # noqa: E402
import engine  # noqa: E402
import forwards  # noqa: E402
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

BASE = 90_000 * 100
DAY = 86_400
RATE = 500
CAP0 = 10_000_000            # US$ 100,000 in cents
CAP1 = 100_000_000           # US$ 1,000,000 in cents
PERIOD = 15_768_000          # 182.5 * 86,400, by hand
SMALL_TERMS = dict(cl_base_cents=925, cl_quote_cents=1_000,
                   cl_range_bps=10, ss_base_cents=925,
                   ss_quote_cents=1_000, ss_amplification=100)
AMOUNT = 1_000_000           # 10,000.00 SATEUR input vault
OUT_MINT = 1_070_000         # 10,700.00 SATUSD output vault
SWAP_AT = NOW + 30 * DAY


def signed(price_cents=BASE, tier="normal", twap_end=NOW, now=NOW,
           ecb_date="2026-12-10", amm_rate=False):
    selection = stress_twap.select_attested_price(
        price_cents, price_cents, price_cents, None, price_cents)
    if amm_rate:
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


def signed_at(epoch, offset=60):
    ecb_date = datetime.datetime.fromtimestamp(
        epoch, datetime.timezone.utc).date().isoformat()
    return signed(twap_end=epoch - offset, now=epoch,
                  ecb_date=ecb_date)


def open_vault(keeper, vault_id, currency, mint_cents=10_000):
    keeper.engine.open_vault(
        vault_id, currency=currency, mint_cents=mint_cents,
        user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
        oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)


def make_keeper(with_ladder=True):
    ladder = cap_ladder.CapLadder(NOW) if with_ladder else None
    return composed.ComposedKeeper(engine.Engine(),
                                   cap_ladder=ladder)


def mint(keeper, vault_id="vault-1", supply=0, mint_usd=10_000):
    return keeper.mint(
        vault_id, signed(twap_end=NOW - 300),
        stress_fired=False, breaker_active=False, now=NOW,
        current_supply_usd_cents=supply,
        mint_usd_cents=mint_usd)


def rechain(journal):
    """Recompute seq/prev_hash/entry_hash over a (possibly
    forged) composed journal, so replay must catch the
    forgery by re-judging the cap facts, not the chain."""
    out = []
    prev = "0" * 64
    for seq, raw in enumerate(journal):
        entry = {k: v for k, v in raw.items()
                 if k not in ("seq", "prev_hash", "entry_hash")}
        entry["seq"] = seq
        entry["prev_hash"] = prev
        body = json.dumps(entry, sort_keys=True,
                          separators=(",", ":")).encode()
        entry["entry_hash"] = hashlib.sha256(
            b"sfd-composed-v1\n" + body).hexdigest()
        prev = entry["entry_hash"]
        out.append(entry)
    return out


class ComposedCapLadderTest(unittest.TestCase):
    def assert_refuses_unchanged(self, keeper, fn):
        snapshot = copy.deepcopy(keeper.to_dict())
        with self.assertRaises(composed.ComposedError):
            fn()
        self.assertEqual(keeper.to_dict(), snapshot)

    def test_mint_under_cap_journals_facts_and_reloads(self):
        keeper = make_keeper()
        open_vault(keeper, "vault-1", "USD")
        result = mint(keeper, supply=1_000_000,
                      mint_usd=2_000_000)
        self.assertTrue(result.applied, result.failures)
        entry = keeper.journal[-1]
        self.assertEqual(entry["kind"], "mint")
        self.assertEqual(entry["cap_currency"], "USD")
        self.assertEqual(entry["cap_tier"], 0)
        self.assertEqual(entry["cap_usd_cents"], CAP0)
        self.assertEqual(entry["cap_supply_usd_cents"],
                         1_000_000)
        self.assertEqual(entry["cap_mint_usd_cents"],
                         2_000_000)
        # The check itself journals nothing in the ladder:
        # genesis only, ranges tile it exactly.
        self.assertEqual(len(keeper.cap_ladder_journal), 1)
        self.assertEqual(entry["cap_ladder_len_before"], 1)
        self.assertEqual(entry["cap_ladder_len_after"], 1)
        self.assertEqual(keeper.cap_tier("USD"), 0)
        self.assertEqual(keeper.cap_usd_cents("USD"), CAP0)
        self.assertFalse(keeper.cap_scaling_paused("USD"))
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_mint_exactly_at_cap_succeeds(self):
        keeper = make_keeper()
        open_vault(keeper, "vault-1", "USD")
        # 9,000,000 + 1,000,000 = 10,000,000 = tier 0 cap.
        result = mint(keeper, supply=9_000_000,
                      mint_usd=1_000_000)
        self.assertTrue(result.applied, result.failures)

    def test_one_cent_over_cap_refuses_whole(self):
        keeper = make_keeper()
        open_vault(keeper, "vault-1", "USD")
        # 9,000,000 + 1,000,001 = 10,000,001 > cap by 1.
        self.assert_refuses_unchanged(
            keeper,
            lambda: mint(keeper, supply=9_000_000,
                         mint_usd=1_000_001))
        self.assertEqual(keeper.journal, [])
        self.assertEqual(keeper.insurance_journal, [])
        self.assertEqual(len(keeper.cap_ladder_journal), 1)

    def test_malformed_or_missing_figures_refuse_whole(self):
        keeper = make_keeper()
        open_vault(keeper, "vault-1", "USD")
        for supply, mint_usd in (
                (None, 1), (0, None), (None, None),
                (True, 1), (0, True), (-1, 1), (0, 0),
                (0, -5), (0, 1.5), ("0", 1), (0, "1")):
            self.assert_refuses_unchanged(
                keeper,
                lambda s=supply, m=mint_usd: mint(
                    keeper, supply=s, mint_usd=m))

    def test_no_ladder_legacy_mint_unchanged_and_loads(self):
        keeper = make_keeper(with_ladder=False)
        open_vault(keeper, "vault-1", "USD")
        result = keeper.mint(
            "vault-1", signed(twap_end=NOW - 300),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        entry = keeper.journal[-1]
        # Exact pre-wiring shape: no cap facts, no cap
        # ranges, no ladder in the serialized state.
        self.assertEqual(
            set(entry),
            {"seq", "prev_hash", "kind", "vault_id",
             "round_hash", "booking_seq", "applied",
             "failures", "engine_journal_seq", "now",
             "insurance_len_before", "insurance_len_after",
             "autoroll_len_before", "autoroll_len_after",
             "entry_hash"})
        self.assertNotIn("cap_ladder", keeper.to_dict())
        self.assertIsNone(keeper.cap_ladder_journal)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        # Figures with no ladder to judge them refuse
        # rather than being silently ignored.
        open_vault(keeper, "vault-2", "USD")
        self.assert_refuses_unchanged(
            keeper,
            lambda: mint(keeper, "vault-2", supply=0,
                         mint_usd=1))
        self.assert_refuses_unchanged(
            keeper, lambda: keeper.cap_tier("USD"))
        self.assert_refuses_unchanged(
            keeper,
            lambda: keeper.advance_cap_tier("USD", NOW))

    def test_forged_cap_facts_fail_replay_even_rechained(self):
        keeper = make_keeper()
        open_vault(keeper, "vault-1", "USD")
        self.assertTrue(mint(keeper, supply=1_000_000,
                             mint_usd=2_000_000).applied)
        for field, forged in (
                ("cap_tier", 1),
                ("cap_usd_cents", CAP1),
                ("cap_currency", "EUR"),
                # Figures forged over the tier 0 cap:
                # 10,000,000 + 2,000,000 > 10,000,000.
                ("cap_supply_usd_cents", CAP0),
                ("cap_mint_usd_cents", CAP0),
                ("cap_supply_usd_cents", True),
                ("cap_mint_usd_cents", 0)):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][0][field] = forged
            data["journal"] = rechain(data["journal"])
            with self.assertRaises(composed.ComposedError,
                                   msg=field):
                composed.ComposedKeeper.from_dict(data)
        # Dropping the ladder state under a journal that
        # carries cap ranges is not a writer shape either.
        data = copy.deepcopy(keeper.to_dict())
        del data["cap_ladder"]
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_tier_advance_raises_effective_cap(self):
        keeper = make_keeper()
        open_vault(keeper, "vault-1", "USD")
        # 9,000,000 + 2,000,000 = 11,000,000 > tier 0 cap.
        self.assert_refuses_unchanged(
            keeper,
            lambda: mint(keeper, supply=9_000_000,
                         mint_usd=2_000_000))
        # Too early by one second refuses, journaling
        # nothing; exactly one clean period promotes.
        self.assert_refuses_unchanged(
            keeper,
            lambda: keeper.advance_cap_tier(
                "USD", NOW + PERIOD - 1))
        entry = keeper.advance_cap_tier("USD", NOW + PERIOD)
        self.assertEqual(entry["tier_before"], 0)
        self.assertEqual(entry["tier_after"], 1)
        self.assertEqual(entry["cap_usd_cents_after"], CAP1)
        self.assertEqual(keeper.cap_tier("USD"), 1)
        self.assertEqual(keeper.cap_usd_cents("USD"), CAP1)
        composed_entry = keeper.journal[-1]
        self.assertEqual(composed_entry["kind"], "cap_advance")
        self.assertEqual(
            composed_entry["cap_ladder_len_before"], 1)
        self.assertEqual(
            composed_entry["cap_ladder_len_after"], 2)
        # The same mint now fits under the tier 1 cap and
        # journals the tier it was judged against.
        result = mint(keeper, supply=9_000_000,
                      mint_usd=2_000_000)
        self.assertTrue(result.applied, result.failures)
        mint_entry = keeper.journal[-1]
        self.assertEqual(mint_entry["cap_tier"], 1)
        self.assertEqual(mint_entry["cap_usd_cents"], CAP1)
        self.assertEqual(mint_entry["cap_ladder_len_before"],
                         2)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        # Forging the mint back to tier 0 fails replay:
        # the ladder prefix tiles an advance to tier 1.
        data = copy.deepcopy(keeper.to_dict())
        data["journal"][-1]["cap_tier"] = 0
        data["journal"][-1]["cap_usd_cents"] = CAP0
        data["journal"] = rechain(data["journal"])
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_currency_isolation_eur_judged_on_eur_tier(self):
        keeper = make_keeper()
        keeper.advance_cap_tier("USD", NOW + PERIOD)
        open_vault(keeper, "eur-vault", "EUR")
        open_vault(keeper, "usd-vault", "USD")
        # 11,000,000 fits USD tier 1 but not EUR tier 0.
        self.assert_refuses_unchanged(
            keeper,
            lambda: mint(keeper, "eur-vault",
                         supply=9_000_000, mint_usd=2_000_000))
        eur = mint(keeper, "eur-vault", supply=0,
                   mint_usd=2_000_000)
        self.assertTrue(eur.applied, eur.failures)
        self.assertEqual(keeper.journal[-1]["cap_currency"],
                         "EUR")
        self.assertEqual(keeper.journal[-1]["cap_tier"], 0)
        self.assertEqual(keeper.journal[-1]["cap_usd_cents"],
                         CAP0)
        usd = mint(keeper, "usd-vault", supply=9_000_000,
                   mint_usd=2_000_000)
        self.assertTrue(usd.applied, usd.failures)
        self.assertEqual(keeper.journal[-1]["cap_currency"],
                         "USD")
        self.assertEqual(keeper.journal[-1]["cap_tier"], 1)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_draw_pause_and_post_mortem_through_composed(self):
        keeper = make_keeper()
        keeper.record_cap_draw("USD", NOW + 1_000)
        self.assertTrue(keeper.cap_scaling_paused("USD"))
        self.assertEqual(keeper.journal[-1]["kind"],
                         "cap_draw")
        self.assert_refuses_unchanged(
            keeper,
            lambda: keeper.advance_cap_tier(
                "USD", NOW + PERIOD + 1_000))
        keeper.record_cap_post_mortem("USD", NOW + 2_000)
        self.assertFalse(keeper.cap_scaling_paused("USD"))
        # Clock restarted at the post-mortem.
        self.assert_refuses_unchanged(
            keeper,
            lambda: keeper.advance_cap_tier(
                "USD", NOW + 2_000 + PERIOD - 1))
        keeper.advance_cap_tier("USD", NOW + 2_000 + PERIOD)
        self.assertEqual(keeper.cap_tier("USD"), 1)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_constructor_refuses_midlife_or_wrong_ladder(self):
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper(engine.Engine(),
                                    cap_ladder=object())
        ladder = cap_ladder.CapLadder(NOW)
        ladder.advance("USD", NOW + PERIOD)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper(engine.Engine(),
                                    cap_ladder=ladder)

    def test_retained_ladder_bypass_fails_load(self):
        ladder = cap_ladder.CapLadder(NOW)
        keeper = composed.ComposedKeeper(engine.Engine(),
                                         cap_ladder=ladder)
        open_vault(keeper, "vault-1", "USD")
        self.assertTrue(mint(keeper).applied)
        # Advancing through the retained reference is not
        # evidenced by the composed journal: tiling fails.
        ladder.advance("USD", NOW + PERIOD)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))

    def test_booking_refused_mint_still_journals_cap_facts(self):
        keeper = make_keeper()
        open_vault(keeper, "vault-1", "USD")
        result = keeper.mint(
            "vault-1", signed(twap_end=NOW - 300),
            stress_fired=False, breaker_active=True, now=NOW,
            current_supply_usd_cents=0, mint_usd_cents=10_000)
        self.assertFalse(result.applied)
        entry = keeper.journal[-1]
        self.assertEqual(entry["cap_currency"], "USD")
        self.assertEqual(entry["cap_tier"], 0)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_ladder_composes_with_forwards_book(self):
        keeper = composed.ComposedKeeper(
            engine.Engine(),
            forward_book=forwards.ForwardBook(),
            cap_ladder=cap_ladder.CapLadder(NOW))
        open_vault(keeper, "vault-1", "USD")
        self.assertTrue(mint(keeper).applied)
        entry = keeper.journal[-1]
        self.assertIn("forwards_len_before", entry)
        self.assertIn("cap_ladder_len_before", entry)
        self.assertEqual(entry["cap_tier"], 0)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def make_swap_keeper(self, terms=SMALL_TERMS):
        pool = bound_amm.BoundAmm(
            "pool-eur-usd", "EUR", "USD",
            oracle_set_id=ORACLE_SET_ID,
            tier_pubkeys=TIER_PUBKEYS)
        keeper = composed.ComposedKeeper(
            engine.Engine(), pool,
            cap_ladder=cap_ladder.CapLadder(NOW))
        opened = keeper.open_pool(
            signed(amm_rate=True), stress_fired=False,
            breaker_active=False, now=NOW, **terms)
        assert opened.applied, opened.failures
        open_vault(keeper, "in-vault", "EUR", AMOUNT)
        minted = keeper.mint(
            "in-vault", signed(twap_end=NOW - 300),
            stress_fired=False, breaker_active=False, now=NOW,
            current_supply_usd_cents=0,
            mint_usd_cents=1_080_000)
        assert minted.applied, minted.failures
        open_vault(keeper, "out-vault", "USD", OUT_MINT)
        return keeper

    def swap_kwargs(self, **overrides):
        kwargs = dict(
            input_vault_id="in-vault",
            output_vault_id="out-vault",
            redeem_round=signed_at(SWAP_AT, offset=60),
            mint_round=signed_at(SWAP_AT, offset=120),
            stress_fired=False, breaker_active=False,
            now=SWAP_AT, rate_bps=RATE)
        kwargs.update(overrides)
        return kwargs

    def test_swap_backstop_mint_leg_cap_gated(self):
        keeper = self.make_swap_keeper()
        # Missing figures refuse quote and swap whole.
        quote_kwargs = self.swap_kwargs()
        for field in ("stress_fired", "breaker_active"):
            del quote_kwargs[field]
        self.assert_refuses_unchanged(
            keeper,
            lambda: keeper.quote_swap(
                amm.BASE_TO_QUOTE, AMOUNT, **quote_kwargs))
        self.assert_refuses_unchanged(
            keeper,
            lambda: keeper.swap(
                amm.BASE_TO_QUOTE, AMOUNT,
                **self.swap_kwargs()))
        # Over the USD tier 0 cap by one cent:
        # 9,000,000 + 1,000,001 = 10,000,001 > 10,000,000.
        over = dict(current_supply_usd_cents=9_000_000,
                    mint_usd_cents=1_000_001)
        self.assert_refuses_unchanged(
            keeper,
            lambda: keeper.quote_swap(
                amm.BASE_TO_QUOTE, AMOUNT,
                **{**quote_kwargs, **over}))
        self.assert_refuses_unchanged(
            keeper,
            lambda: keeper.swap(
                amm.BASE_TO_QUOTE, AMOUNT,
                **self.swap_kwargs(**over)))
        # Inside the cap the backstop executes and the
        # swap entry journals the USD cap facts.
        inside = dict(current_supply_usd_cents=0,
                      mint_usd_cents=OUT_MINT)
        quoted = keeper.quote_swap(
            amm.BASE_TO_QUOTE, AMOUNT,
            **{**quote_kwargs, **inside})
        self.assertEqual(quoted.chosen_route,
                         router.ROUTE_BACKSTOP)
        result = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                             **self.swap_kwargs(**inside))
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)
        entry = keeper.journal[-1]
        self.assertEqual(entry["kind"], "swap")
        self.assertEqual(entry["cap_currency"], "USD")
        self.assertEqual(entry["cap_tier"], 0)
        self.assertEqual(entry["cap_usd_cents"], CAP0)
        self.assertEqual(entry["cap_supply_usd_cents"], 0)
        self.assertEqual(entry["cap_mint_usd_cents"],
                         OUT_MINT)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        # Forged swap cap facts fail replay even rechained.
        data = copy.deepcopy(keeper.to_dict())
        data["journal"][-1]["cap_tier"] = 1
        data["journal"][-1]["cap_usd_cents"] = CAP1
        data["journal"] = rechain(data["journal"])
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_swap_amm_route_journals_unused_cap_facts(self):
        # Large pool: the AMM route wins and mints
        # nothing, but the cap gate still ran before route
        # choice and its facts journal on the swap entry.
        terms = dict(cl_base_cents=46_296_296,
                     cl_quote_cents=50_000_000,
                     cl_range_bps=10,
                     ss_base_cents=46_296_296,
                     ss_quote_cents=50_000_000,
                     ss_amplification=100)
        keeper = self.make_swap_keeper(terms=terms)
        result = keeper.swap(
            amm.BASE_TO_QUOTE, AMOUNT,
            **self.swap_kwargs(
                current_supply_usd_cents=0,
                mint_usd_cents=OUT_MINT))
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, router.ROUTE_AMM)
        entry = keeper.journal[-1]
        self.assertEqual(entry["cap_currency"], "USD")
        self.assertEqual(entry["cap_tier"], 0)
        self.assertEqual(entry["cap_mint_usd_cents"],
                         OUT_MINT)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())


if __name__ == "__main__":
    unittest.main()
