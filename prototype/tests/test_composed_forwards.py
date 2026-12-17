# Offline tests for the SFD forwards composition
# (composed.py + forwards.py): a forward opened, checked,
# rolled and settled through the composed keeper is
# evidenced in the composed hash-chained journal with
# forwards length ranges tiling the forwards journal,
# booking refusals are recorded and retryable, caller
# errors journal nothing, a book-less composition keeps
# its exact prior shape, and forged or bypassed state
# fails to load even rechained.
#
# Rounds are built and signed exactly as in
# test_forwards.py (attestation_v2.build_round_v2 +
# oracle.sign_round under the tier keys): no signing
# shortcut bypasses validation. The EUR/USD leg is exact:
# all three eur_usd sources quote the same rate.

import copy
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import amm  # noqa: E402
import attestation_v2  # noqa: E402
import bound_amm  # noqa: E402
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

NOTIONAL_CENTS = 10_000_000        # EUR 100,000
STRIKE_MICRO = 1_080_000           # 1.08 USD/EUR
P0_CENTS = 9_000_000               # BTC/USD 90,000.00
PREMIUM_SATS = 50_000
DAY = 86_400
MATURITY = NOW + 30 * DAY
HEDGER_REQUIRED = 240_000_000
HP_REQUIRED = 120_000_000
SMALL_TERMS = dict(cl_base_cents=925, cl_quote_cents=1_000,
                   cl_range_bps=10, ss_base_cents=925,
                   ss_quote_cents=1_000, ss_amplification=100)


def signed(btc_cents=P0_CENTS, eur_usd=1.08, tier="normal",
           twap_end=NOW - 60, now=NOW, amm=False):
    """A calm signed round attesting exactly these legs."""
    selection = stress_twap.select_attested_price(
        btc_cents, btc_cents, btc_cents, None, btc_cents)
    if amm:  # amm_rate: 5-minute TWAP (whitepaper s.5)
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
    btc_eur = (btc_cents / 100) / eur_usd
    ecb_date = (datetime.datetime.fromtimestamp(
        now, datetime.timezone.utc).date()
        - datetime.timedelta(days=1)).isoformat()
    rnd, halts = attestation_v2.build_round_v2(
        selection=selection, twap_end=twap_end,
        btc_usd_spot_prices={"coinbase": btc_cents / 100 + 10,
                             "kraken": btc_cents / 100 - 10,
                             "bitstamp": btc_cents / 100},
        btc_eur_spot_prices={"coinbase": btc_eur + 5,
                             "kraken": btc_eur - 5,
                             "bitstamp": btc_eur},
        eur_usd_prices={"ecb": eur_usd, "kraken": eur_usd,
                        "bitstamp": eur_usd},
        ecb_date=ecb_date, threshold_tier=tier,
        oracle_set_id=ORACLE_SET_ID, now=now)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS[tier])


def open_kwargs(**overrides):
    kwargs = dict(
        hedger_id="hedger-1", hp_id="hp-1",
        eur_notional_cents=NOTIONAL_CENTS,
        strike_micro=STRIKE_MICRO,
        inception_btc_usd_cents=P0_CENTS,
        premium_sats=PREMIUM_SATS, tenor_days=30,
        inception_at=NOW, oracle_set_id=ORACLE_SET_ID,
        tier_pubkeys=TIER_PUBKEYS)
    kwargs.update(overrides)
    return kwargs


def make_keeper(with_pool=False):
    pool = bound_amm.BoundAmm(
        "pool-eur-usd", "EUR", "USD",
        oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS) \
        if with_pool else None
    book = forwards.ForwardBook()
    keeper = composed.ComposedKeeper(
        engine.Engine(), pool, forward_book=book)
    return keeper, book


def mint_vault(keeper, vault_id="in-vault", currency="EUR",
               mint_cents=1_000_000, rnd=None):
    keeper.engine.open_vault(
        vault_id, currency=currency, mint_cents=mint_cents,
        user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
        oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)
    minted = keeper.mint(
        vault_id, rnd or signed(twap_end=NOW - 300),
        stress_fired=False, breaker_active=False, now=NOW)
    assert minted.applied, minted.failures
    return minted


def lifecycle_keeper():
    """Mint interleaved with open -> check due -> roll."""
    keeper, book = make_keeper()
    mint_vault(keeper)
    opened = keeper.open_forward("fwd-1", **open_kwargs())
    assert opened["hedger_required_sats"] == HEDGER_REQUIRED
    checked = keeper.check_forward(
        "fwd-1", signed(eur_usd=1.404), stress_fired=False,
        breaker_active=False, now=NOW)
    assert checked.applied and checked.due, checked.failures
    roll_now = NOW + 3600
    rolled = keeper.roll_forward(
        "fwd-1",
        signed(eur_usd=1.404, twap_end=roll_now - 60,
               now=roll_now),
        premium_sats=40_000, stress_fired=False,
        breaker_active=False, now=roll_now)
    assert rolled.applied, rolled.failures
    return keeper, book, rolled


class ComposedForwardsTest(unittest.TestCase):
    def test_clean_start_refusal_and_no_book_refusals(self):
        # A book with a forward already open is refused
        # rather than adopted mid-life.
        book = forwards.ForwardBook()
        book.open_forward("fwd-1", **open_kwargs())
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper(
                engine.Engine(), forward_book=book)
        # A pin-only ledger (bypass pin, empty journal) is
        # likewise not clean-start.
        book = forwards.ForwardBook()
        book.booking_ledger.pin_vault(
            "fwd-1", forwards.PAIR_LABEL, ORACLE_SET_ID,
            TIER_PUBKEYS)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper(
                engine.Engine(), forward_book=book)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper(
                engine.Engine(), forward_book=object())
        # Without a book every forward operation refuses
        # and journals nothing.
        plain = composed.ComposedKeeper(engine.Engine())
        self.assertIsNone(plain.forwards_journal)
        for call in (
                lambda: plain.open_forward(
                    "fwd-1", **open_kwargs()),
                lambda: plain.check_forward(
                    "fwd-1", signed(), stress_fired=False,
                    breaker_active=False, now=NOW),
                lambda: plain.settle_forward(
                    "fwd-1", signed(), stress_fired=False,
                    breaker_active=False, now=NOW),
                lambda: plain.roll_forward(
                    "fwd-1", signed(), premium_sats=1,
                    stress_fired=False, breaker_active=False,
                    now=NOW),
                lambda: plain.forward("fwd-1"),
                lambda: plain.forward_is_due("fwd-1")):
            with self.assertRaises(composed.ComposedError):
                call()
        self.assertEqual(plain.journal, [])

    def test_full_lifecycle_interleaved_with_mint(self):
        keeper, book, rolled = lifecycle_keeper()
        self.assertEqual(rolled.successor_forward_id, "fwd-1#f1")
        self.assertTrue(keeper.forward_is_due("fwd-1") is False)
        successor = keeper.forward("fwd-1#f1")
        self.assertEqual(successor["status"], "open")
        self.assertEqual(successor["strike_micro"], 1_404_000)
        self.assertEqual(successor["maturity"], MATURITY)
        self.assertEqual(successor["premium_sats"], 40_000)
        self.assertEqual(keeper.forward("fwd-1")["status"],
                         "rolled")
        # Settle the successor at the original maturity at
        # its re-anchored strike: no profit at spot = strike.
        settled = keeper.settle_forward(
            "fwd-1#f1",
            signed(eur_usd=1.404, twap_end=MATURITY - 60,
                   now=MATURITY),
            stress_fired=False, breaker_active=False,
            now=MATURITY)
        self.assertTrue(settled.applied, settled.failures)
        self.assertEqual(settled.pnl_sats, 0)
        hedger_required, hp_required = \
            forwards.required_collateral_sats(
                NOTIONAL_CENTS, 1_404_000, P0_CENTS)
        self.assertEqual(settled.hedger_payout_sats,
                         hedger_required)
        self.assertEqual(settled.hp_payout_sats, hp_required)
        # Composed journal evidences every step, forwards
        # ranges tile the forwards journal exactly, and the
        # mint claims no forwards entries.
        self.assertEqual(
            [e["kind"] for e in keeper.journal],
            ["mint", "forward_open", "forward_check",
             "forward_roll", "forward_settle"])
        self.assertEqual(
            [e["kind"] for e in keeper.forwards_journal],
            ["open", "check", "roll", "settle"])
        mint_entry = keeper.journal[0]
        self.assertEqual(mint_entry["forwards_len_before"], 0)
        self.assertEqual(mint_entry["forwards_len_after"], 0)
        cursor = 0
        for entry in keeper.journal:
            self.assertEqual(entry["forwards_len_before"],
                             cursor)
            cursor = entry["forwards_len_after"]
        self.assertEqual(cursor, len(keeper.forwards_journal))
        check_entry = keeper.journal[2]
        self.assertTrue(check_entry["due_after"])
        self.assertEqual(check_entry["due_reason"], "trigger")
        roll_entry = keeper.journal[3]
        self.assertEqual(roll_entry["premium_sats"], 40_000)
        self.assertEqual(roll_entry["successor_forward_id"],
                         "fwd-1#f1")
        self.assertIsNotNone(roll_entry["successor_pin_seq"])
        settle_entry = keeper.journal[4]
        self.assertEqual(settle_entry["pnl_sats"], 0)
        self.assertEqual(settle_entry["premium_sats"], 40_000)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.forward("fwd-1#f1")["status"],
                         "settled")

    def test_booking_refusal_recorded_and_retryable(self):
        keeper, _ = make_keeper()
        keeper.open_forward("fwd-1", **open_kwargs())
        normal = signed(twap_end=MATURITY - 60, now=MATURITY)
        refused = keeper.settle_forward(
            "fwd-1", normal, stress_fired=False,
            breaker_active=True, now=MATURITY)
        self.assertFalse(refused.applied)
        self.assertEqual(refused.action,
                         forwards.ACTION_SETTLE_REFUSED)
        self.assertTrue(any("stress" in f
                            for f in refused.failures))
        # Recorded faithfully in both journals, state
        # unchanged, amounts null.
        entry = keeper.journal[-1]
        self.assertEqual(entry["kind"], "forward_settle")
        self.assertFalse(entry["applied"])
        self.assertIsNone(entry["pnl_sats"])
        self.assertIsNone(entry["hedger_payout_sats"])
        self.assertEqual(keeper.forwards_journal[-1]["outcome"],
                         "rejected")
        self.assertEqual(keeper.forward("fwd-1")["status"],
                         "open")
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        # Retryable: stress tier books under the breaker.
        settled = loaded.settle_forward(
            "fwd-1",
            signed(tier="stress", twap_end=MATURITY - 30,
                   now=MATURITY),
            stress_fired=False, breaker_active=True,
            now=MATURITY)
        self.assertTrue(settled.applied, settled.failures)
        reloaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(loaded.to_dict()))
        self.assertEqual(reloaded.to_dict(), loaded.to_dict())

    def test_roll_refusal_recorded_then_retry_same_round(self):
        keeper, _ = make_keeper()
        keeper.open_forward("fwd-1", **open_kwargs())
        rnd = signed(eur_usd=1.404)
        refused = keeper.roll_forward(
            "fwd-1", rnd, premium_sats=40_000,
            stress_fired=False, breaker_active=True, now=NOW)
        self.assertFalse(refused.applied)
        self.assertEqual(refused.action,
                         forwards.ACTION_ROLL_REFUSED)
        entry = keeper.journal[-1]
        self.assertEqual(entry["kind"], "forward_roll")
        self.assertFalse(entry["applied"])
        self.assertIsNone(entry["successor_pin_seq"])
        self.assertIsNone(entry["pnl_sats"])
        self.assertEqual(keeper.forward("fwd-1")["status"],
                         "open")
        self.assertIsNone(keeper.forward("fwd-1#f1"))
        # The round was not burned: the same round rolls
        # once the breaker clears.
        rolled = keeper.roll_forward(
            "fwd-1", rnd, premium_sats=40_000,
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(rolled.applied, rolled.failures)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_caller_errors_journal_nothing(self):
        keeper, _ = make_keeper()
        keeper.open_forward("fwd-1", **open_kwargs())
        snapshot = copy.deepcopy(keeper.to_dict())
        calls = (
            # Bad premium / tenor / collateral at open.
            lambda: keeper.open_forward(
                "fwd-2", **open_kwargs(premium_sats=-1)),
            lambda: keeper.open_forward(
                "fwd-2", **open_kwargs(tenor_days=14)),
            lambda: keeper.open_forward(
                "fwd-2", **open_kwargs(
                    hedger_collateral_sats=HEDGER_REQUIRED - 1)),
            lambda: keeper.open_forward(
                "fwd-1", **open_kwargs()),
            # Early settlement, roll inside the band, roll
            # at maturity, unknown forward, bad context.
            lambda: keeper.settle_forward(
                "fwd-1", signed(), stress_fired=False,
                breaker_active=False, now=NOW),
            lambda: keeper.roll_forward(
                "fwd-1", signed(eur_usd=1.20), premium_sats=1,
                stress_fired=False, breaker_active=False,
                now=NOW),
            lambda: keeper.roll_forward(
                "fwd-1",
                signed(eur_usd=1.404, twap_end=MATURITY - 60,
                       now=MATURITY),
                premium_sats=1, stress_fired=False,
                breaker_active=False, now=MATURITY),
            lambda: keeper.check_forward(
                "ghost", signed(), stress_fired=False,
                breaker_active=False, now=NOW),
            lambda: keeper.check_forward(
                "fwd-1", signed(), stress_fired="yes",
                breaker_active=False, now=NOW),
            lambda: keeper.check_forward(
                "fwd-1", "not-a-round", stress_fired=False,
                breaker_active=False, now=NOW),
            lambda: keeper.forward_is_due("ghost"),
        )
        for call in calls:
            with self.assertRaises(composed.ComposedError):
                call()
            self.assertEqual(keeper.to_dict(), snapshot)

    def test_no_forward_book_shape_unchanged(self):
        plain = composed.ComposedKeeper(engine.Engine())
        mint_vault(plain)
        state = plain.to_dict()
        self.assertEqual(set(state), {"version", "kind",
                                      "insurance", "autoroll",
                                      "journal"})
        for entry in state["journal"]:
            self.assertNotIn("forwards_len_before", entry)
            self.assertNotIn("router_len_before", entry)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(state))
        self.assertEqual(loaded.to_dict(), state)
        # Pool-only composition likewise carries no
        # forwards state or ranges.
        pool = bound_amm.BoundAmm(
            "pool-eur-usd", "EUR", "USD",
            oracle_set_id=ORACLE_SET_ID,
            tier_pubkeys=TIER_PUBKEYS)
        pooled = composed.ComposedKeeper(engine.Engine(), pool)
        opened = pooled.open_pool(
            signed(amm=True), stress_fired=False, breaker_active=False,
            now=NOW, **SMALL_TERMS)
        self.assertTrue(opened.applied, opened.failures)
        self.assertNotIn("forwards", pooled.to_dict())
        for entry in pooled.journal:
            self.assertNotIn("forwards_len_before", entry)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(pooled.to_dict()))
        self.assertEqual(loaded.to_dict(), pooled.to_dict())

    def test_roundtrip_load_and_continue(self):
        keeper, _, _ = lifecycle_keeper()
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(
            loaded.forward("fwd-1#f1")["strike_micro"],
            1_404_000)
        settled = loaded.settle_forward(
            "fwd-1#f1",
            signed(eur_usd=1.20, twap_end=MATURITY - 60,
                   now=MATURITY),
            stress_fired=False, breaker_active=False,
            now=MATURITY)
        self.assertTrue(settled.applied, settled.failures)
        # Spot 1.20 below the re-anchored 1.404 strike: the
        # short-EUR hedger gains.
        self.assertGreater(settled.pnl_sats, 0)
        # A second forward can still open after load.
        loaded.open_forward(
            "fwd-2", **open_kwargs(inception_at=MATURITY,
                                   tenor_days=7))
        reloaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(loaded.to_dict()))
        self.assertEqual(reloaded.to_dict(), loaded.to_dict())

    def test_explicit_terms_pass_through_exactly(self):
        keeper, _ = make_keeper()
        opened = keeper.open_forward(
            "fwd-1", **open_kwargs(
                premium_sats=123_456,
                hedger_collateral_sats=HEDGER_REQUIRED + 7,
                hp_collateral_sats=HP_REQUIRED + 11))
        self.assertEqual(opened["premium_sats"], 123_456)
        entry = keeper.journal[-1]
        self.assertEqual(entry["premium_sats"], 123_456)
        self.assertEqual(entry["hedger_collateral_sats"],
                         HEDGER_REQUIRED + 7)
        settled = keeper.settle_forward(
            "fwd-1", signed(twap_end=MATURITY - 60,
                            now=MATURITY),
            stress_fired=False, breaker_active=False,
            now=MATURITY)
        self.assertTrue(settled.applied, settled.failures)
        # Spot = strike: posted excess paid back exactly,
        # premium accounted separately, never netted.
        self.assertEqual(settled.hedger_payout_sats,
                         HEDGER_REQUIRED + 7)
        self.assertEqual(settled.hp_payout_sats,
                         HP_REQUIRED + 11)
        self.assertEqual(keeper.journal[-1]["premium_sats"],
                         123_456)

    def test_same_round_reusable_across_separate_ledgers(self):
        # The forwards booking ledger stays separate from
        # the engine ledger: one signed round is a public
        # attestation, single-use per ledger/purpose.
        keeper, _ = make_keeper()
        rnd = signed(twap_end=NOW - 300)
        mint_vault(keeper, rnd=rnd)
        keeper.open_forward("fwd-1", **open_kwargs())
        checked = keeper.check_forward(
            "fwd-1", rnd, stress_fired=False,
            breaker_active=False, now=NOW)
        self.assertTrue(checked.applied, checked.failures)
        self.assertFalse(checked.due)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_pool_and_book_composed_together_with_swap(self):
        keeper, _ = make_keeper(with_pool=True)
        opened = keeper.open_pool(
            signed(amm=True), stress_fired=False, breaker_active=False,
            now=NOW, **SMALL_TERMS)
        self.assertTrue(opened.applied, opened.failures)
        mint_vault(keeper)
        keeper.engine.open_vault(
            "out-vault", currency="USD", mint_cents=1_070_000,
            user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
            oracle_set_id=ORACLE_SET_ID,
            tier_pubkeys=TIER_PUBKEYS)
        keeper.open_forward("fwd-1", **open_kwargs())
        swap_at = NOW + 30 * DAY
        result = keeper.swap(
            amm.BASE_TO_QUOTE, 1_000_000,
            input_vault_id="in-vault",
            output_vault_id="out-vault",
            redeem_round=signed(twap_end=swap_at - 60,
                                now=swap_at),
            mint_round=signed(twap_end=swap_at - 120,
                              now=swap_at),
            stress_fired=False, breaker_active=False,
            now=swap_at, rate_bps=500)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)
        # Every entry carries both range families; the swap
        # claims no forwards entries, the forward open
        # claims no router/bound entries.
        for entry in keeper.journal:
            self.assertIn("router_len_before", entry)
            self.assertIn("forwards_len_before", entry)
        swap_entry = keeper.journal[-1]
        self.assertEqual(swap_entry["kind"], "swap")
        self.assertEqual(swap_entry["forwards_len_before"],
                         swap_entry["forwards_len_after"])
        open_entry = keeper.journal[-2]
        self.assertEqual(open_entry["kind"], "forward_open")
        self.assertEqual(open_entry["router_len_before"],
                         open_entry["router_len_after"])
        self.assertEqual(open_entry["bound_len_before"],
                         open_entry["bound_len_after"])
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    @staticmethod
    def rechain(journal, module):
        prev = module.GENESIS_PREV_HASH
        for entry in journal:
            entry["prev_hash"] = prev
            entry["entry_hash"] = module._entry_hash(entry)
            prev = entry["entry_hash"]

    def test_forgery_fails_load_even_rechained(self):
        keeper, _, _ = lifecycle_keeper()
        settled = keeper.settle_forward(
            "fwd-1#f1",
            signed(eur_usd=1.404, twap_end=MATURITY - 60,
                   now=MATURITY),
            stress_fired=False, breaker_active=False,
            now=MATURITY)
        assert settled.applied
        kinds = [e["kind"] for e in keeper.journal]
        settle_index = kinds.index("forward_settle")
        check_index = kinds.index("forward_check")
        roll_index = kinds.index("forward_roll")
        open_index = kinds.index("forward_open")
        forgeries = (
            (settle_index, "hedger_payout_sats",
             keeper.journal[settle_index]
             ["hedger_payout_sats"] + 1),
            (settle_index, "pnl_sats", 1),
            (settle_index, "premium_sats", 0),
            (settle_index, "booking_seq",
             keeper.journal[settle_index]["booking_seq"] + 1),
            (settle_index, "applied", False),
            (check_index, "due_after", False),
            (check_index, "due_reason", "maturity"),
            (roll_index, "premium_sats", 0),
            (roll_index, "hedger_top_up_sats",
             keeper.journal[roll_index]
             ["hedger_top_up_sats"] + 1),
            (roll_index, "successor_pin_seq", 0),
            (open_index, "strike_micro", 1_100_000),
            (open_index, "hedger_required_sats",
             HEDGER_REQUIRED - 1),
            (open_index, "booking_pin_seq", 1),
        )
        for index, field, value in forgeries:
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = value
            self.rechain(data["journal"], composed)
            with self.assertRaises(
                    composed.ComposedError,
                    msg=f"composed {field}"):
                composed.ComposedKeeper.from_dict(data)
        # Forwards journal forgery, rechained.
        data = copy.deepcopy(keeper.to_dict())
        data["forwards"]["journal"][-1][
            "hedger_payout_sats"] += 1
        self.rechain(data["forwards"]["journal"], forwards)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        data = copy.deepcopy(keeper.to_dict())
        data["forwards"]["journal"][1]["due_after"] = False
        self.rechain(data["forwards"]["journal"], forwards)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # Dropping the composed settle entry breaks tiling.
        data = copy.deepcopy(keeper.to_dict())
        del data["journal"][settle_index]
        self.rechain(data["journal"], composed)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # A forwards state with no composed evidence (book
        # state swapped in) does not load.
        data = copy.deepcopy(keeper.to_dict())
        other, _ = make_keeper()
        other.open_forward("fwd-9", **open_kwargs())
        data["forwards"] = other.to_dict()["forwards"]
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_bypass_via_retained_book_fails_load(self):
        # Opening through the retained book reference.
        keeper, book = make_keeper()
        book.open_forward("fwd-1", **open_kwargs())
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))
        # Checking through the retained reference after a
        # composed open.
        keeper, book = make_keeper()
        keeper.open_forward("fwd-1", **open_kwargs())
        checked = book.check(
            "fwd-1", signed(eur_usd=1.404), stress_fired=False,
            breaker_active=False, now=NOW)
        self.assertTrue(checked.applied)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))
        # Settling through the retained reference.
        keeper, book = make_keeper()
        keeper.open_forward("fwd-1", **open_kwargs())
        settled = book.settle(
            "fwd-1", signed(twap_end=MATURITY - 60,
                            now=MATURITY),
            stress_fired=False, breaker_active=False,
            now=MATURITY)
        self.assertTrue(settled.applied)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))


if __name__ == "__main__":
    unittest.main()
